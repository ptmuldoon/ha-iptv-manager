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
wanted = {"async_play", "_follow_group", "screen", "_tune_key", "_is_repeat", "_async_play_locked", "async_step", "_async_step_locked",
          "_async_check_tune", "async_app_changed", "_with_app_number",
          "_remember_last", "_saved_channel", "_find_saved", "last_channel", "async_play_last",
          "_async_down_reason", "_down_message"}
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
    number: int; name: str; url: str; group: str = "G"

clock = [1000.0]
typed, busy = [], [0]
recalls = []
async def fake_play_on_player(hass, player, channel, method, app, delay, playlist=None, recall=False):
    recalls.append(recall)
    busy[0] += 1
    check(busy[0] == 1, "two tunes typed at once")
    await asyncio.sleep(0.05)
    typed.append(channel.number)
    busy[0] -= 1
async def fake_check(*a): pass

g = {"asyncio": asyncio, "time": types.SimpleNamespace(monotonic=lambda: clock[0]), "Any": object, "Callable": __import__("collections.abc").abc.Callable,
     "Channel": Channel, "PlaylistCoordinator": object, "Context": object, "HomeAssistantError": Exception,
     "async_check": fake_check, "async_play_on_player": fake_play_on_player, "get_app": lambda p: None,
     "SOURCE_ACTION": "action", "SOURCE_STEP": "next_previous", "CONF_PLAY_METHOD": "play_method",
     "METHOD_AUTO": "auto", "APP_NONE": "none", "CONF_APP_LAUNCH_DELAY": "d", "DEFAULT_APP_LAUNCH_DELAY": 0,
     "REPEAT_WINDOW": 5, "channel_blocked": lambda *a: False, "callback": lambda f: f,
     "FAVORITES_GROUP": "\u2605 Favorites", "CONF_APP_NAMES": "app_names",
     "app_display_name": lambda pkg, names=None: (names or {}).get(pkg, pkg.rsplit(".", 1)[-1].title()),
     "replace": lambda ch, **kw: Channel(**{**ch.__dict__, **kw}), "CONF_APP_NUMBERS": "app_numbers",
     "NUMBERS_PLAYLIST": "playlist", "IPTVApp": object,
     "app_number": lambda nums, ch: (nums or {}).get(ch.name, (nums or {}).get(str(ch.number))),
     "ChannelDown": type("ChannelDown", (Exception,), {}), "EVENT_CHANNEL_DOWN": "iptv_manager_channel_down",
     "streamcheck": types.SimpleNamespace(DOWN="down", OK="ok", UNKNOWN="unknown"), "STEP_DOWN_TRIES": 5,
     "TUNE_CHECK_WAIT": 20, "SYNC_REFRESH_GAP": 600, "SOURCE_APP": "app",
     "xtream_stream_id": lambda url: url.rsplit("/", 1)[-1].split(".")[0] if "/live/" in url else None,
     "_LOGGER": types.SimpleNamespace(debug=lambda *a: None, warning=lambda *a: LOG.append(("warning", a)),
                                      info=lambda *a: LOG.append(("info", a)))}
LOG = []
exec("class Tune:\n" + textwrap.indent(body, "    "), g)

POOL = [Channel(n, f"Ch {n}", f"u{n}") for n in (101, 102, 103, 104)]
class FakeTV(g["Tune"]):
    name = "TV"; player = "media_player.adb"; settings = {}; default_app = None; hass = None; active = None
    def __init__(s):
        s._tune_lock = asyncio.Lock(); s._last_tune = None; s.now_playing = None
        s._data = types.SimpleNamespace(limits=[]); s.current_channels = POOL
        s.app_watch = types.SimpleNamespace(own_tune=lambda: clock[0]); s.fired = []; s._tune_gen = 0
        s._store = {}; s._states = types.SimpleNamespace(get=lambda p: s._store.setdefault(p, {}), save=lambda: None)
    async def async_wake(s): return False
    def set_active(s, p): pass
    followed = None
    def _follow_group(s, ch):
        if s.followed is not None: s.followed.append(ch.number)
    def async_update_listeners(s): pass
    async def _async_fire_changed(s, ch, prev, source, ctx): s.fired.append(ch.number)
    def _checks_tune(s, app, method): return False
    def _for_app_playlist(s, ch, pool, app, method): return ch, pool  # dev/test_app_playlist.py
    def _note_seen_stream(s, stream_id): return None
    def _pool_of_stream(s, stream_id): return None
    def note_app_playlist(s, pool):  # the old behaviour: follow the app's playlist
        if pool is not s.active: s.set_active(pool)
    def _checks_link_tune(s, app, method): return False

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

# --- the TvLok tune check: the app logs the stream id it opened (app_watch.async_confirm)
def xc(n, sid, name=None):
    return Channel(n, name or f"Ch {n}", f"http://x/live/u/p/{sid}.ts")
class Pool:
    """A playlist coordinator: renumber=True makes a refresh give the channels new numbers."""
    title = "Playlist"; data = None; playlist_id = "p"; checks_channels = False
    def __init__(s, chans, renumbered=None, fails=False):
        s.chans = list(chans); s.renumbered = renumbered; s.fails = fails; s.refreshes = 0; s.problem = None
    def channel_by_stream_id(s, sid):
        return next((c for c in s.chans if c.url.endswith(f"/{sid}.ts")), None)
    async def async_refresh(s):
        s.refreshes += 1
        if s.fails: s.problem = "connect"; return
        if s.renumbered is not None: s.chans = list(s.renumbered)
class CheckTV(FakeTV):
    default_app_name = "TvLok"
    def __init__(s, pool, shows):
        super().__init__(); s.active = pool; s.shows = list(shows); s.last_tune_check = None
        s._sync_refresh_at = None; s.checks = []; s.app_changes = []
        async def confirm(since, wait):
            await asyncio.sleep(0)
            if s.shows:
                shown = s.shows.pop(0)
                return (shown[1:], False) if shown.startswith("~") else (shown, True)
            return None, False
        s.app_watch = types.SimpleNamespace(own_tune=lambda: clock[0], async_confirm=confirm)
    def _checks_tune(s, app, method): return True
    def _start_tune_check(s, channel, playlist, since, source, context, retry):
        s.checks.append(asyncio.ensure_future(s._async_check_tune(channel, playlist, since, source, context, retry, s._tune_gen)))
    async def settle(s):
        while any(not t.done() for t in s.checks):
            await asyncio.gather(*s.checks)
async def checks():
    old = [xc(36132, 111, "US: ESPN"), xc(36133, 222, "US: ESPN 2")]
    new = [xc(17140, 111, "US: ESPN"), xc(17141, 222, "US: ESPN 2")]
    # The app opens the channel asked for: confirmed, nothing else happens.
    typed.clear(); clock[0] += 10
    tv = CheckTV(Pool(old), ["111"]); await tv.async_play(old[0]); await tv.settle()
    check(typed == [36132] and tv.active.refreshes == 0 and tv.last_tune_check.endswith("confirmed"), (typed, tv.last_tune_check))
    # The provider renumbered: the app opens another channel; a refresh gives the new number,
    # and the channel is tuned again by it (then confirmed).
    typed.clear(); clock[0] += 10
    tv = CheckTV(Pool(old, renumbered=new), ["222", "111"]); await tv.async_play(old[0]); await tv.settle()
    check(typed == [36132, 17140] and tv.active.refreshes == 1, typed)
    check(tv.now_playing.number == 17140 and tv.last_tune_check.endswith("confirmed"), (tv.now_playing, tv.last_tune_check))
    # Still wrong after the retune: one retune only, and a warning.
    typed.clear(); clock[0] += 10; LOG.clear()
    tv = CheckTV(Pool(old, renumbered=new), ["222", "222"]); await tv.async_play(old[0]); await tv.settle()
    check(typed == [36132, 17140] and any(k == "warning" for k, _ in LOG), (typed, LOG))
    # Same numbers after the refresh: the app's own playlist is the stale one; no retune.
    typed.clear(); clock[0] += 10; LOG.clear()
    tv = CheckTV(Pool(old), ["222"]); await tv.async_play(old[0]); await tv.settle()
    check(typed == [36132] and tv.active.refreshes == 1, typed)
    check(any(k == "warning" and "may be out of date" in str(a) for k, a in LOG), LOG)
    # The refresh fails: no retune, a warning that says so.
    typed.clear(); clock[0] += 10; LOG.clear()
    tv = CheckTV(Pool(old, fails=True), ["222"]); await tv.async_play(old[0]); await tv.settle()
    check(typed == [36132] and any("couldn't be refreshed" in str(a) for k, a in LOG), (typed, LOG))
    # A second wrong tune soon after doesn't refresh the provider again.
    typed.clear(); clock[0] += 10
    tv = CheckTV(Pool(old), ["222", "111"]); await tv.async_play(old[0]); await tv.settle()
    clock[0] += 10; await tv.async_play(old[1]); await tv.settle()
    check(tv.active.refreshes == 1, tv.active.refreshes)
    # The app showed nothing (a dead stream, a box on screen): noted, nothing else.
    typed.clear(); clock[0] += 10
    tv = CheckTV(Pool(old), []); await tv.async_play(old[0]); await tv.settle()
    check(typed == [36132] and tv.active.refreshes == 0 and "no channel" in tv.last_tune_check, tv.last_tune_check)
    # A newer tune while checking: the old check stops (no refresh, no retune of the old one).
    typed.clear(); clock[0] += 10
    tv = CheckTV(Pool(old, renumbered=new), ["222", "222"])
    await tv.async_play(old[0]); tv._tune_gen += 1; await tv.settle()
    check(typed == [36132] and tv.active.refreshes == 0, typed)
    # Already on the channel: the app logs nothing new, but its last stream is the one asked for.
    typed.clear(); clock[0] += 10
    tv = CheckTV(Pool(old), ["~111"]); await tv.async_play(old[0]); await tv.settle()
    check(tv.active.refreshes == 0 and tv.last_tune_check.endswith("(already playing)"), tv.last_tune_check)
    # Nothing new and the last stream is another channel: the number did nothing (noted only).
    typed.clear(); clock[0] += 10
    tv = CheckTV(Pool(old), ["~222"]); await tv.async_play(old[0]); await tv.settle()
    check(tv.active.refreshes == 0 and "no channel" in tv.last_tune_check, tv.last_tune_check)
    # A link without a stream id (M3U): not checked.
    typed.clear(); clock[0] += 10
    tv = CheckTV(Pool(old), ["222"]); await tv.async_play(Channel(5, "M3U", "http://x/stream.m3u8")); await tv.settle()
    check(typed == [5] and tv.shows == ["222"], tv.shows)
asyncio.run(checks())

# The app's own numbers (TV setting app_numbers): typed instead of the playlist's, for
# apps tuned by number only; what's playing stays the playlist's channel.
async def app_numbers():
    typed.clear(); clock[0] += 10
    tv = FakeTV(); tv.settings = {"app_numbers": {"ESPN": 206, "16268": 207}}
    espn, espn2, cnn = Channel(36132, "ESPN", "u1"), Channel(16268, "ESPN 2", "u2"), Channel(34384, "CNN", "u3")
    for ch in (espn, espn2, cnn):
        clock[0] += 10; await tv.async_play(ch)
    check(typed == [206, 207, 34384], typed)
    check(tv.now_playing == cnn, tv.now_playing)
    clock[0] += 10; await tv.async_play(espn); check(tv.now_playing == espn, "now playing keeps the playlist number")
    # iMPlayer / IPTV Deck aren't tuned by typed numbers: left alone
    other = types.SimpleNamespace(numbers="group")
    check(tv._with_app_number(espn, other) is espn, "group apps untouched")
    check(tv._with_app_number(espn, types.SimpleNamespace(numbers="playlist")).number == 206, "number apps use it")
asyncio.run(app_numbers())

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
# --- "go back to the last channel"
class LastPool:
    checks_channels = False
    def __init__(s, pid, chans):
        s.playlist_id = pid; s.chans = list(chans); s.data = types.SimpleNamespace(channels=s.chans)
    def channel_by_name(s, name):
        return next((c for c in s.chans if c.name == name), None)
class LastTV(FakeTV):
    def __init__(s, pools):
        super().__init__(); s.playlists = pools; s.active = pools[0]
    def set_active(s, p): s.active = p
A = LastPool("a", POOL); B = LastPool("b", [Channel(7, "Other 7", "b7")])
async def last_channel():
    tv = LastTV([A, B])
    check(tv.last_channel is None and await tv.async_play_last() is None, "nothing to go back to yet")
    clock[0] += 10; await tv.async_play(POOL[0])
    check(tv.last_channel is None, "first channel: still nothing before it")
    clock[0] += 10; await tv.async_play(POOL[2])
    check(tv.last_channel == (POOL[0], A), f"last is the channel left {tv.last_channel}")
    check("url" not in tv._store["media_player.adb"]["last"] and "u101" not in str(tv._store), "link never stored")
    typed.clear(); clock[0] += 10
    check(recalls[-2:] == [False, False], f"ordinary tunes aren't recalls {recalls}")
    recalls.clear()
    check(await tv.async_play_last() == POOL[0] and typed == [101], f"go back tunes it {typed}")
    check(recalls == [True], f"go back is a recall tune {recalls}")
    check(tv.last_channel == (POOL[2], A), "going back again returns (toggle)")
    clock[0] += 10; await tv.async_play(POOL[0])  # the same channel again: last unchanged
    check(tv.last_channel == (POOL[2], A), "a repeat of the playing channel keeps last")
    # Another playlist: going back switches the playlist too.
    clock[0] += 10; await tv.async_play(B.chans[0], B)
    check(tv.active is B and tv.last_channel == (POOL[0], A), "last remembers its playlist")
    clock[0] += 10; await tv.async_play_last()
    check(tv.active is A and tv.now_playing == POOL[0], "back to the other playlist")
    # The app changed channel by itself: that counts too.
    await tv.async_app_changed(POOL[3], A)
    check(tv.last_channel == (POOL[0], A), "app's own change remembered")
    # Playlist refreshed and renumbered: found by name; renamed but same number: found by number.
    A.chans[0] = Channel(555, "Ch 101", "u101"); A.data.channels = A.chans
    check(tv.last_channel[0].number == 555, "found by name after renumbering")
    A.chans[0] = Channel(101, "Ch 101 HD", "u101"); A.data.channels = A.chans
    tv._store["media_player.adb"]["last"]["number"] = 101
    check(tv.last_channel[0].name == "Ch 101 HD", "found by number after a rename")
    # The same name twice (two "24/7: Game of Thrones"): the saved number picks the copy.
    twin = Channel(909, "Ch 101 HD", "u909"); A.chans.append(twin); A.data.channels = A.chans
    tv._store["media_player.adb"]["last"]["number"] = 909
    check(tv.last_channel[0] is twin, f"duplicate name: the saved number's copy {tv.last_channel}")
    tv._store["media_player.adb"]["last"]["number"] = 101
    check(tv.last_channel[0].number == 101, "duplicate name: the other copy")
    tv._store["media_player.adb"]["last"] = {"playlist": "gone", "name": "x", "number": 1}
    check(tv.last_channel is None, "playlist removed: nothing")
asyncio.run(last_channel())

# ---- Channels that aren't working at the provider (streamcheck via the playlist)
class FakePool:
    title = "P"; playlist_id = "p"; data = None
    def __init__(s, down=(), checks=True):
        s.down = {u: "not found (HTTP 404)" for u in down}; s.checks_channels = checks; s.asked = []; s.known = set()
    async def async_check_channel(s, ch, fresh=False):
        s.asked.append(ch.number); s.known.add(ch.url)
        return types.SimpleNamespace(state="down" if ch.url in s.down else "ok", reason=s.down.get(ch.url, "video"))
    def is_down(s, ch): return ch.url in s.down and ch.url in s.known
    def down_reason(s, ch): return s.down[ch.url] if s.is_down(ch) else None
    def similar_channels(s, ch): return [c for c in POOL if c.name.startswith(ch.name) and c is not ch][:2]

class DownTV(FakeTV):
    def __init__(s, pool):
        super().__init__(); s.active = pool; s.woken = 0; s.events = []
        s.hass = types.SimpleNamespace(bus=types.SimpleNamespace(async_fire=lambda ev, data, context=None: s.events.append((ev, data))))
    async def async_wake(s):
        s.woken += 1; return False
    def _for_app_playlist(s, ch, pl, app, method): return ch, pl

async def down_channels():
    typed.clear()
    pool = FakePool(down={"u102"})
    tv = DownTV(pool)
    try:
        await tv.async_play(POOL[1])
        check(False, "a channel that's down was tuned")
    except g["ChannelDown"] as err:
        check("Ch 102 isn't working at the provider right now: not found (HTTP 404)." in str(err), str(err))
    check(typed == [] and tv.woken == 0, "down: the TV isn't woken or tuned")
    check(tv.events and tv.events[0][0] == "iptv_manager_channel_down" and tv.events[0][1]["number"] == 102
          and tv.events[0][1]["reason"].startswith("not found") and "url" not in tv.events[0][1], tv.events)
    await tv.async_play(POOL[0])
    check(typed == [101] and tv.woken == 1 and pool.asked == [102, 101], (typed, pool.asked))
    # next: 102 is down (known), so 101 -> 103 without asking about 102 again
    typed.clear(); pool.asked.clear()
    tv.now_playing = POOL[0]; tv._last_tune = None
    ch = await tv.async_step(1)
    check(ch.number == 103 and typed == [103] and pool.asked == [103], (ch, typed, pool.asked))
    # a channel found down during the step is passed over: 103 -> 104 down (new) -> 101
    pool.down["u104"] = "no video within 8 s"
    typed.clear(); pool.asked.clear(); tv.now_playing = POOL[2]; tv._last_tune = None
    ch = await tv.async_step(1)
    check(ch.number == 101 and typed == [101] and pool.asked == [104, 101], (ch, typed, pool.asked))
    # every channel down: refused with the channel's own reason, nothing tuned
    pool.down = {c.url: "not found (HTTP 404)" for c in POOL}; pool.known = {c.url for c in POOL}
    typed.clear(); tv._last_tune = None
    try:
        await tv.async_step(1)
        check(False, "tuned with every channel down")
    except g["ChannelDown"] as err:
        check("isn't working at the provider" in str(err) and typed == [], str(err))
    # the app's own previous channel (recall) and retunes aren't checked
    pool2 = FakePool(down={"u103"}); tv2 = DownTV(pool2); typed.clear()
    await tv2.async_play(POOL[2], recall=True)
    check(typed == [103] and pool2.asked == [], "recall: not checked")
    # setting off: nothing asked, channel tuned
    pool3 = FakePool(down={"u103"}, checks=False); tv3 = DownTV(pool3); typed.clear()
    await tv3.async_play(POOL[2])
    check(typed == [103] and pool3.asked == [], "check off: tuned without asking")
    # unknown answers (server unreachable etc.) don't stop a tune
    class Unsure(FakePool):
        async def async_check_channel(s, ch, fresh=False):
            s.asked.append(ch.number); return types.SimpleNamespace(state="unknown", reason="the provider's server can't be reached")
    tv4 = DownTV(Unsure()); typed.clear()
    await tv4.async_play(POOL[3])
    check(typed == [104], "unknown: tuned anyway")
asyncio.run(down_channels())

print(f"tune order: {ok} checks passed")
