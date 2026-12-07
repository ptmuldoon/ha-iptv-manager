"""Playlist data models and parsers (no Home Assistant imports, easy to unit test)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re
from typing import Any
from urllib.parse import quote

ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
VOD_MARKERS = ("/movie/", "/series/")
UNGROUPED = "Ungrouped"


@dataclass(slots=True, frozen=True)
class Channel:
    """A single live channel."""

    index: int
    number: int
    name: str
    url: str
    group: str = UNGROUPED
    logo: str | None = None
    tvg_id: str | None = None

    @property
    def is_hls(self) -> bool:
        """Return True when the stream is HLS."""
        return ".m3u8" in self.url.split("?", 1)[0].lower()

    @property
    def mime_type(self) -> str:
        """Best guess MIME type for the stream."""
        return "application/x-mpegURL" if self.is_hls else "video/mp2t"

    def as_dict(self) -> dict[str, Any]:
        """Serialize for storage."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Channel:
        """Deserialize from storage."""
        return cls(
            index=int(data["index"]),
            number=int(data["number"]),
            name=str(data["name"]),
            url=str(data["url"]),
            group=data.get("group") or UNGROUPED,
            logo=data.get("logo"),
            tvg_id=data.get("tvg_id"),
        )


@dataclass(slots=True)
class Playlist:
    """A parsed playlist."""

    channels: list[Channel]
    groups: list[str] = field(init=False)

    def __post_init__(self) -> None:
        self.groups = list(dict.fromkeys(ch.group for ch in self.channels))


# ------------------------------------------------------------------ filtering
# Category names usually start with a country / type tag: "USA | Movies", "US: News",
# "24/7 | Star Wars", "18+ | ...". Presets match on that tag.
_US_GROUP_RE = re.compile(r"^\W*(usa?|united states)\b", re.IGNORECASE)
_247_GROUP_RE = re.compile(r"^\W*24\s*/\s*7\b")
_ADULT_GROUP_RE = re.compile(r"^\W*(18\s*\+|xxx|adults?\b)|\U0001F51E|\bxxx\b", re.IGNORECASE)
# Hidden by default when no list has been saved yet: thousands of event / high-school feeds.
DEFAULT_HIDDEN_GROUP_RE = re.compile(r"\bNFHS\b|\bFlo Sports\b", re.IGNORECASE)


def is_adult_group(group: str) -> bool:
    """True for adult categories (18+, XXX, Adult, the 18+ emoji)."""
    return bool(_ADULT_GROUP_RE.search(group))


def preset_includes(preset: str, group: str) -> bool:
    """Whether a channel filter preset includes a category (before hidden/adult rules)."""
    if preset == "us":
        return bool(_US_GROUP_RE.match(group))
    if preset == "us_247":
        return bool(_US_GROUP_RE.match(group) or _247_GROUP_RE.match(group))
    return True


def default_hidden_groups(groups: list[str]) -> list[str]:
    """Categories hidden when the user hasn't saved a list of their own."""
    return [g for g in groups if DEFAULT_HIDDEN_GROUP_RE.search(g)]


def visible_groups(
    groups: list[str],
    preset: str,
    hidden: list[str] | None,
    hide_adult: bool,
    shown: list[str] | None = None,
    known: list[str] | None = None,
) -> list[str]:
    """Categories that pass the filter, in playlist order.

    shown / known: a saved category checklist. Categories in `known` (the list the
    user saw) are shown only if ticked (`shown`); categories the provider added since
    follow the preset rules. Without a checklist, the preset rules apply to all:
    preset, minus `hidden` (None = the defaults), minus adult when hide_adult.
    """
    hidden_set = set(default_hidden_groups(groups) if hidden is None else hidden)

    def by_rules(g: str) -> bool:
        return (
            g not in hidden_set
            and not (hide_adult and is_adult_group(g))
            and preset_includes(preset, g)
        )

    if shown is None:
        return [g for g in groups if by_rules(g)]
    shown_set = set(shown)
    known_set = set(known) if known is not None else shown_set
    return [g for g in groups if (g in shown_set if g in known_set else by_rules(g))]


def _parse_extinf(line: str) -> dict[str, Any]:
    """Parse an #EXTINF line into its attributes and title."""
    body = line[len("#EXTINF:") :]
    in_quotes = False
    split_at: int | None = None
    for pos, char in enumerate(body):
        if char == '"':
            in_quotes = not in_quotes
        elif char == "," and not in_quotes:
            split_at = pos
            break
    head, title = (body, "") if split_at is None else (body[:split_at], body[split_at + 1 :])
    attrs = {key.lower(): value for key, value in ATTR_RE.findall(head)}
    return {
        "name": title.strip() or attrs.get("tvg-name") or "Unknown",
        "group": attrs.get("group-title", "").strip(),
        "logo": attrs.get("tvg-logo") or None,
        "tvg_id": attrs.get("tvg-id") or None,
        "chno": attrs.get("tvg-chno") or attrs.get("channel-number"),
    }


def parse_m3u(text: str, live_only: bool = True) -> list[Channel]:
    """Parse M3U/M3U8 playlist text into channels."""
    channels: list[Channel] = []
    pending: dict[str, Any] | None = None

    for raw in text.splitlines():
        line = raw.strip().lstrip("﻿")
        if not line:
            continue
        if line.startswith("#EXTINF"):
            pending = _parse_extinf(line)
            continue
        if line.startswith("#EXTGRP:"):
            if pending is not None and not pending["group"]:
                pending["group"] = line[8:].strip()
            continue
        if line.startswith("#"):
            continue

        # A URL line.
        if pending is None:
            continue
        url = line
        info, pending = pending, None
        if live_only and any(marker in url for marker in VOD_MARKERS):
            continue

        chno = str(info["chno"] or "").strip()
        number = int(chno) if chno.isdigit() else len(channels) + 1
        channels.append(
            Channel(
                index=len(channels),
                number=number,
                name=info["name"],
                url=url,
                group=info["group"] or UNGROUPED,
                logo=info["logo"],
                tvg_id=info["tvg_id"],
            )
        )
    return channels


def build_xtream_channels(
    categories: list[dict[str, Any]],
    streams: list[dict[str, Any]],
    server: str,
    username: str,
    password: str,
    extension: str,
) -> list[Channel]:
    """Build channels from Xtream Codes API responses."""
    category_names = {
        str(cat.get("category_id")): str(cat.get("category_name") or UNGROUPED)
        for cat in categories or []
        if isinstance(cat, dict)
    }

    def sort_key(stream: dict[str, Any]) -> int:
        try:
            return int(stream.get("num") or 0)
        except (TypeError, ValueError):
            return 0

    user = quote(username, safe="")
    pwd = quote(password, safe="")
    channels: list[Channel] = []
    for stream in sorted((s for s in streams or [] if isinstance(s, dict)), key=sort_key):
        stream_id = stream.get("stream_id")
        if stream_id is None:
            continue
        num = sort_key(stream)
        channels.append(
            Channel(
                index=len(channels),
                number=num if num > 0 else len(channels) + 1,
                name=str(stream.get("name") or f"Channel {stream_id}").strip(),
                url=f"{server}/live/{user}/{pwd}/{stream_id}.{extension}",
                group=category_names.get(str(stream.get("category_id")), UNGROUPED),
                logo=stream.get("stream_icon") or None,
                tvg_id=stream.get("epg_channel_id") or None,
            )
        )
    return channels


_XTREAM_ID_RE = re.compile(r"/live/[^/?#]+/[^/?#]+/(\d+)(?:\.\w+)?(?:$|[?#])")


def xtream_stream_id(url: str) -> str | None:
    """The stream id in an Xtream live link (.../live/<user>/<pass>/<id>.ts), if it is one."""
    match = _XTREAM_ID_RE.search(url)
    return match.group(1) if match else None


def find_channel(channels: list[Channel], query: str) -> Channel | None:
    """Find the best channel match for a name or number."""
    query = query.strip()
    if not query or not channels:
        return None
    if query.isdigit():
        number = int(query)
        for ch in channels:
            if ch.number == number:
                return ch
    folded = query.casefold()
    for predicate in (
        lambda name: name == folded,
        lambda name: name.startswith(folded),
        lambda name: folded in name,
        lambda name: all(word in name for word in folded.split()),
    ):
        for ch in channels:
            if predicate(ch.name.casefold()):
                return ch
    return None


# A leading provider tag such as "US: ", "Amazon US: " or "WA | ".
_NAME_PREFIX_RE = re.compile(r"^[^:|]{1,30}[:|]\s*")


def _search_rank(name: str, query: str, words: list[str]) -> int | None:
    """How well a folded channel name matches a folded query (lower is better)."""
    if not all(w in name for w in words):
        return None
    bare = _NAME_PREFIX_RE.sub("", name, count=1)
    if name == query:
        return 0
    if bare == query:
        return 1
    if name.startswith(query + " ") or bare.startswith(query + " "):
        return 2
    if name.startswith(query) or bare.startswith(query):
        return 3
    if query in name:
        return 4
    return 5


def search_channels(channels: list[Channel], query: str, limit: int = 25) -> list[Channel]:
    """Return channels whose name contains every word of the query, best matches first.

    Ranking: exact name, exact name without a provider tag ("US: ESPN" for "espn"),
    starts with the query as a whole word ("ESPN 2", not "ESPN+ 01"), starts with it,
    contains it, then contains all its words. Ties keep playlist order.
    """
    folded = " ".join(query.casefold().split())
    words = folded.split()
    ranked = []
    for pos, ch in enumerate(channels):
        rank = _search_rank(ch.name.casefold(), folded, words)
        if rank is not None:
            ranked.append((rank, pos, ch))
    ranked.sort(key=lambda item: item[:2])
    return [ch for _, _, ch in ranked[:limit]]
