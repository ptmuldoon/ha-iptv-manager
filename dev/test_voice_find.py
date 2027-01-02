"""Questions about the guide by voice (intent.py IPTVFindProgram, IPTVWhatsOn): a game asked
about is a game, not a show about the team; and a question never asks "which TV".
Run: python dev/test_voice_find.py

The handlers are taken out of intent.py (ast) and run with voice_text.py, epg.py and
follows.py, on fake TVs and playlists.
"""
import ast, asyncio, importlib.util, pathlib, re, sys, textwrap, time, types

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "intent.py").exists() else _here / "custom_components" / "iptv_manager"
pkg = types.ModuleType("iptv"); pkg.__path__ = [str(PKG)]; sys.modules["iptv"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"iptv.{name}", PKG / f"{name}.py")
    m = importlib.util.module_from_spec(spec); sys.modules[f"iptv.{name}"] = m; spec.loader.exec_module(m)
    return m
vt, epg, fo = load("voice_text"), load("epg"), load("follows")
ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

# ------------------------------------------------------------------ what counts as the game
G, L = fo.GAME, fo.LISTING
LIVE = " \u1d38\u1da6\u1d5b\u1d49"
for asked, title, want in [
    ("Hawks", "NHL Hockey : Harbor City Hawks at Springfield Kings" + LIVE, G),
    ("Harbor City Hawks", "NHL: Hawks at Kingsᴸᶦᵛᵉ", G),
    ("Hawks Kings", "NHL Hockey: Harbor City Hawks at Springfield Kings", G),
    ("hawks and kings", "NHL Hockey: Harbor City Hawks at Springfield Kings", G),
    ("Hawks", "Hawks Hockey" + LIVE, G),
    ("college football", "College Football: Harbor State vs. Springfield", G),
    ("NHL", "NHL Hockey: Harbor City Hawks at Springfield Kings", G),
    ("Kings", "Kings: On This Day : January 1: Harbor City Hawks at Springfield Kings", 0),
    ("Hawks", "Kings: On This Day : January 1: Harbor City Hawks at Springfield Kings", 0),
    ("Hawks", "World Series Film : 1989: Kings vs. Hawks", 0),
    ("Hawks", "Hawks Access Blue", 0),
    ("Hawks", "Hawks Face-Off Live" + LIVE, 0),
    ("Hawks", "US: HARBOR CITY HAWKS", 0),
    ("Hawks", "NHL Hockey: Bears at Springfield Kings", 0),
    ("Hawks", "NFL | 06 - 1pm Hawks at Cowboys", L),
    ("Hawks", "Harbor Hawks vs LA Kings @ Jan 1 7:30 PM :NBA  03", L),
    ("football", "News at Noon", 0),
    ("Hawks", "Flo 202: 2025 Springfield Dukes vs Harbor Jr. Hawks - 23/10 15:30", 0),
    ("Hawks", "NBA G League Basketball : Springfield Magic at Westport Hawks" + LIVE, 0),
    ("G League", "NBA G League Basketball : Springfield Magic at Westport Hawks" + LIVE, G),
    ("Harbor United", "Springfield & Hove vs Harbor United" + LIVE, G),
    ("Harbor United", "World Baseball Classic : Final: Venezuela vs. United States", 0),
    ("Harbor United", "Leeds United vs Everton FC" + LIVE, 0),
]:
    check(fo.asked_game(asked, title) == want, (asked, title, fo.asked_game(asked, title)))
check(fo.named_show("squid game", "Squid Game") and fo.named_show("the simpsons", "The Simpsons : Bart's Comet"), "shows by name")
check(not fo.named_show("hawks", "Hawks : On This Day: Kings at Hawks") and not fo.named_show("hawks game", "Hawks: Weekly"), "not the team's shows")

# ------------------------------------------------------------------ the handlers
class HandleError(Exception): pass
class Resp:
    speech = None; response_type = None
    def async_set_speech(s, t): s.speech = t
NOW = time.time()
AREAS = {"media_player.den": "den", "media_player.loft1": "loft", "media_player.loft2": "loft"}
DEVICES = {"speaker_den": "den", "speaker_loft": "loft", "speaker_hall": "hall"}
g = {
    "re": re, "time": time, "Voice": vt.Voice, "speakable": vt.speakable, "loose_name": epg.loose_name, "AIR_LIVE": "live", "AIR_REPLAY": "replay",
    "intent": types.SimpleNamespace(IntentHandleError=HandleError, IntentResponseType=types.SimpleNamespace(QUERY_ANSWER="answer")),
    "dt_util": types.SimpleNamespace(utcnow=lambda: types.SimpleNamespace(timestamp=lambda: NOW)),
    "_when": lambda voice, ts: ("8:00 PM", None), "IT_MEMORY": "it", "IT_FOR": 600,
    "dr": types.SimpleNamespace(async_get=lambda h: types.SimpleNamespace(async_get=lambda d: types.SimpleNamespace(area_id=DEVICES[d]) if d in DEVICES else None)),
    "ar": types.SimpleNamespace(async_get=lambda h: types.SimpleNamespace(async_get_area=lambda a: types.SimpleNamespace(name=a))),
    "_area_id": lambda h, n: n if n in ("den", "loft", "hall") else None,
    "_player_area": lambda h, p: AREAS[p], "_tv_of_device": lambda h, tvs, d: None,
    "_hub_tvs": lambda h, v: TVS, "_spoken_loop": lambda words, voice: (words, False),
    "_loop_channel": lambda p, text: None,
    "_find": lambda p, q, v: next((c for c in p.channels if q.casefold() in c.name.casefold()), None),
}
g.update({k: getattr(fo, k) for k in ("GAME", "LISTING", "asked_game", "named_show", "search_word", "team_name")})
src = (PKG / "intent.py").read_text(); tree = ast.parse(src)
want = {"_pick_tv", "_one_tv", "_area_tvs", "_ask_tvs", "_playlists_of", "_asked_playlists", "_split_on_playlist", "_tv_playlist",
        "_clean_playlist_name", "_name_words", "_tv_by_name", "_said_tv", "_request_words", "_said_game", "_find_games", "_find_named", "_air", "_air_title", "_replay_now", "_remember"}
funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in want]
assert {f.name for f in funcs} == want, want - {f.name for f in funcs}
code = "from __future__ import annotations\n" + "\n\n".join(ast.get_source_segment(src, f) for f in funcs)
for cls, name in (("FindProgramIntent", "find"), ("WhatsOnIntent", "whats_on")):
    node = next(f for c in tree.body if getattr(c, "name", None) == cls for f in c.body if getattr(f, "name", None) == "_async_handle")
    code += "\n\n" + textwrap.dedent("    " + ast.get_source_segment(src, node)).replace("def _async_handle", f"def {name}")
g["norm_name"] = epg.norm_name
exec(code, g)
g["_channel_named"] = lambda *a: False

class Ch:
    tvg_id = None
    def __init__(s, name, number): s.name, s.number = name, number
class Pool:
    guide = object(); data = object(); has_epg = True
    def __init__(s, title, programs): s.title = s.playlist_id = title; s.programs = programs; s.channels = [c for c, _ in programs]
    def find_programs(s, text):
        words = epg.title_words(text)
        hits = [(c, p) for c, p in s.programs if epg.title_matches(words, p["title"])]
        return sorted(hits, key=lambda h: (epg.game_rank(h[1]), h[1]["start"] > NOW, h[1]["start"]))
    async def async_programmes(s, ch): return [p for c, p in s.programs if c is ch]
def prog(title, hours, air=None):
    return {"title": title, "start": NOW + hours * 3600, "end": NOW + hours * 3600 + 7200, **({"air": air} if air else {})}
class TV:
    now_playing = None
    def __init__(s, name, player, pools, asleep=True):
        s.name, s.player, s.playlists, s.active, s.is_asleep = name, player, pools, pools[0], asleep
HISTORY = (Ch("Classic Sports", 1), prog("Kings: On This Day : January 1: Harbor City Hawks at Springfield Kings", 1))
ACCESS = (Ch("Metro Sports", 2), prog("Giants Access Blue", -1))
SQUID = (Ch("Drama TV", 3), prog("Squid Game", 2))
SHOW = (Ch("Toon TV", 4), prog("The Simpsons", 2))
GLOBES = (Ch("Gala TV", 5), prog("84th Golden Globe Awards", 2))
one = Pool("One", [HISTORY, ACCESS, SQUID, SHOW, GLOBES])
two = Pool("Two", [(Ch("News 9", 9), prog("Evening News", -1))])
TVS = [TV("Den TV", "media_player.den", [one]), TV("Loft TV", "media_player.loft1", [two]), TV("Loft Bar TV", "media_player.loft2", [two], False)]
HASS = types.SimpleNamespace(data={})
def ask(what, key="program", handler="find", device=None, **slots):
    self = types.SimpleNamespace(async_validate_slots=lambda s: s)
    obj = types.SimpleNamespace(hass=HASS, language="en", device_id=device, context=None, create_response=Resp,
                                slots={key: {"value": what}, **{k: {"value": v} for k, v in slots.items()}})
    try:
        return asyncio.run(g[handler](self, obj)).speech
    except HandleError as err:
        return "ERR " + str(err)
NONE = "I couldn't find a {} game in the program guide for the next day"

check(ask("the Hawks game") == NONE.format("Hawks"), ask("the Hawks game"))
check(ask("Hawks", team="yes") == NONE.format("Hawks") + ". The closest is Kings: On This Day: January 1: Harbor City Hawks at Springfield Kings on Classic Sports", ask("Hawks", team="yes"))
check(ask("Giants", team="yes").startswith(NONE.format("Giants") + ". The closest is Giants Access Blue"), ask("Giants", team="yes"))
check(ask("Giants").startswith("Giants Access Blue is on"), ask("Giants"))  # "when is Giants on": any show, as before
check(ask("Squid Game").startswith("Squid Game starts at"), ask("Squid Game"))
check(ask("the Simpsons", team="yes").startswith("The Simpsons starts at"), ask("the Simpsons", team="yes"))
check("84th Golden Globe Awards" in ask("Golden Globe", team="yes"), "not a team: says what there is")
replay = (Ch("Sports 1", 11), prog("NHL Hockey: Harbor City Hawks at Springfield Kings", 3, "replay"))
live = (Ch("Sports 2", 12), prog("NHL Hockey: Harbor City Hawks at Springfield Kings" + LIVE, 5, "live"))
two.programs.append(replay)
r = ask("Hawks", team="yes")
check(r.startswith("There's no live Hawks game in the program guide for the next day. NHL Hockey") and r.endswith("It's a replay"), r)
two.programs.append(live)
r = ask("the Hawks game")
check("Sports 2" in r and r.endswith("It's live"), r)

one.programs.append((Ch("Sports 0", 10), prog("NHL Hockey: Harbor City Hawks at Springfield Bears", -1, "replay")))
r = ask("the Hawks game", area=None)
check("Sports 2" in r and r.endswith("It's live"), "live in the second playlist beats a replay in the first: " + r)
one.programs.pop()

# never "which TV": from a phone (no device), a hall speaker, and a room with two TVs
for device in (None, "speaker_hall", "speaker_loft"):
    r = ask("the Hawks game", device=device)
    check("Sports 2" in r, (device, r))
check(ask("the Hawks game", device="speaker_den") == NONE.format("Hawks"), "a room with one TV: its guide")
check(ask("the Hawks game", area="den") == NONE.format("Hawks") and "Sports 2" in ask("the Hawks game", area="loft"), "a room named")
check(ask("the Hawks game", area="attic").startswith("ERR") and "Which" not in ask("the Hawks game", area="attic"), "an unknown room still says so")
check("Sports 2" in ask("the Hawks game on Two") and ask("the Hawks game on One") == NONE.format("Hawks"), "a playlist named, whichever TV has it")
check(ask("x", playlist="Nope").startswith("ERR Den TV has no playlist called Nope") or ask("x", playlist="Nope").startswith("ERR Loft"), ask("x", playlist="Nope"))
on = lambda q, **k: ask(q, key="channel", handler="whats_on", **k)
check("Evening News" in on("News 9") and "Squid Game" in on("Drama TV"), "what's on <channel>: any TV's playlist")
check(on("Nothing").startswith("ERR I couldn't find Nothing"), on("Nothing"))
check(on("").startswith("ERR Which TV?"), "what's on the TV: that one does need a TV")

# ------------------------------------------------------------------ sentences
path = PKG.parents[1] / "examples" / "custom_sentences" / "en" / "iptv_manager.yaml"
if path.exists():
    block = path.read_text().split("  IPTVFindProgram:\n")[1].split("  IPTVTuneAtStart:\n")[0]
    plain, team = block.split('# "do the ... play"')
    check('"when does' in plain and '"when do [the]' not in plain and '"when do [the]' in team and 'team: "yes"' in team, "do / are = a team")
check('_schema.Optional("team")' in src, "team slot accepted")
print(f"test_voice_find: {ok} checks passed")
