"""Limit rules with Home Assistant stubbed out. Run: python dev/test_limits.py"""
import asyncio, importlib.util, pathlib, sys, types
from datetime import datetime, time

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = str(_here if (_here / "limits.py").exists() else _here / "custom_components" / "iptv_manager")

def mod(name, **kw):
    m = types.ModuleType(name); m.__dict__.update(kw); sys.modules[name] = m; return m
class SVErr(Exception): pass
class Context:
    def __init__(self, user_id=None): self.user_id = user_id
NOW = [datetime(2026, 12, 7, 20, 0)]
dt = types.SimpleNamespace(now=lambda: NOW[0])
mod("homeassistant"); mod("homeassistant.core", Context=Context, HomeAssistant=object, callback=lambda f: f)
mod("homeassistant.exceptions", ServiceValidationError=SVErr, HomeAssistantError=Exception)
mod("homeassistant.util", dt=dt); mod("homeassistant.util.dt", now=dt.now)
mod("homeassistant.const", Platform=types.SimpleNamespace())
spec = importlib.util.spec_from_file_location("iptv", f"{PKG}/__init__.py", submodule_search_locations=[PKG])
sys.modules["iptv"] = importlib.util.module_from_spec(spec)
def load(name):
    s = importlib.util.spec_from_file_location(f"iptv.{name}", f"{PKG}/{name}.py"); m = importlib.util.module_from_spec(s)
    sys.modules[f"iptv.{name}"] = m; s.loader.exec_module(m); return m
const = load("const"); models = load("models"); limits = load("limits")

events = []
class Bus:
    def async_fire(self, t, d, context=None): events.append((t, d))
class Auth:
    async def async_get_user(self, uid): return types.SimpleNamespace(name="Kid")
class TV:
    def __init__(self): self.player = "media_player.tv"; self.name = "Family Room TV"; self.watch_seconds_today = 0
    hass = types.SimpleNamespace(bus=Bus(), auth=Auth())
tv = TV()
ch = lambda group: models.Channel(index=0, number=5, name="X", url="http://h/x.m3u8", group=group)
kids = limits.Limit.from_data("Kids", {"users": ["kid"], "block_adult": True, "blocked_groups": ["US | Horror"],
    "allowed_from": "07:00:00", "allowed_until": "21:00:00", "daily_minutes": 120})
voice = limits.Limit.from_data("Speaker", {"include_voice": True, "allowed_from": "22:00:00", "allowed_until": "06:00:00"})
ok = 0
async def expect(lim, channel, source, ctx, blocked, why=""):
    global ok
    try:
        await limits.async_check(tv, lim, channel, source, ctx)
        assert not blocked, f"expected block: {why}"
    except limits.ChannelBlocked as e:
        assert blocked, f"unexpected block: {e}"
        assert why in str(e), (why, str(e))
    ok += 1
async def main():
    k = Context("kid"); parent = Context("parent"); nouser = Context(None)
    await expect([kids], ch("US | Sports"), "action", k, False)
    await expect([kids], ch("XXX Adults"), "action", k, True, "adult")
    await expect([kids], ch("US | Horror"), "dropdown", k, True, "group is blocked")
    await expect([kids], ch("XXX Adults"), "action", parent, False)          # other user
    await expect([kids], ch("XXX Adults"), "action", nouser, False)          # automation
    NOW[0] = datetime(2026, 12, 7, 21, 30)
    await expect([kids], ch("US | Sports"), "action", k, True, "from 07:00 until 21:00")
    NOW[0] = datetime(2026, 12, 7, 20, 0); tv.watch_seconds_today = 121 * 60
    await expect([kids], ch("US | Sports"), "action", k, True, "120 minutes")
    tv.watch_seconds_today = 0
    # overnight window for voice without a user
    NOW[0] = datetime(2026, 12, 7, 23, 0)
    await expect([voice], ch("US | Sports"), "voice", nouser, False)
    NOW[0] = datetime(2026, 12, 7, 12, 0)
    await expect([voice], ch("US | Sports"), "voice", nouser, True, "from 22:00 until 06:00")
    await expect([voice], ch("US | Sports"), "action", nouser, False)       # not voice
    # tv filter
    other = limits.Limit.from_data("Bedroom", {"users": ["kid"], "tvs": ["media_player.other"], "block_adult": True})
    await expect([other], ch("XXX"), "action", k, False)
    assert limits.channel_blocked(tv, [kids], ch("US | Horror"), "next_previous", k)
    assert not limits.channel_blocked(tv, [kids], ch("US | Sports"), "next_previous", k)
    zero = limits.Limit.from_data("Zero", {"users": ["kid"], "daily_minutes": 0})
    assert zero.daily_minutes is None  # 0 = unlimited
    tv.watch_seconds_today = 999 * 60
    await expect([zero], ch("US | Sports"), "action", k, False)
    tv.watch_seconds_today = 0
    assert events and events[0][0] == "iptv_manager_channel_blocked" and events[0][1]["user_name"] == "Kid"
    print("passed", ok + 3)
asyncio.run(main())
