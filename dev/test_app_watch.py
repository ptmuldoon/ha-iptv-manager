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
    connections = {("mac", "B0-B3-69-33-B8-EB")}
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
check(not aw.can_follow(Hass(), "media_player.adb", "ar.tvplayer.tv"), "unknown app")
check(not aw.can_follow(Hass(), "media_player.adb", None), "no app")

# the watcher
U = "http://h:80/live/u/p/{}.ts"
CH = {sid: models.Channel(name=name, url=U.format(sid), number=num, index=num) for sid, name, num in
      [("83777", "NBC", 16025), ("58943", "ABC", 16268), ("934703", "ESPN", 17128)]}
class Playlist:
    def __init__(s, chans): s.chans = chans
    def channel_by_stream_id(s, sid): return s.chans.get(sid)
class Services:
    def __init__(s): s.output = ""
    async def async_call(s, *a, **kw): return {"media_player.adb": {"adb_response": s.output}}
class State:
    state = "playing"; attributes = {"app_id": TVLOK}
class States:
    def get(s, eid): return State()
class FakeHass:
    services = Services(); states = States()
class TV:
    def __init__(s):
        s.hass = FakeHass(); s.name = "Family Room TV"; s.player = "media_player.adb"; s.default_app = TVLOK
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

# Wake-on-LAN helpers (player.py)
player = sys.modules["iptv.player"]
check(player.normalize_mac("B0-B3-69-33-B8-EB") == "b0:b3:69:33:b8:eb", "dashes, upper case")
check(player.normalize_mac("b0b3.6933.b8eb") == "b0:b3:69:33:b8:eb", "dotted")
check(player.normalize_mac("b0:b3:69:33:b8") is None and player.normalize_mac("") is None and player.normalize_mac("zz:b3:69:33:b8:eb") is None, "invalid MACs")
check(player.device_mac(Hass(), "media_player.adb") == "b0:b3:69:33:b8:eb", "MAC from the device registry")
sent = []
class FakeSock:
    def __init__(s, *a): pass
    def __enter__(s): return s
    def __exit__(s, *a): return False
    def setsockopt(s, *a): sent.append(("opt", a))
    def sendto(s, data, addr): sent.append((data, addr))
real = player.socket.socket; player.socket.socket = FakeSock
player._send_magic_packet("b0:b3:69:33:b8:eb")
player.socket.socket = real
packets = [x for x in sent if x[0] != "opt"]
check(len(packets) == 2 and {a for _, a in packets} == {("255.255.255.255", 9), ("255.255.255.255", 7)}, packets)
data = packets[0][0]
check(len(data) == 102 and data[:6] == b"\xff" * 6 and data[6:12] == bytes.fromhex("b0b36933b8eb") and data[-6:] == bytes.fromhex("b0b36933b8eb"), "magic packet layout")
print(f"app_watch: {ok} checks passed")
