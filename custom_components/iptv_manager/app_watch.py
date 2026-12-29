"""Follow channel changes made inside the IPTV app (Android TV ADB devices only).

Android has no shared "current channel" that IPTV apps fill in, but some apps write each
tune to the system log. TvLok logs

    PlaybackLifecycle: FIRST_FRAME source=<its playlist id>:live:<Xtream stream id>

when a channel's first picture shows, for the remote's channel keys, its guide and number
entry alike. The stream id is also in IPTV Manager's stored stream link, so it names exactly
one channel. Every POLL the device is asked for its last few such lines. The device filters
the log and strips links (they hold the login) before anything is sent back.

Quick channel surfing logs every channel passed, so a tune only counts once it has played
for SETTLE seconds.

The same lines confirm IPTV Manager's own tunes (async_confirm): the first channel the app
shows after a tune is the one the typed number opened.

Apps that log nothing but report the channel playing to Android's media session (iMPlayer
puts the channel name in the session's description) are followed by name instead: the
name must be the same on two looks in a row (so surfing past channels doesn't count), and
is looked up exactly in the TV's playlists.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
import re
import time
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval

from .discovery import KNOWN_APPS
from .models import Channel, xtream_stream_id
from .player import (
    front_guard,
    now_playing_command,
    parse_now_playing,
    parse_session,
    player_platform,
    session_command,
)

if TYPE_CHECKING:
    from .coordinator import PlaylistCoordinator
    from .tv import TV

_LOGGER = logging.getLogger(__name__)

POLL = timedelta(seconds=15)
SETTLE = 8  # seconds a channel must play before it counts as watched
TIMEOUT = 10
CONFIRM_POLL = 2  # seconds between looks while confirming a tune

# package -> (text that marks a tune line, for grep -F on the device; stream id pattern)
APP_TUNE_LOGS: dict[str, tuple[str, re.Pattern[str]]] = {
    "com.tvlok.app": ("FIRST_FRAME source=", re.compile(r":live:(\d+)\b")),
}

# Apps followed through the media session (channel name), not their log.
# TiviMate reports it from 6.0 on; before, its watch finds nothing.
APP_MEDIA_SESSIONS: set[str] = {
    "com.myiptvonline.implayer", "com.smartwave.wavetvplayer", "ar.tvplayer.tv", "com.nuvio.livetv"
}

# Apps followed through their now-playing provider (the stream id playing): IPTV Deck 1.14+.
# Earlier versions have none: the read finds nothing.
APP_NOW_PLAYING: set[str] = {"com.mistykuu.iptvdeck"}

_PACKAGE_RE = re.compile(r"^[\w.]+$")
_MARKER_RE = re.compile(r"^[\w .:=-]+$")
_EPOCH_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s")
_NOW_RE = re.compile(r"^now=(\d+)\s*$", re.MULTILINE)


def can_follow(hass: HomeAssistant, player: str, package: str | None) -> bool:
    """The TV is on Android TV (ADB) and its IPTV app logs its tunes or reports them (media
    session, now-playing provider)."""
    return (
        bool(package)
        and (package in APP_TUNE_LOGS or package in APP_MEDIA_SESSIONS or package in APP_NOW_PLAYING)
        and player_platform(hass, player) == "androidtv"
    )


def tune_command(package: str) -> str:
    """Shell command: the app's last tune lines (links removed) and the device's clock."""
    marker, _ = APP_TUNE_LOGS[package]
    if not _PACKAGE_RE.match(package) or not _MARKER_RE.match(marker):
        raise ValueError("unsafe package or marker")
    return (
        f"p=$(pidof -s {package}) && logcat -d -v epoch --pid=$p | grep -F '{marker}' | tail -n 3"
        " | sed -E 's#[a-zA-Z]+://[^ ]*#<link>#g'; echo now=$(date +%s)"
    )


def parse_tunes(package: str, output: str) -> tuple[list[tuple[float, str]], float | None]:
    """([(device time, stream id)] oldest first, device clock now) from tune_command output."""
    _, id_re = APP_TUNE_LOGS[package]
    tunes: list[tuple[float, str]] = []
    for line in output.splitlines():
        if (when := _EPOCH_RE.match(line)) and (sid := id_re.search(line)):
            tunes.append((float(when.group(1)), sid.group(1)))
    now = _NOW_RE.search(output)
    return tunes, float(now.group(1)) if now else None


class AppChannelWatcher:
    """Polls one TV's IPTV app and tells the TV when the app changed channel itself."""

    def __init__(self, tv: TV) -> None:
        self.tv = tv
        self.hass = tv.hass
        self._busy = False
        self._ignore_before = 0.0  # Home Assistant time of IPTV Manager's own last tune
        self._seen: tuple[float, str] | None = None
        self._session_name: str | None = None  # media session apps: the name seen last time
        self.last_seen: str | None = None  # for diagnostics: "<stream id> at <time>"

    @callback
    def async_start(self) -> CALLBACK_TYPE:
        return async_track_time_interval(self.hass, self._on_tick, POLL)

    @callback
    def own_tune(self) -> float:
        """IPTV Manager is tuning: tune lines from before now are out of date. Returns now."""
        self._ignore_before = time.time()
        return self._ignore_before

    async def async_confirm(self, since: float, wait: float) -> tuple[str | None, bool]:
        """(stream id, new): the first channel the app showed after `since` (Home Assistant
        time), waiting up to `wait` seconds for it, with new=True. If it showed none, the
        last channel it showed before (the app logs nothing when asked for the channel it is
        already on) with new=False, or (None, False)."""
        deadline = time.monotonic() + wait
        latest: str | None = None
        self._busy = True  # the regular poll would read the same lines meanwhile
        try:
            while True:
                await asyncio.sleep(CONFIRM_POLL)
                try:
                    tunes = await self._async_read()
                except Exception as err:  # noqa: BLE001 - ADB busy: try again
                    _LOGGER.debug("%s: could not read the app's channel: %r", self.tv.name, err)
                    tunes = []
                for when, stream_id in tunes:
                    if when >= since - 1:
                        return stream_id, True
                if tunes:
                    latest = tunes[-1][1]
                if time.monotonic() >= deadline:
                    return latest, False
        finally:
            self._busy = False

    @callback
    def _on_tick(self, _now: Any) -> None:
        if self._busy or not self.tv.follows_app:
            return
        if self.tv.tuning:
            return  # IPTV Manager is changing channel: leave it the ADB connection
        state = self.hass.states.get(self.tv.player)
        if state is None or state.state in ("off", "standby", "unavailable", "unknown"):
            return
        if not self.tv.default_app:
            return
        # Whether the app is in front is checked on the device, in the same ADB call
        # (front_guard): the integration's app_id lags behind app changes.
        self._busy = True
        self.hass.async_create_background_task(self._async_check(), f"iptv_manager follow {self.tv.player}")

    async def _async_check(self) -> None:
        try:
            await self._async_check_once()
        except Exception as err:  # noqa: BLE001 - device asleep, ADB busy...
            _LOGGER.debug("%s: could not read the app's channel: %r", self.tv.name, err)
        finally:
            self._busy = False

    async def _async_read(self) -> list[tuple[float, str]]:
        """The app's last tunes as [(Home Assistant time, stream id)], oldest first."""
        package = self.tv.default_app
        if package is None or package not in APP_TUNE_LOGS:
            return []
        async with asyncio.timeout(TIMEOUT):
            response = await self.hass.services.async_call(
                "androidtv",
                "adb_command",
                {"entity_id": self.tv.player, "command": front_guard(package, tune_command(package))},
                blocking=True,
                return_response=True,
            )
        output = ""
        if isinstance(response, dict):
            output = str((response.get(self.tv.player) or {}).get("adb_response") or "")
        tunes, device_now = parse_tunes(package, output)
        if device_now is None:
            return []
        # Device time -> Home Assistant time (the clocks may differ a little).
        offset = device_now - time.time()
        return [(logged - offset, stream_id) for logged, stream_id in tunes]

    async def _async_check_session(self, package: str) -> None:
        """Media session apps (iMPlayer, Waveo, TiviMate 6.0, Nuvio): follow the channel name the app reports."""
        async with asyncio.timeout(TIMEOUT):
            response = await self.hass.services.async_call(
                "androidtv",
                "adb_command",
                {"entity_id": self.tv.player, "command": front_guard(package, session_command(package))},
                blocking=True,
                return_response=True,
            )
        output = ""
        if isinstance(response, dict):
            output = str((response.get(self.tv.player) or {}).get("adb_response") or "")
        known = KNOWN_APPS.get(package)
        name, playing = parse_session(
            output,
            numbered=bool(known and known.session_numbered),
            subtitle=bool(known and known.session_subtitle),
        )
        if not playing or not name:
            self._session_name = None
            return
        self.last_seen = f"{name} at {time.strftime('%H:%M:%S')}"
        if name != self._session_name:
            self._session_name = name  # new: count it once it's still there next time
            return
        if self.tv.tuning:
            return  # IPTV Manager is changing channel itself right now
        current = self.tv.now_playing
        if current is not None and current.name == name:
            return
        found = self._find_name(name)
        if found is None:
            _LOGGER.debug("%s: the app plays %s, not a channel name in its playlists", self.tv.name, name)
            return
        playlist, channel = found
        _LOGGER.debug("%s: the app changed to %s %s", self.tv.name, channel.number, channel.name)
        await self.tv.async_app_changed(channel, playlist)

    def _find_name(self, name: str) -> tuple[PlaylistCoordinator, Channel] | None:
        """The channel with exactly this name: in the active playlist, else another one."""
        active = self.tv.active
        playlists = self.tv.playlists
        if active is not None:
            playlists = [active, *(p for p in playlists if p is not active)]
        for playlist in playlists:
            if (channel := playlist.channel_by_name(name)) is not None:
                return playlist, channel
        return None

    async def _async_now_playing(self, package: str, guard: bool = True) -> tuple[str | None, str | None, str | None]:
        """(stream id, state, title) the app's now-playing provider gives; with `guard`, only
        while the app is in front."""
        command = now_playing_command(package)
        async with asyncio.timeout(TIMEOUT):
            response = await self.hass.services.async_call(
                "androidtv",
                "adb_command",
                {"entity_id": self.tv.player, "command": front_guard(package, command) if guard else command},
                blocking=True,
                return_response=True,
            )
        output = ""
        if isinstance(response, dict):
            output = str((response.get(self.tv.player) or {}).get("adb_response") or "")
        return parse_now_playing(output)

    async def async_confirm_stream(self, expected: str, wait: float) -> str | None:
        """Now-playing apps (IPTV Deck): read the stream id the app plays until it is
        `expected`, for up to `wait` seconds. Returns the last stream id seen (None: the app
        reported none, e.g. IPTV Deck before 1.14)."""
        package = self.tv.default_app
        if package is None or package not in APP_NOW_PLAYING:
            return None
        deadline = time.monotonic() + wait
        latest: str | None = None
        self._busy = True  # the regular poll would read the same thing meanwhile
        try:
            while True:
                await asyncio.sleep(CONFIRM_POLL)
                try:
                    # Not guarded: on a cold start the app isn't in front yet.
                    seen, _, _ = await self._async_now_playing(package, guard=False)
                except Exception as err:  # noqa: BLE001 - ADB busy: try again
                    _LOGGER.debug("%s: could not read the app's channel: %r", self.tv.name, err)
                    seen = None
                if seen is not None:
                    latest = seen
                    if seen == expected:
                        return seen
                if time.monotonic() >= deadline:
                    return latest
        finally:
            self._busy = False

    async def _async_check_now_playing(self, package: str) -> None:
        """Now-playing apps (IPTV Deck): follow the stream id the app reports."""
        stream_id, state, title = await self._async_now_playing(package)
        if state != "playing" or not stream_id:
            self._session_name = None
            return
        self.last_seen = f"{stream_id} ({title}) at {time.strftime('%H:%M:%S')}"
        if stream_id != self._session_name:
            self._session_name = stream_id  # new: count it once it's still there next time
            return
        if self.tv.tuning:
            return  # IPTV Manager is changing channel itself right now
        current = self.tv.now_playing
        if current is not None and xtream_stream_id(current.url) == stream_id:
            return
        found = self._find(stream_id)
        if found is None:
            _LOGGER.debug("%s: the app plays stream %s (%s), not in its playlists", self.tv.name, stream_id, title)
            return
        playlist, channel = found
        _LOGGER.debug("%s: the app changed to %s %s", self.tv.name, channel.number, channel.name)
        await self.tv.async_app_changed(channel, playlist)

    async def _async_check_once(self) -> None:
        if (package := self.tv.default_app) in APP_MEDIA_SESSIONS:
            await self._async_check_session(package)
            return
        if package in APP_NOW_PLAYING:
            await self._async_check_now_playing(package)
            return
        tunes = await self._async_read()
        if not tunes:
            return
        when, stream_id = tunes[-1]
        self.last_seen = f"{stream_id} at {time.strftime('%H:%M:%S', time.localtime(when))}"
        if when < self._ignore_before - 1:
            return  # from before IPTV Manager's own tune; that one hasn't shown yet
        if time.time() - when < SETTLE:
            return  # just tuned, maybe surfing: look again next time
        if self._seen is not None and self._seen[1] == stream_id and abs(self._seen[0] - when) < 3:
            return
        self._seen = (when, stream_id)
        current = self.tv.now_playing
        if current is not None and xtream_stream_id(current.url) == stream_id:
            return
        found = self._find(stream_id)
        if found is None:
            _LOGGER.debug("%s: the app plays stream %s, not in its playlists", self.tv.name, stream_id)
            return
        playlist, channel = found
        _LOGGER.debug("%s: the app changed to %s %s", self.tv.name, channel.number, channel.name)
        await self.tv.async_app_changed(channel, playlist)

    def _find(self, stream_id: str) -> tuple[PlaylistCoordinator, Channel] | None:
        """The channel with this stream id: in the active playlist, else another of the TV's."""
        active = self.tv.active
        playlists = self.tv.playlists
        if active is not None:
            playlists = [active, *(p for p in playlists if p is not active)]
        for playlist in playlists:
            if (channel := playlist.channel_by_stream_id(stream_id)) is not None:
                return playlist, channel
        return None
