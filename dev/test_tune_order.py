"""Tunes of one TV run one at a time, and a repeat of the channel just tuned is dropped
(tv.py: async_play, async_step). Run: python dev/test_tune_order.py

tv.py needs much of Home Assistant, so the tune methods are taken out of it (ast) and run
on a fake TV, with a fake player that takes a while to type the digits.
"""
import ast, asyncio, pathlib, textwrap, types
from dataclasses import dataclass

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "tv.py").exists() else _here / "custom_components" / "iptv_manager"
src = (PKG / "tv.py").read_text()
tree = ast.parse(src)
cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "TV")
wanted = {"async_play", "_follow_group", "screen", "_tune_key", "_is_repeat", "_async_play_locked", "async_step", "_async_step_locked"}
methods = [f for f in cls.body if getattr(f, "name", None) in wanted]
assert {f.name for f in methods} == wanted, {f.name for f in methods}
lines = src.splitlines()
def segment(f):  # with its decorators (@staticmethod), dedented
    start = min([d.lineno for d in f.decorator_list] + [f.lineno]) - 1
    return textwrap.dedent("\n".join(lines[start:f.end_lineno]))
body = "\n\n".join(segment(f) for f in methods)

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

@dataclass(frozen=True)
class Channel:
    number: int; name: str; url: str

clock = [1000.0]
typed, busy = [], [0]
async def fake_play_on_player(hass, player, channel, method, app, delay, playlist=None):
    busy[0] += 1
    check(busy[0] == 1, "two tunes typed at once")
    await asyncio.sleep(0.05)
    typed.append(channel.number)
    busy[0] -= 1
async def fake_check(*a): pass

g = {"asyncio": asyncio, "time": types.SimpleNamespace(monotonic=lambda: clock[0]), "Any": object,
     "Channel": Channel, "PlaylistCoordinator": object, "Context": object, "HomeAssistantError": Exception,
     "async_check": fake_check, "async_play_on_player": fake_play_on_player, "get_app": lambda p: None,
     "SOURCE_ACTION": "action", "SOURCE_STEP": "next_previous", "CONF_PLAY_METHOD": "play_method",
     "METHOD_AUTO": "auto", "APP_NONE": "none", "CONF_APP_LAUNCH_DELAY": "d", "DEFAULT_APP_LAUNCH_DELAY": 0,
     "REPEAT_WINDOW": 5, "channel_blocked": lambda *a: False, "callback": lambda f: f,
     "FAVORITES_GROUP": "\u2605 Favorites", "CONF_APP_NAMES": "app_names",
     "app_display_name": lambda pkg, names=None: (names or {}).get(pkg, pkg.rsplit(".", 1)[-1].title()),
     "_LOGGER": types.SimpleNamespace(debug=lambda *a: None, warning=lambda *a: None)}
exec("class Tune:\n" + textwrap.indent(body, "    "), g)

POOL = [Channel(n, f"Ch {n}", f"u{n}") for n in (101, 102, 103, 104)]
class FakeTV(g["Tune"]):
    name = "TV"; player = "media_player.adb"; settings = {}; default_app = None; hass = None; active = None
    def __init__(s):
        s._tune_lock = asyncio.Lock(); s._last_tune = None; s.now_playing = None
        s._data = types.SimpleNamespace(limits=[]); s.current_channels = POOL
        s.app_watch = types.SimpleNamespace(own_tune=lambda: None); s.fired = []
    async def async_wake(s): return False
    def set_active(s, p): pass
    followed = None
    def _follow_group(s, ch):
        if s.followed is not None: s.followed.append(ch.number)
    def async_update_listeners(s): pass
    async def _async_fire_changed(s, ch, prev, source, ctx): s.fired.append(ch.number)

async def main():
    tv = FakeTV()
    # Three taps on one channel at once (the 11:57 case): typed once.
    await asyncio.gather(*(tv.async_play(POOL[0]) for _ in range(3)))
    check(typed == [101] and tv.fired == [101], f"repeat taps typed once {typed}")
    # Two different channels at once: both, one after the other, in order.
    typed.clear(); tv.fired.clear()
    await asyncio.gather(tv.async_play(POOL[1]), tv.async_play(POOL[2]))
    check(typed == [102, 103], f"different channels both tuned, in turn {typed}")
    # The same channel again after the window: tuned again.
    typed.clear(); clock[0] += 6
    await tv.async_play(POOL[2])
    check(typed == [103], f"same channel after {6}s tunes again {typed}")
    # Back to a channel tuned earlier (not the one playing): tuned.
    typed.clear()
    await tv.async_play(POOL[1])
    check(typed == [102], f"switching back is not a repeat {typed}")
    # Two quick 'next' presses: two steps, not one.
    typed.clear(); tv.followed = []
    await asyncio.gather(tv.async_step(1), tv.async_step(1))
    check(typed == [103, 104], f"quick next presses each move on {typed}")
    check(tv.followed == [], f"next/previous keep the category {tv.followed}")
    clock[0] += 10
    await tv.async_play(POOL[0])
    check(tv.followed == [101], f"other tunes show the channel's category {tv.followed}")
    tv.followed = None
    # A failed tune isn't remembered, so trying again works.
    typed.clear(); clock[0] += 10
    async def failing(*a): raise RuntimeError("adb")
    g["async_play_on_player"] = failing
    try:
        await tv.async_play(POOL[0])
    except RuntimeError:
        pass
    g["async_play_on_player"] = fake_play_on_player
    await tv.async_play(POOL[0])
    check(typed == [101], f"retry after a failed tune {typed}")

asyncio.run(main())

# _follow_group: the category dropdown moves to the tuned channel's group.
@dataclass(frozen=True)
class GChannel:
    name: str; group: str
saved = []
class GroupTV:
    _follow_group = g["Tune"]._follow_group
    def __init__(s, group, favs=()):
        s.group = group; s.player = "p"; s.state = {}
        s.active = types.SimpleNamespace(visible_groups=["News", "Sports", "Movies"])
        s._states = types.SimpleNamespace(get=lambda p: s.state, save=lambda: saved.append(1))
        s._favs = list(favs)
    def favorite_names(s): return s._favs
def follow(group, ch, favs=()):
    t = GroupTV(group, favs); t._follow_group(ch); return t.state.get("group")
check(follow("All channels", GChannel("ESPN", "Sports")) == "Sports", "All channels -> the channel's group")
check(follow("News", GChannel("ESPN", "Sports")) == "Sports", "another group -> the channel's group")
check(follow("Sports", GChannel("ESPN", "Sports")) is None, "already in its group: unchanged")
check(follow("\u2605 Favorites", GChannel("ESPN", "Sports"), favs=["ESPN"]) is None, "favorite while on Favorites: stays")
check(follow("\u2605 Favorites", GChannel("CNN", "News"), favs=["ESPN"]) == "News", "non-favorite while on Favorites: its group")
check(follow("News", GChannel("XXX", "Adult")) is None, "group filtered out: unchanged")
# TV.screen: what "what's on the TV" answers from when no IPTV channel is on screen.
class ScreenTV:
    screen = g["Tune"].screen
    def __init__(s, state, app=None, app_name=None, default="com.tvlok.app"):
        attrs = {k: v for k, v in (("app_id", app), ("app_name", app_name)) if v}
        st = None if state is None else types.SimpleNamespace(state=state, attributes=attrs)
        s.hass = types.SimpleNamespace(states=types.SimpleNamespace(get=lambda e: st))
        s.player = "p"; s.default_app = default; s.settings = {}
check(ScreenTV("off").screen == ("off", None), "off TV")
check(ScreenTV("standby").screen == ("off", None), "standby TV")
check(ScreenTV("playing", "com.amazon.amazonvideo.livingroom", "Prime Video").screen == ("app", "Prime Video"), "Prime Video in front")
check(ScreenTV("playing", "com.tvlok.app", "TvLok").screen == ("iptv", None), "IPTV app in front")
check(ScreenTV("playing", "com.example.player").screen == ("app", "Player"), "unnamed app: display name")
check(ScreenTV("playing", "com.netflix.ninja", default=None).screen == ("iptv", None), "no IPTV app set (Kodi, Cast): channel answer")
check(ScreenTV("unavailable").screen == ("iptv", None), "unreachable: falls back to the channel answer")
check(ScreenTV(None).screen == ("iptv", None), "no state")
print(f"tune order: {ok} checks passed")
