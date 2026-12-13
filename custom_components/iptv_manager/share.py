"""Playlist and guide links for IPTV apps (the user asked 2026-12-13): one M3U and one XMLTV
link per playlist, so the apps read exactly IPTV Manager's copy and stay in step with it.

The pages are served without a Home Assistant login (apps can't log in): each link carries
a token, an HMAC of a random secret and the playlist id, and only devices on the local
network get an answer. The files hold the provider's stream links (an Xtream login), so
they are never logged. Links stay off until `get_playlist_links` is first called; it can
also make new links (old ones stop) or turn them off.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
from ipaddress import ip_address
import logging
import secrets
from typing import TYPE_CHECKING, Any

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.storage import Store

from .const import CONF_ABSORBED, DOMAIN
from .export import build_m3u, build_xmltv

if TYPE_CHECKING:
    from .coordinator import PlaylistCoordinator

_LOGGER = logging.getLogger(__name__)

SHARE_STORE = f"{DOMAIN}.share"
SHARE_PATH = f"/api/{DOMAIN}/share"
_DATA = f"{DOMAIN}_share"


def token_for(secret: str, playlist_id: str) -> str:
    """The playlist's link token."""
    return hmac.new(secret.encode(), playlist_id.encode(), hashlib.sha256).hexdigest()[:32]


def is_local(remote: str | None) -> bool:
    """Whether a request comes from the local network (private, loopback, link-local)."""
    try:
        addr = ip_address((remote or "").split("%")[0])
    except ValueError:
        return False
    if getattr(addr, "ipv4_mapped", None):
        addr = addr.ipv4_mapped
    return addr.is_private or addr.is_loopback or addr.is_link_local


class ShareLinks:
    """The secret behind the links (saved in .storage/iptv_manager.share)."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, SHARE_STORE)
        self._secret: str | None = None
        self._loaded = False
        self._lock = asyncio.Lock()

    async def async_secret(self) -> str | None:
        async with self._lock:
            if not self._loaded:
                data = await self._store.async_load() or {}
                self._secret = data.get("secret") or None
                self._loaded = True
            return self._secret

    async def async_enable(self, renew: bool = False) -> str:
        secret = await self.async_secret()
        if secret is None or renew:
            secret = secrets.token_hex(32)
            async with self._lock:
                self._secret = secret
                await self._store.async_save({"secret": secret})
        return secret

    async def async_disable(self) -> None:
        await self.async_secret()
        async with self._lock:
            self._secret = None
            await self._store.async_save({})


def share_links(hass: HomeAssistant) -> ShareLinks:
    if (links := hass.data.get(_DATA)) is None:
        links = hass.data[_DATA] = ShareLinks(hass)
    return links


def base_url(hass: HomeAssistant) -> str:
    """Home Assistant's address on the local network, for the links."""
    try:
        return get_url(hass, allow_external=False, allow_cloud=False, prefer_external=False)
    except NoURLAvailableError:
        return get_url(hass)


def links_for(base: str, secret: str, playlist_id: str) -> dict[str, str]:
    token = token_for(secret, playlist_id)
    return {"m3u": f"{base}{SHARE_PATH}/{token}/playlist.m3u", "guide": f"{base}{SHARE_PATH}/{token}/guide.xml"}


def _playlists(hass: HomeAssistant) -> list[PlaylistCoordinator]:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED and not entry.data.get(CONF_ABSORBED):
            return list(entry.runtime_data.playlists.values())
    return []


class _ShareView(HomeAssistantView):
    requires_auth = False
    kind = ""

    async def get(self, request: web.Request, token: str) -> web.StreamResponse:
        hass: HomeAssistant = request.app["hass"]
        if not is_local(request.remote):
            return web.Response(status=403, text="Only devices on the local network can read this link")
        secret = await share_links(hass).async_secret()
        playlist = None
        if secret is not None and len(token) == 32:
            for p in _playlists(hass):
                if hmac.compare_digest(token_for(secret, p.playlist_id), token):
                    playlist = p
        if playlist is None:
            return web.Response(status=404, text="Unknown link")
        if playlist.data is None:
            return web.Response(status=503, text="The playlist isn't loaded yet")
        body = await self._body(hass, playlist, request)
        if body is None:
            return web.Response(status=404, text="This playlist has no guide")
        response = web.Response(body=body, content_type=self.content_type, charset="utf-8")
        response.enable_compression()
        return response

    async def _body(self, hass: HomeAssistant, playlist: PlaylistCoordinator, request: web.Request) -> bytes | None:
        raise NotImplementedError


class PlaylistView(_ShareView):
    url = SHARE_PATH + "/{token}/playlist.m3u"
    name = f"api:{DOMAIN}:share:m3u"
    content_type = "audio/x-mpegurl"

    async def _body(self, hass: HomeAssistant, playlist: PlaylistCoordinator, request: web.Request) -> bytes | None:
        guide = playlist.guide
        guide_link = str(request.url.with_query(None)).rsplit("/", 1)[0] + "/guide.xml" if guide is not None else None
        data = playlist.data
        return await hass.async_add_executor_job(lambda: build_m3u(data, guide, guide_link).encode())


class GuideView(_ShareView):
    url = SHARE_PATH + "/{token}/guide.xml"
    name = f"api:{DOMAIN}:share:guide"
    content_type = "application/xml"

    async def _body(self, hass: HomeAssistant, playlist: PlaylistCoordinator, request: web.Request) -> bytes | None:
        guide, data = playlist.guide, playlist.data
        if guide is None:
            return None
        return await hass.async_add_executor_job(lambda: build_xmltv(data, guide).encode())


def async_setup_share(hass: HomeAssistant) -> None:
    """Register the pages (once, at integration setup)."""
    if getattr(hass, "http", None) is None:
        return
    hass.http.register_view(PlaylistView())
    hass.http.register_view(GuideView())
