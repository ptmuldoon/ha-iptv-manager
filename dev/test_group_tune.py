"""Checks for tuning apps that number channels inside each group (iMPlayer), Home Assistant
stubbed out. Run: python dev/test_group_tune.py

A fake iMPlayer answers the D-pad keys and the screen command the way the real one did on an
onn 4K Pro (2026-12-09): the Live TV screen, LEFT = category list, RIGHT = that category's
channels, OK = play, a typed number = that place in the group being shown. Nothing talks to a
real device.
"""
import asyncio, importlib.util, pathlib, sys, types
_here = pathlib.Path(__file__).resolve().parents[1]
PKG = str(_here if (_here / "player.py").exists() else _here / "custom_components" / "iptv_manager")
# --- fake homeassistant ---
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
player.SCREEN_SETTLE = player.NUMBER_SETTLE = player.READ_RETRY_WAIT = 0

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

IMP = "com.myiptvonline.implayer"
IMPLAYER = discovery.KNOWN_APPS[IMP]
check(IMPLAYER.numbers == discovery.NUMBERS_GROUP, "iMPlayer numbers per group")
check(discovery.KNOWN_APPS["com.tvlok.app"].numbers == discovery.NUMBERS_PLAYLIST, "TvLok numbers by playlist")

# --- the playlist: numbers sorted, groups interleaved (as an Xtream panel's streams are)
def ch(i, name, group):
    return models.Channel(index=i, number=1000 + i, name=name, url=f"http://x/live/u/p/{i}.ts", group=group)
CH = [ch(0, "Relax : Night Lights", "24/7 | Relaxation"), ch(1, "Relax : Frozen Calm", "24/7 | Relaxation"),
      ch(2, "US: ESPN FHD", "USA | Sports"), ch(3, "US: ESPN 2 FHD", "USA | Sports"),
      ch(4, "US: FOX Sports 1 FHD", "USA | Sports"), ch(5, "US: ESPN", "USA | Sports"),
      ch(6, "LoFi - City Hideout", "24/7 | Relaxation"), ch(7, "US: ESPN", "USA | Sports"),
      ch(8, "US: CNN", "USA | News"), ch(9, "Fight Night", "Fight Club")]
# provider order differs from playlist order, names an empty category, and repeats none
CATS = ["EN | 4K UHD", "Fight Club", "24/7 | Relaxation", "Empty", "USA | Sports", "USA | News"]
PL = models.Playlist(CH, CATS)

# --- models
check(models.category_names([{"category_name": "A"}, {"category_name": ""}, "junk", {"category_name": "B"}]) == ["A", "Ungrouped", "B"], "category_names")
check(PL.category_order() == ["Fight Club", "24/7 | Relaxation", "USA | Sports", "USA | News"], PL.category_order())
check(models.Playlist(CH).category_order() == ["24/7 | Relaxation", "USA | Sports", "USA | News", "Fight Club"], "M3U: playlist order")
check(models.Playlist(CH, ["USA | News"]).category_order()[0] == "USA | News", "unnamed groups follow")
check(PL.position_in_group(CH[6]) == 3 and PL.position_in_group(CH[7]) == 5 and PL.position_in_group(CH[8]) == 1, "positions")
check(PL.position_in_group(ch(99, "Gone", "USA | Sports")) is None, "unknown channel")
check(player.nearest_place(["a", "b", "a", "a"], "a", 3) == 3 and player.nearest_place(["a", "b", "a"], "a", 1) == 1, "nearest")
check(player.nearest_place(["a"], "z", 1) is None, "nearest: missing")

# --- screen command and parsing
cmd = player.screen_command(IMP)
check(cmd.startswith("echo IPTVM_SCREEN; uiautomator dump ") and f"grep -E '{IMP}:id/(" in cmd and cmd.endswith("rm -f /data/local/tmp/iptv_manager_screen.xml"), cmd)
try:
    player.screen_command("bad;rm"); check(False, "unsafe package accepted")
except ValueError:
    check(True, "")

def node(rid, text="", selected=False, focused=False, pkg=IMP):
    t = text.replace("&", "&amp;").replace("🌴", "&#127796;")
    return (f'<node index="0" text="{t}" resource-id="{pkg}:id/{rid}" class="android.widget.TextView" '
            f'package="{pkg}" focusable="true" focused="{str(focused).lower()}" selected="{str(selected).lower()}" '
            f'bounds="[0,0][10,10]" /')
# real line shape from the device: emoji as a character entity, & escaped
s = player.parse_screen("\n".join([node("groupName", "24/7 | Relaxation 🌴")]))
check(s == player.AppScreen("guide", "24/7 | Relaxation 🌴"), s)
s = player.parse_screen("\n".join([node("title", "No Information"), node("groupName", "USA | Sports"),
    node("title", "US: ESPN", selected=True), node("title", "US: ESPN News")]))
check(s == player.AppScreen("guide", "USA | Sports", "US: ESPN"), s)
s = player.parse_screen("\n".join([node("titleTextView", "Playlists"), node("name", "Fight Club"),
    node("groupRowLayout", focused=True), node("name", "NFL & NCAAF", selected=True), node("name", "US: ESPN FHD")]))
check(s == player.AppScreen("groups", "NFL & NCAAF"), s)
s = player.parse_screen("\n".join([node("titleTextView", "USA | Sports"), node("channelRowLayout", focused=True),
    node("name", "US: ESPN FHD", selected=True), node("name", "US: ESPN 2 FHD")]))
check(s == player.AppScreen("channels", "USA | Sports", "US: ESPN FHD"), s)
check(player.parse_screen("") == player.AppScreen("other"), "nothing on screen")
check(player.parse_screen("MYCHECK\nrandom") == player.AppScreen("other"), "noise")

# --- a fake iMPlayer
class FakeIMPlayer:
    """Categories as the app lists them (`cats`), channels per category in playlist order."""
    def __init__(s, cats=None, view="guide", group="24/7 | Relaxation", playing=0, right_on_playing=False):
        s.cats = cats or ["★ Favorites", "Fight Club", "24/7 | Relaxation", "USA | Sports", "USA | News"]
        s.by_cat = {c: [x for x in CH if x.group == c] for c in s.cats}
        s.view, s.list_group, s.playing = view, group, CH[playing]
        s.cat_i = s.ch_i = 0
        s.right_on_playing = right_on_playing
        s.keys, s.reads, s.adb, s.typed, s.drop, s.most = [], 0, True, "", 0, 0
    def key(s, k):
        s.keys.append(k)
        if s.view == "other":
            if k == 4: s.view = "guide"
        elif s.view == "guide":
            if k == 21: s.view = "groups"; s.cat_i = s.cats.index(s.list_group)
            elif 7 <= k <= 16: s.typed += str(k - 7)  # tuned when typing stops
        elif s.view == "groups":
            if k == 20: s.cat_i = min(s.cat_i + 1, len(s.cats) - 1)
            elif k == 19: s.cat_i = max(s.cat_i - 1, 0)
            elif k == 4: s.view = "guide"
            elif k == 22:
                s.view = "channels"; chans = s.by_cat[s.cats[s.cat_i]]
                s.ch_i = chans.index(s.playing) if s.right_on_playing and s.playing in chans else 0
            elif 7 <= k <= 16: pass  # typing does nothing in the lists (seen on the device)
        elif s.view == "channels":
            chans = s.by_cat[s.cats[s.cat_i]]
            if k == 20: s.ch_i = min(s.ch_i + 1, len(chans) - 1)
            elif k == 19: s.ch_i = max(s.ch_i - 1, 0)
            elif k == 21: s.view = "groups"
            elif k == 23: s.playing = chans[s.ch_i]; s.list_group = s.cats[s.cat_i]; s.view = "guide"
    def commit(s):
        n, s.typed = int(s.typed or 0), ""; chans = s.by_cat[s.list_group]
        if 1 <= n <= len(chans): s.playing = chans[n - 1]
    def screen(s):
        s.reads += 1
        if s.view == "guide":  # header: the playing channel; rows: the list being shown
            rows = [node("title", x.name, selected=x is s.playing) for x in s.by_cat[s.list_group]]
            return "\n".join([node("title", "No Information"), node("groupName", s.playing.group)] + rows)
        if s.view == "groups":
            lines = [node("titleTextView", "Playlists")]
            for i, c in enumerate(s.cats):
                if i == s.cat_i: lines.append(node("groupRowLayout", focused=True))
                lines.append(node("name", c, selected=i == s.cat_i))
            return "\n".join(lines + [node("name", x.name) for x in s.by_cat[s.cats[s.cat_i]]])
        if s.view == "channels":
            c = s.cats[s.cat_i]; lines = [node("titleTextView", c)]
            for i, x in enumerate(s.by_cat[c]):
                if i == s.ch_i: lines.append(node("channelRowLayout", focused=True))
                lines.append(node("name", x.name, selected=i == s.ch_i))
            return "\n".join(lines)
        return ""

class Services:
    def __init__(s, dev): s.dev = dev; s.calls = []; s.scripts = []
    async def async_call(s, domain, service, data, blocking=False, return_response=False):
        s.calls.append((domain, service, data.get("command") or data))
        if domain == "androidtv" and service == "adb_command":
            c = data["command"]
            if not s.dev.adb: raise RuntimeError("adb gone")
            if c.startswith("input keyevent KEYCODE_"):  # the playlist-number typing
                return None
            s.scripts.append(c)
            if s.dev.drop:  # the integration logs the ADB error and answers nothing
                s.dev.drop -= 1
                return {data["entity_id"]: {"adb_response": None}} if return_response else None
            out = []
            for part in c.split("; "):  # keys, pauses, marks, then maybe the screen dump
                if part.startswith("input keyevent --duration "):
                    continue  # a hold: RecallServices passed it to the device already
                if part.startswith("input keyevent "):
                    keys = part.split()[2:]; s.dev.most = max(s.dev.most, len(keys))
                    for k in keys: s.dev.key(int(k))
                    s.dev.commit()
                elif part.startswith("echo "):
                    out.append(part[5:])
                elif part.startswith("uiautomator dump"):
                    out.append(s.dev.screen()); break
            return {data["entity_id"]: {"adb_response": "\n".join(out)}} if return_response else None
            if "hdmi_control" in c:
                return {data["entity_id"]: {"adb_response": ""}}
        return None
class States:
    def __init__(s, app): s.app = app
    def get(s, eid): return types.SimpleNamespace(state="playing", attributes={"app_id": s.app})
class Hass:
    def __init__(s, dev, app=IMP): s.services = Services(dev); s.states = States(app)

def tune(dev, channel, playlist=PL):
    hass = Hass(dev)
    asyncio.run(player.async_tune_in_group(hass, "media_player.adb", channel, playlist, IMPLAYER))
    return hass

def fails(dev, channel, text, playlist=PL):
    try:
        tune(dev, channel, playlist)
    except HAErr as err:
        check(text in str(err), str(err)); return
    check(False, f"no error for {channel.name}")

check(player.key_script([], 1) == "" and player.key_script([[4], []], 2) == "input keyevent 4; sleep 2; ", "key_script")
check(player.moves(2) == [20, 20] and player.moves(-1) == [19] and player.moves(0) == [], "moves")
# same group on the Live TV screen: the place in the group, then a check of what plays
dev = FakeIMPlayer(group="24/7 | Relaxation", playing=0)
tune(dev, CH[6])
check(dev.playing is CH[6] and dev.keys == [10] and dev.reads == 2, (dev.keys, dev.reads))
# a two-digit place types both digits
many = [ch(i, f"Relax {i}", "24/7 | Relaxation") for i in range(12)]
dev = FakeIMPlayer(); dev.by_cat["24/7 | Relaxation"] = many; dev.playing = many[0]
tune(dev, many[11], models.Playlist(many, CATS))
check(dev.playing is many[11] and dev.keys == [8, 9], dev.keys)

# another group: LEFT, down to the category, RIGHT, down to the channel, OK
dev = FakeIMPlayer(group="24/7 | Relaxation", playing=0)
hass = tune(dev, CH[4])
check(dev.playing is CH[4] and dev.view == "guide" and dev.list_group == "USA | Sports", dev.playing)
check(dev.keys == [21, 20, 22, 20, 20, 23], dev.keys)
# three ADB calls: read, the route + read, OK; two screen dumps
sc = hass.services.scripts
check(len(sc) == 3 and sum("uiautomator" in c for c in sc) == 2, sc)
check(sc[1].startswith("input keyevent 21; sleep 0.5; input keyevent 20; sleep 0.5; input keyevent 22; sleep 0.5; input keyevent 20 20; sleep 0; echo IPTVM_SCREEN; uiautomator dump"), sc[1])
check(sc[2] == "input keyevent 23", sc[2])
# then a same-group tune types the number
tune(dev, CH[2]); check(dev.playing is CH[2] and dev.keys[-1] == 8, dev.keys)
# upwards, and to the first channel of a category (no DOWN in the list)
dev = FakeIMPlayer(group="USA | News", playing=8)
tune(dev, CH[9]); check(dev.playing is CH[9] and dev.keys == [21, 19, 19, 19, 22, 23], dev.keys)
# duplicate names: the second "US: ESPN" (place 5) is reached, not the first (place 4)
dev = FakeIMPlayer(group="24/7 | Relaxation", playing=0)
tune(dev, CH[7]); check(dev.playing is CH[7], dev.playing)
dev = FakeIMPlayer(group="24/7 | Relaxation", playing=0)
tune(dev, CH[5]); check(dev.playing is CH[5], dev.playing)
# the app hides a category: the first move overshoots and is corrected from the screen
dev = FakeIMPlayer(cats=["Fight Club", "USA | Sports", "USA | News"], group="Fight Club", playing=9)
tune(dev, CH[4]); check(dev.playing is CH[4], dev.playing)
check(dev.keys == [21, 20, 20, 22, 20, 20, 21, 19, 22, 20, 20, 23], dev.keys)
# RIGHT lands on the playing channel when it's in that category: moves from there
dev = FakeIMPlayer(group="USA | News", playing=8, right_on_playing=True)
dev.list_group = "USA | News"; dev.playing = CH[4]  # playing ESPN... list shows News
tune(dev, CH[3]); check(dev.playing is CH[3], dev.playing)
check(dev.keys[0] == 9 and dev.keys[1] == 21 and dev.keys[-1] == 23, dev.keys)  # number, then categories
# starting in the category list or a channel list
dev = FakeIMPlayer(view="groups"); dev.cat_i = 1
tune(dev, CH[8]); check(dev.playing is CH[8] and dev.keys[0] == 20, dev.keys)
dev = FakeIMPlayer(view="channels"); dev.cat_i = dev.cats.index("USA | Sports"); dev.ch_i = 3
tune(dev, CH[2]); check(dev.playing is CH[2] and dev.keys[0] == 19, dev.keys)
dev = FakeIMPlayer(view="channels"); dev.cat_i = dev.cats.index("Fight Club")
tune(dev, CH[1]); check(dev.playing is CH[1] and dev.keys[0] == 21, dev.keys)
# a dialog or menu on top: BACK once
dev = FakeIMPlayer(view="other", group="USA | Sports", playing=2)
tune(dev, CH[4]); check(dev.playing is CH[4] and dev.keys == [4, 10], dev.keys)

# errors: nothing changed on screen it can't read, other playlist, no ADB, channel gone
class Stuck(FakeIMPlayer):
    def key(s, k): s.keys.append(k)
fails(Stuck(view="other"), CH[4], "isn't showing Live TV")
dev = FakeIMPlayer(cats=["Other provider", "Fight Club"], group="Other provider")
dev.by_cat["Other provider"] = []; dev.view = "groups"; dev.cat_i = 0
fails(dev, CH[8], "is iMPlayer using the same playlist?")
dev = FakeIMPlayer(); dev.adb = False
fails(dev, CH[4], "Couldn't read iMPlayer's screen")
fails(FakeIMPlayer(), ch(99, "Gone", "USA | Sports"), "isn't in the playlist")
dev = FakeIMPlayer(); dev.by_cat["USA | Sports"] = [CH[3]]  # app's list lacks the channel
fails(dev, CH[4], "highlights a channel" if False else "Couldn't reach")
check(dev.keys[-1] != 23, "no OK when the channel wasn't reached")

# key_calls: long routes cut into ADB calls of at most KEYS_PER_CALL keys
check(player.key_calls([[21], [20] * 3, [22]], 4) == [[[21], [20, 20, 20]], [[22]]], player.key_calls([[21], [20] * 3, [22]], 4))
check(player.key_calls([[20] * 5], 2) == [[[20, 20]], [[20, 20]], [[20]]], "split one long group")
check(player.key_calls([], 5) == [] and player.key_calls([[], [4]], 5) == [[[4]]], "empty groups")

# a far channel (the 24/7: Game of Thrones case, 2026-12-09: 212 categories away, place 388
# of 2000, about 600 keys in one call timed out the ADB read): cut into calls, still tuned
far_cats = [f"Cat {i}" for i in range(260)]
far = [ch(i, f"Show {i}", "Cat 250") for i in range(450)] + [ch(450, "ESPN", "Cat 10")]
far += [ch(1000 + i, f"Filler {i}", c) for i, c in enumerate(far_cats)]  # no empty categories
far_pl = models.Playlist(far, far_cats)
dev = FakeIMPlayer(cats=far_cats, group="Cat 10"); dev.by_cat = {c: [x for x in far if x.group == c] for c in far_cats}; dev.playing = far[450]
hass = tune(dev, far[399], far_pl)
check(dev.playing is far[399], dev.playing)
check(dev.most <= player.KEYS_PER_CALL, f"{dev.most} keys in one call")
dumps = [c for c in hass.services.scripts if "uiautomator" in c]
check(all(c.count("input keyevent") == 0 or sum(len(x.split()) - 2 for x in c.split("; ") if x.startswith("input keyevent")) <= player.KEYS_WITH_DUMP for c in dumps), "dumps carry few keys")
check(all("echo IPTVM_KEYS" in c for c in hass.services.scripts if "uiautomator" not in c and c != "input keyevent 23"), "keys-only calls are marked")

# a dropped ADB read is retried (after asking the integration to reconnect), not taken as "other"
dev = FakeIMPlayer(group="24/7 | Relaxation", playing=0); dev.drop = 1
hass = tune(dev, CH[4])
check(dev.playing is CH[4], dev.playing)
check(any(c[:2] == ("homeassistant", "update_entity") for c in hass.services.calls), "reconnect asked")
dev = FakeIMPlayer(); dev.drop = 99
fails(dev, CH[4], "Couldn't read iMPlayer's screen")
dev = FakeIMPlayer(cats=far_cats, group="Cat 10"); dev.by_cat = {c: [x for x in far if x.group == c] for c in far_cats}; dev.playing = far[450]
class DropKeys(Services):
    async def async_call(s, domain, service, data, blocking=False, return_response=False):
        c = data.get("command", "") if isinstance(data, dict) else ""
        if "IPTVM_KEYS" in c: return {data["entity_id"]: {"adb_response": None}}
        return await super().async_call(domain, service, data, blocking, return_response)
hass = Hass(dev); hass.services = DropKeys(dev)
try:
    asyncio.run(player.async_tune_in_group(hass, "media_player.adb", far[399], far_pl, IMPLAYER)); check(False, "no error")
except HAErr as err:
    check("Lost the ADB connection" in str(err), str(err))

# --- async_play_on_player: iMPlayer goes through the groups, TvLok types the number
dev = FakeIMPlayer(group="24/7 | Relaxation", playing=0)
hass = Hass(dev)
asyncio.run(player.async_play_on_player(hass, "media_player.adb", CH[4], "auto", IMPLAYER, 0, PL))
check(dev.playing is CH[4], "routed to the group tune")
hass = Hass(FakeIMPlayer(), app="com.tvlok.app")
asyncio.run(player.async_play_on_player(hass, "media_player.adb", CH[4], "auto", discovery.KNOWN_APPS["com.tvlok.app"], 0, PL))
check(hass.services.calls[-1][2] == "input keyevent KEYCODE_1 KEYCODE_0 KEYCODE_0 KEYCODE_4", hass.services.calls)
hass = Hass(FakeIMPlayer())  # no playlist given: the old number typing
asyncio.run(player.async_play_on_player(hass, "media_player.adb", CH[4], "auto", IMPLAYER, 0))
check(hass.services.calls[-1][2].startswith("input keyevent KEYCODE_1"), hass.services.calls)

# --- "last channel" with iMPlayer's recent channels (hold RIGHT, full screen only)
check(IMPLAYER.recall_key == 22, "iMPlayer recall key: RIGHT")
check(discovery.KNOWN_APPS["ar.tvplayer.tv"].recall_key is None, "TiviMate has none")
def box(rid, bounds):
    return f'<node index="0" text="" resource-id="{IMP}:id/{rid}" class="android.widget.FrameLayout" package="{IMP}" focused="false" selected="false" bounds="{bounds}" /'
check(player.screen_command(IMP).count("playerView") == 1, "dump keeps the player view")
s = player.parse_screen("\n".join([node("groupName", "USA | Local NBC"), node("title", "WNBX", selected=True), box("playerView", "[0,0][1920,1080]")]))
check(s == player.AppScreen("guide", "USA | Local NBC", "WNBX", True), s)
s = player.parse_screen("\n".join([node("groupName", "USA | Local NBC"), box("playerView", "[10,10][610,370]")]))
check(s.view == "guide" and not s.full_screen, s)
check(player.parse_screen(node("groupName", "X")).full_screen is False, "no player view: not full screen")
# the list as dumped on the device (2026-12-12)
s = player.parse_screen("\n".join([node("titleTextView", "Last Viewed Channels"), node("channelRowLayout", focused=True),
    node("name", "US | Springfield | NBC WNBX", selected=True), node("channelRowLayout"), node("name", "US: ESPN")]))
check(s == player.AppScreen("channels", "Last Viewed Channels", "US | Springfield | NBC WNBX"), s)

class RecallIMPlayer(FakeIMPlayer):
    """Plays full screen (or with the guide showing). Holding RIGHT full screen the way a
    remote does switches to the previous channel; ADB's `input keyevent --duration` hold opens
    "Last Viewed Channels" instead: the previous channel (highlighted), the one playing, then
    older ones, 7 rows on screen; UP/DOWN move, OK plays, BACK closes (iMPlayer, 2026-12-12)."""
    def __init__(s, full=True, history=(), **kw):
        super().__init__(**kw); s.full = full; s.history = list(history); s.holds = []; s.ri = 0
    def recent(s):
        return ([s.history[0], s.playing] + s.history[1:])[:7]
    def _played(s, before):
        if s.playing is not before:
            s.history = [before] + [x for x in s.history if x is not before and x is not s.playing]
    def key(s, k):
        if s.view == "recent":
            s.keys.append(k); rows = s.recent()
            if k == 20: s.ri = min(s.ri + 1, len(rows) - 1)
            elif k == 19: s.ri = max(s.ri - 1, 0)
            elif k == 23: before = s.playing; s.playing = rows[s.ri]; s.list_group = s.playing.group; s.view = "guide"; s._played(before)
            elif k == 4: s.view = "guide"
            return
        before = s.playing; super().key(k); s._played(before)
    def commit(s):
        before = s.playing; super().commit(); s._played(before)
    def hold(s, k, remote):
        s.holds.append((k, remote))
        if k == 22 and s.view == "guide" and s.full and s.history:
            if remote:
                before = s.playing; s.playing = s.history[0]; s.list_group = s.playing.group; s._played(before)
            else:
                s.view = "recent"; s.ri = 0
    def screen(s):
        if s.view == "recent":
            s.reads += 1; lines = [node("titleTextView", "Last Viewed Channels")]
            for i, x in enumerate(s.recent()):
                if i == s.ri: lines.append(node("channelRowLayout", focused=True))
                lines.append(node("name", x.name, selected=i == s.ri))
            return "\n".join(lines)
        out = super().screen()
        if s.view == "guide":
            out += "\n" + box("playerView", "[0,0][1920,1080]" if s.full else "[10,10][610,370]")
        return out
class RecallServices(Services):
    """`uinput`: whether the box has Android's uinput tool."""
    def __init__(s, dev, uinput=True): super().__init__(dev); s.uinput = uinput
    async def async_call(s, domain, service, data, blocking=False, return_response=False):
        c = data.get("command", "") if isinstance(data, dict) else ""
        if "uinput -" in c:
            s.calls.append((domain, service, c))
            if not s.uinput: return {data["entity_id"]: {"adb_response": ""}}
            s.dev.hold(22 if '"data":[106]' in c else 0, True)
            return {data["entity_id"]: {"adb_response": player.HELD_MARK}}
        if c.startswith("input keyevent --duration "):
            s.calls.append((domain, service, c)); first, _, rest = c.partition("; ")
            s.dev.hold(int(first.split()[-1]), False)
            if "uiautomator" not in rest: return None
            s.calls.pop()  # counted once, by the call below
            return await super().async_call(domain, service, {**data, "command": c}, blocking, return_response)
        if c.startswith("dumpsys media_session"):
            s.calls.append((domain, service, c))
            out = f"state=PlaybackState {{state=PLAYING(3), position=0}}\n metadata: size=2, description={s.dev.playing.name}, null, null"
            return {data["entity_id"]: {"adb_response": out}}
        return await super().async_call(domain, service, data, blocking, return_response)
player.RECALL_POLL = 0; player.RECALL_WAIT = 0
def recall_tune(dev, channel, recall=True, uinput=True):
    hass = Hass(dev); hass.services = RecallServices(dev, uinput)
    asyncio.run(player.async_tune_in_group(hass, "media_player.adb", channel, PL, IMPLAYER, recall))
    return hass
REMOTE, ADB = (22, True), (22, False)
# the hold command: a virtual keyboard holding KEY_RIGHT (106), then removed
hc = player.hold_command(22)
check("| uinput - >/dev/null 2>&1 && echo IPTVM_HELD" in hc and '"data":[106]' in hc and '"events":[1,106,1,0,0,0]' in hc and '"events":[1,106,0,0,0,0]' in hc, hc)
check(f'"duration":{player.RECALL_HOLD_MS}' in hc and player.RECALL_HOLD_MS >= 1000, "held over a second")
check(player.session_command(IMP).startswith("dumpsys media_session | grep -A 30 'package=" + IMP), "session_command in player")
# the recent list as parsed: its rows in order (rows don't affect equality)
s = player.parse_screen("\n".join([node("titleTextView", "Last Viewed Channels"), node("channelRowLayout", focused=True),
    node("name", "A", selected=True), node("name", "B"), node("name", "C")]))
check(s.rows == ("A", "B", "C") and s == player.AppScreen("channels", "Last Viewed Channels", "A"), s)

# "last channel": full screen, previous = the one asked for: held like a remote, done
dev = RecallIMPlayer(group="USA | News", playing=8, history=[CH[4], CH[9]])
hass = recall_tune(dev, CH[4])
check(dev.playing is CH[4] and dev.holds == [REMOTE] and dev.keys == [] and dev.view == "guide", (dev.playing, dev.holds, dev.keys))
check(any("dumpsys media_session" in c[2] for c in hass.services.calls), "checked in the media session")
recall_tune(dev, CH[8])
check(dev.playing is CH[8] and dev.holds == [REMOTE, REMOTE] and dev.keys == [], (dev.playing, dev.keys))
# its previous channel is another one: it switches there; the one asked for is in the recent list
dev = RecallIMPlayer(group="USA | News", playing=8, history=[CH[9], CH[4]])
recall_tune(dev, CH[4])
check(dev.playing is CH[4] and dev.holds == [REMOTE, ADB] and 21 not in dev.keys and dev.keys[-1] == 23, (dev.playing, dev.holds, dev.keys))
# no uinput tool: ADB's hold opens the recent list; the right one highlighted: OK
dev = RecallIMPlayer(group="USA | News", playing=8, history=[CH[4], CH[9]])
recall_tune(dev, CH[4], uinput=False)
check(dev.playing is CH[4] and dev.holds == [ADB] and dev.keys == [23], (dev.playing, dev.holds, dev.keys))
# no history yet: nothing opens, the usual route
dev = RecallIMPlayer(group="USA | News", playing=8)
recall_tune(dev, CH[4])
check(dev.playing is CH[4] and dev.holds == [REMOTE, ADB] and dev.keys[0] == 21, (dev.holds, dev.keys))

# any tune: a channel in the recent list is picked there (no category scrolling)
dev = RecallIMPlayer(group="USA | News", playing=8, history=[CH[9], CH[0], CH[4]])
hass = recall_tune(dev, CH[4], recall=False)
check(dev.playing is CH[4] and dev.holds == [ADB] and dev.keys == [20, 20, 20, 23], (dev.playing, dev.holds, dev.keys))
sc = [c[2] for c in hass.services.calls]
check(any(c.startswith(f"input keyevent --duration {player.RECALL_HOLD_MS} 22; sleep {player.RECALL_SETTLE}; ") and "uiautomator dump" in c for c in sc), sc)
check("input keyevent 20 20 20; sleep 0.5; input keyevent 23; sleep 0" in sc, sc)
check(sum("uiautomator" in c for c in sc) == 2 and len(sc) == 3 and not any("media_session" in c for c in sc), f"three ADB calls: read, hold + read, keys {sc}")
# its previous channel: no moves
dev = RecallIMPlayer(group="USA | News", playing=8, history=[CH[9], CH[4]])
recall_tune(dev, CH[9], recall=False)
check(dev.playing is CH[9] and dev.keys == [23], dev.keys)
# not in the recent list: BACK closes it, then the categories
dev = RecallIMPlayer(group="USA | News", playing=8, history=[CH[9], CH[0]])
recall_tune(dev, CH[4], recall=False)
check(dev.playing is CH[4] and dev.holds == [ADB] and dev.keys[0] == 4 and dev.keys[1] == 21 and dev.keys[-1] == 23, (dev.playing, dev.keys))
# a name the playlist repeats ("US: ESPN" twice): never from the list
dev = RecallIMPlayer(group="USA | News", playing=8, history=[CH[7], CH[5]])
recall_tune(dev, CH[5], recall=False)
check(dev.playing is CH[5] and dev.holds == [], (dev.holds, dev.keys))
# the category on screen: the number, no list
dev = RecallIMPlayer(group="USA | Sports", playing=2, history=[CH[4]])
recall_tune(dev, CH[4], recall=False)
check(dev.playing is CH[4] and dev.holds == [] and dev.keys == [10], (dev.holds, dev.keys))
# the guide is showing (not full screen): no hold, the usual route
dev = RecallIMPlayer(full=False, group="USA | News", playing=8, history=[CH[4]])
recall_tune(dev, CH[4])
check(dev.playing is CH[4] and dev.holds == [] and dev.keys[-1] == 23 and dev.keys[0] == 21, (dev.holds, dev.keys))
# in a list (not the Live TV screen): no hold
dev = RecallIMPlayer(view="groups", history=[CH[4]]); dev.cat_i = 1
recall_tune(dev, CH[4])
check(dev.playing is CH[4] and dev.holds == [], dev.holds)
# iMPlayer back from standby with its recent list open: BACK, then the categories (not LEFT forever)
dev = RecallIMPlayer(group="USA | News", playing=8, history=[CH[9], CH[0]]); dev.view = "recent"
recall_tune(dev, CH[4], recall=False)
check(dev.playing is CH[4] and dev.keys[0] == 4 and dev.keys[1] == 21 and dev.keys[-1] == 23, (dev.playing, dev.keys))
# ... even when the channel asked for is highlighted there (the usual route; it's checked)
dev = RecallIMPlayer(group="USA | News", playing=8, history=[CH[4]]); dev.view = "recent"
recall_tune(dev, CH[4], recall=False)
check(dev.playing is CH[4] and dev.keys[0] == 4, dev.keys)
# its Favorites list (not a playlist category): closed the same way
class FavIMPlayer(FakeIMPlayer):
    def key(s, k):
        if s.view == "favs":
            s.keys.append(k)
            if k == 4: s.view = "guide"
            return
        super().key(k)
    def screen(s):
        if s.view == "favs":
            s.reads += 1
            return "\n".join([node("titleTextView", "Favorites"), node("channelRowLayout", focused=True), node("name", "US: CNN", selected=True)])
        return super().screen()
dev = FavIMPlayer(group="USA | News", playing=8); dev.view = "favs"
tune(dev, CH[4])
check(dev.playing is CH[4] and dev.keys[:2] == [4, 21] and dev.keys[-1] == 23, dev.keys)
# async_play_on_player passes recall on
dev = RecallIMPlayer(group="USA | News", playing=8, history=[CH[4]]); hass = Hass(dev); hass.services = RecallServices(dev)
asyncio.run(player.async_play_on_player(hass, "media_player.adb", CH[4], "auto", IMPLAYER, 0, PL, recall=True))
check(dev.playing is CH[4] and dev.holds == [REMOTE] and dev.keys == [], "async_play_on_player recall")

# --- TiviMate: per-group numbers, screen unreadable: the group list is walked by counting
TIVI = discovery.KNOWN_APPS["ar.tvplayer.tv"]
check(TIVI.numbers == discovery.NUMBERS_GROUP_BLIND and TIVI.rows_above == 2, "TiviMate: blind groups")
class FakeTiviMate:
    """Full-screen play; LEFT = channel list, LEFT again = group list (Favorites, All channels,
    the groups; wraps); MOVE_HOME = its top; RIGHT = the group's channels; digits = that place;
    OK = play it (only after the digits' wait, as the real one)."""
    def __init__(s, playlist):
        s.rows = ["Favorites", "All channels"] + playlist.category_order()
        s.by = {g: [c for c in playlist.channels if c.group == g] for g in playlist.category_order()}
        s.view = "play"; s.row = 0; s.group = None; s.digits = ""; s.playing = None; s.waited = 0.0
        s.calls = []; s.previous = None
    def key(s, k):
        if s.view == "play" and k == 22 and s.previous is not None:  # RIGHT: its previous channel
            s.playing, s.previous = s.previous, s.playing
        elif s.view == "play" and k == 21: s.view = "channels_overlay"
        elif s.view == "channels_overlay" and k == 21: s.view = "groups"; s.row = 0
        elif s.view == "groups" and k == 122: s.row = 0
        elif s.view == "groups" and k in (19, 20): s.row = (s.row + (1 if k == 20 else -1)) % len(s.rows)
        elif s.view == "groups" and k == 22:
            s.view = "list"; s.group = s.rows[s.row]; s.waited = 0.0; s.digits = ""
        elif s.view == "list" and 7 <= k <= 16:
            if s.waited >= 2.5 or s.digits: s.digits += str(k - 7)  # typed before the list loaded: lost
            s.typed = True
        elif s.view == "list" and k == 23 and s.digits and s.waited >= 3.5:
            s.previous = s.playing; s.playing = s.by[s.group][int(s.digits) - 1]; s.view = "play"
class TiviServices:
    def __init__(s, dev): s.dev = dev; s.calls = []
    async def async_call(s, domain, service, data, blocking=False, return_response=False):
        c = data["command"]; s.calls.append(c)
        pause = sum(float(p.split()[1]) for p in c.split("; ") if p.startswith("sleep "))
        check(pause + 0.03 * c.count(" ") < 8, f"call under the ADB timeout: {c[:60]}")
        for part in c.split("; "):
            if part.startswith("sleep "):
                s.dev.waited += float(part.split()[1]); continue
            assert part.startswith("input keyevent "), c
            keys = part.split()[2:]
            check(len(keys) <= player.KEYS_PER_CALL, "keys per call")
            s.dev.typed = False
            for k in keys: s.dev.key(int(k))
            if s.dev.typed: s.dev.waited = 0.0  # OK waits from the last digit
real_sleep = player.asyncio.sleep
def tivi_tune(channel, playlist, dev=None, recall=False):
    dev = dev or FakeTiviMate(playlist); hass = types.SimpleNamespace(services=TiviServices(dev))
    async def sleep(t): dev.waited += t
    player.asyncio.sleep = sleep
    try:
        asyncio.run(player.async_tune_blind(hass, "media_player.adb", channel, playlist, TIVI, recall))
    finally:
        player.asyncio.sleep = real_sleep
    return dev, hass
for c in CH:
    dev, hass = tivi_tune(c, PL)
    check(dev.playing is c and dev.view == "play", f"TiviMate tuned {c.name}: {dev.playing}")
check(hass.services.calls[0].startswith("input keyevent 21; sleep 0.7; input keyevent 21; sleep 1.0; input keyevent 122"), hass.services.calls)
check(hass.services.calls[-1] == "input keyevent 23" and len(hass.services.calls) == 3, hass.services.calls)
# the 3rd group (USA | Sports, place 4 = CH[5]): 2 + 2 rows down, then 4
dev, hass = tivi_tune(CH[5], PL)
check(hass.services.calls[0].endswith("input keyevent 20 20 20 20") and hass.services.calls[1] == "input keyevent 22; sleep 2.5; input keyevent 11", hass.services.calls)
check(player.blind_route(CH[5], PL, TIVI)[1][1] == 3.5, "OK waits for the digits")
# first group: only the rows above
r = player.blind_route(CH[9], PL, TIVI)
check(r[0][0].endswith("input keyevent 20 20") and r[-2][0].endswith("input keyevent 8") and r[-1] == ("input keyevent 23", 0), r)
# "last channel": one RIGHT (TiviMate's own previous channel), nothing else
check(TIVI.recall_tap_key == 22 and IMPLAYER.recall_tap_key is None, "TiviMate taps RIGHT")
dev, _ = tivi_tune(CH[4], PL); dev, _ = tivi_tune(CH[8], PL, dev)
dev, hass = tivi_tune(CH[4], PL, dev, recall=True)
check(dev.playing is CH[4] and hass.services.calls == ["input keyevent 22"], (dev.playing, hass.services.calls))
dev, hass = tivi_tune(CH[8], PL, dev, recall=True)
check(dev.playing is CH[8] and hass.services.calls == ["input keyevent 22"], "and back")
dev, hass = tivi_tune(CH[2], PL, dev)  # an ordinary tune still walks the groups
check(dev.playing is CH[2] and len(hass.services.calls) == 3, hass.services.calls)
# far away: 400 groups, 1234th channel in its group: split DOWN calls, 4 digits
far = [models.Channel(index=i, number=i + 1, name=f"G{i} ch", url="u", group=f"G{i}") for i in range(400)]
far += [models.Channel(index=400 + i, number=401 + i, name=f"Big {i}", url="u", group="G399") for i in range(1300)]
far_pl = models.Playlist(far, [f"G{i}" for i in range(400)])
dev, hass = tivi_tune(far[400 + 1232], far_pl)
check(dev.playing is far[1632] and dev.playing.name == "Big 1232", f"far: {dev.playing}")
check(sum(c.count(" 20") for c in hass.services.calls) == 401 and len(hass.services.calls) == 5, "401 DOWNs in 3 calls")
try:
    player.blind_route(models.Channel(index=999, number=1, name="Gone", url="u", group="Nope"), PL, TIVI); check(False, "no error")
except HAErr as err:
    check("isn't in the playlist" in str(err), str(err))
# the fake is strict: digits sent before the list loads, or OK too soon, tune nothing
for name, short in (("BLIND_GROUP_WAIT", 1.0), ("BLIND_DIGITS_WAIT", 1.0)):
    keep = getattr(player, name); setattr(player, name, short)
    try:
        dev, _ = tivi_tune(CH[5], PL)
    finally:
        setattr(player, name, keep)
    check(dev.playing is None, f"{name} too short is caught")
# async_play_on_player routes TiviMate to it (and with no playlist, falls back to typing)
dev = FakeTiviMate(PL); hass = Hass(FakeIMPlayer(), app="ar.tvplayer.tv"); hass.services = TiviServices(dev)
async def no_sleep(t): dev.waited += t
player.asyncio.sleep = no_sleep
try:
    asyncio.run(player.async_play_on_player(hass, "media_player.adb", CH[7], "auto", TIVI, 0, PL))
finally:
    player.asyncio.sleep = real_sleep
check(dev.playing is CH[7], "async_play_on_player: TiviMate walked the groups")

# --- Nobuffr: per-group numbers in the player, group sidebar read on screen
NOB = discovery.KNOWN_APPS["com.nobuffr.app"]
check(NOB.numbers == discovery.NUMBERS_GROUP_SIDEBAR, "Nobuffr: sidebar groups")
def ui(text="", desc="", focused=False):
    t = text.replace("&", "&amp;").replace("🌴", "&#127796;")
    return (f'<node index="0" text="{t}" resource-id="" class="android.view.View" package="com.nobuffr.app" '
            f'content-desc="{desc}" focused="{str(focused).lower()}" bounds="[0,0][1,1]"')
class FakeNobuffr:
    """As seen 2026-12-11/12: player --BACK--> guide of the current channel's group, its row
    highlighted --LEFT--> sidebar ("All Channels", then the groups; focused row = the group)
    --OK--> that group's guide, highlighted on row 001, or on the current channel's row in
    its own group; UP/DOWN move (no wrap); OK plays the highlighted channel and records it
    as current (the one before becomes previous); OK on the current one goes full screen.
    Digits in the player play that place in the group but aren't recorded. RIGHT in the
    player swaps current and previous."""
    def __init__(s, playlist, playing, updating=0, hidden=()):
        s.rows = ["All Channels"] + [g for g in playlist.category_order() if g not in hidden]
        s.by = {g: [c for c in playlist.channels if c.group == g] for g in playlist.category_order()}
        s.view = "player"; s.playing = s.current = playing; s.previous = None
        s.guide_group = playing.group if playing else None; s.focus = 0
        s.row = s.rows.index(playing.group) if playing else 1
        s.updating = updating; s.digits = ""; s.streams = 0; s.digit_tunes = 0
    def open_guide(s, g):
        s.view = "guide"; s.guide_group = g
        s.focus = s.by[g].index(s.current) if s.current in s.by[g] else 0
    def key(s, k):
        if s.view == "player":
            if k == 4: s.open_guide(s.current.group)
            elif 7 <= k <= 16: s.digits += str(k - 7)
            elif k == 22 and s.previous is not None:  # RIGHT: its previous channel
                s.current, s.previous = s.previous, s.current; s.playing = s.current; s.streams += 1
        elif s.view == "guide":
            if k == 21: s.view = "sidebar"; s.row = s.rows.index(s.guide_group) if s.guide_group in s.rows else 0
            elif k == 4: s.view = "sidebar"
            elif k in (19, 20): s.focus = max(0, min(len(s.by[s.guide_group]) - 1, s.focus + (1 if k == 20 else -1)))
            elif k == 23:
                pick = s.by[s.guide_group][s.focus]
                if pick is s.current and s.playing is s.current: s.view = "player"
                else: s.previous, s.current = s.current, pick; s.playing = pick; s.streams += 1
        elif s.view == "sidebar" and s.row is None:  # opened cold: the list has focus, no row
            if k == 22: s.view = "guide"
        elif s.view == "menu":  # main menu, left of the groups
            if k == 22: s.view = "sidebar"
        elif s.view == "sidebar":
            if k == 21: s.view = "menu"
            elif k in (19, 20): s.row = max(0, min(len(s.rows) - 1, s.row + (1 if k == 20 else -1)))
            elif k == 23 and s.rows[s.row] in s.by: s.open_guide(s.rows[s.row])
    def commit(s):
        if s.digits:  # plays, but Nobuffr doesn't record it
            s.playing = s.by[s.playing.group][int(s.digits) - 1]; s.streams += 1; s.digits = ""; s.digit_tunes += 1
    def screen(s):
        if s.updating:
            s.updating -= 1; return ""  # uiautomator timed out: nothing after the mark
        if s.view == "menu":
            return "\n".join([ui(desc="sidebar"), ui(s.rows[1])] + [ui(focused=True), ui("Settings")])
        if s.view == "player":
            return "\n".join([ui(desc="player", focused=True), ui(desc="Video player"), ui(desc="app-usable")])
        guide = [ui("My IPTV"), ui(s.guide_group), ui(desc="tvGuide", focused=s.view == "guide")]
        guide += [ui(desc=f"{c.name}, channel {i + 1:03d}") for i, c in enumerate(s.by[s.guide_group][:7])]
        if s.view == "guide":
            return "\n".join(guide)
        side = [ui(desc="sidebar")]
        for i, r in enumerate(s.rows):
            if i == s.row: side.append(ui(focused=True))
            side.append(ui(r))
        return "\n".join(side + [ui(desc="Live TV")] + guide[2:])
class NobServices:
    def __init__(s, dev): s.dev = dev; s.calls = []
    async def async_call(s, domain, service, data, blocking=False, return_response=False):
        c = data["command"]; s.calls.append(c)
        keys, mark, rest = c.partition("echo IPTVM_SCREEN; ")
        for part in keys.split("; "):
            if part.startswith("input keyevent "):
                for k in part.split()[2:]: s.dev.key(int(k))
            else:
                assert part == "" or part.startswith("sleep "), c
        s.dev.commit()
        if not mark: return None
        assert rest.startswith("timeout 7 uiautomator dump"), c
        return {data["entity_id"]: {"adb_response": "IPTVM_SCREEN\n" + s.dev.screen()}}
def nob_tune(channel, playlist, playing, recall=False, dev=None, **kw):
    dev = dev or FakeNobuffr(playlist, playing, **kw); hass = types.SimpleNamespace(services=NobServices(dev))
    asyncio.run(player.async_tune_via_sidebar(hass, "media_player.adb", channel, playlist, NOB, recall))
    return dev, hass
player.SIDEBAR_SETTLE = player.SIDEBAR_STEP_WAIT = 0
# parsing
nodes = player.parse_ui("IPTVM_SCREEN\n" + "\n".join([ui(desc="sidebar"), ui("Fight Club"), ui(focused=True), ui("24/7 | Relaxation 🌴"), ui("USA | Sports")]))
check(player.sidebar_screen(nodes, set(PL.category_order())) == player.AppScreen("groups", "24/7 | Relaxation 🌴"), "sidebar focus (emoji unescaped)")
check(player.sidebar_screen(player.parse_ui(ui(desc="player", focused=True)), set()).view == "player", "player")
check(player.sidebar_screen(player.parse_ui(ui("USA | News") + "\n" + ui(desc="tvGuide", focused=True)), {"USA | News"}) == player.AppScreen("guide", "USA | News"), "guide")
check(player.sidebar_screen([], set()).view == "other", "nothing read")
# every channel, from every starting channel
for start in CH:
    for c in CH:
        dev, hass = nob_tune(c, PL, start)
        check(dev.playing is c and dev.view == "player", f"Nobuffr {start.name} -> {c.name}: {dev.playing}")
# the usual route: 3 screen reads (sidebar, after the move, player); the guide's OK plays the
# group's current/first channel on the way, then the typed place
dev, hass = nob_tune(CH[8], PL, CH[2])
reads = [c for c in hass.services.calls if "echo IPTVM_SCREEN" in c]
check(len(reads) == 3 and dev.digit_tunes == 1 and dev.playing is CH[8], hass.services.calls)
check(len(hass.services.calls) == 4 and "echo IPTVM_SCREEN" in hass.services.calls[0] and hass.services.calls[0].startswith("input keyevent 4; sleep"), f"keys ride with the reads: {hass.services.calls}")
dev, hass = nob_tune(CH[5], PL, CH[2])  # same group: no move
check(len([c for c in hass.services.calls if "echo IPTVM_SCREEN" in c]) == 2, hass.services.calls)
# starting from the guide or the sidebar instead of the player
for view in ("guide", "sidebar"):
    dev = FakeNobuffr(PL, CH[2]); dev.open_guide(CH[2].group); dev.view = view; dev.row = dev.rows.index(CH[2].group)
    hass = types.SimpleNamespace(services=NobServices(dev))
    asyncio.run(player.async_tune_via_sidebar(hass, "media_player.adb", CH[8], PL, NOB))
    check(dev.playing is CH[8], f"from the {view}: {dev.playing}")
# opened cold: the sidebar has focus but no row; RIGHT (into the guide), then the usual route
dev = FakeNobuffr(PL, CH[2]); dev.view = "sidebar"; dev.row = None
dev, hass = nob_tune(CH[8], PL, None, dev=dev)
check(dev.playing is CH[8] and dev.view == "player", f"cold start: {dev.playing}")
check(any("input keyevent 22;" in c for c in hass.services.calls), hass.services.calls)
# a fresh start opens on the group list: BACK does nothing, LEFT reaches the main menu
dev = FakeNobuffr(PL, CH[2]); dev.view = "sidebar"
dev, hass = nob_tune(CH[8], PL, None, dev=dev)
check(dev.playing is CH[8] and dev.view == "player", f"fresh start: {dev.playing}")
# groups hidden in the app: counted wrong at first, corrected from the screen
dev, hass = nob_tune(CH[8], PL, CH[9], hidden=("24/7 | Relaxation",))
check(dev.playing is CH[8], f"hidden group corrected: {dev.playing}")
# an update in progress: unreadable a couple of times, then fine
dev, hass = nob_tune(CH[8], PL, CH[2], updating=2)
check(dev.playing is CH[8], "read retried")
try:
    nob_tune(CH[8], PL, CH[2], updating=99); check(False, "no error")
except HAErr as err:
    check("updating its data" in str(err), str(err))
# "last channel": one RIGHT, nothing else (no screen read, no other key)
check(NOB.recall_tap_key == 22, "Nobuffr taps RIGHT")
for view in ("player", "guide"):
    dev = FakeNobuffr(PL, CH[2]); nob_tune(CH[8], PL, None, dev=dev)
    if view == "guide": dev.open_guide(dev.current.group)
    dev, hass = nob_tune(CH[2], PL, None, recall=True, dev=dev)
    check(hass.services.calls == ["input keyevent 22"], f"{view}: {hass.services.calls}")
# without recall, RIGHT is never pressed
dev, hass = nob_tune(CH[2], PL, CH[8])
check(not any(c.split()[-1:] == ["22"] for c in hass.services.calls), hass.services.calls)
# async_play_on_player routes Nobuffr to it
dev = FakeNobuffr(PL, CH[0]); hass = Hass(FakeIMPlayer(), app="com.nobuffr.app"); hass.services = NobServices(dev)
asyncio.run(player.async_play_on_player(hass, "media_player.adb", CH[7], "auto", NOB, 0, PL))
check(dev.playing is CH[7], "async_play_on_player: Nobuffr via the sidebar")
asyncio.run(player.async_play_on_player(hass, "media_player.adb", CH[0], "auto", NOB, 0, PL, True))
check(hass.services.calls[-1] == "input keyevent 22", f"async_play_on_player recall: {hass.services.calls[-2:]}")

print(f"group tune: {ok} checks passed")
