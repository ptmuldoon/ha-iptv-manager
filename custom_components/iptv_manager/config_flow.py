"""Setup screens for IPTV Manager.

First install:  source (M3U or Xtream) -> playlist settings -> channel filter -> [add a TV now?]
                -> TV steps -> creates "IPTV Manager" with the playlist (and TV) as sub-entries.
+ Add playlist: source -> playlist settings -> channel filter
  Playlist ✎:   M3U URL / Xtream login (checked), or settings -> filter -> categories
+ Add TV:       media player -> IPTV app (Android only) -> volume & play method -> playlists
  TV ✎:         active playlist (quick switch, no reload), or the same settings pages
+ Add TV group: name, TVs, other names -> (no playlist in common? say so) -> saved
"""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryData,
    OptionsFlow,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
    TimeSelector,
)
from homeassistant.helpers.storage import Store

from .api import (
    CannotConnect,
    InvalidAuth,
    InvalidPlaylist,
    normalize_server,
    scrub,
    validate_epg,
    validate_m3u,
    validate_xtream,
)
from .const import (
    CONF_SHOW_PANEL,
    CONF_ALLOWED_FROM,
    CONF_ALLOWED_UNTIL,
    CONF_BLOCK_ADULT,
    CONF_BLOCKED_GROUPS,
    CONF_DAILY_MINUTES,
    CONF_INCLUDE_VOICE,
    CONF_TVS,
    CONF_USERS,
    SUBENTRY_LIMIT,
    SUBENTRY_TV_GROUP,
    CONF_ALIASES,
    APP_NONE,
    CONF_ANDROID_PACKAGE,
    CONF_APP_DISPLAY_NAME,
    CONF_APP_LAUNCH_DELAY,
    CONF_APP_NAMES,
    CONF_APP_NUMBERS,
    CONF_CATEGORIES,
    CONF_CHANNEL_FILTER,
    CONF_CHECK_CHANNELS,
    CONF_HIDDEN_GROUPS,
    CONF_HIDE_ADULT,
    CONF_FOLLOW_APP,
    CONF_FOLLOW_APP_PLAYLIST,
    CONF_WAKE_MAC,
    CONF_WAKE_VOLUME,
    CONF_IPTV_APP,
    CONF_KNOWN_GROUPS,
    CONF_LIVE_ONLY,
    CONF_EPG_URL,
    CONF_FULL_GUIDE,
    CONF_M3U_URL,
    CONF_OUTPUT_FORMAT,
    CONF_PLAY_METHOD,
    CONF_PLAYER,
    CONF_PLAYLISTS,
    CONF_SERVER,
    CONF_SHOWN_GROUPS,
    CONF_SOURCE_TYPE,
    CONF_EPG_INTERVAL,
    CONF_REFRESH_TIME,
    CONF_UPDATE_INTERVAL,
    CONF_USER_AGENT,
    CONF_VOLUME_PLAYER,
    DEFAULT_CHECK_CHANNELS,
    DEFAULT_APP_LAUNCH_DELAY,
    DEFAULT_CHANNEL_FILTER,
    DEFAULT_OUTPUT_FORMAT,
    DEFAULT_EPG_INTERVAL,
    DEFAULT_UPDATE_INTERVAL,
    DEFAULT_USER_AGENT,
    DOMAIN,
    ENTRY_VERSION,
    FILTER_KEEP,
    FILTER_PRESETS,
    HUB_TITLE,
    METHOD_AUTO,
    OUTPUT_FORMATS,
    PLAY_METHODS,
    SOURCE_M3U,
    SOURCE_XTREAM,
    STORAGE_VERSION,
    SUBENTRY_PLAYLIST,
    SUBENTRY_TV,
)
from .coordinator import epg_store_key, store_key
from .epg import split_urls
from .groups import fold, parse_aliases
from .discovery import (
    ANDROID_PLATFORMS,
    KNOWN_APPS,
    NUMBERS_GROUP,
    NUMBERS_GROUP_BLIND,
    NUMBERS_GROUP_GUIDE,
    NUMBERS_GROUP_SIDEBAR,
    NUMBERS_LINK,
    NUMBERS_NAME,
    get_app,
    app_display_name,
    async_detect_apps,
    discover_players,
)
from .entity import player_name, tv_title
from .models import format_app_numbers, is_adult_group, parse_app_numbers, visible_groups
from .app_watch import can_follow
from .player import device_mac, normalize_mac, player_platform

_LOGGER = logging.getLogger(__name__)

CONF_RESCAN = "rescan"  # form-only checkbox, never stored
SOURCE_KEYS = (CONF_SOURCE_TYPE, CONF_M3U_URL, CONF_EPG_URL, CONF_SERVER, CONF_USERNAME, CONF_PASSWORD, CONF_OUTPUT_FORMAT)
CHECKLIST_KEYS = (CONF_SHOWN_GROUPS, CONF_KNOWN_GROUPS, CONF_HIDDEN_GROUPS)
# Apps tuned by opening the channel's group or by name: that takes ADB (Android TV integration).
# Android TV Remote can only type the playlist number, which these apps don't understand.
NEEDS_ADB = {NUMBERS_GROUP, NUMBERS_GROUP_BLIND, NUMBERS_GROUP_GUIDE, NUMBERS_GROUP_SIDEBAR, NUMBERS_LINK, NUMBERS_NAME}


def app_needs_adb(platform: str | None, package: str | None) -> bool:
    """True when the app can't be tuned through this player's integration (Android TV Remote)."""
    app = get_app(package)
    return platform == "androidtv_remote" and app is not None and app.numbers in NEEDS_ADB

type FlowResult = ConfigFlowResult | SubentryFlowResult


# ===================================================================== playlists
class _PlaylistSteps:
    """Source, settings and channel-filter steps of a playlist."""

    hass: Any
    _pl: dict[str, Any]  # the playlist's data (source + settings)
    _pl_title: str
    _pl_unique: str | None = None
    _last_reason = ""

    # Hooks
    async def _async_playlist_done(self) -> FlowResult:
        raise NotImplementedError

    def _source_taken(self, unique_id: str) -> bool:
        """True if another playlist already uses this source."""
        return False

    def _current_title(self) -> str | None:
        """The playlist's name when editing it (None while adding: the source step asks)."""
        return None

    def _playlist_groups(self) -> dict[str, int]:
        """Category -> channel count of the loaded playlist ({} before the first download)."""
        return {}

    # ---------------------------------------------------------------- sources
    async def async_step_m3u(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """M3U URL source."""
        errors: dict[str, str] = {}
        if user_input is not None:
            url = user_input[CONF_M3U_URL].strip()
            unique_id = f"m3u:{url}"
            user_agent = _user_agent_from(user_input)
            epg = _epg_from(user_input)
            if self._source_taken(unique_id):
                errors["base"] = "already_configured"
            elif (error := await self._async_validate_source(SOURCE_M3U, {CONF_M3U_URL: url}, user_agent)) is not None:
                errors["base"] = error
            elif (error := await self._async_validate_epg(epg, user_agent)) is not None:
                errors[CONF_EPG_URL] = error
            else:
                self._pl_title = user_input[CONF_NAME]
                self._pl_unique = unique_id
                self._pl = {CONF_SOURCE_TYPE: SOURCE_M3U, CONF_M3U_URL: url, CONF_USER_AGENT: user_agent}
                if epg:
                    self._pl[CONF_EPG_URL] = epg
                return await self.async_step_pl_settings()

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default="IPTV"): str,
                vol.Required(CONF_M3U_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
                vol.Optional(CONF_EPG_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
                vol.Required(CONF_USER_AGENT, default=DEFAULT_USER_AGENT): str,
            }
        )
        return self.async_show_form(
            step_id="m3u",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
            description_placeholders={"reason": self._last_reason},
        )

    async def async_step_xtream(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Xtream Codes login source."""
        errors: dict[str, str] = {}
        if user_input is not None:
            server = normalize_server(user_input[CONF_SERVER])
            username = user_input[CONF_USERNAME].strip()
            unique_id = f"xtream:{server}:{username}"
            user_agent = _user_agent_from(user_input)
            values = {CONF_SERVER: server, CONF_USERNAME: username, CONF_PASSWORD: user_input[CONF_PASSWORD]}
            if self._source_taken(unique_id):
                errors["base"] = "already_configured"
            elif (error := await self._async_validate_source(SOURCE_XTREAM, values, user_agent)) is not None:
                errors["base"] = error
            else:
                self._pl_title = user_input[CONF_NAME]
                self._pl_unique = unique_id
                self._pl = {
                    CONF_SOURCE_TYPE: SOURCE_XTREAM,
                    **values,
                    CONF_OUTPUT_FORMAT: user_input[CONF_OUTPUT_FORMAT],
                    CONF_USER_AGENT: user_agent,
                }
                return await self.async_step_pl_settings()

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default="IPTV"): str,
                vol.Required(CONF_SERVER): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
                vol.Required(CONF_USERNAME): str,
                vol.Required(CONF_PASSWORD): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                vol.Required(CONF_OUTPUT_FORMAT, default=DEFAULT_OUTPUT_FORMAT): SelectSelector(
                    SelectSelectorConfig(options=OUTPUT_FORMATS, translation_key=CONF_OUTPUT_FORMAT)
                ),
                vol.Required(CONF_USER_AGENT, default=DEFAULT_USER_AGENT): str,
            }
        )
        suggested = {k: v for k, v in (user_input or {}).items() if k != CONF_PASSWORD}
        return self.async_show_form(
            step_id="xtream",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
            description_placeholders={"reason": self._last_reason},
        )

    async def _async_validate_source(
        self, source: str, values: dict[str, str], user_agent: str | None = None
    ) -> str | None:
        """Check a URL / login; returns an error key, or None when it works.

        The reason is logged and shown on the form; it never contains the login.
        """
        session = async_get_clientsession(self.hass)
        try:
            if source == SOURCE_M3U:
                await validate_m3u(session, values[CONF_M3U_URL], user_agent)
            else:
                await validate_xtream(
                    session, values[CONF_SERVER], values[CONF_USERNAME], values[CONF_PASSWORD], user_agent
                )
        except (CannotConnect, InvalidAuth, InvalidPlaylist) as err:
            self._last_reason = scrub(str(err)) or type(err).__name__
            where = values.get(CONF_SERVER) or scrub(values.get(CONF_M3U_URL, ""))
            _LOGGER.warning("Playlist source check failed for %s: %s", where, self._last_reason)
            if isinstance(err, InvalidAuth):
                return "invalid_auth"
            return "invalid_playlist" if isinstance(err, InvalidPlaylist) else "cannot_connect"
        except Exception:  # noqa: BLE001
            self._last_reason = "unexpected error, see the log"
            _LOGGER.exception("Unexpected error checking the playlist source")
            return "unknown"
        self._last_reason = ""
        return None

    async def _async_validate_epg(self, epg: str, user_agent: str | None) -> str | None:
        """Check each guide link (if any); returns an error key or None."""
        session = async_get_clientsession(self.hass)
        for url in split_urls(epg):
            try:
                await validate_epg(session, url, user_agent)
            except (CannotConnect, InvalidAuth, InvalidPlaylist) as err:
                self._last_reason = scrub(str(err)) or type(err).__name__
                _LOGGER.warning("Program guide check failed: %s", self._last_reason)
                return "invalid_epg"
        return None

    # --------------------------------------------------------------- settings
    async def async_step_pl_settings(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Name (when editing), refresh interval, live-only, user agent."""
        if user_input is not None:
            user_input = dict(user_input)
            if (name := str(user_input.pop(CONF_NAME, "") or "").strip()):
                self._pl_title = name
            user_input[CONF_USER_AGENT] = _user_agent_from(user_input)
            self._pl.update(user_input)
            self._pl[CONF_UPDATE_INTERVAL] = int(self._pl[CONF_UPDATE_INTERVAL])
            if not user_input.get(CONF_REFRESH_TIME):
                self._pl.pop(CONF_REFRESH_TIME, None)
            if CONF_EPG_INTERVAL in self._pl:
                self._pl[CONF_EPG_INTERVAL] = int(self._pl[CONF_EPG_INTERVAL])
            return await self.async_step_filter()

        title = self._current_title()
        name_field = {vol.Required(CONF_NAME, default=title): TextSelector()} if title is not None else {}
        # M3U playlists download a whole guide when they have one; Xtream asks per channel
        # unless the full guide (for voice search) is switched on.
        interval = {
            vol.Required(CONF_EPG_INTERVAL, default=DEFAULT_EPG_INTERVAL): NumberSelector(
                NumberSelectorConfig(
                    min=1, max=168, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="h"
                )
            )
        }
        if self._pl.get(CONF_SOURCE_TYPE) == SOURCE_M3U:
            epg_field = interval
        else:
            epg_field = {vol.Required(CONF_FULL_GUIDE, default=False): BooleanSelector(), **interval}
        schema = vol.Schema(
            {
                **name_field,
                vol.Required(CONF_UPDATE_INTERVAL, default=DEFAULT_UPDATE_INTERVAL): NumberSelector(
                    NumberSelectorConfig(
                        min=1, max=168, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="h"
                    )
                ),
                vol.Optional(CONF_REFRESH_TIME): TimeSelector(),
                **epg_field,
                vol.Required(CONF_LIVE_ONLY, default=True): BooleanSelector(),
                vol.Required(CONF_CHECK_CHANNELS, default=DEFAULT_CHECK_CHANNELS): BooleanSelector(),
                vol.Required(CONF_USER_AGENT, default=DEFAULT_USER_AGENT): str,
            }
        )
        return self.async_show_form(
            step_id="pl_settings",
            data_schema=self.add_suggested_values_to_schema(schema, self._pl),
        )

    # ----------------------------------------------------------------- filter
    def _visible_now(self, names: list[str]) -> list[str]:
        """Categories the saved filter shows right now."""
        pl = self._pl
        return visible_groups(
            names,
            pl.get(CONF_CHANNEL_FILTER, DEFAULT_CHANNEL_FILTER),
            pl.get(CONF_HIDDEN_GROUPS),
            bool(pl.get(CONF_HIDE_ADULT, True)),
            pl.get(CONF_SHOWN_GROUPS),
            pl.get(CONF_KNOWN_GROUPS),
        )

    @staticmethod
    def _count(groups: dict[str, int], shown: list[str]) -> str:
        return (
            f"{sum(groups[g] for g in shown):,} of {sum(groups.values()):,} channels "
            f"in {len(shown)} of {len(groups)} categories"
        )

    async def async_step_filter(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Step 1 of 2: a preset (or keep the saved checklist) and the adult switch."""
        groups = self._playlist_groups()
        has_checklist = CONF_SHOWN_GROUPS in self._pl
        if user_input is not None:
            choice = user_input[CONF_CHANNEL_FILTER]
            self._pl[CONF_HIDE_ADULT] = bool(user_input.get(CONF_HIDE_ADULT, True))
            self._apply_preset = choice != FILTER_KEEP
            if self._apply_preset:
                self._pl[CONF_CHANNEL_FILTER] = choice
            if groups:
                return await self.async_step_categories()
            if self._apply_preset:
                # No playlist yet (adding it): preset rules apply until a checklist is saved.
                for key in CHECKLIST_KEYS:
                    self._pl.pop(key, None)
            return await self._async_playlist_done()

        choices = ([FILTER_KEEP] if has_checklist else []) + FILTER_PRESETS
        default = FILTER_KEEP if has_checklist else self._pl.get(CONF_CHANNEL_FILTER, DEFAULT_CHANNEL_FILTER)
        if groups:
            summary = f"Showing {self._count(groups, self._visible_now(list(groups)))} now."
        else:
            summary = "Once the playlist has downloaded, its ✎ settings also show a category checklist."
        schema = vol.Schema(
            {
                vol.Required(CONF_CHANNEL_FILTER, default=default): SelectSelector(
                    SelectSelectorConfig(
                        options=choices,
                        translation_key=CONF_CHANNEL_FILTER,
                        mode=SelectSelectorMode.LIST,
                    )
                ),
                vol.Required(CONF_HIDE_ADULT, default=self._pl.get(CONF_HIDE_ADULT, True)): BooleanSelector(),
            }
        )
        return self.async_show_form(
            step_id="filter", data_schema=schema, description_placeholders={"summary": summary}
        )

    async def async_step_categories(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Step 2 of 2: tick the categories to show, pre-ticked from the preset."""
        groups = self._playlist_groups()
        names = list(groups)
        if user_input is not None:
            ticked = set((user_input.get(CONF_CATEGORIES) or {}).get(CONF_SHOWN_GROUPS) or [])
            self._pl[CONF_SHOWN_GROUPS] = [g for g in names if g in ticked]
            self._pl[CONF_KNOWN_GROUPS] = names
            self._pl.pop(CONF_HIDDEN_GROUPS, None)  # replaced by the checklist
            return await self._async_playlist_done()

        hide_adult = bool(self._pl.get(CONF_HIDE_ADULT, True))
        if getattr(self, "_apply_preset", True) or CONF_SHOWN_GROUPS not in self._pl:
            # Fresh from a preset: preset categories, minus the default-hidden feeds and adult.
            if getattr(self, "_apply_preset", True):
                self._pl.pop(CONF_HIDDEN_GROUPS, None)
            ticked = visible_groups(
                names,
                self._pl.get(CONF_CHANNEL_FILTER, DEFAULT_CHANNEL_FILTER),
                self._pl.get(CONF_HIDDEN_GROUPS),
                hide_adult,
            )
        else:
            ticked = self._visible_now(names)
        if hide_adult:
            ticked = [g for g in ticked if not is_adult_group(g)]

        # Ticked categories first so the ones you're keeping are easy to review.
        ticked_set = set(ticked)
        ordered = [g for g in names if g in ticked_set] + [g for g in names if g not in ticked_set]
        options = [SelectOptionDict(value=g, label=f"{g} ({groups[g]:,})") for g in ordered]
        schema = vol.Schema(
            {
                vol.Required(CONF_CATEGORIES): section(
                    vol.Schema(
                        {
                            vol.Optional(CONF_SHOWN_GROUPS, default=ticked): SelectSelector(
                                SelectSelectorConfig(options=options, multiple=True, mode=SelectSelectorMode.LIST)
                            )
                        }
                    ),
                    {"collapsed": True},
                )
            }
        )
        return self.async_show_form(
            step_id="categories",
            data_schema=schema,
            description_placeholders={"summary": self._count(groups, ticked)},
        )


def _epg_from(user_input: dict[str, Any]) -> str:
    """The guide link(s) typed in a form, tidied ("" when empty)."""
    return ", ".join(split_urls(user_input.get(CONF_EPG_URL)))


def _user_agent_from(user_input: dict[str, Any]) -> str:
    return str(user_input.get(CONF_USER_AGENT) or "").strip() or DEFAULT_USER_AGENT


# =========================================================================== TVs
class _TVSteps:
    """Media player, IPTV app, volume & play method, and playlists of a TV."""

    hass: Any
    _tv: dict[str, Any]

    # Hooks
    async def _async_tv_done(self) -> FlowResult:
        raise NotImplementedError

    def _used_players(self) -> set[str]:
        """Media players that are already a TV."""
        return set()

    def _available_playlists(self) -> list[tuple[str, str]]:
        """(playlist id, name) of every playlist; the TV can use a subset."""
        return []

    async def async_step_tv(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Pick the media player."""
        used = self._used_players()
        if user_input is not None:
            self._tv = {CONF_PLAYER: user_input[CONF_PLAYER]}
            return await self.async_step_tv_settings()

        found = [p for p in discover_players(self.hass) if p.entity_id not in used]
        default = next((p.entity_id for p in found if p.is_supported), None)
        listed = "\n".join(f"- {p.description}" for p in found if p.is_supported)
        others = [p.name for p in found if not p.is_supported]
        if others:
            listed += "\n\nOther media players (may not accept streams): " + ", ".join(others)
        schema = vol.Schema(
            {
                vol.Required(CONF_PLAYER, default=default or vol.UNDEFINED): EntitySelector(
                    EntitySelectorConfig(domain="media_player", exclude_entities=sorted(used))
                ),
            }
        )
        return self.async_show_form(
            step_id="tv",
            data_schema=schema,
            description_placeholders={"found": listed or "No media players found."},
        )

    async def async_step_tv_settings(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """The IPTV app for Android players, else straight to volume & play method."""
        if player_platform(self.hass, self._tv[CONF_PLAYER]) in ANDROID_PLATFORMS:
            return await self.async_step_app()
        self._tv[CONF_IPTV_APP] = APP_NONE
        return await self.async_step_tv_options()

    # -------------------------------------------------------------------- app
    async def async_step_app(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Pick the TV's IPTV app, listing the ones found on it first."""
        if user_input is not None:
            chosen = str(user_input[CONF_IPTV_APP]).strip() or APP_NONE
            self._tv[CONF_APP_LAUNCH_DELAY] = int(user_input[CONF_APP_LAUNCH_DELAY])
            self._save_app_name(chosen, str(user_input.get(CONF_APP_DISPLAY_NAME) or "").strip())
            self._tv[CONF_IPTV_APP] = chosen
            if user_input.get(CONF_RESCAN):
                return await self.async_step_app()
            self._tv.pop(CONF_ANDROID_PACKAGE, None)
            if app_needs_adb(player_platform(self.hass, self._tv[CONF_PLAYER]), chosen):
                return await self.async_step_adb_needed()
            return await self.async_step_tv_options()

        detected, notes = await async_detect_apps(self.hass, [self._tv[CONF_PLAYER]])
        found = sorted(detected.values(), key=lambda a: a.sort_key)
        self._detected_names = {app.package: app.display_name for app in found}

        options = [SelectOptionDict(value=APP_NONE, label="None: don't open an app, just send the channel")]
        options.extend(SelectOptionDict(value=app.package, label=app.label) for app in found)
        options.extend(
            SelectOptionDict(value=app.package, label=app.name)
            for app in KNOWN_APPS.values()
            if app.package not in detected
        )
        current = self._tv.get(CONF_IPTV_APP) or self._tv.get(CONF_ANDROID_PACKAGE)
        if current and current not in {o["value"] for o in options}:
            options.append(SelectOptionDict(value=current, label=current))
        best = next((app.package for app in found if app.sort_key[0] < 2), None)
        default = (current if current and current != APP_NONE else None) or best or APP_NONE

        # Name box: prefilled with the name the remote card shows for the current app.
        self._shown_app = default
        self._shown_name = self._name_for(default) if default != APP_NONE else ""

        lines = []
        likely = [app for app in found if app.sort_key[0] < 2]
        if likely:
            lines.append("Found IPTV apps: " + ", ".join(app.display_name for app in likely) + ".")
        others = len(found) - len(likely)
        if others:
            lines.append(f"{others} other installed app{'s are' if others > 1 else ' is'} listed below them.")
        if not found:
            lines.append("No apps were found on this player.")
        lines.extend(notes)

        return self.async_show_form(
            step_id="app",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_IPTV_APP, default=default): SelectSelector(
                        SelectSelectorConfig(options=options, custom_value=True, mode=SelectSelectorMode.DROPDOWN)
                    ),
                    vol.Optional(
                        CONF_APP_DISPLAY_NAME, description={"suggested_value": self._shown_name}
                    ): TextSelector(),
                    vol.Required(
                        CONF_APP_LAUNCH_DELAY,
                        default=self._tv.get(CONF_APP_LAUNCH_DELAY, DEFAULT_APP_LAUNCH_DELAY),
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=0, max=60, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="s"
                        )
                    ),
                    vol.Optional(CONF_RESCAN, default=False): BooleanSelector(),
                }
            ),
            description_placeholders={"detected": "\n\n".join(lines)},
        )

    async def async_step_adb_needed(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Warn that the chosen app needs the Android TV (ADB) integration: pick another app or go on."""
        return self.async_show_menu(
            step_id="adb_needed",
            menu_options=["app", "tv_options"],
            description_placeholders={
                "app": self._name_for(self._tv[CONF_IPTV_APP]),
                "player": player_name(self.hass, self._tv[CONF_PLAYER]),
            },
        )

    def _name_for(self, package: str) -> str:
        """Saved name, else the name the TV reported, else a known/guessed name."""
        names = self._tv.get(CONF_APP_NAMES) or {}
        if names.get(package):
            return names[package]
        detected = getattr(self, "_detected_names", {}).get(package)
        return detected or app_display_name(package)

    def _save_app_name(self, chosen: str, typed: str) -> None:
        """Remember the name typed for the chosen app (blank = automatic)."""
        if chosen == APP_NONE:
            return
        names = dict(self._tv.get(CONF_APP_NAMES) or {})
        # The box was prefilled for the previously selected app: if they switched
        # apps without touching it, that name belongs to the old app, not this one.
        untouched = typed == getattr(self, "_shown_name", None)
        if chosen != getattr(self, "_shown_app", chosen) and untouched:
            typed = ""
        auto = app_display_name(chosen)
        if not typed:
            detected = getattr(self, "_detected_names", {}).get(chosen)
            if detected and detected != auto:
                names[chosen] = detected  # keep the TV's own name for it
            else:
                names.pop(chosen, None)
        elif typed != auto:
            names[chosen] = typed
        else:
            names.pop(chosen, None)
        self._tv[CONF_APP_NAMES] = names

    # ---------------------------------------------------- volume, play method
    async def async_step_tv_options(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Volume device, how the channel is changed, following the app, waking up."""
        errors: dict[str, str] = {}
        if user_input is not None:
            mac_text = str(user_input.get(CONF_WAKE_MAC) or "").strip()
            if mac_text and normalize_mac(mac_text) is None:
                errors[CONF_WAKE_MAC] = "invalid_mac"
            app_numbers = parse_app_numbers(user_input.get(CONF_APP_NUMBERS))
            if app_numbers is None:
                errors[CONF_APP_NUMBERS] = "invalid_app_numbers"
        if user_input is not None and not errors:
            if app_numbers:
                self._tv[CONF_APP_NUMBERS] = app_numbers
            else:
                self._tv.pop(CONF_APP_NUMBERS, None)
            if mac := normalize_mac(user_input.get(CONF_WAKE_MAC)):
                self._tv[CONF_WAKE_MAC] = mac
            else:
                self._tv.pop(CONF_WAKE_MAC, None)
            self._tv[CONF_WAKE_VOLUME] = bool(user_input.get(CONF_WAKE_VOLUME, False))
            volume = user_input.get(CONF_VOLUME_PLAYER)
            if volume and volume != self._tv[CONF_PLAYER]:
                self._tv[CONF_VOLUME_PLAYER] = volume
            else:
                self._tv.pop(CONF_VOLUME_PLAYER, None)
            self._tv[CONF_PLAY_METHOD] = user_input[CONF_PLAY_METHOD]
            if CONF_FOLLOW_APP in user_input:
                self._tv[CONF_FOLLOW_APP] = user_input[CONF_FOLLOW_APP]
            if CONF_FOLLOW_APP_PLAYLIST in user_input:
                self._tv[CONF_FOLLOW_APP_PLAYLIST] = user_input[CONF_FOLLOW_APP_PLAYLIST]
            if len(self._available_playlists()) >= 2:
                return await self.async_step_tv_playlists()
            return await self._async_tv_done()

        fields: dict[Any, Any] = {
            vol.Optional(
                CONF_VOLUME_PLAYER, description={"suggested_value": self._tv.get(CONF_VOLUME_PLAYER)}
            ): EntitySelector(EntitySelectorConfig(domain="media_player")),
            vol.Required(
                CONF_PLAY_METHOD, default=self._tv.get(CONF_PLAY_METHOD, METHOD_AUTO)
            ): SelectSelector(
                SelectSelectorConfig(
                    options=PLAY_METHODS, translation_key=CONF_PLAY_METHOD, mode=SelectSelectorMode.DROPDOWN
                )
            ),
        }
        package = self._tv.get(CONF_IPTV_APP) or self._tv.get(CONF_ANDROID_PACKAGE)
        if can_follow(self.hass, self._tv[CONF_PLAYER], package):
            # Only shown where it works: Android TV (ADB) with an app that logs its tunes.
            fields[vol.Required(CONF_FOLLOW_APP, default=self._tv.get(CONF_FOLLOW_APP, True))] = bool
            # Only useful when the TV has 2+ playlists to choose between.
            if len(self._available_playlists()) >= 2:
                fields[
                    vol.Required(
                        CONF_FOLLOW_APP_PLAYLIST, default=self._tv.get(CONF_FOLLOW_APP_PLAYLIST, True)
                    )
                ] = bool
        # Channels the app gives its own number (e.g. TvLok custom groups): one per line.
        fields[
            vol.Optional(
                CONF_APP_NUMBERS,
                description={"suggested_value": format_app_numbers(self._tv.get(CONF_APP_NUMBERS))},
            )
        ] = TextSelector(TextSelectorConfig(multiline=True))
        # Wake-on-LAN: off unless a MAC is entered (the one Home Assistant knows is shown).
        fields[vol.Optional(CONF_WAKE_MAC, description={"suggested_value": self._tv.get(CONF_WAKE_MAC)})] = str
        fields[vol.Required(CONF_WAKE_VOLUME, default=self._tv.get(CONF_WAKE_VOLUME, False))] = bool
        known_mac = device_mac(self.hass, self._tv[CONF_PLAYER])
        schema = vol.Schema(fields)
        return self.async_show_form(
            step_id="tv_options",
            errors=errors,
            data_schema=schema,
            description_placeholders={
                "player": player_name(self.hass, self._tv[CONF_PLAYER]),
                "mac": known_mac or "not known",
            },
        )

    # -------------------------------------------------------------- playlists
    async def async_step_tv_playlists(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Which playlists the TV can use. All ticked = also every playlist added later."""
        available = self._available_playlists()
        ids = [pid for pid, _ in available]
        errors: dict[str, str] = {}
        if user_input is not None:
            ticked = [pid for pid in ids if pid in set(user_input.get(CONF_PLAYLISTS) or [])]
            if not ticked:
                errors["base"] = "no_playlist"
            else:
                if len(ticked) == len(ids):
                    self._tv.pop(CONF_PLAYLISTS, None)
                else:
                    self._tv[CONF_PLAYLISTS] = ticked
                return await self._async_tv_done()

        current = self._tv.get(CONF_PLAYLISTS)
        default = [pid for pid in ids if current is None or pid in current]
        schema = vol.Schema(
            {
                vol.Required(CONF_PLAYLISTS, default=default): SelectSelector(
                    SelectSelectorConfig(
                        options=[SelectOptionDict(value=pid, label=name) for pid, name in available],
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                )
            }
        )
        return self.async_show_form(step_id="tv_playlists", data_schema=schema, errors=errors)


# ==================================================================== first install
class IPTVConfigFlow(_PlaylistSteps, _TVSteps, ConfigFlow, domain=DOMAIN):
    """Create IPTV Manager with its first playlist (and, optionally, a TV)."""

    VERSION = ENTRY_VERSION

    def __init__(self) -> None:
        self._pl = {}
        self._pl_title = "IPTV"
        self._tv = {}
        self._subentries: list[ConfigSubentryData] = []

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {
            SUBENTRY_PLAYLIST: PlaylistSubentryFlow,
            SUBENTRY_TV: TVSubentryFlow,
            SUBENTRY_LIMIT: LimitSubentryFlow,
            SUBENTRY_TV_GROUP: TVGroupSubentryFlow,
        }

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return IPTVOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask which kind of source the first playlist is."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        return self.async_show_menu(step_id="user", menu_options=[SOURCE_M3U, SOURCE_XTREAM])

    async def _async_playlist_done(self) -> ConfigFlowResult:
        self._subentries = [
            ConfigSubentryData(
                data=self._pl, subentry_type=SUBENTRY_PLAYLIST, title=self._pl_title, unique_id=self._pl_unique
            )
        ]
        return await self.async_step_next()

    async def async_step_next(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Add a TV now, or finish. Newer Home Assistant versions refuse a menu whose step
        has no async_step_ method ("doesn't support step next")."""
        return self.async_show_menu(step_id="next", menu_options=["tv", "finish"])

    async def async_step_finish(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_create_entry(title=HUB_TITLE, data={}, subentries=self._subentries)

    async def _async_tv_done(self) -> ConfigFlowResult:
        player = self._tv[CONF_PLAYER]
        self._subentries.append(
            ConfigSubentryData(
                data=self._tv, subentry_type=SUBENTRY_TV, title=tv_title(self.hass, player), unique_id=player
            )
        )
        return await self.async_step_finish()


class IPTVOptionsFlow(OptionsFlow):
    """IPTV Manager's own options (the gear on its integration page)."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={**self.config_entry.options, CONF_SHOW_PANEL: bool(user_input[CONF_SHOW_PANEL])}
            )
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SHOW_PANEL, default=self.config_entry.options.get(CONF_SHOW_PANEL, True)
                ): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)


# ======================================================================= sub-entries
class _SubentryBase(ConfigSubentryFlow):
    """Helpers shared by the playlist and TV sub-entry flows."""

    def _subentries(self, kind: str) -> list[Any]:
        return [s for s in self._get_entry().subentries.values() if s.subentry_type == kind]

    def _runtime(self) -> Any:
        entry = self._get_entry()
        return entry.runtime_data if entry.state is ConfigEntryState.LOADED else None


class PlaylistSubentryFlow(_PlaylistSteps, _SubentryBase):
    """+ Add playlist, and a playlist's ✎ (source / login, or settings)."""

    def __init__(self) -> None:
        self._pl = {}
        self._pl_title = "IPTV"
        self._editing = False

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return self.async_show_menu(step_id="user", menu_options=[SOURCE_M3U, SOURCE_XTREAM])

    def _source_taken(self, unique_id: str) -> bool:
        mine = self._get_reconfigure_subentry().subentry_id if self._editing else None
        return any(s.unique_id == unique_id and s.subentry_id != mine for s in self._subentries(SUBENTRY_PLAYLIST))

    def _current_title(self) -> str | None:
        return self._pl_title if self._editing else None

    def _playlist_groups(self) -> dict[str, int]:
        if not self._editing or (runtime := self._runtime()) is None:
            return {}
        playlist = runtime.playlists.get(self._get_reconfigure_subentry().subentry_id)
        return playlist.group_counts() if playlist else {}

    async def _async_playlist_done(self) -> SubentryFlowResult:
        if self._editing:
            return self.async_update_and_abort(
                self._get_entry(), self._get_reconfigure_subentry(), title=self._pl_title, data=self._pl
            )
        return self.async_create_entry(title=self._pl_title, data=self._pl, unique_id=self._pl_unique)

    # ------------------------------------------------------------ reconfigure
    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        self._editing = True
        self._pl = dict(subentry.data)
        self._pl_title = subentry.title
        return self.async_show_menu(
            step_id="reconfigure", menu_options=["reconfigure_m3u", "reconfigure_xtream", "pl_settings"]
        )

    async def async_step_reconfigure_m3u(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """New M3U URL."""
        old = self._pl if self._pl.get(CONF_SOURCE_TYPE) == SOURCE_M3U else {}
        errors: dict[str, str] = {}
        if user_input is not None:
            url = user_input[CONF_M3U_URL].strip()
            unique_id = f"m3u:{url}"
            epg = _epg_from(user_input)
            user_agent = self._pl.get(CONF_USER_AGENT)
            if self._source_taken(unique_id):
                errors["base"] = "already_configured"
            elif (error := await self._async_validate_source(SOURCE_M3U, {CONF_M3U_URL: url}, user_agent)) is not None:
                errors["base"] = error
            elif (error := await self._async_validate_epg(epg, user_agent)) is not None:
                errors[CONF_EPG_URL] = error
            else:
                source = {CONF_SOURCE_TYPE: SOURCE_M3U, CONF_M3U_URL: url}
                if epg:
                    source[CONF_EPG_URL] = epg
                return await self._async_save_source(unique_id, source)

        schema = vol.Schema(
            {
                vol.Required(CONF_M3U_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
                vol.Optional(CONF_EPG_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
            }
        )
        suggested = user_input or {k: old[k] for k in (CONF_M3U_URL, CONF_EPG_URL) if old.get(k)}
        return self.async_show_form(
            step_id="reconfigure_m3u",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
            description_placeholders={"reason": self._last_reason},
        )

    async def async_step_reconfigure_xtream(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """New Xtream Codes login. The password can be left empty to keep the saved one."""
        old = self._pl if self._pl.get(CONF_SOURCE_TYPE) == SOURCE_XTREAM else {}
        errors: dict[str, str] = {}
        if user_input is not None:
            server = normalize_server(user_input[CONF_SERVER])
            username = user_input[CONF_USERNAME].strip()
            password = user_input.get(CONF_PASSWORD) or ""
            if not password and old.get(CONF_SERVER) == server and old.get(CONF_USERNAME) == username:
                password = old.get(CONF_PASSWORD, "")
            unique_id = f"xtream:{server}:{username}"
            values = {CONF_SERVER: server, CONF_USERNAME: username, CONF_PASSWORD: password}
            if not password:
                errors[CONF_PASSWORD] = "password_required"
            elif self._source_taken(unique_id):
                errors["base"] = "already_configured"
            elif (
                error := await self._async_validate_source(SOURCE_XTREAM, values, self._pl.get(CONF_USER_AGENT))
            ) is None:
                return await self._async_save_source(
                    unique_id,
                    {CONF_SOURCE_TYPE: SOURCE_XTREAM, **values, CONF_OUTPUT_FORMAT: user_input[CONF_OUTPUT_FORMAT]},
                )
            else:
                errors["base"] = error

        schema = vol.Schema(
            {
                vol.Required(CONF_SERVER): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
                vol.Required(CONF_USERNAME): str,
                vol.Optional(CONF_PASSWORD): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
                vol.Required(
                    CONF_OUTPUT_FORMAT, default=old.get(CONF_OUTPUT_FORMAT, DEFAULT_OUTPUT_FORMAT)
                ): SelectSelector(SelectSelectorConfig(options=OUTPUT_FORMATS, translation_key=CONF_OUTPUT_FORMAT)),
            }
        )
        # Never send the saved password back to the browser.
        suggested = {k: v for k, v in (user_input or old).items() if k in (CONF_SERVER, CONF_USERNAME)}
        return self.async_show_form(
            step_id="reconfigure_xtream",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
            description_placeholders={"reason": self._last_reason},
        )

    async def _async_save_source(self, unique_id: str, source: dict[str, Any]) -> SubentryFlowResult:
        """Save a new source; a different provider starts with a fresh playlist and checklist."""
        subentry = self._get_reconfigure_subentry()
        data = {k: v for k, v in self._pl.items() if k not in SOURCE_KEYS}
        data.update(source)
        if unique_id != subentry.unique_id:
            # Another provider (or account): its categories differ, so the checklist starts
            # again from the preset, and the old provider's cached playlist is dropped so it
            # can't come back if the first download fails.
            for key in CHECKLIST_KEYS:
                data.pop(key, None)
            await Store(self.hass, STORAGE_VERSION, store_key(subentry.subentry_id)).async_remove()
            await Store(self.hass, STORAGE_VERSION, epg_store_key(subentry.subentry_id)).async_remove()
        return self.async_update_and_abort(
            self._get_entry(), subentry, unique_id=unique_id, data=data
        )


class TVSubentryFlow(_TVSteps, _SubentryBase):
    """+ Add TV, and a TV's ✎ (active playlist, or settings)."""

    def __init__(self) -> None:
        self._tv = {}
        self._editing = False

    def _used_players(self) -> set[str]:
        mine = self._get_reconfigure_subentry().subentry_id if self._editing else None
        return {s.data[CONF_PLAYER] for s in self._subentries(SUBENTRY_TV) if s.subentry_id != mine}

    def _available_playlists(self) -> list[tuple[str, str]]:
        return [(s.subentry_id, s.title) for s in self._subentries(SUBENTRY_PLAYLIST)]

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if not self._subentries(SUBENTRY_PLAYLIST):
            return self.async_abort(reason="no_playlists")
        return await self.async_step_tv(user_input)

    async def _async_tv_done(self) -> SubentryFlowResult:
        player = self._tv[CONF_PLAYER]
        if self._editing:
            return self.async_update_and_abort(self._get_entry(), self._get_reconfigure_subentry(), data=self._tv)
        return self.async_create_entry(title=tv_title(self.hass, player), data=self._tv, unique_id=player)

    # ------------------------------------------------------------ reconfigure
    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        self._editing = True
        self._tv = dict(subentry.data)
        menu = ["tv_settings"]
        runtime = self._runtime()
        tv = runtime.tvs.get(subentry.data[CONF_PLAYER]) if runtime is not None else None
        if tv is not None and len(tv.playlists) >= 2:
            menu.insert(0, "active_playlist")
        return self.async_show_menu(step_id="reconfigure", menu_options=menu)

    async def async_step_active_playlist(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Switch the TV's playlist at once (no reload)."""
        runtime = self._runtime()
        tv = runtime.tvs.get(self._tv[CONF_PLAYER]) if runtime is not None else None
        if tv is None:
            return self.async_abort(reason="not_loaded")
        if user_input is not None:
            if (playlist := runtime.playlists.get(user_input[CONF_PLAYLISTS])) is not None:
                tv.set_active(playlist, by_user=True)
            return self.async_abort(reason="active_playlist_saved")
        active = tv.active
        schema = vol.Schema(
            {
                vol.Required(CONF_PLAYLISTS, default=active.playlist_id if active else vol.UNDEFINED): SelectSelector(
                    SelectSelectorConfig(
                        options=[SelectOptionDict(value=p.playlist_id, label=p.title) for p in tv.playlists],
                        mode=SelectSelectorMode.LIST,
                    )
                )
            }
        )
        return self.async_show_form(
            step_id="active_playlist", data_schema=schema, description_placeholders={"tv": tv.name}
        )


class LimitSubentryFlow(_SubentryBase):
    """+ Add limit, and a limit's ✎: per-user rules checked before IPTV Manager tunes a TV."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._async_limit_form("user", user_input, {})

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        return await self._async_limit_form(
            "reconfigure", user_input, {CONF_NAME: subentry.title, **subentry.data}
        )

    async def _async_limit_form(
        self, step_id: str, user_input: dict[str, Any] | None, current: dict[str, Any]
    ) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {k: v for k, v in user_input.items() if v not in (None, "", [])}
            if not data.get(CONF_DAILY_MINUTES):  # 0 = unlimited
                data.pop(CONF_DAILY_MINUTES, None)
            title = str(data.pop(CONF_NAME, "") or "Limit").strip()
            if not data.get(CONF_USERS) and not data.get(CONF_INCLUDE_VOICE):
                errors["base"] = "no_users"
            elif not any(
                data.get(k)
                for k in (CONF_BLOCK_ADULT, CONF_BLOCKED_GROUPS, CONF_ALLOWED_FROM, CONF_ALLOWED_UNTIL, CONF_DAILY_MINUTES)
            ):
                errors["base"] = "no_rules"
            elif step_id == "reconfigure":
                return self.async_update_and_abort(
                    self._get_entry(), self._get_reconfigure_subentry(), title=title, data=data
                )
            else:
                return self.async_create_entry(title=title, data=data)
            current = {**current, **user_input}

        users = [
            SelectOptionDict(value=user.id, label=user.name or user.id)
            for user in await self.hass.auth.async_get_users()
            if user.is_active and not user.system_generated
        ]
        tvs = [SelectOptionDict(value=s.data[CONF_PLAYER], label=s.title) for s in self._subentries(SUBENTRY_TV)]
        groups: set[str] = set()
        if (runtime := self._runtime()) is not None:
            for playlist in runtime.playlists.values():
                groups.update(playlist.data.groups if playlist.data else [])
        groups.update(current.get(CONF_BLOCKED_GROUPS) or [])

        def default(key: str) -> dict[str, Any]:
            value = current.get(key)
            return {"default": value} if value not in (None, "") else {}

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, **default(CONF_NAME)): str,
                vol.Optional(CONF_USERS, default=current.get(CONF_USERS, [])): SelectSelector(
                    SelectSelectorConfig(options=users, multiple=True, mode=SelectSelectorMode.LIST)
                ),
                vol.Optional(CONF_INCLUDE_VOICE, default=bool(current.get(CONF_INCLUDE_VOICE))): BooleanSelector(),
                vol.Optional(CONF_TVS, default=current.get(CONF_TVS, [])): SelectSelector(
                    SelectSelectorConfig(options=tvs, multiple=True, mode=SelectSelectorMode.LIST)
                ),
                vol.Optional(CONF_BLOCK_ADULT, default=bool(current.get(CONF_BLOCK_ADULT))): BooleanSelector(),
                vol.Optional(CONF_BLOCKED_GROUPS, default=current.get(CONF_BLOCKED_GROUPS, [])): SelectSelector(
                    SelectSelectorConfig(
                        options=sorted(groups, key=str.casefold),
                        multiple=True,
                        custom_value=True,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(CONF_ALLOWED_FROM, **default(CONF_ALLOWED_FROM)): TimeSelector(),
                vol.Optional(CONF_ALLOWED_UNTIL, **default(CONF_ALLOWED_UNTIL)): TimeSelector(),
                vol.Optional(CONF_DAILY_MINUTES, default=current.get(CONF_DAILY_MINUTES) or 0): NumberSelector(
                    NumberSelectorConfig(min=0, max=1440, step=15, mode=NumberSelectorMode.BOX, unit_of_measurement="min")
                ),
            }
        )
        return self.async_show_form(step_id=step_id, data_schema=schema, errors=errors)


class TVGroupSubentryFlow(_SubentryBase):
    """+ Add TV group, and a group's ✎: TVs that channel changes go to together."""

    def __init__(self) -> None:
        self._title = ""
        self._data: dict[str, Any] = {}
        self._editing = False

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._async_group_form("user", user_input, {})

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        self._editing = True
        subentry = self._get_reconfigure_subentry()
        current = {CONF_NAME: subentry.title, **subentry.data}
        current[CONF_ALIASES] = ", ".join(parse_aliases(subentry.data.get(CONF_ALIASES)))
        return await self._async_group_form("reconfigure", user_input, current)

    def _taken_names(self) -> set[str]:
        """Names and other names of the other groups (folded)."""
        mine = self._get_reconfigure_subentry().subentry_id if self._editing else None
        taken: set[str] = set()
        for sub in self._subentries(SUBENTRY_TV_GROUP):
            if sub.subentry_id != mine:
                taken |= {fold(n) for n in [sub.title, *parse_aliases(sub.data.get(CONF_ALIASES))]}
        return taken

    def _no_common_playlist(self, players: list[str]) -> list[str]:
        """Empty when the TVs share a playlist; else "TV: playlists" lines for the warning."""
        playlists = {s.subentry_id: s.title for s in self._subentries(SUBENTRY_PLAYLIST)}
        by_player = {s.data.get(CONF_PLAYER): s for s in self._subentries(SUBENTRY_TV)}
        sets: list[tuple[str, set[str]]] = []
        for player in players:
            if (sub := by_player.get(player)) is None:
                continue
            ids = sub.data.get(CONF_PLAYLISTS)
            sets.append((sub.title, set(ids if ids is not None else playlists) & set(playlists)))
        if not sets or set.intersection(*(ids for _t, ids in sets)):
            return []
        return [
            f"{title}: {', '.join(sorted(playlists[i] for i in ids)) or 'none'}" for title, ids in sets
        ]

    async def _async_group_form(
        self, step_id: str, user_input: dict[str, Any] | None, current: dict[str, Any]
    ) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            title = " ".join(str(user_input.get(CONF_NAME, "")).split())
            players = list(dict.fromkeys(user_input.get(CONF_TVS) or []))
            aliases = parse_aliases(user_input.get(CONF_ALIASES))
            names = [fold(n) for n in [title, *aliases]]
            if not title:
                errors[CONF_NAME] = "name_needed"
            elif len(players) < 2:
                errors[CONF_TVS] = "too_few_tvs"
            elif set(names) & self._taken_names() or len(set(names)) < len(names):
                errors["base"] = "name_taken"
            else:
                self._title = title
                self._data = {CONF_TVS: players}
                if aliases:
                    self._data[CONF_ALIASES] = aliases
                if self._no_common_playlist(players):
                    return await self.async_step_no_common_playlist()
                return self._async_save()
            current = {**current, **user_input}

        tvs = [SelectOptionDict(value=s.data[CONF_PLAYER], label=s.title) for s in self._subentries(SUBENTRY_TV)]
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=current.get(CONF_NAME, "")): str,
                vol.Required(CONF_TVS, default=current.get(CONF_TVS, [])): SelectSelector(
                    SelectSelectorConfig(options=tvs, multiple=True, mode=SelectSelectorMode.LIST)
                ),
                vol.Optional(CONF_ALIASES, default=current.get(CONF_ALIASES) or ""): str,
            }
        )
        return self.async_show_form(step_id=step_id, data_schema=schema, errors=errors)

    async def async_step_no_common_playlist(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """The TVs have no playlist in common: still allowed (channels are found by name)."""
        if user_input is not None:
            return self._async_save()
        return self.async_show_form(
            step_id="no_common_playlist",
            data_schema=vol.Schema({}),
            description_placeholders={"tvs": "\n".join(f"- {line}" for line in self._no_common_playlist(self._data[CONF_TVS]))},
        )

    def _async_save(self) -> SubentryFlowResult:
        if self._editing:
            return self.async_update_and_abort(
                self._get_entry(), self._get_reconfigure_subentry(), title=self._title, data=self._data
            )
        return self.async_create_entry(title=self._title, data=self._data)
