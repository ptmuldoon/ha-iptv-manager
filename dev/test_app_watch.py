"""Checks for following channel changes made in the IPTV app (app_watch.py), Home Assistant
stubbed out. Run: python dev/test_app_watch.py

The sample lines are the shape TvLok really logs (seen on an onn 4K Pro, 2026-12-07), with
made-up ids. Nothing talks to a real device.
"""
import asyncio, importlib.util, pathlib, sys, time, types
_here = pathlib.Path(__file__).resolve().parents[1]
PKG = str(_here if (_here / "player.py").exists() else _here / "custom_components" / "iptv_manager")
# --- fake homeassistant ---
def mod(name, **kw):
    m = types.ModuleType(name); m.__dict__.update(kw); sys.modules[name] = m; return m
class HAErr(Exception): pass
class Platform:
    def __getattr__(self, k): return k.lower()
mod("homeassistant"); mod("homeassistant.core", HomeAssistant=object, CALLBACK_TYPE=object, callback=lambda f: f)
mod("homeassistant.exceptions", HomeAssistantError=HAErr, ServiceValidationError=HAErr)
mod("homeassistant.const", Platform=Platform())
mod("homeassistant.helpers.event", async_track_time_interval=lambda *a: (lambda: None))
class Entry:
    def __init__(s, eid, platform): s.entity_id=eid; s.platform=platform; s.device_id="d"; s.domain="media_player"; s.disabled_by=None
ENTRIES = {"media_player.adb": Entry("media_player.adb", "androidtv"), "media_player.remote": Entry("media_player.remote", "androidtv_remote")}
class Reg:
    entities = ENTRIES
    def async_get(s, eid): return ENTRIES.get(eid)
er = mod("homeassistant.helpers.entity_registry", async_get=lambda hass: Reg(), async_entries_for_device=lambda r, d: [])
class _Dev:
    connections = {("mac", "00-11-22-33-44-55")}
drm = mod("homeassistant.helpers.device_registry", CONNECTION_NETWORK_MAC="mac",
          async_get=lambda hass: types.SimpleNamespace(async_get=lambda dev_id: _Dev()))
mod("homeassistant.helpers", entity_registry=er, device_registry=drm)
spec = importlib.util.spec_from_file_location("iptv", f"{PKG}/__init__.py", submodule_search_locations=[PKG])
sys.modules["iptv"] = importlib.util.module_from_spec(spec)
def load(name):
    s = importlib.util.spec_from_file_location(f"iptv.{name}", f"{PKG}/{name}.py"); m = importlib.util.module_from_spec(s)
    sys.modules[f"iptv.{name}"] = m; s.loader.exec_module(m); return m
for n in ("const", "models", "discovery", "player"): load(n)
aw = load("app_watch"); models = sys.modules["iptv.models"]

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

TVLOK = "com.tvlok.app"
def line(t, sid):
    return (f"  {t:.3f}  17761 17761 I PlaybackLifecycle: FIRST_FRAME "
            f"source=00000000-0000-0000-0000-000000000001:live:{sid} startup=442ms")

# command: filtered and link-stripped on the device, unsafe names refused
cmd = aw.tune_command(TVLOK)
check("pidof -s com.tvlok.app" in cmd and "grep -F 'FIRST_FRAME source='" in cmd, cmd)
check("sed -E" in cmd and cmd.index("sed") > cmd.index("logcat"), "links stripped on the device")
aw.APP_TUNE_LOGS["bad;rm"] = aw.APP_TUNE_LOGS[TVLOK]
try:
    aw.tune_command("bad;rm"); check(False, "unsafe package accepted")
except ValueError:
    check(True, "")
del aw.APP_TUNE_LOGS["bad;rm"]

# parsing
out = "\n".join([line(1000.5, 83777), line(1010.0, 58943), "garbage", line(1020.25, 934703)]) + "\nnow=1030\n"
tunes, now = aw.parse_tunes(TVLOK, out)
check(tunes == [(1000.5, "83777"), (1010.0, "58943"), (1020.25, "934703")], tunes)
check(now == 1030.0, now)
check(aw.parse_tunes(TVLOK, "now=5\n") == ([], 5.0), "app not running")
check(aw.parse_tunes(TVLOK, "") == ([], None), "no answer")

# can_follow: ADB + a known app only
class Hass: pass
check(aw.can_follow(Hass(), "media_player.adb", TVLOK), "adb tvlok")
check(not aw.can_follow(Hass(), "media_player.remote", TVLOK), "android tv remote")
check(not aw.can_follow(Hass(), "media_player.adb", "com.example.player"), "unknown app")
check(aw.can_follow(Hass(), "media_player.adb", "ar.tvplayer.tv"), "TiviMate (6.0 reports its channel)")
check(not aw.can_follow(Hass(), "media_player.adb", None), "no app")

# the watcher
U = "http://h:80/live/u/p/{}.ts"
CH = {sid: models.Channel(name=name, url=U.format(sid), number=num, index=num) for sid, name, num in
      [("83777", "NBC", 35025), ("58943", "ABC", 16268), ("934703", "ESPN", 36128)]}
class Playlist:
    def __init__(s, chans): s.chans = chans
    def channel_by_stream_id(s, sid): return s.chans.get(sid)
class Services:
    """Answers like the device; `front` = the app in front (the guard in each poll is honored)."""
    def __init__(s): s.output = ""; s.front = None; s.commands = []
    async def async_call(s, *a, **kw):
        data = a[2] if len(a) > 2 else kw.get("service_data", {})
        cmd = data.get("command", "") if isinstance(data, dict) else ""
        s.commands.append(cmd)
        if s.front is not None and cmd.startswith("dumpsys activity activities") and f"' {s.front}/'" not in cmd:
            return {"media_player.adb": {"adb_response": ""}}  # guarded: the app isn't in front
        return {"media_player.adb": {"adb_response": s.output}}
class State:
    state = "playing"; attributes = {"app_id": TVLOK}
class States:
    def get(s, eid): return State()
class FakeHass:
    services = Services(); states = States()
class TV:
    def __init__(s):
        s.hass = FakeHass(); s.name = "Living Room TV"; s.player = "media_player.adb"; s.default_app = TVLOK
        s.follows_app = True; s.now_playing = None; s.main = Playlist(CH); s.other = Playlist({})
        s.active = s.main; s.playlists = [s.main, s.other]; s.changes = []
    async def async_app_changed(s, channel, playlist):
        s.changes.append(channel.name); s.now_playing = channel
tv = TV(); w = aw.AppChannelWatcher(tv)
def device(*tunes, skew=0.0):
    now = time.time() + skew
    tv.hass.services.output = "\n".join(line(now - age, sid) for age, sid in tunes) + f"\nnow={int(now)}\n"
async def run():
    device((60, "83777"))
    await w._async_check_once()
    check(tv.changes == ["NBC"], tv.changes)                    # learned after a restart
    await w._async_check_once()
    check(tv.changes == ["NBC"], "same tune not reported twice")
    device((60, "83777"), (3, "58943"))
    await w._async_check_once()
    check(tv.changes == ["NBC"], "surfing: too fresh to count yet")
    device((60, "83777"), (12, "58943"), (9, "934703"), skew=120)  # device clock 2 minutes fast
    await w._async_check_once()
    check(tv.changes == ["NBC", "ESPN"], tv.changes)            # only the last one, once settled
    # IPTV Manager tunes ABC itself: the app's older ESPN line must not undo it
    tv.now_playing = CH["58943"]; w.own_tune()
    await w._async_check_once()
    check(tv.changes == ["NBC", "ESPN"], "old line ignored after our own tune")
    device((20, "934703"), (0, "58943"))  # ESPN is from before our tune; ABC just showed
    await w._async_check_once()
    check(tv.changes == ["NBC", "ESPN"], "own tune's line just arrived")
    # unknown stream: nothing happens
    tv.now_playing = None; w._ignore_before = 0
    device((30, "1"))
    await w._async_check_once()
    check(tv.changes == ["NBC", "ESPN"], "unknown id ignored")
    # found only in the TV's other playlist
    tv.other.chans = {"5": models.Channel(name="BBC", url=U.format(5), number=5, index=5)}
    device((30, "5"))
    await w._async_check_once()
    check(tv.changes[-1] == "BBC", tv.changes)
asyncio.run(run())

# Media session apps (iMPlayer): followed by the channel name Android reports.
IMP = "com.myiptvonline.implayer"
check(aw.parse_session(
    "    state=PlaybackState {state=PLAYING(3), position=0, buffered position=0, speed=1.0, updated=1}\n"
    "    metadata: size=2, description=US: ESPN FHD, null, null") == ("US: ESPN FHD", True), "title and playing")
check(aw.parse_session("state=PlaybackState {state=PAUSED(2), position=0}\ndescription=US: CNN, null, null") == ("US: CNN", False), "paused")
check(aw.parse_session("description=US: ESPN, College GameDay, Live, null") == ("US: ESPN, College GameDay", False), "commas in the name")
check(aw.parse_session("description=null, null, null") == (None, False), "no title")
check(aw.parse_session("") == (None, False), "no session")
# TiviMate 6.0: "<program>, <channel name>, <details>" (seen 2026-12-18, 6.0.0 Beta 2).
TM = "state=PlaybackState {state=PLAYING(3), position=0}\n    metadata: size=10, description="
check(aw.parse_session(TM + "College GameDay  Live, US: ESPN FHD, null", subtitle=True) == ("US: ESPN FHD", True), "TiviMate: channel second")
check(aw.parse_session(TM + "Game, Part 2, US: ESPN FHD, null", subtitle=True) == ("US: ESPN FHD", True), "TiviMate: commas in the program")
check(aw.parse_session(TM + "US: ESPN FHD, null, null", subtitle=True) == ("US: ESPN FHD", True), "TiviMate: no program, the title")
check(aw.parse_session(TM + "null, null, null", subtitle=True) == (None, True), "TiviMate: nothing")
check(aw.parse_session(TM + "College GameDay, US: ESPN FHD, null") == ("College GameDay", True), "iMPlayer style unchanged")
check(aw.KNOWN_APPS["ar.tvplayer.tv"].session_subtitle and not aw.KNOWN_APPS[IMP].session_subtitle, "TiviMate profile")
cmd = aw.session_command(IMP)
check(cmd.startswith("dumpsys media_session | grep -A 30 'package=com.myiptvonline.implayer'") and "<link>" in cmd, cmd)
try:
    aw.session_command("x; rm -rf /"); check(False, "unsafe package accepted")
except ValueError:
    check(True, "")
async def session():
    t = TV(); t.default_app = IMP; t.tuning = False
    t.main.chans = {"1": models.Channel(name="US: ESPN FHD", url=U.format(1), number=36128, index=0)}
    t.main.channel_by_name = lambda n: next((c for c in t.main.chans.values() if c.name == n), None)
    t.other.channel_by_name = lambda n: None
    sw = aw.AppChannelWatcher(t)
    def show(name, state=3):
        t.hass.services.output = f"state=PlaybackState {{state=X({state}), position=0}}\ndescription={name}, null, null"
    show("US: ESPN FHD")
    await sw._async_check_once(); check(t.changes == [], "seen once: not yet")
    await sw._async_check_once(); check(t.changes == ["US: ESPN FHD"], t.changes)
    await sw._async_check_once(); check(t.changes == ["US: ESPN FHD"], "same channel: no repeat")
    show("Somebody else"); await sw._async_check_once(); await sw._async_check_once()
    check(t.changes == ["US: ESPN FHD"], "unknown name ignored")
    show("US: ESPN FHD", state=2); t.now_playing = None; await sw._async_check_once(); await sw._async_check_once()
    check(t.changes == ["US: ESPN FHD"], "paused: ignored")
    show("US: ESPN FHD"); t.tuning = True; await sw._async_check_once(); await sw._async_check_once()
    check(t.changes == ["US: ESPN FHD"], "not while IPTV Manager is tuning")
    t.tuning = False; await sw._async_check_once()
    check(t.changes == ["US: ESPN FHD", "US: ESPN FHD"], "after the tune: followed")
asyncio.run(session())
async def tivimate_session():
    t = TV(); t.default_app = "ar.tvplayer.tv"; t.tuning = False
    t.main.chans = {"1": models.Channel(name="US: ESPN FHD", url=U.format(1), number=36128, index=0)}
    t.main.channel_by_name = lambda n: next((c for c in t.main.chans.values() if c.name == n), None)
    t.other.channel_by_name = lambda n: None
    sw = aw.AppChannelWatcher(t)
    t.hass.services.output = "state=PlaybackState {state=PLAYING(3), position=0}\ndescription=College GameDay, US: ESPN FHD, null"
    await sw._async_check_once(); await sw._async_check_once()
    check(t.changes == ["US: ESPN FHD"], f"TiviMate followed by its subtitle {t.changes}")
    t.hass.services.output = ""  # TiviMate 5.x: no session
    await sw._async_check_once(); await sw._async_check_once()
    check(t.changes == ["US: ESPN FHD"], "TiviMate 5.x: nothing to follow")
asyncio.run(tivimate_session())
# IPTV Deck 1.14+: followed by the stream id its now-playing provider gives.
DECK = "com.mistykuu.iptvdeck"
check(aw.can_follow(Hass(), "media_player.adb", DECK), "IPTV Deck (1.14 reports its stream id)")
check(not aw.can_follow(Hass(), "media_player.remote", DECK), "IPTV Deck needs ADB")
check("content://com.mistykuu.iptvdeck.nowplaying/current" in aw.now_playing_command(DECK), "now-playing read")
async def deck_now_playing():
    t = TV(); t.default_app = DECK; t.tuning = False
    sw = aw.AppChannelWatcher(t)
    def show(sid, state="playing", title="ESPN"):
        t.hass.services.output = f"Row: 0 state={state}, title={title}\n, channel_id=a-1:live:{sid}\n"
    show("934703")
    await sw._async_check_once(); check(t.changes == [], "seen once: not yet")
    await sw._async_check_once(); check(t.changes == ["ESPN"], f"followed by stream id, any name {t.changes}")
    await sw._async_check_once(); check(t.changes == ["ESPN"], "same channel: no repeat")
    show("83777", state="paused"); await sw._async_check_once(); await sw._async_check_once()
    check(t.changes == ["ESPN"], "paused: ignored")
    show("1"); await sw._async_check_once(); await sw._async_check_once()
    check(t.changes == ["ESPN"], "unknown stream ignored")
    show("83777"); t.tuning = True; await sw._async_check_once(); await sw._async_check_once()
    check(t.changes == ["ESPN"], "not while IPTV Manager is tuning")
    t.tuning = False; await sw._async_check_once()
    check(t.changes == ["ESPN", "NBC"], t.changes)
    t.hass.services.output = ""  # IPTV Deck before 1.14, or not in front
    await sw._async_check_once(); await sw._async_check_once()
    check(t.changes == ["ESPN", "NBC"], "nothing to follow")
    check(any("nowplaying" in c and c.startswith("dumpsys activity activities") for c in t.hass.services.commands), "read only while the app is in front")
asyncio.run(deck_now_playing())
async def deck_confirm():
    t = TV(); t.default_app = DECK; t.tuning = False
    sw = aw.AppChannelWatcher(t)
    reads = []
    real = aw.asyncio.sleep
    async def quick(_): pass
    aw.asyncio.sleep = quick
    class Seq:  # the app's answers, one per read; the last one repeats
        def __init__(s, *outs): s.outs = list(outs)
        async def async_call(s, *a, **kw):
            cmd = (a[2] if len(a) > 2 else kw.get("service_data", {}))["command"]; reads.append(cmd)
            out = s.outs.pop(0) if len(s.outs) > 1 else s.outs[0]
            return {"media_player.adb": {"adb_response": out}}
    row = lambda sid: f"Row: 0 state=playing, title=X\n, channel_id=a-1:live:{sid}\n"
    try:
        t.hass.services = Seq("", "", row("1"), row("934703"))  # a cold start: nothing, then the old channel, then it
        check(await sw.async_confirm_stream("934703", 999) == "934703" and len(reads) == 4, f"confirmed after a cold start {len(reads)}")
        check(not any(r.startswith("dumpsys activity") for r in reads), "not guarded: the app may not be in front yet")
        check(not sw._busy, "the regular poll resumes")
        reads.clear(); t.hass.services = Seq(row("1"))
        clock = [0.0]
        real_mono = aw.time.monotonic
        aw.time.monotonic = lambda: clock[0]
        async def tick(sec): clock[0] += sec
        aw.asyncio.sleep = tick
        check(await sw.async_confirm_stream("934703", 20) == "1", "not found: the stream still playing")
        check(clock[0] <= 22 and len(reads) <= 11, f"gave up after the wait {clock[0]} {len(reads)}")
        t.hass.services = Seq(""); clock[0] = 0
        check(await sw.async_confirm_stream("934703", 20) is None, "nothing reported (before 1.14)")
        aw.time.monotonic = real_mono
        t.default_app = TVLOK
        check(await sw.async_confirm_stream("934703", 20) is None, "only for now-playing apps")
    finally:
        aw.asyncio.sleep = real
asyncio.run(deck_confirm())

# Wake-on-LAN helpers (player.py)
player = sys.modules["iptv.player"]
check(player.normalize_mac("00-11-22-33-44-55") == "00:11:22:33:44:55", "dashes, upper case")
check(player.normalize_mac("0011.2233.4455") == "00:11:22:33:44:55", "dotted")
check(player.normalize_mac("00:11:22:33:44") is None and player.normalize_mac("") is None and player.normalize_mac("zz:11:22:33:44:55") is None, "invalid MACs")
check(player.device_mac(Hass(), "media_player.adb") == "00:11:22:33:44:55", "MAC from the device registry")
sent = []
class FakeSock:
    def __init__(s, *a): pass
    def __enter__(s): return s
    def __exit__(s, *a): return False
    def setsockopt(s, *a): sent.append(("opt", a))
    def sendto(s, data, addr): sent.append((data, addr))
real = player.socket.socket; player.socket.socket = FakeSock
player._send_magic_packet("00:11:22:33:44:55")
player.socket.socket = real
packets = [x for x in sent if x[0] != "opt"]
check(len(packets) == 2 and {a for _, a in packets} == {("255.255.255.255", 9), ("255.255.255.255", 7)}, packets)
data = packets[0][0]
check(len(data) == 102 and data[:6] == b"\xff" * 6 and data[6:12] == bytes.fromhex("001122334455") and data[-6:] == bytes.fromhex("001122334455"), "magic packet layout")
# TV.async_wake order (tv.py needs much of Home Assistant, so its wake methods are run on a
# fake TV): turn_on when the box is off but reachable; Wake-on-LAN only when it's unreachable.
import ast, textwrap
tv_src = pathlib.Path(PKG, "tv.py").read_text()
tree = ast.parse(tv_src)
tv_cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "TV")
wanted = {"async_wake", "_can_turn_on", "_async_wait_until_awake", "_async_wait_until_reachable", "_async_reclaim_input"}
methods = "\n".join(ast.get_source_segment(tv_src, f) for f in tv_cls.body if getattr(f, "name", None) in wanted)
calls = []
class St:
    def __init__(s, state, features=128): s.state = state; s.attributes = {"supported_features": features}
class FakeTV:
    name = "TV"; player = "media_player.adb"; wakes_volume_device = False; volume_player = None
    def _schedule_reclaim_input(s): calls.append("reclaim")
    def __init__(s, state, mac=None, after_wol="off"):
        s.st = state; s.wake_mac = mac; s.after_wol = after_wol
        s.hass = types.SimpleNamespace(states=types.SimpleNamespace(get=lambda e: s.st),
                                       services=types.SimpleNamespace(async_call=s._call))
    async def _call(s, domain, service, data, blocking=False):
        calls.append(service); s.st = St("on")
    @property
    def is_asleep(s): return s.st is None or s.st.state in ("off", "standby", "unavailable", "unknown")
async def fake_wol(hass, mac):
    calls.append("wol")
async def no_sleep(_): pass
g = {"MediaPlayerEntityFeature": types.SimpleNamespace(TURN_ON=128), "async_wake_on_lan": fake_wol,
     "asyncio": types.SimpleNamespace(sleep=no_sleep), "ASLEEP": ("off", "standby", "unavailable", "unknown"),
     "TURN_ON_WAIT": 3, "WAKE_WAIT": 3, "_LOGGER": types.SimpleNamespace(warning=lambda *a: None, debug=lambda *a: None),
     "INPUT_TV_WAIT": 3, "INPUT_NO_TV_WAIT": 1, "INPUT_SETTLE": 1, "HomeAssistantError": HAErr}
exec("class Wake:\n" + textwrap.indent(methods, "    ").replace("\n    \n", "\n\n"), g)
for k, v in vars(g["Wake"]).items():
    if not k.startswith("__"): setattr(FakeTV, k, v)
async def wake_cases():
    calls.clear(); t = FakeTV(St("off"), mac="00:11:22:33:44:55")
    check(await t.async_wake() and calls == ["turn_on", "reclaim"], f"off box: turn_on, no WOL, then reclaim the input {calls}")
    calls.clear(); t = FakeTV(St("on"), mac="00:11:22:33:44:55")
    check(not await t.async_wake() and calls == [], "awake box: nothing")
    calls.clear(); t = FakeTV(St("unavailable"), mac="00:11:22:33:44:55")
    async def wol_back(hass, mac): calls.append("wol"); t.st = St("off")
    g["async_wake_on_lan"] = wol_back
    check(await t.async_wake() and calls == ["wol", "turn_on", "reclaim"], f"unreachable: WOL, then turn_on {calls}")
    g["async_wake_on_lan"] = fake_wol
    calls.clear(); t = FakeTV(St("off", features=0), mac="00:11:22:33:44:55")
    check(await t.async_wake() and calls == ["wol", "reclaim"], f"no turn_on support: WOL {calls}")
    calls.clear(); t = FakeTV(St("unavailable"))
    check(not await t.async_wake() and calls == [], "unreachable, no MAC: nothing to send")
asyncio.run(wake_cases())
# After a wake: wait for the TV (volume device) to be on, then One Touch Play from the box.
async def fake_claim(hass, entity_id): calls.append(("claim", entity_id))
g["async_claim_input"] = fake_claim
chose = {"value": False}
async def fake_chose(hass, entity_id): calls.append("ask"); return chose["value"]
g["async_tv_chose_input"] = fake_chose
async def reclaim_cases():
    calls.clear(); t = FakeTV(St("on")); t.volume_player = "media_player.samsung"
    tv_states = iter([St("off"), St("on")])
    t.hass.states.get = lambda e: next(tv_states)
    await t._async_reclaim_input()
    check(calls == ["ask", ("claim", "media_player.adb")], f"TV on: claim the box's input {calls}")
    calls.clear(); t = FakeTV(St("on")); t.hass.states.get = lambda e: St("off")
    t.volume_player = "media_player.samsung"
    await t._async_reclaim_input()
    check(calls == ["ask", ("claim", "media_player.adb")], f"TV never reports on: claim anyway {calls}")
    calls.clear(); chose["value"] = True; t.hass.states.get = lambda e: St("on")
    await t._async_reclaim_input()
    check(calls == ["ask"], f"TV already switched to the box: no second One Touch Play {calls}")
    chose["value"] = False
    async def failing(hass, entity_id): raise HAErr("adb down")
    g["async_claim_input"] = failing
    await t._async_reclaim_input()  # logs, doesn't raise
    check(True, "claim failure is only logged")
asyncio.run(reclaim_cases())
# Reading the box's CEC history (dumpsys hdmi_control | grep -F isActiveSource), from the
# user's onn on 2026-12-08: Anynet+ on, the TV picked the box with <Set Stream Path>.
H = "      time=2026-12-08 18:{} active source={} isActiveSource={} from={}"
ME = "(0x08, 0x1000)"
picked = "\n".join([
    "    isActiveSource(): true",
    H.format("41:57", "(invalid, invalid)", "false", "HdmiCecLocalDevicePlayback#onStandby()"),
    H.format("45:40", ME, "true", "OneTouchPlayAction#broadcastActiveSource()"),
    H.format("45:40", ME, "true", "ActiveSourceAction"),
    H.format("45:44", ME, "true", "HdmiCecLocalDeviceSource#handleSetStreamPath()"),
    H.format("45:44", ME, "true", "ActiveSourceAction"),
])
check(player.tv_chose_box(picked), "TV sent Set Stream Path after the wake: it chose the box")
not_picked = "\n".join([
    "    isActiveSource(): true",
    H.format("41:41", ME, "true", "HdmiCecLocalDeviceSource#handleSetStreamPath()"),
    H.format("41:57", "(invalid, invalid)", "false", "HdmiCecLocalDevicePlayback#onStandby()"),
    H.format("45:40", ME, "true", "OneTouchPlayAction#broadcastActiveSource()"),
])
check(not player.tv_chose_box(not_picked), "Set Stream Path only before the last standby: claim")
check(not player.tv_chose_box(picked.replace("isActiveSource(): true", "isActiveSource(): false")), "box not active now: claim")
check(not player.tv_chose_box(""), "no answer: claim")
# Which installed apps count as IPTV apps (the IPTV app select and the settings form).
disc = sys.modules["iptv.discovery"]
for pkg in ("com.tvlok.app", "ar.tvplayer.tv", "com.nobuffr.app", "com.myiptvonline.implayer", "studio.scillarium.ottnavigator"):
    check(disc.looks_like_iptv(pkg), f"{pkg} is an IPTV app")
for pkg in ("com.android.connectivity.resources", "com.cbs.ott", "com.netflix.ninja", "org.videolan.vlc"):
    check(not disc.looks_like_iptv(pkg), f"{pkg} is not an IPTV app")
# Video players join the IPTV app select, only when installed, after the IPTV apps.
for pkg in ("org.videolan.vlc", "com.mxtech.videoplayer.ad", "com.brouken.player", "org.xbmc.kodi"):
    check(disc.is_video_player(pkg), f"{pkg} is a video player")
for pkg in ("com.tvlok.app", "com.smartwave.wavetvplayer", "com.netflix.ninja"):
    check(not disc.is_video_player(pkg), f"{pkg} is not a video player")
import ast as _ast, textwrap as _tw
_src = pathlib.Path(PKG, "tv.py").read_text()
_fn = next(n for n in _ast.walk(_ast.parse(_src)) if isinstance(n, _ast.AsyncFunctionDef) and n.name == "async_iptv_apps")
_ns = {"is_video_player": disc.is_video_player, "looks_like_iptv": disc.looks_like_iptv, "CONF_APP_NAMES": "app_names"}
def _apps(installed, current=None):
    async def listed(hass, player): return installed
    _ns["async_installed_packages"] = listed
    exec(compile(_ast.Module([_fn], []), "tv.py", "exec"), _ns)
    me = types.SimpleNamespace(hass=None, player="p", settings={}, default_app=current)
    return asyncio.run(_ns["async_iptv_apps"](me))
check(_apps(["org.videolan.vlc", "com.netflix.ninja", "com.tvlok.app", "com.mxtech.videoplayer.ad"]) == ["com.tvlok.app", "org.videolan.vlc", "com.mxtech.videoplayer.ad"], "IPTV apps first, then installed players")
check(_apps(["com.tvlok.app"]) == ["com.tvlok.app"], "players not installed: not listed")
check(_apps(["com.tvlok.app"], "org.videolan.vlc") == ["com.tvlok.app", "org.videolan.vlc"], "current app kept")
check(_apps(None) is None, "box can't list its apps")
# Each poll checks on the device that the app is in front (the integration's app_id lags).
svc = tv.hass.services
check(sum("logcat" in c for c in svc.commands) >= 5, "polls recorded")
check(all(c.startswith(player.FOREGROUND_COMMAND) and f"grep -qF ' {TVLOK}/' && {{ " in c for c in svc.commands if "logcat" in c), "tune polls are guarded")
tv2 = TV(); tv2.hass = FakeHass(); tv2.hass.services = Services(); w2 = aw.AppChannelWatcher(tv2)
tv2.hass.services.output = "\n".join([line(time.time() - 60, "83777")]) + f"\nnow={int(time.time())}\n"
tv2.hass.services.front = "com.netflix.ninja"  # Netflix in front: the guarded poll prints nothing
asyncio.run(w2._async_check_once())
check(tv2.changes == [], "app not in front: nothing followed")
tv2.hass.services.front = TVLOK
asyncio.run(w2._async_check_once())
check(tv2.changes == ["NBC"], "app in front: followed")
# the tick no longer waits for the integration's app_id to catch up
started = []
class Late:
    state = "playing"; attributes = {"app_id": "com.android.tv.settings"}
tv3 = TV(); tv3.tuning = False; tv3.hass = FakeHass(); tv3.hass.states = types.SimpleNamespace(get=lambda e: Late())
tv3.hass.async_create_background_task = lambda coro, name: (started.append(name), coro.close())
w3 = aw.AppChannelWatcher(tv3); w3._on_tick(None)
check(len(started) == 1, "polled although app_id still names another app")
class Off:
    state = "off"; attributes = {}
started.clear(); tv3.hass.states = types.SimpleNamespace(get=lambda e: Off()); w3._busy = False; w3._on_tick(None)
check(started == [], "not while the box is off")
tv3.hass.states = types.SimpleNamespace(get=lambda e: Late()); tv3.tuning = True; w3._busy = False; w3._on_tick(None)
check(started == [], "not while IPTV Manager tunes (it needs the ADB connection)")
tv3.tuning = False; w3._on_tick(None)
check(len(started) == 1, "polls again after the tune")

# TV._async_check_link_tune (tv.py, run on a fake TV): the background check after an IPTV Deck link.
import ast as _ast2, textwrap as _tw2
_tv_src = pathlib.Path(PKG, "tv.py").read_text()
_cls = next(n for n in _ast2.parse(_tv_src).body if isinstance(n, _ast2.ClassDef) and n.name == "TV")
_m = next(f for f in _cls.body if getattr(f, "name", None) == "_async_check_link_tune")
logged = []
_g = {"xtream_stream_id": models.xtream_stream_id, "ID_LINK_WAIT": 20.0, "Channel": object, "PlaylistCoordinator": object,
      "_LOGGER": types.SimpleNamespace(warning=lambda *a: logged.append(("warning", a)), debug=lambda *a: logged.append(("debug", a)))}
exec("class LinkCheck:\n" + _tw2.indent(_ast2.get_source_segment(_tv_src, _m), "    "), _g)
class LinkTV:
    _async_check_link_tune = _g["LinkCheck"]._async_check_link_tune
    def _note_seen_stream(s, stream_id): return None  # app playlist: dev/test_app_playlist.py
    def __init__(s, seen, bump=False):
        s.name = "Living Room TV"; s.default_app_name = "IPTV Deck"; s._tune_gen = 1; s.last_tune_check = None
        s.active = Playlist(CH); s._seen = seen; s._bump = bump
        s.app_watch = types.SimpleNamespace(async_confirm_stream=s._confirm)
    async def _confirm(s, expected, wait):
        if s._bump: s._tune_gen += 1  # another tune came meanwhile
        return s._seen
async def link_checks():
    nbc, abc = CH["83777"], CH["58943"]
    t = LinkTV("83777"); logged.clear(); await t._async_check_link_tune(nbc, None, 1)
    check(t.last_tune_check == "35025 NBC: confirmed" and not any(l[0] == "warning" for l in logged), t.last_tune_check)
    t = LinkTV("58943"); logged.clear(); await t._async_check_link_tune(nbc, None, 1)
    check(t.last_tune_check == "35025 NBC: the app played 16268 ABC" and logged[-1][0] == "warning", t.last_tune_check)
    t = LinkTV(None); logged.clear(); await t._async_check_link_tune(nbc, None, 1)
    check("reported no channel" in t.last_tune_check and not any(l[0] == "warning" for l in logged), "nothing reported: no warning")
    t = LinkTV("58943", bump=True); logged.clear(); await t._async_check_link_tune(nbc, None, 1)
    check(t.last_tune_check is None and logged == [], "a newer tune came: this check stops")
    t = LinkTV("58943"); await t._async_check_link_tune(models.Channel(name="M3U", url="http://h/x.m3u8", number=1, index=1), None, 1)
    check(t.last_tune_check is None, "no stream id: nothing to compare")
asyncio.run(link_checks())
print(f"app_watch: {ok} checks passed")
