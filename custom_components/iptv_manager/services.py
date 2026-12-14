"""Actions: play_channel, next/previous_channel, refresh, search, send_key, launch_app, ..."""

from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ABSORBED,
    CONF_LEGACY_IDS,
    DOMAIN,
    METHOD_AUTO,
    PLAY_METHODS,
    VOLUME_KEYS,
)
from .coordinator import IPTVData, PlaylistCoordinator
from .discovery import get_app
from .models import Channel, search_channels
from .player import (
    async_launch_app,
    async_play_on_player,
    async_send_key,
    can_send_keys,
    normalize_key,
)
from .share import base_url, links_for, share_links
from .tv import TV

_LOGGER = logging.getLogger(__name__)

ATTR_CHANNEL = "channel"
ATTR_GROUP = "group"
ATTR_METHOD = "method"
ATTR_APP = "app"
ATTR_KEY = "key"
ATTR_HOLD = "hold"
ATTR_PLAYLIST = "playlist"
ATTR_CONFIG_ENTRY = "config_entry_id"  # from the older layout (before sub-entries); still accepted for one release
ATTR_QUERY = "query"
ATTR_LIMIT = "limit"

_PLAYLIST_FIELDS = {
    vol.Optional(ATTR_PLAYLIST): cv.string,
    vol.Optional(ATTR_CONFIG_ENTRY): cv.string,
}
PLAY_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Required(ATTR_CHANNEL): cv.string,
        vol.Optional(ATTR_GROUP): cv.string,
        vol.Optional(ATTR_METHOD): vol.In(PLAY_METHODS),
        vol.Optional(ATTR_APP): cv.string,
        **_PLAYLIST_FIELDS,
    }
)
STEP_SCHEMA = vol.Schema({vol.Required(ATTR_ENTITY_ID): cv.entity_ids, **_PLAYLIST_FIELDS})
KEY_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Required(ATTR_KEY): cv.string,
        vol.Optional(ATTR_HOLD, default=False): cv.boolean,
        **_PLAYLIST_FIELDS,
    }
)
APP_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Optional(ATTR_APP): cv.string,
        **_PLAYLIST_FIELDS,
    }
)
REFRESH_SCHEMA = vol.Schema(_PLAYLIST_FIELDS)
ACTIVE_SCHEMA = vol.All(
    vol.Schema({vol.Required(ATTR_ENTITY_ID): cv.entity_ids, **_PLAYLIST_FIELDS}),
    cv.has_at_least_one_key(ATTR_PLAYLIST, ATTR_CONFIG_ENTRY),
)
FAVORITE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Optional(ATTR_CHANNEL): cv.string,
        **_PLAYLIST_FIELDS,
    }
)
PROGRAMS_SCHEMA = vol.Schema({vol.Required(ATTR_CHANNEL): cv.string, **_PLAYLIST_FIELDS})
SEARCH_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_QUERY): cv.string,
        vol.Optional(ATTR_GROUP): cv.string,
        vol.Optional(ATTR_LIMIT, default=25): vol.All(vol.Coerce(int), vol.Range(min=1, max=500)),
        **_PLAYLIST_FIELDS,
    }
)


LINKS_SCHEMA = vol.Schema(
    {
        vol.Optional("new_links", default=False): cv.boolean,
        vol.Optional("turn_off", default=False): cv.boolean,
        **_PLAYLIST_FIELDS,
    }
)


def _hub(hass: HomeAssistant) -> ConfigEntry:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED and not entry.data.get(CONF_ABSORBED):
            return entry
    raise ServiceValidationError("IPTV Manager isn't set up or isn't loaded")


def _playlist(hass: HomeAssistant, call: ServiceCall) -> PlaylistCoordinator | None:
    """The playlist named in the call (name or id; old config_entry_id still works)."""
    hub = _hub(hass)
    data: IPTVData = hub.runtime_data
    wanted = call.data.get(ATTR_PLAYLIST)
    if not wanted and (legacy := call.data.get(ATTR_CONFIG_ENTRY)):
        _LOGGER.warning(
            "iptv_manager.%s: config_entry_id is deprecated, use playlist "
            "(the playlist's name) instead",
            call.service,
        )
        wanted = (hub.data.get(CONF_LEGACY_IDS) or {}).get(legacy, legacy)
    if not wanted:
        return None
    if (playlist := data.playlist(wanted)) is None:
        names = ", ".join(p.title for p in data.playlists.values()) or "none"
        raise ServiceValidationError(f"No playlist '{wanted}'. Playlists: {names}")
    return playlist


def _tv(hass: HomeAssistant, entity_id: str) -> TV:
    if (tv := _hub(hass).runtime_data.tvs.get(entity_id)) is None:
        raise ServiceValidationError(
            f"{entity_id} isn't set up as a TV in IPTV Manager (Add TV on the integration page)"
        )
    return tv


def _check_playlist(tv: TV, playlist: PlaylistCoordinator | None) -> None:
    if playlist is not None and playlist not in tv.playlists:
        names = ", ".join(p.title for p in tv.playlists) or "none"
        raise ServiceValidationError(
            f"{playlist.title} isn't one of {tv.name}'s playlists ({names})"
        )


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the integration's services."""

    async def play_channel(call: ServiceCall) -> None:
        query = call.data[ATTR_CHANNEL]
        group = call.data.get(ATTR_GROUP)
        playlist = _playlist(hass, call)
        data: IPTVData = _hub(hass).runtime_data
        # Look every player's channel up before tuning any of them.
        plays: list[tuple[str, TV | None, PlaylistCoordinator, Channel]] = []
        for entity_id in call.data[ATTR_ENTITY_ID]:
            tv = data.tvs.get(entity_id)
            if tv is not None:
                _check_playlist(tv, playlist)
                if (pool := playlist or tv.active) is None:
                    raise ServiceValidationError(f"{tv.name} has no loaded playlist")
                pools = [pool]
            else:  # a player that isn't a TV: search the given playlist, or all of them
                pools = [playlist] if playlist else list(data.playlists.values())
            for pool in pools:
                if (channel := pool.find_channel(query, group)) is not None:
                    plays.append((entity_id, tv, pool, channel))
                    break
            else:
                where = f" in {pools[0].title}" if len(pools) == 1 else ""
                raise ServiceValidationError(f"No channel matching '{query}'{where}")
        method, app = call.data.get(ATTR_METHOD), call.data.get(ATTR_APP)
        for entity_id, tv, pool, channel in plays:
            if tv is not None:
                await tv.async_play(channel, pool, method, app, context=call.context)
            else:
                await async_play_on_player(
                    hass,
                    entity_id,
                    channel,
                    method or METHOD_AUTO,
                    get_app(app) if app else None,
                    playlist=pool.data,
                )

    async def step(call: ServiceCall, delta: int) -> None:
        playlist = _playlist(hass, call)
        for entity_id in call.data[ATTR_ENTITY_ID]:
            tv = _tv(hass, entity_id)
            _check_playlist(tv, playlist)
            if playlist is not None:
                tv.set_active(playlist)
            await tv.async_step(delta, context=call.context)

    async def next_channel(call: ServiceCall) -> None:
        await step(call, +1)

    async def previous_channel(call: ServiceCall) -> None:
        await step(call, -1)

    async def refresh_playlist(call: ServiceCall) -> None:
        playlist = _playlist(hass, call)
        playlists = [playlist] if playlist else list(_hub(hass).runtime_data.playlists.values())
        for p in playlists:
            await p.async_request_refresh()
            await p.async_request_guide_refresh()

    async def get_playlist_links(call: ServiceCall) -> ServiceResponse:
        """The M3U and guide links of the playlists, for IPTV apps (admins only: the files
        hold the provider's login). The first call turns them on."""
        if call.context.user_id is not None:
            user = await hass.auth.async_get_user(call.context.user_id)
            if user is None or not user.is_admin:
                raise Unauthorized(context=call.context)
        links = share_links(hass)
        if call.data["turn_off"]:
            await links.async_disable()
            return {"playlists": [], "message": "The playlist links are off; links handed out before no longer work"}
        secret = await links.async_enable(renew=call.data["new_links"])
        wanted = _playlist(hass, call)
        pools = [wanted] if wanted is not None else list(_hub(hass).runtime_data.playlists.values())
        base = base_url(hass)
        return {
            "playlists": [
                {"playlist": p.title, **links_for(base, secret, p.playlist_id), "guide_available": p.guide is not None}
                for p in pools
            ]
        }

    async def search(call: ServiceCall) -> ServiceResponse:
        playlist = _playlist(hass, call)
        playlists = [playlist] if playlist else list(_hub(hass).runtime_data.playlists.values())
        limit = call.data[ATTR_LIMIT]
        results = []
        for p in playlists:
            results.extend(
                {
                    "playlist": p.title,
                    "playlist_id": p.playlist_id,
                    "number": ch.number,
                    "name": ch.name,
                    "group": ch.group,
                    "logo": ch.logo,
                }
                # Stream URLs are left out on purpose: Xtream URLs contain the password.
                for ch in search_channels(
                    p.channels_in_group(call.data.get(ATTR_GROUP)), call.data[ATTR_QUERY], limit
                )
            )
        return {"channels": results[:limit]}

    async def send_key(call: ServiceCall) -> None:
        key = normalize_key(call.data[ATTR_KEY])
        tvs = _hub(hass).runtime_data.tvs
        for entity_id in call.data[ATTR_ENTITY_ID]:
            tv = tvs.get(entity_id)
            if key in ("CHANNEL_UP", "CHANNEL_DOWN") and not can_send_keys(hass, entity_id):
                # Kodi, Cast, Roku...: no IPTV app to take the key, so step through the playlist.
                await _tv(hass, entity_id).async_step(
                    1 if key == "CHANNEL_UP" else -1, context=call.context
                )
                continue
            if key in ("POWER", "WAKEUP") and tv is not None and tv.is_asleep:
                # Power on with turn_on / Wake-on-LAN (and the volume device), instead of a
                # key the sleeping box may not get. Without a way to wake it, send the key.
                if await tv.async_wake():
                    continue
            volume = tv.volume_player if tv is not None and key in VOLUME_KEYS else None
            await async_send_key(hass, entity_id, key, volume, hold=call.data[ATTR_HOLD])

    async def launch_app(call: ServiceCall) -> None:
        tvs = _hub(hass).runtime_data.tvs
        for entity_id in call.data[ATTR_ENTITY_ID]:
            package = call.data.get(ATTR_APP)
            if not package and (tv := tvs.get(entity_id)) is not None:
                package = tv.default_app
            if not package:
                raise ServiceValidationError(f"No app given and no IPTV app is set for {entity_id}")
            if (tv := tvs.get(entity_id)) is not None:
                await tv.async_wake()
            await async_launch_app(hass, entity_id, package)

    async def set_active_playlist(call: ServiceCall) -> None:
        if (playlist := _playlist(hass, call)) is None:
            raise ServiceValidationError("Give the playlist's name")
        for entity_id in call.data[ATTR_ENTITY_ID]:
            tv = _tv(hass, entity_id)
            _check_playlist(tv, playlist)
            tv.set_active(playlist)

    async def favorite(call: ServiceCall, on: bool) -> None:
        """Add / remove a favorite: the given channel, or the one playing on each TV."""
        playlist = _playlist(hass, call)
        query = call.data.get(ATTR_CHANNEL)
        for entity_id in call.data[ATTR_ENTITY_ID]:
            tv = _tv(hass, entity_id)
            _check_playlist(tv, playlist)
            pool = playlist or tv.active
            if pool is None:
                raise ServiceValidationError(f"{tv.name} has no loaded playlist")
            if query:
                channel = pool.channel_by_name(query) or pool.best_channel(query)
                if channel is None:
                    raise ServiceValidationError(f"No channel matching '{query}' in {pool.title}")
            elif (channel := tv.now_playing) is None or pool is not tv.active:
                raise ServiceValidationError(
                    f"Nothing IPTV Manager knows of is playing on {tv.name}: give the channel"
                )
            tv.set_favorite(channel, on, pool)

    async def get_programs(call: ServiceCall) -> ServiceResponse:
        """What's on a channel now and next (Xtream, or M3U with a guide)."""
        playlist = _playlist(hass, call)
        pools = [playlist] if playlist else list(_hub(hass).runtime_data.playlists.values())
        query = call.data[ATTR_CHANNEL]
        for pool in pools:
            if (channel := pool.best_channel(query)) is not None:
                break
        else:
            raise ServiceValidationError(f"No channel matching '{query}'")
        if not pool.has_epg:
            raise ServiceValidationError(
                f"{pool.title} has no program guide: add a guide link (EPG URL) in the playlist's settings"
            )
        programs = await pool.async_programmes(channel)
        return {
            "playlist": pool.title,
            "channel": channel.name,
            "number": channel.number,
            "programs": [
                {
                    "title": p["title"],
                    "start": dt_util.utc_from_timestamp(p["start"]).isoformat(),
                    "end": dt_util.utc_from_timestamp(p["end"]).isoformat(),
                }
                for p in programs
            ],
        }

    async def add_favorite(call: ServiceCall) -> None:
        await favorite(call, True)

    async def remove_favorite(call: ServiceCall) -> None:
        await favorite(call, False)

    hass.services.async_register(DOMAIN, "play_channel", play_channel, schema=PLAY_SCHEMA)
    hass.services.async_register(
        DOMAIN, "set_active_playlist", set_active_playlist, schema=ACTIVE_SCHEMA
    )
    hass.services.async_register(DOMAIN, "next_channel", next_channel, schema=STEP_SCHEMA)
    hass.services.async_register(DOMAIN, "previous_channel", previous_channel, schema=STEP_SCHEMA)
    hass.services.async_register(DOMAIN, "refresh_playlist", refresh_playlist, schema=REFRESH_SCHEMA)
    hass.services.async_register(DOMAIN, "send_key", send_key, schema=KEY_SCHEMA)
    hass.services.async_register(DOMAIN, "launch_app", launch_app, schema=APP_SCHEMA)
    hass.services.async_register(
        DOMAIN, "add_favorite", add_favorite, schema=FAVORITE_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        "get_programs",
        get_programs,
        schema=PROGRAMS_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN, "remove_favorite", remove_favorite, schema=FAVORITE_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        "get_playlist_links",
        get_playlist_links,
        schema=LINKS_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        "search_channels",
        search,
        schema=SEARCH_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
