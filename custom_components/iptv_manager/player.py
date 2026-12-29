"""Send a channel to a media player."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import html
import logging
import re
import shlex
import socket
import time
from urllib.parse import quote

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .const import (
    METHOD_ANDROID_INTENT,
    METHOD_AUTO,
    METHOD_CHANNEL_NUMBER,
    METHOD_STREAM,
    VOLUME_KEYS,
)
from .discovery import (
    ANDROID_PLATFORMS,
    NUMBERS_GROUP,
    NUMBERS_GROUP_BLIND,
    NUMBERS_GROUP_GUIDE,
    NUMBERS_GROUP_SIDEBAR,
    NUMBERS_LINK,
    NUMBERS_NAME,
    IPTVApp,
    app_display_name,
    match_roku_app,
)
from .models import Channel, Playlist, xtream_stream_id

_LOGGER = logging.getLogger(__name__)

# Integrations whose play_media wants a real MIME type rather than "video".
MIME_PLATFORMS = {"cast", "dlna_dmr", "upnp"}

ROKU = "roku"
# Android key names -> Roku remote commands (python-rokuecp VALID_REMOTE_KEYS).
# Roku has no digit, settings or long-press keys.
ROKU_KEYS = {
    "DPAD_UP": "up",
    "DPAD_DOWN": "down",
    "DPAD_LEFT": "left",
    "DPAD_RIGHT": "right",
    "DPAD_CENTER": "select",
    "ENTER": "enter",
    "BACK": "back",
    "DEL": "backspace",
    "HOME": "home",
    "MEDIA_PLAY_PAUSE": "play",
    "MEDIA_PLAY": "play",
    "MEDIA_PAUSE": "play",
    "MEDIA_REWIND": "reverse",
    "MEDIA_FAST_FORWARD": "forward",
    "MEDIA_SKIP_BACKWARD": "replay",
    "MENU": "info",  # the * (options) key
    "INFO": "info",
    "SEARCH": "search",
    "ASSIST": "search",
    "VOLUME_UP": "volume_up",
    "VOLUME_DOWN": "volume_down",
    "VOLUME_MUTE": "volume_mute",
    "POWER": "power",
    "CHANNEL_UP": "channel_up",
    "CHANNEL_DOWN": "channel_down",
    "TV_INPUT": "input_tuner",
}

APPLE_TV = "apple_tv"
# Android key names -> Apple TV remote commands (pyatv RemoteControl names, sent through
# the Apple TV integration's remote.send_command). On the Siri Remote, Back is "menu" and
# the TV button is "home". Apple TV has no digit, mute or search keys. POWER is handled
# separately (wakeup / suspend). Not tested on hardware.
APPLE_TV_KEYS = {
    "DPAD_UP": "up",
    "DPAD_DOWN": "down",
    "DPAD_LEFT": "left",
    "DPAD_RIGHT": "right",
    "DPAD_CENTER": "select",
    "ENTER": "select",
    "BACK": "menu",
    "HOME": "home",
    "MENU": "top_menu",
    "MEDIA_PLAY_PAUSE": "play_pause",
    "MEDIA_PLAY": "play",
    "MEDIA_PAUSE": "pause",
    "MEDIA_STOP": "stop",
    "MEDIA_NEXT": "next",
    "MEDIA_PREVIOUS": "previous",
    "MEDIA_FAST_FORWARD": "skip_forward",
    "MEDIA_REWIND": "skip_backward",
    "MEDIA_SKIP_BACKWARD": "skip_backward",
    "VOLUME_UP": "volume_up",
    "VOLUME_DOWN": "volume_down",
    "CHANNEL_UP": "channel_up",
    "CHANNEL_DOWN": "channel_down",
    "SLEEP": "suspend",
    "WAKEUP": "wakeup",
}
# Apple TV commands that take a long press (pyatv InputAction.Hold).
APPLE_TV_HOLD = {"up", "down", "left", "right", "select", "menu", "home"}

# Xtream live link ".../live/<user>/<pass>/<id>.ts": the same server also serves HLS.
_XTREAM_TS = re.compile(r"(/live/[^/?#]+/[^/?#]+/[^/?#]+)\.ts(?=$|[?#])", re.IGNORECASE)
_ROKU_FILE_FORMATS = (".mp4", ".mkv", ".m4v")


def roku_stream_url(url: str) -> str | None:
    """A link Roku's player can open (HLS / MP4 / MKV), or None if there's none."""
    path = url.split("?", 1)[0].lower()
    if path.endswith(".m3u8") or path.endswith(_ROKU_FILE_FORMATS):
        return url
    if _XTREAM_TS.search(url):
        return _XTREAM_TS.sub(r"\1.m3u8", url, count=1)
    return None


def player_platform(hass: HomeAssistant, entity_id: str) -> str | None:
    """Return the integration that owns a media player entity."""
    entry = er.async_get(hass).async_get(entity_id)
    return entry.platform if entry else None


def resolve_method(
    hass: HomeAssistant, entity_id: str, method: str, app: IPTVApp | None = None
) -> str:
    """Turn 'auto' into a concrete method for this player."""
    if method != METHOD_AUTO:
        return method
    platform = player_platform(hass, entity_id)
    if platform in ANDROID_PLATFORMS:
        if app is not None:
            # IPTV apps (TiviMate, ...) tune by number; video players take the URL.
            return app.mode
        return METHOD_CHANNEL_NUMBER if platform == "androidtv_remote" else METHOD_ANDROID_INTENT
    return METHOD_STREAM


async def async_play_on_player(
    hass: HomeAssistant,
    entity_id: str,
    channel: Channel,
    method: str,
    app: IPTVApp | None = None,
    launch_delay: float = 6,
    playlist: Playlist | None = None,
    recall: bool = False,
) -> None:
    """Play a channel on a media player using the given method.

    `playlist` (the channel's) is needed by apps that number channels inside each group.
    `recall`: the channel is the one watched before ("last channel"); apps with a
    previous-channel key try that first.
    """
    method = resolve_method(hass, entity_id, method, app)
    platform = player_platform(hass, entity_id)
    _LOGGER.debug(
        "Playing '%s' (#%s) on %s via %s (app: %s)",
        channel.name,
        channel.number,
        entity_id,
        method,
        app.package if app else None,
    )

    if method == METHOD_STREAM and platform == ROKU:
        await _play_on_roku(hass, entity_id, channel)
        return

    if method == METHOD_STREAM and platform == APPLE_TV:
        await _play_on_apple_tv(hass, entity_id, channel)
        return

    if method == METHOD_STREAM:
        content_type = channel.mime_type if platform in MIME_PLATFORMS else "video"
        await _play_media(hass, entity_id, channel.url, content_type)
        return

    if method == METHOD_CHANNEL_NUMBER:
        if (
            platform == "androidtv"
            and app is not None
            and app.numbers == NUMBERS_LINK
            and playlist is not None
        ):
            # The link opens the app itself (and waits for its channels): no launch delay.
            await async_tune_via_link(hass, entity_id, channel, playlist, app)
            return
        if (
            platform == "androidtv"
            and app is not None
            and app.numbers == NUMBERS_NAME
            and app.id_link
            and await async_tune_via_id_link(hass, entity_id, channel, app)
        ):
            return  # opened from its link (the link opens the app itself); else by name below
        if app is not None and platform in ANDROID_PLATFORMS:
            await _ensure_app_open(hass, entity_id, platform, app.package, launch_delay)
        if (
            platform == "androidtv"
            and app is not None
            and app.numbers == NUMBERS_GROUP
            and playlist is not None
        ):
            await async_tune_in_group(hass, entity_id, channel, playlist, app, recall)
            return
        if (
            platform == "androidtv"
            and app is not None
            and app.numbers == NUMBERS_GROUP_BLIND
            and playlist is not None
        ):
            await async_tune_blind(hass, entity_id, channel, playlist, app, recall)
            return
        if (
            platform == "androidtv"
            and app is not None
            and app.numbers == NUMBERS_GROUP_SIDEBAR
            and playlist is not None
        ):
            await async_tune_via_sidebar(hass, entity_id, channel, playlist, app, recall)
            return
        if (
            platform == "androidtv"
            and app is not None
            and app.numbers == NUMBERS_GROUP_GUIDE
            and playlist is not None
        ):
            await async_tune_via_guide(hass, entity_id, channel, playlist, app)
            return
        if platform == "androidtv" and app is not None and app.numbers == NUMBERS_NAME:
            # IPTV Deck: ask for the channel by name; its typed numbers aren't reliable.
            if playlist is not None and (pick := search_pick(playlist, channel.name)) is not None:
                if pick.index != channel.index:
                    _LOGGER.warning(
                        "%s will probably open '%s' (%s) instead of '%s' (%s): it plays the "
                        "first channel whose name starts with the name asked for, in its group "
                        "order, and this can only be changed in %s",
                        app.name,
                        pick.name,
                        pick.group,
                        channel.name,
                        channel.group,
                        app.name,
                    )
            await _adb(hass, entity_id, play_from_search_command(app.package, channel.name))
            return
        digits = str(channel.number)
        if app is not None and app.max_digits and len(digits) > app.max_digits:
            _LOGGER.warning(
                "%s takes channel numbers up to %s digits, so #%s may open another channel; "
                "with the Android TV (ADB) integration it is tuned by name instead",
                app.name,
                app.max_digits,
                digits,
            )
        if platform == "androidtv":
            keys = " ".join(f"KEYCODE_{d}" for d in digits)
            await _adb(hass, entity_id, f"input keyevent {keys}")
        else:
            # androidtv_remote, Kodi PVR, Roku, many TVs accept media type "channel".
            await _play_media(hass, entity_id, digits, "channel")
        return

    if method == METHOD_ANDROID_INTENT:
        if platform == "androidtv":
            # The URL and package go into an ADB shell command: refuse shell syntax.
            if re.search(r'["`$\\\s]', channel.url):
                raise HomeAssistantError(f"Stream URL of '{channel.name}' contains unsafe characters")
            cmd = f'am start -a android.intent.action.VIEW -d "{channel.url}" -t "video/*"'
            if app is not None:
                if not re.fullmatch(r"[\w.]+", app.package):
                    raise ServiceValidationError(f"Invalid Android package name: {app.package}")
                if app.player_activity is not None:
                    if not re.fullmatch(r"\.?[\w.]+", app.player_activity):
                        raise ServiceValidationError(f"Invalid activity name: {app.player_activity}")
                    cmd += f" -n {app.package}/{app.player_activity}"
                else:
                    cmd += f" -p {app.package}"
                if app.intent_extras:
                    if not re.fullmatch(r"(--e[iszb] [\w.]+ [\w.]+ ?)+", app.intent_extras):
                        raise ServiceValidationError(f"Invalid intent extras: {app.intent_extras}")
                    cmd += f" {app.intent_extras}"
            await _adb(hass, entity_id, cmd)
        elif platform == "androidtv_remote":
            # Launches the URL as a deep link; Android picks its default video app
            # (Android TV Remote cannot target a specific package).
            await _play_media(hass, entity_id, channel.url, "url")
        else:
            raise HomeAssistantError(
                f"{entity_id} is not an Android TV device; use the 'stream' method instead"
            )
        return

    raise HomeAssistantError(f"Unknown play method: {method}")


def search_pick(playlist: Playlist, name: str) -> Channel | None:
    """The channel IPTV Deck opens when asked for `name` by play from search: the first
    whose name starts with it (any case), groups in the provider's category order, then
    playlist order inside a group (seen on an onn 4K Pro, 2026-12-11: "US: ESPN" opened
    "US: ESPN 4K" from the first group, "US: CNN" opened US: CNN)."""
    wanted = name.casefold()
    rank = {group: i for i, group in enumerate(playlist.category_order())}
    best: tuple[int, int] | None = None
    pick = None
    for ch in playlist.channels:
        if ch.name.casefold().startswith(wanted):
            key = (rank.get(ch.group, len(rank)), ch.index)
            if best is None or key < best:
                best, pick = key, ch
    return pick


def play_from_search_command(package: str, query: str) -> str:
    """ADB command asking an app to play `query`: Android's "play from search" (what
    Google Assistant sends for "play X on <app>"). The app picks its best match."""
    if not re.fullmatch(r"[\w.]+", package):
        raise ServiceValidationError(f"Invalid Android package name: {package}")
    return (
        "am start -a android.media.action.MEDIA_PLAY_FROM_SEARCH"
        f" -p {package} --es query {shlex.quote(query)}"
    )


async def _play_on_roku(hass: HomeAssistant, entity_id: str, channel: Channel) -> None:
    """Open the stream in Roku's built-in player (Play on Roku)."""
    url = roku_stream_url(channel.url)
    if url is None:
        raise HomeAssistantError(
            f"Roku can't play '{channel.name}': it opens HLS (.m3u8), MP4 and MKV links, and "
            "this playlist gives MPEG-TS. Xtream playlists are switched to HLS automatically; "
            "for an M3U playlist, use one with .m3u8 links"
        )
    extra = {"name": channel.name}
    if url.split("?", 1)[0].lower().endswith(".m3u8"):
        extra["format"] = "hls"
    await hass.services.async_call(
        "media_player",
        "play_media",
        {
            "entity_id": entity_id,
            "media_content_id": url,
            "media_content_type": "video",
            "extra": extra,
        },
        blocking=True,
    )


async def _play_on_apple_tv(hass: HomeAssistant, entity_id: str, channel: Channel) -> None:
    """Send the stream to the Apple TV over AirPlay (it plays in Apple's own player).

    AirPlay opens HLS and MP4, not MPEG-TS, so Xtream links are switched to HLS the same
    way as for Roku. Needs the Apple TV integration paired with AirPlay. Not tested on
    hardware.
    """
    url = roku_stream_url(channel.url)
    if url is None:
        raise HomeAssistantError(
            f"Apple TV can't play '{channel.name}': AirPlay opens HLS (.m3u8) and MP4 links, "
            "and this playlist gives MPEG-TS. Xtream playlists are switched to HLS "
            "automatically; for an M3U playlist, use one with .m3u8 links"
        )
    await _play_media(hass, entity_id, url, "video")


def normalize_key(key: str) -> str:
    """'keycode_dpad_up' / 'dpad up' -> 'DPAD_UP'."""
    key = re.sub(r"[\s-]+", "_", key.strip()).upper()
    return key.removeprefix("KEYCODE_")


def paired_remote(hass: HomeAssistant, entity_id: str) -> str | None:
    """The remote.* entity on the same device as a media player (Android TV Remote)."""
    registry = er.async_get(hass)
    entry = registry.async_get(entity_id)
    if entry is None or entry.device_id is None:
        return None
    for other in er.async_entries_for_device(registry, entry.device_id):
        if other.domain == "remote" and not other.disabled_by:
            return other.entity_id
    return None


# Keys that non-Android players can still handle with standard media_player actions.
_GENERIC_KEYS = {
    "VOLUME_UP": "volume_up",
    "VOLUME_DOWN": "volume_down",
    "MEDIA_PLAY_PAUSE": "media_play_pause",
    "MEDIA_PLAY": "media_play",
    "MEDIA_PAUSE": "media_pause",
    "MEDIA_STOP": "media_stop",
    "MEDIA_NEXT": "media_next_track",
    "MEDIA_FAST_FORWARD": "media_next_track",
    "MEDIA_PREVIOUS": "media_previous_track",
    "MEDIA_REWIND": "media_previous_track",
    "POWER": "toggle",
}


def can_send_keys(hass: HomeAssistant, entity_id: str) -> bool:
    """True when the player's IPTV app takes remote keys (channel up/down included).

    Roku also takes remote keys (see async_send_key), but its channels play in Roku's
    own player, so channel up/down steps through the playlist instead.
    """
    return player_platform(hass, entity_id) in ANDROID_PLATFORMS


# How long Android TV Remote holds a key for a long press.
LONG_PRESS_SECS = 1


async def async_send_key(
    hass: HomeAssistant,
    entity_id: str,
    key: str,
    volume_entity: str | None = None,
    hold: bool = False,
) -> None:
    """Press a remote key on a media player.

    With volume_entity set, VOLUME_UP / VOLUME_DOWN / VOLUME_MUTE go to that media
    player instead (e.g. the TV or soundbar, when the streaming box can't change it).
    hold=True sends a long press (Android players only), e.g. a long BACK, which
    many IPTV apps treat as "last channel".
    """
    key = normalize_key(key)
    if not re.fullmatch(r"[A-Z0-9_]+", key):
        raise ServiceValidationError(f"Invalid key name: {key}")
    if volume_entity and key in VOLUME_KEYS:
        await _async_volume_key(hass, volume_entity, key)
        return
    platform = player_platform(hass, entity_id)

    if platform == "androidtv_remote":
        if (remote_id := paired_remote(hass, entity_id)) is None:
            raise HomeAssistantError(f"No remote entity found next to {entity_id}")
        data = {"entity_id": remote_id, "command": key}
        if hold:
            data["hold_secs"] = LONG_PRESS_SECS
        await hass.services.async_call("remote", "send_command", data, blocking=True)
        return

    if platform == "androidtv":
        longpress = "--longpress " if hold else ""
        await _adb(hass, entity_id, f"input keyevent {longpress}KEYCODE_{key}")
        return

    if platform == ROKU:
        # Roku has no long press: a hold is sent as a normal press.
        if (command := ROKU_KEYS.get(key)) is None:
            hint = (
                " Roku can't type channel numbers: pick channels by name, or use channel up/down."
                if key.isdigit()
                else ""
            )
            raise ServiceValidationError(f"Roku has no {key} key.{hint}")
        if (remote_id := paired_remote(hass, entity_id)) is None:
            raise HomeAssistantError(f"No remote entity found next to {entity_id}")
        await hass.services.async_call(
            "remote", "send_command", {"entity_id": remote_id, "command": command}, blocking=True
        )
        return

    if platform == APPLE_TV:
        if key == "POWER":
            state = hass.states.get(entity_id)
            command = "wakeup" if state is None or state.state in ("off", "standby") else "suspend"
        elif (command := APPLE_TV_KEYS.get(key)) is None:
            hint = (
                " Apple TV can't type channel numbers: the card's number pad and"
                " play_channel tune by number instead."
                if key.isdigit()
                else ""
            )
            raise ServiceValidationError(f"Apple TV has no {key} key.{hint}")
        if (remote_id := paired_remote(hass, entity_id)) is None:
            raise HomeAssistantError(f"No remote entity found next to {entity_id}")
        data = {"entity_id": remote_id, "command": command}
        if hold and command in APPLE_TV_HOLD:
            data["hold_secs"] = LONG_PRESS_SECS
        await hass.services.async_call("remote", "send_command", data, blocking=True)
        return

    if hold:
        raise ServiceValidationError(f"{entity_id} can't receive a long press")

    if key == "VOLUME_MUTE":
        state = hass.states.get(entity_id)
        muted = bool(state and state.attributes.get("is_volume_muted"))
        await hass.services.async_call(
            "media_player",
            "volume_mute",
            {"entity_id": entity_id, "is_volume_muted": not muted},
            blocking=True,
        )
        return
    if (service := _GENERIC_KEYS.get(key)) is not None:
        await hass.services.async_call(
            "media_player", service, {"entity_id": entity_id}, blocking=True
        )
        return
    raise ServiceValidationError(f"{entity_id} can't receive the {key} key")


async def _async_volume_key(hass: HomeAssistant, volume_entity: str, key: str) -> None:
    """Volume up / down / mute on a separate media player."""
    if not volume_entity.startswith("media_player."):
        raise ServiceValidationError(f"Volume player must be a media player, not {volume_entity}")
    if key == "VOLUME_MUTE":
        state = hass.states.get(volume_entity)
        muted = bool(state and state.attributes.get("is_volume_muted"))
        await hass.services.async_call(
            "media_player",
            "volume_mute",
            {"entity_id": volume_entity, "is_volume_muted": not muted},
            blocking=True,
        )
        return
    await hass.services.async_call(
        "media_player", key.lower(), {"entity_id": volume_entity}, blocking=True
    )


async def async_launch_app(hass: HomeAssistant, entity_id: str, package: str) -> None:
    """Open an app on an Android player (no-op if it is already in front), a Roku or an Apple TV.

    On a Roku or Apple TV, the app is an app name as the device lists it (a numeric app
    id also works on Roku), or an Android package whose app has the same name there
    (YouTube, Netflix, ...).
    """
    platform = player_platform(hass, entity_id)
    if platform in (ROKU, APPLE_TV):
        # Both list their apps by name in source_list and open them with select_source.
        await hass.services.async_call(
            "media_player",
            "select_source",
            {"entity_id": entity_id, "source": roku_app_source(hass, entity_id, package)},
            blocking=True,
        )
        return
    if platform not in ANDROID_PLATFORMS:
        raise ServiceValidationError(f"{entity_id} is not an Android TV device")
    await _ensure_app_open(hass, entity_id, platform, package, 0)


def roku_app_source(hass: HomeAssistant, entity_id: str, app: str) -> str:
    """The source to select on a Roku / Apple TV for an app name, Roku app id or Android package."""
    if app.isdigit():
        return app
    state = hass.states.get(entity_id)
    name = state.name if state else entity_id
    if state is None or state.state in ("unavailable", "unknown"):
        raise HomeAssistantError(f"{name} is unavailable (is it on and reachable?)")
    sources = list(state.attributes.get("source_list") or [])
    if (source := match_roku_app(sources, app)) is not None:
        return source
    if len(sources) <= 1:
        raise HomeAssistantError(f"{name} isn't reporting its apps (is it on and reachable?)")
    raise ServiceValidationError(f"{app_display_name(app)} isn't installed on {name}")


# The app in front, asked of the device: the Android TV integration's app_id can be out of
# date for a minute or more after an app opens or closes.
FOREGROUND_COMMAND = (
    "dumpsys activity activities 2>/dev/null | grep -m1 -E 'topResumedActivity|mResumedActivity'"
)
_FOREGROUND_RE = re.compile(r"\bu\d+ ([\w.]+)/")


def parse_foreground(output: str) -> str | None:
    """The package of the resumed activity in FOREGROUND_COMMAND's output."""
    match = _FOREGROUND_RE.search(output or "")
    return match.group(1) if match else None


def front_guard(package: str, command: str) -> str:
    """Shell command running `command` only while `package` is the app in front."""
    if not re.fullmatch(r"[\w.]+", package):
        raise ValueError(f"Invalid Android package name: {package}")
    return f"{FOREGROUND_COMMAND} | grep -qF ' {package}/' && {{ {command}; }}"


async def async_foreground_app(hass: HomeAssistant, entity_id: str) -> str | None:
    """The app in front on an Android TV (ADB) device, asked over ADB; None if unknown."""
    return parse_foreground(await _adb_output(hass, entity_id, FOREGROUND_COMMAND, 10) or "")


async def _ensure_app_open(
    hass: HomeAssistant, entity_id: str, platform: str, package: str, delay: float
) -> None:
    """Bring the IPTV app to the front (turning the device on if needed)."""
    state = hass.states.get(entity_id)
    front = state.attributes.get("app_id") if state is not None else None
    if platform == "androidtv" and (state is None or state.state != "off"):
        if (seen := await async_foreground_app(hass, entity_id)) is not None:
            front = seen
    if front == package:
        return
    if not re.fullmatch(r"[\w.]+", package):
        raise ServiceValidationError(f"Invalid Android package name: {package}")
    if state is not None and state.state == "off":
        await hass.services.async_call(
            "media_player", "turn_on", {"entity_id": entity_id}, blocking=True
        )
        await asyncio.sleep(2)
    _LOGGER.debug("Launching %s on %s", package, entity_id)
    if platform == "androidtv":
        # The ADB integration launches apps by package name through select_source.
        await hass.services.async_call(
            "media_player",
            "select_source",
            {"entity_id": entity_id, "source": package},
            blocking=True,
        )
    else:
        await _play_media(hass, entity_id, package, "app")
    await asyncio.sleep(delay)


async def _play_media(
    hass: HomeAssistant, entity_id: str, content_id: str, content_type: str
) -> None:
    await hass.services.async_call(
        "media_player",
        "play_media",
        {
            "entity_id": entity_id,
            "media_content_id": content_id,
            "media_content_type": content_type,
        },
        blocking=True,
    )


async def async_claim_input(hass: HomeAssistant, entity_id: str) -> bool:
    """Ask an Android box (ADB) to send HDMI-CEC One Touch Play, so the TV switches to its
    input. Returns False for players that can't (no ADB shell)."""
    if player_platform(hass, entity_id) != "androidtv":
        return False
    await _adb(hass, entity_id, "cmd hdmi_control onetouchplay")
    return True


# The box's HDMI-CEC active-source history (no links or logins in it).
CEC_SOURCE_COMMAND = "dumpsys hdmi_control | grep -F isActiveSource"


def tv_chose_box(output: str) -> bool:
    """From CEC_SOURCE_COMMAND's output: True when the box is the active source now and, since
    it last went to standby, the TV picked it itself with <Set Stream Path> (a TV with
    Anynet+ / SimpLink / Bravia Sync on switches to the box that woke it)."""
    lines = output.splitlines()
    now = next((line for line in lines if "isActiveSource():" in line), None)
    if now is None or now.split("isActiveSource():", 1)[1].strip() != "true":
        return False
    chosen = False
    for line in lines:
        if "from=" not in line:
            continue
        if "onStandby" in line or "isActiveSource=false" in line:
            chosen = False
        elif "handleSetStreamPath" in line and "isActiveSource=true" in line:
            chosen = True
    return chosen


async def async_tv_chose_input(hass: HomeAssistant, entity_id: str) -> bool:
    """Whether the TV has already switched to this ADB box's input since it woke. False when
    it can't be told (not ADB, no answer), so the caller claims the input to be safe."""
    if player_platform(hass, entity_id) != "androidtv":
        return False
    output = await _adb_output(hass, entity_id, CEC_SOURCE_COMMAND, 10)
    return tv_chose_box(output or "")


async def _adb(hass: HomeAssistant, entity_id: str, command: str) -> None:
    await hass.services.async_call(
        "androidtv",
        "adb_command",
        {"entity_id": entity_id, "command": command},
        blocking=True,
    )


async def _adb_output(
    hass: HomeAssistant, entity_id: str, command: str, timeout: float
) -> str | None:
    """Run an ADB shell command and return what it printed; None when ADB didn't answer."""
    try:
        async with asyncio.timeout(timeout):
            response = await hass.services.async_call(
                "androidtv",
                "adb_command",
                {"entity_id": entity_id, "command": command},
                blocking=True,
                return_response=True,
            )
    except Exception as err:  # noqa: BLE001 - ADB busy or gone: the caller decides
        _LOGGER.debug("No ADB answer from %s: %r", entity_id, err)
        return None
    if isinstance(response, dict):
        return str((response.get(entity_id) or {}).get("adb_response") or "")
    return ""


# ------------------------------------------------------------- media sessions
def session_command(package: str) -> str:
    """Shell command: the app's media session lines (state, description), links removed."""
    if not re.fullmatch(r"[\w.]+", package):
        raise ValueError("unsafe package")
    return (
        f"dumpsys media_session | grep -A 30 'package={package}' "
        "| grep -E 'state=PlaybackState|description=' | head -n 4"
        " | sed -E 's#[a-zA-Z]+://[^ ,]*#<link>#g'"
    )


_STATE_RE = re.compile(r"state=PlaybackState \{state=(\w+)\((\d+)\)")
_DESCRIPTION_RE = re.compile(r"description=(.*)$")


# Waveo: "<program>, <place>. <channel name>, <details>" (the program can be missing).
_NUMBERED_RE = re.compile(r"(?:^|, )(\d{1,5})\. (.+?)(?=, |$)")


def parse_numbered(text: str) -> tuple[int, str] | None:
    """(place in its group, channel name) from a Waveo-style session description."""
    if (found := _NUMBERED_RE.search(text)) is None:
        return None
    name = found.group(2).strip()
    return (int(found.group(1)), name) if name else None


def parse_session(
    output: str, numbered: bool = False, subtitle: bool = False
) -> tuple[str | None, bool]:
    """(the channel name the session reports, playing) from session_command output. Android
    prints the description as "<title>, <subtitle>, <description>": the title is the channel
    name for most apps; `numbered` apps (Waveo) put "<place>. <channel name>" second;
    `subtitle` apps (TiviMate 6.0) put the program first and the channel name second (the
    title is used when the subtitle is missing)."""
    title: str | None = None
    playing = False
    for line in output.splitlines():
        if (state := _STATE_RE.search(line)) and state.group(2) == "3":  # STATE_PLAYING
            playing = True
        if title is None and (desc := _DESCRIPTION_RE.search(line)):
            text = desc.group(1).strip()
            if numbered:
                if (seen := parse_numbered(text)) is not None:
                    title = seen[1]
                continue
            parts = text.rsplit(", ", 2) if text.count(", ") >= 2 else [text]
            name = parts[0].strip()
            if subtitle and len(parts) == 3 and parts[1].strip() not in ("", "null"):
                name = parts[1].strip()
            if name and name != "null":
                title = name
    return title, playing


def parse_numbered_session(output: str) -> tuple[int, str] | None:
    """(place, channel name) a numbered app (Waveo) reports while it plays, else None (it
    reports nothing while its guide or group list is open)."""
    playing = False
    seen: tuple[int, str] | None = None
    for line in output.splitlines():
        if (state := _STATE_RE.search(line)) and state.group(2) == "3":
            playing = True
        if seen is None and (desc := _DESCRIPTION_RE.search(line)):
            seen = parse_numbered(desc.group(1).strip())
    return seen if playing else None



async def _async_wait_for_session(
    hass: HomeAssistant, entity_id: str, package: str, name: str
) -> bool:
    """Read the app's media session until it plays `name`, for up to RECALL_WAIT seconds."""
    deadline = time.monotonic() + RECALL_WAIT
    while True:
        await asyncio.sleep(RECALL_POLL)
        output = await _adb_output(hass, entity_id, session_command(package), 10)
        seen, playing = parse_session(output or "")
        if playing and seen == name:
            return True
        if time.monotonic() >= deadline:
            return False


def hold_command(key: int, ms: int | None = None) -> str:
    """Shell command holding a D-pad key like a remote does: a virtual keyboard from Android's
    `uinput` tool (Android itself repeats the held key). Apps tell this apart from
    `input keyevent --duration`, which iMPlayer takes as a different gesture. The keyboard
    is removed when the command ends. Prints HELD_MARK when it ran."""
    code = LINUX_KEYS[key]
    ms = RECALL_HOLD_MS if ms is None else ms
    lines = [
        '{"id":1,"command":"register","name":"IPTV Manager remote","vid":6353,"pid":1,'
        f'"bus":"bluetooth","configuration":[{{"type":100,"data":[1]}},{{"type":101,"data":[{code}]}}]}}',
        '{"id":1,"command":"delay","duration":500}',  # Android adds the keyboard
        f'{{"id":1,"command":"inject","events":[1,{code},1,0,0,0]}}',
        f'{{"id":1,"command":"delay","duration":{int(ms)}}}',
        f'{{"id":1,"command":"inject","events":[1,{code},0,0,0,0]}}',
        '{"id":1,"command":"delay","duration":100}',
    ]
    quoted = " ".join(shlex.quote(line) for line in lines)
    return f"printf '%s\\n' {quoted} | uinput - >/dev/null 2>&1 && echo {HELD_MARK}"


# ------------------------------------------------- apps that number channels per group
# iMPlayer numbers channels 1, 2, 3 ... inside the category it shows, and a typed number
# only reaches that category. To tune, IPTV Manager moves with the D-pad and reads the screen
# (a uiautomator text dump of the views, cut on the device to the few ids below):
#   Live TV screen ("groupName" = the playing channel's group, highlighted "title" = the
#       channel playing): LEFT opens the category list; a typed number tunes that place in
#       the category the list shows (usually the playing channel's);
#   category list (focus on "groupRowLayout", highlighted "name" = the category): UP/DOWN,
#       RIGHT opens the category with its first channel highlighted;
#   channel list (focus on "channelRowLayout", "titleTextView" = the category, highlighted
#       "name" = the channel): UP/DOWN, OK plays it and returns to Live TV.
# A dump takes about 3 s on an onn 4K Pro and each ADB call about 1 s more, so the keys of a
# step and the dump after them go in one shell command, and the whole route is sent at once
# and then checked: same category = the number (2 calls), another = LEFT, the categories,
# RIGHT, the channels in one go, then OK (3 calls); a wrong guess is corrected from the screen.
# A key takes about 25 ms in iMPlayer's lists and the Android TV integration gives up on an
# ADB call after 9 s, so long routes (a channel 400 rows down, 200 categories away) are split
# into calls of KEYS_PER_CALL keys, and the dump gets a call of its own after them.
SCREEN_FILE = "/data/local/tmp/iptv_manager_screen.xml"
SCREEN_MARK = "IPTVM_SCREEN"  # printed first: no mark = the read failed, not an empty screen
KEYS_MARK = "IPTVM_KEYS"  # printed after a keys-only call: no mark = it failed
_SCREEN_IDS = "groupName|titleTextView|name|title|groupRowLayout|channelRowLayout|playerView"
_NODE_ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
KEY_PAUSE = 0.5  # seconds between key groups (the next view must have the focus)
SCREEN_SETTLE = 0.6  # seconds for the app to draw after keys, before the dump
NUMBER_SETTLE = 2.0  # seconds for a typed number to tune
MOVE_TRIES = 7
KEYS_PER_CALL = 150  # about 4 s of keys per ADB call
KEYS_WITH_DUMP = 60  # keys sent in the same call as the dump (about 3 s)
READ_TRIES = 3
READ_RETRY_WAIT = 3.0  # seconds before reading again after a failed read
RECALL_HOLD_MS = 1500  # how long the recall key is held
RECALL_SETTLE = 1.5  # seconds for the app's recent-channels list to open
RECALL_WAIT = 8.0  # seconds for the previous channel to show in the media session
RECALL_POLL = 1.0  # seconds between media session reads while waiting
HELD_MARK = "IPTVM_HELD"
# Android keycode -> Linux input code, for keys held on a virtual keyboard.
LINUX_KEYS = {19: 103, 20: 108, 21: 105, 22: 106}
_BOUNDS_RE = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")

KEY_BACK, KEY_UP, KEY_DOWN, KEY_LEFT, KEY_RIGHT, KEY_OK = 4, 19, 20, 21, 22, 23
KEY_DIGIT_0 = 7
KEY_HOME = 122  # KEYCODE_MOVE_HOME: the top of a list


def screen_command(package: str) -> str:
    """ADB shell command printing the app's on-screen views that tell where it is."""
    if not re.fullmatch(r"[\w.]+", package):
        raise ValueError(f"Invalid Android package name: {package}")
    ids = f"{package}:id/({_SCREEN_IDS})\""
    return (
        f"echo {SCREEN_MARK}; uiautomator dump {SCREEN_FILE} >/dev/null 2>&1; "
        f"tr '>' '\\n' < {SCREEN_FILE} | grep -E '{ids}'; rm -f {SCREEN_FILE}"
    )


def key_script(groups: list[list[int]], settle: float) -> str:
    """Shell commands pressing each group of keys, a pause between groups and `settle` after."""
    parts = [f"input keyevent {' '.join(str(k) for k in g)}" for g in groups if g]
    if not parts:
        return ""
    return f"; sleep {KEY_PAUSE}; ".join(parts) + f"; sleep {settle}; "


def key_calls(groups: list[list[int]], limit: int = KEYS_PER_CALL) -> list[list[list[int]]]:
    """The key groups cut into ADB calls of at most `limit` keys (a long group is split)."""
    calls: list[list[list[int]]] = []
    current: list[list[int]] = []
    count = 0
    for group in groups:
        while group:
            if count == limit:
                calls.append(current)
                current, count = [], 0
            part, group = group[: limit - count], group[limit - count :]
            current.append(part)
            count += len(part)
    if current:
        calls.append(current)
    return calls


def moves(step: int) -> list[int]:
    """D-pad presses moving a list highlight `step` rows (down when positive)."""
    return [KEY_DOWN] * step if step > 0 else [KEY_UP] * -step


@dataclass(slots=True, frozen=True)
class AppScreen:
    """Where the app is: view "guide" (Live TV), "groups" (category list), "channels"
    (a category's channel list) or "other"."""

    view: str
    group: str | None = None  # guide: playing channel's group; lists: the category
    selected: str | None = None  # guide, channels: the highlighted channel's name
    full_screen: bool = False  # guide: the video fills the screen (no guide showing)
    rows: tuple[str, ...] = field(default=(), compare=False)  # channels: names shown, in order


def parse_screen(output: str) -> AppScreen:
    """Read screen_command's output."""
    nodes: list[tuple[str, str, bool, bool]] = []
    full_screen = False
    for line in output.splitlines():
        attrs = dict(_NODE_ATTR_RE.findall(line))
        rid = attrs.get("resource-id", "").rpartition("/")[2]
        if rid == "playerView" and (box := _BOUNDS_RE.search(attrs.get("bounds", ""))):
            left, top, right, bottom = (int(n) for n in box.groups())
            full_screen = right - left >= 1280 and bottom - top >= 720  # not the guide's preview
        if rid:
            nodes.append(
                (
                    rid,
                    html.unescape(attrs.get("text", "")).strip(),
                    attrs.get("selected") == "true",
                    attrs.get("focused") == "true",
                )
            )
    focused = {rid for rid, _, _, focus in nodes if focus}
    picked = next((text for rid, text, sel, _ in nodes if rid == "name" and sel), None)
    if "groupRowLayout" in focused:
        return AppScreen("groups", picked)
    if "channelRowLayout" in focused:
        title = next((text for rid, text, _, _ in nodes if rid == "titleTextView"), None)
        rows = tuple(text for rid, text, _, _ in nodes if rid == "name")
        return AppScreen("channels", title, picked, rows=rows)
    group = next((text for rid, text, _, _ in nodes if rid == "groupName" and text), None)
    if group is not None:
        playing = next((text for rid, text, sel, _ in nodes if rid == "title" and sel), None)
        return AppScreen("guide", group, playing, full_screen)
    return AppScreen("other")


def nearest_place(names: list[str], name: str | None, expected: int) -> int | None:
    """1-based place of `name` in `names` closest to `expected` (names can repeat)."""
    places = [i + 1 for i, n in enumerate(names) if n == name]
    return min(places, key=lambda p: abs(p - expected)) if places else None


async def async_tune_in_group(
    hass: HomeAssistant,
    entity_id: str,
    channel: Channel,
    playlist: Playlist,
    app: IPTVApp,
    recall: bool = False,
) -> None:
    """Tune an app that numbers channels per group: open the channel's group, then the channel.

    `recall`: the channel is the one watched before. When the app plays full screen and has a
    recall key, hold it first, as a remote does: iMPlayer then switches to its previous channel,
    checked in its media session. If not, and its "Last Viewed Channels" list opened instead
    (a hold it doesn't take as the remote's), OK when the channel asked for is highlighted,
    else BACK, then the usual route.
    """
    name = app.name
    place = playlist.position_in_group(channel)
    order = playlist.category_order()
    if place is None or channel.group not in order:
        raise HomeAssistantError(f"'{channel.name}' isn't in the playlist any more")
    target = order.index(channel.group)
    names = [ch.name for ch in playlist.channels if ch.group == channel.group]
    dump = screen_command(app.package)
    down_to_channel = moves(place - 1)

    async def run(groups: list[list[int]], settle: float = SCREEN_SETTLE, before: str = "") -> AppScreen:
        """Press the keys, then read the screen (one ADB call unless the keys are many).
        `before`: shell commands run first, in the same call."""
        prefix = ""
        if sum(len(g) for g in groups) <= KEYS_WITH_DUMP:
            prefix = key_script(groups, settle)
        else:
            for call in key_calls(groups):
                output = await _adb_output(hass, entity_id, key_script(call, 0) + f"echo {KEYS_MARK}", 30)
                if output is None or KEYS_MARK not in output:
                    raise HomeAssistantError(f"Lost the ADB connection to {name}'s device")
            prefix = f"sleep {settle}; "
        prefix = before + prefix
        for attempt in range(READ_TRIES):
            output = await _adb_output(hass, entity_id, prefix + dump, 30)
            if output is not None and SCREEN_MARK in output:
                screen = parse_screen(output)
                _LOGGER.debug("%s screen: %s", name, screen)
                return screen
            prefix = ""  # the keys may have been pressed: read again without them
            _LOGGER.debug("%s: screen read failed (try %d)", name, attempt + 1)
            await asyncio.sleep(READ_RETRY_WAIT)
            # The Android TV integration reconnects ADB on its next update: ask for it now.
            try:
                await hass.services.async_call(
                    "homeassistant", "update_entity", {"entity_id": entity_id}, blocking=True
                )
            except Exception as err:  # noqa: BLE001 - try the read anyway
                _LOGGER.debug("Updating %s failed: %r", entity_id, err)
        raise HomeAssistantError(f"Couldn't read {name}'s screen over ADB")

    screen = await run([])
    if recall and app.recall_key is not None and screen.view == "guide" and screen.full_screen:
        held = await _adb_output(hass, entity_id, hold_command(app.recall_key), 15)
        if held is not None and HELD_MARK in held:
            if await _async_wait_for_session(hass, entity_id, app.package, channel.name):
                _LOGGER.debug("%s: back to '%s' with its previous-channel key", name, channel.name)
                return
            _LOGGER.debug("%s: its previous channel isn't '%s'", name, channel.name)
            screen = await run([])
    for _ in range(2):  # a menu or dialog on top: back out of it
        if screen.view != "other":
            break
        screen = await run([[KEY_BACK]])
    if screen.view == "other":
        raise HomeAssistantError(f"{name} isn't showing Live TV; open Live TV in {name} and try again")

    if screen.view == "guide" and screen.group == channel.group:
        screen = await run([[KEY_DIGIT_0 + int(d) for d in str(place)]], NUMBER_SETTLE)
        if screen.view == "guide" and screen.selected == channel.name:
            return
        _LOGGER.debug("%s: the number didn't reach '%s'; going through the categories", name, channel.name)
    if (
        screen.view == "guide"
        and screen.full_screen
        and app.recall_key is not None
        and sum(1 for ch in playlist.channels if ch.name == channel.name) == 1
    ):
        # A recently watched channel: from iMPlayer's "Last Viewed Channels" (ADB's own hold
        # of the recall key opens it) instead of the categories.
        screen = await run(
            [], before=f"input keyevent --duration {RECALL_HOLD_MS} {app.recall_key}; sleep {RECALL_SETTLE}; "
        )
        if screen.view == "channels" and screen.group not in order:
            if channel.name in screen.rows and screen.selected in screen.rows:
                step = screen.rows.index(channel.name) - screen.rows.index(screen.selected)
                await _adb(hass, entity_id, key_script([moves(step), [KEY_OK]], 0).rstrip("; "))
                _LOGGER.debug("%s: '%s' from its recent channels", name, channel.name)
                return
            else:
                _LOGGER.debug("%s: '%s' isn't in its recent channels", name, channel.name)
                screen = await run([[KEY_BACK]])
    if screen.view == "guide":
        # The list normally shows the playing channel's category: the whole route at once.
        if screen.group in order:
            step = target - order.index(screen.group)
            screen = await run([[KEY_LEFT], moves(step), [KEY_RIGHT], down_to_channel])
        else:
            screen = await run([[KEY_LEFT]])

    for _ in range(MOVE_TRIES):
        if screen.view == "groups":
            if screen.group not in order:
                raise HomeAssistantError(
                    f"{name} shows the category '{screen.group}', which this playlist doesn't "
                    f"have; is {name} using the same playlist?"
                )
            step = target - order.index(screen.group)
            screen = await run([moves(step), [KEY_RIGHT], down_to_channel])
        elif screen.view == "channels" and screen.group not in order:
            # Not a playlist category (its recent channels, its favorites), where LEFT does
            # nothing: close it. iMPlayer can come back from standby with its recent list open.
            screen = await run([[KEY_BACK]])
        elif screen.view == "channels" and screen.group != channel.group:
            screen = await run([[KEY_LEFT]])
        elif screen.view == "channels":
            at = nearest_place(names, screen.selected, place)
            if at is None:
                raise HomeAssistantError(f"{name} highlights a channel this playlist doesn't have")
            if at == place:
                await _adb(hass, entity_id, f"input keyevent {KEY_OK}")
                return
            screen = await run([moves(place - at)])
        elif screen.view == "guide":
            screen = await run([[KEY_LEFT]])  # back on Live TV after closing a list
        else:
            break
    raise HomeAssistantError(f"Couldn't reach '{channel.name}' in {name}")


# ------------------------------------------------------------ Wake-on-LAN
_MAC_RE = re.compile(r"^[0-9a-f]{12}$")


def normalize_mac(value: str | None) -> str | None:
    """'00-11-22-33-44-55' / '0011.2233.4455' -> '00:11:22:33:44:55'; None if not a MAC."""
    digits = re.sub(r"[^0-9a-fA-F]", "", value or "").lower()
    if not _MAC_RE.match(digits):
        return None
    return ":".join(digits[i : i + 2] for i in range(0, 12, 2))


def device_mac(hass: HomeAssistant, entity_id: str) -> str | None:
    """The MAC address Home Assistant knows for a media player's device, if any."""
    entry = er.async_get(hass).async_get(entity_id)
    if entry is None or not entry.device_id:
        return None
    device = dr.async_get(hass).async_get(entry.device_id)
    for kind, value in device.connections if device else ():
        if kind == dr.CONNECTION_NETWORK_MAC and (mac := normalize_mac(value)):
            return mac
    return None


def _send_magic_packet(mac: str) -> None:
    """6 x FF, then the MAC 16 times, broadcast to UDP ports 9 and 7."""
    payload = bytes.fromhex("ff" * 6 + mac.replace(":", "") * 16)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for port in (9, 7):
            sock.sendto(payload, ("255.255.255.255", port))


async def async_wake_on_lan(hass: HomeAssistant, mac: str) -> None:
    """Send a Wake-on-LAN magic packet (no wake_on_lan integration needed)."""
    if (mac := normalize_mac(mac)) is None:
        raise ServiceValidationError("Invalid MAC address for Wake-on-LAN")
    try:
        await hass.async_add_executor_job(_send_magic_packet, mac)
    except OSError as err:
        raise HomeAssistantError(f"Could not send the Wake-on-LAN packet: {err}") from err
    _LOGGER.debug("Sent Wake-on-LAN to %s", mac)


# ------------------------------------- per-group numbers, screen unreadable (TiviMate)
# TiviMate numbers channels 1, 2, 3 ... inside each group, and its views can't be read
# (no text in a uiautomator dump, black screenshots), so the route is pressed without
# checks. Learned on an onn 4K Pro with TiviMate 5.3.3 (2026-12-11), from full-screen play:
#   LEFT, LEFT       the group list (the first LEFT shows the channel list);
#   MOVE_HOME        its top: Favorites, then All channels, then the playlist's groups in
#                    the provider's category order (the list wraps, so it's counted from here);
#   DOWN x n         the channel's group;
#   RIGHT            its channels (about 2 s to load: digits typed sooner are lost);
#   the place        highlights that channel (OK is ignored while it waits for more digits);
#   OK               plays it full screen.
# Three ADB calls (more for a long walk down): one call with all the pauses outlasts the
# Android TV integration's ADB timeout, and each extra call costs a second or more. Groups hidden or moved in TiviMate shift the count.
BLIND_KEY_WAIT = 0.7  # seconds after LEFT, MOVE_HOME and the DOWN presses
BLIND_LIST_WAIT = 1.0  # seconds for the group list to open
BLIND_GROUP_WAIT = 2.5  # seconds for a group's channels to load
BLIND_DIGITS_WAIT = 3.5  # seconds TiviMate waits for more digits before OK counts


def blind_route(channel: Channel, playlist: Playlist, app: IPTVApp) -> list[tuple[str, float]]:
    """The ADB shell commands tuning the channel, each with the seconds to wait after it.
    Short pauses go inside a command; each command stays well under the ADB timeout."""
    place = playlist.position_in_group(channel)
    order = playlist.category_order()
    if place is None or channel.group not in order:
        raise HomeAssistantError(f"'{channel.name}' isn't in the playlist any more")
    rows = app.rows_above + order.index(channel.group)
    calls = key_calls([moves(rows)]) if rows else [[]]
    open_list = (
        f"input keyevent {KEY_LEFT}; sleep {BLIND_KEY_WAIT}; input keyevent {KEY_LEFT}; "
        f"sleep {BLIND_LIST_WAIT}; input keyevent {KEY_HOME}"
    )
    route: list[tuple[str, float]] = []
    for i, call in enumerate(calls):
        keys = " ".join(str(k) for group in call for k in group)
        down = f"input keyevent {keys}" if keys else ""
        if i == 0:
            down = f"{open_list}; sleep {BLIND_KEY_WAIT}; {down}" if down else open_list
        route.append((down, BLIND_KEY_WAIT))
    digits = " ".join(str(KEY_DIGIT_0 + int(d)) for d in str(place))
    route.append((f"input keyevent {KEY_RIGHT}; sleep {BLIND_GROUP_WAIT}; input keyevent {digits}", BLIND_DIGITS_WAIT))
    route.append((f"input keyevent {KEY_OK}", 0))
    return route


async def async_tune_blind(
    hass: HomeAssistant,
    entity_id: str,
    channel: Channel,
    playlist: Playlist,
    app: IPTVApp,
    recall: bool = False,
) -> None:
    """Tune an app that numbers channels per group and can't be read: walk its group list
    by counting (see above). Starts from the app playing full screen.

    `recall` ("last channel"): one press of the app's previous-channel key instead (TiviMate:
    RIGHT). That's the app's own previous channel, which can differ from IPTV Manager's after
    channels are changed in the app with its remote; it can't be checked (the user chose this
    over the slower route, 2026-12-12)."""
    if recall and app.recall_tap_key is not None:
        _LOGGER.debug("%s: back to its previous channel ('%s' expected)", app.name, channel.name)
        await _adb(hass, entity_id, f"input keyevent {app.recall_tap_key}")
        return
    route = blind_route(channel, playlist, app)
    _LOGGER.debug(
        "%s: '%s' is #%s in '%s' (%d ADB calls)",
        app.name,
        channel.name,
        playlist.position_in_group(channel),
        channel.group,
        len(route),
    )
    for command, wait in route:
        await _adb(hass, entity_id, command)
        if wait:
            await asyncio.sleep(wait)


# --------------------------- per-group numbers, group sidebar read on screen (Nobuffr)
# Nobuffr (since its 2026-12-10 update) numbers channels 1, 2, 3 ... inside each group; a
# number typed in the full-screen player opens that place in the group playing. Its views
# have no ids, but their text and descriptions can be read (uiautomator), except while it
# updates its data. Learned on an onn 4K Pro (2026-12-11):
#   player   (focused "player" view, full screen): BACK opens the guide;
#   guide    ("tvGuide"; the playing group's name in the header): LEFT opens the sidebar,
#            OK plays the highlighted row (first OK) and goes full screen (next OK);
#   sidebar  ("sidebar"; the focused row holds the highlighted group's name): UP/DOWN,
#            OK opens that group's guide.
# Typed numbers do nothing in the guide, and its row focus can't be read, so after the group
# is opened any of its channels is played, then the place is typed in the player.
SIDEBAR_SETTLE = 1.2  # seconds for the app to draw after keys, before the dump
SIDEBAR_DUMP_TIMEOUT = 7  # seconds; uiautomator waits for an idle screen (never while updating)
SIDEBAR_OK_TRIES = 3
SIDEBAR_STEP_WAIT = 1.5  # seconds after each BACK / LEFT / OK (a new screen or a stream)
SIDEBAR_MAX_STEPS = 8
SIDEBAR_CALL_TIMEOUT = 25  # seconds for one ADB call: up to 3 keys and pauses, then a dump


@dataclass(slots=True, frozen=True)
class UiNode:
    """A view with text or a description (or the focus) in a uiautomator dump."""

    text: str
    desc: str
    focused: bool


def ui_command() -> str:
    """ADB shell command printing the views with text, a description or the focus."""
    return (
        f"echo {SCREEN_MARK}; timeout {SIDEBAR_DUMP_TIMEOUT} uiautomator dump {SCREEN_FILE} "
        f">/dev/null 2>&1; tr '>' '\\n' < {SCREEN_FILE} 2>/dev/null | "
        "grep -E 'text=\"[^\"]|content-desc=\"[^\"]|focused=\"true\"'; "
        f"rm -f {SCREEN_FILE}"
    )


def parse_ui(output: str) -> list[UiNode]:
    """Read ui_command's output."""
    nodes = []
    for line in output.splitlines():
        attrs = dict(_NODE_ATTR_RE.findall(line))
        if "focused" not in attrs:
            continue  # not a view line
        nodes.append(
            UiNode(
                html.unescape(attrs.get("text", "")).strip(),
                html.unescape(attrs.get("content-desc", "")).strip(),
                attrs.get("focused") == "true",
            )
        )
    return nodes


# Nobuffr's main menu, left of its group list (LEFT from the list; RIGHT goes back).
SIDEBAR_MENU = frozenset(
    {"Live TV", "Movies", "TV Shows", "Sports", "Recordings", "Downloads", "Search", "Refresh", "Settings"}
)


def sidebar_screen(nodes: list[UiNode], groups: set[str]) -> AppScreen:
    """Where Nobuffr is: "sidebar" (group = the highlighted group, or its row's text when it
    isn't a known group), "guide" (group = the group shown), "player" or "other"."""
    descs = {n.desc for n in nodes}
    if "sidebar" in descs:
        after_focus = False
        for node in nodes:
            if node.focused and not node.desc:
                after_focus = True
            elif after_focus and node.text:
                return AppScreen("groups", node.text)
        return AppScreen("groups")
    if "tvGuide" in descs:
        return AppScreen("guide", next((n.text for n in nodes if n.text in groups), None))
    if any(n.focused and n.desc == "player" for n in nodes):
        return AppScreen("player")
    return AppScreen("other")


async def async_tune_via_sidebar(
    hass: HomeAssistant,
    entity_id: str,
    channel: Channel,
    playlist: Playlist,
    app: IPTVApp,
    recall: bool = False,
) -> None:
    """Tune an app that numbers channels per group and shows its groups in a sidebar:
    open the channel's group (checked on screen), play any of its channels, then type the
    channel's place in the full-screen player.

    `recall` ("last channel"): one press of the app's previous-channel key instead, nothing
    else (Nobuffr: RIGHT; the user's choice, 2026-12-12). That's the app's own previous
    channel: Nobuffr records channels played from its guide, not typed numbers, so after
    IPTV Manager's tunes it can differ from IPTV Manager's last channel."""
    name = app.name
    place = playlist.position_in_group(channel)
    order = playlist.category_order()
    if place is None or channel.group not in order:
        raise HomeAssistantError(f"'{channel.name}' isn't in the playlist any more")
    groups = set(order)
    target = channel.group
    dump = ui_command()

    async def read(before: str) -> AppScreen:
        """Run `before` (keys and pauses) and read the screen, in one ADB call: each call
        costs 1-3 s on top of what it runs (the integration refreshes the TV's entity)."""
        for attempt in range(READ_TRIES):
            output = await _adb_output(hass, entity_id, before + dump, SIDEBAR_CALL_TIMEOUT)
            before = ""  # the keys may have been pressed: read again without them
            if output is not None and SCREEN_MARK in output:
                screen = sidebar_screen(parse_ui(output), groups)
                _LOGGER.debug("%s screen: %s", name, screen)
                if screen.view != "other" or attempt == READ_TRIES - 1:
                    return screen
            _LOGGER.debug("%s: screen read failed (try %d)", name, attempt + 1)
            await asyncio.sleep(READ_RETRY_WAIT)
        raise HomeAssistantError(f"Couldn't read {name}'s screen (it may be updating its data)")

    async def press(keys: list[int]) -> AppScreen:
        """Press the keys at once (none: just look), then read the screen."""
        if len(keys) > KEYS_WITH_DUMP:
            for call in key_calls([keys]):
                await _adb(hass, entity_id, "input keyevent " + " ".join(str(k) for g in call for k in g))
            return await read(f"sleep {SIDEBAR_SETTLE}; ")
        return await read(key_script([keys], SIDEBAR_SETTLE))

    def lost(screen: AppScreen, step: str) -> HomeAssistantError:
        return HomeAssistantError(
            f"{name} wasn't where expected {step} (it showed its {screen.view} screen"
            + (f", {screen.group}" if screen.group else "")
            + "); is it updating its data or showing a menu?"
        )

    async def keys_then_read(*steps: int) -> AppScreen:
        """Press keys one at a time, with a pause after each, then read the screen."""
        return await read("".join(f"input keyevent {key}; sleep {SIDEBAR_STEP_WAIT}; " for key in steps))

    # Usually: from the player, BACK + LEFT and one read show the sidebar; a move and a read
    # reach the group; OK (its guide), OK (a channel plays), OK (full screen) and a read
    # confirm the player. Anything else is handled one checked step at a time.
    if recall and app.recall_tap_key is not None:
        _LOGGER.debug("%s: back to its previous channel ('%s' expected)", name, channel.name)
        await _adb(hass, entity_id, f"input keyevent {app.recall_tap_key}")
        return
    screen = await keys_then_read(KEY_BACK, KEY_LEFT)
    for _ in range(SIDEBAR_MAX_STEPS):
        if screen.view == "groups" and screen.group == target:
            screen = await keys_then_read(KEY_OK, KEY_OK, KEY_OK)
            for _ in range(SIDEBAR_OK_TRIES):
                if screen.view == "player":
                    break
                if screen.view != "guide" or screen.group != target:
                    raise lost(screen, f"opening {target}")
                screen = await keys_then_read(KEY_OK)
            else:
                raise lost(screen, "going full screen")
            break
        if screen.view == "groups" and screen.group in SIDEBAR_MENU:
            # Its main menu (a fresh start opens on the group list, and LEFT goes past it).
            screen = await keys_then_read(KEY_RIGHT)
        elif screen.view == "groups" and screen.group is not None:
            # A row such as "All Channels" isn't a group: step onto one to count from.
            step = order.index(target) - order.index(screen.group) if screen.group in groups else 1
            screen = await press(moves(step))
        elif screen.view == "guide":
            screen = await keys_then_read(KEY_LEFT)
        elif screen.view == "player":
            screen = await keys_then_read(KEY_BACK, KEY_LEFT)
        elif screen.view == "groups":
            # No row focused (seen when Nobuffr is opened cold, 2026-12-12): RIGHT moves focus
            # into the guide, and LEFT from there focuses the playing group's row.
            screen = await keys_then_read(KEY_RIGHT)
        else:
            raise lost(screen, "looking for the group list")
    else:
        raise lost(screen, f"after moving to {target}")
    _LOGGER.debug("%s: '%s' is #%s in '%s'", name, channel.name, place, target)
    await _adb(hass, entity_id, "input keyevent " + " ".join(str(KEY_DIGIT_0 + int(d)) for d in str(place)))



# ------------------- per-group numbers, group list walked, checked by media session (Waveo)
# Waveo numbers channels 1, 2, 3 ... inside each group. Learned on an onn 4K (Waveo 2.2.3,
# 2026-12-14):
#   player   (full screen): digits tune that place in the playing group straight away; OK
#            opens its controls (Pause highlighted, so a second OK pauses); BACK opens the guide.
#   guide    the playing group's channels from 1; digits highlight that place, OK plays it in
#            the preview, the next OK goes full screen; LEFT/RIGHT move in time; BACK opens
#            the group list.
#   groups   provider order, highlight on the playing group; MOVE_HOME does nothing; OK opens
#            the highlighted group's guide.
#   session  only while full screen: "<program>, <place>. <channel name>, <details>".
# So the playing channel (and with it the group) is known before every tune, the group list is
# walked by counting from it, and the result is read back. Waveo's places can lag behind the
# playlist (an older copy: USA | Sports 128 there, 129 here), so a typed place is corrected by
# the difference seen in the same group.
GUIDE_BACK_WAIT = 1.5  # seconds after BACK (the guide, then the group list, open)
GUIDE_GROUP_WAIT = 2.0  # seconds for a group's guide to load after OK
GUIDE_DIGITS_WAIT = 3.0  # seconds Waveo waits for more digits before OK counts
GUIDE_PLAY_WAIT = 2.5  # seconds for the preview to start before OK goes full screen
GUIDE_TYPED_WAIT = 2.5  # seconds after a place typed in the player
GUIDE_READ_WAIT = 1.5  # seconds between media session reads
GUIDE_READ_TRIES = 4
GUIDE_ATTEMPTS = 3  # tunes (typed place or group route) before giving up
GUIDE_WAKE_OKS = 3  # OK presses to get from the guide or group list to full screen
GUIDE_READ_RETRIES = 4  # reads that got no answer (ADB busy) before giving up
GUIDE_RETRY_WAIT = 2.0  # seconds before reading again after no answer
SESSION_MARK = "IPTVM_SESSION"  # printed after the session lines: missing = the read failed


def digit_keys(number: int) -> str:
    return " ".join(str(KEY_DIGIT_0 + int(d)) for d in str(number))


def playing_channel(playlist: Playlist, place: int, name: str) -> Channel | None:
    """The playlist channel a numbered app reports: by name; when the name repeats, the one
    whose place is nearest (the app's copy of the playlist may be a little older)."""
    named = [c for c in playlist.channels if c.name == name]
    if len(named) < 2:
        return named[0] if named else None
    return min(named, key=lambda c: abs((playlist.position_in_group(c) or 0) - place))


def guide_route(start_group: str, channel: Channel, playlist: Playlist) -> list[tuple[str, float]]:
    """ADB shell commands, each with the seconds to wait after it, taking a numbered app
    (Waveo) from full screen in `start_group` to `channel` full screen."""
    order = playlist.category_order()
    place = playlist.position_in_group(channel)
    if place is None or channel.group not in order or start_group not in order:
        raise HomeAssistantError(f"'{channel.name}' isn't in the playlist any more")
    step = order.index(channel.group) - order.index(start_group)
    back = f"input keyevent {KEY_BACK}; sleep {GUIDE_BACK_WAIT}; input keyevent {KEY_BACK}"
    route: list[tuple[str, float]] = []
    for i, call in enumerate(key_calls([moves(step)]) if step else [[]]):
        keys = " ".join(str(k) for group in call for k in group)
        command = f"input keyevent {keys}" if keys else ""
        if i == 0:
            command = f"{back}; sleep {GUIDE_BACK_WAIT}; {command}" if command else back
        route.append((command, KEY_PAUSE))
    route.append(
        (f"input keyevent {KEY_OK}; sleep {GUIDE_GROUP_WAIT}; input keyevent {digit_keys(place)}", GUIDE_DIGITS_WAIT)
    )
    route.append((f"input keyevent {KEY_OK}; sleep {GUIDE_PLAY_WAIT}; input keyevent {KEY_OK}", GUIDE_READ_WAIT))
    return route


async def _read_numbered(hass: HomeAssistant, entity_id: str, package: str) -> tuple[int, str] | None:
    """What the app reports (None: nothing plays full screen). A read that gets no answer
    (the box's ADB connection busy) is read again, never taken for "not full screen": the
    caller would press OK, which in the player opens its controls (a second OK pauses)."""
    for attempt in range(GUIDE_READ_RETRIES):
        if attempt:
            await asyncio.sleep(GUIDE_RETRY_WAIT)
        output = await _adb_output(hass, entity_id, f"{session_command(package)}; echo {SESSION_MARK}", 10)
        if output and SESSION_MARK in output:
            return parse_numbered_session(output)
        _LOGGER.debug("No media session answer from %s, reading again", entity_id)
    raise HomeAssistantError(f"Lost the ADB connection to {entity_id} while checking the channel")


async def _await_numbered(
    hass: HomeAssistant, entity_id: str, package: str, name: str
) -> tuple[int, str] | None:
    """Read the session until it reports `name`, for GUIDE_READ_TRIES reads; the last seen."""
    seen: tuple[int, str] | None = None
    for i in range(GUIDE_READ_TRIES):
        if i:
            await asyncio.sleep(GUIDE_READ_WAIT)
        seen = await _read_numbered(hass, entity_id, package)
        if seen is not None and seen[1] == name:
            break
    return seen


async def async_tune_via_guide(
    hass: HomeAssistant,
    entity_id: str,
    channel: Channel,
    playlist: Playlist,
    app: IPTVApp,
) -> None:
    """Tune an app that numbers channels per group and reports the place it plays (Waveo):
    type the place when the channel is in the playing group, else walk the group list from
    the playing group. Every step is read back from the media session (see above)."""
    place = playlist.position_in_group(channel)
    if place is None or channel.group not in playlist.category_order():
        raise HomeAssistantError(f"'{channel.name}' isn't in the playlist any more")
    seen = await _read_numbered(hass, entity_id, app.package)
    presses = 0
    while seen is None and presses < GUIDE_WAKE_OKS:
        # Its guide or group list: OK opens the group, plays the highlighted channel, then
        # goes full screen, where the session says what plays.
        presses += 1
        await _adb(hass, entity_id, f"input keyevent {KEY_OK}")
        await asyncio.sleep(GUIDE_PLAY_WAIT)
        seen = await _read_numbered(hass, entity_id, app.package)
    if seen is None:
        raise HomeAssistantError(
            f"{app.name} isn't playing a channel full screen: start any channel in {app.name}, then try again"
        )
    typed: int | None = None  # the place typed last (in the player or the group's guide)
    for attempt in range(GUIDE_ATTEMPTS + 1):
        seen_place, seen_name = seen
        current = playing_channel(playlist, seen_place, seen_name)
        if (current is not None and current.index == channel.index) or (
            seen_name == channel.name and seen_place == typed
        ):
            _LOGGER.debug("%s: '%s' plays (#%s in '%s')", app.name, channel.name, seen_place, channel.group)
            return
        if attempt == GUIDE_ATTEMPTS:
            break
        if current is None or current.group not in playlist.category_order():
            raise HomeAssistantError(
                f"{app.name} plays '{seen_name}', which isn't in this playlist, so the way to "
                f"'{channel.name}' is unknown: is {app.name} on the same playlist?"
            )
        if current.group == channel.group:
            # Same group: type the place, shifted by any difference between the app's copy
            # of the playlist and this one (seen on the channel playing).
            ours = playlist.position_in_group(current) or seen_place
            target = place + seen_place - ours
            if target < 1:
                target = place
            _LOGGER.debug("%s: typing #%s for '%s' in '%s'", app.name, target, channel.name, channel.group)
            await _adb(hass, entity_id, f"input keyevent {digit_keys(target)}")
            typed = target
            await asyncio.sleep(GUIDE_TYPED_WAIT)
        else:
            route = guide_route(current.group, channel, playlist)
            _LOGGER.debug(
                "%s: '%s' is #%s in '%s', from '%s' (%d ADB calls)",
                app.name,
                channel.name,
                place,
                channel.group,
                current.group,
                len(route),
            )
            for command, wait in route:
                await _adb(hass, entity_id, command)
                if wait:
                    await asyncio.sleep(wait)
            typed = place
        seen = await _await_numbered(hass, entity_id, app.package, channel.name)
        if seen is None:
            # Stopped in the guide (an OK lost while it waited for digits): go full screen.
            await _adb(hass, entity_id, f"input keyevent {KEY_OK}")
            seen = await _await_numbered(hass, entity_id, app.package, channel.name)
        if seen is None:
            raise HomeAssistantError(f"{app.name} didn't come back to full screen on the way to '{channel.name}'")
    raise HomeAssistantError(f"{app.name} opened '{seen[1]}' instead of '{channel.name}'")


# ------------------------------------------------------------ a link to the channel (Nuvio)
# Nuvio + IPTV (com.nuvio.livetv, 1.2.0-beta.6.2, checked 2026-12-19 on an onn 4K Pro) opens
# nuvio://livetv/channel/<key> full screen, the links its own Android TV home-screen rows use;
# an unknown key opens its guide instead. The key is "<its playlist id>|<tvg-id>|<name>",
# "#2", "#3" ... added for a repeat of the same tvg-id and name, in playlist order (source:
# homelessbrian/NuvioPlusIPTV, LiveTvRepository). The playlist id is a random UUID the app
# keeps to itself, but its backups (automatic ones too) are written to the shared Download
# folder. They hold the playlist logins, so only UUIDs are cut out of them on the device.
LINK_BACKUP_DIR = "/sdcard/Download/Nuvio + IPTV"
LINK_MARK = "IPTVM_IDS"  # printed after the ids: missing = the read failed
LINK_WAIT = 20.0  # seconds for the channel to show in the media session (a cold start loads first)
LINK_POLL = 0.5  # seconds before each media session read
# The call that sends the link then looks at the media session on the device for up to this
# many seconds, by the device's uptime clock (a look takes about 0.4 s and sleep 0.25 about
# 0.5 s on the onn), so the call stays well under the Android TV integration's 9 s ADB timeout.
LINK_DEVICE_WAIT = 4.0
LINK_LOOP_WAIT = 0.25  # seconds between looks
LINK_SENDS = 3  # sends of the link when the device gives no answer (the command was skipped)
_UUID = "[0-9a-f]\\{8\\}-[0-9a-f]\\{4\\}-[0-9a-f]\\{4\\}-[0-9a-f]\\{4\\}-[0-9a-f]\\{12\\}"
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

# Device -> playlist fingerprint -> the app's playlist id that worked.
_link_ids: dict[str, dict[str, str]] = {}


def link_ids_command() -> str:
    """Shell command: the UUIDs that follow an "id" key in the app's backups, newest file
    first, nothing else (the backups also hold playlist logins), then LINK_MARK."""
    return (
        f"cd '{LINK_BACKUP_DIR}' 2>/dev/null && ls -t | grep -F .nptv | head -n 5"
        " | while IFS= read -r f; do"
        f" grep -o '[^a-zA-Z]id[^0-9a-zA-Z]\\{{1,6\\}}{_UUID}' \"$f\" | grep -o '{_UUID}';"
        f" done; echo {LINK_MARK}"
    )


def parse_link_ids(output: str) -> list[str] | None:
    """The playlist ids in link_ids_command output, newest first, no repeats; None when the
    read failed."""
    if LINK_MARK not in output:
        return None
    ids: list[str] = []
    for line in output.splitlines():
        line = line.strip()
        if _UUID_RE.match(line) and line not in ids:
            ids.append(line)
    return ids


def link_key(playlist: Playlist, channel: Channel, playlist_id: str) -> str:
    """The app's key for `channel`: playlist id, tvg-id and name, with "#n" for the n-th
    channel of the playlist with the same tvg-id and name."""
    base = f"{playlist_id}|{channel.tvg_id or ''}|{channel.name}"
    seen = 0
    for ch in playlist.channels:
        if ch.name == channel.name and (ch.tvg_id or "") == (channel.tvg_id or ""):
            seen += 1
            if ch.index == channel.index:
                break
    return base if seen <= 1 else f"{base}#{seen}"


def link_command(package: str, key: str) -> str:
    """Shell command opening the channel with this key (percent-encoded: no shell syntax)."""
    if not re.fullmatch(r"[\w.]+", package):
        raise ServiceValidationError(f"Invalid Android package name: {package}")
    link = "nuvio://livetv/channel/" + quote(key, safe="")
    return f"am start -a android.intent.action.VIEW -d '{link}' {package}"


def link_wait_command(package: str, key: str, name: str) -> str:
    """Shell command: open the link, wait on the device (up to LINK_DEVICE_WAIT seconds by its
    clock) until the app reports `name`, then print its media session lines and SESSION_MARK.
    One ADB call: each call costs the integration a full update of the entity."""
    wanted = shlex.quote(f"description={name}, ")
    look = (
        f"dumpsys media_session 2>/dev/null | grep -A 30 'package={package}' | grep -m 1 description="
        f" | grep -qF -- {wanted}"
    )
    return (
        # t: the device's uptime in 1/100 s ("date +%s%N" jumped back by seconds on the onn).
        "t() { IFS=. read a b r </proc/uptime; echo $((a*100+1${b%% *}-100)); }; s=$(t);"
        f" {link_command(package, key)} >/dev/null 2>&1; i=0;"
        f" while [ $(( $(t) - s )) -lt {int(LINK_DEVICE_WAIT * 100)} ] && ! {{ {look}; }};"
        f" do sleep {LINK_LOOP_WAIT}; i=$((i+1)); done;"
        f" {session_command(package)}; echo \"looks=$i ms=$(( ($(t) - s) * 10 ))\";"
        f" echo {SESSION_MARK}"
    )


def playlist_fingerprint(playlist: Playlist) -> str:
    """Tells the TV's playlists apart (the app's id that worked is kept per playlist)."""
    return "\n".join(f"{ch.tvg_id or ''}|{ch.name}" for ch in playlist.channels[:20])


async def _async_link_ids(hass: HomeAssistant, entity_id: str) -> list[str]:
    output = await _adb_output(hass, entity_id, link_ids_command(), 15)
    ids = parse_link_ids(output or "")
    if ids is None:
        raise HomeAssistantError("Lost the ADB connection while reading Nuvio's backups")
    return ids


async def _async_shows(hass: HomeAssistant, entity_id: str, package: str, name: str) -> bool:
    """Read the app's media session until it reports `name`, for up to LINK_WAIT seconds."""
    deadline = time.monotonic() + LINK_WAIT
    while True:
        await asyncio.sleep(LINK_POLL)
        output = await _adb_output(hass, entity_id, session_command(package), 10)
        seen, _ = parse_session(output or "")
        if seen == name:
            return True
        if time.monotonic() >= deadline:
            return False


async def async_tune_via_link(
    hass: HomeAssistant, entity_id: str, channel: Channel, playlist: Playlist, app: IPTVApp
) -> None:
    """Open the channel from a link to it, then check the name the app reports. The app's
    playlist id comes from its backups (read again only when the one kept fails); with
    several, each is tried and the one that worked is kept for this playlist."""
    known = _link_ids.setdefault(entity_id, {})
    print_key = playlist_fingerprint(playlist)
    tried: set[str] = set()

    async def attempt(playlist_id: str) -> bool:
        tried.add(playlist_id)
        key = link_key(playlist, channel, playlist_id)
        sent = False
        seen: str | None = None
        for _ in range(LINK_SENDS):
            started = time.monotonic()
            output = await _adb_output(hass, entity_id, link_wait_command(app.package, key, channel.name), 12)
            sent = output is not None and SESSION_MARK in output
            seen, _ = parse_session(output or "") if sent else (None, False)
            device = m.group(0) if output and (m := re.search(r"looks=\d+ ms=\d+", output)) else "no answer"
            _LOGGER.debug(
                "%s: link for '%s' answered in %.1f s (on the device: %s), the app reports '%s'",
                app.name, channel.name, time.monotonic() - started, device, seen,
            )
            if sent:
                break
            # No answer: the Android TV integration skipped the command (its connection was in
            # use) or lost the answer. Look whether the link went through, else send it again.
            await asyncio.sleep(LINK_POLL)
            seen, _ = parse_session(await _adb_output(hass, entity_id, session_command(app.package), 10) or "")
            if seen == channel.name:
                break
        if not sent and seen != channel.name:
            raise HomeAssistantError(
                f"Couldn't send the link for '{channel.name}' to {app.name}: the Android TV "
                "integration's ADB connection stayed busy. Try again"
            )
        if seen == channel.name or (
            sent and await _async_shows(hass, entity_id, app.package, channel.name)
        ):
            known[print_key] = playlist_id
            _LOGGER.debug("%s: '%s' opened from its link", app.name, channel.name)
            return True
        _LOGGER.debug("%s: '%s' didn't open with playlist %s", app.name, channel.name, playlist_id)
        return False

    if (good := known.get(print_key)) is not None and await attempt(good):
        return
    ids = await _async_link_ids(hass, entity_id)
    if not ids:
        raise HomeAssistantError(
            f"{app.name} has no backup on this device, so its playlist id is unknown: in "
            f"{app.name}, save a backup on this TV (Settings, Backup), then try again"
        )
    for playlist_id in ids:
        if playlist_id not in tried and await attempt(playlist_id):
            return
    known.pop(print_key, None)
    raise HomeAssistantError(
        f"{app.name} didn't play '{channel.name}': it may not have this playlist, or its copy "
        f"may be out of date (refresh the playlist in {app.name}; if you added it again, save "
        "a new backup there)"
    )


# ------------------------------------------------------------- IPTV Deck links
# IPTV Deck 1.14+ (docs: iptv-deck.com/docs/watching/home-automation): a link sent over ADB to
# its RemoteControl activity opens a channel by id (Xtream stream id or tvg-id); its
# now-playing provider (readable only by ADB and the system) gives the stream id playing as
# channel_id "<playlist key>:live:<stream id>". An unknown id leaves the channel as it was
# (seen on an onn 4K Pro 2nd gen, IPTV Deck 1.14.1, 2026-12-28).
ID_LINK_ACTIVITY = ".RemoteControl"
ID_LINK_MARK = "IPTVM_DECK"  # printed last: missing = the call was skipped or lost
ID_LINK_NO_ACTIVITY = "IPTVM_NO_LINK"  # printed when the app has no RemoteControl (before 1.14)
# The tune only sends the link (about 0.1 s; 2 s when the app was in the background); the TV
# checks the stream id afterwards, in the background (a now-playing read takes about 1.5 s:
# content query starts a process), for up to this many seconds (a cold start loads first).
ID_LINK_WAIT = 20.0
ID_LINK_RETRY_OLD = 3600.0  # seconds before an app without links is tried with a link again
_NOW_PLAYING_ID_RE = re.compile(r"channel_id=[^\s,]*:live:(\d+)\s*$", re.MULTILINE)
_NOW_PLAYING_STATE_RE = re.compile(r"^Row: \d+ state=([a-z]+)", re.MULTILINE)
_NOW_PLAYING_TITLE_RE = re.compile(r"^Row: \d+ state=[a-z]+, title=([^,\n]*)", re.MULTILINE)

# Device -> time (monotonic) its app was seen without the RemoteControl activity.
_no_id_link: dict[str, float] = {}


def id_link(channel: Channel) -> tuple[str, str | None] | None:
    """(link, stream id to check) for the channel: by its Xtream stream id (checked), else by
    its tvg-id (not checked: tvg-ids repeat); None without either."""
    if (stream_id := xtream_stream_id(channel.url)) is not None:
        return f"iptvplayer://play/channel?id={stream_id}", stream_id
    if channel.tvg_id:
        return "iptvplayer://play/channel?id=" + quote(channel.tvg_id, safe=""), None
    return None


def now_playing_command(package: str) -> str:
    """Shell command: the state, title and channel id the app's now-playing provider gives
    (not its replay link or description)."""
    if not re.fullmatch(r"[\w.]+", package):
        raise ValueError("unsafe package")
    return (
        f"content query --uri content://{package}.nowplaying/current 2>/dev/null"
        # state and title open the row; channel_id follows the description (which can hold
        # anything, new lines included): the last one is the provider's.
        " | grep -oE '^Row: [0-9]+ state=[a-z]+, title=[^,]*|, channel_id=[^, ]*'"
    )


def parse_now_playing(output: str) -> tuple[str | None, str | None, str | None]:
    """(stream id, state, title) from now_playing_command output."""
    sids = _NOW_PLAYING_ID_RE.findall(output or "")
    state = _NOW_PLAYING_STATE_RE.search(output or "")
    title = _NOW_PLAYING_TITLE_RE.search(output or "")
    return (
        sids[-1] if sids else None,
        state.group(1) if state else None,
        title.group(1).strip() if title else None,
    )


def id_link_command(package: str, link: str) -> str:
    """Shell command: send the link to the app's RemoteControl activity; print
    ID_LINK_NO_ACTIVITY if the app has none, then ID_LINK_MARK."""
    if not re.fullmatch(r"[\w.]+", package):
        raise ServiceValidationError(f"Invalid Android package name: {package}")
    if not re.fullmatch(r"iptvplayer://play/channel\?id=[A-Za-z0-9_.~%-]+", link):
        raise ServiceValidationError(f"Unsafe link: {link}")
    return (
        f"am start -n {package}/{ID_LINK_ACTIVITY} -d '{link}' 2>&1"
        f" | grep -qE 'does not exist|Error type' && echo {ID_LINK_NO_ACTIVITY}; echo {ID_LINK_MARK}"
    )


async def async_tune_via_id_link(
    hass: HomeAssistant, entity_id: str, channel: Channel, app: IPTVApp
) -> bool:
    """Send the link to the channel's id. False when it can't be done this way (the app
    predates links, or the channel has no id): the caller asks for the channel by name
    instead. The TV checks the stream id the app reports afterwards, in the background."""
    found = id_link(channel)
    if found is None:
        return False
    link, stream_id = found
    if (since := _no_id_link.get(entity_id)) is not None:
        if time.monotonic() - since < ID_LINK_RETRY_OLD:
            return False
        _no_id_link.pop(entity_id, None)
    for _ in range(LINK_SENDS):
        started = time.monotonic()
        output = await _adb_output(hass, entity_id, id_link_command(app.package, link), 10)
        if output is not None and ID_LINK_MARK in output:
            if ID_LINK_NO_ACTIVITY in output:
                _no_id_link[entity_id] = time.monotonic()
                _LOGGER.info(
                    "%s on %s doesn't open links (IPTV Deck 1.14 or later does): asking for "
                    "'%s' by name instead",
                    app.name, entity_id, channel.name,
                )
                return False
            _LOGGER.debug(
                "%s: link for '%s' sent in %.1f s", app.name, channel.name, time.monotonic() - started
            )
            return True
        # No answer: the Android TV integration skipped the command (its connection was in
        # use) or lost the answer. Look whether the link went through, else send it again.
        _LOGGER.debug("%s: no answer to the link for '%s'", app.name, channel.name)
        if stream_id is not None:
            await asyncio.sleep(LINK_POLL)
            seen, _, _ = parse_now_playing(
                await _adb_output(hass, entity_id, now_playing_command(app.package), 10) or ""
            )
            if seen == stream_id:
                return True
    raise HomeAssistantError(
        f"Couldn't send the link for '{channel.name}' to {app.name}: the Android TV "
        "integration's ADB connection stayed busy. Try again"
    )
