"""Several TVs at once: groups.py (TV groups, channel on each TV, parallel tuning, next/previous
and last channel together), the voice parsing of "on all the basement TVs" (intent.py) and the
error summary of the actions (services.py). Run: python dev/test_groups.py

groups.py has no Home Assistant imports; the intent.py and services.py helpers are taken out
with ast and run with fakes.
"""
import ast, asyncio, importlib.util, logging, pathlib, re, sys, time, types

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "groups.py").exists() else _here / "custom_components" / "iptv_manager"
spec = importlib.util.spec_from_file_location("iptv", PKG / "__init__.py", submodule_search_locations=[str(PKG)])
sys.modules["iptv"] = importlib.util.module_from_spec(spec)
def load(name):
    s = importlib.util.spec_from_file_location(f"iptv.{name}", PKG / f"{name}.py"); m = importlib.util.module_from_spec(s)
    sys.modules[f"iptv.{name}"] = m; s.loader.exec_module(m); return m
const = load("const"); groups = load("groups"); vt = load("voice_text")

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

# ------------------------------------------------------------------ names and groups
check(groups.fold("Basement TVs!") == "basement tvs", "fold")
check(groups.parse_aliases("Downstairs, basement  screens,downstairs,") == ["Downstairs", "basement screens"], "aliases")
check(groups.parse_aliases(["A", "a", " B "]) == ["A", "B"] and groups.parse_aliases(None) == [], "alias list")
G = groups.TVGroup.from_data("g1", "Basement TVs", {"tvs": ["media_player.pj", "media_player.bar", 5], "aliases": "Downstairs"})
check(G.players == ["media_player.pj", "media_player.bar"] and G.aliases == ["Downstairs"], "from_data")
TVW = {"tv", "tvs", "television"}
check(G.matches("basement tvs") and G.matches("BASEMENT TVS!") and G.matches("g1"), "name, case, id")
check(G.matches("downstairs") and G.matches("the downstairs tvs", TVW | {"the"}), "alias, words dropped")
check(G.matches("basement", TVW), "'basement' = 'Basement TVs' once TV words are dropped")
check(not G.matches("basement") and not G.matches("tvs", TVW) and not G.matches(""), "no partial / empty match")
G2 = groups.TVGroup.from_data("g2", "Everything", {"tvs": ["a", "b"]})
check(groups.find_group([G, G2], "everything") is G2 and groups.find_group([G], "nope") is None, "find_group")
check(groups.find_group([G], None) is None, "nothing wanted")
check(groups.common_playlists([["a", "b"], ["b", "c"]]) == {"b"} and groups.common_playlists([["a"], ["c"]]) == set(), "common")
check(groups.join_names(["A"]) == "A" and groups.join_names(["A", "B", "C"]) == "A, B and C" and groups.join_names([]) == "", "join")

# ------------------------------------------------------------------ fakes
class Ch:
    def __init__(s, name, number): s.name = name; s.number = number
    def __repr__(s): return s.name

class Pool:
    def __init__(s, title, names):
        s.title = title; s.chans = [Ch(n, i + 1) for i, n in enumerate(names)]; s.data = s.chans
    def channel_by_name(s, name): return next((c for c in s.chans if c.name == name), None)
    def best_channel(s, q):
        q = q.casefold().split(":")[-1].strip()
        return next((c for c in s.chans if q in c.name.casefold()), None)

MAIN = Pool("My IPTV", ["US: ESPN", "NY | Buffalo | NBC WGRZ", "US: CNN"])
OTHER = Pool("Other", ["ESPN HD", "WGRZ Buffalo", "US: CNN"])
EMPTY = Pool("Empty", []); EMPTY.data = None

clock = [0.0]
class TV:
    def __init__(s, name, active, playlists=None, delay=0.05, fail=None, step_to=None, last=None):
        s.name = name; s.player = "media_player." + name.lower().replace(" ", "_")
        s.active = active; s.playlists = playlists or [active]; s.delay = delay; s.fail = fail
        s.step_to = step_to; s.last = last; s.played = []
    @property
    def last_channel(s): return s.last
    async def async_play(s, channel, pool=None, method=None, app=None, source="action", context=None, recall=False):
        s.played.append(("start", time.monotonic()))
        await asyncio.sleep(s.delay)
        if s.fail: raise s.fail
        s.played.append((channel.name, pool.title if pool else None, source, recall))
    async def async_step(s, delta, context=None, on_channel=None):
        if s.step_to is None: return None
        if isinstance(s.step_to, Exception): raise s.step_to
        ch = s.active.channel_by_name(s.step_to)
        if on_channel: on_channel(ch)
        await s.async_play(ch, None, source="next_previous")
        return ch
    async def async_play_last(s, source="action", context=None):
        if s.last is None: return None
        await s.async_play(s.last[0], s.last[1], source=source, recall=True)
        return s.last[0]

# ------------------------------------------------------------------ channel_for
espn = MAIN.chans[0]
same = TV("Same", MAIN); other = TV("Other TV", OTHER, [OTHER, MAIN]); bare = TV("Bare", EMPTY)
check(groups.channel_for(same, espn, MAIN) == (espn, MAIN), "same active playlist: same channel")
check(groups.channel_for(other, espn, MAIN)[0].name == "ESPN HD", "other playlist: by name (best match)")
check(groups.channel_for(other, espn, MAIN, explicit=True) == (espn, MAIN), "named playlist the TV has: used as is")
cnn = MAIN.chans[2]
check(groups.channel_for(other, cnn, MAIN)[0] is OTHER.chans[2], "exact name first")
check(groups.channel_for(bare, espn, MAIN) is None, "no loaded playlist")
check(groups.channel_for(TV("X", Pool("P", ["Weather"])), espn, MAIN) is None, "nothing matches")

# ------------------------------------------------------------------ run_together
async def main():
    a, b, c = TV("A", MAIN, delay=0.3), TV("B", MAIN, delay=0.3), TV("C", MAIN, delay=0.3, fail=RuntimeError("ADB lost"))
    def job(tv):
        async def run():
            await tv.async_play(espn, MAIN); return espn
        return run
    t0 = time.monotonic()
    out = await groups.run_together([(tv.name, job(tv)) for tv in (a, b, c)])
    took = time.monotonic() - t0
    check(took < 0.5, f"three 0.3 s tunes at once took {took:.2f} s")
    starts = [tv.played[0][1] for tv in (a, b, c)]
    check(max(starts) - min(starts) < 0.05, "all started together")
    check([o.ok for o in out] == [True, True, False] and out[0].channel is espn, "one failure doesn't stop the rest")
    check(groups.summary(out) == "C: ADB lost", groups.summary(out))

    # next / previous: the lead picks, the others follow at once (not after the lead finished)
    lead = TV("Lead", MAIN, delay=0.3, step_to="US: CNN")
    f1 = TV("F1", MAIN, delay=0.3); f2 = TV("F2", OTHER, delay=0.3)
    t0 = time.monotonic()
    out = await groups.async_step_together(lead, [f1, f2], +1)
    check(time.monotonic() - t0 < 0.5, "followers start with the lead")
    check(all(o.ok for o in out), [o.error for o in out])
    check(f1.played[-1] == ("US: CNN", "My IPTV", "next_previous", False), f1.played)
    check(f2.played[-1][0] == "US: CNN" and f2.played[-1][1] == "Other", "follower on its own playlist")
    nothing = TV("Lead", MAIN, step_to=None); f3 = TV("F3", MAIN)
    out = await groups.async_step_together(nothing, [f3], +1)
    check([o.ok for o in out] == [True, True] and f3.played == [], "lead has no list: nobody moves, nobody hangs")
    blocked = TV("Lead", MAIN, step_to=ValueError("blocked by Kids")); f4 = TV("F4", MAIN)
    out = await asyncio.wait_for(groups.async_step_together(blocked, [f4], +1), 2)
    check(not out[0].ok and out[1].ok and f4.played == [], "lead refused: followers don't hang or move")
    lonely = TV("Lead", MAIN, step_to="US: ESPN"); none_here = TV("Weather TV", Pool("W", ["Weather"]))
    out = await groups.async_step_together(lonely, [none_here], -1)
    check(out[0].ok and not out[1].ok and isinstance(out[1].error, LookupError), "follower without the channel fails alone")

    # last channel: everyone to the lead's last; the app's recall key only where it's that TV's last too
    wgrz = MAIN.chans[1]
    lead = TV("Lead", MAIN, last=(wgrz, MAIN))
    same_last = TV("SameLast", MAIN, last=(wgrz, MAIN)); diff_last = TV("DiffLast", MAIN, last=(cnn, MAIN))
    out = await groups.async_last_together(lead, [same_last, diff_last])
    check(all(o.ok for o in out), "last together")
    check(lead.played[-1] == ("NY | Buffalo | NBC WGRZ", "My IPTV", "action", True), lead.played)
    check(same_last.played[-1][3] is True and diff_last.played[-1][3] is False, "recall only for the same last channel")
    check(diff_last.played[-1][0] == "NY | Buffalo | NBC WGRZ", "but it still goes to the lead's last channel")
    check(await groups.async_last_together(TV("NoLast", MAIN), [same]) is None, "no last channel")
asyncio.run(main())

# ------------------------------------------------------------------ voice: "on all the basement TVs"
src = (PKG / "intent.py").read_text()
wanted = {"_area_tvs", "_many_tvs", "_split_on_many", "_slot_tvs", "_speech_many", "_tv_by_name",
          "_name_words", "_channel_named", "_one_tv"}
funcs = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name in wanted]
assert {f.name for f in funcs} == wanted, {f.name for f in funcs}
class HandleError(Exception):
    pass
AREAS = {"Family Room": "fr", "Basement": "bsmt"}
exact = {"names": set()}
g = {"re": re, "Voice": vt.Voice, "intent": types.SimpleNamespace(IntentHandleError=HandleError),
     "find_group": groups.find_group, "join_names": groups.join_names, "speakable": vt.speakable,
     "ALL_TVS": "all", "HomeAssistant": object,
     "_area_id": lambda hass, name: next((v for k, v in AREAS.items() if k.casefold() == name.casefold()), None),
     "_player_area": lambda hass, player: AREA_OF.get(player),
     "_exact_channel": lambda playlist, text: text.casefold() in exact["names"] or None,
     "_request_words": lambda text, voice: voice.strip_leading(text.split())}
exec("from __future__ import annotations\n" + "\n\n".join(ast.get_source_segment(src, f) for f in funcs), g)

FR, PJ, BAR, ROKU = (TV(n, MAIN) for n in ("Family Room TV", "Basement Projector TV", "Basement Bar TV", "Basement Roku TV"))
for tv in (FR, PJ, BAR, ROKU): tv.is_asleep = False
TVS = [FR, PJ, BAR, ROKU]
AREA_OF = {FR.player: "fr", PJ.player: "bsmt", BAR.player: "bsmt", ROKU.player: "bsmt"}
BG = groups.TVGroup.from_data("g1", "Game Day", {"tvs": [PJ.player, BAR.player], "aliases": "sports TVs"})
en = vt.Voice("en")
split = lambda q, grps=(BG,): g["_split_on_many"](None, en, TVS, list(grps), q)
check(split("ESPN on all the basement TVs") == ("ESPN", [PJ, BAR, ROKU]), "all the basement TVs")
check(split("ESPN on all of the basement TVs") == ("ESPN", [PJ, BAR, ROKU]), "all of the")
check(split("ESPN on the basement TVs") == ("ESPN", [PJ, BAR, ROKU]), "plural = all in the area")
check(split("ESPN in every TV") == ("ESPN", TVS) and split("ESPN on all TVs") == ("ESPN", TVS), "every TV")
check(split("ESPN on both TVs") == ("ESPN", TVS), "both TVs")
check(split("ESPN on game day") == ("ESPN", [PJ, BAR]), "group by name")
check(split("ESPN on the sports TVs") == ("ESPN", [PJ, BAR]), "group by other name, TV words dropped")
check(split("ESPN on the basement TV") == ("ESPN on the basement TV", None), "singular: not several TVs")
check(split("ESPN on the bar TV") == ("ESPN on the bar TV", None), "one TV: left for _split_on_tv")
check(split("ESPN on all the attic TVs") == ("ESPN on all the attic TVs", None), "no such area: not split")
check(split("ESPN") == ("ESPN", None), "nothing named")
check(split("Fox Sports 1 on all basement tvs") == ("Fox Sports 1", [PJ, BAR, ROKU]), "longer channel")
exact["names"] = {"game day on game day"}
check(split("Game Day on Game Day") == ("Game Day on Game Day", None), "a channel named exactly that wins")
exact["names"] = set()
try:
    g["_many_tvs"](None, en, [FR], [], ["all", "the", "basement", "TVs"]); check(False, "no TV in the area")
except HandleError as err:
    check(str(err) == "There's no IPTV TV in the basement", str(err))

slot = lambda **s: g["_slot_tvs"](None, en, TVS, [BG], {k: {"value": v} for k, v in s.items()})
check(slot(tvs="all") == TVS and slot(tvs="all", area="Basement") == [PJ, BAR, ROKU], "tvs slot")
check(slot(tv_group="game day") == [PJ, BAR] and slot(tv_group="the bar TV") == [BAR], "tv_group slot: group or one TV")
check(slot(area="Basement") is None and slot() is None, "plain area: not several")
try:
    slot(tv_group="the attic"); check(False, "unknown name")
except HandleError as err:
    check(str(err) == "There's no TV or TV group called the attic", str(err))

O = groups.Outcome
speech = lambda outs: g["_speech_many"](en, outs, "US: ESPN", "tuned", "tuned_some")
check(speech([O("Bar", 1), O("Projector", 1)]) == "Switching Bar and Projector to US: ESPN", "all tuned")
check(speech([O("Bar", 1), O("Roku", error=LookupError("no US: ESPN in Other"))])
      == "Switching Bar to US: ESPN. Roku didn't change: no US: ESPN in Other", "partly")
try:
    speech([O("Bar", error=RuntimeError("off"))]); check(False, "none tuned")
except HandleError as err:
    check(str(err) == "None of the TVs changed: Bar: off", str(err))

# ------------------------------------------------------------------ actions: error summary
ssrc = (PKG / "services.py").read_text()
fn = next(n for n in ast.parse(ssrc).body if isinstance(n, ast.FunctionDef) and n.name == "_raise_failures")
class SVErr(Exception): pass
class HAErr(Exception): pass
sg = {"ServiceValidationError": SVErr, "HomeAssistantError": HAErr, "join_names": groups.join_names,
      "summary": groups.summary, "_LOGGER": logging.getLogger("t"), "Outcome": O}
exec("from __future__ import annotations\n" + ast.get_source_segment(ssrc, fn), sg)
rf = sg["_raise_failures"]
rf([O("A", 1), O("B", 1)])
own = SVErr("No channel matching 'x'")
try:
    rf([O("A", error=own)]); check(False, "one TV")
except SVErr as err:
    check(err is own, "one TV: its own error unchanged")
try:
    rf([O("A", 1), O("B", error=LookupError("no x"))]); check(False, "partial")
except SVErr as err:
    check(str(err) == "Changed A. Not changed: B: no x", str(err))
try:
    rf([O("A", error=RuntimeError("ADB")), O("B", error=SVErr("blocked"))]); check(False, "all failed")
except HAErr as err:
    check(str(err) == "None of the TVs changed: A: ADB; B: blocked", str(err))

print(f"groups: {ok} checks passed")
