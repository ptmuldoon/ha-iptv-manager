"""Channel logos fetched and cached by Home Assistant (the user asked 2026-12-29), so the
browser never contacts the logo sites a playlist names.

The guide gets logo links of the form /api/iptv_manager/logo/<sig>/<link, base64>: <sig> is
an HMAC of a random secret (saved in .storage/iptv_manager.logos) and the logo link, so the
view only fetches links IPTV Manager handed out to a signed-in user; it can't be used to
fetch other addresses. The view needs no login (an <img> can't send one); what it serves are
the playlist's public channel logos.

Fetching: http(s) only, public addresses only (checked again after every redirect, so a
playlist can't point Home Assistant at the local network), at most MAX_BYTES, images only
(checked by their first bytes; SVG is refused: it can carry scripts). Files are kept in
<config>/.cache/iptv_manager/logos for FRESH, then fetched again (the old copy is served if
that fails); a link that failed isn't tried again for FAIL_FOR; the folder is kept under
CACHE_MAX (oldest first).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import hmac
from ipaddress import ip_address
import logging
import os
from pathlib import Path
import secrets
import socket
import time
from typing import Any
from urllib.parse import urljoin, urlsplit

from aiohttp import ClientError, ClientTimeout, web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

LOGO_PATH = f"/api/{DOMAIN}/logo"
LOGO_STORE = f"{DOMAIN}.logos"
MAX_BYTES = 512 * 1024
FRESH = 7 * 86400
FAIL_FOR = 6 * 3600
CACHE_MAX = 40 * 1024 * 1024
PRUNE_EVERY = 50          # writes between size checks
PARALLEL = 6              # downloads at once
MAX_REDIRECTS = 3
TIMEOUT = ClientTimeout(total=15, connect=10)
BROWSER_CACHE = 86400     # seconds the browser may keep a logo

_SECRET_QUERY = ("user", "pass", "token", "key", "auth", "sig", "secret")

_cache: LogoCache | None = None  # one Home Assistant per process


def safe_logo(url: str | None) -> str | None:
    """A channel logo link that may be fetched: http(s) with a host, no login in it
    (playlists sometimes carry links with a token); else None."""
    if not url or len(url) > 1000:
        return None
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
        return None
    if any(word in parts.query.lower() for word in _SECRET_QUERY):
        return None
    return url.strip()


def logo_sig(secret: str, url: str) -> str:
    return hmac.new(secret.encode(), url.encode(), hashlib.sha256).hexdigest()[:32]


def encode_link(url: str) -> str:
    return base64.urlsafe_b64encode(url.encode()).decode().rstrip("=")


def decode_link(data: str) -> str | None:
    try:
        raw = base64.b64decode(data + "=" * (-len(data) % 4), altchars=b"-_", validate=True)
        return raw.decode() or None
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None


def sniff(data: bytes) -> str | None:
    """The image type from the file's first bytes (never the server's word for it)."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:12] in (b"ftypavif", b"ftypavis"):
        return "image/avif"
    if data.startswith(b"\x00\x00\x01\x00"):
        return "image/x-icon"
    if data.startswith(b"BM"):
        return "image/bmp"
    return None


def is_public(addr: str) -> bool:
    try:
        ip = ip_address(addr.split("%")[0])
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip.is_global


def logo_link(url: str | None) -> str | None:
    """The guide's link for a channel logo (served through Home Assistant), or None."""
    url = safe_logo(url)
    if url is None or _cache is None or _cache.secret is None:
        return None
    return f"{LOGO_PATH}/{logo_sig(_cache.secret, url)}/{encode_link(url)}"


class LogoCache:
    """Downloads and keeps channel logos."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.secret: str | None = None
        cache_path = getattr(hass.config, "cache_path", None)
        self.folder = Path(cache_path(DOMAIN, "logos") if cache_path else hass.config.path(".cache", DOMAIN, "logos"))
        self._store: Store[dict[str, Any]] = Store(hass, 1, LOGO_STORE)
        self._locks: dict[str, asyncio.Lock] = {}
        self._limit = asyncio.Semaphore(PARALLEL)
        self._failed: dict[str, float] = {}
        self._writes = 0

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.secret = data.get("secret")
        if not self.secret:
            self.secret = secrets.token_hex(32)
            await self._store.async_save({"secret": self.secret})

    def _file(self, url: str) -> Path:
        return self.folder / hashlib.sha256(url.encode()).hexdigest()

    def _read(self, path: Path) -> tuple[bytes, float] | None:
        try:
            return path.read_bytes(), path.stat().st_mtime
        except OSError:
            return None

    def _write(self, path: Path, data: bytes) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)

    def _prune(self) -> None:
        """Keep the folder under CACHE_MAX: the files used least recently go first."""
        try:
            files = [(f.stat().st_mtime, f.stat().st_size, f) for f in self.folder.iterdir() if f.is_file()]
        except OSError:
            return
        total = sum(size for _, size, _ in files)
        if total <= CACHE_MAX:
            return
        for _mtime, size, f in sorted(files, key=lambda x: x[0]):
            try:
                f.unlink()
            except OSError:
                continue
            total -= size
            if total <= CACHE_MAX * 0.8:
                break

    async def async_get(self, url: str) -> tuple[bytes, str] | None:
        """The logo (bytes, type): from the cache, else downloaded now."""
        path = self._file(url)
        cached = await self.hass.async_add_executor_job(self._read, path)
        if cached is not None and time.time() - cached[1] < FRESH and sniff(cached[0]):
            return cached[0], sniff(cached[0]) or "application/octet-stream"
        key = path.name
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            if time.monotonic() < self._failed.get(key, 0):
                data = None
            else:
                async with self._limit:
                    data = await self._async_fetch(url)
                if data is None:
                    self._failed[key] = time.monotonic() + FAIL_FOR
                    if len(self._failed) > 5000:
                        now = time.monotonic()
                        self._failed = {k: v for k, v in self._failed.items() if v > now}
                else:
                    self._failed.pop(key, None)
                    await self.hass.async_add_executor_job(self._write, path, data)
                    self._writes += 1
                    if self._writes % PRUNE_EVERY == 0:
                        await self.hass.async_add_executor_job(self._prune)
        if not lock.locked():
            self._locks.pop(key, None)
        if data is not None:
            return data, sniff(data) or "application/octet-stream"
        if cached is not None and sniff(cached[0]):
            return cached[0], sniff(cached[0]) or "application/octet-stream"  # stale beats nothing
        return None

    async def _public_host(self, host: str) -> bool:
        """Every address the name resolves to is on the public internet."""
        if host.lower() in ("localhost",) or host.lower().endswith((".local", ".lan", ".home", ".internal")):
            return False
        try:
            ip_address(host.strip("[]"))
            return is_public(host.strip("[]"))
        except ValueError:
            pass
        try:
            infos = await self.hass.loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        except OSError:
            return False
        addrs = {info[4][0] for info in infos}
        return bool(addrs) and all(is_public(a) for a in addrs)

    async def _async_fetch(self, url: str) -> bytes | None:
        session = async_get_clientsession(self.hass)
        for _hop in range(MAX_REDIRECTS + 1):
            parts = urlsplit(url)
            if parts.scheme not in ("http", "https") or not parts.hostname:
                return None
            if not await self._public_host(parts.hostname):
                _LOGGER.debug("Logo on a non-public address refused: %s", parts.hostname)
                return None
            try:
                async with session.get(
                    url, allow_redirects=False, timeout=TIMEOUT, headers={"Accept": "image/*"}
                ) as resp:
                    if resp.status in (301, 302, 303, 307, 308) and resp.headers.get("Location"):
                        url = urljoin(url, resp.headers["Location"])
                        continue
                    if resp.status != 200:
                        _LOGGER.debug("Logo from %s: HTTP %s", parts.hostname, resp.status)
                        return None
                    data = b""
                    async for chunk in resp.content.iter_chunked(65536):
                        data += chunk
                        if len(data) > MAX_BYTES:
                            _LOGGER.debug("Logo from %s is too big", parts.hostname)
                            return None
            except (ClientError, asyncio.TimeoutError, ValueError) as err:
                _LOGGER.debug("Logo from %s failed: %r", parts.hostname, err)
                return None
            if sniff(data) is None:
                _LOGGER.debug("Logo from %s isn't an image this page shows", parts.hostname)
                return None
            return data
        return None


class LogoView(HomeAssistantView):
    """GET /api/iptv_manager/logo/<sig>/<link>: a cached channel logo."""

    url = LOGO_PATH + "/{sig}/{data}"
    name = f"api:{DOMAIN}:logo"
    requires_auth = False

    async def get(self, request: web.Request, sig: str, data: str) -> web.StreamResponse:
        cache = _cache
        url = decode_link(data)
        if (
            cache is None
            or cache.secret is None
            or url is None
            or len(sig) != 32
            or not hmac.compare_digest(logo_sig(cache.secret, url), sig)
            or safe_logo(url) != url
        ):
            return web.Response(status=404)
        found = await cache.async_get(url)
        if found is None:
            return web.Response(status=404, headers={"Cache-Control": "private, max-age=3600"})
        body, ctype = found
        return web.Response(
            body=body,
            content_type=ctype,
            headers={
                "Cache-Control": f"private, max-age={BROWSER_CACHE}",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'none'; sandbox",
            },
        )


async def async_setup_logos(hass: HomeAssistant) -> None:
    """Load the secret and serve the logos (called once, from async_setup)."""
    global _cache  # noqa: PLW0603 - one cache per Home Assistant
    cache = LogoCache(hass)
    await cache.async_load()
    _cache = cache
    if hass.http is not None:
        hass.http.register_view(LogoView())
