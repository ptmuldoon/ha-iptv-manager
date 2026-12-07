"""Per-user limits: rules checked before IPTV Manager tunes a TV.

A limit (config sub-entry "limit") applies to chosen Home Assistant users, optionally to
voice commands without a user, on chosen TVs (or all). It can block adult categories and
chosen channel groups, allow IPTV only between two times, and cap the TV's IPTV watch time
today. Limits only cover tuning through IPTV Manager (card, dropdown, actions, voice),
not the TV's own remote.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import time
from typing import TYPE_CHECKING, Any

from homeassistant.core import Context
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ALLOWED_FROM,
    CONF_ALLOWED_UNTIL,
    CONF_BLOCK_ADULT,
    CONF_BLOCKED_GROUPS,
    CONF_DAILY_MINUTES,
    CONF_INCLUDE_VOICE,
    CONF_TVS,
    CONF_USERS,
    EVENT_CHANNEL_BLOCKED,
    SOURCE_VOICE,
)
from .models import Channel, is_adult_group

if TYPE_CHECKING:
    from .tv import TV


class ChannelBlocked(ServiceValidationError):
    """A limit refused the channel change (the message says why)."""


def _time(value: Any) -> time | None:
    if not value:
        return None
    try:
        return time.fromisoformat(str(value))
    except ValueError:
        return None


@dataclass(slots=True)
class Limit:
    """One limit sub-entry."""

    title: str
    users: set[str] = field(default_factory=set)
    include_voice: bool = False
    tvs: set[str] = field(default_factory=set)
    block_adult: bool = False
    blocked_groups: set[str] = field(default_factory=set)
    allowed_from: time | None = None
    allowed_until: time | None = None
    daily_minutes: int | None = None

    @classmethod
    def from_data(cls, title: str, data: Any) -> Limit:
        minutes = data.get(CONF_DAILY_MINUTES)
        return cls(
            title=title,
            users=set(data.get(CONF_USERS) or []),
            include_voice=bool(data.get(CONF_INCLUDE_VOICE)),
            tvs=set(data.get(CONF_TVS) or []),
            block_adult=bool(data.get(CONF_BLOCK_ADULT)),
            blocked_groups=set(data.get(CONF_BLOCKED_GROUPS) or []),
            allowed_from=_time(data.get(CONF_ALLOWED_FROM)),
            allowed_until=_time(data.get(CONF_ALLOWED_UNTIL)),
            daily_minutes=int(minutes) if minutes else None,  # 0 / empty = unlimited
        )

    def applies(self, tv: TV, user_id: str | None, source: str) -> bool:
        if self.tvs and tv.player not in self.tvs:
            return False
        if user_id is not None:
            return user_id in self.users
        return self.include_voice and source == SOURCE_VOICE

    def channel_reason(self, channel: Channel) -> str | None:
        """Why this limit refuses this particular channel (its group), or None."""
        if self.block_adult and is_adult_group(channel.group):
            return "adult channels are blocked"
        if channel.group in self.blocked_groups:
            return f"the {channel.group} group is blocked"
        return None

    def reason(self, tv: TV, channel: Channel) -> str | None:
        """Why this limit refuses the channel, or None."""
        if (why := self.channel_reason(channel)) is not None:
            return why
        start, end = self.allowed_from, self.allowed_until
        if start or end:
            now = dt_util.now().time()
            start, end = start or time(0, 0), end or time(23, 59, 59)
            inside = start <= now < end if start <= end else (now >= start or now < end)
            if not inside:
                return f"IPTV is allowed from {start:%H:%M} until {end:%H:%M}"
        if self.daily_minutes is not None and tv.watch_seconds_today >= self.daily_minutes * 60:
            return f"today's {self.daily_minutes} minutes on {tv.name} are used up"
        return None


def channel_blocked(
    tv: TV, limits: list[Limit], channel: Channel, source: str, context: Context | None
) -> bool:
    """True if a limit blocks this channel's group for this user (no event, no error);
    next/previous use it to skip blocked channels."""
    user_id = context.user_id if context else None
    return any(
        limit.applies(tv, user_id, source) and limit.channel_reason(channel) is not None
        for limit in limits
    )


async def async_check(
    tv: TV, limits: list[Limit], channel: Channel, source: str, context: Context | None
) -> None:
    """Raise ChannelBlocked (and fire iptv_manager_channel_blocked) if a limit refuses."""
    if not limits:
        return
    user_id = context.user_id if context else None
    for limit in limits:
        if not limit.applies(tv, user_id, source):
            continue
        if (why := limit.reason(tv, channel)) is None:
            continue
        user = await tv.hass.auth.async_get_user(user_id) if user_id else None
        tv.hass.bus.async_fire(
            EVENT_CHANNEL_BLOCKED,
            {
                "entity_id": tv.player,
                "tv": tv.name,
                "channel": channel.name,
                "number": channel.number,
                "group": channel.group,
                "limit": limit.title,
                "reason": why,
                "source": source,
                "user_id": user_id,
                "user_name": user.name if user else None,
            },
            context=context,
        )
        raise ChannelBlocked(f"{channel.name} can't be watched: {why} ({limit.title})")
