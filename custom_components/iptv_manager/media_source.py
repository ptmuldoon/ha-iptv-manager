"""Expose playlists in the Home Assistant media browser.

Lets you pick a channel from Media > IPTV and play it on any media player that
can take a stream URL (Cast, Kodi, VLC, DLNA, browser, ...).

Identifiers:  ""  ->  "<playlist id>"  ->  "<playlist id>/g/<group index>"  ->  "<playlist id>/c/<channel index>"
"""

from __future__ import annotations

from homeassistant.components.media_player import MediaClass, MediaType
from homeassistant.components.media_source.error import Unresolvable
from homeassistant.components.media_source.models import (
    BrowseMediaSource,
    MediaSource,
    MediaSourceItem,
    PlayMedia,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from .const import CONF_ABSORBED, DOMAIN
from .coordinator import PlaylistCoordinator
from .models import Channel


async def async_get_media_source(hass: HomeAssistant) -> MediaSource:
    """Set up the IPTV media source."""
    return IPTVMediaSource(hass)


class IPTVMediaSource(MediaSource):
    """Browse and resolve IPTV channels."""

    name = "IPTV"

    def __init__(self, hass: HomeAssistant) -> None:
        super().__init__(DOMAIN)
        self.hass = hass

    def _coordinators(self) -> dict[str, PlaylistCoordinator]:
        """Loaded playlists that have channels, by playlist id."""
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if entry.state is ConfigEntryState.LOADED and not entry.data.get(CONF_ABSORBED):
                return {pid: p for pid, p in entry.runtime_data.playlists.items() if p.data}
        return {}

    def _coordinator(self, entry_id: str) -> PlaylistCoordinator:
        if (coordinator := self._coordinators().get(entry_id)) is None:
            raise Unresolvable(f"Unknown IPTV playlist {entry_id}")
        return coordinator

    async def async_resolve_media(self, item: MediaSourceItem) -> PlayMedia:
        """Turn a channel identifier into its stream URL."""
        try:
            entry_id, kind, index = item.identifier.split("/")
            if kind != "c":
                raise ValueError
            channel = self._coordinator(entry_id).data.channels[int(index)]
        except (ValueError, IndexError) as err:
            raise Unresolvable(f"Unknown channel {item.identifier}") from err
        return PlayMedia(channel.url, channel.mime_type)

    async def async_browse_media(self, item: MediaSourceItem) -> BrowseMediaSource:
        """Browse playlists > groups > channels."""
        identifier = item.identifier or ""
        if not identifier:
            return self._directory(
                "",
                self.name,
                [
                    self._directory(entry_id, c.title)
                    for entry_id, c in self._coordinators().items()
                ],
            )

        parts = identifier.split("/")
        coordinator = self._coordinator(parts[0])

        if len(parts) == 1:
            return self._directory(
                identifier,
                coordinator.title,
                [
                    self._directory(f"{parts[0]}/g/{i}", group)
                    for i, group in enumerate(coordinator.visible_groups)
                ],
            )

        if len(parts) == 3 and parts[1] == "g":
            try:
                group = coordinator.visible_groups[int(parts[2])]
            except (ValueError, IndexError) as err:
                raise Unresolvable(f"Unknown group {identifier}") from err
            return self._directory(
                identifier,
                group,
                [self._channel(parts[0], ch) for ch in coordinator.channels_in_group(group)],
                children_class=MediaClass.CHANNEL,
            )

        raise Unresolvable(f"Unknown identifier {identifier}")

    def _directory(
        self,
        identifier: str,
        title: str,
        children: list[BrowseMediaSource] | None = None,
        children_class: str = MediaClass.DIRECTORY,
    ) -> BrowseMediaSource:
        return BrowseMediaSource(
            domain=DOMAIN,
            identifier=identifier,
            media_class=MediaClass.DIRECTORY,
            media_content_type=MediaType.CHANNELS,
            title=title,
            can_play=False,
            can_expand=True,
            children=children,
            children_media_class=children_class,
        )

    def _channel(self, entry_id: str, channel: Channel) -> BrowseMediaSource:
        return BrowseMediaSource(
            domain=DOMAIN,
            identifier=f"{entry_id}/c/{channel.index}",
            media_class=MediaClass.CHANNEL,
            media_content_type=channel.mime_type,
            title=f"{channel.number} · {channel.name}",
            can_play=True,
            can_expand=False,
            thumbnail=channel.logo,
        )
