"""Checks for apps tuned by name (IPTV Deck), Home Assistant stubbed out.
Run: python dev/test_deck.py

IPTV Deck 1.11.0 on an onn 4K Pro (2026-12-10) took at most 4 typed digits, and after a
channel was opened by name its typed numbers counted within that channel's category or
search results, so IPTV Manager always asks it for the channel by name (play from search).
Nothing talks to a real device.
"""
import asyncio, html, importlib.util, pathlib, shlex, sys, types
_here = pathlib.Path(__file__).resolve().parents[1]
PKG = str(_here if (_here / "player.py").exists() else _here / "custom_components" / "iptv_manager")
def mod(name, **kw):
    m = types.ModuleType(name); m.__dict__.update(kw); sys.modules[name] = m; return m
class HAErr(Exception): pass
mod("homeassistant"); mod("homeassistant.core", HomeAssistant=object)
mod("homeassistant.exceptions", HomeAssistantError=HAErr, ServiceValidationError=HAErr)
ENTRY = types.SimpleNamespace(entity_id="media_player.adb", platform="androidtv", device_id="d", domain="media_player", disabled_by=None)
er = mod("homeassistant.helpers.entity_registry", async_get=lambda hass: types.SimpleNamespace(async_get=lambda e: ENTRY, entities={}), async_entries_for_device=lambda r, d: [])
drm = mod("homeassistant.helpers.device_registry", CONNECTION_NETWORK_MAC="mac", async_get=lambda hass: types.SimpleNamespace(async_get=lambda d: None))
mod("homeassistant.helpers", entity_registry=er, device_registry=drm)
spec = importlib.util.spec_from_file_location("iptv", f"{PKG}/__init__.py", submodule_search_locations=[PKG])
sys.modules["iptv"] = importlib.util.module_from_spec(spec)
def load(name):
    s = importlib.util.spec_from_file_location(f"iptv.{name}", f"{PKG}/{name}.py"); m = importlib.util.module_from_spec(s)
    sys.modules[f"iptv.{name}"] = m; s.loader.exec_module(m); return m
for n in ("const", "models", "discovery"): load(n)
player = load("player"); models = sys.modules["iptv.models"]; discovery = sys.modules["iptv.discovery"]

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

DECK_PKG = "com.mistykuu.iptvdeck"
DECK = discovery.KNOWN_APPS[DECK_PKG]
check(DECK.name == "IPTV Deck" and DECK.mode == discovery.METHOD_CHANNEL_NUMBER, "IPTV Deck tunes by number")
check(DECK.numbers == discovery.NUMBERS_NAME and DECK.max_digits == 4, "IPTV Deck: by name, 4 digits")
check(discovery.KNOWN_APPS["com.tvlok.app"].max_digits == 0, "TvLok has no digit limit")
cmd = player.play_from_search_command(DECK_PKG, "US: ESPN's \"Monday\" | $HOME")
check(shlex.split(cmd)[-1] == "US: ESPN's \"Monday\" | $HOME" and cmd.startswith("am start -a android.media.action.MEDIA_PLAY_FROM_SEARCH -p com.mistykuu.iptvdeck --es query "), cmd)

# --- the playlist: groups interleaved, numbers past 4 digits
def ch(i, number, name, group):
    return models.Channel(index=i, number=number, name=name, url=f"http://x/live/u/p/{i}.ts", group=group)
CH = [ch(0, 2, "JP: Nippon TV", "Japan"), ch(1, 5, "JP: TV Asahi", "Japan"),
      ch(2, 1234, "NFHS Network 1144", "USA | NFHS"), ch(3, 12135, "US: ESPN 4K", "USA | Sports"),
      ch(4, 12200, "US: CNN", "USA | News"), ch(5, 35025, "US: CNN International", "USA | News"),
      ch(6, 36132, "US: ESPN", "USA | Sports"), ch(7, 21536, "24/7: Star Wars Movies", "24/7"),
      ch(8, 30000, "US: ESPN & Friends", "USA | Other")]
PL = models.Playlist(CH, [])

class Services:
    """`front`: the app the device says is in front (None: no answer)."""
    def __init__(s, front=None): s.calls = []; s.front = front
    async def async_call(s, domain, service, data, blocking=False, return_response=False):
        c = data.get("command", data) if isinstance(data, dict) else data
        if isinstance(c, str) and c.startswith("dumpsys activity activities"):
            s.queries = getattr(s, "queries", 0) + 1
            if s.front is None: return None
            return {"media_player.adb": {"adb_response": f"  topResumedActivity=ActivityRecord{{4a79c04 u0 {s.front}/.Main t4791}}"}}
        s.calls.append((domain, service, c))
class States:
    def __init__(s, platform_app): s.app = platform_app
    def get(s, eid): return types.SimpleNamespace(state="playing", attributes={"app_id": s.app}, name="TV")
class Hass:
    def __init__(s, app=DECK_PKG, front=None): s.services = Services(front); s.states = States(app)

# These checks are for IPTV Deck before 1.14 (no links: it is asked for channels by name). The
# link that 1.14 opens is checked in test_deck_link.py.
import time as _time
player._no_id_link["media_player.adb"] = _time.monotonic()

def play(channel, app=DECK, playlist=PL, platform="androidtv"):
    ENTRY.platform = platform
    hass = Hass(app.package)
    asyncio.run(player.async_play_on_player(hass, "media_player.adb", channel, "auto", app, 0, playlist))
    return [c[2] for c in hass.services.calls]

# every channel, short or long number, any list: by name, never typed
for c in (CH[0], CH[2], CH[5], CH[7]):
    cmds = play(c)
    check(len(cmds) == 1 and shlex.split(cmds[0])[-1] == c.name and "-p com.mistykuu.iptvdeck" in cmds[0], cmds)
    check(not any(str(x).startswith("input keyevent") for x in cmds), "nothing typed")
# no playlist given: still by name
check(shlex.split(play(CH[5], playlist=None)[0])[-1] == CH[5].name, "by name without a playlist")
# names with shell characters stay one argument
odd = ch(9, 30001, "US: Tom & Jerry's \"Toons\" | $HOME `x`", "Kids")
check(shlex.split(play(odd)[0])[-1] == odd.name, play(odd))
# TvLok (no limit, by number) is unchanged
check(play(CH[5], discovery.KNOWN_APPS["com.tvlok.app"]) == ["input keyevent KEYCODE_3 KEYCODE_5 KEYCODE_0 KEYCODE_2 KEYCODE_5"], "TvLok types")
# without ADB (Android TV Remote), IPTV Deck gets the number, as other apps do
ENTRY.platform = "androidtv_remote"
hass = Hass()
asyncio.run(player.async_play_on_player(hass, "media_player.adb", CH[2], "auto", DECK, 0, PL))
check(hass.services.calls[-1][:2] == ("media_player", "play_media"), hass.services.calls)

# which channel IPTV Deck will open: first name starting with the one asked for, groups in order
check(player.search_pick(PL, "US: ESPN") is CH[3], "US: ESPN -> US: ESPN 4K (same group, earlier)")
check(player.search_pick(PL, "us: cnn") is CH[4], "US: CNN -> US: CNN (any case)")
check(player.search_pick(PL, "US: CNN International") is CH[5], "exact long name")
check(player.search_pick(PL, "Nothing like it") is None, "no match")
ordered = models.Playlist(CH, ["USA | Other", "USA | Sports"])  # provider order puts Other first
check(player.search_pick(ordered, "US: ESPN") is CH[8], "an earlier group wins")
# a warning when it will open another channel, none when it lands right
warned = []
keep = player._LOGGER.warning
player._LOGGER.warning = lambda msg, *a: warned.append(msg % a)
try:
    cmds = play(CH[6])
    check(shlex.split(cmds[0])[-1] == "US: ESPN", "still asked for by name")
    check(len(warned) == 1 and "'US: ESPN 4K' (USA | Sports) instead of 'US: ESPN'" in warned[0], warned)
    warned.clear(); play(CH[4]); play(CH[7]); play(CH[5], playlist=None)
    check(warned == [], warned)
finally:
    player._LOGGER.warning = keep

# Is the app open? Asked of the device (the integration's app_id lags behind app changes).
check(player.parse_foreground("    topResumedActivity=ActivityRecord{4a79c04 u0 com.myiptvonline.implayer/.a t4791}") == "com.myiptvonline.implayer", "parse_foreground")
check(player.parse_foreground("mResumedActivity: ActivityRecord{1 u0 com.tvlok.app/.ui.TvLauncherActivity t2}") == "com.tvlok.app", "older Android")
check(player.parse_foreground("") is None and player.parse_foreground("Failed to write") is None, "no answer")
g = player.front_guard("com.tvlok.app", "echo hi")
check(g.startswith(player.FOREGROUND_COMMAND) and "grep -qF ' com.tvlok.app/' && { echo hi; }" in g, g)
# VLC: the link goes straight to its video player (its StartActivity drops a link already queued)
VLC = discovery.KNOWN_APPS["org.videolan.vlc"]
ENTRY.platform = "androidtv"
hass = Hass("org.videolan.vlc")
asyncio.run(player.async_play_on_player(hass, "media_player.adb", CH[0], "auto", VLC, 0, PL))
cmds = [c[2] for c in hass.services.calls if isinstance(c[2], str)]
check(len(cmds) == 1 and cmds[0].endswith(" -n org.videolan.vlc/.gui.video.VideoPlayerActivity") and " -p " not in cmds[0], cmds)
MX = discovery.KNOWN_APPS["com.mxtech.videoplayer.ad"]
hass = Hass(MX.package)
asyncio.run(player.async_play_on_player(hass, "media_player.adb", CH[0], "auto", MX, 0, PL))
cmds = [c[2] for c in hass.services.calls if isinstance(c[2], str)]
check(cmds[-1].endswith(" -p com.mxtech.videoplayer.ad --ei position 0"), f"MX Player: by package, from the start (no resume question) {cmds}")
check(discovery.KNOWN_APPS["com.mxtech.videoplayer.pro"].intent_extras == "--ei position 0", "MX Player Pro too")
check(not VLC.intent_extras, "VLC: no extras")
try:
    player.front_guard("x; rm", "echo"); check(False, "unsafe package accepted")
except ValueError:
    check(True, "")
def launches(app_id, front):
    ENTRY.platform = "androidtv"
    hass = Hass(app_id, front)
    asyncio.run(player._ensure_app_open(hass, "media_player.adb", "androidtv", DECK_PKG, 0))
    return any(c[:2] == ("media_player", "select_source") for c in hass.services.calls), getattr(hass.services, "queries", 0)
check(launches(DECK_PKG, "com.android.tv.settings") == (True, 1), "app_id stale after the app closed: opened anyway")
check(launches("com.android.tv.settings", DECK_PKG) == (False, 1), "app_id stale after it opened: not opened again")
check(launches(DECK_PKG, DECK_PKG) == (False, 1), "open: left alone")
check(launches(DECK_PKG, None) == (False, 1) and launches("other", None) == (True, 1), "no answer: the integration's app_id")
# Add TV warns when an app that needs ADB is picked for an Android TV Remote player.
import ast as _ast
_cf = _ast.parse(pathlib.Path(PKG, "config_flow.py").read_text())
_ns = {k: getattr(discovery, k) for k in ("NUMBERS_GROUP", "NUMBERS_GROUP_BLIND", "NUMBERS_GROUP_GUIDE", "NUMBERS_GROUP_SIDEBAR", "NUMBERS_LINK", "NUMBERS_NAME", "get_app")}
for _n in _cf.body:
    if (isinstance(_n, _ast.Assign) and getattr(_n.targets[0], "id", "") == "NEEDS_ADB") or (isinstance(_n, _ast.FunctionDef) and _n.name == "app_needs_adb"):
        exec(compile(_ast.Module([_n], []), "config_flow.py", "exec"), _ns)
for platform, package, want in (
    ("androidtv_remote", "ar.tvplayer.tv", True), ("androidtv_remote", "com.nobuffr.app", True),
    ("androidtv_remote", "com.myiptvonline.implayer", True), ("androidtv_remote", DECK_PKG, True),
    ("androidtv_remote", "com.smartwave.wavetvplayer", True),
    ("androidtv_remote", "com.nuvio.livetv", True),
    ("androidtv", "com.nuvio.livetv", False),
    ("androidtv_remote", "com.tvlok.app", False), ("androidtv_remote", "org.videolan.vlc", False),
    ("androidtv_remote", "com.example.unknownapp", False), ("androidtv_remote", None, False),
    ("androidtv", "ar.tvplayer.tv", False), ("roku", "ar.tvplayer.tv", False),
):
    check(_ns["app_needs_adb"](platform, package) is want, f"app_needs_adb({platform}, {package})")

print(f"deck: {ok} checks passed")
