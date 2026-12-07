"""Base entities: playlist entities (on a playlist device) and TV entities (on the TV)."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.device import async_entity_id_to_device
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, SOURCE_XTREAM
from .coordinator import PlaylistCoordinator
from .tv import TV


def player_name(hass: HomeAssistant, entity_id: str) -> str:
    """Friendly name of a media player, falling back to its object id."""
    if (state := hass.states.get(entity_id)) is not None:
        return state.name
    return entity_id.split(".", 1)[-1].replace("_", " ").title()


def tv_title(hass: HomeAssistant, entity_id: str) -> str:
    """A TV's name: its device's name (e.g. "Family Room TV"), else the player's name."""
    if (device := async_entity_id_to_device(hass, entity_id)) is not None:
        if name := device.name_by_user or device.name:
            return name
    return player_name(hass, entity_id)


class PlaylistEntity(CoordinatorEntity[PlaylistCoordinator]):
    """Entity of one playlist, on that playlist's service device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: PlaylistCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.playlist_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.playlist_id)},
            name=coordinator.title,
            manufacturer="IPTV Manager",
            model="Xtream Codes" if coordinator.source_type == SOURCE_XTREAM else "M3U playlist",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def available(self) -> bool:
        """Stay available on a failed refresh as long as a playlist is loaded."""
        return self.coordinator.data is not None


class TVEntity(Entity):
    """Entity of one TV, on the TV's own device (or an IPTV device if it has none).

    Unique ids are tied to the media player, so they survive re-adding the TV.
    """

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, tv: TV, key: str, name: str) -> None:
        self.tv = tv
        self._attr_unique_id = f"tv_{tv.player}_{key}" if key != "playlist" else f"playlist_{tv.player}"
        # Sit on the player's own device (HA 2026.12+: device_entry, not a borrowed device_info).
        if (device := async_entity_id_to_device(tv.hass, tv.player)) is not None:
            self.device_entry = device
            self._attr_name = name
        else:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, f"tv_{tv.player}")},
                name=tv.name,
                manufacturer="IPTV Manager",
                model="TV",
                entry_type=DeviceEntryType.SERVICE,
            )
            self._attr_name = name

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.tv.async_add_listener(self.async_write_ha_state))
        # Also redraw when one of the TV's playlists downloads again.
        for playlist in self.tv.playlists:
            self.async_on_remove(playlist.async_add_listener(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        active = self.tv.active
        return active is not None and active.data is not None
