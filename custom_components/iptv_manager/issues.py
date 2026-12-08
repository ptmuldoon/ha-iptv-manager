"""Repairs: a playlist whose login is refused, or whose subscription runs out soon."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from .const import DOMAIN

if TYPE_CHECKING:
    from .coordinator import PlaylistCoordinator

EXPIRY_WARNING = timedelta(days=7)

PROBLEM_LOGIN = "login"  # login / URL refused
PROBLEM_EXPIRED = "expired"  # Xtream account status Expired (or Disabled, Banned...)


def _login_issue(playlist_id: str) -> str:
    return f"login_{playlist_id}"


def _expiring_issue(playlist_id: str) -> str:
    return f"expiring_{playlist_id}"


def _epg_issue(playlist_id: str) -> str:
    return f"epg_{playlist_id}"


@callback
def async_update_epg_issue(hass: HomeAssistant, playlist: PlaylistCoordinator, reason: str | None) -> None:
    """Warn when an M3U playlist's programme guide can't be loaded (None clears it)."""
    if reason is None:
        ir.async_delete_issue(hass, DOMAIN, _epg_issue(playlist.playlist_id))
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        _epg_issue(playlist.playlist_id),
        is_fixable=False,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="epg_failed",
        translation_placeholders={"playlist": playlist.title, "reason": reason},
    )


@callback
def async_update_issues(hass: HomeAssistant, playlist: PlaylistCoordinator) -> None:
    """Raise or clear this playlist's Repairs issues after a refresh."""
    pid = playlist.playlist_id
    problem = playlist.problem
    if problem in (PROBLEM_LOGIN, PROBLEM_EXPIRED):
        ir.async_create_issue(
            hass,
            DOMAIN,
            _login_issue(pid),
            is_fixable=True,
            is_persistent=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key="account_expired" if problem == PROBLEM_EXPIRED else "login_refused",
            translation_placeholders={"playlist": playlist.title},
            data={"entry_id": playlist.config_entry.entry_id, "playlist_id": pid},
        )
    elif problem is None:
        ir.async_delete_issue(hass, DOMAIN, _login_issue(pid))
    # A connection problem leaves the login issue as it was: the login wasn't checked.

    expires = (playlist.account or {}).get("expires")
    now = dt_util.utcnow()
    when = dt_util.utc_from_timestamp(expires) if expires else None
    if when is not None and now < when <= now + EXPIRY_WARNING and problem is None:
        ir.async_create_issue(
            hass,
            DOMAIN,
            _expiring_issue(pid),
            is_fixable=False,
            is_persistent=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="account_expiring",
            translation_placeholders={
                "playlist": playlist.title,
                "date": dt_util.as_local(when).strftime("%Y-%m-%d %H:%M"),
            },
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, _expiring_issue(pid))


@callback
def async_remove_stale_issues(hass: HomeAssistant, playlist_ids: set[str] | None) -> None:
    """Delete issues of playlists that no longer exist (None: every issue)."""
    registry = ir.async_get(hass)
    for domain, issue_id in list(registry.issues):
        if domain != DOMAIN:
            continue
        pid = issue_id.split("_", 1)[-1]
        if playlist_ids is None or pid not in playlist_ids:
            ir.async_delete_issue(hass, DOMAIN, issue_id)
