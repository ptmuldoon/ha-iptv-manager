"""Find media players and the IPTV apps installed on them."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import logging
import re
import time

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import METHOD_ANDROID_INTENT, METHOD_CHANNEL_NUMBER

_LOGGER = logging.getLogger(__name__)

ANDROID_PLATFORMS = {"androidtv", "androidtv_remote"}

# Integrations known to play a raw stream URL through media_player.play_media.
STREAM_PLATFORMS = {
    "kodi": "Kodi",
    "cast": "Chromecast",
    "dlna_dmr": "DLNA renderer",
    "vlc_telnet": "VLC",
    "jellyfin": "Jellyfin",
    "squeezebox": "Squeezebox",
    "mpd": "MPD",
    "roku": "Roku",
    "apple_tv": "Apple TV (AirPlay)",
}
PLATFORM_LABELS = {
    "androidtv": "Android TV / Fire TV (ADB)",
    "androidtv_remote": "Android TV Remote",
    **STREAM_PLATFORMS,
}


NUMBERS_PLAYLIST = "playlist"
NUMBERS_GROUP = "group"
# Asked for each channel by name (Android's "play from search") instead of a number: the
# app's own numbers can't be relied on (IPTV Deck takes 4 digits, and after a channel is
# opened by name its numbers count within that channel's category or search results).
NUMBERS_NAME = "name"
# 1, 2, 3 ... inside each category, like NUMBERS_GROUP, but the app's screen can't be read
# (TiviMate draws its own views and blocks screenshots): the category list is walked by
# counting D-pad presses from its top, unchecked. ADB only.
NUMBERS_GROUP_BLIND = "group_blind"
# 1, 2, 3 ... inside each category, typed in the full-screen player; the category is chosen
# in the app's group sidebar and checked on screen (Nobuffr since its 2026-12-10 update). ADB only.
NUMBERS_GROUP_SIDEBAR = "group_sidebar"
# 1, 2, 3 ... inside each category; a number typed in the full-screen player opens that place
# in the group playing, and the media session says which place and channel play (Waveo). The
# group list (BACK twice from the player) is walked by counting from the playing group, then
# checked through the media session. ADB only.
NUMBERS_GROUP_GUIDE = "group_guide"
# Opened straight from a link to the channel (Nuvio + IPTV: nuvio://livetv/channel/<key>,
# key = "<the app's playlist id>|<tvg-id>|<name>"), checked through the media session. The
# app's playlist id is read from its backup files on the device. ADB only.
NUMBERS_LINK = "link"


@dataclass(slots=True, frozen=True)
class IPTVApp:
    """An Android app that can show IPTV channels."""

    package: str
    name: str
    # channel_number: the app keeps the playlist itself; type the number to tune.
    # android_intent: a video player; hand it the stream URL.
    mode: str
    # How the app numbers channels: NUMBERS_PLAYLIST (the playlist's channel number),
    # NUMBERS_GROUP (1, 2, 3 ... inside each category; the category is opened first) or
    # NUMBERS_NAME (not by number: the app is asked for the channel by name; ADB only) or
    # NUMBERS_GROUP_BLIND (per category, the category list walked without reading the screen).
    numbers: str = NUMBERS_PLAYLIST
    # The longest channel number the app takes from the remote (0: no limit).
    max_digits: int = 0
    # NUMBERS_GROUP_BLIND: rows above the playlist's first category in the app's category
    # list (TiviMate: Favorites, All channels).
    rows_above: int = 0
    # A key that, held like a remote while the app plays full screen, returns to its previous
    # channel (iMPlayer: RIGHT). Used for "last channel", checked; the usual route after.
    recall_key: int | None = None
    # A key that, pressed once while the app plays full screen, returns to its previous
    # channel (TiviMate: RIGHT). Used for "last channel"; not checked (the user's choice).
    recall_tap_key: int | None = None
    # METHOD_ANDROID_INTENT: the activity the stream link is sent to (instead of letting the
    # app pick). VLC's StartActivity silently ignores a link already in its play queue
    # (seen 2026-12-13: WGRZ after ESPN); its video player takes it every time.
    player_activity: str | None = None
    # METHOD_ANDROID_INTENT: extras added to the stream link, as `am start` arguments.
    # MX Player asks "resume from where you stopped?" for a link it played before and waits;
    # a start position skips the question (seen 2026-12-13).
    intent_extras: str = ""
    # The media session description is "<program>, <place>. <channel name>, <details>"
    # (Waveo) instead of "<channel name>, ..." (iMPlayer).
    session_numbered: bool = False
    # The media session description is "<program>, <channel name>, <details>" (TiviMate 6.0;
    # earlier TiviMate reports nothing) instead of "<channel name>, ..." (iMPlayer).
    session_subtitle: bool = False
    # NUMBERS_NAME: the app also opens a channel from a link to its stream id and reports the
    # stream id playing (IPTV Deck 1.14+: iptvplayer://play/channel?id=<id> sent to its
    # RemoteControl activity, content://<package>.nowplaying/current). Tried first; the name
    # is asked for when the app is older or the channel has no id.
    id_link: bool = False


KNOWN_APPS: dict[str, IPTVApp] = {
    app.package: app
    for app in (
        IPTVApp("com.tvlok.app", "TvLok", METHOD_CHANNEL_NUMBER),
        IPTVApp("ar.tvplayer.tv", "TiviMate", METHOD_CHANNEL_NUMBER, NUMBERS_GROUP_BLIND, rows_above=2, recall_tap_key=22, session_subtitle=True),
        IPTVApp("com.nobuffr.app", "Nobuffr", METHOD_CHANNEL_NUMBER, NUMBERS_GROUP_SIDEBAR, recall_tap_key=22),
        IPTVApp("com.mistykuu.iptvdeck", "IPTV Deck", METHOD_CHANNEL_NUMBER, NUMBERS_NAME, 4, id_link=True),
        IPTVApp("com.myiptvonline.implayer", "iMPlayer", METHOD_CHANNEL_NUMBER, NUMBERS_GROUP, recall_key=22),
        IPTVApp("com.smartwave.wavetvplayer", "Waveo", METHOD_CHANNEL_NUMBER, NUMBERS_GROUP_GUIDE, session_numbered=True),
        IPTVApp("com.nuvio.livetv", "Nuvio + IPTV", METHOD_CHANNEL_NUMBER, NUMBERS_LINK),
        IPTVApp("studio.scillarium.ottnavigator", "OTT Navigator", METHOD_CHANNEL_NUMBER),
        IPTVApp("se.hedekonsult.sparkle", "Sparkle TV", METHOD_CHANNEL_NUMBER),
        IPTVApp("com.nst.iptvsmarterstvbox", "IPTV Smarters Pro", METHOD_CHANNEL_NUMBER),
        IPTVApp("com.niklabs.pp", "Perfect Player", METHOD_CHANNEL_NUMBER),
        IPTVApp("org.videolan.vlc", "VLC", METHOD_ANDROID_INTENT, player_activity=".gui.video.VideoPlayerActivity"),
        IPTVApp("com.mxtech.videoplayer.ad", "MX Player", METHOD_ANDROID_INTENT, intent_extras="--ei position 0"),
        IPTVApp("com.mxtech.videoplayer.pro", "MX Player Pro", METHOD_ANDROID_INTENT, intent_extras="--ei position 0"),
        IPTVApp("com.brouken.player", "Just Player", METHOD_ANDROID_INTENT),
        IPTVApp("org.xbmc.kodi", "Kodi (Android)", METHOD_ANDROID_INTENT),
    )
}


# Package-name parts that say nothing about which app it is.
_GENERIC_PARTS = {
    "com", "org", "net", "io", "co", "app", "apps", "android", "androidtv", "atv",
    "tv", "mobile", "release", "prod", "client", "main",
}


def pretty_app_name(package: str) -> str:
    """Best-effort readable name from a package: 'com.tvlok.app' -> 'Tvlok'."""
    parts = [
        p for p in package.lower().split(".")
        if p and p not in _GENERIC_PARTS and len(p) > 2
    ]
    word = parts[-1] if parts else package.split(".")[-1]
    return word[:1].upper() + word[1:]


def app_display_name(package: str, custom_names: dict[str, str] | None = None) -> str:
    """Name to show for an app: your own name, then a known name, then a guess."""
    if custom_names and custom_names.get(package):
        return custom_names[package]
    if package in KNOWN_APPS:
        return KNOWN_APPS[package].name
    return pretty_app_name(package)


# Android packages -> the names the same apps have on Roku and Apple TV, so one app
# button works on all of them. Names are matched case-insensitively, and "Plex" also matches
# "Plex - Free Movies & TV" (but "YouTube" never matches "YouTube TV").
ROKU_APP_NAMES: dict[str, list[str]] = {
    "com.google.android.youtube.tv": ["YouTube"],
    "com.amazon.firetv.youtube": ["YouTube"],
    "com.netflix.ninja": ["Netflix"],
    "com.amazon.amazonvideo.livingroom": ["Prime Video", "Amazon Prime Video"],
    "com.disney.disneyplus": ["Disney Plus", "Disney+"],
    "com.cbs.ott": ["Paramount Plus", "Paramount+"],
    "com.plexapp.android": ["Plex"],
    "com.mb.android": ["Emby"],
    "com.hulu.livingroomplus": ["Hulu"],
    "com.wbd.stream": ["Max", "HBO Max"],
    "com.peacocktv.peacockandroid": ["Peacock TV", "Peacock"],
    "com.spotify.tv.android": ["Spotify"],
}


def match_roku_app(sources: list[str], app: str) -> str | None:
    """The Roku source (app name) for an app given as a Roku name or an Android package."""
    wanted = [app, *ROKU_APP_NAMES.get(app, [])]
    if "." in app and app not in ROKU_APP_NAMES:
        wanted.append(app_display_name(app))
    folded = {source.casefold(): source for source in sources}
    for name in wanted:
        if (source := folded.get(name.casefold())) is not None:
            return source
    for name in wanted:
        prefix = name.casefold() + " - "  # "Plex - Free Movies & TV", not "YouTube TV"
        if (source := next((s for s in sources if s.casefold().startswith(prefix)), None)):
            return source
    return None


def roku_installed(sources: list[str]) -> list[str]:
    """Roku app names plus the Android packages they stand for (for the card's app buttons)."""
    names = [s for s in sources if s != "Home"]
    packages = [p for p in ROKU_APP_NAMES if match_roku_app(names, p)]
    return sorted({*names, *packages})


def get_app(package: str | None) -> IPTVApp | None:
    """Known app profile, or a channel-number profile for a custom package."""
    if not package:
        return None
    return KNOWN_APPS.get(package) or IPTVApp(package, package, METHOD_CHANNEL_NUMBER)


@dataclass(slots=True, frozen=True)
class DiscoveredPlayer:
    """A media player and how it would be controlled."""

    entity_id: str
    name: str
    platform: str

    @property
    def is_android(self) -> bool:
        return self.platform in ANDROID_PLATFORMS

    @property
    def is_supported(self) -> bool:
        return self.is_android or self.platform in STREAM_PLATFORMS

    @property
    def description(self) -> str:
        label = PLATFORM_LABELS.get(self.platform, self.platform)
        if self.is_android:
            how = "tunes through the IPTV app"
        elif self.platform in STREAM_PLATFORMS:
            how = "plays the stream directly"
        else:
            how = "will try play_media with the stream URL"
        return f"**{self.name}** ({label}): {how}"


def discover_players(hass: HomeAssistant) -> list[DiscoveredPlayer]:
    """All enabled media players, supported ones first."""
    players = []
    for entry in er.async_get(hass).entities.values():
        if entry.domain != "media_player" or entry.disabled_by or entry.platform == "group":
            continue
        state = hass.states.get(entry.entity_id)
        name = state.name if state else (entry.name or entry.original_name or entry.entity_id)
        players.append(DiscoveredPlayer(entry.entity_id, name, entry.platform))
    players.sort(key=lambda p: (not p.is_android, not p.is_supported, p.name.casefold()))
    return players


# Words that suggest an app is an IPTV app (used to sort apps we don't know).
# A word of the package or app name must start with one ("tivimate", "ottnavigator"), so
# "connectivity" isn't TiviMate; "iptv" may sit anywhere in a word ("myiptvonline").
IPTV_HINTS = (
    "iptv", "tivi", "ott", "tvplayer", "nobuffr", "smarters",
    "xtream", "m3u", "sparkle", "televizo", "purple", "perfectplayer",
)
# Home screens and system apps that are never the IPTV app.
NOT_APPS = ("launcher", "systemui", "com.android.settings", "com.google.android.katniss", "screensaver", "dreams")


def is_video_player(package: str) -> bool:
    """A known video player that IPTV Manager hands the stream link (VLC, MX Player ...)."""
    app = KNOWN_APPS.get(package)
    return app is not None and app.mode == METHOD_ANDROID_INTENT


def looks_like_iptv(package: str, name: str | None = None) -> bool:
    """Known IPTV app, or a package/app name containing an IPTV-ish word."""
    if package in KNOWN_APPS:
        return KNOWN_APPS[package].mode == METHOD_CHANNEL_NUMBER
    if package in ROKU_APP_NAMES:
        return False  # a known streaming service (Paramount+ is com.cbs.ott)
    words = re.split(r"[^a-z0-9]+", f"{package} {name or ''}".lower())
    return any(
        word.startswith(hint) or (hint == "iptv" and hint in word)
        for word in words
        for hint in IPTV_HINTS
    )


@dataclass(slots=True)
class DetectedApp:
    """An app found on one or more players."""

    package: str
    name: str | None = None  # friendly name if the player reported one
    installed_on: list[str] = field(default_factory=list)
    open_on: list[str] = field(default_factory=list)

    @property
    def display_name(self) -> str:
        if self.package in KNOWN_APPS:
            return KNOWN_APPS[self.package].name
        if self.name and self.name != self.package:
            return self.name
        return pretty_app_name(self.package)

    @property
    def sort_key(self) -> tuple[int, str]:
        rank = 0 if self.package in KNOWN_APPS else 1 if looks_like_iptv(self.package, self.name) else 2
        return (rank, self.display_name.casefold())

    @property
    def label(self) -> str:
        where = []
        if self.open_on:
            where.append(f"open on {', '.join(self.open_on)}")
        if self.installed_on:
            where.append(f"installed on {', '.join(self.installed_on)}")
        name = self.display_name
        if name != self.package:
            name = f"{name} ({self.package})"
        mark = "✓ " if self.sort_key[0] < 2 else ""
        return f"{mark}{name}: {'; '.join(where)}"


async def _installed_packages_adb(
    hass: HomeAssistant, entity_id: str, include_system: bool = False
) -> tuple[set[str], str | None]:
    """Ask an ADB-connected device for its packages. Returns (packages, error).

    By default only user-installed apps; include_system adds preinstalled ones too
    (YouTube and Netflix often ship with the device).
    """
    command = "pm list packages" if include_system else "pm list packages -3"
    try:
        async with asyncio.timeout(20):
            response = await hass.services.async_call(
                "androidtv",
                "adb_command",
                {"entity_id": entity_id, "command": command},
                blocking=True,
                return_response=True,
            )
    except Exception as err:  # noqa: BLE001 - device asleep, ADB off, etc.
        _LOGGER.debug("Could not list packages on %s: %r", entity_id, err)
        return set(), str(err) or type(err).__name__
    output = ""
    if isinstance(response, dict):
        output = str((response.get(entity_id) or {}).get("adb_response") or "")
    packages = {
        line.split(":", 1)[1].strip()
        for line in output.splitlines()
        if line.startswith("package:")
    }
    if not packages:
        return set(), "no app list came back (is the device awake and ADB connected?)"
    return packages, None


_INSTALLED_CACHE = "iptv_manager_installed_apps"
_INSTALLED_TTL = 6 * 3600       # a good list is reused for 6 hours
_INSTALLED_RETRY = 5 * 60       # after a failure, ask the device again after 5 minutes


async def async_installed_packages(hass: HomeAssistant, entity_id: str) -> list[str] | None:
    """Every package on an ADB player (system apps included), cached; None if unknown.

    Roku and Apple TV players report their app names, plus the Android packages those
    apps match.

    None means "can't tell" (not an ADB player, device asleep, ADB off), so callers
    should treat every app as possibly installed.
    """
    entry = er.async_get(hass).async_get(entity_id)
    if entry is not None and entry.platform in ("roku", "apple_tv"):
        # The Roku and Apple TV integrations already list the installed apps (by name).
        state = hass.states.get(entity_id)
        if state is None or state.state in ("unavailable", "unknown"):
            return None  # an unreachable device still shows its last app list
        sources = list(state.attributes.get("source_list") or [])
        return roku_installed(sources) if len(sources) > 1 else None
    if entry is None or entry.platform != "androidtv":
        return None
    cache: dict[str, tuple[float, list[str] | None]] = hass.data.setdefault(_INSTALLED_CACHE, {})
    locks: dict[str, asyncio.Lock] = hass.data.setdefault(f"{_INSTALLED_CACHE}_locks", {})
    async with locks.setdefault(entity_id, asyncio.Lock()):  # one ADB call at a time per player
        now = time.monotonic()
        if (cached := cache.get(entity_id)) is not None:
            at, packages = cached
            if now - at < (_INSTALLED_TTL if packages is not None else _INSTALLED_RETRY):
                return packages
        found, error = await _installed_packages_adb(hass, entity_id, include_system=True)
        packages = None if error else sorted(found)
        cache[entity_id] = (time.monotonic(), packages)
        return packages


async def async_detect_apps(
    hass: HomeAssistant, entity_ids: list[str]
) -> tuple[dict[str, DetectedApp], list[str]]:
    """Find apps on the Android players. Returns (package -> app, notes for the user).

    ADB players report every user-installed app. Every Android player also
    reports the app that is open right now.
    """
    registry = er.async_get(hass)
    found: dict[str, DetectedApp] = {}
    notes: list[str] = []

    async def check(entity_id: str) -> None:
        entry = registry.async_get(entity_id)
        if entry is None or entry.platform not in ANDROID_PLATFORMS:
            return
        state = hass.states.get(entity_id)
        name = state.name if state else entity_id

        if entry.platform == "androidtv":
            packages, error = await _installed_packages_adb(hass, entity_id)
            if error:
                notes.append(f"Couldn't read the installed apps on {name} over ADB: {error}.")
            for package in packages:
                found.setdefault(package, DetectedApp(package)).installed_on.append(name)

        current = state.attributes.get("app_id") if state else None
        if state is None or state.state in ("off", "unavailable", "unknown"):
            notes.append(f"{name} is {state.state if state else 'not found'}, so its open app can't be seen.")
        elif not current:
            notes.append(f"{name} isn't reporting which app is open.")
        elif any(word in current.lower() for word in NOT_APPS):
            if entry.platform == "androidtv_remote":
                notes.append(
                    f"{name} is on the home screen. Open your IPTV app on it, then tick "
                    "'Search again'."
                )
        else:
            app = found.setdefault(current, DetectedApp(current))
            app.name = app.name or state.attributes.get("app_name")
            app.open_on.append(name)

    await asyncio.gather(*(check(eid) for eid in entity_ids))
    return found, notes
