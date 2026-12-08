"""Programme guides (XMLTV) for M3U playlists. No Home Assistant imports.

An XMLTV file lists <channel id="..."><display-name>...</display-name></channel> and
<programme channel="..." start="20261207180000 +0000" stop="..."><title>...</title></programme>.
Full guides can be hundreds of MB, so XmltvReader is fed the download chunk by chunk
(gzip is unpacked on the fly), forgets each element once read, and keeps only:
- channels the playlist has (by tvg-id, else by display name), and
- programmes overlapping the time window (now until about a day ahead).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import re
from typing import Any
import xml.etree.ElementTree as ET
import zlib

MAX_PER_CHANNEL = 400  # about a week of half-hour programmes

_NAME_JUNK_RE = re.compile(r"[^0-9a-z]+")
# Looser second try: "US: ESPN FHD (720p)" and "ESPN" both become "espn".
_BRACKETS_RE = re.compile(r"[(\[{][^)\]}]*[)\]}]")
_PREFIX_RE = re.compile(r"^\s*[a-z]{2,3}\s*[:|]\s*")
_QUALITY_RE = re.compile(r"\b(?:uhd|fhd|hd|sd|4k|8k|hevc|h265|\d{3,4}p)\b")
_TVG_URL_RE = re.compile(r'\b(?:url-tvg|x-tvg-url)\s*=\s*"([^"]*)"', re.IGNORECASE)
_OFFSET_RE = re.compile(r"([+-])(\d{2}):?(\d{2})")


def norm_name(name: str) -> str:
    """Channel name for matching: lower case, letters and digits only."""
    return _NAME_JUNK_RE.sub("", name.casefold())


def loose_name(name: str) -> str:
    """Channel name without brackets, a country prefix or quality tags, for a second try."""
    text = _BRACKETS_RE.sub(" ", name.casefold())
    text = _PREFIX_RE.sub("", text)
    return _NAME_JUNK_RE.sub("", _QUALITY_RE.sub(" ", text))


# A 24/7 channel loops one show or film series ("24/7: Big Bang Theory", "US: 24/7 Seinfeld").
# Its guide repeats episode titles ("Monday Night Football" is a How I Met Your Mother
# episode), so the guide search skips it; it's found by its name instead.
_LOOP_RE = re.compile(r"^[\s#]*(?:[a-z]{2,6}\s*[:|]\s*)?24\s*/\s*7(?![0-9a-z])\s*[:|-]?\s*", re.IGNORECASE)


def loop_channel_title(name: str) -> str | None:
    """The show of a 24/7 channel ("24/7: Big Bang Theory" -> "Big Bang Theory"), else None.
    News channels named "CBS News 24/7" aren't 24/7 loops."""
    m = _LOOP_RE.match(name)
    return name[m.end():] if m else None


_WORD_RE = re.compile(r"[0-9a-z]+")


def title_words(text: str) -> list[str]:
    """Words of a title or spoken request, lower case, letters and digits only."""
    return _WORD_RE.findall(text.casefold())


def title_matches(query_words: list[str], title: str) -> bool:
    """Every query word starts a word of the title ("sabre" matches "Sabres")."""
    words = title_words(title)
    return bool(query_words) and all(any(w.startswith(q) for w in words) for q in query_words)


def norm_id(tvg_id: str) -> str:
    return tvg_id.strip().casefold()


def header_epg_urls(text: str) -> list[str]:
    """Guide links named in an M3U's #EXTM3U line (url-tvg / x-tvg-url, comma separated)."""
    for line in text.splitlines()[:5]:
        line = line.strip().lstrip("﻿")
        if line.startswith("#EXTM3U"):
            urls: list[str] = []
            for value in _TVG_URL_RE.findall(line):
                urls.extend(u.strip() for u in value.split(",") if u.strip())
            return list(dict.fromkeys(urls))
        if line:
            break
    return []


def split_urls(value: str | None) -> list[str]:
    """Guide links typed in the settings (comma or new line separated)."""
    return [u.strip() for u in re.split(r"[,\s]+", value or "") if u.strip()]


def parse_time(value: str | None) -> float | None:
    """XMLTV time '20261207180000 +0000' -> unix time (no offset = UTC)."""
    if not value:
        return None
    value = value.strip()
    try:
        when = datetime.strptime(value[:14], "%Y%m%d%H%M%S")
    except ValueError:
        return None
    offset = timezone.utc
    if match := _OFFSET_RE.search(value[14:]):
        sign = -1 if match.group(1) == "-" else 1
        offset = timezone(sign * timedelta(hours=int(match.group(2)), minutes=int(match.group(3))))
    return when.replace(tzinfo=offset).timestamp()


@dataclass
class Guide:
    """The part of one or more XMLTV files that matters for a playlist."""

    # guide channel id (as written) -> [(start, end, title)], sorted by start
    programmes: dict[str, list[tuple[float, float, str]]] = field(default_factory=dict)
    by_id: dict[str, str] = field(default_factory=dict)  # norm_id(id) -> id
    by_name: dict[str, str] = field(default_factory=dict)  # norm_name(display name) -> id
    by_loose: dict[str, str] = field(default_factory=dict)  # loose_name(display name) -> id

    def channel_key(self, tvg_id: str | None, name: str) -> str | None:
        """The guide channel for a playlist channel: by tvg-id, else by name."""
        if tvg_id and (key := self.by_id.get(norm_id(tvg_id))) is not None:
            return key
        if (key := self.by_name.get(norm_name(name))) is not None:
            return key
        loose = loose_name(name)
        return self.by_loose.get(loose) if loose else None

    def upcoming(self, tvg_id: str | None, name: str, now: float, limit: int = 3) -> list[dict[str, Any]]:
        """Current and next programmes ([{title, start, end}]) of a playlist channel."""
        key = self.channel_key(tvg_id, name)
        if key is None:
            return []
        return [
            {"title": title, "start": start, "end": end}
            for start, end, title in self.programmes.get(key, [])
            if end > now
        ][:limit]

    def search(self, query_words: list[str], now: float, ahead: float) -> list[tuple[str, float, float, str]]:
        """Programs whose title has every query word, on now or starting within `ahead`
        seconds: [(guide channel, start, end, title)]."""
        found: list[tuple[str, float, float, str]] = []
        if not query_words:
            return found
        for key, items in self.programmes.items():
            for start, end, title in items:
                if end <= now or start > now + ahead:
                    continue
                if title_matches(query_words, title):
                    found.append((key, start, end, title))
        return found

    def merge(self, other: Guide) -> None:
        """Add another file's channels (the first file wins for a channel both have)."""
        for key, items in other.programmes.items():
            self.programmes.setdefault(key, items)
        for k, v in other.by_id.items():
            self.by_id.setdefault(k, v)
        for k, v in other.by_name.items():
            self.by_name.setdefault(k, v)
        for k, v in other.by_loose.items():
            self.by_loose.setdefault(k, v)

    @property
    def channel_count(self) -> int:
        return sum(1 for items in self.programmes.values() if items)

    def as_dict(self) -> dict[str, Any]:
        return {
            "programmes": {k: [list(p) for p in v] for k, v in self.programmes.items() if v},
            "by_id": self.by_id,
            "by_name": self.by_name,
            "by_loose": self.by_loose,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Guide:
        return cls(
            programmes={k: [(float(s), float(e), str(t)) for s, e, t in v] for k, v in data["programmes"].items()},
            by_id=dict(data.get("by_id", {})),
            by_name=dict(data.get("by_name", {})),
            by_loose=dict(data.get("by_loose", {})),
        )


class XmltvReader:
    """Reads an XMLTV file fed in chunks; result in .guide after close()."""

    def __init__(
        self,
        wanted_ids: Iterable[str],
        wanted_names: Iterable[str],
        start: float,
        end: float,
    ) -> None:
        self._ids = {norm_id(i) for i in wanted_ids if i}
        wanted_names = [n for n in wanted_names if n]
        self._names = {norm_name(n) for n in wanted_names} - {""}
        self._loose = {loose_name(n) for n in wanted_names} - {""}
        self._start = start
        self._end = end
        self._unzip: Any = None  # zlib decompressor, False for plain XML, None until known
        self._parser = ET.XMLPullParser(events=("start", "end"))
        self._root: ET.Element | None = None
        self._depth = 0
        self._keep: set[str] = set()
        self.guide = Guide()
        self.seen_channels = 0
        self.seen_programmes = 0

    def feed(self, data: bytes) -> None:
        if not data:
            return
        if self._unzip is None:
            # 1f 8b = gzip; wbits 47 also accepts a zlib stream
            self._unzip = zlib.decompressobj(47) if data[:2] == b"\x1f\x8b" else False
        if self._unzip:
            data = self._unzip.decompress(data)
        self._parser.feed(data)
        self._drain()

    def close(self) -> Guide:
        if self._unzip:
            self._parser.feed(self._unzip.flush())
        self._parser.close()
        self._drain()
        for key, items in self.guide.programmes.items():
            # Sorted, with repeated entries (same start and title) removed.
            self.guide.programmes[key] = sorted(set(items))[:MAX_PER_CHANNEL]
        return self.guide

    def _drain(self) -> None:
        for event, elem in self._parser.read_events():
            if event == "start":
                self._depth += 1
                if self._root is None:
                    self._root = elem
                continue
            self._depth -= 1
            if self._depth != 1:
                continue  # inner elements (title, display-name...) are read with their parent
            if elem.tag == "channel":
                self._channel(elem)
            elif elem.tag == "programme":
                self._programme(elem)
            # Drop everything read so far: memory stays flat however big the file is.
            if self._root is not None:
                self._root.clear()

    def _channel(self, elem: ET.Element) -> None:
        self.seen_channels += 1
        key = elem.get("id")
        if not key:
            return
        wanted = False
        if norm_id(key) in self._ids:
            self.guide.by_id.setdefault(norm_id(key), key)
            wanted = True
        for name_el in elem.findall("display-name"):
            name = norm_name(name_el.text or "")
            if name in self._names:
                self.guide.by_name.setdefault(name, key)
                wanted = True
            loose = loose_name(name_el.text or "")
            if loose in self._loose:
                self.guide.by_loose.setdefault(loose, key)
                wanted = True
        if wanted:
            self._keep.add(key)

    def _programme(self, elem: ET.Element) -> None:
        self.seen_programmes += 1
        key = elem.get("channel")
        if key not in self._keep:
            return
        start = parse_time(elem.get("start"))
        end = parse_time(elem.get("stop"))
        if start is None:
            return
        if end is None or end <= start:
            end = start + 1800
        if end <= self._start or start >= self._end:
            return
        title_el = elem.find("title")
        title = (title_el.text or "").strip() if title_el is not None else ""
        self.guide.programmes.setdefault(key, []).append((start, end, title or "Unknown"))
