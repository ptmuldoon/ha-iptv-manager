"""The guide's filters On now / Live / Sports (guide_filter.py, and their wiring in
websocket.py and the guide card). Run: python dev/test_guide_filter.py"""
import importlib.util, pathlib, sys, types

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "guide_filter.py").exists() else _here / "custom_components" / "iptv_manager"
pkg = types.ModuleType("iptv"); pkg.__path__ = [str(PKG)]; sys.modules["iptv"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"iptv.{name}", PKG / f"{name}.py")
    m = importlib.util.module_from_spec(spec); sys.modules[f"iptv.{name}"] = m; spec.loader.exec_module(m)
    return m
epg, gf = load("epg"), load("guide_filter")
ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1
TAG = " \u1d38\u1da6\u1d5b\u1d49"

for title, want in [
    ("NHL Hockey : Hawks at Kings", True), ("SportsCenter" + TAG, True), ("Inside the NBA", True), ("LaLiga Football", True),
    ("Hawks vs Kings Hockey LIVE", True), ("MLB Network Special : MLB Now", True), ("WWE Smackdown", True),
    ("Horse Racing : Day At the Races" + TAG, True), ("College GameDay" + TAG, True),
    ("MLB 13 :", False), ("NHL | 07 -", False), (":Golf  09", False), ("US: MLB HARBOR HAWKS", False),
    ("- NO EVENT STREAMING - | US: MLS PPV 18", False), ("S2.E13 \u00b7 Any Sport in a Storm", False),
    ("NFL  | 04 - 1pm Hawks at Kings", False), ("Live in 3 hours: NHL Hawks @ Kings", False),
    ("Upcoming (sportsnet: Primetime Football LIVE)", False), ("Sports News", False),
    ("Kids Baking Championship", False), ("Evening News", False),
]:
    check(gf.is_sports(title) == want, title)
check(gf.is_live_now("Evening News" + TAG) and not gf.is_live_now("Evening News"), "live = the provider's mark")
check(not gf.is_live_now("Upcoming (sportsnet: Primetime Pregame LIVE (21:00) | 09:00 PM)"), "a countdown isn't live")

NOW, H = 1_000_000.0, 3600
class Ch:
    def __init__(s, name): s.name, s.tvg_id = name, name
def guide(**progs): return epg.Guide(programmes=progs, by_id={epg.norm_id(k): k for k in progs})
g = guide(
    news=[(NOW - H, NOW + H, "Evening News" + TAG)],
    film=[(NOW - H, NOW + H, "Old Film"), (NOW + H, NOW + 3 * H, "Another Film")],
    late=[(NOW - H, NOW + H, "Old Film"), (NOW + 5 * H, NOW + 8 * H, "NHL Hockey: Hawks at Kings" + TAG)],
    soon=[(NOW + H, NOW + 3 * H, "NBA Basketball: Bears at Kings")],
    far=[(NOW + 30 * H, NOW + 32 * H, "NHL Hockey: Hawks at Bears" + TAG)],
    past=[(NOW - 3 * H, NOW - H, "NHL Hockey: Hawks at Bears" + TAG)],
    onnow=[(NOW - H, NOW + H, "College Football: Harbor at Springfield" + TAG)],
)
g.programmes["Hockey Channel"] = [(NOW - H, NOW + H, "Hockey Channel")]; g.by_id[epg.norm_id("Hockey Channel")] = "Hockey Channel"
g.programmes["24/7: Hockey"] = [(NOW - H, NOW + H, "Classic Hockey")]; g.by_id[epg.norm_id("24/7: Hockey")] = "24/7: Hockey"
chans = [Ch(n) for n in ("news", "film", "late", "soon", "far", "past", "Hockey Channel", "24/7: Hockey", "onnow", "nothing")]
names = lambda *f, at=NOW: [c.name for c in gf.filter_channels(g, chans, f, at)]
check(names("now") == ["news", "film", "late", "Hockey Channel", "24/7: Hockey", "onnow"], names("now"))
check(names("live") == ["news", "onnow", "late"], names("live"))          # on now first, then the soonest
check(names("sports") == ["onnow", "soon", "late"], names("sports"))      # not its own name, not 24/7
check(names("live", "sports") == ["onnow", "late"], names("live", "sports"))
check(names("now", "live") == ["news", "onnow"] and names("now", "live", "sports") == ["onnow"], "on now narrows")
check(names("live", at=NOW) == names("live", at=NOW), "the same moment: the same list (pages, scrolling)")
check(gf.matching_programmes(g, ["live"]) is gf.matching_programmes(g, ["now", "live"]), "worked out once per guide")
g.merge(guide(extra=[(NOW - H, NOW + H, "Tennis" + TAG)])); chans.append(Ch("extra"))
check("extra" in names("live"), "worked out again when the guide grows")
check("filtered" not in g.as_dict(), "not saved")
rows = [{"programmes": [{"title": "Old Film"}, {"title": "Tennis" + TAG}]}]
gf.mark_matches(rows, ["now"]); check("match" not in rows[0]["programmes"][1], "On now alone marks nothing")
gf.mark_matches(rows, ["live", "sports"]); check([p.get("match") for p in rows[0]["programmes"]] == [None, True], "matches marked")

ws = (PKG / "websocket.py").read_text(); body = ws.split("async def ws_guide(")[1].split("\n@websocket_api")[0]
check(body.index("allowed(c)]") < body.index("guide_search(channels, query)") < body.index("filter_channels,") < body.index("page = channels["), "limits, search, filters, then the page")
check("async_add_executor_job(filter_channels" in body and "if pool.guide is not None else []" in body, "off the event loop; only with the full guide")
search = ws.split("def ws_guide_search(")[1].split("\n# ---")[0]
check("program_test(" in search and "FILTER_NOW" in search, "Find a program follows the filters")
card = (PKG / "frontend" / "iptv-guide-card.js").read_text()
check(all(f'data-f="{f}"' in card for f in gf.FILTERS) and "show_filters" in card and "filter_at" in card, "card buttons")
print(f"test_guide_filter: {ok} checks passed")
