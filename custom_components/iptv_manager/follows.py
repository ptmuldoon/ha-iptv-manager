"""Following a team: its live games, found in the guide, become reminders or tunes at start.

No Home Assistant imports (tested on its own). The scheduler (scheduled.py) keeps the
follows, scans the guides every FOLLOW_SCAN seconds and after a follow is added, and adds
what `pick_games` returns as ordinary entries (source "follow"), so they show, fire and
cancel like any other. A game is added once: its key stays in the follow's `seen` until the
game is over, so cancelling one game doesn't bring it back.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from .epg import AIR_LIVE, AIR_REPLAY, is_game, is_sport_word, matchup, title_words

FOLLOW_MAX = 20           # follows kept at once
FOLLOW_SCAN = 1800        # s between guide scans
SOURCE_FOLLOW = "follow"  # entries a follow added
_LIVE_WORDS_RE = re.compile(r"^\W*live\s*[:|]|[(\[]\s*live\s*[)\]]", re.IGNORECASE)
_DROP = {"the", "a", "an"}
_EVENT = {"game", "games", "match", "matches", "play", "plays", "playing"}
_JOIN = {"at", "vs", "v", "versus", "and", "of", "no"}  # words that may come before a team name


def team_words(team: str) -> list[str]:
    """Words that name the team: "the Harbor City Hawks games" -> ["harbor", "city", "hawks"]."""
    words = title_words(team)
    while words and words[0] in _DROP:
        words = words[1:]
    while words and words[-1] in _EVENT:
        words = words[:-1]
    return words


def team_name(team: str) -> str:
    """How the team is shown and spoken: the words said, articles and "games" dropped."""
    keep = {w for w in team_words(team)}
    shown = " ".join(w for w in team.split() if title_words(w) and title_words(w)[0] in keep) or team.strip()
    # speech to text often gives lower case: "harbor city hawks" -> "Harbor City Hawks"
    return " ".join(w[:1].upper() + w[1:] for w in shown.split()) if shown == shown.lower() else shown


def search_word(team: str) -> str:
    """The word searched for in the guide: the team's last word that isn't a sport or league
    ("Harbor City Hawks" -> "hawks", "NHL Kings" -> "kings")."""
    words = team_words(team)
    names = [w for w in words if not is_sport_word(w)]
    return (names or words or [""])[-1]


def _same(word: str, said: str) -> bool:
    return word == said or word == said + "s" or said == word + "s" or word == said + "es"


def team_match(team: str, title: str) -> bool:
    """A game of this team: the title is a game, the team's name word (search_word) is in
    the matchup, and every sport or league word said is in the title ("NHL Kings" doesn't
    match an MLB game). The city alone needn't be there: titles often say "Hawks at Kings"."""
    words = team_words(team)
    name = search_word(team)
    if not name or not is_game(title):
        return False
    title_all = title_words(title)
    game = title_words(matchup(title))
    places = [i for i, w in enumerate(game) if _same(w, name)]
    if not places:
        return False
    # "Springfield Kings" isn't "Harbor Kings": with a city said, another word right
    # before the name rules the game out ("Kings at Hawks" and "Hawks at Springfield Kings" pass)
    said = set(words)
    if len([w for w in words if not is_sport_word(w)]) > 1 and all(
        i > 0 and game[i - 1] not in said and game[i - 1] not in _JOIN and not game[i - 1].isdigit() for i in places
    ):
        return False
    return all(any(_same(w, s) or w.startswith(s) for w in title_all) for s in words if is_sport_word(s))


def game_key(title: str) -> str:
    """The same game whatever the airing: marks, tags and "live" dropped, lower case."""
    plain = "".join(c for c in title if unicodedata.category(c) not in ("Lm", "Sk", "So", "Cf"))
    plain = _LIVE_WORDS_RE.sub(" ", plain)
    return " ".join(w for w in title_words(plain) if w != "live")


def prune_seen(seen: dict[str, float], now: float) -> dict[str, float]:
    """Keys of games that ended more than an hour ago are forgotten."""
    return {k: end for k, end in seen.items() if end > now - 3600}


def pick_games(follow: dict, hits: list[tuple[str, Any, dict]], now: float) -> list[tuple[str, dict]]:
    """[(game key, new entry)] for the follow's games not seen yet.

    `hits`: (playlist id, channel, programme) best first (the TV's active playlist first,
    then find_programs' order); channel has name and number. A game is one title; its airing
    is the first live one, else (channels that don't mark live airings) the first unmarked
    one. Replays are never picked (unless `live_only` is False, and then only when nothing
    else airs). A game whose airing has already started is skipped (and remembered)."""
    games: dict[str, list[tuple[str, Any, dict]]] = {}
    for hit in hits:
        program = hit[2]
        if program["end"] <= now or not team_match(follow["team"], program["title"]):
            continue
        games.setdefault(game_key(program["title"]), []).append(hit)
    seen = follow.get("seen") or {}
    found = []
    for key, airings in games.items():
        if key in seen:
            continue
        live = [h for h in airings if h[2].get("air") == AIR_LIVE]
        unmarked = [h for h in airings if h[2].get("air") is None]
        pool = live or unmarked or ([] if follow.get("live_only", True) else airings)
        if not pool:
            continue
        playlist_id, channel, program = min(pool, key=lambda h: h[2]["start"])  # min keeps the first of equals
        if program["start"] <= now:
            found.append((key, {}))  # on now: remembered, nothing set
            continue
        entry = {
            "player": follow["player"],
            "tv_group": follow.get("tv_group"),
            "players": list(follow.get("players") or [follow["player"]]),
            "target_name": follow.get("target_name"),
            "playlist_id": playlist_id,
            "channel": channel.name,
            "number": channel.number,
            "title": " ".join(str(program["title"]).split()) or channel.name,
            "start": program["start"],
            "end": program["end"],
            "user_id": follow.get("user_id"),
            "kind": follow["kind"],
            "source": SOURCE_FOLLOW,
            "follow_id": follow["id"],
            "follow_team": follow["team"],
        }
        if follow["kind"] == "remind":
            entry["before"] = follow.get("before", 5)
        found.append((key, entry))
    return sorted(found, key=lambda f: f[1].get("start", 0))


def same_follow(a: dict, b: dict) -> bool:
    """The same team followed the same way: a reminder for the same person, or a tune on
    the same TVs."""
    if a["kind"] != b["kind"] or not same_team(a["team"], b["team"]):
        return False
    if a["kind"] == "remind":
        return a.get("user_id") == b.get("user_id")
    return set(a.get("players") or [a["player"]]) == set(b.get("players") or [b["player"]])


def same_team(a: str, b: str) -> bool:
    """"Hawks" and "Harbor City Hawks" are the same team: the same name word, and one says
    everything the other does."""
    wa, wb = set(team_words(a)), set(team_words(b))
    return bool(wa and wb) and search_word(a) == search_word(b) and (wa <= wb or wb <= wa)


def find_follows(follows: list[dict], team: str) -> list[dict]:
    """Follows of the team said ("hawks" finds "Harbor City Hawks"; "harbor city" too)."""
    said = team_words(team)
    if not said:
        return []
    exact = [f for f in follows if team_words(f["team"]) == said]
    if exact:
        return exact
    return [f for f in follows if all(any(_same(w, s) for w in team_words(f["team"])) for s in said)]
