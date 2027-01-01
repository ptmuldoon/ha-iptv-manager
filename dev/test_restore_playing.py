"""The channel playing is shown again after a Home Assistant restart (tv.py).
Run: python dev/test_restore_playing.py

The methods are taken out of tv.py (ast) and run on a fake TV; a "restart" is a new TV on
the same saved state.
"""
import ast, json, pathlib, textwrap, types
from dataclasses import dataclass

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "tv.py").exists() else _here / "custom_components" / "iptv_manager"
src = (PKG / "tv.py").read_text()
cls = next(n for n in ast.parse(src).body if isinstance(n, ast.ClassDef) and n.name == "TV")
wanted = {"now_playing", "_restore_playing", "watching", "_in_front", "_saved_channel", "_find_saved",
          "_remember_last", "last_channel", "_tune_key", "set_active", "_on_player_change", "_on_tick"}
methods = [f for f in cls.body if getattr(f, "name", None) in wanted]
assert {f.name for f in methods} == wanted, wanted - {f.name for f in methods}
lines = src.splitlines()
def segment(f):
    start = min([d.lineno for d in f.decorator_list] + [f.lineno]) - 1
    return textwrap.dedent("\n".join(lines[start:f.end_lineno]))
body = "\n\n".join(segment(f) for f in methods)
# The real __init__ must pick up what was saved.
init = next(f for f in cls.body if getattr(f, "name", None) == "__init__")
assert 'self._to_restore' in segment(init) and '.get("playing")' in segment(init)

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

@dataclass(frozen=True)
class Channel:
    number: int; name: str; url: str

class Pool:
    has_epg = False
    def __init__(s, pid, chans):
        s.playlist_id = pid; s.load(chans)
    def load(s, chans): s.data = types.SimpleNamespace(channels=[Channel(n, t, f"http://secret/u/p/{n}.ts") for n, t in chans])
    def channel_by_name(s, name): return next((c for c in s.data.channels if c.name == name), None)

g = {"Channel": Channel, "PlaylistCoordinator": object, "Any": object, "callback": lambda f: f,
     "time": types.SimpleNamespace(time=lambda: 1.0),
     "dt_util": types.SimpleNamespace(utcnow=lambda: types.SimpleNamespace(timestamp=lambda: 1.0)),
     "_LOGGER": types.SimpleNamespace(debug=lambda *a: a[0] % a[1:])}
exec("class Base:\n" + textwrap.indent(body, "    "), g)

APP = "com.example.iptv"
STATE = {}
def box(state="playing", app=APP):
    STATE.clear()
    if state is not None:
        STATE["media_player.tv"] = types.SimpleNamespace(state=state, attributes={"app_id": app} if app else {})

class FakeTV(g["Base"]):
    name = "TV"; player = "media_player.tv"; default_app = APP
    def __init__(s, store, pools):
        s.store, s.playlists, s.saves, s.updates = store, pools, 0, 0
        def save(): s.saves += 1
        s._states = types.SimpleNamespace(get=lambda p: store.setdefault(p, {}), save=save)
        s.hass = types.SimpleNamespace(states=STATE)
        s._now_playing = None; s._to_restore = store.get(s.player, {}).get("playing")
        s._watch_since = None; s._channel_seconds = 0.0; s.programmes = []
    @property
    def active(s):
        wanted = s._states.get(s.player).get("active")
        return next((p for p in s.playlists if p.playlist_id == wanted), s.playlists[0])
    def _account_watch_time(s): pass
    def _cancel_programme_timer(s): pass
    def async_update_listeners(s): s.updates += 1

def restart(store, pools): return FakeTV(json.loads(json.dumps(store)), pools)
CHANS = [(1, "News"), (2, "Sports"), (3, "Movies 24/7"), (4, "Movies 24/7")]
one, two = Pool("one", CHANS), Pool("two", [(9, "News")])
pools = [one, two]

box(); tv = FakeTV({}, pools)
check(tv._restore_playing() is False and tv.now_playing is None, "nothing saved: nothing shown")
tv.now_playing = one.data.channels[1]
saved = tv.store[tv.player]["playing"]
check(saved == {"playlist": "one", "name": "Sports", "number": 2}, saved)
check("secret" not in json.dumps(tv.store), "the link is never stored")
check(tv.saves == 1, "saved once")

new = restart(tv.store, pools)
check(new.now_playing is None, "not before the TV is checked")
check(new._restore_playing() and new.now_playing.name == "Sports", "restored")
check(new.watching and new._watch_since is not None, "watch time counts again")
check(not new._restore_playing(), "only once")

# TV not reachable yet, off, or in another app: wait, then restore
for state, app in ((None, None), ("unavailable", None), ("off", None), ("standby", None), ("playing", "com.other")):
    box(state, app); new = restart(tv.store, pools)
    check(not new._restore_playing() and new.now_playing is None, f"blank while {state} {app}")
    box(); new._on_player_change(None)
    check(new.now_playing.name == "Sports" and new.updates == 1, f"restored after {state} {app}")

# playlist not loaded yet: the minute tick picks it up
late = Pool("one", CHANS); data, late.data = late.data, None
new = restart(tv.store, [late])
check(not new._restore_playing(), "playlist not loaded")
late.data = data; new._on_tick(None)
check(new.now_playing.name == "Sports", "restored by the tick")

# renumbered: by name; gone: blank, never another channel with its number
new = restart(tv.store, [Pool("one", [(2, "Cooking"), (7, "Sports")])]); new._restore_playing()
check(new.now_playing.number == 7, "follows the name")
new = restart(tv.store, [Pool("one", [(2, "Cooking")])])
check(not new._restore_playing() and new.now_playing is None, "gone from the playlist: blank")
# repeated name: the number decides
tv.now_playing = one.data.channels[3]
new = restart(tv.store, pools); new._restore_playing()
check(new.now_playing.number == 4, "the right one of two with the same name")

# a channel learned first wins over the saved one
box("off"); new = restart(tv.store, pools); new.now_playing = one.data.channels[0]
box(); new._on_player_change(None)
check(new.now_playing.name == "News", "the newer channel stays")

# switching playlist clears it, also before it was restored
check(tv.set_active(two) and "playing" not in tv.store[tv.player], "cleared with the playlist")
tv.now_playing = two.data.channels[0]
box("off"); new = restart(tv.store, pools); new.set_active(one); new.set_active(two)
box(); new._on_player_change(None)
check(new.now_playing is None, "an old channel doesn't come back after a playlist switch")

# last channel: unchanged format, still falls back to the number
tv = FakeTV({}, pools)
tv._remember_last(one.data.channels[0], one, one.data.channels[1])
check(tv.store[tv.player]["last"] == {"playlist": "one", "name": "News", "number": 1}, "last saved")
check(tv.last_channel[0].name == "News", "last found")
renamed = FakeTV(tv.store, [Pool("one", [(1, "News HD")])])
check(renamed.last_channel[0].name == "News HD", "last by number")
print(f"test_restore_playing: {ok} checks passed")
