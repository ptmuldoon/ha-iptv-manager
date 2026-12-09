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
wanted = {"_one_tv", "_name_words", "_tv_by_name", "_said_tv", "_channel_named", "_split_on_tv"}
funcs = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name in wanted]
assert {f.name for f in funcs} == wanted, {f.name for f in funcs}

class HandleError(Exception):
    pass
exact = {"names": set()}
g = {"re": re, "Voice": vt.Voice, "TV": object,
     "intent": types.SimpleNamespace(IntentHandleError=HandleError),
     "_exact_channel": lambda playlist, text: text.casefold() in exact["names"] or None,
     "_request_words": lambda text, voice: voice.strip_leading(text.split())}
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
check(split("ESPN on Backup") == ("ESPN on Backup", None), "a playlist is no TV")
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
print(f"tv names: {ok} checks passed")
