"""Playlists: download every X hours, cache, channel filter. Plus the runtime data."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import InvalidAuth, IPTVError, fetch_m3u_text, fetch_xtream_channels, fetch_xtream_epg, scrub
from .const import (
    ALL_GROUPS,
    CONF_CHANNEL_FILTER,
    CONF_HIDDEN_GROUPS,
    CONF_HIDE_ADULT,
    CONF_KNOWN_GROUPS,
    CONF_LIVE_ONLY,
    CONF_M3U_URL,
    CONF_OUTPUT_FORMAT,
    CONF_SERVER,
    CONF_SHOWN_GROUPS,
    CONF_SOURCE_TYPE,
    CONF_UPDATE_INTERVAL,
    CONF_USER_AGENT,
    DEFAULT_OUTPUT_FORMAT,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    FILTER_ALL,
    SOURCE_XTREAM,
    STORAGE_VERSION,
)
from .issues import PROBLEM_EXPIRED, PROBLEM_LOGIN, async_update_issues
from .limits import Limit
from .models import (
    Channel,
    Playlist,
    find_channel,
    parse_m3u,
    search_channels,
    visible_groups,
    xtream_stream_id,
)

if TYPE_CHECKING:
    from .tv import TV

_LOGGER = logging.getLogger(__name__)


@dataclass
class IPTVData:
    """Runtime data of the IPTV Manager entry."""

    playlists: dict[str, PlaylistCoordinator] = field(default_factory=dict)  # by sub-entry id
    tvs: dict[str, TV] = field(default_factory=dict)  # by media player entity_id
    limits: list[Limit] = field(default_factory=list)  # per-user limits

    def playlist(self, wanted: str | None) -> PlaylistCoordinator | None:
        """A playlist by sub-entry id or name (case-insensitive)."""
        if not wanted:
            return None
        if wanted in self.playlists:
            return self.playlists[wanted]
        folded = wanted.strip().casefold()
        return next((p for p in self.playlists.values() if p.title.casefold() == folded), None)


type IPTVConfigEntry = ConfigEntry[IPTVData]


def channel_label(channel: Channel) -> str:
    """Label shown in select dropdowns."""
    return f"{channel.number} · {channel.name}"


def store_key(playlist_id: str) -> str:
    """Storage key of a playlist's channel cache."""
    return f"{DOMAIN}.{playlist_id}"


class PlaylistCoordinator(DataUpdateCoordinator[Playlist]):
    """Downloads and holds one playlist (a playlist sub-entry)."""

    config_entry: IPTVConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: IPTVConfigEntry, subentry: ConfigSubentry
    ) -> None:
        self.subentry = subentry
        hours = float(subentry.data.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {subentry.title}",
            update_interval=timedelta(hours=max(hours, 1)),
        )
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, store_key(subentry.subentry_id)
        )
        self._cached: Playlist | None = None
        self.last_refresh: datetime | None = None
        # Xtream account details from the last login (api.account_summary), kept in the cache.
        self.account: dict[str, Any] | None = None
        # Why the last download failed: issues.PROBLEM_LOGIN / PROBLEM_EXPIRED, "connect", or None.
        self.problem: str | None = None
        self.last_error: str | None = None  # scrubbed reason, never contains the login
        self._visible_cache: tuple[int, list[str], list[Channel]] | None = None
        self._by_name: tuple[int, dict[str, Channel]] | None = None
        self._by_stream: tuple[int, dict[str, Channel]] | None = None
        # stream id -> (unix time the cached programmes go stale, programmes)
        self._epg: dict[str, tuple[float, list[dict[str, Any]]]] = {}

    # ----------------------------------------------------------------- config
    @property
    def playlist_id(self) -> str:
        return self.subentry.subentry_id

    @property
    def title(self) -> str:
        return self.subentry.title

    @property
    def settings(self) -> Mapping[str, Any]:
        """Source and settings of this playlist (the sub-entry's data)."""
        return self.subentry.data

    @property
    def source_type(self) -> str:
        """m3u or xtream."""
        return self.settings[CONF_SOURCE_TYPE]

    # ---------------------------------------------------------------- refresh
    async def async_start(self) -> None:
        """Load the cache; download only if it's missing or older than the interval.

        Changing a TV or another playlist reloads the whole entry, so starting from a
        fresh cache avoids downloading every provider again each time.
        """
        await self._async_load_cache()
        cached = self._cached
        if (
            cached is not None
            and self.last_refresh is not None
            and self.update_interval is not None
            and dt_util.utcnow() - self.last_refresh < self.update_interval
        ):
            self.async_set_updated_data(cached)
            async_update_issues(self.hass, self)  # e.g. the subscription expiry warning
            _LOGGER.debug("%s: using the cached playlist (%d channels)", self.title, len(cached.channels))
            return
        await self.async_refresh()
        if self.data is None:
            _LOGGER.warning("%s: no playlist yet; will retry at the next refresh", self.title)

    async def _async_load_cache(self) -> None:
        """Load the last good playlist from disk so a restart works offline."""
        data = await self._store.async_load()
        if not data:
            return
        try:
            self._cached = Playlist([Channel.from_dict(c) for c in data["channels"]])
            self.last_refresh = dt_util.parse_datetime(data.get("fetched_at") or "")
            if isinstance(data.get("account"), dict):
                self.account = data["account"]
        except (KeyError, TypeError, ValueError) as err:
            _LOGGER.warning("Ignoring corrupt playlist cache of %s: %s", self.title, err)

    async def async_remove_cache(self) -> None:
        await self._store.async_remove()

    # ------------------------------------------------------------- lookups
    def channel_by_name(self, name: str) -> Channel | None:
        """The channel with exactly this name (the first one if names repeat)."""
        if self.data is None:
            return None
        if self._by_name is None or self._by_name[0] != id(self.data):
            names: dict[str, Channel] = {}
            for ch in self.data.channels:
                names.setdefault(ch.name, ch)
            self._by_name = (id(self.data), names)
        return self._by_name[1].get(name)

    def channel_by_stream_id(self, stream_id: str) -> Channel | None:
        """The channel whose Xtream-style link has this stream id."""
        if self.data is None:
            return None
        if self._by_stream is None or self._by_stream[0] != id(self.data):
            ids: dict[str, Channel] = {}
            for ch in self.data.channels:
                if (sid := xtream_stream_id(ch.url)) is not None:
                    ids.setdefault(sid, ch)
            self._by_stream = (id(self.data), ids)
        return self._by_stream[1].get(stream_id)

    def best_channel(self, query: str) -> Channel | None:
        """A number, or the best-ranked name match (as in search: "espn" -> "US: ESPN")."""
        query = query.strip()
        if query.isdigit():
            return self.find_channel(query)
        found = search_channels(self.channels_in_group(None), query, 1)
        return found[0] if found else self.find_channel(query)

    @property
    def has_epg(self) -> bool:
        """Programme info is available (Xtream playlists)."""
        return self.source_type == SOURCE_XTREAM

    async def async_programmes(self, channel: Channel) -> list[dict[str, Any]]:
        """Current and next programmes of a channel ([] when unknown). Cached until the
        current programme ends; errors are logged without the link."""
        if not self.has_epg or (stream_id := xtream_stream_id(channel.url)) is None:
            return []
        now = dt_util.utcnow().timestamp()
        cached = self._epg.get(stream_id)
        if cached is not None and now < cached[0]:
            return [p for p in cached[1] if p["end"] > now]
        data = self.settings
        try:
            programmes = await fetch_xtream_epg(
                async_get_clientsession(self.hass),
                data[CONF_SERVER],
                data[CONF_USERNAME],
                data[CONF_PASSWORD],
                stream_id,
                data.get(CONF_USER_AGENT),
            )
        except IPTVError as err:
            _LOGGER.debug("%s: no programme info for %s (%s)", self.title, channel.name, scrub(str(err)))
            programmes = []
        current = [p for p in programmes if p["end"] > now]
        # Ask again when the current programme ends, or in 30 minutes if there's none.
        self._epg[stream_id] = (current[0]["end"] if current else now + 1800, current)
        if len(self._epg) > 200:
            self._epg = dict(list(self._epg.items())[-100:])
        return current

    async def _async_fetch(self, account: dict[str, Any]) -> list[Channel]:
        session = async_get_clientsession(self.hass)
        data = self.settings
        user_agent = data.get(CONF_USER_AGENT)
        if data[CONF_SOURCE_TYPE] == SOURCE_XTREAM:
            return await fetch_xtream_channels(
                session,
                data[CONF_SERVER],
                data[CONF_USERNAME],
                data[CONF_PASSWORD],
                data.get(CONF_OUTPUT_FORMAT, DEFAULT_OUTPUT_FORMAT),
                user_agent,
                account,
            )
        text = await fetch_m3u_text(session, data[CONF_M3U_URL], user_agent)
        live_only = data.get(CONF_LIVE_ONLY, True)
        return await self.hass.async_add_executor_job(parse_m3u, text, live_only)

    async def _async_update_data(self) -> Playlist:
        account: dict[str, Any] = {}
        try:
            channels = await self._async_fetch(account)
            if not channels:
                raise IPTVError("Playlist contained no channels")
        except IPTVError as err:
            if isinstance(err, InvalidAuth):
                status = (err.status or "").lower()
                self.problem = PROBLEM_LOGIN if status in ("", "active") else PROBLEM_EXPIRED
                if err.status and self.account is not None:
                    self.account = {**self.account, "status": err.status}
            else:
                self.problem = "connect"
            self.last_error = scrub(str(err)) or type(err).__name__
            async_update_issues(self.hass, self)
            fallback = self.data or self._cached
            if fallback is not None:
                _LOGGER.warning(
                    "%s: refresh failed (%s); keeping %d previously loaded channels",
                    self.title,
                    err,
                    len(fallback.channels),
                )
                return fallback
            raise UpdateFailed(f"Playlist refresh failed: {err}") from err

        self._cached = None
        self.last_refresh = dt_util.utcnow()
        self.problem = self.last_error = None
        if account:
            self.account = account
        async_update_issues(self.hass, self)
        await self._store.async_save(
            {
                "fetched_at": self.last_refresh.isoformat(),
                "channels": [ch.as_dict() for ch in channels],
                "account": self.account,
            }
        )
        playlist = Playlist(channels)
        _LOGGER.info(
            "Loaded %d channels in %d groups for %s",
            len(channels),
            len(playlist.groups),
            self.title,
        )
        return playlist

    # ----------------------------------------------------------------- filter
    @property
    def is_filtered(self) -> bool:
        """True once a channel filter has been saved."""
        return CONF_CHANNEL_FILTER in self.settings

    def _visible(self) -> tuple[list[str], list[Channel]]:
        """Categories and channels that pass the channel filter (cached per download)."""
        if self.data is None:
            return [], []
        if self._visible_cache and self._visible_cache[0] == id(self.data):
            return self._visible_cache[1], self._visible_cache[2]
        if self.is_filtered:
            settings = self.settings
            groups = visible_groups(
                self.data.groups,
                settings.get(CONF_CHANNEL_FILTER, FILTER_ALL),
                settings.get(CONF_HIDDEN_GROUPS),
                bool(settings.get(CONF_HIDE_ADULT, False)),
                settings.get(CONF_SHOWN_GROUPS),
                settings.get(CONF_KNOWN_GROUPS),
            )
            shown = set(groups)
            channels = [ch for ch in self.data.channels if ch.group in shown]
        else:
            groups, channels = list(self.data.groups), self.data.channels
        self._visible_cache = (id(self.data), groups, channels)
        return groups, channels

    @property
    def visible_groups(self) -> list[str]:
        """Categories shown in group selects, the media browser and search."""
        return self._visible()[0]

    @property
    def visible_channels(self) -> list[Channel]:
        """Channels that pass the filter. Numbers are the playlist's own, never renumbered."""
        return self._visible()[1]

    def group_counts(self) -> dict[str, int]:
        """Category -> channel count of the whole playlist ({} before the first download)."""
        counts: dict[str, int] = {}
        for ch in self.data.channels if self.data else []:
            counts[ch.group] = counts.get(ch.group, 0) + 1
        return counts

    # ---------------------------------------------------------------- queries
    def channels_in_group(self, group: str | None) -> list[Channel]:
        """Visible channels in a group (None / 'All channels' = every visible channel)."""
        if self.data is None:
            return []
        channels = self.visible_channels
        if not group or group == ALL_GROUPS:
            return channels
        return [ch for ch in channels if ch.group == group]

    def find_channel(self, query: str, group: str | None = None) -> Channel | None:
        """Find a channel by number or (fuzzy) name.

        Names only match visible channels; a typed number reaches any channel, even
        one the filter hides, because that's what the provider's numbering means.
        """
        if self.data is not None and query.strip().isdigit():
            pool = self.data.channels if not group or group == ALL_GROUPS else [
                ch for ch in self.data.channels if ch.group == group
            ]
            if (channel := find_channel(pool, query)) is not None:
                return channel
        return find_channel(self.channels_in_group(group), query)
