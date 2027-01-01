"""IPTV Manager: M3U / Xtream Codes playlists with channel control for media players.

One config entry ("IPTV Manager") holds playlists and TVs as config sub-entries.
"""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import logging
import os
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any

from homeassistant.components import frontend
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from .const import (
    CARD_URL,
    GUIDE_CARD_URL,
    CARD_VERSION,
    PANEL_PATH,
    PANEL_URL,
    CONF_ABSORBED,
    CONF_SHOW_PANEL,
    CONF_ANDROID_PACKAGE,
    CONF_APP_LAUNCH_DELAY,
    CONF_APP_NAMES,
    CONF_IPTV_APP,
    CONF_LEGACY_IDS,
    CONF_M3U_URL,
    CONF_MEDIA_PLAYERS,
    CONF_PLAY_METHOD,
    CONF_PLAYER,
    CONF_PLAYLISTS,
    CONF_SERVER,
    CONF_SOURCE_TYPE,
    CONF_VOLUME_PLAYER,
    CONF_VOLUME_PLAYERS,
    DOMAIN,
    ENTRY_VERSION,
    HUB_TITLE,
    PLAYLIST_SETTINGS,
    SOURCE_XTREAM,
    STORAGE_VERSION,
    SUBENTRY_PLAYLIST,
    SUBENTRY_LIMIT,
    SUBENTRY_TV_GROUP,
    SUBENTRY_TV,
    TV_STATE_STORE,
)
from .issues import async_remove_stale_issues
from .groups import TVGroup
from .limits import Limit
from .coordinator import IPTVConfigEntry, IPTVData, PlaylistCoordinator, details_file, epg_store_key, store_key
from .guide_details import remove as remove_details
from .entity import tv_title
from .services import async_setup_services
from .logos import async_setup_logos
from .scheduled import async_setup_scheduler
from .share import async_setup_share
from .tv import TV, TVStateStore
from .websocket import async_setup_websocket

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.BUTTON, Platform.SELECT, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_MIGRATE_LOCK = f"{DOMAIN}_migrate_lock"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register services and the dashboard card once for the whole integration."""
    async_setup_services(hass)
    async_setup_websocket(hass)
    async_setup_share(hass)
    await async_setup_logos(hass)
    await async_setup_scheduler(hass)  # tune at start (guide), kept across entry reloads
    await _async_register_card(hass)
    await _async_register_panel(hass)
    return True


async def _async_register_card(hass: HomeAssistant) -> None:
    """Serve the remote card and the guide card and load them on every dashboard (no manual
    resource needed). The guide card's file also gives the IPTV Manager page its Guide tab."""
    if hass.http is None:  # e.g. tests without the http component
        return
    folder = Path(__file__).parent / "frontend"
    cards = [(CARD_URL, folder / "iptv-remote-card.js"), (GUIDE_CARD_URL, folder / "iptv-guide-card.js")]
    await hass.http.async_register_static_paths(
        [StaticPathConfig(url, str(path), cache_headers=False) for url, path in cards]
    )
    for url, path in cards:
        # The version query makes browsers fetch the new file after an update; the content
        # hash covers edits made without a version bump.
        digest = await hass.async_add_executor_job(
            lambda path=path: hashlib.sha256(path.read_bytes()).hexdigest()[:8]
        )
        add_extra_js_url(hass, f"{url}?v={CARD_VERSION}-{digest}")


_PANEL_MODULE = f"{DOMAIN}_panel_module"


async def _async_register_panel(hass: HomeAssistant) -> None:
    """Serve the "IPTV Manager" page's file (admins only: sort, hide and show categories).
    It's added to the sidebar per the hub option, in async_setup_entry."""
    if hass.http is None:
        return
    page = Path(__file__).parent / "frontend" / "iptv-manager-panel.js"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(PANEL_URL, str(page), cache_headers=False)]
    )
    digest = await hass.async_add_executor_job(
        lambda: hashlib.sha256(page.read_bytes()).hexdigest()[:8]
    )
    hass.data[_PANEL_MODULE] = f"{PANEL_URL}?v={CARD_VERSION}-{digest}"


@callback
def _async_show_panel(hass: HomeAssistant, in_sidebar: bool) -> None:
    """Register the page, in the sidebar or not (it still opens at /iptv-manager).
    Home Assistant before show_in_sidebar: off removes the page."""
    module = hass.data.get(_PANEL_MODULE)
    if module is None:
        return
    params = inspect.signature(frontend.async_register_built_in_panel).parameters
    registered = PANEL_PATH in hass.data.get(frontend.DATA_PANELS, {})
    if not in_sidebar and "show_in_sidebar" not in params:
        if registered:
            frontend.async_remove_panel(hass, PANEL_PATH)
        return
    extra: dict[str, Any] = {}
    if "show_in_sidebar" in params:
        extra["show_in_sidebar"] = in_sidebar
    if registered:
        if "update" not in params:
            frontend.async_remove_panel(hass, PANEL_PATH)
        else:
            extra["update"] = True
    frontend.async_register_built_in_panel(
        hass,
        component_name="custom",
        sidebar_title="IPTV Manager",
        sidebar_icon="mdi:television-classic",
        frontend_url_path=PANEL_PATH,
        config={
            "_panel_custom": {
                "name": "iptv-manager-panel",
                "embed_iframe": False,
                "trust_external": False,
                "handle_safe_area": False,
                "module_url": module,
            }
        },
        require_admin=True,
        **extra,
    )


async def async_setup_entry(hass: HomeAssistant, entry: IPTVConfigEntry) -> bool:
    """Set up IPTV Manager: every playlist, then every TV."""
    if entry.data.get(CONF_ABSORBED):
        # An older-layout playlist entry (before sub-entries) merged into the hub; the hub removes it once it's up.
        return True

    data = IPTVData()
    entry.runtime_data = data
    for subentry in entry.subentries.values():
        if subentry.subentry_type == SUBENTRY_PLAYLIST:
            data.playlists[subentry.subentry_id] = PlaylistCoordinator(hass, entry, subentry)
    await asyncio.gather(*(p.async_start() for p in data.playlists.values()))

    for subentry in entry.subentries.values():
        if subentry.subentry_type == SUBENTRY_LIMIT:
            data.limits.append(Limit.from_data(subentry.title, subentry.data))
        elif subentry.subentry_type == SUBENTRY_TV_GROUP:
            data.groups.append(TVGroup.from_data(subentry.subentry_id, subentry.title, subentry.data))

    states = TVStateStore(hass)
    await states.async_load()
    for subentry in entry.subentries.values():
        if subentry.subentry_type == SUBENTRY_TV:
            tv = TV(hass, subentry, data, states)
            data.tvs[tv.player] = tv
            tv.async_start_tracking()

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    _async_show_panel(hass, bool(entry.options.get(CONF_SHOW_PANEL, True)))

    _async_remove_stale_devices(hass, entry, data)
    async_remove_stale_issues(hass, set(data.playlists))
    await _async_remove_stale_caches(hass, entry)
    for other in hass.config_entries.async_entries(DOMAIN):
        if other.data.get(CONF_ABSORBED) == entry.entry_id:
            hass.async_create_task(hass.config_entries.async_remove(other.entry_id))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: IPTVConfigEntry) -> bool:
    """Unload."""
    if entry.data.get(CONF_ABSORBED):
        return True
    for tv in entry.runtime_data.tvs.values():
        tv.async_shutdown()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Deleting IPTV Manager: drop the channel caches and TV state."""
    if entry.data.get(CONF_ABSORBED):
        return
    for subentry in entry.subentries.values():
        if subentry.subentry_type == SUBENTRY_PLAYLIST:
            await Store(hass, STORAGE_VERSION, store_key(subentry.subentry_id)).async_remove()
            await Store(hass, STORAGE_VERSION, epg_store_key(subentry.subentry_id)).async_remove()
            await hass.async_add_executor_job(remove_details, details_file(hass, subentry.subentry_id))
    await Store(hass, STORAGE_VERSION, TV_STATE_STORE).async_remove()
    async_remove_stale_issues(hass, None)
    if PANEL_PATH in hass.data.get(frontend.DATA_PANELS, {}):
        frontend.async_remove_panel(hass, PANEL_PATH)


async def _async_reload(hass: HomeAssistant, entry: IPTVConfigEntry) -> None:
    """Reload when a playlist or TV is added, changed or removed."""
    await hass.config_entries.async_reload(entry.entry_id)


# Cache files of a playlist: iptv_manager.<id> (channels) and iptv_manager.<id>_epg (guide).
_CACHE_FILE_RE = re.compile(rf"^{re.escape(DOMAIN)}\.([0-9A-Za-z]{{20,40}})(_epg)?$")


async def _async_remove_stale_caches(hass: HomeAssistant, entry: IPTVConfigEntry) -> None:
    """Delete the cache files of playlists that no longer exist (removed with their ✎ → Delete).

    Only names shaped like a playlist cache are touched, and never one that belongs to a
    playlist or to a config entry (caches from before sub-entries are keyed by entry id until merged).
    """
    keep = {s.subentry_id for s in entry.subentries.values() if s.subentry_type == SUBENTRY_PLAYLIST}
    keep |= {e.entry_id for e in hass.config_entries.async_entries(DOMAIN)}
    folder = hass.config.path(".storage")

    def _names() -> list[str]:
        try:
            return os.listdir(folder)
        except OSError:
            return []

    for name in await hass.async_add_executor_job(_names):
        if (match := _CACHE_FILE_RE.match(name)) is None or match.group(1) in keep:
            continue
        key = epg_store_key(match.group(1)) if match.group(2) else store_key(match.group(1))
        await Store(hass, STORAGE_VERSION, key).async_remove()
        _LOGGER.info("Removed the cache of a deleted playlist (%s)", name)

    # Program details files (<cache>/guide/<playlist id>.db) of deleted playlists
    details = details_file(hass, "x").parent

    def _stale_details() -> list[str]:
        try:
            names = os.listdir(details)
        except OSError:
            return []
        gone = []
        for name in names:
            pid = name.split(".", 1)[0]
            if name.endswith((".db", ".db.new")) and _CACHE_FILE_RE.match(f"{DOMAIN}.{pid}") and pid not in keep:
                remove_details(details / f"{pid}.db")
                gone.append(name)
        return gone

    for name in await hass.async_add_executor_job(_stale_details):
        _LOGGER.info("Removed the program details of a deleted playlist (%s)", name)


def _async_remove_stale_devices(hass: HomeAssistant, entry: ConfigEntry, data: IPTVData) -> None:
    """Remove playlist devices of deleted playlists (and playlist devices from before sub-entries)."""
    wanted = {(DOMAIN, pid) for pid in data.playlists} | {(DOMAIN, f"tv_{p}") for p in data.tvs}
    registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        ours = {i for i in device.identifiers if i[0] == DOMAIN}
        if ours and not ours & wanted:
            registry.async_remove_device(device.id)


# --------------------------------------------------------------------- migration
async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Merge every older-layout playlist entry (one per playlist) into one entry with sub-entries."""
    if entry.version > ENTRY_VERSION:
        return False
    if entry.version == ENTRY_VERSION:
        return True
    async with hass.data.setdefault(_MIGRATE_LOCK, asyncio.Lock()):
        if entry.version == ENTRY_VERSION:  # merged while waiting for the lock
            return True
        await _async_merge_old_entries(hass)
    return entry.version == ENTRY_VERSION


def _source_key(data: dict[str, Any]) -> str:
    if data.get(CONF_SOURCE_TYPE) == SOURCE_XTREAM:
        return f"xtream:{data.get(CONF_SERVER)}:{data.get('username')}"
    return f"m3u:{data.get(CONF_M3U_URL)}"


async def _async_merge_old_entries(hass: HomeAssistant) -> None:
    """Turn every version-1 entry into a playlist sub-entry of the oldest one.

    Media players become TV sub-entries; their app, launch delay and play method come
    from their oldest ("home") playlist, as before. Entity unique ids are rewritten so
    entity IDs stay the same; duplicate per-playlist TV entities are removed.
    """
    old = [e for e in hass.config_entries.async_entries(DOMAIN) if e.version < ENTRY_VERSION]
    if not old:
        return
    hub = old[0]
    _LOGGER.info("Merging %d IPTV playlist entr%s into one IPTV Manager entry", len(old), "ies" if len(old) > 1 else "y")
    ents = er.async_get(hass)

    def find(unique_id: str) -> str | None:
        return ents.async_get_entity_id(_platform_domain(unique_id), DOMAIN, unique_id)

    # The hub stops being a playlist itself before sub-entries are added.
    old_data = {e.entry_id: (dict(e.data), dict(e.options), e.title) for e in old}
    hass.config_entries.async_update_entry(
        hub, title=HUB_TITLE, data={}, options={}, unique_id=DOMAIN, version=ENTRY_VERSION
    )

    playlist_of: dict[str, str] = {}  # old entry id -> playlist sub-entry id
    for e in old:
        data, options, title = old_data[e.entry_id]
        settings = {k: options[k] for k in PLAYLIST_SETTINGS if k in options}
        subentry = ConfigSubentry(
            data=MappingProxyType({**data, **settings}),
            subentry_type=SUBENTRY_PLAYLIST,
            title=title,
            unique_id=_source_key(data),
        )
        hass.config_entries.async_add_subentry(hub, subentry)
        playlist_of[e.entry_id] = subentry.subentry_id
        # Channel cache moves to the playlist's new id.
        cache = await Store(hass, STORAGE_VERSION, store_key(e.entry_id)).async_load()
        if cache:
            await Store(hass, STORAGE_VERSION, store_key(subentry.subentry_id)).async_save(cache)
        await Store(hass, STORAGE_VERSION, store_key(e.entry_id)).async_remove()

    # TVs: every media player ticked anywhere, oldest playlist first.
    players: dict[str, list[str]] = {}
    for e in old:
        for player in old_data[e.entry_id][1].get(CONF_MEDIA_PLAYERS) or []:
            players.setdefault(player, []).append(e.entry_id)
    tv_of: dict[str, str] = {}
    for player, entry_ids in players.items():
        home = old_data[entry_ids[0]][1]
        volume = next(
            (v for eid in entry_ids if (v := (old_data[eid][1].get(CONF_VOLUME_PLAYERS) or {}).get(player))),
            None,
        )
        tv_data: dict[str, Any] = {
            CONF_PLAYER: player,
            CONF_IPTV_APP: home.get(CONF_IPTV_APP) or home.get(CONF_ANDROID_PACKAGE),
            CONF_APP_NAMES: home.get(CONF_APP_NAMES) or {},
            CONF_PLAYLISTS: [playlist_of[eid] for eid in entry_ids],
        }
        for key in (CONF_APP_LAUNCH_DELAY, CONF_PLAY_METHOD):
            if key in home:
                tv_data[key] = home[key]
        if volume:
            tv_data[CONF_VOLUME_PLAYER] = volume
        tv_data = {k: v for k, v in tv_data.items() if v is not None}
        subentry = ConfigSubentry(
            data=MappingProxyType(tv_data),
            subentry_type=SUBENTRY_TV,
            title=tv_title(hass, player),
            unique_id=player,
        )
        hass.config_entries.async_add_subentry(hub, subentry)
        tv_of[player] = subentry.subentry_id

    # Entities: keep entity IDs by giving the existing registry entries their new ids.
    def move(old_uid: str, new_uid: str, subentry_id: str) -> None:
        if (entity_id := find(old_uid)) is None:
            return
        if find(new_uid) is not None:  # already taken: drop the duplicate
            ents.async_remove(entity_id)
            return
        try:
            ents.async_update_entity(
                entity_id,
                new_unique_id=new_uid,
                config_entry_id=hub.entry_id,
                config_subentry_id=subentry_id,
            )
        except TypeError:  # older registry API: the platform fixes the sub-entry on setup
            ents.async_update_entity(entity_id, new_unique_id=new_uid, config_entry_id=hub.entry_id)

    def drop(uid: str) -> None:
        if (entity_id := find(uid)) is not None:
            ents.async_remove(entity_id)

    for e in old:
        eid, pid = e.entry_id, playlist_of[e.entry_id]
        for key in ("refresh", "channel_count", "last_refresh"):
            move(f"{eid}_{key}", f"{pid}_{key}", pid)
        group_used = False
        for player in old_data[eid][1].get(CONF_MEDIA_PLAYERS) or []:
            tid = tv_of[player]
            if players[player][0] == eid:  # home playlist: its entities become the TV's
                move(f"{eid}_{player}_channel", f"tv_{player}_channel", tid)
                move(f"{eid}_{player}_next", f"tv_{player}_next", tid)
                move(f"{eid}_{player}_previous", f"tv_{player}_previous", tid)
                if not group_used:
                    move(f"{eid}_group", f"tv_{player}_group", tid)
                    group_used = True
            else:
                for key in ("channel", "next", "previous"):
                    drop(f"{eid}_{player}_{key}")
        if not group_used:
            drop(f"{eid}_group")
    for player, tid in tv_of.items():
        if (entity_id := find(f"playlist_{player}")) is not None:
            try:
                ents.async_update_entity(entity_id, config_entry_id=hub.entry_id, config_subentry_id=tid)
            except TypeError:
                ents.async_update_entity(entity_id, config_entry_id=hub.entry_id)

    # Active playlists (0.9+) -> TV state.
    active_store = Store(hass, 1, f"{DOMAIN}.active_playlists")
    active = (await active_store.async_load() or {}).get("active") or {}
    tv_state = {
        player: {"active": playlist_of[eid]}
        for player, eid in active.items()
        if player in tv_of and eid in playlist_of
    }
    await Store(hass, STORAGE_VERSION, TV_STATE_STORE).async_save(tv_state)
    await active_store.async_remove()

    hass.config_entries.async_update_entry(hub, data={CONF_LEGACY_IDS: playlist_of})
    for e in old[1:]:
        hass.config_entries.async_update_entry(
            e, data={CONF_ABSORBED: hub.entry_id}, options={}, version=ENTRY_VERSION
        )
    _LOGGER.info(
        "IPTV Manager: %d playlist(s) and %d TV(s) set up from the old entries",
        len(playlist_of),
        len(tv_of),
    )


def _platform_domain(unique_id: str) -> str:
    """Entity domain from our unique id pattern."""
    if unique_id.endswith(("_channel_count", "_last_refresh")):  # before "_refresh"
        return "sensor"
    if unique_id.endswith(("_refresh", "_next", "_previous")):
        return "button"
    return "select"
