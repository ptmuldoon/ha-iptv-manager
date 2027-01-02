"""Is a channel's stream working at the provider? One short request from Home Assistant.

No Home Assistant imports. `async_probe` opens the stream, reads its first bytes and closes
it at once (one connection for about a second), and says:

- OK: video started (MPEG-TS, an HLS playlist, or other media bytes).
- DOWN: the provider answered, and there's no video: not found (404/410), a server error
  (5xx), a web page or text instead of video, an empty reply, or nothing within the wait.
- UNKNOWN: couldn't tell (the server can't be reached, refused this client, too many
  connections, ...). Callers tune anyway: only DOWN stops a tune.

Stream links hold the provider login: they're never logged or put in a reason.
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from dataclasses import dataclass
import time
from typing import Any

import aiohttp

OK = "ok"
DOWN = "down"
UNKNOWN = "unknown"

CONNECT_TIMEOUT = 5.0  # seconds to reach the server
FIRST_BYTES_WAIT = 8.0  # seconds for the first video bytes (working channels took 0.2-2 s)
READ_BYTES = 4096
TS_PACKET = 188

# Answers that don't mean the channel is down: the login, the client or the number of
# connections was refused (the app may still play it), or the server is rate-limiting.
_NOT_SURE = {401, 402, 403, 405, 406, 407, 429, 456, 458, 509}


@dataclass(frozen=True)
class Probe:
    state: str  # OK, DOWN or UNKNOWN
    reason: str  # short, for people ("not found (HTTP 404)"); never holds the link
    seconds: float


def classify(
    status: int, content_type: str, data: bytes, ended: bool, waited: float = FIRST_BYTES_WAIT
) -> tuple[str, str]:
    """(state, reason) from the provider's answer and the stream's first bytes.

    `ended`: the provider closed the stream after `data` (no more was coming); `waited`: how
    long the check waited for it.
    """
    if status in (404, 410):
        return DOWN, f"not found (HTTP {status})"
    if status >= 500:
        return DOWN, f"the server failed (HTTP {status})"
    if status in _NOT_SURE or not 200 <= status < 300:
        return UNKNOWN, f"the provider answered HTTP {status}"
    if not data:
        return DOWN, "no video was sent" if ended else f"no video within {waited:.0f} s"
    if _is_ts(data):
        return OK, "video"
    head = data[:512].lstrip()
    text = head.lower()
    if head.startswith(b"#EXTM3U"):
        if b"#extinf" in data.lower() or b"#ext-x-stream-inf" in data.lower():
            return OK, "HLS playlist"
        if b"#ext-x-endlist" in data.lower():
            return DOWN, "an empty playlist was sent"
        return OK, "HLS playlist"
    if text.startswith((b"<!doctype", b"<html", b"<?xml", b"<body", b"{", b"[")) or content_type.startswith(
        ("text/html", "application/json", "text/plain")
    ):
        return DOWN, "a web page was sent instead of video"
    return OK, "media"


def _is_ts(data: bytes) -> bool:
    """MPEG-TS: the sync byte 0x47 at the same place in at least two 188-byte packets."""
    for start in range(min(TS_PACKET, len(data))):
        if data[start] == 0x47:
            packets = data[start::TS_PACKET]
            if len(packets) >= 2 and all(b == 0x47 for b in packets[:8]):
                return True
    return False


async def async_probe(
    session: aiohttp.ClientSession,
    url: str,
    user_agent: str | None = None,
    first_bytes_wait: float = FIRST_BYTES_WAIT,
) -> Probe:
    """Open the stream, read its first bytes, close it."""
    started = time.monotonic()

    def done(state: str, reason: str) -> Probe:
        return Probe(state, reason, round(time.monotonic() - started, 2))

    headers = {"User-Agent": user_agent} if user_agent else {}
    timeout = aiohttp.ClientTimeout(total=None, connect=CONNECT_TIMEOUT, sock_connect=CONNECT_TIMEOUT)
    # The whole check, the provider's first reply included, within first_bytes_wait (plus a
    # little, so the read below ends first and keeps what it got).
    cap = asyncio.timeout(first_bytes_wait + 0.5)
    try:
        async with cap:
            async with session.get(url, headers=headers, timeout=timeout, max_redirects=5) as resp:
                try:
                    data, ended = b"", False
                    if 200 <= resp.status < 300:
                        data, ended = await _read_start(resp, first_bytes_wait - (time.monotonic() - started))
                    state, reason = classify(
                        resp.status, resp.headers.get("Content-Type", "").lower(), data, ended, first_bytes_wait
                    )
                    return done(state, reason)
                finally:
                    resp.close()  # drop the connection: don't keep the provider's stream open
    except aiohttp.TooManyRedirects:
        return done(UNKNOWN, "too many redirects")
    except (aiohttp.ClientConnectorError, aiohttp.ServerTimeoutError):
        return done(UNKNOWN, "the provider's server can't be reached")
    except TimeoutError:
        if cap.expired():  # connected (connecting has its own, shorter limit), but no answer
            return done(DOWN, f"no video within {first_bytes_wait:.0f} s")
        return done(UNKNOWN, "the provider's server can't be reached")
    except aiohttp.ClientError as err:
        return done(UNKNOWN, f"connection problem ({type(err).__name__})")


async def _read_start(resp: aiohttp.ClientResponse, wait: float) -> tuple[bytes, bool]:
    """Up to READ_BYTES of the body within `wait` seconds; (bytes, the stream ended)."""
    data = b""
    deadline = time.monotonic() + max(wait, 0.5)
    try:
        while len(data) < READ_BYTES:
            left = deadline - time.monotonic()
            if left <= 0:
                return data, False
            chunk = await asyncio.wait_for(resp.content.read(READ_BYTES - len(data)), left)
            if not chunk:
                return data, True
            data += chunk
            if _is_ts(data):
                return data, False  # video: enough to tell
    except asyncio.TimeoutError:
        return data, False
    except aiohttp.ClientPayloadError:
        return data, True
    return data, False


def similar_channels(
    channel: Any,
    channels: Iterable[Any],
    name_key: Callable[[str], str],
    skip: Callable[[Any], bool] = lambda ch: False,
    limit: int = 2,
) -> list[Any]:
    """Other channels with the same name once country prefix, quality and brackets are
    dropped ("US: ESPN FHD" for "US: ESPN"), the channel's own group first."""
    key = name_key(channel.name)
    if not key:
        return []
    found = [
        ch for ch in channels
        if ch is not channel and ch.url != channel.url and name_key(ch.name) == key and not skip(ch)
    ]
    found.sort(key=lambda ch: ch.group != channel.group)  # stable: playlist order otherwise
    return found[:limit]
