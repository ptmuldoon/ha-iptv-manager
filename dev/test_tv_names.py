"""Picking a TV by voice (intent.py): TVs named in the request ("ESPN on the bar TV",
"what's on the Roku TV") and several TVs in one room. Run: python dev/test_tv_names.py

intent.py needs Home Assistant, so the helpers are taken out of it (ast) and run with
voice_text.py (no Home Assistant imports) and fake TVs.
"""
import ast, importlib.util, pathlib, re, sys, types

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "intent.py").exists() else _here / "custom_components" / "iptv_manager"
spec = importlib.util.spec_from_file_location("voice_text", PKG / "voice_text.py")
vt = importlib.util.module_from_spec(spec); sys.modules["voice_text"] = vt; spec.loader.exec_module(vt)

src = (PKG / "intent.py").read_text()
wanted = {"_one_tv", "_name_words", "_tv_by_name", "_said_tv", "_channel_named", "_split_on_tv",
          "_tv_of_device", "_pick_tv", "_player_area"}
funcs = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name in wanted]
assert {f.name for f in funcs} == wanted, {f.name for f in funcs}

class HandleError(Exception):
    pass
exact = {"names": set()}
g = {"re": re, "Voice": vt.Voice, "TV": object,
     "intent": types.SimpleNamespace(IntentHandleError=HandleError),
     "_exact_channel": lambda playlist, text: text.casefold() in exact["names"] or None,
     "_request_words": lambda text, voice: voice.strip_leading(text.split()),
     # registries: players -> devices -> areas (the card's voice button sends its TV's device)
     "er": types.SimpleNamespace(async_get=lambda hass: types.SimpleNamespace(async_get=lambda e: ENT.get(e))),
     "dr": types.SimpleNamespace(async_get=lambda hass: types.SimpleNamespace(async_get=lambda d: DEV.get(d))),
     "ar": types.SimpleNamespace(async_get=lambda hass: types.SimpleNamespace(async_get_area=lambda a: types.SimpleNamespace(name=a))),
     "_area_id": lambda hass, name: name if name in ("Family Room", "Basement") else None,
     "HomeAssistant": object}
ENT, DEV = {}, {}
exec("from __future__ import annotations\n" + "\n\n".join(ast.get_source_segment(src, f) for f in funcs), g)

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

class FakeTV:
    def __init__(s, name, asleep=False):
        s.name = name; s.is_asleep = asleep
        s.active = types.SimpleNamespace(data=[])
FR, PJ, BAR, ROKU = (FakeTV(n) for n in ("Family Room TV", "Basement Projector TV", "Basement Bar TV", "Basement Roku TV"))
TVS = [FR, PJ, BAR, ROKU]
en = vt.Voice("en")
by_name = lambda text: g["_tv_by_name"](TVS, text, en)

check(by_name("the bar TV") is BAR, "the bar TV")
check(by_name("Bar") is BAR, "bar")
check(by_name("roku tv") is ROKU, "roku tv")
check(by_name("the projector") is PJ, "the projector")
check(by_name("family room TV") is FR, "family room tv")
check(by_name("basement bar television") is BAR, "basement bar television")
check(by_name("basement TV") is None, "basement TV: three TVs, none picked")
check(by_name("TV") is None and by_name("the") is None, "no name words")
check(by_name("ESPN") is None, "a channel is no TV")

split = lambda q: g["_split_on_tv"](TVS, q, en)
check(split("ESPN on the bar TV") == ("ESPN", BAR), "ESPN on the bar TV")
check(split("205 on the roku tv") == ("205", ROKU), "number on a TV")
check(split("Star Wars Movies in the projector") == ("Star Wars Movies", PJ), "in the projector")
check(split("ESPN on Playlist 2") == ("ESPN on Playlist 2", None), "a playlist is no TV")
check(split("ESPN") == ("ESPN", None), "no TV named")
check(split("on the bar TV") == ("on the bar TV", None), "nothing before the TV: not split")
exact["names"] = {"life on the bar"}
check(split("Life on the Bar") == ("Life on the Bar", None), "a channel named exactly that wins")
exact["names"] = set()
check(g["_said_tv"]("the bar TV", en) and not g["_said_tv"]("the bar", en), "TV said or not")

one = lambda tvs: g["_one_tv"](en, tvs, "Basement")
check(one([PJ]) is PJ, "only TV in the room")
PJ.is_asleep = True; ROKU.is_asleep = True
check(one([PJ, BAR, ROKU]) is BAR, "the one that's on")
BAR.is_asleep = True
try:
    one([PJ, BAR, ROKU]); check(False, "all off: should ask")
except HandleError as err:
    check(str(err) == "Which TV in the Basement? Basement Projector TV, Basement Bar TV, Basement Roku TV", str(err))
PJ.is_asleep = BAR.is_asleep = False
try:
    one([PJ, BAR, ROKU]); check(False, "two on: should ask")
except HandleError as err:
    check(str(err) == "Which TV in the Basement? Basement Projector TV, Basement Bar TV", f"lists the ones that are on: {err}")

# _pick_tv: a request from a TV's own device picks that TV, even in a room with several.
pick = lambda tvs, area=None, device=None: g["_pick_tv"](None, en, tvs, area, device)
for tv, player, dev, area in ((FR, "media_player.fr", "dev_fr", "Family Room"), (PJ, "media_player.pj", "dev_pj", "Basement"),
                              (BAR, "media_player.bar", "dev_bar", "Basement"), (ROKU, "media_player.roku", "dev_roku", "Basement")):
    tv.player = player
    ENT[player] = types.SimpleNamespace(area_id=None, device_id=dev)
    DEV[dev] = types.SimpleNamespace(area_id=area)
DEV["dev_vpe"] = types.SimpleNamespace(area_id="Basement")  # a Voice PE in the basement
for tv in (PJ, BAR, ROKU): tv.is_asleep = False
check(pick(TVS, device="dev_bar") is BAR, "the bar TV's own card: the bar TV, though 3 basement TVs are on")
check(pick(TVS, device="dev_fr") is FR, "the family room card")
try:
    pick(TVS, device="dev_vpe"); check(False, "a basement speaker with 3 TVs on asks")
except HandleError:
    check(True, "")
check(pick(TVS, area="Family Room", device="dev_bar") is FR, "a named room wins over the card's TV")
check(pick([FR], device="dev_unknown") is FR, "an unknown device with one TV: that TV")

print(f"tv names: {ok} checks passed")
