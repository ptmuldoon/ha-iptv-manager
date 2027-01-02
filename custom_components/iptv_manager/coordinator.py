"""Playlists: download every X hours, cache, channel filter. Plus the runtime data."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import hashlib
from urllib.parse import urlencode
import logging
from pathlib import Path
import time
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_change, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    InvalidAuth,
    IPTVError,
    fetch_m3u_text,
    fetch_xtream_channels,
    fetch_xtream_epg,
    scrub,
    stream_epg,
)
from .const import (
    ALL_GROUPS,
    CONF_CHANNEL_FILTER,
    CONF_CHECK_CHANNELS,
    CONF_EPG_INTERVAL,
    CONF_EPG_URL,
    CONF_FULL_GUIDE,
    CONF_GROUP_ORDER,
    CONF_HIDDEN_GROUPS,
    CONF_HIDE_ADULT,
    CONF_KNOWN_GROUPS,
    CONF_LIVE_ONLY,
    CONF_M3U_URL,
    CONF_OUTPUT_FORMAT,
    CONF_SERVER,
    CONF_SHOWN_GROUPS,
    CONF_SOURCE_TYPE,
    CONF_REFRESH_TIME,
    CONF_UPDATE_INTERVAL,
    CONF_USER_AGENT,
    DEFAULT_CHECK_CHANNELS,
    DEFAULT_OUTPUT_FORMAT,
    DEFAULT_EPG_INTERVAL,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    FILTER_ALL,
    SOURCE_XTREAM,
    STORAGE_VERSION,
)
from . import guide_details, streamcheck
from .epg import Guide, XmltvReader, loose_name, airing, game_rank, header_epg_urls, loop_channel_title, split_urls, title_words
from .issues import PROBLEM_EXPIRED, PROBLEM_LOGIN, async_update_epg_issue, async_update_issues
from .groups import TVGroup, find_group
from .limits import Limit
from .models import (
    Channel,
    Playlist,
    find_channel,
    ordered_groups,
    parse_m3u,
    search_channels,
    visible_groups,
    xtream_stream_id,
)

if TYPE_CHECKING:
    from .tv import TV

_LOGGER = logging.getLogger(__name__)

DOWN_MEMORY = 1800  # seconds a channel found down is skipped by next/previous
WORKED_MEMORY = 60  # seconds a channel that worked isn't checked again


@dataclass
class IPTVData:
    """Runtime data of the IPTV Manager entry."""

    playlists: dict[str, PlaylistCoordinator] = field(default_factory=dict)  # by sub-entry id
    tvs: dict[str, TV] = field(default_factory=dict)  # by media player entity_id
    limits: list[Limit] = field(default_factory=list)  # per-user limits
    groups: list[TVGroup] = field(default_factory=list)  # TV groups (tuned together)

    def playlist(self, wanted: str | None) -> PlaylistCoordinator | None:
        """A playlist by sub-entry id or name (case-insensitive)."""
        if not wanted:
            return None
        if wanted in self.playlists:
            return self.playlists[wanted]
        folded = wanted.strip().casefold()
        return next((p for p in self.playlists.values() if p.title.casefold() == folded), None)

    def tv_group(self, wanted: str | None) -> TVGroup | None:
        """A TV group by sub-entry id, name or alias (case-insensitive)."""
        return find_group(self.groups, wanted)


type IPTVConfigEntry = ConfigEntry[IPTVData]


def channel_label(channel: Channel) -> str:
    """Label shown in select dropdowns."""
    return f"{channel.number} · {channel.name}"


def store_key(playlist_id: str) -> str:
    """Storage key of a playlist's channel cache."""
    return f"{DOMAIN}.{playlist_id}"


def _live_keys_of(guide: Guide) -> set[str]:
    """Work out (and keep) the guide channels that mark live airings."""
    return guide.live_keys


def details_file(hass: HomeAssistant, playlist_id: str) -> Path:
    """<config>/.cache/iptv_manager/guide/<playlist id>.db: program details."""
    cache_path = getattr(hass.config, "cache_path", None)
    folder = cache_path(DOMAIN, "guide") if cache_path else hass.config.path(".cache", DOMAIN, "guide")
    return Path(folder) / f"{playlist_id}.db"


def epg_store_key(playlist_id: str) -> str:
    """Storage key of an M3U playlist's programme guide cache."""
    return f"{DOMAIN}.{playlist_id}_epg"


def parse_refresh_time(value: Any) -> tuple[int, int, int] | None:
    """ "04:30" / "04:30:00" -> (4, 30, 0); empty or unreadable -> None."""
    parts = str(value or "").strip().split(":")
    try:
        hour, minute, second = (int(p) for p in (parts + ["0", "0"])[:3])
    except ValueError:
        return None
    if not (0 <= hour < 24 and 0 <= minute < 60 and 0 <= second < 60):
        return None
    return hour, minute, second


def last_daily(now: datetime, at: tuple[int, int, int]) -> datetime:
    """The last time the daily `at` (local time) came round, at or before `now` (local)."""
    hour, minute, second = at
    today = now.replace(hour=hour, minute=minute, second=second, microsecond=0)
    return today if today <= now else today - timedelta(days=1)


EPG_RETRY = timedelta(hours=1)
EPG_WINDOW_BEFORE = 3 * 3600
EPG_KEEP_EXTRA = 18 * 3600  # programmes kept beyond the next download, in case it's late
EPG_WINDOW_MAX = 8 * 86400


class PlaylistCoordinator(DataUpdateCoordinator[Playlist]):
    """Downloads and holds one playlist (a playlist sub-entry)."""

    config_entry: IPTVConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: IPTVConfigEntry, subentry: ConfigSubentry
    ) -> None:
        self.subentry = subentry
        hours = float(subentry.data.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL))
        # A daily refresh time replaces the interval (refreshed then by async_start's timer).
        self.refresh_time = parse_refresh_time(subentry.data.get(CONF_REFRESH_TIME))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {subentry.title}",
            update_interval=None if self.refresh_time else timedelta(hours=max(hours, 1)),
        )
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, store_key(subentry.subentry_id)
        )
        self._cached: Playlist | None = None
        self.last_refresh: datetime | None = None
        # Xtream account details from the last login (api.account_summary), kept in the cache.
        self.account: dict[str, Any] | None = None
        # Why the last download failed: issues.PROBLEM_LOGIN / PROBLEM_EXPIRED, "connect", or None.
        self.problem: str | None = None
        self.last_error: str | None = None  # scrubbed reason, never contains the login
        self._visible_cache: tuple[int, list[str], list[Channel]] | None = None
        self._by_name: tuple[int, dict[str, Channel]] | None = None
        self._by_stream: tuple[int, dict[str, Channel]] | None = None
        # stream id -> (unix time the cached programmes go stale, programmes)
        self._epg: dict[str, tuple[float, list[dict[str, Any]]]] = {}
        # M3U programme guide (XMLTV): the trimmed guide, when it was downloaded, why the
        # last download failed, and the guide links the playlist itself names (url-tvg).
        self._epg_store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, epg_store_key(subentry.subentry_id))
        self.guide: Guide | None = None
        self.epg_fetched: datetime | None = None
        self.epg_error: str | None = None
        self._epg_attempt: datetime | None = None
        self._epg_task: asyncio.Task | None = None
        self._owners: tuple[Any, dict[str, Channel]] | None = None
        self.header_epg: list[str] = []
        # Channel checks (streamcheck.py), by stream link: when a channel was last found down
        # and why, when it last worked, and checks running now (TVs tuning it together share one).
        self._down: dict[str, tuple[float, str]] = {}
        self._worked: dict[str, float] = {}
        self._checks: dict[str, asyncio.Task[streamcheck.Probe]] = {}

    # ----------------------------------------------------------------- config
    @property
    def playlist_id(self) -> str:
        return self.subentry.subentry_id

    @property
    def title(self) -> str:
        return self.subentry.title

    @property
    def settings(self) -> Mapping[str, Any]:
        """Source and settings of this playlist (the sub-entry's data)."""
        return self.subentry.data

    @property
    def source_type(self) -> str:
        """m3u or xtream."""
        return self.settings[CONF_SOURCE_TYPE]

    # ---------------------------------------------------------------- refresh
    async def async_start(self) -> None:
        """Load the cache; download only if it's missing or older than the interval.

        Changing a TV or another playlist reloads the whole entry, so starting from a
        fresh cache avoids downloading every provider again each time.
        """
        await self._async_load_cache()
        if self.epg_urls or self.source_type != SOURCE_XTREAM:
            await self._async_load_guide()
            self.config_entry.async_on_unload(
                async_track_time_interval(self.hass, self._epg_tick, timedelta(minutes=30))
            )
        if self.refresh_time is not None:
            hour, minute, second = self.refresh_time
            self.config_entry.async_on_unload(
                async_track_time_change(
                    self.hass, self._daily_refresh, hour=hour, minute=minute, second=second
                )
            )
        cached = self._cached
        if cached is not None and self.last_refresh is not None and self._cache_fresh(dt_util.utcnow()):
            self.async_set_updated_data(cached)
            async_update_issues(self.hass, self)  # e.g. the subscription expiry warning
            _LOGGER.debug("%s: using the cached playlist (%d channels)", self.title, len(cached.channels))
            self._epg_tick()
            return
        await self.async_refresh()
        self._epg_tick()
        if self.data is None:
            _LOGGER.warning("%s: no playlist yet; will retry at the next refresh", self.title)

    def _cache_fresh(self, now: datetime) -> bool:
        """The cached playlist is new enough: younger than the interval, or (with a daily
        refresh time) downloaded after the last time that came round."""
        if self.last_refresh is None:
            return False
        if self.refresh_time is not None:
            return self.last_refresh >= last_daily(dt_util.as_local(now), self.refresh_time)
        return self.update_interval is not None and now - self.last_refresh < self.update_interval

    async def _daily_refresh(self, _now: Any) -> None:
        _LOGGER.debug("%s: daily refresh", self.title)
        await self.async_request_refresh()

    async def _async_load_cache(self) -> None:
        """Load the last good playlist from disk so a restart works offline."""
        data = await self._store.async_load()
        if not data:
            return
        try:
            self._cached = Playlist(
                [Channel.from_dict(c) for c in data["channels"]],
                [str(c) for c in data.get("categories") or []],
            )
            self.last_refresh = dt_util.parse_datetime(data.get("fetched_at") or "")
            if isinstance(data.get("account"), dict):
                self.account = data["account"]
            if isinstance(data.get("epg_header"), list):
                self.header_epg = [str(u) for u in data["epg_header"]]
        except (KeyError, TypeError, ValueError) as err:
            _LOGGER.warning("Ignoring corrupt playlist cache of %s: %s", self.title, err)

    async def async_remove_cache(self) -> None:
        await self._store.async_remove()
        await self._epg_store.async_remove()

    # -------------------------------------------------------- programme guide
    @property
    def epg_urls(self) -> list[str]:
        """M3U guide links: from the settings, else the ones the playlist names."""
        if self.source_type == SOURCE_XTREAM:
            # The provider's whole guide, only when asked for (it can be large).
            if not self.settings.get(CONF_FULL_GUIDE):
                return []
            data = self.settings
            query = urlencode({"username": data[CONF_USERNAME], "password": data[CONF_PASSWORD]})
            return [f"{data[CONF_SERVER]}/xmltv.php?{query}"]
        return split_urls(self.settings.get(CONF_EPG_URL)) or self.header_epg

    @property
    def epg_interval(self) -> timedelta:
        """How often the guide is downloaded (the playlist's setting, default 12 hours)."""
        hours = float(self.settings.get(CONF_EPG_INTERVAL, DEFAULT_EPG_INTERVAL))
        return timedelta(hours=min(max(hours, 1), 168))

    @property
    def epg_source(self) -> str | None:
        """Where the guide links come from: "settings", "playlist" or None."""
        if self.source_type == SOURCE_XTREAM:
            return "xtream" if self.settings.get(CONF_FULL_GUIDE) else None
        if split_urls(self.settings.get(CONF_EPG_URL)):
            return "settings"
        return "playlist" if self.header_epg else None

    async def _async_load_guide(self) -> None:
        data = await self._epg_store.async_load()
        if not data:
            return
        try:
            if data.get("urls") != _urls_key(self.epg_urls):
                return  # the guide link changed: download the new guide
            guide = Guide.from_dict(data["guide"])
            self.epg_fetched = dt_util.parse_datetime(data.get("fetched_at") or "")
        except (KeyError, TypeError, ValueError) as err:
            _LOGGER.warning("Ignoring corrupt program guide cache of %s: %s", self.title, err)
            return
        # which channels mark live airings: a pass over every title (~0.3 s), not in the loop
        await self.hass.async_add_executor_job(_live_keys_of, guide)
        self.guide = guide

    @callback
    def _epg_tick(self, _now: Any = None) -> None:
        """Download the guide when there is none, it's 12 hours old, or the links changed."""
        if not self.epg_urls or self.data is None:
            return
        if self._epg_task is not None and not self._epg_task.done():
            return
        now = dt_util.utcnow()
        if self.guide is not None and self.epg_fetched is not None and now - self.epg_fetched < self.epg_interval:
            return
        if self._epg_attempt is not None and now - self._epg_attempt < EPG_RETRY:
            return
        self._epg_attempt = now
        self._epg_task = self.config_entry.async_create_background_task(
            self.hass, self.async_refresh_guide(), f"{DOMAIN} guide {self.title}"
        )

    async def async_request_guide_refresh(self) -> None:
        """Download the guide now (Refresh playlist button / action), unless one is running."""
        if not self.epg_urls or (self._epg_task is not None and not self._epg_task.done()):
            return
        self._epg_attempt = dt_util.utcnow()
        self._epg_task = self.config_entry.async_create_background_task(
            self.hass, self.async_refresh_guide(), f"{DOMAIN} guide {self.title}"
        )

    async def async_refresh_guide(self) -> None:
        """Download the guide(s), keep what the playlist needs, cache it."""
        urls = self.epg_urls
        if not urls or self.data is None:
            return
        # Xtream guides cover every channel the provider has: keep only the visible ones.
        channels = self.visible_channels if self.source_type == SOURCE_XTREAM else self.data.channels
        ids = [ch.tvg_id for ch in channels if ch.tvg_id]
        names = [ch.name for ch in channels]
        now = dt_util.utcnow().timestamp()
        # Keep programmes until the next download plus some spare (at least 30 hours).
        ahead = min(max(self.epg_interval.total_seconds() + EPG_KEEP_EXTRA, 30 * 3600), EPG_WINDOW_MAX)
        session = async_get_clientsession(self.hass)
        guide = Guide()
        error: str | None = None
        size = 0
        try:
            writer = await self.hass.async_add_executor_job(guide_details.DetailsWriter, self.details_path)
        except Exception as err:  # noqa: BLE001 - no details, the guide still loads
            _LOGGER.warning("%s: can't keep program details: %s", self.title, err)
            writer = None
        for number, url in enumerate(urls, 1):
            reader = XmltvReader(
                ids, names, now - EPG_WINDOW_BEFORE, now + ahead, writer.add if writer else None
            )

            async def feed(chunk: bytes, reader: XmltvReader = reader) -> None:
                await self.hass.async_add_executor_job(reader.feed, chunk)

            try:
                size += await stream_epg(session, url, self.settings.get(CONF_USER_AGENT), feed)
                guide.merge(await self.hass.async_add_executor_job(reader.close))
            except Exception as err:  # noqa: BLE001 - network, HTTP status, bad XML or gzip
                reason = scrub(str(err)) or type(err).__name__
                # The link itself is never logged: it may hold the login.
                _LOGGER.warning("%s: program guide %d of %d failed: %s", self.title, number, len(urls), reason)
                error = reason
        if not guide.programmes and error is None:
            error = "the guide has no programs for this playlist's channels (check its tvg-id values)"
        self.epg_error = error
        if writer is not None:
            try:
                await self.hass.async_add_executor_job(writer.close if guide.programmes else writer.abort)
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("%s: can't keep program details: %s", self.title, err)
                await self.hass.async_add_executor_job(writer.abort)
        if guide.programmes:
            await self.hass.async_add_executor_job(_live_keys_of, guide)
            self.guide = guide
            self.epg_fetched = dt_util.utcnow()
            await self._epg_store.async_save(
                {"fetched_at": self.epg_fetched.isoformat(), "urls": _urls_key(urls), "guide": guide.as_dict()}
            )
            _LOGGER.info(
                "%s: program guide loaded, %d channels with programs (%.1f MB downloaded)",
                self.title, guide.channel_count, size / 1e6,
            )
            self._epg.clear()
            self._notify_tvs()
        async_update_epg_issue(self.hass, self, error if not guide.programmes else None)

    @callback
    def _notify_tvs(self) -> None:
        """TVs on this playlist reload what's on now from the new guide."""
        data = getattr(self.config_entry, "runtime_data", None)
        for tv in data.tvs.values() if data else []:
            if tv.active is self:
                tv.async_reload_programmes()

    # ------------------------------------------------------------- lookups
    def channel_by_name(self, name: str) -> Channel | None:
        """The channel with exactly this name (the first one if names repeat)."""
        if self.data is None:
            return None
        if self._by_name is None or self._by_name[0] != id(self.data):
            names: dict[str, Channel] = {}
            for ch in self.data.channels:
                names.setdefault(ch.name, ch)
            self._by_name = (id(self.data), names)
        return self._by_name[1].get(name)

    def channel_by_stream_id(self, stream_id: str) -> Channel | None:
        """The channel whose Xtream-style link has this stream id."""
        if self.data is None:
            return None
        if self._by_stream is None or self._by_stream[0] != id(self.data):
            ids: dict[str, Channel] = {}
            for ch in self.data.channels:
                if (sid := xtream_stream_id(ch.url)) is not None:
                    ids.setdefault(sid, ch)
            self._by_stream = (id(self.data), ids)
        return self._by_stream[1].get(stream_id)

    def best_channel(self, query: str) -> Channel | None:
        """A number, or the best-ranked name match (as in search: "espn" -> "US: ESPN")."""
        query = query.strip()
        if query.isdigit():
            return self.find_channel(query)
        found = search_channels(self.channels_in_group(None), query, 1)
        return found[0] if found else self.find_channel(query)

    @property
    def has_epg(self) -> bool:
        """Programme info is available (Xtream, or an M3U playlist with a guide link)."""
        return self.source_type == SOURCE_XTREAM or bool(self.epg_urls)

    def _guide_owners(self) -> dict[str, Channel]:
        """Guide channel -> the first visible playlist channel it belongs to (cached). 24/7
        channels are left out: their reruns would answer searches for live shows and games."""
        guide = self.guide
        if guide is None or self.data is None:
            return {}
        key = (id(self.data), id(guide), id(self.visible_channels))
        if self._owners is not None and self._owners[0] == key:
            return self._owners[1]
        owners: dict[str, Channel] = {}
        for ch in self.visible_channels:
            if loop_channel_title(ch.name) is not None:
                continue
            if (gkey := guide.channel_key(ch.tvg_id, ch.name)) is not None:
                owners.setdefault(gkey, ch)
        self._owners = (key, owners)
        return owners

    def find_programs(self, text: str, ahead: float = 26 * 3600) -> list[tuple[Channel, dict[str, Any]]]:
        """Programs whose title has every word of `text` (on now or starting within `ahead`
        seconds) on a visible channel other than a 24/7 one, best first: live games, then
        games not marked either way, then the rest (replays, shows); within each, on now,
        starting soonest, lowest number. Each has `air` when known."""
        words = title_words(text)
        if self.guide is None or not words:
            return []
        now = dt_util.utcnow().timestamp()
        owners = self._guide_owners()
        found = []
        for gkey, start, end, title in self.guide.search(words, now, ahead):
            if (channel := owners.get(gkey)) is not None:
                found.append((channel, self.guide.programme(gkey, start, end, title)))
        found.sort(key=lambda hit: (game_rank(hit[1]), hit[1]["start"] > now, max(hit[1]["start"], now), hit[0].number or 0))
        return found

    @property
    def details_path(self) -> Path:
        """The SQLite file with this playlist's program details (guide_details.py)."""
        return details_file(self.hass, self.playlist_id)

    async def async_details(self, channel: Channel, start: float) -> dict[str, Any] | None:
        """Description, episode, categories and "new" of a channel's programme starting at
        `start`, from the full guide's details file (None: not known)."""
        guide = self.guide
        if guide is None or (key := guide.channel_key(channel.tvg_id, channel.name)) is None:
            return None
        return await self.hass.async_add_executor_job(guide_details.lookup, self.details_path, key, start)

    async def async_programmes(self, channel: Channel) -> list[dict[str, Any]]:
        """Current and next programmes of a channel ([] when unknown). Cached until the
        current programme ends; errors are logged without the link."""
        if self.source_type != SOURCE_XTREAM:
            if self.guide is None:
                return []
            return self.guide.upcoming(channel.tvg_id, channel.name, dt_util.utcnow().timestamp())
        if (stream_id := xtream_stream_id(channel.url)) is None:
            return []
        now = dt_util.utcnow().timestamp()
        cached = self._epg.get(stream_id)
        if cached is not None and now < cached[0]:
            return [p for p in cached[1] if p["end"] > now]
        data = self.settings
        try:
            programmes = await fetch_xtream_epg(
                async_get_clientsession(self.hass),
                data[CONF_SERVER],
                data[CONF_USERNAME],
                data[CONF_PASSWORD],
                stream_id,
                data.get(CONF_USER_AGENT),
            )
        except IPTVError as err:
            _LOGGER.debug("%s: no program info for %s (%s)", self.title, channel.name, scrub(str(err)))
            programmes = []
        current = [p for p in programmes if p["end"] > now]
        key = self.guide.channel_key(channel.tvg_id, channel.name) if self.guide is not None else None
        for p in current:  # live / replay, as in the full guide
            if (air := self.guide.air(key, p["title"]) if self.guide is not None else airing(p["title"], False)) is not None:
                p["air"] = air
        # Ask again when the current programme ends, or in 30 minutes if there's none.
        self._epg[stream_id] = (current[0]["end"] if current else now + 1800, current)
        if len(self._epg) > 200:
            self._epg = dict(list(self._epg.items())[-100:])
        return current

    async def _async_fetch(self, account: dict[str, Any], categories: list[str]) -> list[Channel]:
        session = async_get_clientsession(self.hass)
        data = self.settings
        user_agent = data.get(CONF_USER_AGENT)
        if data[CONF_SOURCE_TYPE] == SOURCE_XTREAM:
            return await fetch_xtream_channels(
                session,
                data[CONF_SERVER],
                data[CONF_USERNAME],
                data[CONF_PASSWORD],
                data.get(CONF_OUTPUT_FORMAT, DEFAULT_OUTPUT_FORMAT),
                user_agent,
                account,
                categories,
            )
        text = await fetch_m3u_text(session, data[CONF_M3U_URL], user_agent)
        self.header_epg = header_epg_urls(text)
        live_only = data.get(CONF_LIVE_ONLY, True)
        return await self.hass.async_add_executor_job(parse_m3u, text, live_only)

    async def _async_update_data(self) -> Playlist:
        account: dict[str, Any] = {}
        categories: list[str] = []
        try:
            channels = await self._async_fetch(account, categories)
            if not channels:
                raise IPTVError("Playlist contained no channels")
        except IPTVError as err:
            if isinstance(err, InvalidAuth):
                status = (err.status or "").lower()
                self.problem = PROBLEM_LOGIN if status in ("", "active") else PROBLEM_EXPIRED
                if err.status and self.account is not None:
                    self.account = {**self.account, "status": err.status}
            else:
                self.problem = "connect"
            self.last_error = scrub(str(err)) or type(err).__name__
            async_update_issues(self.hass, self)
            fallback = self.data or self._cached
            if fallback is not None:
                _LOGGER.warning(
                    "%s: refresh failed (%s); keeping %d previously loaded channels",
                    self.title,
                    err,
                    len(fallback.channels),
                )
                return fallback
            raise UpdateFailed(f"Playlist refresh failed: {err}") from err

        self._cached = None
        self.last_refresh = dt_util.utcnow()
        self.problem = self.last_error = None
        if account:
            self.account = account
        async_update_issues(self.hass, self)
        await self._store.async_save(
            {
                "fetched_at": self.last_refresh.isoformat(),
                "channels": [ch.as_dict() for ch in channels],
                "categories": categories,
                "account": self.account,
                "epg_header": self.header_epg,
            }
        )
        playlist = Playlist(channels, categories)
        _LOGGER.info(
            "Loaded %d channels in %d groups for %s",
            len(channels),
            len(playlist.groups),
            self.title,
        )
        return playlist

    # --------------------------------------------------------- channel checks
    @property
    def checks_channels(self) -> bool:
        """Check each channel works at the provider before a TV is tuned to it."""
        return bool(self.settings.get(CONF_CHECK_CHANNELS, DEFAULT_CHECK_CHANNELS))

    def is_down(self, channel: Channel) -> bool:
        """The channel was found down in the last DOWN_MEMORY seconds (next/previous skip it)."""
        seen = self._down.get(channel.url)
        return seen is not None and time.monotonic() - seen[0] < DOWN_MEMORY

    def down_reason(self, channel: Channel) -> str | None:
        """Why the channel was found down lately (None: it wasn't)."""
        return self._down[channel.url][1] if self.is_down(channel) else None

    @property
    def down_count(self) -> int:
        now = time.monotonic()
        return sum(1 for when, _ in self._down.values() if now - when < DOWN_MEMORY)

    async def async_check_channel(self, channel: Channel, fresh: bool = False) -> streamcheck.Probe:
        """Does the channel's stream work at the provider? One short request (see streamcheck).

        A channel that worked in the last WORKED_MEMORY seconds isn't asked again (unless
        `fresh`), and TVs checking the same channel at once share one request (one provider
        connection).
        """
        url = channel.url
        worked = None if fresh else self._worked.get(url)
        if worked is not None and time.monotonic() - worked < WORKED_MEMORY:
            return streamcheck.Probe(streamcheck.OK, "worked a moment ago", 0.0)
        if (task := self._checks.get(url)) is None:
            task = self.hass.async_create_task(
                streamcheck.async_probe(
                    async_get_clientsession(self.hass), url, self.settings.get(CONF_USER_AGENT)
                ),
                f"{DOMAIN} check channel",
            )
            self._checks[url] = task
            task.add_done_callback(lambda _t: self._checks.pop(url, None))
        probe = await asyncio.shield(task)
        now = time.monotonic()
        if probe.state == streamcheck.OK:
            self._worked[url] = now
            self._down.pop(url, None)
        elif probe.state == streamcheck.DOWN:
            self._down[url] = (now, probe.reason)
            self._worked.pop(url, None)
        # Old entries: keep the memory small on a long-running instance.
        for memory, keep in ((self._worked, WORKED_MEMORY), (self._down, DOWN_MEMORY)):
            for key in [k for k, v in memory.items() if now - (v if isinstance(v, float) else v[0]) > keep]:
                memory.pop(key, None)
        _LOGGER.debug(
            "%s: channel %s (%s) checked: %s, %s (%.2f s)",
            self.title, channel.number, channel.name, probe.state, probe.reason, probe.seconds,
        )
        return probe

    def similar_channels(self, channel: Channel, limit: int = 2) -> list[Channel]:
        """Shown channels with the same name apart from country prefix, quality and brackets,
        not found down lately (suggested when a channel is down)."""
        return streamcheck.similar_channels(
            channel, self.visible_channels, loose_name, skip=self.is_down, limit=limit
        )

    # ----------------------------------------------------------------- filter
    @property
    def is_filtered(self) -> bool:
        """True once a channel filter has been saved."""
        return CONF_CHANNEL_FILTER in self.settings

    def _visible(self) -> tuple[list[str], list[Channel]]:
        """Categories and channels that pass the channel filter (cached per download)."""
        if self.data is None:
            return [], []
        if self._visible_cache and self._visible_cache[0] == id(self.data):
            return self._visible_cache[1], self._visible_cache[2]
        if self.is_filtered:
            settings = self.settings
            groups = visible_groups(
                self.data.groups,
                settings.get(CONF_CHANNEL_FILTER, FILTER_ALL),
                settings.get(CONF_HIDDEN_GROUPS),
                bool(settings.get(CONF_HIDE_ADULT, False)),
                settings.get(CONF_SHOWN_GROUPS),
                settings.get(CONF_KNOWN_GROUPS),
            )
            shown = set(groups)
            channels = [ch for ch in self.data.channels if ch.group in shown]
        else:
            groups, channels = list(self.data.groups), self.data.channels
        # The category page's order (display only; tuning counts the provider's order).
        groups = ordered_groups(groups, self.settings.get(CONF_GROUP_ORDER))
        self._visible_cache = (id(self.data), groups, channels)
        return groups, channels

    @property
    def visible_groups(self) -> list[str]:
        """Categories shown in group selects, the media browser and search, in the
        category page's order (the playlist's order when none is saved)."""
        return self._visible()[0]

    @property
    def visible_channels(self) -> list[Channel]:
        """Channels that pass the filter. Numbers are the playlist's own, never renumbered."""
        return self._visible()[1]

    def group_counts(self) -> dict[str, int]:
        """Category -> channel count of the whole playlist ({} before the first download)."""
        counts: dict[str, int] = {}
        for ch in self.data.channels if self.data else []:
            counts[ch.group] = counts.get(ch.group, 0) + 1
        return counts

    # ---------------------------------------------------------------- queries
    def channels_in_group(self, group: str | None) -> list[Channel]:
        """Visible channels in a group (None / 'All channels' = every visible channel)."""
        if self.data is None:
            return []
        channels = self.visible_channels
        if not group or group == ALL_GROUPS:
            return channels
        return [ch for ch in channels if ch.group == group]

    def find_channel(self, query: str, group: str | None = None) -> Channel | None:
        """Find a channel by number or (fuzzy) name.

        Names only match visible channels; a typed number reaches any channel, even
        one the filter hides, because that's what the provider's numbering means.
        """
        if self.data is not None and query.strip().isdigit():
            pool = self.data.channels if not group or group == ALL_GROUPS else [
                ch for ch in self.data.channels if ch.group == group
            ]
            if (channel := find_channel(pool, query)) is not None:
                return channel
        return find_channel(self.channels_in_group(group), query)


def _urls_key(urls: list[str]) -> str:
    """Fingerprint of the guide links (the cache is dropped when they change; no link stored)."""
    return hashlib.sha256("\n".join(urls).encode()).hexdigest()[:16]
