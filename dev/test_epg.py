"""Programme guide (XMLTV) reader checks. Run: python dev/test_epg.py

epg.py has no Home Assistant imports, so it's loaded on its own. The guide below is made
up; the reader is fed it in small chunks, plain and gzip, like a real download.
"""
import gzip, importlib.util, pathlib, sys
from datetime import datetime, timezone

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "epg.py").exists() else _here / "custom_components" / "iptv_manager"
spec = importlib.util.spec_from_file_location("epg", PKG / "epg.py")
epg = importlib.util.module_from_spec(spec); sys.modules["epg"] = epg; spec.loader.exec_module(epg)

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

def t(s):  # "2026-12-07 18:00" UTC -> unix
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp()

GUIDE = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE tv SYSTEM "xmltv.dtd">
<tv generator-info-name="test">
  <channel id="ESPN.us"><display-name>ESPN</display-name></channel>
  <channel id="cnn.us"><display-name>CNN</display-name><display-name>CNN HD</display-name></channel>
  <channel id="nobody.us"><display-name>Not In Playlist</display-name></channel>
  <channel id="bbc1.uk"><display-name>BBC One</display-name></channel>
  <programme start="20261207170000 +0000" stop="20261207180000 +0000" channel="ESPN.us"><title>SportsCenter</title></programme>
  <programme start="20261207180000 +0000" stop="20261207190000 +0000" channel="ESPN.us"><title lang="en">Monday Night Countdown</title><desc>Pre-game.</desc></programme>
  <programme start="20261207140000 -0500" stop="20261207150000 -0500" channel="ESPN.us"><title>Monday Night Football</title></programme>
  <programme start="20261201000000 +0000" stop="20261201010000 +0000" channel="ESPN.us"><title>Last week</title></programme>
  <programme start="20261210000000 +0000" stop="20261210010000 +0000" channel="ESPN.us"><title>Too far ahead</title></programme>
  <programme start="20261207180000 +0000" stop="20261207183000 +0000" channel="cnn.us"><title>The Lead &amp; More</title></programme>
  <programme start="20261207180000 +0000" stop="20261207190000 +0000" channel="nobody.us"><title>Unwanted</title></programme>
  <programme start="20261207180000" channel="bbc1.uk"><title>News at Six</title></programme>
  <programme start="20261207180000" channel="bbc1.uk"><title>News at Six</title></programme>
</tv>
""".encode()

NOW = t("2026-12-07 18:10")
def read(data, chunk=37, ids=("espn.US", "missing.id"), names=("CNN HD", "UK | BBC One FHD (1080p)")):
    r = epg.XmltvReader(ids, names, NOW - 3 * 3600, NOW + 30 * 3600)
    for i in range(0, len(data), chunk):
        r.feed(data[i:i + chunk])
    return r, r.close()

for label, data in (("plain", GUIDE), ("gzip", gzip.compress(GUIDE))):
    r, g = read(data)
    check(r.seen_channels == 4 and r.seen_programmes == 9, (label, r.seen_channels, r.seen_programmes))
    check(set(g.programmes) == {"ESPN.us", "cnn.us", "bbc1.uk"}, (label, set(g.programmes)))
    espn = g.programmes["ESPN.us"]
    check([p[2] for p in espn] == ["SportsCenter", "Monday Night Countdown", "Monday Night Football"], (label, espn))
    check(espn[2][0] == t("2026-12-07 19:00"), "offset -0500 converted to UTC")
    up = g.upcoming("ESPN.us", "whatever", NOW)  # tvg-id match is case-insensitive
    check([p["title"] for p in up] == ["Monday Night Countdown", "Monday Night Football"], up)
    check(up[0]["start"] == t("2026-12-07 18:00") and up[0]["end"] == t("2026-12-07 19:00"), up[0])
    check(g.upcoming(None, "CNN Breaking", NOW) == [], "names must match after normalising, not fuzzily")
    check(g.upcoming(None, "cnn hd", NOW)[0]["title"] == "The Lead & More", "display-name fallback")
    check(g.upcoming("missing.id", "BBC One", NOW)[0]["end"] == t("2026-12-07 18:30"), "no stop -> 30 min")
    check(g.upcoming(None, "Nobody", NOW) == [], "unknown channel")
    check(len(g.programmes["bbc1.uk"]) == 1, "repeated programme removed")
    check(g.upcoming(None, "UK | BBC One FHD (1080p)", NOW)[0]["title"] == "News at Six", "loose name: prefix, quality, brackets")
    check(g.upcoming(None, "US: CNN HD", NOW)[0]["title"] == "The Lead & More", "loose name: country prefix")

# cache round trip
_, g = read(GUIDE)
g2 = epg.Guide.from_dict(__import__("json").loads(__import__("json").dumps(g.as_dict())))
check(g2.upcoming("espn.us", "", NOW) == g.upcoming("espn.us", "", NOW), "cache round trip")
# merge: first file wins
other = epg.Guide(programmes={"ESPN.us": [(NOW, NOW + 60, "Other")], "x": [(NOW, NOW + 60, "X")]}, by_id={"espn.us": "ESPN.us", "x": "x"})
g.merge(other)
check(g.upcoming("espn.us", "", NOW)[0]["title"] == "Monday Night Countdown" and g.upcoming("X", "", NOW)[0]["title"] == "X", "merge")

# header links and typed links
check(epg.header_epg_urls('#EXTM3U url-tvg="http://a/epg.xml.gz,http://b/e.xml" tvg-shift="0"\n#EXTINF:-1,x\nhttp://s') == ["http://a/epg.xml.gz", "http://b/e.xml"], "url-tvg list")
check(epg.header_epg_urls('﻿#EXTM3U x-tvg-url="http://c/g.xml"\n') == ["http://c/g.xml"], "x-tvg-url with BOM")
check(epg.header_epg_urls("#EXTINF:-1,x\nhttp://s\n") == [], "no header")
check(epg.split_urls(" http://a/x.xml ,\nhttp://b/y.xml.gz ") == ["http://a/x.xml", "http://b/y.xml.gz"], "split typed links")
check(epg.parse_time("bad") is None and epg.parse_time("20261207180000+0100") == t("2026-12-07 17:00"), "time parsing")

# title search (voice: "put on the Hawks game")
check(epg.title_words("NHL Hockey: Hawks at Bruins \u1d38\u1da6\u1d5b\u1d49") == ["nhl", "hockey", "hawks", "at", "bruins"], "title words")
check(epg.title_matches(["hawk"], "NHL Hockey: Hawks at Bruins") and not epg.title_matches(["hawks", "canadiens"], "NHL Hockey: Hawks at Bruins"), "prefix, all words")
G = epg.Guide(programmes={
    "msg": [(NOW - 600, NOW + 3000, "NHL Hockey: Hawks at Bruins"), (NOW + 3000, NOW + 6000, "Hawks Postgame")],
    "tsn": [(NOW + 7200, NOW + 9000, "NHL Hockey: Hawks at Bruins")],
    "old": [(NOW - 9000, NOW - 3600, "NHL Hockey: Hawks at Canadiens")],
    "far": [(NOW + 40 * 3600, NOW + 41 * 3600, "Hawks Classic")]})
hits = G.search(["hawks", "bruins"], NOW, 26 * 3600)
check(sorted(k for k, *_ in hits) == ["msg", "tsn"], hits)
check([k for k, *_ in G.search(["hawks"], NOW, 26 * 3600)].count("far") == 0, "beyond the search window")
check(G.search([], NOW, 3600) == [], "no words, no hits")

# broken XML raises (the coordinator turns that into a warning, keeping the old guide)
try:
    read(GUIDE[:300] + b"<programme <<< broken")
    check(False, "broken XML accepted")
except Exception:
    check(True, "")
# 24/7 channels (reruns of one show) are skipped by the guide search, found by name instead
L = epg.loop_channel_title
check(L("24/7: Big Bang Theory") == "Big Bang Theory" and L("24/7 STAR WARS") == "STAR WARS", "24/7 prefix")
check(L("US: 24/7 Seinfeld") == "Seinfeld" and L("## 24/7 SITCOMS") == "SITCOMS" and L("24/7-Friends") == "Friends", "24/7 after a country prefix or marks")
check(L("CBS News 24/7") is None and L("US: CBS NEWS 24/7 HD") is None, "news channels ending in 24/7 aren't loops")
check(L("247 Sports") is None and L("24/70 x") is None and L("ESPN") is None, "not 24/7")
_u = epg.Guide(programmes={"a": [(NOW, NOW + 10, "A"), (NOW + 10, NOW + 100, "B")], "b": [(NOW, NOW + 200, "C")], "c": [(NOW, NOW + 9000, "Long")], "d": []})
check(_u.until() == NOW + 200 and epg.Guide().until() is None, "until = median last end (one long guide doesn't count; empty = None)")
# ---------------------------------------------------------------- live and replays
TAG = "\u1d38\u1da6\u1d5b\u1d49"
live, game, air = epg.is_live, epg.is_game, epg.airing
check(live(f"NHL Hockey: Hawks at Kings  {TAG}") and live("Live: Hawks at Kings") and live("Hawks at Kings (Live)")
      and live("NHL Hockey: Hawks at Kings LIVE"), "live marks: tag, Live: prefix, (Live), LIVE in capitals")
check(not live("Live with Kelly and Mark") and not live("NFL Live") and not live("HAWKS AT KINGS LIVE") and not live("Alive and Well"),
      "not live: show names, an all-capitals title, words containing live")
for t in ("NHL Hockey : Hawks at Kings", "MLS | Harbor FC vs Springfield United", "Boxing : 2018: Ace vs. Bolt",
          "Lacrosse Championship -- Springfield vs. Harbor City", "Premier League: Harbor v. Springfield"):
    check(game(t), f"game: {t}")
for t in ("Channel 2 News at Noon", "KAKE News: First at 3:00", "Local News @ 5pm", "Pro vs. Joe : Canals", "Batman Ninja vs. Yakuza League",
          "Gnarls Barkley: Live at Roskilde", "NFL | 01 - TNF 8:15pm Ravens at Bengals", "Hawks vs Kings @ Dec 31 3:00 PM :NBA 04",
          "Live in 3 hours: BOS @ CHI", "Next Game: Hawks @ Kings", "Cooking: Dinner at Eight", "Hawks at Kings"):
    check(not game(t), f"not a game: {t}")
check(air(f"NHL Hockey: Hawks at Kings {TAG}", False) == "live", "a live mark is live anywhere")
check(air("NHL Hockey: Hawks at Kings", True) == "replay", "unmarked game on a channel that marks live airings: replay")
check(air("NHL Hockey: Hawks at Kings", False) is None, "unmarked game on a channel without live marks: can't tell")
check(air("Hockey Classic: Hawks at Kings", False) == "replay" and air("Hockey Rewind: Hawks at Kings", False) == "replay", "classic / rewind: replay anywhere")
check(air("Evening Movie", True) is None and air("NHL Tonight", True) is None, "not a game: nothing")
_g = epg.Guide(programmes={
    "metro": [(NOW, NOW + 3600, "NHL Hockey: Hawks at Kings"), (NOW + 3600, NOW + 7200, f"NHL Hockey: Hawks at Bears {TAG}")],
    "plain": [(NOW, NOW + 3600, "NHL Hockey: Hawks at Kings")],
})
check(_g.live_keys == {"metro"}, "channels that mark live airings")
check(_g.air("metro", "NHL Hockey: Hawks at Kings") == "replay" and _g.air("plain", "NHL Hockey: Hawks at Kings") is None
      and _g.air(None, "NHL Hockey: Hawks at Kings") is None, "per channel")
check(_g.programme("metro", NOW, NOW + 3600, "NHL Hockey: Hawks at Kings") == {"title": "NHL Hockey: Hawks at Kings", "start": NOW, "end": NOW + 3600, "air": "replay"}
      and "air" not in _g.programme("plain", NOW, NOW + 3600, "NHL Hockey: Hawks at Kings"), "programme dicts carry air only when known")
_g.merge(epg.Guide(programmes={"plain2": [(NOW, NOW + 60, f"x {TAG}")]}))
check("plain2" in _g.live_keys, "merge forgets the worked-out set")
check("_live_keys" not in _g.as_dict(), "not saved in the cache")
gr = epg.game_rank
check(gr({"title": "NHL Hockey: Hawks at Kings", "air": "live"}) == 0 and gr({"title": "NHL Hockey: Hawks at Kings"}) == 1
      and gr({"title": "NHL Hockey: Hawks at Kings", "air": "replay"}) == 2 and gr({"title": "Hawks Post Game"}) == 2
      and gr({"title": "SportsCenter", "air": "live"}) == 2, "search order: live game, unmarked game, the rest")
lt = epg.live_title
check(lt(f"College Football : Bowl: Springfield vs. Harbor City {TAG}") == "Live: College Football : Bowl: Springfield vs. Harbor City"
      and lt(f"{TAG} First Take") == "Live: First Take" and lt("Hawks at Kings [Live]") == "Live: Hawks at Kings"
      and lt("Live: Hawks at Kings") == "Live: Hawks at Kings" and lt("Live | Hawks at Kings") == "Live | Hawks at Kings"
      and lt(f"Live Racing! Coast to Coast  {TAG}") == "Live Racing! Coast to Coast"
      and lt("Hawks at Kings") == "Hawks at Kings" and lt("Live with Kelly") == "Live with Kelly" and lt(TAG) == TAG,
      "live_title: tag / (Live) / [Live] -> 'Live: ' in front; marked-in-front, unmarked and tag-only titles unchanged")
print(f"epg: {ok} checks passed")
