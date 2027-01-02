"""follows.py: which guide programs are a followed team's games, and which airing is set."""
import importlib.util, pathlib, sys, types

_here = pathlib.Path(__file__).resolve().parent.parent
PKG = _here if (_here / "models.py").exists() else _here / "custom_components" / "iptv_manager"
pkg = types.ModuleType("iptvf"); pkg.__path__ = [str(PKG)]; sys.modules["iptvf"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"iptvf.{name}", PKG / f"{name}.py")
    m = importlib.util.module_from_spec(spec); sys.modules[f"iptvf.{name}"] = m; spec.loader.exec_module(m)
    return m
load("epg")
F = load("follows")

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

TAG = "ᴸᶦᵛᵉ"
NOW = 1_800_000_000

# ------------------------------------------------------------------ the team said
check(F.team_words("the Harbor City Hawks games") == ["harbor", "city", "hawks"], "articles and 'games' dropped")
check(F.team_name("the Harbor City Hawks") == "Harbor City Hawks" and F.team_name("Hawks game") == "Hawks", "shown name")
check(F.search_word("Harbor City Hawks") == "hawks" and F.search_word("NHL Kings") == "kings" and F.search_word("the") == "",
      "searched word: the name, not the city or league")

# ------------------------------------------------------------------ is it their game
m = F.team_match
check(m("Harbor City Hawks", "NHL Hockey: Hawks at Kings"), "nickname alone in the title")
check(m("Harbor City Hawks", f"NHL Hockey : Harbor City Hawks at Springfield Kings {TAG}"), "full name")
check(m("Hawks", "NBA Basketball: Kings vs. Hawk"), "singular / plural")
check(not m("Hawks", "Hawks Post Game Show"), "not a game")
check(not m("Hawks", "NHL Hockey: Kings at Bears"), "another team")
check(not m("Hawks", "Hawks Hockey: Kings at Bears"), "the name in the label only isn't a match")
check(m("NHL Kings", "NHL Hockey: Hawks at Kings") and not m("NHL Kings", "MLB Baseball: Hawks at Kings"),
      "a league said must be in the title")
check(not m("Hawks", "NHL Hockey: Hawkshaw at Kings"), "no prefix matches on the name")

# ------------------------------------------------------------------ one game, one airing
check(F.game_key(f"NHL Hockey : Hawks at Kings  {TAG}") == F.game_key("NHL Hockey: Hawks at Kings")
      == F.game_key("Live: NHL Hockey: Hawks at Kings") == "nhl hockey hawks at kings", "the same game whatever the marks")

class Ch:
    def __init__(self, name, number): self.name, self.number = name, number

def prog(title, start, air=None, length=10800):
    p = {"title": title, "start": start, "end": start + length}
    if air: p["air"] = air
    return p

follow = {"id": "f1", "team": "Harbor City Hawks", "kind": "remind", "before": 10, "player": "media_player.living_room",
          "players": ["media_player.living_room"], "target_name": "Living Room TV", "user_id": "u1", "seen": {}}
metro, net = Ch("US: Sports Net Metro", 36130), Ch("Hockey Net", 36140)
G1 = "NHL Hockey: Hawks at Kings"
hits = [
    ("pl1", metro, prog(f"{G1} {TAG}", NOW + 7200, "live")),
    ("pl1", net, prog(G1, NOW + 20000, "replay")),
    ("pl1", net, prog(G1, NOW - 600, "replay")),                  # an old game's replay on now
    ("pl2", metro, prog(f"{G1} {TAG}", NOW + 7200, "live")),      # same airing in the other playlist
    ("pl1", metro, prog("Hawks Post Game", NOW + 18000)),
    ("pl1", net, prog("NHL Hockey: Kings at Bears", NOW + 3600, "live")),
]
got = F.pick_games(follow, hits, NOW)
check(len(got) == 1, f"one game: {got}")
key, e = got[0]
check(key == "nhl hockey hawks at kings" and e["channel"] == "US: Sports Net Metro" and e["playlist_id"] == "pl1"
      and e["start"] == NOW + 7200, "the live airing, first playlist")
check(e["kind"] == "remind" and e["before"] == 10 and e["source"] == "follow" and e["follow_id"] == "f1"
      and e["follow_team"] == "Harbor City Hawks" and e["user_id"] == "u1" and e["number"] == 36130, "entry fields")
check(F.pick_games({**follow, "seen": {key: NOW + 18000}}, hits, NOW) == [], "seen: not again (cancelled games stay cancelled)")

# channels without live marks: the first unmarked airing; replays never
plain = [("pl1", net, prog("NBA Basketball: Hawks vs. Kings", NOW + 9000)), ("pl1", net, prog("NBA Basketball: Hawks vs. Kings", NOW + 30000))]
g = F.pick_games(follow, plain, NOW)
check(len(g) == 1 and g[0][1]["start"] == NOW + 9000, "unmarked: the first airing")
only_replays = [("pl1", net, prog(G1, NOW + 5000, "replay"))]
check(F.pick_games(follow, only_replays, NOW) == [], "replays only: nothing")
check(len(F.pick_games({**follow, "live_only": False}, only_replays, NOW)) == 1, "live_only off: a replay when nothing else")
on_now = [("pl1", metro, prog(f"{G1} {TAG}", NOW - 600, "live")), ("pl1", net, prog(G1, NOW + 9000))]
g = F.pick_games(follow, on_now, NOW)
check(g == [(key, {})], "live game already on: remembered, nothing set (the later unmarked airing isn't used)")
tune = F.pick_games({**follow, "kind": "tune", "players": ["a", "b"], "tv_group": "grp"}, hits, NOW)[0][1]
check(tune["kind"] == "tune" and "before" not in tune and tune["players"] == ["a", "b"] and tune["tv_group"] == "grp", "tune entry")
two = F.pick_games(follow, hits + [("pl1", metro, prog("NHL Hockey: Bears at Hawks", NOW + 90000, "live"))], NOW)
check([x[1]["start"] for x in two] == [NOW + 7200, NOW + 90000], "several games: soonest first")
check(F.prune_seen({"a": NOW - 7200, "b": NOW - 60, "c": NOW + 60}, NOW) == {"b": NOW - 60, "c": NOW + 60}, "old games forgotten")

# ------------------------------------------------------------------ same follow, finding by name
a = {"team": "Harbor City Hawks", "kind": "remind", "user_id": "u1", "player": "p1"}
check(F.same_follow(a, {**a, "team": "the harbor city hawks"}) and not F.same_follow(a, {**a, "user_id": "u2"})
      and not F.same_follow(a, {**a, "kind": "tune"}), "same follow: team + kind + person")
t = {"team": "Hawks", "kind": "tune", "player": "p1", "players": ["p1", "p2"]}
check(F.same_follow(t, {**t, "players": ["p2", "p1"]}) and not F.same_follow(t, {**t, "players": ["p1"]}), "tunes: same TVs")
fl = [{"team": "Harbor City Hawks"}, {"team": "Springfield Kings"}]
check(F.find_follows(fl, "the hawks") == [fl[0]] and F.find_follows(fl, "harbor city") == [fl[0]]
      and F.find_follows(fl, "Springfield Kings") == [fl[1]] and F.find_follows(fl, "bears") == [] and F.find_follows(fl, "the") == [],
      "finding a follow by what's said")

check(F.same_team("Hawks", "the Harbor City Hawks") and not F.same_team("Harbor City Hawks", "Springfield Hawks")
      and not F.same_team("Hawks", "Kings"), "same team: short and long name")
check(F.same_follow({**a, "team": "hawks"}, a), "a follow of the short name is the same follow")
check(F.team_name("harbor city hawks") == "Harbor City Hawks" and F.team_name("the LA Kings") == "LA Kings", "capitalised only when all lower case")
check(not m("Springfield Kings", "NBA G League Basketball: Osceola Magic at Harbor Kings")
      and m("Kings", "NBA G League Basketball: Osceola Magic at Harbor Kings"), "a city said: another city before the name rules it out")
check(m("Springfield Kings", "NBA Basketball: Hawks at Springfield Kings") and m("Springfield Kings", "NBA Basketball: Kings vs. Hawks")
      and m("Springfield Kings", "NBA Basketball: Hawks at Kings") and m("Springfield Kings", "College Basketball: No. 5 Kings vs. Hawks"),
      "the city, nothing, or a joining word before the name: fine")
# ------------------------------------------------------------------ what a follow may set by itself
for team, title, want in [
    ("Harbor City Hawks", f"NHL Hockey : Harbor City Hawks at Springfield Kings {TAG}", True),
    ("Harbor City Hawks", "NHL Hockey: Hawks at Kings", True),
    ("Harbor City Hawks", "NFL Football: Kings at Hawks - Week 16", True),
    ("Harbor City Hawks", "NBA Basketball: Kings at Hawks (Game 5)", True),
    ("Hawks", f"NBA G League Basketball : Springfield Magic at Westport Hawks {TAG}", False),
    ("Westport Hawks", f"NBA G League Basketball : Springfield Magic at Westport Hawks {TAG}", True),
    ("Hawks", "Hockey: Springfield Dukes vs Harbor Jr. Hawks", False),
    ("Harbor Hawks", "Hockey: Springfield Dukes vs Harbor Jr. Hawks", False),
    ("Harbor United", "World Baseball Classic : Final: Venezuela vs. United States", False),
    ("Harbor United", "Premier League: Springfield vs Harbor United", True),
    ("Harbor United", "Premier League: Springfield vs United", True),
    ("Inter Harbor", f"College Basketball : Springfield at Harbor (Ohio) {TAG}", False),
    ("Canada", "2027 IIHF World Junior Championship : Canada U20 vs. Latvia U20", True),
    ("Hawks", "Hockey Highlights : Hawks vs Kings", False),
    ("Hawks", "World Series Film : 1989: Kings vs. Hawks", False),
    ("Hawks", "Game of the Week : 2019: Kings vs. Hawks - Week 16", False),
    ("Hawks", f"Hawks vs. Kings College Football Playoff In-Game Live Gameday {TAG}", False),
    ("Hawks", f"Hawks Hockey {TAG}", False),
    ("Hawks", "Hawks Hockey: Kings at Bears", False),
]:
    check(F.followed_game(team, title) == want, (team, title))
farm = [("pl1", metro, prog("NBA G League Basketball: Magic at Westport Hawks", NOW + 3600, "live"))]
check(F.pick_games({**follow, "team": "Hawks"}, farm, NOW) == [], "a follow never sets another side's game")

print(f"test_follows: {ok} checks passed")
