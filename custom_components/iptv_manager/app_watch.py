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

from .models import Channel, xtream_stream_id
from .player import player_platform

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
APP_MEDIA_SESSIONS: set[str] = {"com.myiptvonline.implayer"}

_PACKAGE_RE = re.compile(r"^[\w.]+$")
_MARKER_RE = re.compile(r"^[\w .:=-]+$")
_EPOCH_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s")
_NOW_RE = re.compile(r"^now=(\d+)\s*$", re.MULTILINE)


def can_follow(hass: HomeAssistant, player: str, package: str | None) -> bool:
    """The TV is on Android TV (ADB) and its IPTV app logs its tunes or reports them to the
    media session."""
    return (
        bool(package)
        and (package in APP_TUNE_LOGS or package in APP_MEDIA_SESSIONS)
        and player_platform(hass, player) == "androidtv"
    )


def session_command(package: str) -> str:
    """Shell command: the app's media session lines (state, description), links removed."""
    if not _PACKAGE_RE.match(package):
        raise ValueError("unsafe package")
    return (
        f"dumpsys media_session | grep -A 30 'package={package}' "
        "| grep -E 'state=PlaybackState|description=' | head -n 4"
        " | sed -E 's#[a-zA-Z]+://[^ ,]*#<link>#g'"
    )


_STATE_RE = re.compile(r"state=PlaybackState \{state=(\w+)\((\d+)\)")
_DESCRIPTION_RE = re.compile(r"description=(.*)$")


def parse_session(output: str) -> tuple[str | None, bool]:
    """(the session's title, playing) from session_command output. Android prints the
    description as "<title>, <subtitle>, <description>"; the title is the channel name."""
    title: str | None = None
    playing = False
    for line in output.splitlines():
        if (state := _STATE_RE.search(line)) and state.group(2) == "3":  # STATE_PLAYING
            playing = True
        if title is None and (desc := _DESCRIPTION_RE.search(line)):
            text = desc.group(1).strip()
            parts = text.rsplit(", ", 2) if text.count(", ") >= 2 else [text]
            name = parts[0].strip()
            if name and name != "null":
                title = name
    return title, playing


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
        state = self.hass.states.get(self.tv.player)
        if state is None or state.state in ("off", "standby", "unavailable", "unknown"):
            return
        if state.attributes.get("app_id") != self.tv.default_app:
            return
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
                {"entity_id": self.tv.player, "command": tune_command(package)},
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
        """Media session apps (iMPlayer): follow the channel name the app reports."""
        async with asyncio.timeout(TIMEOUT):
            response = await self.hass.services.async_call(
                "androidtv",
                "adb_command",
                {"entity_id": self.tv.player, "command": session_command(package)},
                blocking=True,
                return_response=True,
            )
        output = ""
        if isinstance(response, dict):
            output = str((response.get(self.tv.player) or {}).get("adb_response") or "")
        name, playing = parse_session(output)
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

    async def _async_check_once(self) -> None:
        if (package := self.tv.default_app) in APP_MEDIA_SESSIONS:
            await self._async_check_session(package)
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
