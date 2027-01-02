"""WebSocket commands used by the remote card and the category page (sidebar panel)."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv

from .const import ALL_GROUPS, CONF_ABSORBED, CONF_HIDE_ADULT, DOMAIN, FAVORITES_GROUP
from .discovery import async_installed_packages
from .logos import logo_link
from .player import player_platform
from .scheduled import (
    KIND_REMIND,
    KIND_TUNE,
    REMIND_BEFORE,
    REMIND_BEFORE_MAX,
    SCHEDULE_MAX,
    check_follow,
    check_new,
    follow_rows,
    get_scheduler,
    schedule_rows,
)
from .follows import FOLLOW_MAX
from .guide_filter import FILTER_NOW, FILTERS, filter_channels, mark_matches, program_test
from .models import category_rows, checklist_update, search_channels


@callback
def async_setup_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_installed_apps)
    websocket_api.async_register_command(hass, ws_categories)
    websocket_api.async_register_command(hass, ws_save_categories)
    websocket_api.async_register_command(hass, ws_favorites)
    websocket_api.async_register_command(hass, ws_favorites_search)
    websocket_api.async_register_command(hass, ws_save_favorites)
    websocket_api.async_register_command(hass, ws_tvs)
    websocket_api.async_register_command(hass, ws_guide)
    websocket_api.async_register_command(hass, ws_guide_search)
    websocket_api.async_register_command(hass, ws_guide_details)
    websocket_api.async_register_command(hass, ws_schedule_add)
    websocket_api.async_register_command(hass, ws_schedule_remove)
    websocket_api.async_register_command(hass, ws_schedule_list)
    websocket_api.async_register_command(hass, ws_follow_add)
    websocket_api.async_register_command(hass, ws_follow_remove)


@websocket_api.websocket_command(
    {vol.Required("type"): "iptv_manager/installed_apps", vol.Required("entity_id"): cv.entity_id}
)
@websocket_api.async_response
async def ws_installed_apps(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Packages installed on a player, so the card can hide buttons for missing apps.

    {"packages": null} means unknown (not an ADB player, or the device didn't answer).
    """
    packages = await async_installed_packages(hass, msg["entity_id"])
    connection.send_result(msg["id"], {"packages": packages})


# ------------------------------------------------------------------ category page
def _hub(hass: HomeAssistant) -> ConfigEntry | None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED and not entry.data.get(CONF_ABSORBED):
            return entry
    return None


def _pool(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]):
    """(hub entry, playlist) for a category command, or None after sending the error."""
    entry = _hub(hass)
    if entry is None:
        connection.send_error(msg["id"], "not_loaded", "IPTV Manager isn't set up or is reloading")
        return None
    playlists = entry.runtime_data.playlists
    wanted = msg.get("playlist_id")
    if wanted:
        pool = playlists.get(wanted)
        if pool is None:
            connection.send_error(msg["id"], "not_found", "That playlist no longer exists")
            return None
    else:
        pool = next(iter(playlists.values()), None)
    return entry, pool


@websocket_api.websocket_command(
    {vol.Required("type"): "iptv_manager/categories", vol.Optional("playlist_id"): str}
)
@websocket_api.require_admin
@callback
def ws_categories(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Every category of a playlist, in the page's order, with shown / sort number."""
    found = _pool(hass, connection, msg)
    if found is None:
        return
    entry, pool = found
    result: dict[str, Any] = {
        "playlists": [
            {"id": p.playlist_id, "title": p.title} for p in entry.runtime_data.playlists.values()
        ],
        "playlist_id": None,
        "loaded": False,
        "hide_adult": False,
        "categories": [],
    }
    if pool is not None:
        settings = dict(pool.settings)
        groups = list(pool.data.groups) if pool.data is not None else []
        result.update(
            playlist_id=pool.playlist_id,
            loaded=pool.data is not None,
            hide_adult=bool(settings.get(CONF_HIDE_ADULT)),
            categories=category_rows(groups, pool.group_counts(), pool.visible_groups, settings),
        )
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "iptv_manager/categories/save",
        vol.Required("playlist_id"): str,
        vol.Required("listed"): [str],
        vol.Required("shown"): [str],
        vol.Required("order"): {str: vol.All(vol.Coerce(int), vol.Range(min=0))},
    }
)
@websocket_api.require_admin
@callback
def ws_save_categories(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Save the page: the ticked categories (the playlist's category checklist) and the
    sort numbers. Saving reloads IPTV Manager, like saving the playlist's settings."""
    found = _pool(hass, connection, msg)
    if found is None:
        return
    entry, pool = found
    if pool.data is None:
        connection.send_error(msg["id"], "not_loaded", "The playlist hasn't downloaded yet")
        return
    names = list(pool.data.groups)
    listed = set(msg["listed"])
    visible = set(pool.visible_groups)
    # Categories the page didn't list (the playlist refreshed meanwhile) keep their state.
    shown = set(msg["shown"]) | {g for g in names if g not in listed and g in visible}
    data = checklist_update(dict(pool.settings), names, list(shown), msg["order"])
    changed = hass.config_entries.async_update_subentry(entry, pool.subentry, data=data)
    connection.send_result(msg["id"], {"changed": changed})


# ------------------------------------------------------------------ favorites page
def _channel_row(channel, visible: set[str]) -> dict[str, Any]:
    """A channel as the page shows it (no stream link: it holds the login)."""
    return {
        "name": channel.name,
        "number": channel.number,
        "group": channel.group,
        "hidden": channel.group not in visible,
        "logo": logo_link(getattr(channel, "logo", None)),  # through Home Assistant (logos.py)
    }


def _tv_and_pool(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]):
    """(hub entry, TV, playlist) for a favorites command, or None after sending the error.
    Without a player: the first TV by name; without a playlist: the TV's active one."""
    entry = _hub(hass)
    if entry is None:
        connection.send_error(msg["id"], "not_loaded", "IPTV Manager isn't set up or is reloading")
        return None
    tvs = sorted(entry.runtime_data.tvs.values(), key=lambda t: t.name.casefold())
    wanted = msg.get("player")
    tv = next((t for t in tvs if t.player == wanted), None) if wanted else (tvs[0] if tvs else None)
    if wanted and tv is None:
        connection.send_error(msg["id"], "not_found", "That TV is no longer in IPTV Manager")
        return None
    pool = None
    if tv is not None:
        pid = msg.get("playlist_id")
        pool = next((p for p in tv.playlists if p.playlist_id == pid), None) if pid else tv.active
        if pid and pool is None:
            connection.send_error(msg["id"], "not_found", "That TV doesn't use that playlist")
            return None
    return entry, tvs, tv, pool


@websocket_api.websocket_command(
    {
        vol.Required("type"): "iptv_manager/favorites",
        vol.Optional("player"): str,
        vol.Optional("playlist_id"): str,
    }
)
@websocket_api.require_admin
@callback
def ws_favorites(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """A TV's favorites for one playlist, in order, plus the TVs and their playlists."""
    found = _tv_and_pool(hass, connection, msg)
    if found is None:
        return
    _entry, tvs, tv, pool = found
    result: dict[str, Any] = {
        "tvs": _tv_list(tvs),
        "player": tv.player if tv else None,
        "playlist_id": pool.playlist_id if pool else None,
        "loaded": bool(pool and pool.data is not None),
        "favorites": [],
    }
    if tv is not None and pool is not None:
        visible = set(pool.visible_groups)
        rows = []
        for name in tv.favorite_names(pool):
            channel = pool.channel_by_name(name)
            if channel is None:
                rows.append({"name": name, "number": None, "group": None, "hidden": False, "missing": True})
            else:
                rows.append({**_channel_row(channel, visible), "missing": False})
        result["favorites"] = rows
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "iptv_manager/favorites/search",
        vol.Required("playlist_id"): str,
        vol.Required("query"): str,
        vol.Optional("limit", default=20): vol.All(int, vol.Range(min=1, max=50)),
    }
)
@websocket_api.require_admin
@callback
def ws_favorites_search(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Channels to add: a playlist number first, then names (every category, hidden ones
    marked)."""
    found = _pool(hass, connection, msg)
    if found is None:
        return
    _entry, pool = found
    query = msg["query"].strip()
    if pool is None or pool.data is None or not query:
        connection.send_result(msg["id"], {"channels": []})
        return
    channels = pool.data.channels
    hits = []
    if query.isdigit():
        hits = [ch for ch in channels if ch.number == int(query)][:1]
    for ch in search_channels(channels, query, msg["limit"]):
        if ch not in hits:
            hits.append(ch)
    visible = set(pool.visible_groups)
    connection.send_result(
        msg["id"], {"channels": [_channel_row(ch, visible) for ch in hits[: msg["limit"]]]}
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "iptv_manager/favorites/save",
        vol.Required("player"): str,
        vol.Required("playlist_id"): str,
        vol.Required("names"): [str],
    }
)
@websocket_api.require_admin
@callback
def ws_save_favorites(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Replace a TV's favorites for a playlist (no reload: the card updates at once)."""
    found = _tv_and_pool(hass, connection, msg)
    if found is None:
        return
    _entry, _tvs, tv, pool = found
    if tv is None or pool is None:
        connection.send_error(msg["id"], "not_found", "No such TV or playlist")
        return
    connection.send_result(msg["id"], {"changed": tv.set_favorites(msg["names"], pool)})


# ------------------------------------------------------------------ TVs page
def tv_status(hass: HomeAssistant, tv, groups) -> dict[str, Any]:
    """One TV for the TVs tab: what it's doing and how it's set up (no stream links)."""
    state = hass.states.get(tv.player)
    active = tv.active
    playing = tv.now_playing
    screen, other_app = tv.screen
    last = tv.last_channel
    return {
        "player": tv.player,
        "name": tv.name,
        "subentry_id": tv.subentry_id,
        "platform": player_platform(hass, tv.player),
        "state": state.state if state is not None else "unavailable",
        "screen": screen,  # off / app (another app in front) / iptv
        "other_app": other_app,
        "app": tv.default_app,
        "app_name": tv.default_app_name,
        "playlist_id": active.playlist_id if active else None,
        "playlists": [{"id": p.playlist_id, "title": p.title} for p in tv.playlists],
        "now_playing": (
            {"name": playing.name, "number": playing.number, "group": playing.group} if playing else None
        ),
        "last_channel": {"name": last[0].name, "number": last[0].number} if last else None,
        "tuning": tv.tuning,
        "last_tune_check": tv.last_tune_check,
        "follows_app": tv.follows_app,
        "follows_app_playlist": tv.follows_app_playlist,
        # The playlist the app was last seen playing from, and whether it differs.
        "app_playlist": (
            {"id": app_pool.playlist_id, "title": app_pool.title} if (app_pool := tv.app_playlist) else None
        ),
        "playlist_mismatch": tv.playlist_mismatch is not None,
        "watch_seconds_today": round(tv.watch_seconds_today),
        "favorites": len(tv.favorite_names()),
        "groups": [g.name for g in groups if tv.player in g.players],
    }


@websocket_api.websocket_command({vol.Required("type"): "iptv_manager/tvs"})
@websocket_api.require_admin
@callback
def ws_tvs(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Every TV, sorted by name, for the TVs tab."""
    entry = _hub(hass)
    if entry is None:
        connection.send_error(msg["id"], "not_loaded", "IPTV Manager isn't set up or is reloading")
        return
    data = entry.runtime_data
    tvs = sorted(data.tvs.values(), key=lambda t: t.name.casefold())
    connection.send_result(
        msg["id"],
        {"entry_id": entry.entry_id, "tvs": [tv_status(hass, tv, data.groups) for tv in tvs]},
    )


# ------------------------------------------------------------------------ guide tab
GUIDE_PAGE_MAX = 100     # channels per guide request
GUIDE_FETCH_MAX = 30     # without a downloaded guide: channels asked from the provider at once
GUIDE_FETCH_PARALLEL = 6
GUIDE_BACK = 3 * 3600    # how far back the guide goes
GUIDE_AHEAD = 30 * 3600  # and ahead
GUIDE_SPAN_MAX = GUIDE_BACK + GUIDE_AHEAD  # the longest stretch one request may ask for (`end`)


def _tv_list(tvs) -> list[dict[str, Any]]:
    return [
        {
            "player": t.player,
            "name": t.name,
            "playlists": [{"id": p.playlist_id, "title": p.title} for p in t.playlists],
            "active": t.active.playlist_id if t.active else None,
        }
        for t in tvs
    ]


def _group_list(groups, tvs) -> list[dict[str, Any]]:
    """TV groups with 2+ TVs that are set up, for the guide's TV picker (players in order;
    the first one leads)."""
    known = {t.player for t in tvs}
    rows = []
    for g in groups:
        players = [p for p in g.players if p in known]
        if len(players) >= 2:
            rows.append({"id": g.group_id, "name": g.name, "players": players})
    return rows


def _in_window(programmes, start: float, end: float) -> list[dict[str, Any]]:
    return [
        {"title": p["title"], "start": p["start"], "end": p["end"]}
        for p in programmes
        if p["end"] > start and p["start"] < end
    ]


def user_filter(limits, tv, user_id: str | None):
    """A test for channels this user's limits let them see on this TV (the guide card is for
    everyone: blocked categories and adult channels stay out of it). None = no limit."""
    mine = [lim for lim in limits if lim.applies(tv, user_id, "action")] if user_id else []
    if not mine:
        return None
    return lambda channel: all(lim.channel_reason(channel) is None for lim in mine)


def program_group_filter(group: str | None, favorite_names: list[str]):
    """A test for the guide's program search in one category, or None for every channel."""
    if not group or group == ALL_GROUPS:
        return None
    if group == FAVORITES_GROUP:
        names = set(favorite_names)
        return lambda channel: channel.name in names
    return lambda channel: channel.group == group


GUIDE_SEARCH_MAX = 200


def guide_search(channels, query: str, allowed=None) -> list:
    """Channels for the guide's "Find a channel": a number = that channel first (then
    numbers starting with it), then name matches (search_channels' ranking), at most 200."""
    if allowed is not None:
        channels = [c for c in channels if allowed(c)]
    found = []
    if query.isdigit():
        exact = [c for c in channels if str(c.number) == query]
        starts = [c for c in channels if str(c.number).startswith(query) and str(c.number) != query]
        starts.sort(key=lambda c: c.number)
        found = exact + starts
    seen = {id(c) for c in found}
    found += [c for c in search_channels(channels, query, GUIDE_SEARCH_MAX) if id(c) not in seen]
    return found[:GUIDE_SEARCH_MAX]


def guide_rows(pool, channels, start: float, end: float) -> list[dict[str, Any]] | None:
    """Programmes in [start, end) per channel from the downloaded guide, or None without one."""
    guide = pool.guide
    if guide is None:
        return None
    visible = set(pool.visible_groups)
    rows = []
    for ch in channels:
        key = guide.channel_key(ch.tvg_id, ch.name)
        items = guide.programmes.get(key, []) if key is not None else []
        progs = [guide.programme(key, s, e, title) for s, e, title in items if e > start and s < end]
        rows.append({**_channel_row(ch, visible), "programmes": progs, "guide": key is not None})
    return rows


def guide_window(
    now: float, start: float | None, end: float | None, hours: int, until: float | None
) -> tuple[float, float, float, float, float]:
    """(start, end, first, last, limit_end) of a guide request. first / last = the earliest and
    latest window starts (3 h back; ahead until the guide runs out, the window's first hour
    still with data); limit_end = where the timeline ends. Without `end`, a window of `hours`;
    with it (the card's scrolling timeline), any stretch inside the timeline."""
    first, last = now - GUIDE_BACK, now + GUIDE_AHEAD - hours * 3600
    if until is not None:
        last = max(min(last, until - 3600), now - now % 1800)
    limit_end = last + hours * 3600
    if start is None:
        start = now - now % 1800  # this half hour
    if end is not None:
        start = min(max(start, first), limit_end - 1800)
        start -= start % 1800  # whole half hours
        end = min(max(end, start + 1800), limit_end, start + GUIDE_SPAN_MAX)
    else:
        start = min(max(start, first), last)
        start -= start % 1800
        end = start + hours * 3600
    return start, end, first, last, limit_end


@websocket_api.websocket_command(
    {
        vol.Required("type"): "iptv_manager/guide",
        vol.Optional("player"): str,
        vol.Optional("playlist_id"): str,
        vol.Optional("group"): str,
        vol.Optional("query"): vol.All(str, vol.Length(max=100)),
        vol.Optional("start"): vol.Coerce(float),
        # the card's scrolling timeline: any stretch from start to end (hours = the width shown)
        vol.Optional("end"): vol.Coerce(float),
        vol.Optional("hours", default=3): vol.All(int, vol.Range(min=1, max=6)),
        vol.Optional("offset", default=0): vol.All(int, vol.Range(min=0)),
        vol.Optional("limit", default=50): vol.All(int, vol.Range(min=1, max=GUIDE_PAGE_MAX)),
        # On now / Live / Sports (guide_filter.py). `filter_at` = the first answer's, so that
        # further pages and stretches of time keep the same channels in the same order
        vol.Optional("filters", default=list): [vol.In(FILTERS)],
        vol.Optional("filter_at"): vol.Coerce(float),
    }
)
@websocket_api.async_response
async def ws_guide(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """A category's channels with their programmes in a time window, for the Guide tab and
    the guide card (any user: their limits' blocked channels are left out). Categories = the
    TV's favorites, then the visible ones in display order."""
    found = _tv_and_pool(hass, connection, msg)
    if found is None:
        return
    entry, tvs, tv, pool = found
    now = time.time()
    until = pool.guide.until() if pool is not None and pool.guide is not None else None
    start, end, first, last, limit_end = guide_window(now, msg.get("start"), msg.get("end"), msg["hours"], until)
    result: dict[str, Any] = {
        "tvs": _tv_list(tvs),
        "tv_groups": _group_list(entry.runtime_data.groups, tvs),
        "player": tv.player if tv else None,
        "playlist_id": pool.playlist_id if pool else None,
        "loaded": bool(pool and pool.data is not None),
        "groups": [],
        "group": None,
        "now": now,
        "start": start,
        "end": end,
        "first": first,  # the earliest and latest window starts (the guide's Jump to list)
        "last": last,
        "limit_end": limit_end,  # where the timeline ends
        "earlier": start - 1800 >= first,
        "later": start + 1800 <= last,
        "has_epg": bool(pool and pool.has_epg),
        "full_guide": bool(pool and pool.guide is not None),
        "playing": None,
        "total": 0,
        "offset": msg["offset"],
        "channels": [],
        "favorites": [],
        "query": "",
        "filters": [],
        "filter_at": None,
        "scheduled": _scheduled_for(hass, tv, connection.user.id),
    }
    if tv is None or pool is None or pool.data is None:
        connection.send_result(msg["id"], result)
        return
    allowed = user_filter(entry.runtime_data.limits, tv, connection.user.id)
    favorites = [c for n in tv.favorite_names(pool) if (c := pool.channel_by_name(n)) is not None]
    visible = list(pool.visible_groups)
    if allowed is not None:
        favorites = [c for c in favorites if allowed(c)]
        open_groups = {c.group for c in pool.visible_channels if allowed(c)}
        visible = [g for g in visible if g in open_groups]
    groups = ([FAVORITES_GROUP] if favorites else []) + [ALL_GROUPS] + visible
    group = msg.get("group")
    if group not in groups:
        current = tv.group if tv.active is pool else None
        # the TV's category, else Favorites, else the first category (All channels last resort)
        group = current if current in groups else next((g for g in groups if g != ALL_GROUPS), ALL_GROUPS)
    channels = favorites if group == FAVORITES_GROUP else pool.channels_in_group(group)
    if allowed is not None:
        channels = [c for c in channels if allowed(c)]
    query = " ".join((msg.get("query") or "").split())
    if query:  # find a channel in the category shown (All channels = every one)
        channels = guide_search(channels, query)
    # the filters need the downloaded guide
    filters = [f for f in FILTERS if f in msg["filters"]] if pool.guide is not None else []
    if filters:
        at = min(max(msg.get("filter_at", now), now - GUIDE_BACK), now)
        channels = await hass.async_add_executor_job(filter_channels, pool.guide, list(channels), filters, at)
        result.update(filters=filters, filter_at=at)
    page = channels[msg["offset"] : msg["offset"] + msg["limit"]]
    rows = guide_rows(pool, page, start, end)
    if rows is not None:
        mark_matches(rows, filters)
    else:
        # No downloaded guide: ask the provider (cached per channel), near now only.
        visible = set(pool.visible_groups)
        page = page[:GUIDE_FETCH_MAX]
        limiter = asyncio.Semaphore(GUIDE_FETCH_PARALLEL)

        async def one(ch):
            if not pool.has_epg:
                return []
            async with limiter:
                return await pool.async_programmes(ch)

        lists = await asyncio.gather(*(one(ch) for ch in page))
        rows = [
            {**_channel_row(ch, visible), "programmes": _in_window(progs, start, end), "guide": bool(progs)}
            for ch, progs in zip(page, lists)
        ]
    if tv.active is pool and tv.now_playing is not None:
        result["playing"] = tv.now_playing.name
    result.update(
        groups=groups, group=group, query=query, total=len(channels), channels=rows,
        favorites=tv.favorite_names(pool),  # the guide's stars (this TV, this playlist)
    )
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "iptv_manager/guide/search",
        vol.Optional("player"): str,
        vol.Optional("playlist_id"): str,
        vol.Required("query"): str,
        vol.Optional("group"): str,
        vol.Optional("limit", default=30): vol.All(int, vol.Range(min=1, max=100)),
        vol.Optional("filters", default=list): [vol.In(FILTERS)],
    }
)
@callback
def ws_guide_search(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Programs whose title has every word of the query, on now or within 26 h, on visible
    channels (24/7 channels left out), on now first: the same search voice uses. Any user;
    channels their limits block are left out. With `group`: only that category's channels
    (★ Favorites = the TV's favorites; All channels or none = every visible one). With
    `filters`: only programs the guide's filters let through."""
    found = _tv_and_pool(hass, connection, msg)
    if found is None:
        return
    entry, _tvs, tv, pool = found
    query = msg["query"].strip()
    if pool is None or pool.data is None or not query:
        connection.send_result(
            msg["id"], {"programs": [], "group": msg.get("group"), "full_guide": bool(pool and pool.guide)}
        )
        return
    visible = set(pool.visible_groups)
    allowed = user_filter(entry.runtime_data.limits, tv, connection.user.id) if tv else None
    in_group = program_group_filter(msg.get("group"), tv.favorite_names(pool) if tv else [])
    test, now = program_test(msg["filters"]), time.time()
    hits = [
        (ch, p)
        for ch, p in pool.find_programs(query)
        if (allowed is None or allowed(ch))
        and (in_group is None or in_group(ch))
        and (test is None or test(p["title"]))
        and (FILTER_NOW not in msg["filters"] or p["start"] <= now)
    ]
    programs = [
        {**_channel_row(ch, visible), "title": p["title"], "start": p["start"], "end": p["end"], **({"air": p["air"]} if p.get("air") else {})}
        for ch, p in hits[: msg["limit"]]
    ]
    connection.send_result(
        msg["id"], {"programs": programs, "group": msg.get("group"), "full_guide": pool.guide is not None}
    )


# ------------------------------------------------------------------ tune at start
def _scheduled_for(hass: HomeAssistant, tv, user_id: str | None = None) -> list[dict]:
    """Waiting tunes at start that touch this TV (alone or in a group) and this user's
    reminders for it, soonest first."""
    scheduler = get_scheduler(hass)
    if scheduler is None or tv is None:
        return []
    return scheduler.for_players({tv.player}, user_id)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "iptv_manager/schedule/add",
        vol.Required("player"): str,
        vol.Optional("tv_group"): str,
        vol.Required("playlist_id"): str,
        vol.Required("channel"): vol.All(str, vol.Length(min=1, max=300)),
        vol.Required("title"): vol.All(str, vol.Length(max=300)),
        vol.Required("start"): vol.Coerce(float),
        vol.Required("end"): vol.Coerce(float),
        vol.Optional("kind", default=KIND_TUNE): vol.In([KIND_TUNE, KIND_REMIND]),
        vol.Optional("before", default=REMIND_BEFORE): vol.All(vol.Coerce(int), vol.Range(min=0, max=REMIND_BEFORE_MAX)),
    }
)
@callback
def ws_schedule_add(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Tune at start (kind "tune"): play the channel on the TV (or its TV group) when the
    program begins. Remind me (kind "remind"): notify this user `before` minutes ahead, with
    a Play button for that TV. Any user; a channel their limits hide can't be set (and
    limits apply again when it plays)."""
    found = _tv_and_pool(hass, connection, msg)
    if found is None:
        return
    entry, _tvs, tv, pool = found
    scheduler = get_scheduler(hass)
    if tv is None or pool is None or pool.data is None or scheduler is None:
        connection.send_error(msg["id"], "not_ready", "The TV or its playlist isn't ready")
        return
    channel = pool.channel_by_name(msg["channel"])
    allowed = user_filter(entry.runtime_data.limits, tv, connection.user.id)
    if channel is None or (allowed is not None and not allowed(channel)):
        connection.send_error(msg["id"], "not_found", f"No channel {msg['channel']} in {pool.title}")
        return
    players, target, group_id = [tv.player], tv.name, None
    if wanted := msg.get("tv_group"):
        group = entry.runtime_data.tv_group(wanted)
        if group is None or tv.player not in group.players:
            connection.send_error(msg["id"], "not_found", "That TV group is gone or doesn't have this TV")
            return
        players = list(dict.fromkeys([tv.player, *(t.player for t in group.tvs(entry.runtime_data.tvs))]))
        target, group_id = group.name, group.group_id
    new = {
        "player": tv.player,
        "tv_group": group_id,
        "players": players,
        "target_name": target,
        "playlist_id": pool.playlist_id,
        "channel": channel.name,
        "number": channel.number,
        "title": " ".join(msg["title"].split()) or channel.name,
        "start": msg["start"],
        "end": msg["end"],
        "user_id": connection.user.id,
        "kind": msg["kind"],
    }
    if msg["kind"] == KIND_REMIND:
        new["before"] = msg["before"]
    if (why := check_new(scheduler.entries, new, time.time())) is not None:
        connection.send_error(msg["id"], "invalid", why)
        return
    added = scheduler.add(new)
    result = {"id": added["id"], "scheduled": _scheduled_for(hass, tv, connection.user.id)}
    if msg["kind"] == KIND_REMIND:  # where it will go: their phones, else Home Assistant
        result["notify"] = "phone" if scheduler.phones_of(connection.user.id) else "home_assistant"
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "iptv_manager/schedule/remove",
        vol.Required("schedule_id"): str,
        vol.Optional("player"): str,
    }
)
@callback
def ws_schedule_remove(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Cancel a tune at start (whoever set it, or an admin)."""
    scheduler = get_scheduler(hass)
    item = scheduler.get(msg["schedule_id"]) if scheduler is not None else None
    if item is not None:
        if not connection.user.is_admin and item.get("user_id") != connection.user.id:
            connection.send_error(msg["id"], "unauthorized", "Only the person who set it (or an admin) can cancel it")
            return
        scheduler.remove(item["id"])
    tv = None
    if (entry := _hub(hass)) is not None and msg.get("player"):
        tv = entry.runtime_data.tvs.get(msg["player"])
    connection.send_result(msg["id"], {"removed": item is not None, "scheduled": _scheduled_for(hass, tv, connection.user.id)})


@websocket_api.websocket_command({vol.Required("type"): "iptv_manager/schedule/list"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_schedule_list(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Every waiting tune at start and reminder, on every TV and for everyone (the
    Scheduled tab; admin). Cancel with iptv_manager/schedule/remove."""
    scheduler = get_scheduler(hass)
    entry = _hub(hass)
    tvs = entry.runtime_data.tvs if entry is not None else {}
    playlists = entry.runtime_data.playlists if entry is not None else {}
    users = {u.id: u.name or "" for u in await hass.auth.async_get_users()}
    names = {player: tv.name for player, tv in tvs.items()}
    rows = schedule_rows(
        scheduler.entries if scheduler is not None else [],
        names,
        users,
        {pid: pool.title for pid, pool in playlists.items()},
        connection.user.id,
    )
    connection.send_result(msg["id"], {
        "entries": rows,
        "follows": follow_rows(
            scheduler.follows, scheduler.entries, names, users, connection.user.id
        ) if scheduler is not None else [],
        "follow_max": FOLLOW_MAX,
        "tv_groups": [
            {"id": g.group_id, "name": g.name} for g in (entry.runtime_data.groups if entry is not None else [])
            if len(g.tvs(tvs)) >= 2
        ],
        "tvs": sorted(({"player": p, "name": tv.name} for p, tv in tvs.items()), key=lambda t: t["name"].casefold()),
        "max": SCHEDULE_MAX,
        "ready": scheduler is not None,
    })


@websocket_api.websocket_command(
    {
        vol.Required("type"): "iptv_manager/follow/add",
        vol.Required("team"): vol.All(str, vol.Length(min=1, max=100)),
        vol.Required("kind"): vol.In([KIND_TUNE, KIND_REMIND]),
        vol.Required("player"): str,
        vol.Optional("tv_group"): str,
        vol.Optional("before", default=REMIND_BEFORE): vol.All(vol.Coerce(int), vol.Range(min=0, max=REMIND_BEFORE_MAX)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_follow_add(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Follow a team (the Scheduled tab; admin): its live games in the guide become
    reminders for this user, or tunes at start on the TV (group). Scans the guides at once."""
    scheduler = get_scheduler(hass)
    entry = _hub(hass)
    if scheduler is None or entry is None:
        connection.send_error(msg["id"], "not_ready", "IPTV Manager is still starting")
        return
    tv = entry.runtime_data.tvs.get(msg["player"])
    if tv is None:
        connection.send_error(msg["id"], "not_found", "No such TV")
        return
    players, target, group_id = [tv.player], tv.name, None
    if msg["kind"] == KIND_TUNE and (wanted := msg.get("tv_group")):
        group = entry.runtime_data.tv_group(wanted)
        if group is None:
            connection.send_error(msg["id"], "not_found", "That TV group is gone")
            return
        members = [t.player for t in group.tvs(entry.runtime_data.tvs)]
        lead = tv.player if tv.player in members else (members[0] if members else tv.player)
        players = list(dict.fromkeys([lead, *members]))
        target, group_id = group.name, group.group_id
    new = {
        "team": msg["team"].strip(),
        "kind": msg["kind"],
        "player": players[0],
        "players": players,
        "tv_group": group_id,
        "target_name": target,
        "user_id": connection.user.id,
        "live_only": True,
        "source": "page",
    }
    if msg["kind"] == KIND_REMIND:
        new["before"] = msg["before"]
    if (why := check_follow(scheduler.follows, new)) is not None:
        connection.send_error(msg["id"], "refused", why)
        return
    follow = scheduler.add_follow(new)
    added = await scheduler.async_scan([follow["id"]])
    nxt = scheduler.next_of(follow["id"])
    connection.send_result(msg["id"], {
        "follow_id": follow["id"],
        "team": follow["team"],
        "added": added,
        "next": {k: nxt[k] for k in ("title", "channel", "number", "start")} if nxt else None,
    })


@websocket_api.websocket_command(
    {vol.Required("type"): "iptv_manager/follow/remove", vol.Required("follow_id"): str}
)
@websocket_api.require_admin
@callback
def ws_follow_remove(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Stop following a team; its waiting tunes and reminders are cancelled too."""
    scheduler = get_scheduler(hass)
    removed = scheduler.remove_follow(msg["follow_id"]) if scheduler is not None else None
    connection.send_result(msg["id"], {"removed": removed is not None, "cancelled": removed or 0})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "iptv_manager/guide/details",
        vol.Optional("player"): str,
        vol.Optional("playlist_id"): str,
        vol.Required("channel"): vol.All(str, vol.Length(min=1, max=300)),
        vol.Required("start"): vol.Coerce(float),
    }
)
@websocket_api.async_response
async def ws_guide_details(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """One program's details for the guide's pop-up: description, episode title, episode
    (S1 E5), categories, new. From the full guide's details file, else the provider's short
    guide (description only). {"details": null} when there are none. Any user; channels
    their limits hide answer nothing."""
    found = _tv_and_pool(hass, connection, msg)
    if found is None:
        return
    entry, _tvs, tv, pool = found
    channel = pool.channel_by_name(msg["channel"]) if pool is not None and pool.data is not None else None
    allowed = user_filter(entry.runtime_data.limits, tv, connection.user.id) if tv else None
    details = None
    if channel is not None and (allowed is None or allowed(channel)):
        if pool.guide is not None:
            details = await pool.async_details(channel, msg["start"])
        elif pool.has_epg:
            for p in await pool.async_programmes(channel):
                if int(p["start"]) == int(msg["start"]) and p.get("desc"):
                    details = {"desc": p["desc"], "subtitle": "", "episode": "", "category": "", "new": False}
                    break
    connection.send_result(msg["id"], {"details": details})
