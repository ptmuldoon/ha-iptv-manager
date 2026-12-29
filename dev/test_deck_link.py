"""Checks for tuning IPTV Deck 1.14+ by a link to the channel's id
(iptvplayer://play/channel?id=<stream id> sent to its RemoteControl activity) and following it
through its now-playing provider, Home Assistant stubbed out. Run: python dev/test_deck_link.py

The fake IPTV Deck plays a channel whose stream id it has and leaves the channel as it was for
an unknown id, and its now-playing provider answers the way the real app did on an onn 4K Pro
2nd gen (IPTV Deck 1.14.1, 2026-12-28). Nothing talks to a real device.
"""
import asyncio, importlib.util, pathlib, re, sys, types
from urllib.parse import unquote
_here = pathlib.Path(__file__).resolve().parents[1]
PKG = str(_here if (_here / "player.py").exists() else _here / "custom_components" / "iptv_manager")
def mod(name, **kw):
    m = types.ModuleType(name); m.__dict__.update(kw); sys.modules[name] = m; return m
class HAErr(Exception): pass
mod("homeassistant"); mod("homeassistant.core", HomeAssistant=object)
mod("homeassistant.exceptions", HomeAssistantError=HAErr, ServiceValidationError=HAErr)
class Entry:
    def __init__(s, eid, platform): s.entity_id = eid; s.platform = platform; s.device_id = "d"; s.domain = "media_player"; s.disabled_by = None
ENTRIES = {"media_player.adb": Entry("media_player.adb", "androidtv")}
class Reg:
    entities = ENTRIES
    def async_get(s, eid): return ENTRIES.get(eid)
er = mod("homeassistant.helpers.entity_registry", async_get=lambda hass: Reg(), async_entries_for_device=lambda r, d: [])
drm = mod("homeassistant.helpers.device_registry", CONNECTION_NETWORK_MAC="mac",
          async_get=lambda hass: types.SimpleNamespace(async_get=lambda dev_id: None))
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

PKG_ID = "com.mistykuu.iptvdeck"
DECK = discovery.KNOWN_APPS[PKG_ID]
check(DECK.numbers == discovery.NUMBERS_NAME and DECK.id_link and DECK.max_digits == 4, "IPTV Deck profile")
check(not any(a.id_link for p, a in discovery.KNOWN_APPS.items() if p != PKG_ID), "only IPTV Deck opens id links")

U = "http://h/live/u/p/{}.ts"
CH = [
    models.Channel(index=0, number=104, name="US | Local | NBC 4", url=U.format(50117), group="USA | Local", tvg_id="NBC4.us"),
    models.Channel(index=1, number=200, name="US: News Now", url=U.format(60223), group="USA | Free", tvg_id=None),
    models.Channel(index=2, number=3, name="Local news", url="http://h/news.m3u8", group="Misc", tvg_id="news.local"),
    models.Channel(index=3, number=4, name="Odd 'one' $x", url="http://h/odd.m3u8", group="Misc", tvg_id="we$ird 'id'"),
    models.Channel(index=4, number=5, name="No ids", url="http://h/none.m3u8", group="Misc", tvg_id=None),
]
PL = models.Playlist(CH)
KEY = "a-0f1e2d3c4b5a69788796a5b4"  # the playlist key IPTV Deck puts before ":live:"

# --- links
check(player.id_link(CH[0]) == ("iptvplayer://play/channel?id=50117", "50117"), "Xtream: by stream id, checked")
check(player.id_link(CH[2]) == ("iptvplayer://play/channel?id=news.local", None), "M3U: by tvg-id, not checked")
link, sid = player.id_link(CH[3])
check(sid is None and re.fullmatch(r"iptvplayer://play/channel\?id=[A-Za-z0-9_.~%-]+", link) and unquote(link.split("=", 1)[1]) == CH[3].tvg_id, f"tvg-id percent-encoded {link}")
check(player.id_link(CH[4]) is None, "no id: asked for by name")
cmd = player.id_link_command(PKG_ID, player.id_link(CH[0])[0])
check(cmd.startswith(f"am start -n {PKG_ID}/.RemoteControl -d 'iptvplayer://play/channel?id=50117'"), cmd)
check(cmd.endswith("echo IPTVM_DECK") and "while" not in cmd and "content query" not in cmd, "the tune only sends the link")
check("link=" not in player.now_playing_command(PKG_ID) and "description" not in player.now_playing_command(PKG_ID), "replay link and description stay on the device")
for bad in (("x; rm -rf /", "iptvplayer://play/channel?id=1"), (PKG_ID, "iptvplayer://play/channel?id=1'; reboot '"), (PKG_ID, "iptvplayer://other?id=1")):
    try:
        player.id_link_command(*bad); check(False, f"unsafe accepted {bad}")
    except HAErr:
        check(True, "")

# --- reading now playing (the provider's row, as the real app gave it, through the device's grep)
row = ("Row: 0 state=playing, title=NBC 4, programme=Dateline, description=S05 E13 Secrets, From the Grave\n"
       f"A man calls 911, state=paused title=x, channel_id={KEY}:live:50117, channel_number=2, playlist=Home, link=http://secret/live/u/p/50117.ts\n")
grepped = "\n".join(m.group(0) for line in row.splitlines() for m in re.finditer(r"^Row: [0-9]+ state=[a-z]+, title=[^,]*|, channel_id=[^, ]*", line))
check(player.parse_now_playing(grepped) == ("50117", "playing", "NBC 4"), f"{grepped!r}")
check(player.parse_now_playing("") == (None, None, None), "nothing (IPTV Deck before 1.14)")
check(player.parse_now_playing("Row: 0 state=playing, title=A\n, channel_id=x:live:111 and more\n, channel_id=k:live:222\n")[0] == "222", "the provider's channel_id is the last")
check(player.parse_now_playing("Row: 0 state=idle, title=\n, channel_id=\n")[:2] == (None, "idle"), "idle")

# --- the fake app
class FakeDeck:
    def __init__(s, channels, playing=None, has_link=True, cold=0):
        s.by_id = {}
        for ch in channels:
            if (x := models.xtream_stream_id(ch.url)): s.by_id[x] = ch
            if ch.tvg_id: s.by_id.setdefault(ch.tvg_id, ch)
        s.playing = playing; s.has_link = has_link; s.links = 0; s.searches = []
        s.cold = cold; s.pending = None
    def open(s, cid):
        s.links += 1
        ch = s.by_id.get(cid)
        if ch is None: return  # unknown id: the channel playing keeps playing
        if s.cold: s.pending = ch
        else: s.playing = ch
    def now(s):
        if s.pending is not None:
            s.cold -= 1
            if s.cold <= 0: s.playing, s.pending = s.pending, None
        if s.playing is None: return "Row: 0 state=idle, title=\n, channel_id=\n"
        sid = models.xtream_stream_id(s.playing.url) or s.playing.tvg_id
        return f"Row: 0 state=playing, title={s.playing.name.split('| ')[-1]}\n, channel_id={KEY}:live:{sid}\n"

LINK_RE = re.compile(r"am start -n " + re.escape(PKG_ID) + r"/\.RemoteControl -d 'iptvplayer://play/channel\?id=([^']+)' 2>&1")
class Services:
    def __init__(s, dev, skip=0, drop=0):
        s.dev = dev; s.calls = []; s.skip = skip; s.drop = drop
    async def async_call(s, domain, service, data, blocking=False, return_response=False):
        c = data["command"]; s.calls.append(c)
        if (m := LINK_RE.search(c)):
            check(c.endswith("echo IPTVM_DECK"), "link and mark: one call")
            if s.skip:
                s.skip -= 1; return {"media_player.adb": {"adb_response": ""}}  # "connection in use": not run
            if not s.dev.has_link:
                return {"media_player.adb": {"adb_response": "IPTVM_NO_LINK\nIPTVM_DECK\n"}}
            s.dev.open(unquote(m.group(1)))
            if s.drop:
                s.drop -= 1; return {"media_player.adb": {"adb_response": ""}}  # ran, answer lost
            out = ""
            return {"media_player.adb": {"adb_response": out + "IPTVM_DECK\n"}}
        if c == player.now_playing_command(PKG_ID):
            return {"media_player.adb": {"adb_response": s.dev.now() if s.dev.has_link else ""}}
        if "MEDIA_PLAY_FROM_SEARCH" in c:
            s.dev.searches.append(c); return {"media_player.adb": {"adb_response": ""}}
        raise AssertionError(c)

real_sleep, real_clock = player.asyncio.sleep, player.time.monotonic
clock = [0.0]
async def fake_sleep(t): clock[0] += t
def run(coro):
    player.asyncio.sleep = fake_sleep; player.time.monotonic = lambda: clock[0]
    try:
        return asyncio.run(coro)
    finally:
        player.asyncio.sleep = real_sleep; player.time.monotonic = real_clock
def tune(channel, dev, skip=0, drop=0, entity="media_player.adb"):
    hass = types.SimpleNamespace(services=Services(dev, skip, drop))
    done = run(player.async_tune_via_id_link(hass, entity, channel, DECK))
    return done, hass.services.calls

dev = FakeDeck(CH, playing=CH[0])
done, calls = tune(CH[1], dev)
check(done and dev.playing is CH[1] and len(calls) == 1, f"by stream id, one call {calls}")
done, calls = tune(CH[0], dev)
check(done and dev.playing is CH[0] and len(calls) == 1, "and back")
done, calls = tune(CH[2], dev)
check(done and dev.playing is CH[2] and len(calls) == 1, "by tvg-id")
done, calls = tune(CH[4], dev)
check(not done and calls == [], "no id: left to the name search")
start = clock[0]
mine = FakeDeck(CH[1:], playing=CH[1])
done, calls = tune(CH[0], mine)
check(done and mine.playing is CH[1] and len(calls) == 1 and clock[0] == start, "unknown id: sent, no wait (the TV checks in the background)")

# skipped sends ("connection in use") are sent again; a lost answer is seen, not resent
dev = FakeDeck(CH, playing=CH[1])
done, calls = tune(CH[0], dev, skip=2)
check(done and dev.playing is CH[0] and sum(bool(LINK_RE.search(c)) for c in calls) == 3, f"third send {calls}")
dev = FakeDeck(CH, playing=CH[1])
done, calls = tune(CH[0], dev, drop=1)
check(done and dev.playing is CH[0] and sum(bool(LINK_RE.search(c)) for c in calls) == 1, f"lost answer {calls}")
dev = FakeDeck(CH, playing=CH[1])
try:
    tune(CH[0], dev, skip=99); check(False, "no error")
except HAErr as err:
    check("stayed busy" in str(err) and dev.links == 0, err)

# IPTV Deck before 1.14 (no RemoteControl): name search, and no link tried again for an hour
player._no_id_link.clear()
old = FakeDeck(CH, playing=CH[1], has_link=False)
done, calls = tune(CH[0], old)
check(not done and len(calls) == 1 and "media_player.adb" in player._no_id_link, "old app noticed")
done, calls = tune(CH[0], old)
check(not done and calls == [], "not tried again soon")
clock[0] += player.ID_LINK_RETRY_OLD + 1
old.has_link = True
done, calls = tune(CH[0], old)
check(done and old.playing is CH[0], "tried again after an update")

# --- dispatch: by link with no app launch; the old app gets the name search after a launch
class States:
    def get(s, eid): return types.SimpleNamespace(attributes={"app_id": "com.other"}, state="playing")
orig_open = player._ensure_app_open
opened = []
async def no_open(*a, **k): opened.append(a)
player._ensure_app_open = no_open
try:
    player._no_id_link.clear()
    dev = FakeDeck(CH, playing=CH[1])
    hass = types.SimpleNamespace(services=Services(dev), states=States())
    run(player.async_play_on_player(hass, "media_player.adb", CH[0], "auto", DECK, 6, PL))
    check(dev.playing is CH[0] and opened == [] and dev.searches == [], "routed by link, no launch, no search")
    old = FakeDeck(CH, playing=CH[1], has_link=False)
    hass = types.SimpleNamespace(services=Services(old), states=States())
    run(player.async_play_on_player(hass, "media_player.adb", CH[0], "auto", DECK, 6, PL))
    check(len(opened) == 1 and len(old.searches) == 1 and "NBC 4" in old.searches[0], "old app: launched, asked by name")
    dev = FakeDeck(CH, playing=CH[1])
    hass = types.SimpleNamespace(services=Services(dev), states=States())
    run(player.async_play_on_player(hass, "media_player.adb", CH[4], "auto", DECK, 6, PL))
    check(len(dev.searches) == 1 and dev.links == 0, "no id: asked by name")
finally:
    player._ensure_app_open = orig_open

print(f"deck_link: {ok} checks passed")
