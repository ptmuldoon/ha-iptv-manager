"""A TV: a media player with its IPTV app, volume device, playlists and active playlist."""

from __future__ import annotations

from collections.abc import Callable, Mapping
import logging
from typing import Any

from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import CALLBACK_TYPE, Context, HomeAssistant, callback
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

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
    EVENT_CHANNEL_CHANGED,
    SOURCE_ACTION,
    SOURCE_STEP,
    FAVORITES_GROUP,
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
    """Active playlist, channel group and favorites of every TV, kept across restarts.

    Per player: {"active": playlist id, "group": name, "favorites": {playlist id: [names]}}.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, dict[str, Any]]] = Store(hass, STORAGE_VERSION, TV_STATE_STORE)
        self.state: dict[str, dict[str, Any]] = {}

    async def async_load(self) -> None:
        self.state = dict(await self._store.async_load() or {})

    def get(self, player: str) -> dict[str, Any]:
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
        self._now_playing: Channel | None = None
        # Current and next programmes of the channel playing ([{"title", "start", "end"}]).
        self.programmes: list[dict[str, Any]] = []
        self._programme_timer: CALLBACK_TYPE | None = None
        self._listeners: list[Callable[[], None]] = []
        self._options_cache: tuple[Any, ...] | None = None

    @callback
    def async_shutdown(self) -> None:
        """Stop the programme timer (on unload)."""
        if self._programme_timer:
            self._programme_timer()
            self._programme_timer = None

    # ------------------------------------------------------------ now playing
    @property
    def now_playing(self) -> Channel | None:
        """The channel IPTV Manager last tuned (or recognised) on this TV."""
        return self._now_playing

    @now_playing.setter
    def now_playing(self, channel: Channel | None) -> None:
        if channel is self._now_playing:
            return
        self._now_playing = channel
        self.programmes = []
        self.async_shutdown()
        if channel is not None and self.active is not None and self.active.has_epg:
            self.hass.async_create_task(self._async_load_programmes(channel))

    async def _async_load_programmes(self, channel: Channel) -> None:
        active = self.active
        if active is None:
            return
        programmes = await active.async_programmes(channel)
        if channel is not self._now_playing:
            return  # the channel changed meanwhile
        self.programmes = programmes[:2]
        self.async_update_listeners()
        self.async_shutdown()
        ends = programmes[0]["end"] if programmes else dt_util.utcnow().timestamp() + 1800

        @callback
        def _reload(_now: Any) -> None:
            self._programme_timer = None
            if channel is self._now_playing:
                self.hass.async_create_task(self._async_load_programmes(channel))

        self._programme_timer = async_track_point_in_utc_time(
            self.hass, _reload, dt_util.utc_from_timestamp(ends + 5)
        )

    # -------------------------------------------------------------- favorites
    def favorite_names(self, playlist: PlaylistCoordinator | None = None) -> list[str]:
        """Names of the favorite channels in a playlist (default: the active one)."""
        playlist = playlist or self.active
        if playlist is None:
            return []
        return list(self._states.get(self.player).get("favorites", {}).get(playlist.playlist_id, []))

    def favorite_channels(self) -> list[Channel]:
        """Favorites of the active playlist that it still has, in the saved order."""
        active = self.active
        if active is None:
            return []
        found = (active.channel_by_name(name) for name in self.favorite_names(active))
        return [ch for ch in found if ch is not None]

    @callback
    def set_favorite(
        self, channel: Channel, favorite: bool, playlist: PlaylistCoordinator | None = None
    ) -> bool:
        """Add or remove a favorite (by channel name); True if the list changed."""
        playlist = playlist or self.active
        if playlist is None:
            return False
        names = self.favorite_names(playlist)
        if favorite == (channel.name in names):
            return False
        if favorite:
            names.append(channel.name)
        else:
            names.remove(channel.name)
        state = self._states.get(self.player)
        favorites = dict(state.get("favorites", {}))
        if names:
            favorites[playlist.playlist_id] = names
        else:
            favorites.pop(playlist.playlist_id, None)
        state["favorites"] = favorites
        self._states.save()
        self.async_update_listeners()
        return True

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
        if group == FAVORITES_GROUP and active is not None:
            return group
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
        """Channels of the active playlist in the selected group (or the favorites)."""
        active = self.active
        if active is None:
            return []
        if self.group == FAVORITES_GROUP:
            return self.favorite_channels()
        return active.channels_in_group(self.group)

    def channel_options(self) -> dict[str, Channel]:
        """Label -> channel for the channel select (current group, capped)."""
        active = self.active
        key = (
            id(active.data) if active else 0,
            f"{active.playlist_id if active else ''}/{self.group}",
            tuple(self.favorite_names()) if self.group == FAVORITES_GROUP else (),
        )
        if self._options_cache and self._options_cache[:3] == key:
            return self._options_cache[3]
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
        source: str = SOURCE_ACTION,
        context: Context | None = None,
    ) -> None:
        """Tune the TV. A channel from another of its playlists makes that one active.

        Fires iptv_manager_channel_changed afterwards (with the caller's context, so the
        logbook and automations know which user or automation started it).
        """
        previous = self.now_playing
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
        await self._async_fire_changed(channel, previous, source, context)

    async def _async_fire_changed(
        self, channel: Channel, previous: Channel | None, source: str, context: Context | None
    ) -> None:
        user_id = context.user_id if context else None
        user = await self.hass.auth.async_get_user(user_id) if user_id else None
        active = self.active
        self.hass.bus.async_fire(
            EVENT_CHANNEL_CHANGED,
            {
                "entity_id": self.player,
                "tv": self.name,
                "channel": channel.name,
                "number": channel.number,
                "group": channel.group,
                "playlist": active.title if active else None,
                "playlist_id": active.playlist_id if active else None,
                "previous_channel": previous.name if previous else None,
                "source": source,
                "user_id": user_id,
                "user_name": user.name if user else None,
            },
            context=context,
        )

    async def async_step(
        self, delta: int, context: Context | None = None
    ) -> Channel | None:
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
        await self.async_play(channel, source=SOURCE_STEP, context=context)
        return channel
