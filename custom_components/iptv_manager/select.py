"""Select entities of a TV: channel, channel group, playlist (when it has 2+) and IPTV app
(Android boxes)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import ALL_GROUPS, CONF_APP_NAMES, FAVORITES_GROUP, SOURCE_DROPDOWN
from .app_watch import can_follow
from .coordinator import IPTVConfigEntry, PlaylistCoordinator, channel_label
from .discovery import ANDROID_PLATFORMS, app_display_name
from .player import player_platform
from .entity import TVEntity
from .tv import ASLEEP, TV


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IPTVConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the selects of every TV."""
    for tv in entry.runtime_data.tvs.values():
        entities: list[SelectEntity] = [TVChannelSelect(tv), TVGroupSelect(tv)]
        if len(tv.playlists) >= 2:
            entities.append(TVPlaylistSelect(tv))
        if player_platform(hass, tv.player) in ANDROID_PLATFORMS:
            entities.append(TVAppSelect(tv))
        async_add_entities(entities, config_subentry_id=tv.subentry_id)


def _programme_attributes(programmes: list[dict[str, Any]]) -> dict[str, Any]:
    """Now / next programme as attributes (empty values when unknown)."""

    def when(ts: int | None) -> str | None:
        return dt_util.utc_from_timestamp(ts).isoformat() if ts else None

    now = programmes[0] if programmes else {}
    nxt = programmes[1] if len(programmes) > 1 else {}
    return {
        "program_title": now.get("title"),
        "program_start": when(now.get("start")),
        "program_end": when(now.get("end")),
        "next_program_title": nxt.get("title"),
        "next_program_start": when(nxt.get("start")),
    }


class TVChannelSelect(TVEntity, SelectEntity):
    """Choosing an option tunes the TV to that channel (from its active playlist)."""

    _attr_icon = "mdi:television-play"
    # The card reads these live; the database doesn't need a copy of each change.
    _unrecorded_attributes = frozenset({"favorites", "playlists"})

    def __init__(self, tv: TV) -> None:
        super().__init__(tv, "channel", "IPTV channel")

    @property
    def options(self) -> list[str]:
        return list(self.tv.channel_options())

    @property
    def current_option(self) -> str | None:
        channel = self.tv.now_playing
        if channel is None:
            return None
        label = channel_label(channel)
        return label if label in self.tv.channel_options() else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        # The remote card finds its TV through these attributes.
        tv = self.tv
        channel = tv.now_playing
        active = tv.active
        return {
            "media_player": tv.player,
            "iptv_app": tv.default_app,
            "iptv_app_name": tv.default_app_name,
            "volume_entity": tv.volume_player,
            "playlist_id": active.playlist_id if active else None,
            "playlist_name": active.title if active else None,
            "playlists": [{"id": p.playlist_id, "name": p.title} for p in tv.playlists],
            "channel_name": channel.name if channel else None,
            "channel_number": channel.number if channel else None,
            "channel_group": channel.group if channel else None,
            "channel_logo": channel.logo if channel else None,
            "channel_favorite": bool(channel and channel.name in tv.favorite_names()),
            # Favorites of the active playlist, for the card's favorite buttons (names only).
            "favorites": [
                {"name": ch.name, "number": ch.number} for ch in tv.favorite_channels()
            ],
            # Channels in the selected category; the options stop at 500, so the card can
            # say when the list is cut short.
            "channels_in_group": len(tv.current_channels),
            **_programme_attributes(tv.programmes),
        }

    async def async_select_option(self, option: str) -> None:
        await self.tv.async_play(
            self.tv.channel_options()[option], source=SOURCE_DROPDOWN, context=self._context
        )


class TVGroupSelect(TVEntity, SelectEntity):
    """The channel group the channel select and next/previous use."""

    _attr_icon = "mdi:folder-play"

    def __init__(self, tv: TV) -> None:
        super().__init__(tv, "group", "Channel group")

    @property
    def options(self) -> list[str]:
        active = self.tv.active
        return [ALL_GROUPS, FAVORITES_GROUP, *(active.visible_groups if active else [])]

    @property
    def current_option(self) -> str:
        return self.tv.group

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        # The remote card finds the TV's category dropdown through these.
        return {"media_player": self.tv.player, "channel_groups": True}

    async def async_select_option(self, option: str) -> None:
        self.tv.set_group(option)


class TVPlaylistSelect(TVEntity, SelectEntity):
    """Which playlist (provider) the TV uses; same as the card's playlist picker."""

    _attr_icon = "mdi:playlist-play"

    def __init__(self, tv: TV) -> None:
        super().__init__(tv, "playlist", "IPTV playlist")

    def _choices(self) -> dict[str, PlaylistCoordinator]:
        """Option label -> playlist; repeated names get a suffix."""
        choices: dict[str, PlaylistCoordinator] = {}
        for playlist in self.tv.playlists:
            label, n = playlist.title, 2
            while label in choices:
                label, n = f"{playlist.title} ({n})", n + 1
            choices[label] = playlist
        return choices

    @property
    def available(self) -> bool:
        return bool(self.tv.playlists)

    @property
    def options(self) -> list[str]:
        return list(self._choices())

    @property
    def current_option(self) -> str | None:
        active = self.tv.active
        return next((label for label, p in self._choices().items() if p is active), None)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        active = self.tv.active
        return {"media_player": self.tv.player, "playlist_id": active.playlist_id if active else None}

    async def async_select_option(self, option: str) -> None:
        self.tv.set_active(self._choices()[option], by_user=True)


class TVAppSelect(TVEntity, SelectEntity):
    """The TV's IPTV app, from the IPTV apps and video players installed on the box
    (Android players).

    Same as the app on the TV's settings form: choosing one saves it there (play method
    back to automatic) and IPTV Manager reloads.
    """

    _attr_icon = "mdi:application-cog"

    def __init__(self, tv: TV) -> None:
        super().__init__(tv, "app", "IPTV app")
        # Packages found on the box; None until the box has listed its apps.
        self._found: list[str] | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_state_change_event(self.hass, [self.tv.player], self._async_player_changed)
        )
        self.hass.async_create_task(self._async_refresh())

    @callback
    def _async_player_changed(self, event: Event[EventStateChangedData]) -> None:
        # An asleep box can't list its apps: ask again once it's back.
        new = event.data["new_state"]
        if self._found is None and new is not None and new.state not in ASLEEP:
            self.hass.async_create_task(self._async_refresh())

    async def _async_refresh(self) -> None:
        found = await self.tv.async_iptv_apps()
        if found is not None:
            self._found = found
            self.async_write_ha_state()

    def _choices(self) -> dict[str, str]:
        """Option label -> package; the current app is always there."""
        packages = list(self._found or [])
        if (current := self.tv.default_app) is not None and current not in packages:
            packages.insert(0, current)
        names = self.tv.settings.get(CONF_APP_NAMES) or {}
        choices: dict[str, str] = {}
        for package in packages:
            label = app_display_name(package, names)
            if label in choices:
                label = f"{label} ({package})"
            choices[label] = package
        return choices

    @property
    def available(self) -> bool:
        return bool(self._choices())

    @property
    def options(self) -> list[str]:
        return list(self._choices())

    @property
    def current_option(self) -> str | None:
        current = self.tv.default_app
        return next((label for label, p in self._choices().items() if p == current), None)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        tv = self.tv
        return {
            "media_player": tv.player,
            "iptv_app": tv.default_app,
            # Apps whose channel changes IPTV Manager can follow (TvLok on ADB, for now).
            "apps": [
                {"name": label, "package": p, "follows_channel": can_follow(tv.hass, tv.player, p)}
                for label, p in self._choices().items()
            ],
            "apps_listed": self._found is not None,
        }

    async def async_select_option(self, option: str) -> None:
        await self.tv.async_set_app(self._choices()[option])
