"""Network access for M3U URLs and Xtream Codes servers."""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any

import aiohttp

from .const import DEFAULT_USER_AGENT
from .models import build_xtream_channels, category_names, Channel

_LOGGER = logging.getLogger(__name__)

FETCH_TIMEOUT = aiohttp.ClientTimeout(total=300, sock_connect=20)
VALIDATE_TIMEOUT = aiohttp.ClientTimeout(total=30)

# Many providers only answer IPTV apps: anything else (e.g. "Python/aiohttp") gets a
# redirect or a web page instead of the playlist / login reply. Changeable under Configure.


class IPTVError(Exception):
    """Base error."""


class CannotConnect(IPTVError):
    """Server unreachable or returned garbage."""


class InvalidAuth(IPTVError):
    """Credentials rejected or account inactive."""

    def __init__(self, message: str, status: str | None = None) -> None:
        super().__init__(message)
        self.status = status  # Xtream account status, e.g. "Expired", when that was the reason


class InvalidPlaylist(IPTVError):
    """Response was not an M3U playlist."""


def normalize_server(server: str) -> str:
    """Return the server URL with a scheme and without a trailing slash."""
    server = server.strip().rstrip("/")
    if not re.match(r"^https?://", server, re.IGNORECASE):
        server = f"http://{server}"
    return server


_QUERY_RE = re.compile(r"\?[^\s'\"]*")
_STREAM_PATH_RE = re.compile(r"/(live|movie|series)/[^/\s]+/[^/\s]+/")


def scrub(text: str) -> str:
    """Remove query strings and Xtream /live/<user>/<pass>/ paths: they contain logins."""
    return _STREAM_PATH_RE.sub(r"/\1/***/***/", _QUERY_RE.sub("?***", str(text)))


def _reason(err: BaseException) -> str:
    """Error text that is safe to log or show (never contains the login)."""
    if isinstance(err, TimeoutError):
        return "no answer in time"
    return scrub(f"{type(err).__name__}: {err}") if str(err) else type(err).__name__


def _headers(user_agent: str | None) -> dict[str, str]:
    return {"User-Agent": user_agent or DEFAULT_USER_AGENT}


async def validate_m3u(
    session: aiohttp.ClientSession, url: str, user_agent: str | None = None
) -> None:
    """Check that the URL looks like an M3U playlist (reads only the first few KB)."""
    try:
        async with session.get(url, timeout=VALIDATE_TIMEOUT, headers=_headers(user_agent)) as resp:
            if resp.status in (401, 403):
                raise InvalidAuth(f"HTTP {resp.status}")
            if resp.status >= 400:
                raise CannotConnect(f"HTTP {resp.status}")
            head = await resp.content.read(8192)
    except (aiohttp.ClientError, TimeoutError) as err:
        raise CannotConnect(_reason(err)) from err
    text = head.decode("utf-8", "replace").lstrip("\ufeff").lstrip()
    if not (text.startswith("#EXTM3U") or "#EXTINF" in text):
        raise InvalidPlaylist("The URL didn't return an M3U playlist")


async def fetch_m3u_text(
    session: aiohttp.ClientSession, url: str, user_agent: str | None = None
) -> str:
    """Download the full playlist text."""
    try:
        async with session.get(url, timeout=FETCH_TIMEOUT, headers=_headers(user_agent)) as resp:
            if resp.status in (401, 403):
                raise InvalidAuth(f"HTTP {resp.status}")
            if resp.status >= 400:
                raise CannotConnect(f"HTTP {resp.status}")
            raw = await resp.read()
    except (aiohttp.ClientError, TimeoutError) as err:
        raise CannotConnect(_reason(err)) from err
    return raw.decode("utf-8", "replace")


EPG_TIMEOUT = aiohttp.ClientTimeout(total=600, sock_connect=20, sock_read=60)
EPG_MAX_BYTES = 1024 * 1024 * 1024  # stop at 1 GB downloaded (a guide that big is a mistake)


async def validate_epg(session: aiohttp.ClientSession, url: str, user_agent: str | None = None) -> None:
    """Check that the URL returns an XMLTV guide (plain or gzip; reads only the start)."""
    try:
        async with session.get(url, timeout=VALIDATE_TIMEOUT, headers=_headers(user_agent)) as resp:
            if resp.status in (401, 403):
                raise InvalidAuth(f"HTTP {resp.status}")
            if resp.status >= 400:
                raise CannotConnect(f"HTTP {resp.status}")
            head = await resp.content.read(4096)
    except (aiohttp.ClientError, TimeoutError) as err:
        raise CannotConnect(_reason(err)) from err
    if head[:2] == b"\x1f\x8b":
        return  # gzip: checked properly when it's read
    text = head.decode("utf-8", "replace").lstrip("\ufeff").lstrip()
    if not (text.startswith("<?xml") or "<tv" in text):
        raise InvalidPlaylist("The URL didn't return an XMLTV guide")


async def stream_epg(
    session: aiohttp.ClientSession,
    url: str,
    user_agent: str | None,
    feed: Callable[[bytes], Awaitable[None]],
) -> int:
    """Download a guide in chunks, handing each to feed; returns the bytes read."""
    total = 0
    try:
        async with session.get(url, timeout=EPG_TIMEOUT, headers=_headers(user_agent)) as resp:
            if resp.status in (401, 403):
                raise InvalidAuth(f"HTTP {resp.status}")
            if resp.status >= 400:
                raise CannotConnect(f"HTTP {resp.status}")
            async for chunk in resp.content.iter_chunked(1024 * 1024):
                total += len(chunk)
                if total > EPG_MAX_BYTES:
                    raise CannotConnect("guide larger than 1 GB")
                await feed(chunk)
    except (aiohttp.ClientError, TimeoutError) as err:
        raise CannotConnect(_reason(err)) from err
    return total


async def _xtream_get(
    session: aiohttp.ClientSession,
    server: str,
    username: str,
    password: str,
    action: str | None = None,
    timeout: aiohttp.ClientTimeout = FETCH_TIMEOUT,
    user_agent: str | None = None,
    extra: dict[str, str] | None = None,
) -> Any:
    """Call player_api.php and return its JSON.

    Redirects aren't followed: a provider that doesn't like the client sends it to some
    other site. The JSON is read whatever the status code, because some panels answer
    a rejected login with HTTP 404 plus {"user_info": {"auth": 0}}.
    """
    params = {"username": username, "password": password}
    if action:
        params["action"] = action
    if extra:
        params.update(extra)
    try:
        async with session.get(
            f"{server}/player_api.php",
            params=params,
            timeout=timeout,
            headers=_headers(user_agent),
            allow_redirects=False,
        ) as resp:
            if 300 <= resp.status < 400:
                target = scrub(resp.headers.get("Location", "?"))
                raise CannotConnect(
                    f"HTTP {resp.status} redirect to {target}: the server didn't accept this "
                    "client. Try another app identity (User-Agent) under Configure."
                )
            body = await resp.read()
            status = resp.status
    except (aiohttp.ClientError, TimeoutError) as err:
        raise CannotConnect(_reason(err)) from err
    try:
        return json.loads(body.decode("utf-8", "replace"))
    except ValueError as err:
        if status in (401, 403):
            raise InvalidAuth(f"HTTP {status}") from err
        kind = "a web page" if body.lstrip()[:1] == b"<" else "not an Xtream reply"
        raise CannotConnect(f"HTTP {status}, {kind}") from err


async def validate_xtream(
    session: aiohttp.ClientSession,
    server: str,
    username: str,
    password: str,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """Log in to the Xtream API and return user_info."""
    data = await _xtream_get(
        session, server, username, password, timeout=VALIDATE_TIMEOUT, user_agent=user_agent
    )
    user_info = data.get("user_info") if isinstance(data, dict) else None
    if not isinstance(user_info, dict):
        raise CannotConnect("Not an Xtream login reply")
    if str(user_info.get("auth")) != "1":
        raise InvalidAuth("Login rejected")
    status = user_info.get("status")
    if status and str(status).lower() != "active":
        raise InvalidAuth(f"Account status is {status}", status=str(status))
    return user_info


def account_summary(user_info: dict[str, Any]) -> dict[str, Any]:
    """The parts of an Xtream user_info that are safe to keep and show (no login)."""

    def number(key: str) -> int | None:
        try:
            return int(str(user_info.get(key)))
        except (TypeError, ValueError):
            return None

    expires = number("exp_date")
    return {
        "status": str(user_info.get("status") or "") or None,
        "expires": expires if expires and expires > 0 else None,  # unix time; None = never
        "max_connections": number("max_connections"),
        "active_connections": number("active_cons"),
        "trial": str(user_info.get("is_trial")) == "1",
    }


async def fetch_xtream_channels(
    session: aiohttp.ClientSession,
    server: str,
    username: str,
    password: str,
    extension: str,
    user_agent: str | None = None,
    account: dict[str, Any] | None = None,
    categories: list[str] | None = None,
) -> list[Channel]:
    """Download live categories and streams from an Xtream Codes server.

    With `account` given, it's filled with account_summary() of the login reply; with
    `categories` given, it's filled with the category names in the provider's order.
    """
    user_info = await validate_xtream(session, server, username, password, user_agent)
    if account is not None:
        account.update(account_summary(user_info))
    cats, streams = await asyncio.gather(
        _xtream_get(session, server, username, password, "get_live_categories", user_agent=user_agent),
        _xtream_get(session, server, username, password, "get_live_streams", user_agent=user_agent),
    )
    if not isinstance(streams, list):
        raise CannotConnect("Unexpected get_live_streams response")
    cats = cats if isinstance(cats, list) else []
    if categories is not None:
        categories[:] = category_names(cats)
    return build_xtream_channels(
        cats,
        streams,
        server,
        username,
        password,
        extension,
    )


def _decode_epg_text(value: Any) -> str:
    """EPG titles come base64-encoded from most panels, plain from a few."""
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        decoded = base64.b64decode(text, validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return text
    return decoded.strip() or text


async def fetch_xtream_epg(
    session: aiohttp.ClientSession,
    server: str,
    username: str,
    password: str,
    stream_id: str,
    user_agent: str | None = None,
    limit: int = 3,
) -> list[dict[str, Any]]:
    """The current and next programmes of one live channel (get_short_epg).

    Returns [{"title", "start", "end", "desc"}] with unix times, sorted by start (desc may
    be empty; at most 1000 characters).
    """
    data = await _xtream_get(
        session, server, username, password, "get_short_epg",
        timeout=VALIDATE_TIMEOUT, user_agent=user_agent,
        extra={"stream_id": stream_id, "limit": str(limit)},
    )
    listings = data.get("epg_listings") if isinstance(data, dict) else None
    programmes = []
    for item in listings if isinstance(listings, list) else []:
        if not isinstance(item, dict):
            continue
        try:
            start = int(item.get("start_timestamp") or 0)
            end = int(item.get("stop_timestamp") or 0)
        except (TypeError, ValueError):
            continue
        title = _decode_epg_text(item.get("title"))
        if title and start and end > start:
            desc = " ".join(_decode_epg_text(item.get("description")).split())[:1000]
            programmes.append({"title": title, "start": start, "end": end, "desc": desc})
    return sorted(programmes, key=lambda p: p["start"])
