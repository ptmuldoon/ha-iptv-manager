"""Tune at start by voice (intent.py IPTVTuneAtStart): "put the Hawks game on when it starts",
"put it on when it starts" after asking about a program, and the play intent handing over
"... when it starts"; and remind me by voice (IPTVRemindMe). Run: python dev/test_voice_tune_at_start.py

intent.py needs Home Assistant, so the functions are taken out of it (ast) and run with
voice_text.py, epg.py, groups.py and the real scheduling rules from scheduled.py, with fake
TVs, playlists and a fake scheduler.
"""
import ast, asyncio, importlib.util, pathlib, re, sys, time, types

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "intent.py").exists() else _here / "custom_components" / "iptv_manager"
pkg = types.ModuleType("iptv"); pkg.__path__ = [str(PKG)]; sys.modules["iptv"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"iptv.{name}", PKG / f"{name}.py")
    m = importlib.util.module_from_spec(spec); sys.modules[f"iptv.{name}"] = m; spec.loader.exec_module(m)
    return m
vt = load("voice_text"); epg = load("epg"); follows = load("follows"); groups = load("groups")

def pull(path, wanted, g):
    src = (PKG / path).read_text()
    funcs = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name in wanted]
    assert {f.name for f in funcs} == set(wanted), {f.name for f in funcs}
    exec("from __future__ import annotations\n" + "\n\n".join(ast.get_source_segment(src, f) for f in funcs), g)

rules = {"KIND_TUNE": "tune", "KIND_REMIND": "remind", "SCHEDULE_AHEAD": 31 * 3600, "SCHEDULE_MAX": 100}
pull("scheduled.py", ["kind_of", "clash", "check_new"], rules)

class HandleError(Exception):
    pass
class HAError(Exception):
    pass
NOW = time.time()
class Resp:
    def __init__(self): self.speech = None
    def async_set_speech(self, t): self.speech = t
added = []
PHONES = {"u1": ["mobile_app_pixel"]}
SCHED = types.SimpleNamespace(entries=[], add=lambda e: (added.append(e), SCHED.entries.append(e)),
                              phones_of=lambda uid: PHONES.get(uid, []))
HASS = types.SimpleNamespace(data={})
BLOCKED = set()
g = {
    "time": time, "re": re, "Voice": vt.Voice, "HomeAssistant": object, "TV": object, "IPTVData": object, "Channel": object,
    "intent": types.SimpleNamespace(IntentHandleError=HandleError, Intent=object),
    "HomeAssistantError": HAError, "speakable": vt.speakable, "loose_name": epg.loose_name, "join_names": groups.join_names,
    "dt_util": types.SimpleNamespace(utcnow=lambda: types.SimpleNamespace(timestamp=lambda: NOW)),
    "_when": lambda voice, ts: ("8:00 PM", None if ts < NOW + 6 * 3600 else "Thursday"),
    "channel_blocked": lambda tv, limits, ch, source, ctx: ch.name in BLOCKED,
    "get_scheduler": lambda hass: SCHED,
    "clash": rules["clash"], "check_new": rules["check_new"], "KIND_TUNE": "tune", "SOURCE_VOICE": "voice",
    "DOMAIN": "iptv_manager", "IT_MEMORY": "iptv_manager_voice_it", "IT_FOR": 600,
}
async def tune_many(intent_obj, tvs, channel, playlist, explicit):
    PLAYED.append(("many", [t.name for t in tvs], channel.name))
    return [types.SimpleNamespace(name=t.name, ok=True, error=None) for t in tvs]
g["_async_tune_many"] = tune_many
g["_speech_many"] = lambda voice, outcomes, ch, ok, some: voice.say(ok, tv=groups.join_names([o.name for o in outcomes]), channel=ch)
g.update({"KIND_REMIND": "remind", "REMIND_BEFORE": 5, "REMIND_BEFORE_MAX": 120})
g.update({"AIR_LIVE": "live", "AIR_REPLAY": "replay"})
g.update({k: getattr(follows, k) for k in ("GAME", "LISTING", "asked_game", "named_show", "search_word", "team_name")})
pull("intent.py", ["_said_game", "_find_games", "_find_named", "_request_words", "_split_when_starts", "_remember", "_recall", "_future_program", "_async_tune_at_start",
                   "_async_remind_me", "_remind_tv", "_air"], g)

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

en = vt.Voice("en")
split = lambda q: g["_split_when_starts"](q, en)
check(split("the Hawks game when it starts") == ("the Hawks game", True), "when it starts")
check(split("the Hawks game on when it begins") == ("the Hawks game on", True), "when it begins")
check(split("Hawks Hockey as soon as it starts") == ("Hawks Hockey", True), "as soon as it starts")
check(split("it when it comes on") == ("it", True) and split("when it starts") == ("", True), "it / nothing")
# every ending the example sentences allow is recognised (the play intent hands them over)
import itertools
yaml_text = (PKG.parents[1] / "examples" / "custom_sentences" / "en" / "iptv_manager.yaml").read_text() if (PKG.parents[1] / "examples").exists() else ""
for line in [l for l in yaml_text.splitlines() if "(when|once|as soon as) it (starts|begins|comes on)" in l]:
    for a, b in itertools.product(("when", "once", "as soon as"), ("starts", "begins", "comes on")):
        check(split(f"the game on {a} it {b}") == ("the game on", True), f"ending: {a} it {b}")
    break
check(split("ESPN") == ("ESPN", False) and split("Starts") == ("Starts", False), "plain request untouched")

# ------------------------------------------------------------------ fakes
class Ch:
    def __init__(s, name, number): s.name, s.number = name, number
SNM, NEWS, HAWKS_CH = Ch("US: Sports Net Metro", 36130), Ch("US: News 1", 35384), Ch("US: HARBOR CITY HAWKS", 36200)
HOCKEY = {"title": "Hawks Hockey ᴸᶦᵛᵉ", "start": NOW + 3600, "end": NOW + 3600 + 9000}
class Pool:
    def __init__(s, pid, title, programs, guide=True):
        s.playlist_id, s.title, s.programs, s.data = pid, title, programs, []
        s.guide = object() if guide else None
    def find_programs(s, text):
        words = text.casefold().split()
        return [(c, p) for c, p in s.programs if all(any(t.startswith(w) for t in p["title"].casefold().split()) for w in words)]
    def channel_by_name(s, n):
        return next((c for c, _ in s.programs if c.name == n), None)
FOS, LATE = Ch("US: Sports Talk", 36301), Ch("US: Late TV", 36302)
HOME = Pool("pl1", "Home", [(HAWKS_CH, {"title": "US: Harbor City Hawks", "start": NOW + 3600, "end": NOW + 12600}),
                            (SNM, HOCKEY), (NEWS, {"title": "Evening News", "start": NOW - 600, "end": NOW + 1200}),
                            # the live test's trap: "the tonight show" -> "tonight" matched this, on now
                            (FOS, {"title": "Sports Talk Tonight", "start": NOW - 900, "end": NOW + 900}),
                            (LATE, {"title": "The Tonight Show", "start": NOW + 5400, "end": NOW + 9000})])
BACKUP = Pool("pl2", "Backup", [(SNM, {"title": "Late Movie", "start": NOW + 7 * 3600, "end": NOW + 9 * 3600})])
PLAYED = []
class TV:
    def __init__(s, name, player, pools):
        s.name, s.player, s.playlists, s.active = name, player, pools, pools[0]
    async def async_play(s, ch, pool, source=None, context=None):
        if ch.name == "fail": raise HAError("box unplugged")
        PLAYED.append((s.name, ch.name, pool.playlist_id, source))
LR = TV("Living Room TV", "media_player.living_room", [HOME, BACKUP])
LOUNGE = TV("Loft Lounge TV", "media_player.loft_lounge", [HOME])
DATA = types.SimpleNamespace(limits=[])
def io(device="voice_pe_1", user="u1"):
    return types.SimpleNamespace(hass=HASS, device_id=device, context=types.SimpleNamespace(user_id=user),
                                 create_response=Resp)
run = lambda q, tv=LR, many=None, obj=None: asyncio.run(g["_async_tune_at_start"](obj or io(), en, DATA, tv, many, q))
def fails(q, **kw):
    try:
        run(q, **kw)
    except HandleError as err:
        return str(err)
    return None

# ------------------------------------------------------------------ by name
r = run("the Hawks game on")
e = added[-1]
check(e["channel"] == "US: Sports Net Metro" and e["title"] == "Hawks Hockey ᴸᶦᵛᵉ" and e["start"] == HOCKEY["start"], "real program title over the team channel's placeholder")
check(e["player"] == LR.player and e["players"] == [LR.player] and e["tv_group"] is None and e["playlist_id"] == "pl1", "this TV, its playlist")
check(e["user_id"] == "u1" and e["kind"] == "tune" and e["source"] == "voice" and e["number"] == 36130, "who, kind, source")
check(r.speech == "OK. Living Room TV will switch to US: Sports Net Metro at 8:00 PM for Hawks Hockey", f"speech (decoration dropped): {r.speech}")
check(not PLAYED, "nothing tuned now")
check(fails("the Hawks game") == "Living Room TV is already set to put on Hawks Hockey when it starts", "twice: already set")
SCHED.entries.clear()
# another program at the same start on that TV
SCHED.entries.append({"player": LR.player, "players": [LR.player], "start": HOCKEY["start"], "channel": "US: Other", "title": "Other Show", "target_name": "Living Room TV", "kind": "tune"})
check(fails("hawks hockey") == "Living Room TV is already set to put on Other Show at 8:00 PM. Cancel that in the guide first", "clash")
SCHED.entries.clear()
# another day
r = run("late movie")
check("switch to US: Sports Net Metro Thursday at 8:00 PM for Late Movie" in r.speech and added[-1]["playlist_id"] == "pl2", "from the TV's other playlist, another day")
SCHED.entries.clear()
# on now: never tuned, just answered
n = len(added)
check(fails("evening news") == "Evening News is already on, on US: News 1. I didn't change the channel", "on now: answered")
check(not PLAYED and len(added) == n, "on now: nothing tuned, nothing set")
# "the tonight show": every word first, so the later show wins over an on-now "...Tonight"
r = run("the tonight show")
check(added[-1]["channel"] == "US: Late TV" and added[-1]["title"] == "The Tonight Show" and not PLAYED, "full words first: The Tonight Show set, nothing tuned")
SCHED.entries.clear()
check(fails("sports talk") == "Sports Talk Tonight is already on, on US: Sports Talk. I didn't change the channel" and not PLAYED, "only on now: answered")
check(fails("cooking marathon") == "I couldn't find cooking marathon in the program guide for the next day", "not in the guide")
BLOCKED.add("US: Sports Net Metro")
check(fails("hawks hockey") == "US: Sports Net Metro isn't allowed on Living Room TV", "limits checked when setting")
BLOCKED.clear()
# several TVs (voice "on all the loft TVs")
n = len(added)
r = run("hawks hockey", tv=LOUNGE, many=[LOUNGE, LR])
e = added[-1]
check(len(added) == n + 1 and e["players"] == [LOUNGE.player, LR.player] and e["target_name"] == "Loft Lounge TV and Living Room TV", "several TVs")
check(r.speech.startswith("OK. Loft Lounge TV and Living Room TV will switch"), "several TVs speech")
SCHED.entries.clear()
# no guide
noguide = TV("Old TV", "media_player.old", [Pool("pl3", "Plain", [], guide=False)])
check(fails("hawks", tv=noguide) == "Plain has no program guide to search", "no guide")

# a game the guide marks as a replay: set, and the reply says so
REPLAY = {"title": "NHL Hockey: Hawks at Bears", "start": NOW + 4000, "end": NOW + 8000, "air": "replay"}
HOME.programs.append((NEWS, REPLAY))
r = run("hawks at bears")
check(r.speech.endswith("for NHL Hockey: Hawks at Bears. It's a replay"), r.speech)
SCHED.entries.clear(); HOME.programs.remove((NEWS, REPLAY))

# ------------------------------------------------------------------ "it"
check(fails("it", obj=io(device="kitchen")) == "Which program? For example, put the Hawks game on when it starts", "it, nothing asked before")
g["_remember"](HASS, io(device="kitchen"), SNM, HOCKEY, HOME)
r = run("it", obj=io(device="kitchen"))
check(added[-1]["title"] == "Hawks Hockey ᴸᶦᵛᵉ" and r.speech.startswith("OK. Living Room TV will switch to US: Sports Net Metro"), "it = the program just asked about")
SCHED.entries.clear()
check(fails("that", obj=io(device="bedroom")) is not None, "per device")
run("the game", obj=io(device="kitchen")); SCHED.entries.clear()
check(added[-1]["channel"] == "US: Sports Net Metro", "the game = it")
run("", obj=io(device="kitchen")); SCHED.entries.clear()
check(added[-1]["channel"] == "US: Sports Net Metro", "nothing said = it")
g["_remember"](HASS, io(device="den"), NEWS, {"title": "Evening News", "start": NOW - 600, "end": NOW + 1200}, HOME)
check(fails("it", obj=io(device="den")) == "Evening News is already on, on US: News 1. I didn't change the channel" and not PLAYED, "it = a program on now: answered, not tuned")
HASS.data["iptv_manager_voice_it"]["kitchen"] = (time.time() - 601,) + HASS.data["iptv_manager_voice_it"]["kitchen"][1:]
check(fails("it", obj=io(device="kitchen")) is not None, "forgotten after 10 minutes")

# ------------------------------------------------------------------ remind me by voice
remind = lambda q, before=None, tv=LR, obj=None: asyncio.run(g["_async_remind_me"](obj or io(), en, DATA, tv, q, before))
def remind_fails(q, **kw):
    try:
        remind(q, **kw)
    except HandleError as err:
        return str(err)
    return None
SCHED.entries.clear()
r = remind("the Hawks game")
e = added[-1]
check(e["kind"] == "remind" and e["before"] == 5 and e["user_id"] == "u1" and e["players"] == [LR.player], f"reminder entry: {e}")
check(e["channel"] == "US: Sports Net Metro" and e["title"] == "Hawks Hockey ᴸᶦᵛᵉ" and e["source"] == "voice", "same program search as tune at start")
check(r.speech == "OK. I'll remind you on your phone 5 minutes before Hawks Hockey starts, at 8:00 PM on US: Sports Net Metro", r.speech)
check(remind_fails("hawks hockey") == "I couldn't set that: You'll already be reminded of that.", "twice")
SCHED.entries.clear()
r = remind("the Tonight Show", before=10, obj=io(user="u2"))
check(added[-1]["before"] == 10 and "remind you in Home Assistant 10 minutes before The Tonight Show" in r.speech, f"no phone: Home Assistant ({r.speech})")
SCHED.entries.clear()
r = remind("late movie", before=1); SCHED.entries.clear()
check(r.speech == "OK. I'll remind you on your phone 1 minute before Late Movie starts, Thursday at 8:00 PM on US: Sports Net Metro", r.speech)
r = remind("late movie", before=0); SCHED.entries.clear()
check(r.speech.startswith("OK. I'll remind you on your phone when Late Movie starts") and added[-1]["before"] == 0, r.speech)
r = remind("late movie", before=500); SCHED.entries.clear()
check(added[-1]["before"] == 120, "capped at 120 minutes")
# a tune at start for the same program doesn't stop a reminder (reminders never clash)
run("hawks hockey"); r = remind("hawks hockey")
check([x["kind"] for x in SCHED.entries] == ["tune", "remind"], "tune + reminder for one program")
SCHED.entries.clear()
n = len(added)
check(remind_fails("hawks hockey", obj=io(user=None)) == "I don't know who's asking, so I can't send you a reminder. Ask from the Home Assistant app, or use Remind me in the guide"
      and len(added) == n, "a voice speaker (no user): refused, nothing set")
check(remind_fails("evening news") == "Evening News is already on, on US: News 1" and len(added) == n, "on now: answered")
check(remind_fails("it", obj=io(device="lounge")) == "Which program? For example, remind me when the Hawks game starts", "it, nothing asked")
g["_remember"](HASS, io(device="lounge"), SNM, HOCKEY, HOME)
r = remind("that", obj=io(device="lounge")); SCHED.entries.clear()
check(added[-1]["title"] == "Hawks Hockey ᴸᶦᵛᵉ", "that = the program just asked about")
BLOCKED.add("US: Sports Net Metro")
check(remind_fails("hawks hockey") == "US: Sports Net Metro isn't allowed on Living Room TV", "limits checked")
BLOCKED.clear()
# a game asked about: never a show about the team, and a replay isn't set by itself
ABOUT = (NEWS, {"title": "Kings: On This Day: Springfield Bears at Kings", "start": NOW + 1800, "end": NOW + 5400})
HOME.programs.append(ABOUT); n = len(added)
check(remind_fails("the Bears game") == "I couldn't find a Bears game in the program guide for the next day" and len(added) == n, "a show about an old game: nothing set")
check(fails("the Bears game") == "I couldn't find a Bears game in the program guide for the next day" and len(added) == n, "nor a tune at start")
AGAIN = (NEWS, {"title": "NHL Hockey: Bears at Kings", "start": NOW + 4000, "end": NOW + 8000, "air": "replay"})
HOME.programs.append(AGAIN)
check(remind_fails("the Bears game", obj=io(device="porch")) == "There's no live Bears game in the program guide for the next day, only a replay: "
      "NHL Hockey: Bears at Kings on US: News 1, at 8:00 PM. For that one, say remind me to watch it" and len(added) == n, "only a replay: says so")
remind("it", obj=io(device="porch")); SCHED.entries.clear()
check(len(added) == n + 1 and added[-1]["title"] == "NHL Hockey: Bears at Kings", "remind me to watch it: the replay is set")
TRUE = (SNM, {"title": "NHL Hockey: Bears at Kings ᴸᶦᵛᵉ", "start": NOW + 9000, "end": NOW + 12000, "air": "live"})
BACKUP.programs.append(TRUE)
remind("the Bears game"); SCHED.entries.clear()
check(added[-1]["start"] == NOW + 9000 and added[-1]["playlist_id"] == "pl2", "the live game in another playlist wins over a replay")
TRUE[1]["start"] = NOW - 60
check(remind_fails("the Bears game").endswith("is already on, on US: Sports Net Metro"), "the live game is on now: said, not its later replay")
HOME.programs.remove(ABOUT); HOME.programs.remove(AGAIN); BACKUP.programs.remove(TRUE)
# which TV gets the Play button
def voice_tvs_fail(*a):
    raise HandleError("Which TV?")
g["_voice_tvs"] = voice_tvs_fail
LR.is_asleep, LOUNGE.is_asleep = True, False
DATA.tvs = {LR.player: LR, LOUNGE.player: LOUNGE}
check(g["_remind_tv"](HASS, en, io(), DATA, {}, "x")[1] is LOUNGE, "phone, several TVs: the one that's on")
LOUNGE.is_asleep = True
check(g["_remind_tv"](HASS, en, io(), DATA, {}, "x")[1] is LR, "none on: the first TV")
try:
    g["_remind_tv"](HASS, en, io(), DATA, {"area": {"value": "garage"}}, "x"); check(False, "named TV errors kept")
except HandleError:
    check(True, "a TV or room that was named and not found still answers")
g["_voice_tvs"] = lambda *a: ("x", LOUNGE, None)
check(g["_remind_tv"](HASS, en, io(), DATA, {}, "x")[1] is LOUNGE, "a TV picked normally")

# ------------------------------------------------------------------ wiring
src = (PKG / "intent.py").read_text()
check("intent.async_register(hass, TuneAtStartIntent())" in src and "intent.async_register(hass, RemindMeIntent())" in src, "intents registered")
check("query, at_start = _split_when_starts(query, voice)" in src and "return await _async_tune_at_start(intent_obj, voice, data, tv, many, query)" in src, "play intent hands over '... when it starts'")
check(src.count("_remember(hass, intent_obj,") == 3, "remembered after both 'when is X on' answers and a replay not set")
sched = (PKG / "scheduled.py").read_text()
check('"entity_id": entry_players(entry) if many else entry["player"]' in sched, "scheduler plays several TVs named by voice")
sentences = (PKG.parents[1] / "examples" / "custom_sentences" / "en" / "iptv_manager.yaml") if (PKG.parents[1] / "examples").exists() else None
if sentences is not None:
    text = sentences.read_text()
    check("IPTVTuneAtStart:" in text and "when it starts" in text and "IPTVRemindMe:" in text and "iptv_minutes:" in text, "example sentences")
for fn in ("def _future_program", "async def _async_tune_at_start", "async def _async_remind_me"):
    body = src.split(fn)[1].split("\nclass ")[0].split("\nasync def ")[0].split("\ndef ")[0]
    check("async_play" not in body and "_async_tune_many" not in body, f"{fn} never tunes now")
check(not PLAYED, "nothing was tuned in this whole test")
print(f"test_voice_tune_at_start: {ok} checks passed")
