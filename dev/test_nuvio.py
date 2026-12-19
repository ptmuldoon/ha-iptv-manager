"""Checks for tuning Nuvio + IPTV by a link to the channel (nuvio://livetv/channel/<key>),
Home Assistant stubbed out. Run: python dev/test_nuvio.py

A fake Nuvio builds its channel keys the way the app's source does (homelessbrian/NuvioPlusIPTV,
LiveTvRepository: "<playlist id>|<tvg-id>|<name>", "#2" ... for repeats), opens a known key
full screen and its guide for an unknown one, and reports the channel name in its media session
the way the real app did on an onn 4K Pro (1.2.0-beta.6.2, 2026-12-19). Nothing talks to a real
device.
"""
import asyncio, importlib.util, pathlib, re, shlex, sys, types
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

PKG_ID = "com.nuvio.livetv"
NUVIO = discovery.KNOWN_APPS[PKG_ID]
check(NUVIO.numbers == discovery.NUMBERS_LINK and NUVIO.mode == discovery.METHOD_CHANNEL_NUMBER, "Nuvio profile")
check(discovery.looks_like_iptv(PKG_ID), "Nuvio is listed as an IPTV app")

ID = "3f6c2a1e-7b4d-4c8e-9a10-2b3c4d5e6f70"  # made up
OTHER = "0f1e2d3c-4b5a-4968-8776-a5b4c3d2e1f0"
U = "http://h/live/u/p/{}.ts"
rows = [("US: ESPN FHD", "ESPN.us", "USA | Sports"), ("US: CNN", "CNN.us", "USA | News"),
        ("US: ESPN", "ESPN.us", "USA | Sports"), ("US: ESPN", "ESPN.us", "4K | Sports"),
        ("24/7: Star Wars", None, "24/7"), ("US: ESPN", "ESPN.us", "Backup | Sports"),
        ("Odd 'quote' $name \\ & more", "odd.us", "Misc")]
CH = [models.Channel(index=i, number=100 + i, name=n, url=U.format(i), group=g, tvg_id=t) for i, (n, t, g) in enumerate(rows)]
PL = models.Playlist(CH)

# --- reading the playlist ids out of the backups
check(player.parse_link_ids("") is None, "no mark: the read failed")
check(player.parse_link_ids("IPTVM_IDS\n") == [], "no backups")
check(player.parse_link_ids(f"{ID}\n{OTHER}\n{ID}\ngarbage\nIPTVM_IDS\n") == [ID, OTHER], "newest first, no repeats")
cmd = player.link_ids_command()
check(cmd.startswith("cd '/sdcard/Download/Nuvio + IPTV'") and cmd.endswith("echo IPTVM_IDS"), cmd)
check(cmd.count("| grep -o '[0-9a-f]") == 1 and '"$f"' in cmd, "only UUIDs leave the device; names with spaces")
# The on-device filters, run here over a backup shaped like the real one (escaped JSON inside JSON).
backup = ('{"format":"nuvio-plus-iptv-backup","data":"{\\"playlists\\":[{\\"name\\":\\"Home\\",\\"importLive\\":true,'
          f'\\"id\\":\\"{ID}\\",\\"linkUsername\\":\\"\\",\\"xtreamServer\\":\\"http://secret.example:80\\",'
          '\\"xtreamPassword\\":\\"hunter2\\"}],\\"deviceUid\\":\\"' + OTHER + '\\"}"}')
first = re.findall(r"[^a-zA-Z]id[^0-9a-zA-Z]{1,6}[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", backup)
found = [re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", f).group(0) for f in first]
check(found == [ID], f"the playlist id, not other UUIDs or the login {found}")

# --- keys and links
check(player.link_key(PL, CH[0], ID) == f"{ID}|ESPN.us|US: ESPN FHD", "unique name")
check(player.link_key(PL, CH[2], ID) == f"{ID}|ESPN.us|US: ESPN", "first of a repeated name")
check(player.link_key(PL, CH[3], ID) == f"{ID}|ESPN.us|US: ESPN#2", "second")
check(player.link_key(PL, CH[5], ID) == f"{ID}|ESPN.us|US: ESPN#3", "third")
check(player.link_key(PL, CH[4], ID) == f"{ID}||24/7: Star Wars", "no tvg-id")
link = player.link_command(PKG_ID, player.link_key(PL, CH[6], ID))
inner = link.split("'")[1]
check(link.count("'") == 2 and re.fullmatch(r"nuvio://livetv/channel/[A-Za-z0-9_.~%-]+", inner), f"link is shell-safe: {link}")
check(link.startswith("am start -a android.intent.action.VIEW -d 'nuvio://") and link.endswith(f"' {PKG_ID}"), link)
wait = player.link_wait_command(PKG_ID, "k", CH[6].name)
look = wait.split("grep -qF -- ", 1)[1].split("; }", 1)[0]
check(shlex.split(look) == [f"description={CH[6].name}, "], f"name quoted for the shell: {look}")
check(player.LINK_DEVICE_WAIT + 2 < 9 and "-lt 400 ]" in wait and "/proc/uptime" in wait, "on-device wait under the ADB timeout, by the device's uptime")
try:
    player.link_command("x; rm -rf /", "k"); check(False, "unsafe package accepted")
except HAErr:
    check(True, "")

# --- the fake app
class FakeNuvio:
    """Nuvio's keys for its copy of the playlist; a link with a known key plays it, any other
    opens the guide (the channel playing keeps playing)."""
    def __init__(s, channels, playlist_id=ID, backups=(ID,), playing=None):
        s.keys = {}
        for ch in channels:
            base = f"{playlist_id}|{ch.tvg_id or ''}|{ch.name}"; key = base; n = 2
            while key in s.keys: key = f"{base}#{n}"; n += 1
            s.keys[key] = ch
        s.backups = list(backups); s.playing = playing; s.links = 0; s.guide = 0
    def open(s, key):
        s.links += 1
        if key in s.keys: s.playing = s.keys[key]
        else: s.guide += 1
    def session(s):
        if s.playing is None: return "state=PlaybackState {state=NONE(0), position=0}\n"
        return ("state=PlaybackState {state=PLAYING(3), position=-1}\n"
                f"  metadata: size=11, description={s.playing.name}, null, null\n")

class Services:
    def __init__(s, dev, lost=False, skip=0, drop=0):
        s.dev = dev; s.calls = []; s.lost = lost; s.skip = skip; s.drop = drop
    async def async_call(s, domain, service, data, blocking=False, return_response=False):
        c = data["command"]; s.calls.append(c)
        if c == player.link_ids_command():
            out = "" if s.lost else "".join(f"{i}\n" for i in s.dev.backups) + "IPTVM_IDS\n"
            return {"media_player.adb": {"adb_response": out}}
        m = re.match(r"t\(\) \{ IFS=. read a b r </proc/uptime; echo \$\(\(a\*100\+1\$\{b%% \*\}-100\)\); \}; s=\$\(t\); am start -a android.intent.action.VIEW -d 'nuvio://livetv/channel/([^']+)' " + re.escape(PKG_ID) + " >/dev/null 2>&1; i=0; while ", c)
        if m:
            check(c.endswith("; echo IPTVM_SESSION") and "sleep 0.25" in c, "link, wait on the device, session, mark: one call")
            if s.skip:
                s.skip -= 1; return {"media_player.adb": {"adb_response": ""}}  # "connection in use": not run
            s.dev.open(unquote(m.group(1)))  # Android's Uri.getPathSegments() decodes
            if s.drop:
                s.drop -= 1; return {"media_player.adb": {"adb_response": ""}}  # ran, answer lost
            return {"media_player.adb": {"adb_response": s.dev.session() + "IPTVM_SESSION\n"}}
        if "dumpsys media_session" in c:
            check(PKG_ID in c and "<link>" in c, "session read removes links")
            return {"media_player.adb": {"adb_response": s.dev.session()}}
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
def tune(channel, dev, lost=False, entity="media_player.adb", skip=0, drop=0):
    hass = types.SimpleNamespace(services=Services(dev, lost, skip, drop))
    run(player.async_tune_via_link(hass, entity, channel, PL, NUVIO))
    return hass.services.calls

# every channel, repeats included
dev = FakeNuvio(CH, playing=CH[1])
for ch in CH:
    player._link_ids.clear()
    tune(ch, dev)
    check(dev.playing is ch, f"tuned {ch.name} #{ch.index}")
check(dev.guide == 0, "no unknown keys")

# several playlists in the backups: the right one is found, then remembered
player._link_ids.clear()
dev = FakeNuvio(CH, backups=(OTHER, ID), playing=CH[0])
calls = tune(CH[1], dev)
check(dev.playing is CH[1] and dev.links == 2 and dev.guide == 1, f"second id worked {calls}")
dev.links = dev.guide = 0
calls = tune(CH[0], dev)
check(dev.playing is CH[0] and dev.links == 1 and dev.guide == 0, "remembered for this playlist")
check(player.link_ids_command() not in calls, f"known id: backups not read again {calls}")

# the playlist was added again in Nuvio (new id, new backup): the kept id fails, backups read
NEW = "11111111-2222-4333-8444-555555555555"
dev = FakeNuvio(CH, playlist_id=NEW, backups=(NEW, ID), playing=CH[0])
dev.links = 0
calls = tune(CH[1], dev)
check(dev.playing is CH[1] and dev.links == 2 and calls.count(player.link_ids_command()) == 1, f"stale id replaced {calls}")
check(player._link_ids["media_player.adb"][player.playlist_fingerprint(PL)] == NEW, "new id kept")

# not in Nuvio's copy (added since its last refresh): every id tried, then a clear error
player._link_ids.clear()
dev = FakeNuvio(CH[:5], backups=(ID, OTHER), playing=CH[0])
try:
    tune(CH[6], dev); check(False, "no error")
except HAErr as err:
    check("didn't play" in str(err) and dev.links == 2 and dev.playing is CH[0], err)

# no backup on the device
player._link_ids.clear()
dev = FakeNuvio(CH, backups=())
try:
    tune(CH[0], dev); check(False, "no error")
except HAErr as err:
    check("no backup" in str(err) and dev.links == 0, err)

# the read failed (no mark): no link sent
dev = FakeNuvio(CH)
try:
    tune(CH[0], dev, lost=True); check(False, "no error")
except HAErr as err:
    check("Lost the ADB connection" in str(err) and dev.links == 0, err)

# a slow cold start: the name shows only after a few reads
class Slow(FakeNuvio):
    def open(s, key): s.pending = s.keys.get(key); s.reads = 0; s.links += 1
    def session(s):
        s.reads += 1
        if s.reads == 6: s.playing = s.pending
        return super().session()
dev = Slow(CH, playing=None)
player._link_ids.clear()
tune(CH[0], dev)
check(dev.playing is CH[0] and dev.links == 1, "waited for a cold start")

# the Android TV integration skipped the link (its connection was in use): sent again
player._link_ids.clear()
dev = FakeNuvio(CH, playing=CH[1])
calls = tune(CH[0], dev, skip=2)
check(dev.playing is CH[0] and dev.links == 1 and sum(c.startswith("t() {") for c in calls) == 3, f"skipped twice, third send {calls}")
check(clock[0] < 1000, "no long wait")
# the link ran but its answer was lost: seen in the session, not sent again
start = clock[0]
dev = FakeNuvio(CH, playing=CH[1])
calls = tune(CH[0], dev, drop=1)
check(dev.playing is CH[0] and sum(c.startswith("t() {") for c in calls) == 1 and clock[0] - start < 5, f"lost answer {calls}")
# every send skipped: the next id is not blamed, a clear error, no 20 s wait per id
player._link_ids.clear(); start = clock[0]
dev = FakeNuvio(CH, playing=CH[1])
try:
    tune(CH[0], dev, skip=99); check(False, "no error")
except HAErr as err:
    check("stayed busy" in str(err) and dev.links == 0 and clock[0] - start < 5, f"{err} {clock[0] - start}")

# --- dispatch: the link opens the app itself (no launch, no delay)
class States:
    def get(s, eid): return types.SimpleNamespace(attributes={"app_id": "com.other"}, state="playing")
dev = FakeNuvio(CH, playing=CH[1])
hass = types.SimpleNamespace(services=Services(dev), states=States())
orig_open = player._ensure_app_open
opened = []
async def no_open(*a, **k): opened.append(a)
player._ensure_app_open = no_open
try:
    run(player.async_play_on_player(hass, "media_player.adb", CH[0], "auto", NUVIO, 6, PL))
finally:
    player._ensure_app_open = orig_open
check(dev.playing is CH[0] and opened == [], "async_play_on_player routes Nuvio by link, no app launch")

print(f"nuvio: {ok} checks passed")
