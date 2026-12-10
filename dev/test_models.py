"""Parser tests. Run: python dev/test_models.py (no Home Assistant needed)."""

import importlib.util
from pathlib import Path
import sys

_spec = importlib.util.spec_from_file_location(
    "models", Path(__file__).resolve().parents[1] / "custom_components" / "iptv_manager" / "models.py"
)
models = importlib.util.module_from_spec(_spec)
sys.modules["models"] = models
_spec.loader.exec_module(models)

SAMPLE = """﻿#EXTM3U x-tvg-url="http://epg.example/xml"
#EXTINF:-1 tvg-id="espn.us" tvg-name="ESPN" tvg-logo="http://logo/espn.png" group-title="Sports, US",ESPN HD
#EXTVLCOPT:http-user-agent=VLC
http://prov.tv/live/u/p/1.ts

#EXTINF:-1 tvg-chno="42" group-title="News",CNN, International
http://prov.tv/live/u/p/2.m3u8?token=a
#EXTINF:-1,No Group Channel
#EXTGRP:Misc
http://prov.tv/live/u/p/3.ts
#EXTINF:-1 group-title="Movies",Some Movie (2020)
http://prov.tv/movie/u/p/99.mkv
#EXTINF:-1 group-title="Sports, US",ESPN2
http://prov.tv/live/u/p/4.ts
"""


def test_parse():
    chans = models.parse_m3u(SAMPLE)
    assert [c.name for c in chans] == ["ESPN HD", "CNN, International", "No Group Channel", "ESPN2"]
    espn = chans[0]
    assert espn.group == "Sports, US" and espn.tvg_id == "espn.us" and espn.logo == "http://logo/espn.png"
    assert espn.number == 1 and espn.mime_type == "video/mp2t"
    assert chans[1].number == 42 and chans[1].is_hls
    assert chans[2].group == "Misc"
    assert [c.index for c in chans] == [0, 1, 2, 3]
    assert len(models.parse_m3u(SAMPLE, live_only=False)) == 5
    assert models.Playlist(chans).groups == ["Sports, US", "News", "Misc"]


def test_find():
    chans = models.parse_m3u(SAMPLE)
    assert models.find_channel(chans, "42").name == "CNN, International"
    assert models.find_channel(chans, "espn2").name == "ESPN2"
    assert models.find_channel(chans, "espn").name == "ESPN HD"  # prefix before contains
    assert models.find_channel(chans, "international").name == "CNN, International"
    assert models.find_channel(chans, "nope") is None
    # 2026-12-09: "espn" picked the first name starting with it, an ESPN+ event feed
    home = [models.Channel(i, n, name, f"http://x/{i}", "G") for i, (n, name) in enumerate(
        [(9837, "ESPN+ 01: Fairways of Life with Matt Adams"), (17128, "US: ESPN FHD"), (17132, "US: ESPN")])]
    assert models.find_channel(home, "espn").number == 17132
    assert models.find_channel(home, "espn fhd").number == 17128
    assert models.find_channel(home, "espn+ 01").number == 9837
    # 2026-12-09: "cnn" picked "Radio: CNN" (SiriusXM), earlier in the playlist than US: CNN
    news = [models.Channel(i, n, name, f"http://x/{i}", g) for i, (n, name, g) in enumerate(
        [(12782, "Radio: ESPN Radio", "USA | SiriusXM"), (12817, "Radio: CNN", "USA | SiriusXM"),
         (13000, "CNN Talk", "Talk Radio"), (15384, "US: CNN", "USA | News"), (17132, "US: ESPN", "USA | Sports")])]
    assert models.find_channel(news, "cnn").number == 15384
    assert models.find_channel(news, "espn").number == 17132
    assert models.find_channel(news, "espn radio").number == 12782
    assert models.find_channel(news, "cnn talk").number == 13000  # a better match still wins
    assert [c.number for c in models.search_channels(news, "cnn")] == [15384, 12817, 13000]
    assert models.is_radio(news[0]) and models.is_radio(news[2]) and not models.is_radio(news[3])
    assert not models.is_radio(models.Channel(0, 1, "Radiohead Live", "http://x", "Music"))
    assert not models.is_radio(models.Channel(0, 1, "Radio-Canada Télé", "http://x", "CA | ICI Radio-Canada"))
    assert models.is_radio(models.Channel(0, 1, "107.7 2day FM", "http://x", "CA | Radio Canada 🎵"))
    assert [c.name for c in models.search_channels(chans, "espn")] == ["ESPN HD", "ESPN2"]


def test_search_ranking():
    def ch(i, name):
        return models.Channel(index=i, number=i + 1, name=name, url=f"http://x/{i}")

    chans = [ch(i, f"ESPN+ {i:02d}: Some Event") for i in range(40)] + [
        ch(40, "US: ESPN FHD"),
        ch(41, "US: ESPN"),
        ch(42, "US: ESPN 2"),
        ch(43, "Disney+ Events: ESPN's Game"),
    ]
    names = [c.name for c in models.search_channels(chans, "ESPN", limit=4)]
    assert names == ["US: ESPN", "US: ESPN FHD", "US: ESPN 2", "ESPN+ 00: Some Event"], names
    assert models.search_channels(chans, "us: espn 2", limit=1)[0].name == "US: ESPN 2"
    assert models.search_channels(chans, "nope") == []


def test_filter():
    groups = ["USA | Movies", "US: News", "USA | NFHS Network", "USA | Flo Sports", "USA | Flo Hockey",
              "24/7 | Star Wars", "UK | Sky", "18+ | Adult Time \U0001F51E", "USA | XXX", "Australia",
              "Russia", "Ungrouped"]
    assert models.visible_groups(groups, "all", [], False) == groups
    assert models.visible_groups(groups, "us", None, True) == ["USA | Movies", "US: News", "USA | Flo Hockey"]
    assert models.visible_groups(groups, "us_247", None, True) == [
        "USA | Movies", "US: News", "USA | Flo Hockey", "24/7 | Star Wars"]
    # A saved list replaces the defaults (here: NFHS shown again, UK hidden).
    assert models.visible_groups(groups, "all", ["UK | Sky"], False) == [g for g in groups if g != "UK | Sky"]
    assert "USA | NFHS Network" in models.visible_groups(groups, "us", [], True)
    assert models.default_hidden_groups(groups) == ["USA | NFHS Network", "USA | Flo Sports"]
    assert not models.is_adult_group("USA | Adult Swim")  # "Adult" only counts as the leading tag
    assert models.is_adult_group("Adults Only") and not models.is_adult_group("USA | Movies")
    # Checklist: ticked categories show; a category added later follows the preset.
    known = list(groups)  # every category the checklist listed
    shown = ["US: News", "UK | Sky"]
    assert models.visible_groups(groups + ["USA | New One"], "us", None, True, shown, known) == [
        "US: News", "UK | Sky", "USA | New One"]
    assert models.visible_groups(groups, "all", None, False, [], groups) == []


def test_xtream():
    cats = [{"category_id": "5", "category_name": "Sports"}]
    streams = [
        {"num": 2, "name": "B", "stream_id": 20, "category_id": "5", "stream_icon": ""},
        {"num": 1, "name": "A", "stream_id": 10, "category_id": "9", "epg_channel_id": "a.us"},
        {"num": 3, "name": "NoId"},
    ]
    chans = models.build_xtream_channels(cats, streams, "http://s:8080", "us er", "p@ss", "m3u8")
    assert [c.name for c in chans] == ["A", "B"]
    assert chans[0].url == "http://s:8080/live/us%20er/p%40ss/10.m3u8"
    assert chans[0].group == "Ungrouped" and chans[1].group == "Sports"
    assert chans[1].logo is None and chans[0].tvg_id == "a.us"


def test_app_numbers():
    parse = models.parse_app_numbers
    text = "NY | Buffalo | NBC WGRZ = 2\n\n# locals\n  16268=7  \nUS: CNN (Backup) = 1234"
    nums = parse(text)
    assert nums == {"NY | Buffalo | NBC WGRZ": 2, "16268": 7, "US: CNN (Backup)": 1234}, nums
    assert parse("") == {} and parse(None) == {}
    for bad in ("WGRZ", "WGRZ = two", "= 5", "WGRZ = 0", "WGRZ = 1234567"):
        assert parse(bad) is None, bad
    assert parse("A = B = 3") == {"A = B": 3}  # the last = splits
    assert parse(models.format_app_numbers(nums)) == nums
    ch = lambda n, name: models.Channel(index=0, number=n, name=name, url="u", group="g")
    assert models.app_number(nums, ch(16025, "ny | buffalo | nbc wgrz")) == 2  # any case
    assert models.app_number(nums, ch(16268, "NY | Buffalo | ABC 7 WKBW")) == 7  # by number
    assert models.app_number(nums, ch(17132, "US: ESPN")) is None
    assert models.app_number(None, ch(1, "x")) is None and models.app_number({}, ch(1, "x")) is None


def test_roundtrip():
    ch = models.parse_m3u(SAMPLE)[0]
    assert models.Channel.from_dict(ch.as_dict()) == ch


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
