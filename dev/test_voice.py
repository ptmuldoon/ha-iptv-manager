"""Voice words and replies (voice_text.py) checks. Run: python dev/test_voice.py

voice_text.py has no Home Assistant imports, so it's loaded on its own. Also checks that
every reply the intents use exists in English with the placeholders they pass.
"""
import importlib.util, pathlib, re, sys

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "voice_text.py").exists() else _here / "custom_components" / "iptv_manager"
spec = importlib.util.spec_from_file_location("voice_text", PKG / "voice_text.py")
vt = importlib.util.module_from_spec(spec); sys.modules["voice_text"] = vt; spec.loader.exec_module(vt)

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

en = vt.Voice("en")
check(en.say("tuned", tv="Living Room TV", channel="US: ESPN") == "Switching Living Room TV to US: ESPN", "reply")
check(vt.Voice("en-GB").say("one_playlist", tv="X") == "X only has one playlist", "regional code falls back to en")
check(vt.Voice(None).language == "en" and vt.Voice("xx").say("no_tvs") == "IPTV Manager has no TVs set up", "unknown language -> English")
check(en.strip_leading(["The", "Golf", "Channel"]) == ["Golf", "Channel"], "article")
check(en.strip_trailing(["Golf", "Channel"], "channel_words") == ["Golf"], "trailing channel")
check(en.strip_trailing(["Backup", "playlist"], "playlist_words") == ["Backup"], "trailing playlist")
check({"next", "other", "another"} <= en.words("next_words") and "on" in en.words("from_words"), "word lists")

# A partial language: its own words and one reply, English for the rest.
vt.VOICE["es"] = {"leading_words": ["el", "la"], "replies": {"tuned": "Cambiando {tv} a {channel}"}}
es = vt.Voice("es-MX")
check(es.say("tuned", tv="Sala", channel="ESPN") == "Cambiando Sala a ESPN", "own reply")
check(es.say("no_tvs") == "IPTV Manager has no TVs set up", "missing reply falls back to English")
check(es.strip_leading(["la", "lista"]) == ["lista"] and es.strip_leading(["the", "x"]) == ["the", "x"], "own articles replace English")
check(es.words("channel_words") == {"channel"}, "missing word list falls back to English")
del vt.VOICE["es"]

# Guide answers
check(en.say("guide_tuned", title="NHL Hockey", channel="Sports Net") == "Putting on NHL Hockey on Sports Net", "guide tuned")
check(en.say("guide_later", title="NHL Hockey", time="7:00 PM", channel="Sports Net") == "NHL Hockey starts at 7:00 PM on Sports Net", "guide later")
check(en.say("guide_later_day", title="X", day="Tuesday", time="7:00 PM", channel="Sports Net") == "X starts Tuesday at 7:00 PM on Sports Net", "guide later day")
check({"game", "match"} <= en.words("event_words") and en.text("day_format") == "%A", "event words, day format")

check({"last channel", "previous channel"} <= en.words("last_words"), "last channel words")
check(en.say("went_back", tv="Den", channel="ESPN") == "Switching Den back to ESPN", "went back")
check({"twenty four seven", "twenty-four seven"} <= en.words("loop_words"), "spoken 24/7")
check(en.say("loop_channel", channel="24/7: Seinfeld") == "That's on 24/7: Seinfeld", "24/7 answer")

# Spoken text: no superscript tags or emoji, tidy colons
check(vt.speakable("NFL Football : Dallas at Seattle \u1d38\u1da6\u1d5b\u1d49") == "NFL Football: Dallas at Seattle", "superscript Live tag")
check(vt.speakable("USA | Sports \u26bd") == "USA | Sports" and vt.speakable("US: ESPN FHD") == "US: ESPN FHD", "emoji / plain text")

# Every reply key intent.py uses exists in English, with the placeholders it passes.
intent_src = (PKG / "intent.py").read_text()
def say_calls(src):
    """(key, argument text) of every voice.say(...) call, following nested brackets."""
    for m in re.finditer(r'voice\.say\(\s*"(\w+)"', src):
        depth, i = 1, m.end()
        while depth and i < len(src):
            depth += {"(": 1, ")": -1}.get(src[i], 0); i += 1
        yield m.group(1), src[m.end():i - 1]
used = list(say_calls(intent_src))
check(len(used) >= 12, f"found {len(used)} replies in intent.py")
english = vt.VOICE["en"]["replies"]
for key, args in used:
    check(key in english, f"reply {key} missing in English")
    passed = set(re.findall(r"(\w+)=", args))
    needed = set(re.findall(r"{(\w+)}", english[key]))
    check(needed <= passed, f"{key}: needs {needed}, intent passes {passed}")
print(f"voice: {ok} checks passed")
