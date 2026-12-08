"""Apple TV routing checks with Home Assistant stubbed out. Run: python dev/test_appletv.py

Covers keys (incl. long press and power), app launch by name, the installed-app list and
AirPlay playback with the Xtream HLS rewrite. Nothing talks to a real device.
"""
import asyncio, importlib.util, pathlib, sys, types
_here = pathlib.Path(__file__).resolve().parents[1]
PKG = str(_here if (_here / "player.py").exists() else _here / "custom_components" / "iptv_manager")
# --- fake homeassistant ---
def mod(name, **kw):
    m = types.ModuleType(name); m.__dict__.update(kw); sys.modules[name] = m; return m
class HAErr(Exception): pass
class SVErr(HAErr): pass
class Platform:  # const.py may use it
    def __getattr__(self, k): return k.lower()
mod("homeassistant"); mod("homeassistant.core", HomeAssistant=object, callback=lambda f: f)
mod("homeassistant.exceptions", HomeAssistantError=HAErr, ServiceValidationError=SVErr)
mod("homeassistant.const", Platform=Platform())
class Entry:
    def __init__(s, eid, platform, device="dev1"): s.entity_id=eid; s.platform=platform; s.device_id=device; s.domain=eid.split(".")[0]; s.disabled_by=None
ENTRIES = {"media_player.atv": Entry("media_player.atv","apple_tv"), "remote.atv": Entry("remote.atv","apple_tv")}
class Reg:
    entities = ENTRIES
    def async_get(s, eid): return ENTRIES.get(eid)
er = mod("homeassistant.helpers.entity_registry", async_get=lambda hass: Reg(),
         async_entries_for_device=lambda reg, dev: [e for e in ENTRIES.values() if e.device_id == dev])
class _Dev:
    connections = {("mac", "B0-B3-69-33-B8-EB")}
drm = mod("homeassistant.helpers.device_registry", CONNECTION_NETWORK_MAC="mac",
          async_get=lambda hass: types.SimpleNamespace(async_get=lambda dev_id: _Dev()))
mod("homeassistant.helpers", entity_registry=er, device_registry=drm)
# --- load package ---
spec = importlib.util.spec_from_file_location("iptv", f"{PKG}/__init__.py", submodule_search_locations=[PKG])
pkg = importlib.util.module_from_spec(spec); sys.modules["iptv"] = pkg  # don't exec __init__
def load(name):
    s = importlib.util.spec_from_file_location(f"iptv.{name}", f"{PKG}/{name}.py"); m = importlib.util.module_from_spec(s)
    sys.modules[f"iptv.{name}"] = m; s.loader.exec_module(m); return m
for n in ("const","models","discovery"): load(n)
player = load("player"); disc = sys.modules["iptv.discovery"]; models = sys.modules["iptv.models"]
class State:
    def __init__(s, state, **attrs): s.state=state; s.attributes=attrs; s.name="Living Room Apple TV"
class Services:
    def __init__(s): s.calls=[]
    async def async_call(s, domain, service, data, blocking=False): s.calls.append((domain, service, data))
class States(dict):
    def get(s, k, d=None): return dict.get(s, k, d)
class Hass:
    def __init__(s): s.services=Services(); s.states=States(); s.data={}
hass = Hass()
hass.states["media_player.atv"] = State("idle", source_list=["YouTube","Netflix","Disney+","TV","Settings"])
ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1
async def main():
    # keys
    await player.async_send_key(hass, "media_player.atv", "DPAD_UP")
    check(hass.services.calls[-1] == ("remote","send_command",{"entity_id":"remote.atv","command":"up"}), hass.services.calls[-1])
    await player.async_send_key(hass, "media_player.atv", "BACK", hold=True)
    check(hass.services.calls[-1][2] == {"entity_id":"remote.atv","command":"menu","hold_secs":1}, hass.services.calls[-1])
    await player.async_send_key(hass, "media_player.atv", "MEDIA_PLAY_PAUSE", hold=True)
    check("hold_secs" not in hass.services.calls[-1][2], "no hold on play_pause")
    await player.async_send_key(hass, "media_player.atv", "POWER")
    check(hass.services.calls[-1][2]["command"] == "suspend", "power off when on")
    hass.states["media_player.atv"].state = "off"
    await player.async_send_key(hass, "media_player.atv", "POWER")
    check(hass.services.calls[-1][2]["command"] == "wakeup", "power on when off")
    hass.states["media_player.atv"].state = "idle"
    for bad in ("5", "VOLUME_MUTE"):
        try: await player.async_send_key(hass, "media_player.atv", bad); check(False, bad)
        except SVErr as e: check("Apple TV has no" in str(e), e)
    n = len(hass.services.calls)
    await player.async_send_key(hass, "media_player.atv", "VOLUME_MUTE", volume_entity="media_player.tv")
    check(hass.services.calls[-1][:2] == ("media_player","volume_mute") and hass.services.calls[-1][2]["entity_id"]=="media_player.tv", "mute to TV")
    check(not player.can_send_keys(hass, "media_player.atv"), "channel up steps playlist")
    # apps
    await player.async_launch_app(hass, "media_player.atv", "com.netflix.ninja")
    check(hass.services.calls[-1] == ("media_player","select_source",{"entity_id":"media_player.atv","source":"Netflix"}), hass.services.calls[-1])
    await player.async_launch_app(hass, "media_player.atv", "Disney+")
    check(hass.services.calls[-1][2]["source"] == "Disney+", "by name")
    try: await player.async_launch_app(hass, "media_player.atv", "com.amazon.amazonvideo.livingroom"); check(False,"prime")
    except SVErr as e: check("isn't installed" in str(e), e)
    inst = await disc.async_installed_packages(hass, "media_player.atv")
    check("com.google.android.youtube.tv" in inst and "com.netflix.ninja" in inst and "com.amazon.amazonvideo.livingroom" not in inst, inst)
    # play
    check(player.resolve_method(hass, "media_player.atv", "auto") == "stream", "auto=stream")
    ch = models.Channel(name="ESPN", url="http://h:8080/live/u/p/123.ts", number=5, index=0)
    await player.async_play_on_player(hass, "media_player.atv", ch, "auto")
    c = hass.services.calls[-1]
    check(c[1] == "play_media" and c[2]["media_content_id"].endswith("/123.m3u8") and c[2]["media_content_type"] == "video", "airplay hls (url hidden)")
    ch2 = models.Channel(name="X", url="http://h/stream.ts", number=6, index=1)
    try: await player.async_play_on_player(hass, "media_player.atv", ch2, "auto"); check(False,"ts")
    except HAErr as e: check("AirPlay" in str(e), e)
    check(disc.DiscoveredPlayer("media_player.atv","ATV","apple_tv").is_supported, "Add TV lists it")
asyncio.run(main())
print("passed", ok)
