"""Buttons: refresh per playlist, next/previous channel per TV."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import IPTVConfigEntry, PlaylistCoordinator
from .entity import PlaylistEntity, TVEntity
from .tv import TV


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IPTVConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up buttons."""
    for playlist in entry.runtime_data.playlists.values():
        async_add_entities([IPTVRefreshButton(playlist)], config_subentry_id=playlist.playlist_id)
    for tv in entry.runtime_data.tvs.values():
        async_add_entities(
            [TVStepButton(tv, +1), TVStepButton(tv, -1)], config_subentry_id=tv.subentry_id
        )


class IPTVRefreshButton(PlaylistEntity, ButtonEntity):
    """Download the playlist now."""

    _attr_name = "Refresh playlist"
    _attr_icon = "mdi:playlist-refresh"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: PlaylistCoordinator) -> None:
        super().__init__(coordinator, "refresh")

    async def async_press(self) -> None:
        await self.coordinator.async_request_refresh()
        await self.coordinator.async_request_guide_refresh()


class TVStepButton(TVEntity, ButtonEntity):
    """Channel up / down within the TV's active playlist and group."""

    def __init__(self, tv: TV, delta: int) -> None:
        direction = "next" if delta > 0 else "previous"
        super().__init__(tv, direction, f"{direction.capitalize()} channel")
        self._delta = delta
        self._attr_icon = "mdi:skip-next" if delta > 0 else "mdi:skip-previous"

    async def async_press(self) -> None:
        await self.tv.async_step(self._delta, context=self._context)
