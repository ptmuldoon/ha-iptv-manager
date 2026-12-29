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
    # The provider's category order (Xtream get_live_categories); empty for M3U.
    categories: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.groups = list(dict.fromkeys(ch.group for ch in self.channels))

    def category_order(self) -> list[str]:
        """Groups in the order apps list them: the provider's category order, then any group
        it doesn't name, in playlist order. Categories without channels are left out."""
        have = set(self.groups)
        order = [c for c in dict.fromkeys(self.categories) if c in have]
        listed = set(order)
        return order + [g for g in self.groups if g not in listed]

    def position_in_group(self, channel: Channel) -> int | None:
        """1-based place of the channel inside its group, in playlist (channel number) order:
        the number apps such as iMPlayer show and accept for it."""
        place = 0
        for ch in self.channels:
            if ch.group == channel.group:
                place += 1
                if ch.index == channel.index:
                    return place
        return None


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


# ------------------------------------------------------------- category page
# The sidebar page (panel.js) sorts and hides categories. The order is for display only
# (dropdowns, card, media browser): tuning counts categories in the provider's order
# (Playlist.category_order) because the apps list them that way.
GROUP_ORDER_KEY = "group_order"  # = const.CONF_GROUP_ORDER: {category: sort number}
GROUP_ORDER_MAX = 99999


def _sort_number(value: Any) -> int | None:
    """A saved or sent sort number, or None (blank / not a whole number in range)."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 0 <= value <= GROUP_ORDER_MAX else None


def ordered_groups(groups: list[str], order: dict[str, Any] | None) -> list[str]:
    """`groups` in the user's order: numbered categories first (by number; equal numbers
    keep their order in `groups`), then the rest in their order in `groups`."""
    if not order:
        return list(groups)
    numbered: list[tuple[int, int, str]] = []
    rest: list[str] = []
    for i, group in enumerate(groups):
        number = _sort_number(order.get(group))
        if number is None:
            rest.append(group)
        else:
            numbered.append((number, i, group))
    return [g for _n, _i, g in sorted(numbered)] + rest


def category_rows(
    groups: list[str],
    counts: dict[str, int],
    visible: list[str],
    settings: dict[str, Any],
) -> list[dict[str, Any]]:
    """Rows for the category page: every category of the playlist with its channel
    count, whether it's visible, its sort number, and flags. Visible categories first
    (the user's order), hidden ones last (numbered first, then the blanks A to Z)."""
    order = settings.get(GROUP_ORDER_KEY) or {}
    shown = set(visible)
    known = settings.get("known_groups")
    has_checklist = settings.get("shown_groups") is not None and known is not None
    known_set = set(known or [])
    index = {group: i for i, group in enumerate(groups)}
    return [
        {
            "name": group,
            "index": index[group],  # place in the playlist's order (ties and blanks sort by it)
            "channels": counts.get(group, 0),
            "shown": group in shown,
            "sort": _sort_number(order.get(group)),
            "adult": is_adult_group(group),
            "new": has_checklist and group not in known_set,
        }
        for group in ordered_groups([g for g in groups if g in shown], order)
        # Hidden ones (shown nowhere else): numbered first, then the blanks A to Z.
        + ordered_groups(sorted((g for g in groups if g not in shown), key=str.casefold), order)
    ]


FAVORITES_MAX = 500


def clean_favorites(names: list[Any]) -> list[str]:
    """A favorites list as saved: channel names (exactly as written), no blanks or repeats,
    in the given order, at most FAVORITES_MAX."""
    out: list[str] = []
    seen: set[str] = set()
    for name in names:
        if isinstance(name, str) and name.strip() and name not in seen:
            seen.add(name)
            out.append(name)
    return out[:FAVORITES_MAX]


def checklist_update(
    settings: dict[str, Any],
    names: list[str],
    shown: list[str],
    order: dict[str, Any],
) -> dict[str, Any]:
    """Playlist settings after the category page is saved.

    `names`: every category the page listed (the playlist's categories now); `shown`: the
    ticked ones; `order`: {category: sort number}, blank ones left out. Categories missing
    from the playlist right now (a provider hiccup) keep their saved tick and number.
    With "Hide adult categories" on, adult categories stay hidden.
    """
    data = dict(settings)
    listed = set(names)
    lock_adult = bool(settings.get("hide_adult"))
    ticked = set(shown)
    data["shown_groups"] = [
        g for g in names if g in ticked and not (lock_adult and is_adult_group(g))
    ] + [g for g in settings.get("shown_groups") or [] if g not in listed]
    data["known_groups"] = list(names) + [
        g for g in settings.get("known_groups") or [] if g not in listed
    ]
    data.pop("hidden_groups", None)  # replaced by the checklist
    data.setdefault("channel_filter", "all")
    merged = {
        g: n
        for g, n in (settings.get(GROUP_ORDER_KEY) or {}).items()
        if g not in listed and _sort_number(n) is not None
    }
    for group in names:
        number = _sort_number(order.get(group))
        if number is not None:
            merged[group] = number
    if merged:
        data[GROUP_ORDER_KEY] = merged
    else:
        data.pop(GROUP_ORDER_KEY, None)
    return data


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


def category_names(categories: list[Any]) -> list[str]:
    """Category names of an Xtream get_live_categories reply, in the provider's order."""
    return [
        str(cat.get("category_name") or UNGROUPED)
        for cat in categories or []
        if isinstance(cat, dict)
    ]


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
    # The search ranking: "espn" is "US: ESPN" (exact once the provider tag is off), not
    # the first name that merely starts with it ("ESPN+ 01: Fairways of Life ...").
    found = search_channels(channels, query, 1)
    return found[0] if found else None


# A leading provider tag such as "US: ", "Amazon US: " or "WA | ".
_NAME_PREFIX_RE = re.compile(r"^[^:|]{1,30}[:|]\s*")


# Audio-only channels: "Radio: CNN", or a radio / SiriusXM category. They lose ties to TV.
# "Radio-Canada" is a TV network (ICI Radio-Canada Télé), not radio.
_RADIO_NAME_RE = re.compile(r"^\W*radio\b(?!-canada)", re.IGNORECASE)
_RADIO_GROUP_RE = re.compile(r"\bradio\b(?!-canada)|\bsirius\s*xm\b", re.IGNORECASE)


def is_radio(channel: Channel) -> bool:
    """True for audio-only channels (radio name tag, radio or SiriusXM category)."""
    return bool(_RADIO_NAME_RE.match(channel.name) or _RADIO_GROUP_RE.search(channel.group))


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
    contains it, then contains all its words. In a tie a TV channel beats a radio one
    ("US: CNN" before "Radio: CNN"), then playlist order.
    """
    folded = " ".join(query.casefold().split())
    words = folded.split()
    ranked = []
    for pos, ch in enumerate(channels):
        rank = _search_rank(ch.name.casefold(), folded, words)
        if rank is not None:
            ranked.append((rank, is_radio(ch), pos, ch))
    ranked.sort(key=lambda item: item[:3])
    return [item[3] for item in ranked[:limit]]


# ------------------------------------------------------- the app's own channel numbers
# Some apps let channels carry their own number instead of the playlist's (TvLok gives a
# channel copied into a custom group a number like 206 for ESPN), and then the playlist
# number no longer tunes it. A TV keeps those as {channel name or playlist number: number}.
_APP_NUMBER_LINE = re.compile(r"^(.+?)\s*=\s*(\d{1,6})\s*$")


def parse_app_numbers(text: str | None) -> dict[str, int] | None:
    """Lines "<channel name or playlist number> = <number in the app>" (blank lines and
    lines starting with # are skipped). None when a line doesn't read that way."""
    numbers: dict[str, int] = {}
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if (m := _APP_NUMBER_LINE.match(line)) is None or int(m.group(2)) == 0:
            return None
        numbers[m.group(1).strip()] = int(m.group(2))
    return numbers


def format_app_numbers(numbers: dict[str, int] | None) -> str:
    """The text a TV's app numbers are edited as."""
    return "\n".join(f"{key} = {number}" for key, number in (numbers or {}).items())


def app_number(numbers: dict[str, int] | None, channel: Channel) -> int | None:
    """The app's own number for the channel: matched by name (any case), else by number."""
    if not numbers:
        return None
    name = channel.name.casefold()
    for key, number in numbers.items():
        if key.casefold() == name:
            return number
    return numbers.get(str(channel.number))
