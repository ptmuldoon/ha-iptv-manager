"""The category page (sidebar panel): custom order and shown/hidden categories.
Run: python dev/test_category_page.py

models.py has no Home Assistant imports. The order is for display only: the tuning code
(player.py, export.py, Playlist.category_order / position_in_group) must never read it.
"""
import importlib.util, pathlib, sys, types

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "models.py").exists() else _here / "custom_components" / "iptv_manager"
pkg = types.ModuleType("iptv"); pkg.__path__ = [str(PKG)]; sys.modules["iptv"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"iptv.{name}", PKG / f"{name}.py")
    mod = importlib.util.module_from_spec(spec); sys.modules[f"iptv.{name}"] = mod; spec.loader.exec_module(mod)
    return mod
models = load("models"); const = load("const"); export = load("export")

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

G = ["USA | Local NBC", "USA | Sports", "USA | News", "24/7 | Movies", "18+ | Late", "CA | General"]

# ---------------------------------------------------------------- ordered_groups
og = models.ordered_groups
check(og(G, None) == G and og(G, {}) == G, "no order = playlist order")
check(og(G, {"USA | Sports": 10}) == ["USA | Sports", "USA | Local NBC", "USA | News", "24/7 | Movies", "18+ | Late", "CA | General"], "one numbered first")
check(og(G, {"USA | News": 20, "USA | Sports": 10, "CA | General": 15})[:3] == ["USA | Sports", "CA | General", "USA | News"], "by number")
check(og(G, {"USA | News": 5, "USA | Sports": 5})[:2] == ["USA | Sports", "USA | News"], "equal numbers keep playlist order")
check(og(G, {"USA | News": 0})[0] == "USA | News", "0 is a number")
bad = {"USA | News": True, "USA | Sports": -1, "CA | General": "3", "24/7 | Movies": 100000, "18+ | Late": 2.5}
check(og(G, bad) == G, "bools, negatives, strings, too big and fractions are blanks")
check(og(G, {"Gone": 1}) == G, "numbers for missing categories are ignored")
check(sorted(og(G, {"CA | General": 1, "USA | News": 3})) == sorted(G), "same categories, nothing lost")
check(const.CONF_GROUP_ORDER == models.GROUP_ORDER_KEY == "group_order", "setting key")

# ---------------------------------------------------------------- category_rows
counts = {g: i + 1 for i, g in enumerate(G)}
settings = {
    "channel_filter": "all",
    "shown_groups": ["USA | Local NBC", "USA | Sports"],
    "known_groups": G[:5],  # CA | General arrived after the last save
    "group_order": {"USA | Sports": 10},
}
visible = models.visible_groups(G, "all", None, False, settings["shown_groups"], settings["known_groups"])
rows = models.category_rows(G, counts, visible, settings)
vis_part = og([g for g in G if g in visible], settings["group_order"])
check([r["name"] for r in rows] == vis_part + ["18+ | Late", "24/7 | Movies", "USA | News"], "visible rows first (page order), hidden last A to Z")
alpha = models.category_rows(["b two", "A one", "c three", "Keep"], {}, ["Keep"], {})
check([r["name"] for r in alpha] == ["Keep", "A one", "b two", "c three"], "hidden blanks A to Z, case ignored")
check([r["shown"] for r in rows] == [True] * len(vis_part) + [False] * (len(G) - len(vis_part)), "no hidden row above a visible one")
hid = models.category_rows(G, counts, visible, {**settings, "group_order": {"USA | News": 1, "USA | Sports": 10}})
check(hid[0]["name"] == "USA | Sports" and hid[-3]["name"] == "USA | News", "a hidden row's number orders it among the hidden ones")
by = {r["name"]: r for r in rows}
check(by["USA | Sports"]["sort"] == 10 and by["USA | News"]["sort"] is None, "sort numbers")
check(by["USA | Sports"]["shown"] and not by["USA | News"]["shown"], "shown flags")
check(by["CA | General"]["new"] and not by["USA | News"]["new"], "new = not in the last checklist")
check(by["CA | General"]["shown"], "a new category follows the preset (all)")
check(by["18+ | Late"]["adult"] and not by["USA | News"]["adult"], "adult flag")
check(by["USA | News"]["index"] == 2 and by["USA | Sports"]["channels"] == 2, "index and count")
rows0 = models.category_rows(G, counts, G, {})
check(all(r["shown"] and not r["new"] and r["sort"] is None for r in rows0), "no settings: all shown, none new")

# ---------------------------------------------------------------- checklist_update
before = {"channel_filter": "us", "hidden_groups": ["x"], "name": "Home", "hide_adult": False}
frozen = dict(before)
after = models.checklist_update(before, G, ["USA | News", "18+ | Late"], {"USA | News": 10, "CA | General": 20})
check(before == frozen, "input not changed")
check(after["shown_groups"] == ["USA | News", "18+ | Late"], "ticked, playlist order")
check(after["known_groups"] == G, "known = every listed category")
check("hidden_groups" not in after and after["name"] == "Home", "old hide list dropped, rest kept")
check(after["channel_filter"] == "us", "preset kept")
check(after["group_order"] == {"USA | News": 10, "CA | General": 20}, "order saved")
check(models.checklist_update({}, G, G, {})["channel_filter"] == "all", "unfiltered playlist gets the all preset")
check("group_order" not in models.checklist_update({"group_order": {"USA | News": 1}}, G, G, {}), "reset order removes it")
check(models.checklist_update({}, G, G, {"USA | News": -4, "USA | Sports": 7})["group_order"] == {"USA | Sports": 7}, "bad numbers dropped")

adult = models.checklist_update({"hide_adult": True}, G, G, {})
check("18+ | Late" not in adult["shown_groups"] and "USA | News" in adult["shown_groups"], "hide adult keeps adult hidden")

# A category missing from the playlist right now keeps its tick and number.
saved = {"shown_groups": ["Gone | Live", "USA | News"], "known_groups": ["Gone | Live"] + G,
         "group_order": {"Gone | Live": 5, "USA | News": 9}}
again = models.checklist_update(saved, G, ["USA | Sports"], {"USA | Sports": 1})
check(again["shown_groups"] == ["USA | Sports", "Gone | Live"], "missing category keeps its tick")
check(again["known_groups"][-1] == "Gone | Live" and len(again["known_groups"]) == len(G) + 1, "and stays known")
check(again["group_order"] == {"Gone | Live": 5, "USA | Sports": 1}, "missing keeps its number; listed blanks cleared")

# Saved checklist -> visible_groups shows exactly the ticked ones.
vis = models.visible_groups(G, after["channel_filter"], None, False, after["shown_groups"], after["known_groups"])
check(vis == ["USA | News", "18+ | Late"], "saved checklist drives what's shown")
check(og(vis, after["group_order"]) == ["USA | News", "18+ | Late"], "and the order applies on top")

# ---------------------------------------------------------------- tuning untouched
C = models.Channel
chs = [C(0, 1, "A", "http://x/1", "USA | Local NBC"), C(1, 2, "B", "http://x/2", "USA | Sports"),
       C(2, 3, "C", "http://x/3", "USA | Sports")]
pl = models.Playlist(chs, ["USA | Sports", "USA | Local NBC"])
check(pl.category_order() == ["USA | Sports", "USA | Local NBC"], "provider order")
check(pl.position_in_group(chs[2]) == 2, "place in group")
check([c.number for c in export.export_order(pl)] == [2, 3, 1], "export in provider order")
for name in ("player.py", "export.py", "groups.py", "app_watch.py"):
    text = (PKG / name).read_text(encoding="utf-8")
    check("group_order" not in text and "ordered_groups" not in text, f"{name} never reads the display order")
coord = (PKG / "coordinator.py").read_text(encoding="utf-8")
check(coord.count("ordered_groups(") == 1, "the coordinator applies the order in one place (_visible)")

# ---------------------------------------------------------------- page file
panel = (PKG / "frontend" / "iptv-manager-panel.js").read_bytes()
check(all(b < 128 for b in panel), "panel JS is ASCII")
check(b'customElements.define("iptv-manager-panel"' in panel, "panel element name")
init = (PKG / "__init__.py").read_text(encoding="utf-8")
check('"name": "iptv-manager-panel"' in init and "require_admin=True" in init, "panel registered, admins only")

# ---------------------------------------------------------------- sidebar switch
import ast, inspect as _inspect
tree = ast.parse(init)
fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_async_show_panel")
fn.decorator_list = []
def run_show(register_sig, registered, in_sidebar):
    calls = []
    fe = types.SimpleNamespace(DATA_PANELS="frontend_panels")
    exec(f"def async_register_built_in_panel({register_sig}): calls.append(('register', kw))", {"calls": calls}, ns := {})
    real = ns["async_register_built_in_panel"]
    def register(*a, **kw):
        calls.append(("register", kw))
    register.__signature__ = _inspect.signature(real)
    fe.async_register_built_in_panel = register
    fe.async_remove_panel = lambda hass, path: calls.append(("remove", path))
    hass = types.SimpleNamespace(data={"iptv_manager_panel_module": "/m.js?v=1", "frontend_panels": {"iptv-manager": 1} if registered else {}})
    g = {"frontend": fe, "inspect": _inspect, "PANEL_PATH": "iptv-manager", "_PANEL_MODULE": "iptv_manager_panel_module", "Any": object, "HomeAssistant": object}
    exec(compile(ast.Module([fn], []), "show", "exec"), g)
    g["_async_show_panel"](hass, in_sidebar)
    return calls
new_sig = "hass, component_name, sidebar_title=None, sidebar_icon=None, sidebar_default_visible=True, frontend_url_path=None, config=None, require_admin=False, *, update=False, config_panel_domain=None, show_in_sidebar=True, **kw"
old_sig = "hass, component_name, sidebar_title=None, sidebar_icon=None, frontend_url_path=None, config=None, require_admin=False, **kw"
c = run_show(new_sig, False, True)
check(c[0][0] == "register" and c[0][1]["show_in_sidebar"] is True and "update" not in c[0][1], "on: registered in the sidebar")
check(c[0][1]["require_admin"] is True and c[0][1]["config"]["_panel_custom"]["module_url"] == "/m.js?v=1", "admins only, module url")
c = run_show(new_sig, True, False)
check(len(c) == 1 and c[0][1]["show_in_sidebar"] is False and c[0][1]["update"] is True, "off: kept, out of the sidebar")
c = run_show(old_sig, True, False)
check(c == [("remove", "iptv-manager")], "older HA, off: page removed")
c = run_show(old_sig, False, False)
check(c == [], "older HA, off, not registered: nothing")
c = run_show(old_sig, True, True)
check([x[0] for x in c] == ["remove", "register"] and "show_in_sidebar" not in c[1][1], "older HA, on again: re-registered")
check("CONF_SHOW_PANEL, True" in init, "the switch defaults to on")
strings = __import__("json").loads((PKG / "strings.json").read_text(encoding="utf-8"))
check(strings["options"]["step"]["init"]["data"]["show_panel"].startswith("Show the IPTV Manager page"), "switch label")
check((PKG / "strings.json").read_bytes() == (PKG / "translations" / "en.json").read_bytes(), "strings.json = en.json")
ws = (PKG / "websocket.py").read_text(encoding="utf-8")

# ---------------------------------------------------------------- favorites page
cf = models.clean_favorites
check(cf(["US: ESPN", "US: CNN", "US: ESPN", "", "  ", None, 5, "US: CNN "]) == ["US: ESPN", "US: CNN", "US: CNN "], "favorites: order kept, repeats/blanks/non-text dropped, names exact")
check(len(cf([f"c{i}" for i in range(900)])) == models.FAVORITES_MAX == 500, "favorites capped")
tvsrc = (PKG / "tv.py").read_text(encoding="utf-8")
check("def set_favorites(" in tvsrc and "clean_favorites(names)" in tvsrc, "TV.set_favorites cleans the list")
check(ws.count("@websocket_api.require_admin") == 9 and "def ws_follow_add" in ws and "def ws_follow_remove" in ws, "page commands admin only, follow/add + follow/remove included (the guide's are for every user)")
_head = ws[: ws.index("async def ws_schedule_list(")].rsplit("@websocket_api.websocket_command", 1)[1]
check('"iptv_manager/schedule/list"' in _head and "require_admin" in _head and "async_register_command(hass, ws_schedule_list)" in ws, "Scheduled tab command: registered, admins only")
check(b'data-tab="sched"' in panel and b"ScheduledView" in panel and b'"iptv_manager/schedule/remove"' in panel, "Scheduled tab cancels with schedule/remove")
for _name in ("ws_guide(", "ws_guide_search("):
    _head = ws[: ws.index("def " + _name if _name != "ws_guide(" else "async def ws_guide(")].rsplit("@websocket_api.websocket_command", 1)[1]
    check("require_admin" not in _head, f"{_name} open to every user")
check("def tv_status(" in ws and "now_playing" in ws and "stream_url" not in ws, "TVs tab status (no stream links)")
check(b'data-tab="tvs"' in panel and b"TVsView" in panel and b'"play_channel"' in panel, "TVs tab uses the play_channel action")
check('"link"' not in ws and ".url" not in ws, "page commands never send stream links")
check(b"FavoritesView" in panel and b'data-tab="favs"' in panel, "favorites tab in the page")

# Guide tab: programmes in the window from the downloaded guide (websocket.guide_rows, taken out with ast)
import ast as _ast, sys as _sys, types as _types
_sys.path.insert(0, str(PKG))
from epg import Guide  # noqa: E402  (no HA imports)
_wtree = _ast.parse(ws)
_fns = [n for n in _wtree.body if isinstance(n, _ast.FunctionDef) and n.name in ("guide_rows", "_channel_row", "user_filter", "_group_list", "guide_search", "program_group_filter")]
_ns = {"Any": object, "logo_link": lambda url: f"/api/iptv_manager/logo/x/{url}" if url else None}
exec(compile(_ast.Module(body=_fns, type_ignores=[]), "ws", "exec"), _ns)
_g = Guide(programmes={"cnn.us": [(100.0, 200.0, "Early"), (200.0, 400.0, "Mid"), (400.0, 900.0, "Late")]},
           by_id={"cnn.us": "cnn.us"})
_ch = [_types.SimpleNamespace(name="US: CNN", number=5, group="News", tvg_id="CNN.us"),
       _types.SimpleNamespace(name="Other", number=6, group="Hidden", tvg_id=None)]
_pool = _types.SimpleNamespace(guide=_g, visible_groups=["News"])
_rows = _ns["guide_rows"](_pool, _ch, 250.0, 450.0)
check([p["title"] for p in _rows[0]["programmes"]] == ["Mid", "Late"] and _rows[0]["guide"], "guide rows: programmes overlapping the window")
check(_rows[1]["programmes"] == [] and not _rows[1]["guide"] and _rows[1]["hidden"], "guide rows: no guide channel, hidden marked")
check(_rows[0]["logo"] is None, "logo: channel without one (logo links: dev/test_logos.py)")
check(_ns["guide_rows"](_types.SimpleNamespace(guide=None), _ch, 0, 1) is None, "guide rows: None without a downloaded guide")
check("GUIDE_FETCH_MAX" in ws and "Semaphore(GUIDE_FETCH_PARALLEL)" in ws, "short guide: capped, few requests at once")
gcard = (PKG / "frontend" / "iptv-guide-card.js").read_bytes()
check(not any(b > 127 for b in gcard), "guide card is ASCII")
check(b'data-tab="guide"' in panel and b"<iptv-guide-view>" in panel and b"class GuideView" not in panel, "guide tab = the shared element")
check(b"class GuideView" in gcard and b'"iptv-guide-card"' in gcard and b"window.customCards" in gcard, "guide card file")
check(gcard.count(b'"play_channel"') == 1 and b'closest(".gplay")' in gcard, "guide plays only from its Play button")
check(b'"iptv_manager/guide/search"' in gcard and "pool.find_programs(query)" in ws, "program search = the voice search")
_init = (PKG / "__init__.py").read_text(encoding="utf-8")
check("GUIDE_CARD_URL" in _init and '"iptv-guide-card.js"' in _init and "add_extra_js_url(hass, f\"{url}?v=" in _init, "guide card served and loaded on every dashboard")
# limits: a user's blocked channels stay out of the guide (fake limits: applies / channel_reason)
class _Lim:
    def __init__(s, users, tvs, blocked): s.users, s.tvs, s.blocked = users, tvs, blocked
    def applies(s, tv, user_id, source): return (not s.tvs or tv.player in s.tvs) and user_id in s.users
    def channel_reason(s, ch): return "blocked" if ch.group in s.blocked else None
_tv = _types.SimpleNamespace(player="media_player.kids")
_lims = [_Lim({"kid"}, set(), {"Adult"}), _Lim({"kid"}, {"media_player.other"}, {"News"})]
_uf = _ns["user_filter"]
_ok = _uf(_lims, _tv, "kid")
check(_ok is not None and not _ok(_types.SimpleNamespace(group="Adult")) and _ok(_types.SimpleNamespace(group="News")), "kid: own limits on this TV only")
check(_uf(_lims, _tv, "parent") is None and _uf(_lims, _tv, None) is None and _uf([], _tv, "kid") is None, "no limit = no filter")
check(ws.count("user_filter(entry.runtime_data.limits") == 4 and "connection.user.id" in ws, "guide, search, details and tune at start filter by the signed-in user")


# TV groups for the guide's TV picker: 2+ TVs that are set up, in the group's order
_G = lambda gid, name, players: _types.SimpleNamespace(group_id=gid, name=name, players=players)
_T = lambda p: _types.SimpleNamespace(player=p)
_gl = _ns["_group_list"]([_G("a", "Loft", ["mp.b", "gone", "mp.a"]), _G("b", "Solo", ["mp.a", "gone"]), _G("c", "Empty", [])],
                         [_T("mp.a"), _T("mp.b")])
check(_gl == [{"id": "a", "name": "Loft", "players": ["mp.b", "mp.a"]}], f"guide TV groups: {_gl}")
check('"tv_groups": _group_list(entry.runtime_data.groups, tvs)' in ws, "guide sends the TV groups")
_card = gcard.decode()
check("body.tv_group = tg.id" in _card and "tv_group:" in _card.split("*/")[0], "card tunes the group; tv_group documented")
check("favorites=tv.favorite_names(pool)" in ws and '"favorites": [],' in ws, "guide sends the TV's favorites (stars)")
check('"remove_favorite" : "add_favorite"' in _card and "show_favorites" in _card.split("*/")[0], "card stars use the favorite services; option documented")
# Find a channel: number first (exact, then starting with it), then names; limits apply
from models import search_channels as _sc  # noqa: E402
_ns["search_channels"] = _sc
_ns["GUIDE_SEARCH_MAX"] = 200
_C = lambda num, name: _types.SimpleNamespace(number=num, name=name, group="G")
_all = [_C(5, "US: ESPN"), _C(50, "US: ESPN 2"), _C(505, "Local 505"), _C(7, "Movies 5"), _C(8, "Blocked ESPN")]
_gs = _ns["guide_search"]
check([c.number for c in _gs(_all, "5")] == [5, 50, 505, 7], f"number search: {[c.number for c in _gs(_all, '5')]}")
check([c.name for c in _gs(_all, "espn")][:2] == ["US: ESPN", "US: ESPN 2"], "name search ranked")
check("Blocked ESPN" not in [c.name for c in _gs(_all, "espn", lambda c: c.number != 8)], "limits apply to the search")
check(_gs(_all, "zzz") == [], "no match")
check("[ALL_GROUPS] + visible" in ws and 'vol.Optional("query")' in ws and "channels = guide_search(channels, query)" in ws, "All channels listed; query searches the category shown (after the limits)")
_body = ws.split("async def ws_guide(")[1].split("\ndef ")[0]
check(_body.index("allowed(c)]") < _body.index("guide_search(channels, query)"), "limits filter before the search")
check("show_channel_search" in _card.split("*/")[0] and "msg.query = this.query" in _card, "card: Find a channel")
# Find a program in the category shown (★ Favorites = the TV's favorites; All channels = every one)
_ns["ALL_GROUPS"], _ns["FAVORITES_GROUP"] = "All channels", "\u2605 Favorites"
_pg = _ns["program_group_filter"]
_a, _b = _types.SimpleNamespace(name="A", group="News"), _types.SimpleNamespace(name="B", group="Sports")
check(_pg(None, []) is None and _pg("All channels", ["A"]) is None, "program search: no category / All channels = every channel")
check(_pg("Sports", [])(_b) and not _pg("Sports", [])(_a), "program search: one category")
check(_pg("\u2605 Favorites", ["A"])(_a) and not _pg("\u2605 Favorites", ["A"])(_b), "program search: favorites")
check('vol.Optional("group"): str,' in ws.split('"iptv_manager/guide/search"')[1][:300] and "in_group(ch)" in ws, "guide/search takes the category")
check("def find_programs(self, text: str, ahead" in open(PKG / "coordinator.py").read(), "voice search (find_programs) unchanged")
check("until - 3600" in ws and '"first": first' in ws and '"last": last' in ws, "guide sends the window bounds (Jump to list)")
check('"limit_end": limit_end' in ws and 'vol.Optional("end")' in ws, "guide takes an end and sends where the timeline ends")

# guide_window: the arithmetic, run for real
_wg = {"GUIDE_BACK": 3 * 3600, "GUIDE_AHEAD": 30 * 3600, "GUIDE_SPAN_MAX": 33 * 3600}
_wsrc = [n for n in ast.parse(ws).body if isinstance(n, ast.FunctionDef) and n.name == "guide_window"]
check(len(_wsrc) == 1, "guide_window is a plain function")
exec("from __future__ import annotations\n" + ast.get_source_segment(ws, _wsrc[0]), _wg)
gw = _wg["guide_window"]
N = 1_800_000_000 + 600  # 10 minutes past a half hour
H = N - N % 1800
check(gw(N, None, None, 3, None) == (H, H + 3 * 3600, N - 3 * 3600, N + 27 * 3600, N + 30 * 3600), "no start: this half hour, 3 h")
check(gw(N, N + 40 * 3600, None, 3, None)[0] == (N + 27 * 3600) - (N + 27 * 3600) % 1800, "window start capped at the last one")
s1, e1, *_ = gw(N, H - 2 * 3600, H + 9 * 3600, 3, None)
check((s1, e1) == (H - 2 * 3600, H + 9 * 3600), "end: any stretch (2 h back to 9 h ahead)")
s2, e2, f2, l2, le2 = gw(N, H - 9 * 3600, H + 40 * 3600, 3, N + 20 * 3600)
check(l2 == N + 19 * 3600 and le2 == N + 22 * 3600 and e2 == le2, "end capped where the guide's data runs out (+ the last window)")
check(s2 == (N - 3 * 3600) - (N - 3 * 3600) % 1800 and s2 % 1800 == 0, "start no earlier than 3 h back, on the half hour")
s3, e3, *_ = gw(N, H + 50 * 3600, H + 60 * 3600, 3, None)
check(e3 - s3 >= 1800 and e3 == N + 30 * 3600, "past the end: still a half hour at the end")
s4, e4, *_ = gw(N, H + 3600, H, 3, None)
check(e4 == s4 + 1800, "end before start: a half hour")
print(f"test_category_page: {ok} checks passed")
