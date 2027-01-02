"""A TV: a media player with its IPTV app, volume device, playlists and active playlist."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from collections.abc import Callable, Mapping
from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import CALLBACK_TYPE, Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    ALL_GROUPS,
    DOMAIN,
    APP_NONE,
    CONF_ANDROID_PACKAGE,
    CONF_APP_LAUNCH_DELAY,
    CONF_APP_NAMES,
    CONF_APP_NUMBERS,
    CONF_FOLLOW_APP,
    CONF_FOLLOW_APP_PLAYLIST,
    CONF_IPTV_APP,
    CONF_PLAY_METHOD,
    CONF_PLAYER,
    CONF_PLAYLISTS,
    CONF_VOLUME_PLAYER,
    CONF_WAKE_MAC,
    CONF_WAKE_VOLUME,
    DEFAULT_APP_LAUNCH_DELAY,
    EVENT_CHANNEL_CHANGED,
    EVENT_CHANNEL_DOWN,
    SOURCE_ACTION,
    SOURCE_APP,
    SOURCE_STEP,
    FAVORITES_GROUP,
    MAX_SELECT_OPTIONS,
    METHOD_AUTO,
    METHOD_CHANNEL_NUMBER,
    STORAGE_VERSION,
    TV_STATE_STORE,
)
from . import streamcheck
from .app_watch import AppChannelWatcher, can_follow
from .coordinator import IPTVData, PlaylistCoordinator, channel_label
from .discovery import (
    NUMBERS_PLAYLIST,
    IPTVApp,
    app_display_name,
    async_installed_packages,
    get_app,
    is_video_player,
    looks_like_iptv,
)
from .models import Channel, app_number, clean_favorites, xtream_stream_id
from .limits import async_check, channel_blocked
from .player import (
    ID_LINK_WAIT,
    async_claim_input,
    async_play_on_player,
    async_tv_chose_input,
    async_wake_on_lan,
    device_mac,
    normalize_mac,
    player_platform,
    resolve_method,
)

_LOGGER = logging.getLogger(__name__)

ASLEEP = ("off", "standby", "unavailable", "unknown")
WAKE_WAIT = 30  # seconds to wait for a box woken by Wake-on-LAN to come back
TURN_ON_WAIT = 8  # seconds to wait for a box sent turn_on to report it's on
# After a wake, the box's input is claimed again once the TV is up (see _async_reclaim_input).
INPUT_TV_WAIT = 20  # seconds to wait for the volume device (the TV) to report it's on
INPUT_NO_TV_WAIT = 10  # seconds to wait instead when there's no volume device to watch
INPUT_SETTLE = 3  # then this long for the TV to finish starting up
# A request for the channel just tuned, this soon after, is a repeat (a double tap, or
# the card, a voice request and an automation at once): it's dropped, not typed again.
REPEAT_WINDOW = 5
STEP_DOWN_TRIES = 5  # next/previous: channels found down are passed over, at most this many
# After typing a number in an app that logs its tunes (TvLok), IPTV Manager waits this long
# for the app to show a channel and checks it's the one asked for. If not, the playlist is
# refreshed (at most every SYNC_REFRESH_GAP seconds) in case the provider renumbered
# channels, and the channel is tuned once more by its new number.
TUNE_CHECK_WAIT = 20
SYNC_REFRESH_GAP = 600


class ChannelDown(ServiceValidationError):
    """The channel isn't working at the provider: the tune was stopped (the message says why)."""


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
        # What played before a restart, until it can be shown again (see _restore_playing).
        self._to_restore: dict[str, Any] | None = states.get(self.player).get("playing")
        # Current and next programmes of the channel playing ([{"title", "start", "end"}]).
        self.programmes: list[dict[str, Any]] = []
        self._programme_timer: CALLBACK_TYPE | None = None
        self._listeners: list[Callable[[], None]] = []
        self._options_cache: tuple[Any, ...] | None = None
        # Watch time: seconds counted so far today / on the current channel, and since when
        # the TV has been watching (None while it isn't). Today's total is kept in the store.
        self._watch_since: float | None = None
        self._channel_seconds = 0.0
        self._watch_unsubs: list[CALLBACK_TYPE] = []
        self.app_watch = AppChannelWatcher(self)
        self._reclaim_task: asyncio.Task | None = None
        # One tune at a time: digits typed by two tunes at once mix into a wrong number.
        self._tune_lock = asyncio.Lock()
        self._last_tune: tuple[tuple[Any, ...], float] | None = None  # (channel key, when done)
        self._tune_gen = 0  # bumped by every tune and app change: a check of an older one stops
        self._sync_refresh_at: float | None = None  # monotonic time of the last check refresh
        self.last_tune_check: str | None = None  # for diagnostics

    @callback
    def _cancel_programme_timer(self) -> None:
        if self._programme_timer:
            self._programme_timer()
            self._programme_timer = None

    @callback
    def async_shutdown(self) -> None:
        """Stop timers and tracking (on unload), saving the watch time."""
        self._cancel_programme_timer()
        self._account_watch_time()
        if self._reclaim_task is not None:
            self._reclaim_task.cancel()
            self._reclaim_task = None
        for unsub in self._watch_unsubs:
            unsub()
        self._watch_unsubs.clear()

    # ------------------------------------------------------------ now playing
    @property
    def now_playing(self) -> Channel | None:
        """The channel IPTV Manager last tuned (or recognised) on this TV."""
        return self._now_playing

    @now_playing.setter
    def now_playing(self, channel: Channel | None) -> None:
        self._to_restore = None  # known now (or cleared): what was saved is out of date
        if channel is None and self._states.get(self.player).pop("playing", None) is not None:
            self._states.save()
        if channel is self._now_playing:
            return
        self._account_watch_time()  # the old channel's time ends here
        self._now_playing = channel
        self._channel_seconds = 0.0
        self._watch_since = dt_util.utcnow().timestamp() if self.watching else None
        self.programmes = []
        self._cancel_programme_timer()
        if channel is not None and self.active is not None:
            self._states.get(self.player)["playing"] = self._saved_channel(channel, self.active)
            self._states.save()
        if channel is not None and self.active is not None and self.active.has_epg:
            self.hass.async_create_task(self._async_load_programmes(channel))

    @callback
    def _restore_playing(self) -> bool:
        """After a restart: show the channel that was playing again, once the TV is on with
        the IPTV app in front and its playlist is loaded. True if it was restored. No channel
        change is reported; if the app plays something else, following it corrects this."""
        saved, active = self._to_restore, self.active
        if saved is None or active is None or active.data is None:
            return False
        if saved.get("playlist") != active.playlist_id or not self._in_front:
            return False
        # Not by number alone: providers renumber, and a wrong channel is worse than none.
        channel = self._find_saved(saved, active)
        if channel is None:
            self._to_restore = None
            return False
        self.now_playing = channel
        _LOGGER.debug("%s: still on %s %s after the restart", self.name, channel.number, channel.name)
        return True

    @callback
    def async_reload_programmes(self) -> None:
        """The playlist's guide changed: load what's on now again."""
        channel = self._now_playing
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
        self._cancel_programme_timer()
        ends = programmes[0]["end"] if programmes else dt_util.utcnow().timestamp() + 1800

        @callback
        def _reload(_now: Any) -> None:
            self._programme_timer = None
            if channel is self._now_playing:
                self.hass.async_create_task(self._async_load_programmes(channel))

        self._programme_timer = async_track_point_in_utc_time(
            self.hass, _reload, dt_util.utc_from_timestamp(ends + 5)
        )

    # ------------------------------------------------------------- watch time
    @callback
    def async_start_tracking(self) -> None:
        """Count watch time: follow the player's state and tick every minute."""
        self._watch_unsubs.append(
            async_track_state_change_event(self.hass, [self.player], self._on_player_change)
        )
        self._watch_unsubs.append(
            async_track_time_interval(self.hass, self._on_tick, timedelta(minutes=1))
        )
        self._watch_unsubs.append(self.app_watch.async_start())
        self._restore_playing()
        self._account_watch_time()

    @property
    def watching(self) -> bool:
        """The TV is on, IPTV Manager knows the channel, and the IPTV app is in front."""
        return self._now_playing is not None and self._in_front

    @property
    def _in_front(self) -> bool:
        """The TV is on, with the IPTV app in front (as far as the player reports its app)."""
        state = self.hass.states.get(self.player)
        if state is None or state.state in ("off", "standby", "unavailable", "unknown"):
            return False
        app = state.attributes.get("app_id")
        return not (self.default_app and app and app != self.default_app)

    def _watch_store(self) -> dict[str, Any]:
        """Today's stored total ({"date", "seconds"}), reset when the day changes."""
        state = self._states.get(self.player)
        today = dt_util.now().date().isoformat()
        watch = state.get("watch")
        if not isinstance(watch, dict) or watch.get("date") != today:
            watch = {"date": today, "seconds": 0.0}
            state["watch"] = watch
        return watch

    @callback
    def _account_watch_time(self) -> None:
        """Add the time since the last check, and restart counting if still watching."""
        now = dt_util.utcnow().timestamp()
        if self._watch_since is not None:
            # Count from midnight only, when the day changed since the last check.
            midnight = dt_util.start_of_local_day().timestamp()
            elapsed = max(0.0, now - max(self._watch_since, midnight))
            self._channel_seconds += max(0.0, now - self._watch_since)
            watch = self._watch_store()
            watch["seconds"] = float(watch.get("seconds", 0)) + elapsed
            self._states.save()
        self._watch_since = now if self.watching else None

    @property
    def watch_seconds_today(self) -> float:
        seconds = float(self._watch_store().get("seconds", 0))
        if self._watch_since is not None:
            midnight = dt_util.start_of_local_day().timestamp()
            seconds += max(0.0, dt_util.utcnow().timestamp() - max(self._watch_since, midnight))
        return seconds

    @property
    def channel_seconds(self) -> float:
        seconds = self._channel_seconds
        if self._watch_since is not None:
            seconds += max(0.0, dt_util.utcnow().timestamp() - self._watch_since)
        return seconds

    @callback
    def _on_player_change(self, _event: Any) -> None:
        was = self._watch_since is not None
        restored = self._restore_playing()
        self._account_watch_time()
        if restored or was != (self._watch_since is not None):
            self.async_update_listeners()

    @callback
    def _on_tick(self, _now: Any) -> None:
        self._restore_playing()
        self._account_watch_time()
        self.async_update_listeners()

    # ----------------------------------------------------------- last channel
    @staticmethod
    def _saved_channel(channel: Channel, pool: PlaylistCoordinator) -> dict[str, Any]:
        """A channel as kept in the store: its name, number and playlist, never its link."""
        return {"playlist": pool.playlist_id, "name": channel.name, "number": channel.number}

    @staticmethod
    def _find_saved(saved: dict[str, Any], pool: PlaylistCoordinator) -> Channel | None:
        """The saved channel in its playlist, by name."""
        name, number = saved.get("name") or "", saved.get("number")
        # The saved number first: a playlist can have the same name twice (two
        # "24/7: Game of Thrones", in different groups).
        channel = next((ch for ch in pool.data.channels if ch.number == number and ch.name == name), None)
        return channel if channel is not None else pool.channel_by_name(name)

    @callback
    def _remember_last(
        self, previous: Channel | None, pool: PlaylistCoordinator | None, channel: Channel
    ) -> None:
        """Keep the channel being left, for "go back to the last channel"."""
        if previous is None or pool is None or self._tune_key(previous) == self._tune_key(channel):
            return
        self._states.get(self.player)["last"] = self._saved_channel(previous, pool)
        self._states.save()

    @property
    def last_channel(self) -> tuple[Channel, PlaylistCoordinator] | None:
        """The channel watched before this one (and its playlist), if it still exists."""
        last = self._states.get(self.player).get("last")
        if not last:
            return None
        pool = next((p for p in self.playlists if p.playlist_id == last.get("playlist")), None)
        if pool is None or pool.data is None:
            return None
        number = last.get("number")
        channel = self._find_saved(last, pool)
        if channel is None and number:
            channel = next((ch for ch in pool.data.channels if ch.number == number), None)
        return (channel, pool) if channel is not None else None

    async def async_play_last(
        self, source: str = SOURCE_ACTION, context: Context | None = None
    ) -> Channel | None:
        """Tune back to the last channel (a second time returns to where it was). None when
        there's no last channel."""
        if (last := self.last_channel) is None:
            return None
        channel, pool = last
        await self.async_play(channel, pool, source=source, context=context, recall=True)
        return channel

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

    @callback
    def set_favorites(self, names: list[str], playlist: PlaylistCoordinator) -> bool:
        """Replace a playlist's favorites with `names` (channel names, in order; the
        Favorites page); True if the list changed. Names the playlist doesn't have right
        now are kept, like the ones already saved."""
        names = clean_favorites(names)
        if names == self.favorite_names(playlist):
            return False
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

    async def async_iptv_apps(self) -> list[str] | None:
        """Packages of the IPTV apps installed on the box, then the known video players
        installed on it (VLC, MX Player ...: they get the stream link), the current app
        included; None when the box can't list its apps (asleep, ADB off, not an ADB player)."""
        installed = await async_installed_packages(self.hass, self.player)
        if installed is None:
            return None
        names = self.settings.get(CONF_APP_NAMES) or {}
        apps = [p for p in installed if looks_like_iptv(p, names.get(p))]
        apps += [p for p in installed if is_video_player(p) and p not in apps]
        if (current := self.default_app) is not None and current not in apps:
            apps.append(current)
        return apps

    async def async_set_app(self, package: str) -> bool:
        """Make another app the TV's IPTV app, as the settings form does; True if changed.

        The play method goes back to automatic (each app has its own); the rest stays.
        Saving reloads IPTV Manager, like any settings change.
        """
        if not package or package == self.default_app:
            return False
        data = {**self.settings, CONF_IPTV_APP: package, CONF_PLAY_METHOD: METHOD_AUTO}
        data.pop(CONF_ANDROID_PACKAGE, None)
        entry = next(
            (e for e in self.hass.config_entries.async_entries(DOMAIN) if self.subentry_id in e.subentries),
            None,
        )
        if entry is None:
            return False
        return self.hass.config_entries.async_update_subentry(entry, self.subentry, data=data)

    @property
    def tuning(self) -> bool:
        """IPTV Manager is changing this TV's channel right now."""
        return self._tune_lock.locked()

    @property
    def follows_app(self) -> bool:
        """Channel changes made in the IPTV app are followed (ADB + an app that logs them)."""
        return bool(self.settings.get(CONF_FOLLOW_APP, True)) and can_follow(
            self.hass, self.player, self.default_app
        )

    @property
    def wake_mac(self) -> str | None:
        """Wake-on-LAN MAC address of the box, if set."""
        return normalize_mac(self.settings.get(CONF_WAKE_MAC))

    @property
    def wakes_volume_device(self) -> bool:
        return bool(self.settings.get(CONF_WAKE_VOLUME)) and self.volume_player is not None

    @property
    def screen(self) -> tuple[str, str | None]:
        """What the TV shows, for "what's on the TV": ("off", None) when it's off or in
        standby, ("app", name) when another app than the IPTV app is in front (Prime
        Video, YouTube...), else ("iptv", None). Only TVs with an IPTV app report "app"."""
        state = self.hass.states.get(self.player)
        if state is not None and state.state in ("off", "standby"):
            return "off", None
        app = state.attributes.get("app_id") if state is not None else None
        if not app or self.default_app is None or app == self.default_app:
            return "iptv", None
        name = state.attributes.get("app_name") or app_display_name(app, self.settings.get(CONF_APP_NAMES))
        return "app", name

    @property
    def is_asleep(self) -> bool:
        state = self.hass.states.get(self.player)
        return state is None or state.state in ASLEEP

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
    def set_active(self, playlist: PlaylistCoordinator, by_user: bool = False) -> bool:
        """Switch playlist; True if it changed. The group resets and now playing clears.
        `by_user`: someone chose it (dropdown, action, voice, settings), so it wins over the
        playlist the app was seen on before (see _for_app_playlist)."""
        state = self._states.get(self.player)
        if by_user and playlist in self.playlists:
            state["active_by_user_at"] = time.time()
            self._states.save()
        if playlist not in self.playlists or playlist is self.active:
            return False
        state["active"] = playlist.playlist_id
        state.pop("group", None)
        self._states.save()
        self.now_playing = None
        self.async_update_listeners()
        return True

    @callback
    def _follow_group(self, channel: Channel) -> None:
        """Show the tuned channel's group in the category dropdown. Kept: ★ Favorites when
        the channel is a favorite, and the group when the channel's isn't visible (filtered
        out). Next/previous don't call this, so they stay in the group being stepped."""
        current = self.group
        if channel.group == current:
            return
        if current == FAVORITES_GROUP and channel.name in self.favorite_names():
            return
        active = self.active
        if active is None or not channel.group or channel.group not in active.visible_groups:
            return
        self._states.get(self.player)["group"] = channel.group
        self._states.save()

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
        """Label -> channel for the channel select (current group, capped). The channel
        playing is added at the end when the list leaves it out (another category, or past
        the cap), so the dropdown always shows it."""
        active = self.active
        playing = self.now_playing
        key = (
            id(active.data) if active else 0,
            f"{active.playlist_id if active else ''}/{self.group}",
            tuple(self.favorite_names()) if self.group == FAVORITES_GROUP else (),
            id(playing),
        )
        if self._options_cache and self._options_cache[:4] == key:
            return self._options_cache[4]
        options: dict[str, Channel] = {}

        def add(ch: Channel) -> None:
            label = channel_label(ch)
            n = 2
            while label in options:
                label = f"{channel_label(ch)} ({n})"
                n += 1
            options[label] = ch

        channels = self.current_channels
        for ch in channels[:MAX_SELECT_OPTIONS]:
            add(ch)
        if playing is not None and not any(ch is playing for ch in options.values()):
            add(playing)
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
        retry: bool = False,
        recall: bool = False,
        check: bool = True,
    ) -> None:
        """Tune the TV. A channel from another of its playlists makes that one active.
        `recall`: it's the channel watched before (apps with a previous-channel key use it).

        Fires iptv_manager_channel_changed afterwards (with the caller's context, so the
        logbook and automations know which user or automation started it).

        Tunes of one TV run one at a time; a repeat of the channel just tuned (within
        REPEAT_WINDOW seconds of that tune finishing) is dropped.

        With the playlist's *Check channels* setting on (and `check`), the channel's stream is
        tried at the provider first; a channel that isn't working raises ChannelDown (with
        similar channels to try) and the TV isn't touched.
        """
        await async_check(self, self._data.limits, channel, source, context)
        async with self._tune_lock:
            await self._async_play_locked(
                channel, playlist, method, app_package, source, context, retry, recall, check
            )

    @staticmethod
    def _tune_key(channel: Channel) -> tuple[Any, ...]:
        return (channel.url, channel.number, channel.name)

    def _is_repeat(self, channel: Channel) -> bool:
        """The channel was just tuned (and is still what's playing)."""
        if self._last_tune is None or self.now_playing is None:
            return False
        key, done = self._last_tune
        return (
            key == self._tune_key(channel) == self._tune_key(self.now_playing)
            and time.monotonic() - done < REPEAT_WINDOW
        )

    async def _async_play_locked(
        self,
        channel: Channel,
        playlist: PlaylistCoordinator | None,
        method: str | None,
        app_package: str | None,
        source: str,
        context: Context | None,
        retry: bool = False,
        recall: bool = False,
        check: bool = True,
    ) -> None:
        if self._is_repeat(channel):
            _LOGGER.debug("%s: %s was just tuned, repeat request dropped", self.name, channel.number)
            return
        previous, previous_pool = self.now_playing, self.active
        package = self.default_app if app_package is None else app_package
        app = None if package in (None, "", APP_NONE) else get_app(package)
        play_method = method or self.settings.get(CONF_PLAY_METHOD, METHOD_AUTO)
        channel, playlist = self._for_app_playlist(channel, playlist, app, play_method)
        # Before waking the TV: a channel that isn't working at the provider isn't tuned.
        # (Not for the app's own previous channel or a retune: that channel just played.)
        if check and not recall and not retry:
            pool = playlist or self.active
            if (reason := await self._async_down_reason(channel, pool, source, context)) is not None:
                raise ChannelDown(self._down_message(channel, pool, reason))
        try:
            await self.async_wake()
        except HomeAssistantError as err:
            _LOGGER.warning("%s: wake before tuning failed: %s", self.name, err)
        self._tune_gen += 1
        since = self.app_watch.own_tune()
        await async_play_on_player(
            self.hass,
            self.player,
            self._with_app_number(channel, app),
            play_method,
            app,
            float(self.settings.get(CONF_APP_LAUNCH_DELAY, DEFAULT_APP_LAUNCH_DELAY)),
            pool.data if (pool := playlist or self.active) is not None else None,
            recall,
        )
        self._remember_last(previous, previous_pool, channel)
        if playlist is not None:
            self.set_active(playlist)
        self.now_playing = channel
        if source != SOURCE_STEP:
            self._follow_group(channel)
        self._last_tune = (self._tune_key(channel), time.monotonic())
        self.async_update_listeners()
        await self._async_fire_changed(channel, previous, source, context)
        if self._checks_tune(app, play_method):
            self._start_tune_check(channel, playlist, since, source, context, retry)
        elif self._checks_link_tune(app, play_method):
            self.hass.async_create_background_task(
                self._async_check_link_tune(channel, playlist, self._tune_gen),
                f"iptv_manager check tune {self.player}",
            )

    async def _async_down_reason(
        self,
        channel: Channel,
        pool: PlaylistCoordinator | None,
        source: str,
        context: Context | None,
    ) -> str | None:
        """Why the channel isn't working at the provider, or None (it works, or the check is
        off or couldn't tell). A channel found down fires iptv_manager_channel_down."""
        if pool is None or not pool.checks_channels or not channel.url:
            return None
        probe = await pool.async_check_channel(channel)
        if probe.state != streamcheck.DOWN:
            return None
        _LOGGER.info(
            "%s: not tuning %s (%s): it isn't working at the provider: %s",
            self.name, channel.number, channel.name, probe.reason,
        )
        user_id = context.user_id if context else None
        self.hass.bus.async_fire(
            EVENT_CHANNEL_DOWN,
            {
                "entity_id": self.player,
                "tv": self.name,
                "channel": channel.name,
                "number": channel.number,
                "group": channel.group,
                "playlist": pool.title,
                "playlist_id": pool.playlist_id,
                "reason": probe.reason,
                "similar": [ch.name for ch in pool.similar_channels(channel)],
                "source": source,
                "user_id": user_id,
            },
            context=context,
        )
        return probe.reason

    @staticmethod
    def _down_message(channel: Channel, pool: PlaylistCoordinator | None, reason: str) -> str:
        text = f"{channel.name} isn't working at the provider right now: {reason}."
        if pool is not None and (others := pool.similar_channels(channel)):
            text += " Try " + " or ".join(ch.name for ch in others) + "."
        return text

    def _with_app_number(self, channel: Channel, app: IPTVApp | None) -> Channel:
        """The channel with the app's own number, when the TV's settings give it one."""
        if app is not None and app.numbers != NUMBERS_PLAYLIST:
            return channel  # tuned by category or name: numbers aren't typed
        number = app_number(self.settings.get(CONF_APP_NUMBERS), channel)
        if number is None or number == channel.number:
            return channel
        _LOGGER.debug("%s: %s is number %s in the app", self.name, channel.name, number)
        return replace(channel, number=number)

    def _checks_tune(self, app: IPTVApp | None, method: str) -> bool:
        """The number typed can be checked: the TV's own app logs its tunes (TvLok, ADB)."""
        return (
            app is not None
            and app.package == self.default_app
            and app.numbers == NUMBERS_PLAYLIST
            and self.follows_app
            and resolve_method(self.hass, self.player, method, app) == METHOD_CHANNEL_NUMBER
        )

    def _checks_link_tune(self, app: IPTVApp | None, method: str) -> bool:
        """The channel opened from a link can be checked: the TV's own app reports the stream
        id it plays (IPTV Deck 1.14+, ADB)."""
        return (
            app is not None
            and app.id_link
            and app.package == self.default_app
            and self.follows_app
            and resolve_method(self.hass, self.player, method, app) == METHOD_CHANNEL_NUMBER
        )

    async def _async_check_link_tune(
        self, channel: Channel, playlist: PlaylistCoordinator | None, gen: int
    ) -> None:
        """Check the app plays the channel opened from its link (by stream id). A miss is
        logged; the follow watcher then shows what the app really plays."""
        expected = xtream_stream_id(channel.url)
        if expected is None:
            return  # opened by tvg-id or by name: nothing to compare
        seen = await self.app_watch.async_confirm_stream(expected, ID_LINK_WAIT)
        if gen != self._tune_gen:
            return  # another tune (or a change in the app) came since
        asked = f"{channel.number} {channel.name}"
        app_name = self.default_app_name or "The app"
        self._note_seen_stream(seen)
        if seen == expected:
            self.last_tune_check = f"{asked}: confirmed"
            _LOGGER.debug("%s: %s confirmed %s", self.name, app_name, asked)
            return
        if seen is None:
            self.last_tune_check = f"{asked}: the app reported no channel within {ID_LINK_WAIT:.0f} s"
            _LOGGER.debug("%s: %s reported no channel after tuning %s", self.name, app_name, asked)
            return
        pool = playlist or self.active
        played = pool.channel_by_stream_id(seen) if pool is not None else None
        got = f"{played.number} {played.name}" if played is not None else f"stream {seen}"
        self.last_tune_check = f"{asked}: the app played {got}"
        _LOGGER.warning(
            "%s: %s didn't play %s (stream %s) within %.0f s; it plays %s. It may not have this "
            "channel (refresh the playlist in %s), the profile watching may not be allowed to "
            "see it, or it may be asking who is watching",
            self.name, app_name, asked, expected, ID_LINK_WAIT, got, app_name,
        )

    @callback
    def _start_tune_check(
        self,
        channel: Channel,
        playlist: PlaylistCoordinator | None,
        since: float,
        source: str,
        context: Context | None,
        retry: bool,
    ) -> None:
        self.hass.async_create_background_task(
            self._async_check_tune(channel, playlist, since, source, context, retry, self._tune_gen),
            f"iptv_manager check tune {self.player}",
        )

    async def _async_check_tune(
        self,
        channel: Channel,
        playlist: PlaylistCoordinator | None,
        since: float,
        source: str,
        context: Context | None,
        retry: bool,
        gen: int,
    ) -> None:
        """Check the app opened the channel asked for; if not, refresh and tune it again."""
        expected = xtream_stream_id(channel.url)
        if expected is None:
            return
        seen, new = await self.app_watch.async_confirm(since, TUNE_CHECK_WAIT)
        if gen != self._tune_gen:
            return  # another tune (or a change in the app) came since
        asked = f"{channel.number} {channel.name}"
        tuned_from = playlist or self.active
        # A new channel is what the app plays now; an old one only says what it played last
        # (maybe minutes ago), so it names the likely cause without being recorded.
        seen_pool = self._note_seen_stream(seen) if new else self._pool_of_stream(seen)
        if not new and seen == expected:
            self.last_tune_check = f"{asked}: confirmed (already playing)"
            _LOGGER.debug("%s: the app was already on %s", self.name, asked)
            return
        if not new:
            app_name = self.default_app_name or "The app"
            if seen_pool is not None and tuned_from is not None and seen_pool is not tuned_from:
                self.last_tune_check = (
                    f"{asked}: the app showed no channel within {TUNE_CHECK_WAIT} s; it plays "
                    f"from {seen_pool.title}, the number was from {tuned_from.title}"
                )
                _LOGGER.warning(
                    "%s: %s showed no channel within %s s of tuning %s from %s: it is playing "
                    "from %s, where that number is another channel or none. %s",
                    self.name, app_name, TUNE_CHECK_WAIT, asked, tuned_from.title, seen_pool.title,
                    "IPTV Manager now uses " + seen_pool.title + "; tune again"
                    if self.follows_app_playlist else
                    "Switch the TV's IPTV Manager playlist to " + seen_pool.title,
                )
                return
            self.last_tune_check = f"{asked}: the app showed no channel within {TUNE_CHECK_WAIT} s"
            _LOGGER.info(
                "%s: %s showed no channel within %s s of tuning %s. The app may be on another "
                "playlist than %s, or (a channel copied into a custom group can have its own "
                "number) add it under App channel numbers in the TV's settings",
                self.name, app_name, TUNE_CHECK_WAIT, asked,
                tuned_from.title if tuned_from is not None else "IPTV Manager's",
            )
            return
        if seen == expected:
            self.last_tune_check = f"{asked}: confirmed"
            _LOGGER.debug("%s: the app confirmed %s", self.name, asked)
            return
        app_name = self.default_app_name or "The app"
        if seen_pool is not None and tuned_from is not None and seen_pool is not tuned_from:
            played = seen_pool.channel_by_stream_id(seen)
            got = f"{played.number} {played.name}" if played is not None else f"stream {seen}"
            self.last_tune_check = f"{asked}: the app played {got} from {seen_pool.title}"
            _LOGGER.warning(
                "%s: %s played %s from %s after tuning %s from %s: the app is on another "
                "playlist. %s",
                self.name, app_name, got, seen_pool.title, asked, tuned_from.title,
                "IPTV Manager now uses " + seen_pool.title + "; tune again"
                if self.follows_app_playlist else
                "Switch the TV's IPTV Manager playlist to " + seen_pool.title,
            )
            return
        pool = tuned_from
        played = pool.channel_by_stream_id(seen) if pool is not None else None
        got = f"{played.number} {played.name}" if played is not None else f"stream {seen}"
        self.last_tune_check = f"{asked}: the app played {got}"
        if retry:
            _LOGGER.warning(
                "%s: %s still played %s after tuning %s again by its new number",
                self.name, app_name, got, asked,
            )
            return
        refreshed = False
        if pool is not None and (
            self._sync_refresh_at is None
            or time.monotonic() - self._sync_refresh_at > SYNC_REFRESH_GAP
        ):
            self._sync_refresh_at = time.monotonic()
            _LOGGER.info(
                "%s: %s played %s instead of %s; refreshing %s in case the provider "
                "renumbered channels",
                self.name, app_name, got, asked, pool.title,
            )
            await pool.async_refresh()
            refreshed = pool.problem is None
        if gen != self._tune_gen:
            return
        fresh = pool.channel_by_stream_id(expected) if pool is not None else None
        if fresh is not None and fresh.number != channel.number:
            _LOGGER.info(
                "%s: %s is now number %s (was %s): tuning it again",
                self.name, channel.name, fresh.number, channel.number,
            )
            self.last_tune_check = f"{asked}: renumbered to {fresh.number}, tuned again"
            await self.async_play(fresh, playlist, source=source, context=context, retry=True)
            return
        if fresh is None and refreshed:
            why = f"{channel.name} is no longer in {pool.title}"
        elif refreshed:
            why = (
                f"{pool.title} still gives it number {channel.number}, so {app_name}'s own "
                "playlist may be out of date (refresh it in the app), or something on screen "
                "took the number"
            )
        else:
            why = "the playlist couldn't be refreshed just now, so the numbers weren't checked"
        _LOGGER.warning("%s: %s played %s instead of %s: %s", self.name, app_name, got, asked, why)

    # ------------------------------------------------------- the app's own playlist
    @property
    def follows_app_playlist(self) -> bool:
        """TV setting: use the playlist the app was last seen playing from (default on)."""
        return bool(self.settings.get(CONF_FOLLOW_APP_PLAYLIST, True))

    @property
    def app_playlist(self) -> PlaylistCoordinator | None:
        """The playlist the IPTV app was last seen playing from (kept across restarts), if
        the TV still uses it and still has the same app."""
        seen = self._states.get(self.player).get("app_playlist")
        if not seen or seen.get("app") != self.default_app:
            return None
        return next((p for p in self.playlists if p.playlist_id == seen.get("id")), None)

    @property
    def playlist_mismatch(self) -> PlaylistCoordinator | None:
        """The app's playlist when it isn't the one IPTV Manager uses for this TV."""
        app_pool, active = self.app_playlist, self.active
        return app_pool if app_pool is not None and active is not None and app_pool is not active else None

    def _app_playlist_newer(self) -> bool:
        """The app was seen on its playlist after the last time someone chose one."""
        state = self._states.get(self.player)
        seen = state.get("app_playlist") or {}
        return float(seen.get("at", 0)) > float(state.get("active_by_user_at", 0))

    @callback
    def note_app_playlist(self, playlist: PlaylistCoordinator) -> None:
        """The app was seen playing a channel of `playlist`: remember it, and with Follow the
        app's playlist on, use it for this TV too."""
        if playlist not in self.playlists:
            return
        state = self._states.get(self.player)
        state["app_playlist"] = {"id": playlist.playlist_id, "app": self.default_app, "at": time.time()}
        self._states.save()
        if playlist is self.active:
            return
        if self.follows_app_playlist:
            _LOGGER.info(
                "%s: %s is playing from %s; IPTV Manager uses %s for this TV now too",
                self.name, self.default_app_name or "the app", playlist.title, playlist.title,
            )
            self.set_active(playlist)
        else:
            self.async_update_listeners()  # the TVs page shows the mismatch

    def _pool_of_stream(self, stream_id: str | None) -> PlaylistCoordinator | None:
        """Which of the TV's playlists has this stream id (the active one first)."""
        if not stream_id:
            return None
        active = self.active
        pools = [active, *(p for p in self.playlists if p is not active)] if active else self.playlists
        return next((p for p in pools if p.channel_by_stream_id(stream_id) is not None), None)

    def _note_seen_stream(self, stream_id: str | None) -> PlaylistCoordinator | None:
        """A stream id the app just showed: note its playlist (if one of the TV's has it)."""
        if (pool := self._pool_of_stream(stream_id)) is not None:
            self.note_app_playlist(pool)
        return pool

    def _for_app_playlist(
        self,
        channel: Channel,
        playlist: PlaylistCoordinator | None,
        app: IPTVApp | None,
        play_method: str,
    ) -> tuple[Channel, PlaylistCoordinator | None]:
        """The channel to tune in the playlist the app plays from, when that isn't the one
        asked for: apps that keep their own copy of a playlist (typed numbers, stream ids,
        links) can only open channels of it. Same name first, else the best name match.
        Not when someone chose a playlist after the app was last seen on its own."""
        if app is None or not self.follows_app_playlist:
            return channel, playlist
        target, app_pool = playlist or self.active, self.app_playlist
        if app_pool is None or target is None or app_pool is target or app_pool.data is None:
            return channel, playlist
        if not self._app_playlist_newer():
            return channel, playlist
        if resolve_method(self.hass, self.player, play_method, app) != METHOD_CHANNEL_NUMBER:
            return channel, playlist  # the stream link plays from any playlist
        same = app_pool.channel_by_name(channel.name) or app_pool.best_channel(channel.name)
        if same is None:
            _LOGGER.warning(
                "%s: %s plays from %s, which has no channel like %s; tuning it from %s anyway",
                self.name, self.default_app_name or "the app", app_pool.title, channel.name, target.title,
            )
            return channel, playlist
        _LOGGER.info(
            "%s: %s plays from %s: tuning %s %s there (asked: %s %s from %s)",
            self.name, self.default_app_name or "the app", app_pool.title, same.number, same.name,
            channel.number, channel.name, target.title,
        )
        return same, app_pool

    async def async_app_changed(self, channel: Channel, playlist: PlaylistCoordinator) -> None:
        """The IPTV app changed channel by itself (remote, its guide): follow it.

        Limits can't refuse this one (it is already playing); its watch time counts.
        """
        previous = self.now_playing
        self._tune_gen += 1  # a check of IPTV Manager's last tune is out of date now
        self._remember_last(previous, self.active, channel)
        self.note_app_playlist(playlist)
        self.now_playing = channel
        self._follow_group(channel)
        self.async_update_listeners()
        await self._async_fire_changed(channel, previous, SOURCE_APP, None)

    # ------------------------------------------------------------------- wake
    async def async_wake(self) -> bool:
        """Wake the TV before using it. Returns True if a wake was sent to the box.

        The volume device (TV / soundbar) first, if that option is on. Then the box when
        it's asleep: turn_on when Home Assistant still reaches it (off / standby), which is
        the power key, and the box then switches the TV on over HDMI-CEC; Wake-on-LAN (if a
        MAC is set) when it's unreachable or can't be turned on, then turn_on once it's back.
        After a wake, the box claims the TV's input again once the TV is up.
        """
        if self.wakes_volume_device:
            await self._async_wake_volume_device()
        if not self.is_asleep:
            return False
        woke = False
        if not self._can_turn_on() and (mac := self.wake_mac) is not None:
            await async_wake_on_lan(self.hass, mac)
            woke = True
            state = self.hass.states.get(self.player)
            if state is None or state.state in ("unavailable", "unknown"):
                # Home Assistant lost the box: wait for its integration to reconnect.
                await self._async_wait_until_reachable()
        if self._can_turn_on():
            await self.hass.services.async_call(
                "media_player", "turn_on", {"entity_id": self.player}, blocking=True
            )
            woke = True
            await self._async_wait_until_awake()
        if woke:
            self._schedule_reclaim_input()
        return woke

    @callback
    def _schedule_reclaim_input(self) -> None:
        """Have the box send HDMI-CEC One Touch Play again once the TV is up (ADB boxes only).

        The box announces itself as the TV's input when it wakes, but a TV that's still
        starting can miss that and come up on another input. One at a time: several tunes
        in a row wake the box once.
        """
        if player_platform(self.hass, self.player) != "androidtv":
            return
        if self._reclaim_task is not None and not self._reclaim_task.done():
            return
        self._reclaim_task = self.hass.async_create_background_task(
            self._async_reclaim_input(), f"iptv_manager reclaim input {self.name}"
        )

    async def _async_reclaim_input(self) -> None:
        tv = self.volume_player
        if tv is None:
            await asyncio.sleep(INPUT_NO_TV_WAIT)
        else:
            for _ in range(INPUT_TV_WAIT):
                state = self.hass.states.get(tv)
                if state is not None and state.state not in ASLEEP:
                    break
                await asyncio.sleep(1)
        await asyncio.sleep(INPUT_SETTLE)
        try:
            if await async_tv_chose_input(self.hass, self.player):
                # The TV switched to the box by itself. A second One Touch Play can leave a
                # Samsung's HDMI-CEC unresponsive (it then ignores the box's Standby).
                _LOGGER.debug("%s: the TV is already on the box's input", self.name)
                return
            await async_claim_input(self.hass, self.player)
        except HomeAssistantError as err:
            _LOGGER.warning("%s: couldn't switch the TV to the box's input: %s", self.name, err)

    def _can_turn_on(self) -> bool:
        """The box is reachable but off / in standby, and its player can turn it on."""
        state = self.hass.states.get(self.player)
        if state is None or state.state not in ("off", "standby"):
            return False
        return bool(int(state.attributes.get("supported_features", 0)) & MediaPlayerEntityFeature.TURN_ON)

    async def _async_wait_until_awake(self) -> None:
        """Give the box a few seconds to report it's on, so the app opens on a lit screen."""
        for _ in range(TURN_ON_WAIT):
            state = self.hass.states.get(self.player)
            if state is not None and state.state not in ASLEEP:
                return
            await asyncio.sleep(1)

    async def _async_wait_until_reachable(self) -> None:
        for _ in range(WAKE_WAIT):
            await asyncio.sleep(1)
            state = self.hass.states.get(self.player)
            if state is not None and state.state not in ("unavailable", "unknown"):
                return
        _LOGGER.warning("%s: still unreachable %d s after Wake-on-LAN", self.name, WAKE_WAIT)

    async def _async_wake_volume_device(self) -> None:
        """Switch the volume device on: turn_on if it supports it, else Wake-on-LAN to the
        MAC Home Assistant knows for it (a Samsung TV without a configured MAC, say)."""
        entity_id = self.volume_player
        if entity_id is None:
            return
        state = self.hass.states.get(entity_id)
        if state is not None and state.state not in ASLEEP:
            return
        features = int(state.attributes.get("supported_features", 0)) if state is not None else 0
        try:
            if state is not None and state.state != "unavailable" and features & MediaPlayerEntityFeature.TURN_ON:
                await self.hass.services.async_call(
                    "media_player", "turn_on", {"entity_id": entity_id}, blocking=True
                )
            elif (mac := device_mac(self.hass, entity_id)) is not None:
                await async_wake_on_lan(self.hass, mac)
            else:
                _LOGGER.warning("%s: can't switch on %s (no turn on, no MAC known)", self.name, entity_id)
        except HomeAssistantError as err:
            _LOGGER.warning("%s: couldn't switch on %s: %s", self.name, entity_id, err)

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
        self,
        delta: int,
        context: Context | None = None,
        on_channel: Callable[[Channel], None] | None = None,
    ) -> Channel | None:
        """Next (+1) or previous (-1) channel in the selected group.

        Worked out once the tune before it has finished, so quick presses each move on.
        `on_channel` hears the channel as soon as it is chosen, before it's tuned (TV groups
        start the other TVs on it then).
        """
        async with self._tune_lock:
            return await self._async_step_locked(delta, context, on_channel)

    async def _async_step_locked(
        self,
        delta: int,
        context: Context | None,
        on_channel: Callable[[Channel], None] | None = None,
    ) -> Channel | None:
        pool = self.current_channels
        if not pool:
            return None
        current = self.now_playing
        pos = next(
            (i for i, ch in enumerate(pool) if current and ch.url == current.url),
            -1 if delta > 0 else 0,
        )
        # Skip channels in groups a limit blocks for this user (e.g. adult in "All channels"),
        # and channels found down at the provider in the last half hour.
        limits = self._data.limits
        active = self.active
        channel = pool[(pos + delta) % len(pool)]
        tried = 0
        down: tuple[Channel, str] | None = None
        for step in range(1, len(pool) + 1):
            candidate = pool[(pos + delta * step) % len(pool)]
            if channel_blocked(self, limits, candidate, SOURCE_STEP, context):
                continue
            if active is not None and active.checks_channels and active.is_down(candidate):
                continue
            channel = candidate
            # Time and daily limits (or nothing allowed at all) are refused here, with the reason.
            await async_check(self, limits, channel, SOURCE_STEP, context)
            reason = await self._async_down_reason(channel, active, SOURCE_STEP, context)
            if reason is None:
                down = None
                break
            down, tried = (channel, reason), tried + 1
            if tried >= STEP_DOWN_TRIES:
                break
        else:
            # Every channel is blocked or was found down lately: a limit's reason if there is
            # one, else the channel's own problem.
            await async_check(self, limits, channel, SOURCE_STEP, context)
            if down is None and active is not None and (why := active.down_reason(channel)):
                down = (channel, why)
        if down is not None:
            raise ChannelDown(self._down_message(down[0], active, down[1]))
        if on_channel is not None:
            on_channel(channel)
        await self._async_play_locked(channel, None, None, None, SOURCE_STEP, context, check=False)
        return channel
