"""Checks for tuning Waveo (numbers per group, group list walked, read back through the media
session), Home Assistant stubbed out. Run: python dev/test_waveo.py

A fake Waveo answers the D-pad keys and the media session command the way the real one did on
an onn 4K (Waveo 2.2.3, 2026-12-14). Nothing talks to a real device.
"""
import asyncio, importlib.util, pathlib, sys, types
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

PKG_ID = "com.smartwave.wavetvplayer"
WAVEO = discovery.KNOWN_APPS[PKG_ID]
check(WAVEO.numbers == discovery.NUMBERS_GROUP_GUIDE and WAVEO.session_numbered, "Waveo profile")
check(discovery.looks_like_iptv(PKG_ID), "Waveo counts as an IPTV app")

# --- the media session description
check(player.parse_numbered("Rain Man, 3. US: Cinemax Classics 5.1, Autistic savant...") == (3, "US: Cinemax Classics 5.1"), "numbered")
check(player.parse_numbered("NFL Football : Steelers at Jaguars ᴸᶦᵛᵉ, 1. US: ESPN FHD, The Jaguars, 2. host") == (1, "US: ESPN FHD"), "first numbered part")
check(player.parse_numbered("24. US: ACL Cornhole TV, null") == (24, "US: ACL Cornhole TV"), "no program")
check(player.parse_numbered("Monday Night Kickoff, US: ESPN FHD, desc") is None, "no place")
out = ("state=PlaybackState {state=PLAYING(3), position=-1}\n"
       "  metadata: size=12, description=Rain Man, 3. US: Cinemax Classics 5.1, about\n"
       "  state=PlaybackState {state=ERROR(7), position=0}\n")
check(player.parse_numbered_session(out) == (3, "US: Cinemax Classics 5.1"), "session read")
check(player.parse_session(out, numbered=True) == ("US: Cinemax Classics 5.1", True), "follow: numbered name")
check(player.parse_session(out) == ("Rain Man", True), "follow: iMPlayer style unchanged")
check(player.parse_numbered_session(out.replace("PLAYING(3)", "PAUSED(2)")) is None, "paused = nothing")

# --- the playlist
def ch(i, name, group):
    return models.Channel(index=i, number=1000 + i, name=name, url=f"http://x/live/u/p/{i}.ts", group=group)
CH = [ch(0, "Relax : Night Lights", "24/7 | Relaxation"), ch(1, "Relax : Frozen Calm", "24/7 | Relaxation"),
      ch(2, "US: ESPN FHD", "USA | Sports"), ch(3, "US: ESPN 2 FHD", "USA | Sports"),
      ch(4, "US: FOX Sports 1 FHD", "USA | Sports"), ch(5, "US: ESPN", "USA | Sports"),
      ch(6, "LoFi - City Hideout", "24/7 | Relaxation"), ch(7, "US: ESPN", "USA | Sports"),
      ch(8, "US: CNN", "USA | News"), ch(9, "Fight Night", "Fight Club")]
CATS = ["EN | 4K UHD", "Fight Club", "24/7 | Relaxation", "Empty", "USA | Sports", "USA | News"]
PL = models.Playlist(CH, CATS)
ORDER = PL.category_order()  # Fight Club, Relaxation, Sports, News

class FakeWaveo:
    """play (full screen): digits = that place in the playing group (out of range: ignored);
    BACK = guide. guide: digits highlight the place, OK plays it in the preview, OK again =
    full screen; BACK = groups. groups: UP/DOWN (no wrap), OK opens the group's guide at 1.
    An OK within 2 s of a digit is taken by the digit wait. The session reports only full screen."""
    def __init__(s, playing, drop=None):
        # drop: a channel the app's (older) copy of the playlist doesn't have
        s.by = {g: [c for c in CH if c.group == g and c is not drop] for g in ORDER}
        s.view = "play"; s.playing = playing; s.group = playing.group; s.row = 0; s.hl = 1
        s.digits = ""; s.since_digit = 99.0; s.preview = False; s.digit_tunes = 0; s.routes = 0
    def place(s, c): return s.by[c.group].index(c) + 1
    def wait(s, t):
        s.since_digit += t
        if s.digits and s.since_digit >= 2.0: s.commit()
    def commit(s):
        n = int(s.digits); s.digits = ""
        lst = s.by[s.group]
        if not 1 <= n <= len(lst): return
        if s.view == "play": s.playing = lst[n - 1]; s.digit_tunes += 1
        elif s.view == "guide": s.hl = n
    def key(s, k):
        if 7 <= k <= 16 and s.view in ("play", "guide"):
            s.digits += str(k - 7); s.since_digit = 0.0; return
        if s.digits:
            if k == 23 and s.since_digit < 2.0:
                s.commit(); return  # the OK only ends the number
            s.commit()
        if s.view == "play" and k == 4: s.view = "guide"; s.hl = s.place(s.playing); s.preview = False
        elif s.view == "guide" and k == 4: s.view = "groups"; s.row = ORDER.index(s.playing.group)
        elif s.view == "guide" and k == 23:
            target = s.by[s.group][s.hl - 1]
            if s.preview and target is s.playing: s.view = "play"
            else: s.playing = target; s.preview = True
        elif s.view == "groups" and k in (19, 20): s.row = max(0, min(len(ORDER) - 1, s.row + (1 if k == 20 else -1)))
        elif s.view == "groups" and k == 23: s.group = ORDER[s.row]; s.view = "guide"; s.hl = 1; s.preview = False; s.routes += 1
    def session(s):
        if s.view != "play": return "state=PlaybackState {state=PLAYING(3), position=-1}\n"
        return ("state=PlaybackState {state=PLAYING(3), position=-1}\n"
                f"  metadata: size=12, description=Some Show, {s.place(s.playing)}. {s.playing.name}, details\n")

class Services:
    def __init__(s, dev, busy=0): s.dev = dev; s.calls = []; s.busy = busy
    async def async_call(s, domain, service, data, blocking=False, return_response=False):
        c = data["command"]; s.calls.append(c)
        if "dumpsys media_session" in c:
            check(PKG_ID in c and "<link>" in c, "session read removes links")
            if s.busy:
                s.busy -= 1; return {"media_player.adb": {"adb_response": ""}}  # connection in use
            check(c.endswith("; echo IPTVM_SESSION"), "session read is marked")
            return {"media_player.adb": {"adb_response": s.dev.session() + "IPTVM_SESSION\n"}}
        pause = sum(float(p.split()[1]) for p in c.split("; ") if p.startswith("sleep "))
        check(pause + 0.03 * c.count(" ") < 8, f"call under the ADB timeout: {c[:60]}")
        for part in c.split("; "):
            if part.startswith("sleep "):
                s.dev.wait(float(part.split()[1])); continue
            assert part.startswith("input keyevent "), c
            keys = part.split()[2:]
            check(len(keys) <= player.KEYS_PER_CALL, "keys per call")
            for k in keys: s.dev.key(int(k))
        return {"media_player.adb": {"adb_response": ""}} if return_response else None

real_sleep = player.asyncio.sleep
def tune(channel, dev, busy=0):
    hass = types.SimpleNamespace(services=Services(dev, busy))
    async def sleep(t): dev.wait(t)
    player.asyncio.sleep = sleep
    try:
        asyncio.run(player.async_tune_via_guide(hass, "media_player.adb", channel, PL, WAVEO))
    finally:
        player.asyncio.sleep = real_sleep
    return hass

# same group: the place is typed in the player, no route
dev = FakeWaveo(CH[2]); hass = tune(CH[4], dev)
check(dev.playing is CH[4] and dev.view == "play" and dev.routes == 0 and dev.digit_tunes == 1, (dev.playing, dev.view, hass.services.calls))
check(hass.services.calls[1] == "input keyevent 10", hass.services.calls)  # place 3
# already playing: nothing pressed
dev = FakeWaveo(CH[4]); hass = tune(CH[4], dev)
check(all("dumpsys" in c for c in hass.services.calls), hass.services.calls)
# every channel from every channel
for start in CH:
    for target in CH:
        dev = FakeWaveo(start); tune(target, dev)
        check(dev.playing is target and dev.view == "play", f"{start.name} -> {target.name}: {dev.playing.name} {dev.view}")
# another group: BACK, BACK, moves, OK, place, OK, OK
dev = FakeWaveo(CH[9]); hass = tune(CH[8], dev)  # Fight Club -> News: 3 down
check(hass.services.calls[1].startswith("input keyevent 4; sleep 1.5; input keyevent 4; sleep 1.5; input keyevent 20 20 20"), hass.services.calls)
check(dev.routes == 1, "one route")
dev = FakeWaveo(CH[8]); hass = tune(CH[0], dev)  # News -> Relaxation: 2 up
check("input keyevent 19 19" in hass.services.calls[1] and dev.playing is CH[0], hass.services.calls)
# repeated names: the place picks the right one
dev = FakeWaveo(CH[5]); tune(CH[7], dev)
check(dev.playing is CH[7], "second US: ESPN")
dev = FakeWaveo(CH[0]); tune(CH[5], dev)
check(dev.playing is CH[5], "first US: ESPN from another group")
# the app's copy lacks a channel: the typed place is shifted by what it reports
dev = FakeWaveo(CH[4], drop=CH[3]); tune(CH[7], dev)  # app: FOX Sports 1 at 2 (playlist 3), 2nd ESPN at 4 (5)
check(dev.playing is CH[7] and dev.digit_tunes == 1, f"shifted place: {dev.playing.name}")
# a repeated name and a shifted copy: the first guess can miss, the retry fixes it
for start in (CH[5], CH[7]):
    for target in CH:
        if target is CH[3]: continue  # not in the app's copy
        if target.name == start.name: continue  # same name, same group, shifted: can't be told apart
        dev = FakeWaveo(start, drop=CH[3]); tune(target, dev)
        check(dev.playing is target, f"stale copy {start.name} -> {target.name}: {dev.playing.name}")
# from another group the shift shows after the first try, then the typed place fixes it
dev = FakeWaveo(CH[9], drop=CH[3]); tune(CH[4], dev)
check(dev.playing is CH[4] and dev.routes == 1, f"route then shift: {dev.playing.name}")
# starting in the guide or group list: OK until it plays full screen
dev = FakeWaveo(CH[2]); dev.key(4)
tune(CH[8], dev)
check(dev.playing is CH[8] and dev.view == "play", "from the guide")
dev = FakeWaveo(CH[2]); dev.key(4); dev.key(4)
tune(CH[0], dev)
check(dev.playing is CH[0] and dev.view == "play", "from the group list")
# an OK lost in the digit wait: one more OK
player.GUIDE_DIGITS_WAIT = 1.0
dev = FakeWaveo(CH[9]); tune(CH[2], dev)
check(dev.playing is CH[2] and dev.view == "play", "recovered from a lost OK")
player.GUIDE_DIGITS_WAIT = 3.0
# a channel the playlist doesn't have
stranger = models.Channel(index=99, number=9, name="Elsewhere", url="http://x/9.ts", group="Fight Club")
dev = FakeWaveo(CH[9]); dev.playing = stranger; dev.by["Fight Club"].append(stranger)
try:
    tune(CH[2], dev); check(False, "should fail")
except HAErr as err:
    check("isn't in this playlist" in str(err), err)
# never full screen
class Stuck(FakeWaveo):
    def key(s, k): pass
dev = Stuck(CH[2]); dev.view = "guide"
try:
    tune(CH[8], dev); check(False, "should fail")
except HAErr as err:
    check("isn't playing a channel full screen" in str(err), err)

# reads that get no answer are read again: no OK pressed in the player (it would pause)
class Counting(FakeWaveo):
    oks_in_play = 0
    def key(s, k):
        if s.view == "play" and k == 23: s.oks_in_play += 1
        super().key(k)
dev = Counting(CH[2]); hass = tune(CH[4], dev, busy=2)
check(dev.playing is CH[4] and dev.oks_in_play == 0, f"busy reads: {hass.services.calls}")
dev = Counting(CH[2])
try:
    tune(CH[8], dev, busy=99); check(False, "should fail")
except HAErr as err:
    check("Lost the ADB connection" in str(err) and dev.oks_in_play == 0, err)

# --- dispatch
class States:
    def get(s, eid): return types.SimpleNamespace(attributes={"app_id": PKG_ID}, state="playing")
dev = FakeWaveo(CH[0])
hass = types.SimpleNamespace(services=Services(dev), states=States())
async def no_sleep(t): dev.wait(t)
player.asyncio.sleep = no_sleep
orig_open = player._ensure_app_open
async def opened(*a, **k): return None
player._ensure_app_open = opened
try:
    asyncio.run(player.async_play_on_player(hass, "media_player.adb", CH[8], "auto", WAVEO, 0, PL))
finally:
    player.asyncio.sleep = real_sleep; player._ensure_app_open = orig_open
check(dev.playing is CH[8], "async_play_on_player routes Waveo")

print(f"waveo: {ok} checks passed")
