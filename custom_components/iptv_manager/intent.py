"""Voice: the IPTVPlayChannel intent ("watch ESPN", "put on channel 205 in the bedroom").

Home Assistant loads this file itself (intent platform). The handler also becomes a tool
for AI conversation agents. Sentences for the built-in Assist agent ship separately as
custom_sentences/en/iptv_manager.yaml (see the README), because an integration can't add
sentences to the built-in agent.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import (
    area_registry as ar,
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
    intent,
)

try:  # Home Assistant 2026.11+ validates slots with probatio
    import probatio as _schema
except ImportError:  # older versions
    import voluptuous as _schema

from .const import CONF_ABSORBED, DOMAIN, SOURCE_VOICE
from .models import search_channels

if TYPE_CHECKING:
    from .tv import TV

INTENT_PLAY_CHANNEL = "IPTVPlayChannel"


async def async_setup_intents(hass: HomeAssistant) -> None:
    """Register the integration's intents."""
    intent.async_register(hass, PlayChannelIntent())


def _area_id(hass: HomeAssistant, name: str) -> str | None:
    """Area id for an area's name, alias or id."""
    areas = ar.async_get(hass)
    if (area := areas.async_get_area(name)) is not None:
        return area.id
    wanted = name.strip().casefold()
    for area in areas.async_list_areas():
        if area.name.casefold() == wanted or any(a.strip().casefold() == wanted for a in area.aliases):
            return area.id
    return None


def _player_area(hass: HomeAssistant, entity_id: str) -> str | None:
    """A media player's area: the entity's own, else its device's."""
    entry = er.async_get(hass).async_get(entity_id)
    if entry is None:
        return None
    if entry.area_id:
        return entry.area_id
    if entry.device_id and (device := dr.async_get(hass).async_get(entry.device_id)):
        return device.area_id
    return None


def _pick_tv(hass: HomeAssistant, tvs: list[TV], area_name: str | None, device_id: str | None) -> TV:
    """The TV in the named area, else in the voice device's area, else the only TV."""
    if area_name:
        if (area_id := _area_id(hass, area_name)) is None:
            raise intent.IntentHandleError(f"There's no area called {area_name}")
        in_area = [tv for tv in tvs if _player_area(hass, tv.player) == area_id]
        if not in_area:
            raise intent.IntentHandleError(f"There's no IPTV TV in the {area_name}")
        return in_area[0]
    if device_id and (device := dr.async_get(hass).async_get(device_id)) and device.area_id:
        in_area = [tv for tv in tvs if _player_area(hass, tv.player) == device.area_id]
        if in_area:
            return in_area[0]
    if len(tvs) == 1:
        return tvs[0]
    names = ", ".join(tv.name for tv in tvs)
    raise intent.IntentHandleError(f"Which TV? Say the room, for example in the living room. TVs: {names}")


def _find(playlist, query: str):
    """The channel for a spoken name, also trying it without "the" and "channel"
    ("the golf channel" -> "golf channel" -> "golf")."""
    tries = [query]
    words = query.split()
    if words and words[0].casefold() == "the":
        words = words[1:]
        tries.append(" ".join(words))
    if len(words) > 1 and words[-1].casefold() == "channel":
        tries.append(" ".join(words[:-1]))
    for text in tries:
        if not text:
            continue
        if text.isdigit():
            if (channel := playlist.find_channel(text)) is not None:
                return channel
            continue
        # The search ranking prefers "US: ESPN HD" over "NCAAF 01: ESPN" for "espn".
        if found := search_channels(playlist.channels_in_group(None), text, 1):
            return found[0]
    return None


class PlayChannelIntent(intent.IntentHandler):
    """Tune an IPTV Manager TV to a channel by name or number."""

    intent_type = INTENT_PLAY_CHANNEL
    description = (
        "Changes the channel on a TV controlled by IPTV Manager. Give the channel's name "
        "(for example ESPN) or number, and optionally the room the TV is in."
    )

    @property
    def slot_schema(self) -> dict:
        return {
            _schema.Required("channel"): intent.non_empty_string,
            _schema.Optional("area"): cv.string,
        }

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        hass = intent_obj.hass
        slots = self.async_validate_slots(intent_obj.slots)
        query = slots["channel"]["value"].strip()
        area_name = slots.get("area", {}).get("value")

        hub = next(
            (
                entry
                for entry in hass.config_entries.async_entries(DOMAIN)
                if entry.state is ConfigEntryState.LOADED and not entry.data.get(CONF_ABSORBED)
            ),
            None,
        )
        if hub is None or not hub.runtime_data.tvs:
            raise intent.IntentHandleError("IPTV Manager has no TVs set up")
        tv = _pick_tv(hass, list(hub.runtime_data.tvs.values()), area_name, intent_obj.device_id)

        if (playlist := tv.active) is None or playlist.data is None:
            raise intent.IntentHandleError(f"{tv.name} has no playlist loaded")
        if (channel := _find(playlist, query)) is None:
            raise intent.IntentHandleError(f"I couldn't find {query} in {playlist.title}")
        try:
            await tv.async_play(channel, playlist, source=SOURCE_VOICE, context=intent_obj.context)
        except HomeAssistantError as err:
            raise intent.IntentHandleError(f"Couldn't change {tv.name}: {err}") from err

        response = intent_obj.create_response()
        response.async_set_speech(f"Switching {tv.name} to {channel.name}")
        return response
