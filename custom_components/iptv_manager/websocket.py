"""WebSocket commands used by the remote card."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv

from .discovery import async_installed_packages


@callback
def async_setup_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_installed_apps)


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
