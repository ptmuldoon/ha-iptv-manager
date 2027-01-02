"""The guide's filters: On now, Live and Sports (the guide card and the Guide tab).

No Home Assistant imports (tested on its own). Live and Sports pick programs by title: the
provider's live marks, and games, leagues and sports shows. With both, a program must be
both. On now keeps the channels whose (matching) program is on now.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
import re
from typing import Any

from .epg import Guide, is_game, is_live, is_not_airing, loop_channel_title, loose_name

FILTER_NOW = "now"
FILTER_LIVE = "live"
FILTER_SPORTS = "sports"
FILTERS = (FILTER_NOW, FILTER_LIVE, FILTER_SPORTS)
FILTER_AHEAD = 26 * 3600  # s: how far ahead a program counts, as in the program search

_SPORTS_RE = re.compile(
    r"\b(?:hockey|football|basketball|baseball|softball|soccer|futbol|f\u00fatbol|rugby|cricket|lacrosse|volleyball"
    r"|tennis|golf|nhl|nba|nfl|mlb|wnba|mls|pwhl|ahl|cfl|ncaa[a-z]*|nascar|indycar|formula (?:1|one)|motogp|ufc|mma"
    r"|racing|game ?day|boxing|wrestling|wwe|aew|pga|lpga|atp|wta|uefa|fifa|olympics?|premier league|la ?liga|bundesliga|serie a"
    r"|sports?(?:center|centre|net)?)\b",
    re.IGNORECASE,
)
# A countdown to something later, even when it says LIVE ("Upcoming (...: Primetime LIVE)")
_LATER_RE = re.compile(r"^\W*(?:upcoming\b|coming up\b|next game\b|live in \d)", re.IGNORECASE)
# An event channel with nothing on ("MLB 13 :", "US: MLB ... RAW", "NO EVENT STREAMING"), and
# an episode of a series that mentions a sport ("S2.E13 - Any Sport in a Storm")
_IDLE_RE = re.compile(r"\bno event\b|^\W*[A-Z]{2}\s*:\s|^S\d+\.?E\d+\b", re.IGNORECASE)


def is_live_now(title: str) -> bool:
    """A live airing, by the provider's mark in the title."""
    return is_live(title) and not _LATER_RE.search(title)


def is_sports(title: str) -> bool:
    """A game or a sports show, by its title."""
    if _LATER_RE.search(title):
        return False
    if is_game(title):
        return True
    if not _SPORTS_RE.search(title) or _IDLE_RE.search(title):
        return False
    if is_live(title):
        return True
    if is_not_airing(title):
        return False
    # "MLB 13 :", "NHL | 07 -": a league and a number only
    return not re.search(r"\d", title) or bool(re.search(r"[^\W\d_]", _SPORTS_RE.sub(" ", title)))


def program_test(filters: Iterable[str]) -> Callable[[str], bool] | None:
    """A test for titles that Live and Sports let through, or None when neither is on."""
    tests = [t for name, t in ((FILTER_LIVE, is_live_now), (FILTER_SPORTS, is_sports)) if name in filters]
    return (lambda title: all(t(title) for t in tests)) if tests else None


def matching_programmes(guide: Guide, filters: Iterable[str]) -> dict[str, list[tuple[float, float, str]]]:
    """Guide channel -> its programs the filters let through. Worked out once per guide and
    combination (every title is read: call it from the executor)."""
    kinds = tuple(f for f in (FILTER_LIVE, FILTER_SPORTS) if f in filters)
    if not kinds:
        return guide.programmes
    if (known := guide.filtered.get(kinds)) is not None:
        return known
    test, seen = program_test(kinds), {}
    found: dict[str, list[tuple[float, float, str]]] = {}
    for key, items in guide.programmes.items():
        for item in items:
            title = item[2]
            if title not in seen:
                seen[title] = test(title)
            if seen[title]:
                found.setdefault(key, []).append(item)
    guide.filtered[kinds] = found
    return found


def filter_channels(
    guide: Guide, channels: list, filters: Iterable[str], at: float
) -> list:
    """The channels with a program the filters let through: on at `at` (On now), else on or
    starting within FILTER_AHEAD. With Live or Sports: 24/7 channels are left out, and the
    channels come in the order of their first match (on first, then starting soonest)."""
    filters = set(filters)
    kinds = filters - {FILTER_NOW}
    programmes = matching_programmes(guide, filters)
    until = at if FILTER_NOW in filters else at + FILTER_AHEAD
    found = []
    for ch in channels:
        key = guide.channel_key(ch.tvg_id, ch.name)
        items = programmes.get(key) if key is not None else None
        if not items or (kinds and loop_channel_title(ch.name) is not None):
            continue
        own = loose_name(ch.name)  # a channel whose guide only repeats its name
        first = next((s for s, e, t in items if e > at and s <= until and not (kinds and loose_name(t) == own)), None)
        if first is not None:
            found.append((max(first, at) if kinds else 0, ch))
    found.sort(key=lambda f: f[0])  # stable: the category's order among equals
    return [ch for _, ch in found]


def mark_matches(rows: list[dict[str, Any]], filters: Iterable[str]) -> None:
    """`match` on the rows' programs that Live and Sports let through (the card fades the others)."""
    if (test := program_test(filters)) is None:
        return
    for row in rows:
        for p in row["programmes"]:
            if test(p["title"]):
                p["match"] = True
