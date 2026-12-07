"""A TV: a media player with its IPTV app, volume device, playlists and active playlist."""

from __future__ import annotations

from collections.abc import Callable, Mapping
import logging
from typing import Any

from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .const import (
    ALL_GROUPS,
    APP_NONE,
    CONF_ANDROID_PACKAGE,
    CONF_APP_LAUNCH_DELAY,
    CONF_APP_NAMES,
    CONF_IPTV_APP,
    CONF_PLAY_METHOD,
    CONF_PLAYER,
    CONF_PLAYLISTS,
    CONF_VOLUME_PLAYER,
    DEFAULT_APP_LAUNCH_DELAY,
    MAX_SELECT_OPTIONS,
    METHOD_AUTO,
    STORAGE_VERSION,
    TV_STATE_STORE,
)
from .coordinator import IPTVData, PlaylistCoordinator, channel_label
from .discovery import app_display_name, get_app
from .models import Channel
from .player import async_play_on_player

_LOGGER = logging.getLogger(__name__)


class TVStateStore:
    """Active playlist and channel group of every TV, kept across restarts."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, dict[str, str]]] = Store(hass, STORAGE_VERSION, TV_STATE_STORE)
        self.state: dict[str, dict[str, str]] = {}

    async def async_load(self) -> None:
        self.state = dict(await self._store.async_load() or {})

    def get(self, player: str) -> dict[str, str]:
        return self.state.setdefault(player, {})

    @callback
    def save(self) -> None:
        self._store.async_delay_save(lambda: self.state, 1)


class TV:
    """Runtime of one TV sub-entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        subentry: ConfigSubentry,
        data: IPTVData,
        states: TVStateStore,
    ) -> None:
        self.hass = hass
        self.subentry = subentry
        self._data = data
        self._states = states
        self.now_playing: Channel | None = None
        self._listeners: list[Callable[[], None]] = []
        self._options_cache: tuple[int, str, dict[str, Channel]] | None = None

    # ----------------------------------------------------------------- config
    @property
    def settings(self) -> Mapping[str, Any]:
        return self.subentry.data

    @property
    def player(self) -> str:
        return self.settings[CONF_PLAYER]

    @property
    def subentry_id(self) -> str:
        return self.subentry.subentry_id

    @property
    def name(self) -> str:
        return self.subentry.title

    @property
    def default_app(self) -> str | None:
        """Package of the TV's IPTV app, or None."""
        package = self.settings.get(CONF_IPTV_APP) or self.settings.get(CONF_ANDROID_PACKAGE)
        return None if not package or package == APP_NONE else package

    @property
    def default_app_name(self) -> str | None:
        """Name of the IPTV app as shown on the remote card."""
        if (package := self.default_app) is None:
            return None
        return app_display_name(package, self.settings.get(CONF_APP_NAMES))

    @property
    def volume_player(self) -> str | None:
        return self.settings.get(CONF_VOLUME_PLAYER) or None

    @property
    def playlists(self) -> list[PlaylistCoordinator]:
        """The loaded playlists this TV can use (all of them unless it has a list)."""
        wanted = self.settings.get(CONF_PLAYLISTS)
        if wanted is None:
            return list(self._data.playlists.values())
        return [self._data.playlists[pid] for pid in wanted if pid in self._data.playlists]

    # ------------------------------------------------------------------ state
    @property
    def active(self) -> PlaylistCoordinator | None:
        """The playlist whose channels the TV uses (default: its first playlist)."""
        playlists = self.playlists
        wanted = self._states.get(self.player).get("active")
        return next((p for p in playlists if p.playlist_id == wanted), playlists[0] if playlists else None)

    @property
    def group(self) -> str:
        """Selected channel group (a visible group of the active playlist, or All)."""
        group = self._states.get(self.player).get("group") or ALL_GROUPS
        active = self.active
        if group != ALL_GROUPS and (active is None or group not in active.visible_groups):
            return ALL_GROUPS
        return group

    @callback
    def set_active(self, playlist: PlaylistCoordinator) -> bool:
        """Switch playlist; True if it changed. The group resets and now playing clears."""
        if playlist not in self.playlists or playlist is self.active:
            return False
        state = self._states.get(self.player)
        state["active"] = playlist.playlist_id
        state.pop("group", None)
        self._states.save()
        self.now_playing = None
        self.async_update_listeners()
        return True

    @callback
    def set_group(self, group: str) -> None:
        state = self._states.get(self.player)
        if group == ALL_GROUPS:
            state.pop("group", None)
        else:
            state["group"] = group
        self._states.save()
        self.async_update_listeners()

    # -------------------------------------------------------------- listeners
    @callback
    def async_add_listener(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        self._listeners.append(update)

        @callback
        def remove() -> None:
            self._listeners.remove(update)

        return remove

    @callback
    def async_update_listeners(self) -> None:
        for update in list(self._listeners):
            update()

    # ---------------------------------------------------------------- queries
    @property
    def current_channels(self) -> list[Channel]:
        """Channels of the active playlist in the selected group."""
        active = self.active
        return active.channels_in_group(self.group) if active else []

    def channel_options(self) -> dict[str, Channel]:
        """Label -> channel for the channel select (current group, capped)."""
        active = self.active
        key = (id(active.data) if active else 0, f"{active.playlist_id if active else ''}/{self.group}")
        if self._options_cache and self._options_cache[:2] == key:
            return self._options_cache[2]
        options: dict[str, Channel] = {}
        for ch in self.current_channels[:MAX_SELECT_OPTIONS]:
            label = channel_label(ch)
            n = 2
            while label in options:
                label = f"{channel_label(ch)} ({n})"
                n += 1
            options[label] = ch
        self._options_cache = (*key, options)
        return options

    # ---------------------------------------------------------------- actions
    async def async_play(
        self,
        channel: Channel,
        playlist: PlaylistCoordinator | None = None,
        method: str | None = None,
        app_package: str | None = None,
    ) -> None:
        """Tune the TV. A channel from another of its playlists makes that one active."""
        package = self.default_app if app_package is None else app_package
        await async_play_on_player(
            self.hass,
            self.player,
            channel,
            method or self.settings.get(CONF_PLAY_METHOD, METHOD_AUTO),
            None if package in (None, "", APP_NONE) else get_app(package),
            float(self.settings.get(CONF_APP_LAUNCH_DELAY, DEFAULT_APP_LAUNCH_DELAY)),
        )
        if playlist is not None:
            self.set_active(playlist)
        self.now_playing = channel
        self.async_update_listeners()

    async def async_step(self, delta: int) -> Channel | None:
        """Next (+1) or previous (-1) channel in the selected group."""
        pool = self.current_channels
        if not pool:
            return None
        current = self.now_playing
        pos = next(
            (i for i, ch in enumerate(pool) if current and ch.url == current.url),
            -1 if delta > 0 else 0,
        )
        channel = pool[(pos + delta) % len(pool)]
        await self.async_play(channel)
        return channel
