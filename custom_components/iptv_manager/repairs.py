"""Repairs fix flow: enter a new login (Xtream) or playlist URL (M3U) for a playlist."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import data_entry_flow
from homeassistant.components.repairs import RepairsFlow
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import CannotConnect, InvalidAuth, InvalidPlaylist, scrub, validate_m3u, validate_xtream
from .const import CONF_M3U_URL, CONF_SERVER, CONF_SOURCE_TYPE, CONF_USER_AGENT, SOURCE_XTREAM

_LOGGER = logging.getLogger(__name__)


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None
) -> RepairsFlow:
    """A login_<playlist id> issue opens the login form."""
    return LoginFixFlow(data or {})


class LoginFixFlow(RepairsFlow):
    """Ask for the playlist's new login or URL, check it, save it."""

    def __init__(self, data: dict[str, Any]) -> None:
        self._entry_id = data.get("entry_id")
        self._playlist_id = data.get("playlist_id")
        self._reason = ""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> data_entry_flow.FlowResult:
        return await self.async_step_login()

    async def async_step_login(
        self, user_input: dict[str, Any] | None = None
    ) -> data_entry_flow.FlowResult:
        entry = self.hass.config_entries.async_get_entry(self._entry_id or "")
        subentry = entry.subentries.get(self._playlist_id or "") if entry else None
        if entry is None or subentry is None:
            return self.async_abort(reason="playlist_gone")
        current = subentry.data
        xtream = current.get(CONF_SOURCE_TYPE) == SOURCE_XTREAM
        errors: dict[str, str] = {}

        if user_input is not None:
            new = dict(current)
            if xtream:
                new[CONF_USERNAME] = user_input[CONF_USERNAME].strip()
                # An empty password keeps the saved one (as in the playlist's ✎ form).
                if password := user_input.get(CONF_PASSWORD):
                    new[CONF_PASSWORD] = password
            else:
                new[CONF_M3U_URL] = user_input[CONF_M3U_URL].strip()
            session = async_get_clientsession(self.hass)
            try:
                if xtream:
                    await validate_xtream(
                        session, new[CONF_SERVER], new[CONF_USERNAME], new[CONF_PASSWORD],
                        new.get(CONF_USER_AGENT),
                    )
                else:
                    await validate_m3u(session, new[CONF_M3U_URL], new.get(CONF_USER_AGENT))
            except (CannotConnect, InvalidAuth, InvalidPlaylist) as err:
                self._reason = scrub(str(err)) or type(err).__name__
                _LOGGER.warning("%s: new login check failed: %s", subentry.title, self._reason)
                errors["base"] = (
                    "invalid_auth"
                    if isinstance(err, InvalidAuth)
                    else "invalid_playlist" if isinstance(err, InvalidPlaylist) else "cannot_connect"
                )
            else:
                # Saving the sub-entry reloads IPTV Manager, which downloads the playlist
                # again and clears this issue.
                self.hass.config_entries.async_update_subentry(entry, subentry, data=new)
                return self.async_create_entry(data={})

        if xtream:
            schema = vol.Schema(
                {
                    vol.Required(CONF_USERNAME, default=current.get(CONF_USERNAME, "")): str,
                    vol.Optional(CONF_PASSWORD): selector.TextSelector(
                        selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                    ),
                }
            )
        else:
            schema = vol.Schema(
                {
                    vol.Required(CONF_M3U_URL): selector.TextSelector(
                        selector.TextSelectorConfig(type=selector.TextSelectorType.URL)
                    ),
                }
            )
        return self.async_show_form(
            step_id="login" if xtream else "url",
            data_schema=schema,
            errors=errors,
            description_placeholders={"playlist": subentry.title, "reason": self._reason},
        )

    async def async_step_url(
        self, user_input: dict[str, Any] | None = None
    ) -> data_entry_flow.FlowResult:
        """The M3U form (same logic, its own texts)."""
        return await self.async_step_login(user_input)
