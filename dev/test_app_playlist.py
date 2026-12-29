"""Follow the app's playlist (TV setting follow_app_playlist) and the playlist mismatch
warning (tv.py). Run: python dev/test_app_playlist.py

The methods are taken out of tv.py (ast) and run on a fake TV with fake playlists.
"""
import ast, asyncio, pathlib, textwrap, types
from dataclasses import dataclass

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "tv.py").exists() else _here / "custom_components" / "iptv_manager"
src = (PKG / "tv.py").read_text()
cls = next(n for n in ast.parse(src).body if isinstance(n, ast.ClassDef) and n.name == "TV")
wanted = {"set_active", "follows_app_playlist", "app_playlist", "playlist_mismatch", "_app_playlist_newer",
          "note_app_playlist", "_pool_of_stream", "_note_seen_stream", "_for_app_playlist",
          "async_app_changed", "_async_check_tune"}
methods = [f for f in cls.body if getattr(f, "name", None) in wanted]
assert {f.name for f in methods} == wanted, wanted - {f.name for f in methods}
lines = src.splitlines()
def segment(f):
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

class Pool:
    def __init__(s, pid, title, chans):
        s.playlist_id, s.title, s.data = pid, title, object()
        s.chans = [Channel(n, name, f"http://x/live/u/p/{sid}.ts") for n, name, sid in chans]
    def channel_by_stream_id(s, sid): return next((c for c in s.chans if c.url.endswith(f"/{sid}.ts")), None)
    def channel_by_name(s, name): return next((c for c in s.chans if c.name == name), None)
    def best_channel(s, q):  # stand-in for the real ranking: first word after the prefix
        word = q.split(": ")[-1].split()[0].lower()
        return next((c for c in s.chans if word in c.name.lower()), None)
    async def async_refresh(s): REFRESHED.append(s.title)

HOME = Pool("home", "Home", [(501, "US: CNN", "9001"), (502, "US: ESPN", "9002")])
BACKUP = Pool("backup", "Backup", [(41, "US: CNN HD", "7001"), (42, "US: ESPN", "7002")])
REFRESHED, LOG = [], []
clock = [1000.0]
g = {"time": types.SimpleNamespace(time=lambda: clock[0], monotonic=lambda: clock[0]),
     "Channel": Channel, "PlaylistCoordinator": object, "Context": object, "IPTVApp": object,
     "callback": lambda f: f, "CONF_FOLLOW_APP_PLAYLIST": "follow_app_playlist",
     "METHOD_CHANNEL_NUMBER": "channel_number", "TUNE_CHECK_WAIT": 20, "SYNC_REFRESH_GAP": 600,
     "SOURCE_APP": "app",
     "resolve_method": lambda hass, player, method, app: METHOD[0],
     "xtream_stream_id": lambda url: url.rsplit("/", 1)[-1].split(".")[0],
     "_LOGGER": types.SimpleNamespace(debug=lambda *a: None, info=lambda *a: LOG.append(("info", a[0] % a[1:])),
                                      warning=lambda *a: LOG.append(("warning", a[0] % a[1:])))}
METHOD = ["channel_number"]
exec("class Base:\n" + textwrap.indent(body, "    "), g)

class FakeTV(g["Base"]):
    name = "TV"; player = "media_player.adb"; hass = None; default_app = "com.tvlok.app"; default_app_name = "TvLok"
    def __init__(s, follow=True):
        s.settings = {} if follow else {"follow_app_playlist": False}
        s.playlists = [HOME, BACKUP]; s._store = {}; s.now_playing = None; s._tune_gen = 0
        s._states = types.SimpleNamespace(get=lambda p: s._store.setdefault(p, {}), save=lambda: None)
        s._store[s.player] = {"active": "backup"}; s.updates = 0; s.fired = []; s.confirm = (None, False)
        async def confirm(since, wait): return s.confirm
        s.app_watch = types.SimpleNamespace(async_confirm=confirm); s._sync_refresh_at = None
        s.last_tune_check = None
    @property
    def active(s): return next(p for p in s.playlists if p.playlist_id == s._store[s.player]["active"])
    def async_update_listeners(s): s.updates += 1
    def _remember_last(s, *a): pass
    def _follow_group(s, ch): pass
    async def _async_fire_changed(s, *a): s.fired.append(a[3] if len(a) > 3 else None)
    async def async_play(s, *a, **k): s.replayed = a

def run(c): return asyncio.run(c)
APP = object()

# --- the app changes channel itself on Home while IPTV Manager uses Backup -> switch
tv = FakeTV()
run(tv.async_app_changed(HOME.chans[1], HOME))
check(tv.active is HOME, "follow on: switch to the app's playlist")
check(tv.app_playlist is HOME and tv.playlist_mismatch is None, "app playlist noted, no mismatch")
check(any("is playing from Home" in m for _, m in LOG), "switch logged")
# off: notes, keeps Backup, shows the mismatch
tv = FakeTV(follow=False)
run(tv.async_app_changed(HOME.chans[1], HOME))
check(tv.active is BACKUP, "follow off: playlist kept")
check(tv.playlist_mismatch is HOME, "follow off: mismatch reported")
check(tv.now_playing == HOME.chans[1], "now playing still follows the app")
# another app than the one seen: forgotten
tv.default_app = "com.other"
check(tv.app_playlist is None and tv.playlist_mismatch is None, "app_playlist is per app")

# --- tuning translates to the app's playlist
tv = FakeTV()
tv.note_app_playlist(HOME)          # app seen on Home -> active Home
clock[0] += 10
tv.set_active(BACKUP)               # not by user: e.g. tune with playlist given? still newer check
ch, pool = tv._for_app_playlist(BACKUP.chans[0], BACKUP, APP, "auto")
check((ch.number, pool) == (501, HOME), "Backup CNN HD tuned as Home US: CNN (best name)")
ch, pool = tv._for_app_playlist(BACKUP.chans[1], BACKUP, APP, "auto")
check((ch.number, pool) == (502, HOME), "same name first: US: ESPN 502")
ch, pool = tv._for_app_playlist(HOME.chans[0], HOME, APP, "auto")
check(pool is HOME and ch.number == 501, "already the app's playlist: unchanged")
check(tv._for_app_playlist(BACKUP.chans[0], BACKUP, None, "auto")[1] is BACKUP, "no app (stream): unchanged")
METHOD[0] = "android_intent"
check(tv._for_app_playlist(BACKUP.chans[0], BACKUP, APP, "auto")[1] is BACKUP, "link method: unchanged")
METHOD[0] = "channel_number"
# user picks Backup afterwards -> wins until the app is seen again
clock[0] += 10
tv.set_active(BACKUP, by_user=True)
check(tv._for_app_playlist(BACKUP.chans[0], BACKUP, APP, "auto")[1] is BACKUP, "user's choice wins")
check(tv.playlist_mismatch is HOME, "but the mismatch shows")
clock[0] += 10
tv.note_app_playlist(HOME)
check(tv.active is HOME, "seen again on Home -> switched back")
# setting off: never translates
tv2 = FakeTV(follow=False); tv2.note_app_playlist(HOME)
check(tv2._for_app_playlist(BACKUP.chans[0], BACKUP, APP, "auto")[1] is BACKUP, "off: no translation")
# no similar channel: tuned as asked, warned
LOG.clear(); tv = FakeTV(); tv.note_app_playlist(HOME); clock[0] += 1
odd = Channel(999, "Weather Now", "http://x/live/u/p/77.ts")
check(tv._for_app_playlist(odd, BACKUP, APP, "auto") == (odd, BACKUP), "no match: as asked")
check(any(l == "warning" and "no channel like" in m for l, m in LOG), "no match warned")

# --- tune check: app showed a NEW channel from the other playlist
tv = FakeTV(); tv._tune_gen = 1
tv.confirm = ("9001", True)        # Home CNN appeared after tuning Backup 41
LOG.clear()
run(tv._async_check_tune(BACKUP.chans[0], BACKUP, 0, "action", None, False, 1))
check("from Home" in tv.last_tune_check, f"check names the app's playlist: {tv.last_tune_check}")
check(tv.active is HOME, "switched to the app's playlist")
check(not REFRESHED, "no playlist refresh for a mismatch")
check(any("another playlist" in m for _, m in LOG), "mismatch warning")
# no new channel; last one from Home: message only, nothing recorded
tv = FakeTV(); tv._tune_gen = 1; tv.confirm = ("9002", False); LOG.clear()
run(tv._async_check_tune(BACKUP.chans[0], BACKUP, 0, "action", None, False, 1))
check("it plays from Home" in tv.last_tune_check, f"no-channel check names the cause: {tv.last_tune_check}")
check(tv.active is BACKUP and tv.app_playlist is None, "an old channel isn't recorded")
# no new channel, no clue
tv = FakeTV(); tv._tune_gen = 1; tv.confirm = (None, False); LOG.clear()
run(tv._async_check_tune(BACKUP.chans[0], BACKUP, 0, "action", None, False, 1))
check(any("another playlist than Backup" in m for _, m in LOG), "plain no-channel log hints at the playlist")
# confirmed on the same playlist notes it
tv = FakeTV(); tv._tune_gen = 1; tv.confirm = ("7001", True)
run(tv._async_check_tune(BACKUP.chans[0], BACKUP, 0, "action", None, False, 1))
check(tv.last_tune_check.endswith("confirmed") and tv.app_playlist is BACKUP, "confirm notes the playlist")

# --- callers mark user choices; page + strings
for f, needle in (("select.py", "by_user=True"), ("services.py", "by_user=True"), ("intent.py", "by_user=True"),
                  ("config_flow.py", "by_user=True")):
    check(needle in (PKG / f).read_text(), f"{f} marks the user's choice")
check((PKG / "services.py").read_text().count("by_user=True") == 2, "services: both set_active calls")
ws = (PKG / "websocket.py").read_text()
check('"playlist_mismatch"' in ws and '"app_playlist"' in ws, "tv_status has the mismatch fields")
js = (PKG / "frontend" / "iptv-manager-panel.js").read_text()
check("tvwarn" in js and 'data-act="useapp"' in js and "IPTV Manager playlist:" in js, "TVs tab warning")
import json
strings = json.loads((PKG / "strings.json").read_text())
check(json.dumps(strings).count("follow_app_playlist") == 4, "setting text in both TV forms")
print(f"test_app_playlist: {ok} checks OK")
