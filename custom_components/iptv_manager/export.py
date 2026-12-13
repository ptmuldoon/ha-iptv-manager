"""The playlist and guide as files for IPTV apps (no Home Assistant imports).

`build_m3u` writes the whole playlist: every group, in the order apps list them
(`Playlist.category_order`), each group's channels in playlist order. So an app that reads
it numbers groups and places exactly as IPTV Manager counts them when it tunes by place in
group (TiviMate, Nobuffr, iMPlayer), and `tvg-chno` keeps the playlist numbers for apps
that tune by number. The stream links are the provider's (they carry an Xtream login): the
file is only served behind a secret link, never logged.

`build_xmltv` writes IPTV Manager's cached guide (titles and times; the guide holds the
channels the playlist shows, about 30 hours).
"""

from __future__ import annotations

from datetime import datetime, timezone
from xml.sax.saxutils import escape

from .epg import Guide
from .models import Channel, Playlist


def _one_line(value: str) -> str:
    """The text on one line; everything else kept as is (apps and IPTV Manager compare
    names exactly: a squeezed double space would rename a group)."""
    return value.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")


def _attr(value: str | int | None) -> str:
    """An M3U attribute value: no double quotes or line breaks inside."""
    return _one_line(str(value or "")).replace('"', "'")


def export_order(playlist: Playlist) -> list[Channel]:
    """The channels grouped in category order, playlist order inside each group."""
    by_group: dict[str, list[Channel]] = {}
    for ch in playlist.channels:
        by_group.setdefault(ch.group, []).append(ch)
    return [ch for group in playlist.category_order() for ch in by_group.get(group, [])]


def build_m3u(playlist: Playlist, guide: Guide | None = None, guide_link: str | None = None) -> str:
    """The playlist as an extended M3U file."""
    header = "#EXTM3U"
    if guide_link:
        header += f' url-tvg="{_attr(guide_link)}" x-tvg-url="{_attr(guide_link)}"'
    lines = [header]
    for ch in export_order(playlist):
        tvg_id = (guide.channel_key(ch.tvg_id, ch.name) if guide is not None else None) or ch.tvg_id
        attrs = [
            f'tvg-id="{_attr(tvg_id)}"',
            f'tvg-name="{_attr(ch.name)}"',
            f'tvg-chno="{ch.number}"',
        ]
        if ch.logo:
            attrs.append(f'tvg-logo="{_attr(ch.logo)}"')
        attrs.append(f'group-title="{_attr(ch.group)}"')
        lines.append(f"#EXTINF:-1 {' '.join(attrs)},{_one_line(ch.name)}")
        lines.append(ch.url)
    return "\n".join(lines) + "\n"


def _xmltv_time(stamp: float) -> str:
    return datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y%m%d%H%M%S +0000")


def build_xmltv(playlist: Playlist, guide: Guide) -> str:
    """The guide channels the playlist uses, with their programmes, as an XMLTV file."""
    names: dict[str, str] = {}
    for ch in export_order(playlist):
        key = guide.channel_key(ch.tvg_id, ch.name)
        if key is not None and guide.programmes.get(key):
            names.setdefault(key, ch.name)
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<tv generator-info-name="IPTV Manager">']
    for key, name in names.items():
        out.append(
            f'  <channel id="{escape(key, {chr(34): "&quot;"})}">'  # chr(34) = "
            f"<display-name>{escape(name)}</display-name></channel>"
        )
    for key in names:
        cid = escape(key, {'"': "&quot;"})
        for start, end, title in guide.programmes[key]:
            out.append(
                f'  <programme start="{_xmltv_time(start)}" stop="{_xmltv_time(end)}" channel="{cid}">'
                f"<title>{escape(title)}</title></programme>"
            )
    out.append("</tv>")
    return "\n".join(out) + "\n"
