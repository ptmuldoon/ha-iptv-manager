"""What's set, and cancelling it, by voice (intent.py IPTVListScheduled and
IPTVCancelScheduled): "what's set to come on", "cancel the tune at start for the Hawks
game", "cancel it", "cancel all tunes at start". Run: python dev/test_voice_scheduled.py

intent.py needs Home Assistant, so the functions are taken out of it (ast) and run with
voice_text.py, epg.py and groups.py, with a fake scheduler and fake users.
"""
import ast, asyncio, importlib.util, pathlib, re, sys, time, types

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "intent.py").exists() else _here / "custom_components" / "iptv_manager"
pkg = types.ModuleType("iptv"); pkg.__path__ = [str(PKG)]; sys.modules["iptv"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"iptv.{name}", PKG / f"{name}.py")
    m = importlib.util.module_from_spec(spec); sys.modules[f"iptv.{name}"] = m; spec.loader.exec_module(m)
    return m
vt = load("voice_text"); epg = load("epg"); groups = load("groups")

def pull(path, wanted, g):
    src = (PKG / path).read_text()
    funcs = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name in wanted]
    assert {f.name for f in funcs} == set(wanted), {f.name for f in funcs}
    exec("from __future__ import annotations\n" + "\n\n".join(ast.get_source_segment(src, f) for f in funcs), g)

class HandleError(Exception):
    pass
NOW = time.time()
HASS = types.SimpleNamespace(data={})
USERS = {"admin": True, "kid": False, "mum": False}
async def get_user(uid):
    return types.SimpleNamespace(is_admin=USERS[uid]) if uid in USERS else None
HASS.auth = types.SimpleNamespace(async_get_user=get_user)
g = {
    "time": time, "re": re, "Voice": vt.Voice, "HomeAssistant": object, "TV": object, "IPTVData": object, "Channel": object,
    "intent": types.SimpleNamespace(IntentHandleError=HandleError, Intent=object),
    "speakable": vt.speakable, "loose_name": epg.loose_name, "join_names": groups.join_names,
    "title_words": epg.title_words, "title_matches": epg.title_matches,
    "_when": lambda voice, ts: (time.strftime("%-I:%M %p", time.localtime(ts)) if False else ("8:00 PM" if ts < NOW + 6 * 3600 else "9:00 AM"),
                                None if ts < NOW + 6 * 3600 else "Thursday"),
    "KIND_REMIND": "remind", "DOMAIN": "iptv_manager", "IT_MEMORY": "iptv_manager_voice_it", "IT_FOR": 600,
}
pull("intent.py", ["_request_words", "_recall", "_remember", "_visible_scheduled", "_scheduled_item", "_scheduled_items",
                   "_match_scheduled", "_one_program", "_scheduled_speech", "_async_cancel_scheduled"], g)

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

en = vt.Voice("en")
LR, LOUNGE, PROJ = "media_player.living_room", "media_player.loft_lounge", "media_player.loft_projector"
class TV:
    def __init__(s, name, player): s.name, s.player = name, player
TVS = {LR: TV("Living Room TV", LR), LOUNGE: TV("Loft Lounge TV", LOUNGE), PROJ: TV("Loft Projector TV", PROJ)}
DATA = types.SimpleNamespace(tvs=TVS)

def entry(i, title, channel, start, player=LR, players=None, target=None, kind="tune", user=None):
    e = {"id": f"e{i}", "title": title, "channel": channel, "start": start, "end": start + 3600, "player": player,
         "players": players or [player], "target_name": target or TVS[player].name, "user_id": user}
    if kind == "remind":
        e["kind"] = "remind"
    return e
class Sched:
    def __init__(s, entries): s.entries = list(entries); s.removed = []
    def remove(s, eid):
        s.removed.append(eid); s.entries = [e for e in s.entries if e["id"] != eid]; return True

def base():
    return Sched([
        entry(1, "Hawks Hockey ᴸᶦᵛᵉ", "US: Sports Net Metro", NOW + 3600, user="kid"),
        entry(2, "The Tonight Show", "US: Late TV", NOW + 5400),
        entry(3, "Hawks Hockey ᴸᶦᵛᵉ", "US: Sports Net Metro", NOW + 3600, player=LOUNGE, players=[LOUNGE, PROJ],
              target="Loft Lounge TV and Loft Projector TV", user="mum"),
        entry(4, "Morning News", "US: News 1", NOW + 8 * 3600, player=PROJ),
        entry(5, "The Tonight Show", "US: Late TV", NOW + 5400, kind="remind", user="kid"),
        entry(6, "Springfield Derby", "US: Sports Talk", NOW + 7200, kind="remind", user="mum"),
    ])
vis = g["_visible_scheduled"]
def io(device="voice_pe_1", user=None):
    return types.SimpleNamespace(hass=HASS, device_id=device, context=types.SimpleNamespace(user_id=user))

# ------------------------------------------------------------------ what can be seen
s = base()
check([e["id"] for e in vis(s.entries, None, None, None)] == ["e1", "e3", "e2", "e4"], "satellite: every tune at start, soonest first, no reminders")
check([e["id"] for e in vis(s.entries, None, "kid", None)] == ["e1", "e3", "e2", "e5", "e4"], "a user: tunes + their own reminders (tune before reminder at the same time)")
check([e["id"] for e in vis(s.entries, {PROJ}, None, None)] == ["e3", "e4"], "one TV: entries that change it (group entries too)")
check([e["id"] for e in vis(s.entries, None, "mum", "remind")] == ["e6"], "reminders only")
check([e["id"] for e in vis(s.entries, None, "mum", "tune")] == ["e1", "e3", "e2", "e4"], "tunes only")

# ------------------------------------------------------------------ the list
speech = lambda entries, tvs=None: g["_scheduled_speech"](en, entries, tvs, DATA)
check(speech([]) == "Nothing is set to come on when it starts", "nothing set")
check(g["_scheduled_speech"](en, [], None, DATA, "remind") == "You have no TV reminders", "no reminders")
check(speech([], [TVS[LR]]) == "Nothing is set to come on when it starts on Living Room TV", "nothing set on a TV")
check(speech([s.entries[1]]) == "One thing is set: The Tonight Show at 8:00 PM on Living Room TV", "one")
r = speech(vis(s.entries, None, "kid", None))
check(r == ("5 things are set: Hawks Hockey at 8:00 PM on Living Room TV, Hawks Hockey at 8:00 PM on Loft Lounge TV and "
            "Loft Projector TV, The Tonight Show at 8:00 PM on Living Room TV, a reminder for The Tonight Show at 8:00 PM, and 1 more"), r)
r = speech(vis(s.entries, {PROJ}, None, None))
check(r == "2 things are set: Hawks Hockey at 8:00 PM on Loft Lounge TV and Loft Projector TV and Morning News Thursday at 9:00 AM on Loft Projector TV", r)

# ------------------------------------------------------------------ cancelling
def cancel(q, user=None, tvs=None, kind=None, every=False, sched=None, device="voice_pe_1"):
    sched = sched or base()
    try:
        said = asyncio.run(g["_async_cancel_scheduled"](io(device, user), en, DATA, sched, tvs, q, kind, every))
    except HandleError as err:
        said = "ERR " + str(err)
    return said, sched.removed

said, gone = cancel("the Tonight Show", kind="tune")
check(gone == ["e2"] and said == "OK, cancelled The Tonight Show at 8:00 PM on Living Room TV", said)
said, gone = cancel("the Hawks game", kind="tune")
check(gone == ["e1", "e3"] and said.startswith("OK, cancelled Hawks Hockey at 8:00 PM on Living Room TV and Hawks Hockey"), f"one program on several TVs: all of it ({said})")
said, gone = cancel("the Hawks game", kind="tune", tvs=[TVS[PROJ]])
check(gone == ["e3"], "only the TV named")
said, gone = cancel("hawks game on", kind="tune")
check(gone == ["e1", "e3"], "trailing 'on' (don't put the Hawks game on when it starts)")
said, gone = cancel("sports net metro", kind="tune")
check(gone == ["e1", "e3"], "by channel name")
said, gone = cancel("cooking marathon", kind="tune")
check(not gone and said.startswith("ERR Nothing set matches cooking marathon. Set: Hawks Hockey"), said)
said, gone = cancel("show", kind="tune")
check(not gone and said.startswith("ERR Which one?"), f"'show' (an it-word) with nothing asked about and several set: ask ({said})")
said, gone = cancel("the", kind="tune")
check(not gone and said.startswith("ERR Which one? Hawks Hockey at 8:00 PM"), "nothing named, several set: ask which")
# "cancel it" after asking about a program
g["_remember"](HASS, io("kitchen"), types.SimpleNamespace(name="US: Late TV"), {"title": "The Tonight Show", "start": NOW + 5400, "end": NOW + 9000},
               types.SimpleNamespace(playlist_id="pl1"))
said, gone = cancel("it", kind="tune", device="kitchen")
check(gone == ["e2"], f"it = the program just asked about ({said})")
said, gone = cancel("", kind="tune", sched=Sched([entry(9, "Morning News", "US: News 1", NOW + 8 * 3600)]))
check(gone == ["e9"] and said == "OK, cancelled Morning News Thursday at 9:00 AM on Living Room TV", "nothing named, only one set: that one")
said, gone = cancel("", kind="tune", sched=Sched([]))
check(not gone and said == "ERR Nothing is set to come on when it starts", "nothing set")
said, gone = cancel("", kind="tune", tvs=[TVS[LR]], sched=Sched([entry(9, "Morning News", "US: News 1", NOW + 8 * 3600, player=PROJ)]))
check(not gone and said == "ERR Nothing is set to come on when it starts on Living Room TV", "nothing on that TV")
# all
said, gone = cancel("", kind="tune", every=True)
check(sorted(gone) == ["e1", "e2", "e3", "e4"] and said.endswith("and 0 more") is False, f"all tunes, reminders kept ({said})")
said, gone = cancel("", kind="tune", every=True, tvs=[TVS[PROJ]])
check(sorted(gone) == ["e3", "e4"], "all on one TV")
said, gone = cancel("hawks", kind="tune", every=True)
check(sorted(gone) == ["e1", "e3"], "all of one program")
# who may cancel
said, gone = cancel("hawks", kind="tune", user="kid")
check(gone == ["e1"], f"a user: only what they set ({said})")
said, gone = cancel("tonight show", kind="tune", user="kid")
check(not gone and said == "ERR Only the person who set The Tonight Show, or an admin, can cancel it", said)
said, gone = cancel("tonight show", kind="tune", user="admin")
check(gone == ["e2"], "an admin: anything")
said, gone = cancel("", kind="tune", every=True, user="mum")
check(gone == ["e3"], "all, as a user: only their own")
# reminders
said, gone = cancel("tonight show", kind="remind", user="kid")
check(gone == ["e5"] and said == "OK, cancelled a reminder for The Tonight Show at 8:00 PM", said)
said, gone = cancel("tonight show", kind="remind")
check(not gone and said == "ERR You have no TV reminders", "a satellite sees no reminders")
said, gone = cancel("tonight show", kind="remind", user="mum")
check(not gone and "Springfield Derby" in said, "someone else's reminder can't even be seen")
said, gone = cancel("", kind="remind", every=True, user="mum")
check(gone == ["e6"], "all my reminders")

# ------------------------------------------------------------------ live / replay wording
gl = {"Voice": vt.Voice, "AIR_LIVE": "live", "AIR_REPLAY": "replay", "speakable": vt.speakable}
pull("intent.py", ["_air", "_air_title", "_replay_now"], gl)
check(gl["_air"](en, "X is on Y now", {"air": "live"}) == "X is on Y now. It's live", "live ending")
check(gl["_air"](en, "X is on Y now", {"air": "replay"}) == "X is on Y now. It's a replay", "replay ending")
check(gl["_air"](en, "X is on Y now", {}) == "X is on Y now", "unmarked: unchanged")
check(gl["_air_title"](en, "Hawks at Kings", {"air": "replay"}) == "a replay of Hawks at Kings" and gl["_air_title"](en, "H", {"air": "live"}) == "H live", "what's on wording")
CH = types.SimpleNamespace
later_live = {"start": NOW + 3600, "air": "live"}
hits = [(CH(name="Sports Net Metro"), later_live), (CH(name="Hockey Net"), {"start": NOW - 600, "air": "replay"})]
check(gl["_replay_now"](en, "S", hits, later_live, NOW) == "S. A replay is on Hockey Net now", "a later live game mentions the replay on now")
check(gl["_replay_now"](en, "S", hits, hits[1][1], NOW) == "S", "the replay itself: nothing added")
check(gl["_replay_now"](en, "S", hits[:1], later_live, NOW) == "S", "no replay on now: nothing added")
src_i = (PKG / "intent.py").read_text()
check(src_i.count("_air(voice,") >= 5 and "_air_title(voice," in src_i, "used in find, play, tune at start and remind replies")

# ------------------------------------------------------------------ wiring
src = (PKG / "intent.py").read_text()
check("intent.async_register(hass, ListScheduledIntent())" in src and "intent.async_register(hass, CancelScheduledIntent())" in src, "intents registered")
body = src.split("async def _async_cancel_scheduled")[1].split("\nclass ")[0]
check("async_play" not in body and "play_channel" not in body, "cancelling never tunes")
used = set(re.findall(r'voice\.say\("([a-z_]+)"', src))
check(used <= set(vt.VOICE["en"]["replies"]), f"every reply exists: {used - set(vt.VOICE['en']['replies'])}")
sentences = (PKG.parents[1] / "examples" / "custom_sentences" / "en" / "iptv_manager.yaml") if (PKG.parents[1] / "examples").exists() else None
if sentences is not None:
    text = sentences.read_text()
    check("IPTVListScheduled:" in text and "IPTVCancelScheduled:" in text, "example sentences")
    check(re.search(r'kind: "remind"\n\s+all: "all"', text) and re.search(r'kind: "tune"\n\s+all: "all"', text), "all-sentences carry both slots")

# ------------------------------------------------------------------ following a team by voice
fol = load("follows")
class FollowSched:
    def __init__(s):
        s.follows, s.scanned, s.next, s.phones = [], [], None, []
    def add_follow(s, new):
        s.made = getattr(s, "made", 0) + 1
        f = {**new, "team": fol.team_name(new["team"]), "id": f"f{s.made}", "seen": {}}
        s.follows.append(f); return f
    async def async_scan(s, only=None):
        s.scanned.append(only); return 1 if s.next else 0
    def next_of(s, fid): return s.next
    def remove_follow(s, fid):
        s.follows = [f for f in s.follows if f["id"] != fid]; return 2
    def phones_of(s, uid): return s.phones
FS = FollowSched()
TV_CHOSEN = {"tv": TVS[LR], "many": None}
def voice_tvs(hass, voice, intent_obj, data, slots, query):
    if slots.get("area", {}).get("value") == "nowhere":
        raise HandleError("Which TV?")
    return query, TV_CHOSEN["tv"], TV_CHOSEN["many"]
gf = dict(g)
gf.update({
    "team_name": fol.team_name, "search_word": fol.search_word, "same_follow": fol.same_follow, "find_follows": fol.find_follows,
    "FOLLOW_MAX": fol.FOLLOW_MAX, "KIND_TUNE": "tune", "REMIND_BEFORE": 5, "REMIND_BEFORE_MAX": 120, "SOURCE_VOICE": "voice",
    "get_scheduler": lambda hass: FS, "_voice_tvs": voice_tvs,
    "_remind_tv": lambda hass, voice, io, data, slots, q: (q, TVS[LR]),
})
pull("intent.py", ["_visible_follows", "_follow_items", "_async_follow", "_async_unfollow", "_follows_speech"], gf)
follow, unfollow = gf["_async_follow"], gf["_async_unfollow"]
def said(coro):
    try:
        return asyncio.run(coro)
    except HandleError as err:
        return "ERR " + str(err)

r = said(follow(io(user="kid"), en, DATA, {}, "the Harbor City Hawks", "remind", None))
check(r == "OK. I'll remind you in Home Assistant 5 minutes before every live Harbor City Hawks game. There's no live Harbor City Hawks game in the guide yet. I'll keep checking", r)
f1 = FS.follows[-1]
check(f1["kind"] == "remind" and f1["before"] == 5 and f1["user_id"] == "kid" and f1["players"] == [LR] and f1["live_only"]
      and f1["source"] == "voice" and FS.scanned[-1] == [f1["id"]], "reminder follow stored and scanned at once")
check(said(follow(io(user="kid"), en, DATA, {}, "hawks", "remind", None)) == "ERR I'm already following Harbor City Hawks like that", "twice (the short name too)")
r = said(follow(io(user="admin"), en, DATA, {}, "springfield bears", "remind", None))
check(r.startswith("OK. I'll remind you in Home Assistant 5 minutes before every live Springfield Bears game"), "lower case from speech to text: capitalised")
FS.follows.pop()
check(said(follow(io(), en, DATA, {}, "Hawks", "remind", None)).startswith("ERR I don't know who's asking"), "a speaker can't get reminders")
check(said(follow(io(user="kid"), en, DATA, {}, "the", "remind", None)).startswith("ERR Which team?"), "no team")
FS.next = {"title": "NHL Hockey: Hawks at Kings ᴸᶦᵛᵉ", "start": NOW + 3600, "channel": "US: Sports Net Metro"}
FS.phones = ["mobile_app_x"]
r = said(follow(io(user="mum"), en, DATA, {}, "Springfield Kings", "remind", 1))
check(r == "OK. I'll remind you on your phone 1 minute before every live Springfield Kings game. The next one is NHL Hockey: Hawks at Kings, at 8:00 PM on US: Sports Net Metro", r)
TV_CHOSEN.update(tv=TVS[LOUNGE], many=[TVS[LOUNGE], TVS[PROJ]])
r = said(follow(io(), en, DATA, {}, "Hawks", "tune", None))
check(r.startswith("OK. I'll put every live Hawks game on Loft Lounge TV and Loft Projector TV when it starts. The next one is"), r)
ft = FS.follows[-1]
check(ft["kind"] == "tune" and ft["players"] == [LOUNGE, PROJ] and ft["user_id"] is None and "before" not in ft, "tune follow from a speaker")
check(said(follow(io(), en, DATA, {"area": {"value": "nowhere"}}, "Hawks", "tune", None)) == "ERR Which TV?", "which TV")
TV_CHOSEN.update(tv=TVS[LR], many=None)

# listing: tunes for everyone, reminders only your own
check(gf["_follows_speech"](en, gf["_visible_follows"](FS.follows, "kid")) ==
      "I'm following Harbor City Hawks with reminders for you and Hawks on Loft Lounge TV and Loft Projector TV", "list for kid")
two = [{"team": "Harbor City Hawks", "kind": "remind"}, {"team": "Springfield Kings", "kind": "remind"}, {"team": "Bears", "kind": "tune", "target_name": "Living Room TV"}]
check(gf["_follows_speech"](en, two) == "I'm following Harbor City Hawks and Springfield Kings with reminders for you and Bears on Living Room TV", "reminders together")
check(gf["_follows_speech"](en, gf["_visible_follows"](FS.follows, None)) == "I'm following Hawks on Loft Lounge TV and Loft Projector TV", "list from a speaker")
check(gf["_follows_speech"](en, []) == "I'm not following any teams", "none")

# stopping
check(said(unfollow(io(user="kid"), en, FS, "the Bears", None)) == "ERR I'm not following Bears", "not followed")
r = said(unfollow(io(user="kid"), en, FS, "harbor city hawks", "remind"))
check(r == "OK. I've stopped following Harbor City Hawks and cancelled 2 waiting" and f1 not in FS.follows, r)
own = FS.add_follow({"team": "Springfield Kings", "kind": "tune", "player": LR, "players": [LR], "user_id": "mum", "target_name": "Living Room TV"})
check(said(unfollow(io(user="kid"), en, FS, "kings", "tune")) == "ERR Only the person who followed Springfield Kings, or an admin, can stop it", "not yours")
check(said(unfollow(io(user="admin"), en, FS, "kings", "tune")).startswith("OK. I've stopped following Springfield Kings"), "an admin can")
r = said(unfollow(io(), en, FS, "hawks", None)); check(r.startswith("OK. I've stopped following Hawks"), r)
src_i = (PKG / "intent.py").read_text()
check(all(f"intent.async_register(hass, {c}())" in src_i for c in ("FollowTeamIntent", "UnfollowTeamIntent", "ListFollowsIntent")), "registered")
if sentences is not None:
    check("IPTVFollowTeam:" in text and "IPTVUnfollowTeam:" in text and "IPTVListFollows:" in text, "follow sentences in the example")
    check("(remind|notify|alert|tell) me (when|whenever|every time|each time|if) [the] {iptv_channel:team}" in text, "plain 'remind me when the Hawks play' follows too")
print(f"test_voice_scheduled: {ok} checks passed")
