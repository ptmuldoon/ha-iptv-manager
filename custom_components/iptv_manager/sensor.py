"""Sensors: channel count and last refresh time."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import IPTVConfigEntry, PlaylistCoordinator
from .entity import PlaylistEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IPTVConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors of every playlist."""
    for playlist in entry.runtime_data.playlists.values():
        async_add_entities(
            [IPTVChannelCountSensor(playlist), IPTVLastRefreshSensor(playlist)],
            config_subentry_id=playlist.playlist_id,
        )


class IPTVChannelCountSensor(PlaylistEntity, SensorEntity):
    """Number of channels in the playlist."""

    _attr_name = "Channels"
    _attr_icon = "mdi:television-classic"
    _attr_native_unit_of_measurement = "channels"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: PlaylistCoordinator) -> None:
        super().__init__(coordinator, "channel_count")

    @property
    def native_value(self) -> int | None:
        return len(self.coordinator.data.channels) if self.coordinator.data else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        # Only counts here: full channel lists would bloat the recorder database.
        data = self.coordinator.data
        return {
            "groups": len(data.groups) if data else 0,
            "visible_channels": len(self.coordinator.visible_channels),
            "visible_groups": len(self.coordinator.visible_groups),
            "source": self.coordinator.source_type,
            "last_refresh_ok": self.coordinator.last_update_success,
        }


class IPTVLastRefreshSensor(PlaylistEntity, SensorEntity):
    """When the playlist was last downloaded successfully."""

    _attr_name = "Last refresh"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: PlaylistCoordinator) -> None:
        super().__init__(coordinator, "last_refresh")

    @property
    def native_value(self) -> datetime | None:
        return self.coordinator.last_refresh
