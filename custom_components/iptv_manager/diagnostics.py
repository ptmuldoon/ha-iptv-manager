"""Download diagnostics: settings, playlist and TV state for bug reports, without logins."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, __version__ as HA_VERSION
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from .const import CONF_EPG_URL, CONF_LEGACY_IDS, CONF_M3U_URL, CONF_SERVER, DOMAIN
from .coordinator import IPTVConfigEntry, PlaylistCoordinator
from .player import player_platform
from .tv import TV

# The login, the M3U and guide links (they usually hold the login) and the provider's server.
TO_REDACT = {CONF_USERNAME, CONF_PASSWORD, CONF_M3U_URL, CONF_EPG_URL, CONF_SERVER, CONF_LEGACY_IDS}


def _settings(data: Any) -> dict[str, Any]:
    """A sub-entry's settings, redacted, with long lists (category checklists and order) as counts."""
    out = dict(async_redact_data(dict(data), TO_REDACT))
    for key, value in out.items():
        if isinstance(value, (list, dict)) and len(value) > 10:
            out[key] = f"{len(value)} items"
    return out


def _playlist(playlist: PlaylistCoordinator) -> dict[str, Any]:
    data = playlist.data
    account = dict(playlist.account or {})
    if account.get("expires"):
        account["expires"] = dt_util.utc_from_timestamp(account["expires"]).isoformat()
    return {
        "title": playlist.title,
        "source": playlist.source_type,
        "settings": _settings(playlist.settings),
        "loaded": data is not None,
        "channels": len(data.channels) if data else 0,
        "groups": len(data.groups) if data else 0,
        "visible_channels": len(playlist.visible_channels),
        "visible_groups": len(playlist.visible_groups),
        "last_refresh": playlist.last_refresh.isoformat() if playlist.last_refresh else None,
        "refresh_interval_hours": playlist.update_interval.total_seconds() / 3600
        if playlist.update_interval
        else None,
        "last_update_success": playlist.last_update_success,
        "problem": playlist.problem,
        "last_error": playlist.last_error,  # already scrubbed of logins
        "account": account or None,
        "programme_guide": _guide(playlist),
    }


def _guide(playlist: PlaylistCoordinator) -> dict[str, Any] | None:
    """M3U guide state: where the links come from and how many channels it covers (no links)."""
    if playlist.epg_source is None:
        return None
    guide = playlist.guide
    channels = playlist.data.channels if playlist.data else []
    matched = sum(1 for ch in channels if guide and guide.channel_key(ch.tvg_id, ch.name)) if guide else 0
    return {
        "links_from": playlist.epg_source,
        "links": len(playlist.epg_urls),
        "fetched": playlist.epg_fetched.isoformat() if playlist.epg_fetched else None,
        "guide_channels_with_programmes": guide.channel_count if guide else 0,
        "playlist_channels_matched": matched,
        "playlist_channels_with_tvg_id": sum(1 for ch in channels if ch.tvg_id),
        "last_error": playlist.epg_error,
    }


def _tv(hass: HomeAssistant, tv: TV) -> dict[str, Any]:
    state = hass.states.get(tv.player)
    now = getattr(tv, "now_playing", None)
    return {
        "name": tv.name,
        "media_player": tv.player,
        "integration": player_platform(hass, tv.player),
        "player_state": state.state if state else None,
        "open_app": state.attributes.get("app_id") if state else None,
        "settings": _settings(tv.settings),
        "playlists": [p.title for p in tv.playlists],
        "active_playlist": tv.active.title if tv.active else None,
        "group": tv.group,
        "now_playing": f"{now.number} {now.name}" if now else None,
        "follows_app": tv.follows_app,
        "app_last_tune": tv.app_watch.last_seen,  # "<stream id> at <time>"
        "last_tune_check": tv.last_tune_check,  # did the app open the channel typed?
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: IPTVConfigEntry
) -> dict[str, Any]:
    """Diagnostics for the IPTV Manager entry."""
    integration = await async_get_integration(hass, DOMAIN)
    data = getattr(entry, "runtime_data", None)
    issues = [
        {"id": issue_id, "translation_key": issue.translation_key, "severity": issue.severity}
        for (domain, issue_id), issue in ir.async_get(hass).issues.items()
        if domain == DOMAIN
    ]
    return {
        "version": str(integration.version),
        "home_assistant": HA_VERSION,
        "entry": {
            "title": entry.title,
            "version": entry.version,
            "state": str(entry.state),
            "data": async_redact_data(dict(entry.data), TO_REDACT),
        },
        "playlists": {pid: _playlist(p) for pid, p in data.playlists.items()} if data else {},
        "tvs": [_tv(hass, tv) for tv in data.tvs.values()] if data else [],
        "issues": issues,
    }
