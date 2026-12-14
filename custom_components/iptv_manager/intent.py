"""Voice: IPTVPlayChannel ("watch ESPN", "put on channel 205 in the bedroom", "watch ESPN on
<playlist name>"), IPTVLastChannel ("go back", "last channel": the channel watched before),
IPTVSetPlaylist ("use the <playlist name> playlist", "switch to the next playlist") and
IPTVWhatsOn ("what's on ESPN", "what's on the TV") and IPTVFindProgram ("what channel is the
Maple Leafs game on": answers from the program guide, never tunes).

Home Assistant loads this file itself (intent platform). The handler also becomes a tool
for AI conversation agents. Sentences for the built-in Assist agent ship separately as
custom_sentences/en/iptv_manager.yaml (see the README), because an integration can't add
sentences to the built-in agent.
"""

from __future__ import annotations

import re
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
from homeassistant.util import dt as dt_util

try:  # Home Assistant 2026.11+ validates slots with probatio
    import probatio as _schema
except ImportError:  # older versions
    import voluptuous as _schema

from .const import CONF_ABSORBED, DOMAIN, SOURCE_VOICE
from .epg import loop_channel_title, loose_name, norm_name, title_matches, title_words
from .groups import Outcome, async_last_together, channel_for, find_group, join_names, run_together
from .models import search_channels
from .voice_text import Voice, speakable

if TYPE_CHECKING:
    from .coordinator import IPTVData, PlaylistCoordinator
    from .groups import TVGroup
    from .models import Channel
    from .tv import TV

INTENT_PLAY_CHANNEL = "IPTVPlayChannel"
INTENT_SET_PLAYLIST = "IPTVSetPlaylist"
INTENT_WHATS_ON = "IPTVWhatsOn"
INTENT_FIND_PROGRAM = "IPTVFindProgram"
INTENT_LAST_CHANNEL = "IPTVLastChannel"
NEXT_PLAYLIST = "next"  # playlist slot value of "switch to the next / other playlist" (any language)
ALL_TVS = "all"  # tvs slot value of "on all the TVs" / "on the basement TVs" (any language)


async def async_setup_intents(hass: HomeAssistant) -> None:
    """Register the integration's intents."""
    intent.async_register(hass, PlayChannelIntent())
    intent.async_register(hass, SetPlaylistIntent())
    intent.async_register(hass, WhatsOnIntent())
    intent.async_register(hass, FindProgramIntent())
    intent.async_register(hass, LastChannelIntent())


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


def _tv_of_device(hass: HomeAssistant, tvs: list[TV], device_id: str) -> TV | None:
    """The TV whose media player is on this device (the remote card sends its TV's device)."""
    registry = er.async_get(hass)
    for tv in tvs:
        entry = registry.async_get(tv.player)
        if entry is not None and entry.device_id == device_id:
            return tv
    return None


def _pick_tv(
    hass: HomeAssistant, voice: Voice, tvs: list[TV], area_name: str | None, device_id: str | None
) -> TV:
    """The TV in the named area, else the TV whose own device asked, else the TV in the
    voice device's area, else the only TV. With several TVs in the area: the one that's
    on, else ask which (by name)."""
    if area_name:
        if (area_id := _area_id(hass, area_name)) is None:
            raise intent.IntentHandleError(voice.say("no_area", area=area_name))
        in_area = [tv for tv in tvs if _player_area(hass, tv.player) == area_id]
        if not in_area:
            raise intent.IntentHandleError(voice.say("no_tv_in_area", area=area_name))
        return _one_tv(voice, in_area, area_name)
    if device_id and (own := _tv_of_device(hass, tvs, device_id)) is not None:
        return own  # asked from the TV itself (its remote card's voice button)
    if device_id and (device := dr.async_get(hass).async_get(device_id)) and device.area_id:
        in_area = [tv for tv in tvs if _player_area(hass, tv.player) == device.area_id]
        if in_area:
            area = ar.async_get(hass).async_get_area(device.area_id)
            return _one_tv(voice, in_area, area.name if area else device.area_id)
    if len(tvs) == 1:
        return tvs[0]
    raise intent.IntentHandleError(voice.say("which_tv", tvs=", ".join(tv.name for tv in tvs)))


def _one_tv(voice: Voice, tvs: list[TV], area: str) -> TV:
    """One of the TVs of an area: the only one, else the only one that's on."""
    if len(tvs) == 1:
        return tvs[0]
    awake = [tv for tv in tvs if not tv.is_asleep]
    if len(awake) == 1:
        return awake[0]
    raise intent.IntentHandleError(
        voice.say("which_tv_in_area", area=area, tvs=", ".join(tv.name for tv in (awake or tvs)))
    )


def _name_words(text: str, voice: Voice) -> list[str]:
    """'the Bar TV' -> ['bar']: lower case, no leading article, no "TV" words."""
    words = voice.strip_leading([w for w in re.split(r"[^\w']+", text.casefold()) if w])
    return [w for w in words if w not in voice.words("tv_words")]


def _tv_by_name(tvs: list[TV], spoken: str, voice: Voice) -> TV | None:
    """The one TV whose name has every spoken word ("bar TV" -> Basement Bar TV), else None
    (no TV, or several: "basement TV")."""
    said = set(_name_words(spoken, voice))
    if not said:
        return None
    hits = [tv for tv in tvs if said <= set(_name_words(tv.name, voice))]
    return hits[0] if len(hits) == 1 else None


def _said_tv(spoken: str, voice: Voice) -> bool:
    return any(w in voice.words("tv_words") for w in re.split(r"[^\w']+", spoken.casefold()))


def _channel_named(tv: TV, text: str, voice: Voice) -> bool:
    """A channel of the TV's active playlist is called exactly that (it wins over a TV name)."""
    playlist = tv.active
    if playlist is None or playlist.data is None:
        return False
    return _exact_channel(playlist, " ".join(_request_words(text, voice))) is not None


def _split_on_tv(tvs: list[TV], query: str, voice: Voice) -> tuple[str, TV | None]:
    """'ESPN on the bar TV' -> ('ESPN', Basement Bar TV), unless the whole request is a
    channel's exact name."""
    words = query.split()
    joiners = voice.words("tv_joiners")
    for i in range(len(words) - 2, 0, -1):
        if words[i].casefold() in joiners:
            tv = _tv_by_name(tvs, " ".join(words[i + 1 :]), voice)
            if tv is not None and not _channel_named(tv, query, voice):
                return " ".join(words[:i]), tv
    return query, None


def _find(playlist, query: str, voice: Voice):
    """The channel for a spoken name, also trying it without a leading article and a
    trailing "channel" ("the golf channel" -> "golf channel" -> "golf")."""
    tries = [query]
    words = query.split()
    if (shorter := voice.strip_leading(words)) != words:
        words = shorter
        tries.append(" ".join(words))
    if len(words) > 1 and (shorter := voice.strip_trailing(words, "channel_words")) != words:
        tries.append(" ".join(shorter))
    if len(words) > 1 and (shorter := voice.strip_trailing(words, "event_words")) != words:
        tries.append(" ".join(shorter))  # "toronto maple leafs game" -> "toronto maple leafs"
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


def _request_words(query: str, voice: Voice) -> list[str]:
    """A spoken request without a leading article or a trailing channel / event word
    ("the Toronto Maple Leafs game" -> ["Toronto", "Maple", "Leafs"])."""
    words = voice.strip_leading(query.split())
    if len(words) > 1:
        words = voice.strip_trailing(voice.strip_trailing(words, "event_words"), "channel_words")
    return words


def _exact_channel(playlist, text: str):
    """A visible channel whose name is exactly the request ("espn" -> "US: ESPN HD" via the
    loose name), so plain channel requests never turn into a guide search."""
    wanted, loose = norm_name(text), loose_name(text)
    if not wanted:
        return None
    by_loose = None
    for ch in playlist.channels_in_group(None):
        if norm_name(ch.name) == wanted:
            return ch
        if by_loose is None and loose and loose_name(ch.name) == loose:
            by_loose = ch
    return by_loose


_LOOP_SPOKEN_RE = re.compile(r"^24\s*(?:/|-|\s)?\s*7\b\s*:?\s*")


def _spoken_loop(words: list[str], voice: Voice) -> tuple[list[str], bool]:
    """Request words without a leading "24/7" and whether it was said. Speech-to-text writes
    it as "24/7", "24-7", "24 7", "247" or in words ("twenty four seven")."""
    text = " ".join(words)
    if (m := _LOOP_SPOKEN_RE.match(text)) and m.end() < len(text):
        return text[m.end():].split(), True
    lowered = " ".join(title_words(text))
    for phrase in sorted(voice.words("loop_words"), key=len, reverse=True):
        said = " ".join(title_words(phrase))
        if lowered.startswith(said + " "):
            return lowered[len(said) + 1 :].split(), True
    return words, False


def _loop_channel(playlist, text: str):
    """A visible 24/7 channel whose show has every word of the request ("star wars" ->
    "24/7: Star Wars Saga"), the closest name first. The guide search skips 24/7 channels,
    so they're found here by name."""
    wanted = title_words(text)
    if not wanted:
        return None
    best = None
    for ch in playlist.channels_in_group(None):
        if (show := loop_channel_title(ch.name)) is None or not title_matches(wanted, show):
            continue
        rank = (len(title_words(show)), ch.number or 0)
        if best is None or rank < best[0]:
            best = (rank, ch)
    return best[1] if best else None


def _when(voice: Voice, timestamp: float) -> tuple[str, str | None]:
    """(local time, day name or None when it's today) for a reply."""
    local = dt_util.as_local(dt_util.utc_from_timestamp(timestamp))
    time = local.strftime(voice.text("time_format")).lstrip("0")
    today = dt_util.as_local(dt_util.utcnow()).date()
    return time, None if local.date() == today else local.strftime(voice.text("day_format"))


GUIDE_SOON = 15 * 60  # a program starting within 15 minutes is tuned now


def _spoken_error(intent_obj: intent.Intent, err: intent.IntentHandleError) -> intent.IntentResponse:
    """Answer with the reason ("I couldn't find ESPN in <playlist name>") instead of Assist's generic
    "An unexpected error occurred"."""
    response = intent_obj.create_response()
    response.async_set_error(intent.IntentResponseErrorCode.FAILED_TO_HANDLE, str(err))
    return response


def _hub_data(hass: HomeAssistant, voice: Voice) -> IPTVData:
    hub = next(
        (
            entry
            for entry in hass.config_entries.async_entries(DOMAIN)
            if entry.state is ConfigEntryState.LOADED and not entry.data.get(CONF_ABSORBED)
        ),
        None,
    )
    if hub is None or not hub.runtime_data.tvs:
        raise intent.IntentHandleError(voice.say("no_tvs"))
    return hub.runtime_data


def _hub_tvs(hass: HomeAssistant, voice: Voice) -> list[TV]:
    return list(_hub_data(hass, voice).tvs.values())


# ------------------------------------------------------------------ several TVs at once
def _area_tvs(hass: HomeAssistant, voice: Voice, tvs: list[TV], area_name: str) -> list[TV]:
    if (area_id := _area_id(hass, area_name)) is None:
        raise intent.IntentHandleError(voice.say("no_area", area=area_name))
    in_area = [tv for tv in tvs if _player_area(hass, tv.player) == area_id]
    if not in_area:
        raise intent.IntentHandleError(voice.say("no_tv_in_area", area=area_name))
    return in_area


def _many_tvs(
    hass: HomeAssistant, voice: Voice, tvs: list[TV], groups: list[TVGroup], words: list[str]
) -> list[TV] | None:
    """Several TVs named in a request, else None:
    a TV group's name or other name ("the basement TVs" when a group is called that), "all /
    every / both TVs" (all of them), "all the basement TVs" / "the basement TVs" (the TVs in
    that area)."""
    words = voice.strip_leading(words)
    if not words:
        return None
    tv_words = voice.words("tv_words") | voice.words("many_tv_words")
    if (group := find_group(groups, " ".join(words), tv_words)) is not None:
        return group.tvs({tv.player: tv for tv in tvs}) or None
    said_all = False
    while words and words[0].casefold() in voice.words("all_words") | voice.words("all_fillers"):
        said_all |= words[0].casefold() in voice.words("all_words")
        words = words[1:]
    plural = any(w.casefold() in voice.words("many_tv_words") for w in words)
    core = [w for w in words if w.casefold() not in tv_words]
    if not (said_all or plural):
        return None
    if not core:
        return list(tvs)
    if _area_id(hass, " ".join(core)) is None:
        return None
    return _area_tvs(hass, voice, tvs, " ".join(core))


def _split_on_many(
    hass: HomeAssistant, voice: Voice, tvs: list[TV], groups: list[TVGroup], query: str
) -> tuple[str, list[TV] | None]:
    """'ESPN on all the basement TVs' -> ('ESPN', [the basement TVs]), unless the whole
    request is a channel's exact name."""
    words = query.split()
    joiners = voice.words("tv_joiners")
    for i in range(len(words) - 2, 0, -1):
        if words[i].casefold() in joiners:
            many = _many_tvs(hass, voice, tvs, groups, words[i + 1 :])
            if many and not _channel_named(many[0], query, voice):
                return " ".join(words[:i]), many
    return query, None


def _slot_tvs(
    hass: HomeAssistant, voice: Voice, tvs: list[TV], groups: list[TVGroup], slots: dict
) -> list[TV] | None:
    """TVs from the sentence's own slots: tvs = all (with or without an area), or a TV group
    name. None when the sentence named no group of TVs."""
    area_name = slots.get("area", {}).get("value")
    if str(slots.get("tvs", {}).get("value") or "").casefold() == ALL_TVS:
        return _area_tvs(hass, voice, tvs, area_name) if area_name else list(tvs)
    if spoken := slots.get("tv_group", {}).get("value"):
        words = str(spoken).split()
        if (many := _many_tvs(hass, voice, tvs, groups, words)) is not None:
            return many
        if (tv := _tv_by_name(tvs, str(spoken), voice)) is not None:
            return [tv]
        if _area_id(hass, " ".join(voice.strip_leading(words))) is not None:
            return [_one_tv(voice, _area_tvs(hass, voice, tvs, " ".join(voice.strip_leading(words))), str(spoken))]
        raise intent.IntentHandleError(voice.say("no_tv_named", tv=spoken))
    return None


def _speech_many(
    voice: Voice, outcomes: list[Outcome], channel: str, ok_key: str, some_key: str
) -> str:
    """'Switching A and B to ESPN', or which ones didn't change and why."""
    and_word = voice.text("and_word")
    done = [o.name for o in outcomes if o.ok]
    failed = [o for o in outcomes if not o.ok]
    if not done:
        raise intent.IntentHandleError(
            voice.say("none_tuned", error="; ".join(f"{o.name}: {o.error}" for o in failed))
        )
    if not failed:
        return voice.say(ok_key, tv=join_names(done, and_word), channel=speakable(channel))
    return voice.say(
        some_key,
        tvs=join_names(done, and_word),
        channel=speakable(channel),
        failed=join_names([o.name for o in failed], and_word),
        error="; ".join(str(o.error) for o in failed),
    )


async def _async_tune_many(
    intent_obj: intent.Intent,
    tvs: list[TV],
    channel: Channel,
    playlist: PlaylistCoordinator,
    explicit: bool,
) -> list[Outcome]:
    """The lead TV's channel on every TV, at the same time."""

    def job(tv: TV):
        found = (channel, playlist) if tv is tvs[0] else channel_for(tv, channel, playlist, explicit)

        async def run() -> Channel:
            if found is None:
                where = tv.active.title if tv.active is not None else "its playlists"
                raise LookupError(f"no {channel.name} in {where}")
            await tv.async_play(found[0], found[1], source=SOURCE_VOICE, context=intent_obj.context)
            return found[0]

        return run

    for outcome in (outcomes := await run_together([(tv.name, job(tv)) for tv in tvs])):
        if outcome.error is not None and not isinstance(outcome.error, Exception):
            raise outcome.error
    return outcomes


def _clean_playlist_name(text: str, voice: Voice) -> str:
    """'the <playlist name> playlist' -> '<playlist name>'."""
    words = voice.strip_trailing(voice.strip_leading(text.strip().split()), "playlist_words")
    return " ".join(words).casefold()


def _tv_playlist(tv: TV, spoken: str, voice: Voice) -> PlaylistCoordinator | None:
    """One of the TV's playlists by spoken name (case-insensitive, 'the ... playlist' allowed)."""
    wanted = _clean_playlist_name(spoken, voice)
    if not wanted:
        return None
    for playlist in tv.playlists:
        if playlist.title.casefold() == wanted:
            return playlist
    # A spoken name may lose punctuation or spacing ("i p t v", "my-iptv").
    squash = "".join(ch for ch in wanted if ch.isalnum())
    for playlist in tv.playlists:
        if "".join(ch for ch in playlist.title.casefold() if ch.isalnum()) == squash:
            return playlist
    return None


def _said_last(query: str, voice: Voice) -> bool:
    """'the last channel', 'previous channel': the channel watched before this one."""
    words = " ".join(voice.strip_leading(query.split())).casefold()
    return words in voice.words("last_words")


def _split_on_playlist(tv: TV, query: str, voice: Voice) -> tuple[str, PlaylistCoordinator | None]:
    """'ESPN on <playlist name>' -> ('ESPN', that playlist) when it is one of the TV's playlists."""
    words = query.split()
    joiners = voice.words("from_words")
    for i in range(len(words) - 1, 0, -1):
        if words[i].casefold() in joiners and i < len(words) - 1:
            if (playlist := _tv_playlist(tv, " ".join(words[i + 1 :]), voice)) is not None:
                return " ".join(words[:i]), playlist
    return query, None


class PlayChannelIntent(intent.IntentHandler):
    """Tune an IPTV Manager TV to a channel by name or number."""

    intent_type = INTENT_PLAY_CHANNEL
    description = (
        "Changes the channel on a TV controlled by IPTV Manager. Give the channel's name "
        "(for example ESPN) or number, optionally the room the TV is in, and optionally the "
        "playlist (provider) to take the channel from, which then becomes the TV's playlist."
    )

    @property
    def slot_schema(self) -> dict:
        return {
            _schema.Required("channel"): intent.non_empty_string,
            _schema.Optional("area"): cv.string,
            _schema.Optional("playlist"): cv.string,
            _schema.Optional("tvs"): cv.string,
            _schema.Optional("tv_group"): cv.string,
        }

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        try:
            return await self._async_handle(intent_obj)
        except intent.IntentHandleError as err:
            return _spoken_error(intent_obj, err)

    async def _async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        hass = intent_obj.hass
        voice = Voice(intent_obj.language)
        slots = self.async_validate_slots(intent_obj.slots)
        query = str(slots["channel"]["value"]).strip()
        if re.fullmatch(r"\d+\.0", query):
            query = query[:-2]  # number ranges can arrive as 205.0
        area_name = slots.get("area", {}).get("value")
        spoken_playlist = slots.get("playlist", {}).get("value")

        data = _hub_data(hass, voice)
        tvs = list(data.tvs.values())
        # Several TVs: "on all the basement TVs", "on every TV", "on <TV group name>".
        many = _slot_tvs(hass, voice, tvs, data.groups, slots)
        if many is None and not area_name:
            query, many = _split_on_many(hass, voice, tvs, data.groups, query)
        named_tv = None
        if many is None and not area_name:
            # "watch ESPN on the bar TV": a TV named in the request.
            query, named_tv = _split_on_tv(tvs, query, voice)
        if many is not None and len(many) == 1:
            named_tv, many = many[0], None
        tv = (many[0] if many else None) or named_tv or _pick_tv(
            hass, voice, tvs, area_name, intent_obj.device_id
        )

        playlist = tv.active
        if (
            not spoken_playlist
            and _said_last(query, voice)
            and (playlist is None or _exact_channel(playlist, query) is None)
        ):
            # "go to the last channel" caught by the channel wildcard (or an AI agent).
            return await _async_go_back(intent_obj, many or [tv], voice)
        if spoken_playlist:
            if (playlist := _tv_playlist(tv, spoken_playlist, voice)) is None:
                raise intent.IntentHandleError(voice.say("no_such_playlist", tv=tv.name, playlist=spoken_playlist))
        else:
            # "watch ESPN on <playlist name>" heard by a sentence without a playlist slot.
            query, named = _split_on_playlist(tv, query, voice)
            playlist = named or playlist
        if playlist is None or playlist.data is None:
            raise intent.IntentHandleError(voice.say("no_playlist_loaded", tv=tv.name))

        # 1. a number; 2. a channel named exactly that; 3. "24/7 <show>": that show's 24/7
        # channel; 4. the program guide (24/7 channels skipped): tuned when on now or soon;
        # 5. a 24/7 channel of the show ("Big Bang Theory"); 6. a later program in the guide:
        # say when and where; 7. the channel name search.
        response = intent_obj.create_response()
        speech: str | None = None
        words = _request_words(query, voice)
        channel = None
        if query.isdigit():
            channel = playlist.find_channel(query)
        elif words:
            channel = _exact_channel(playlist, " ".join(words))
            show_words, said_loop = _spoken_loop(words, voice)
            show = " ".join(_request_words(" ".join(show_words), voice))
            if channel is None and said_loop and (channel := _loop_channel(playlist, show)) is None:
                show = " ".join(words)  # no such 24/7 channel ("247 Sports"): search it all
            if channel is None:
                hits = playlist.find_programs(show)
                now = dt_util.utcnow().timestamp()
                if hits and hits[0][1]["start"] <= now + GUIDE_SOON:
                    channel, program = hits[0]
                    speech = voice.say(
                        "guide_tuned", title=speakable(program["title"]), channel=speakable(channel.name)
                    )
                elif (channel := _loop_channel(playlist, show)) is None and hits:
                    # Later today or another day, and no 24/7 channel: say when and where.
                    later, program = hits[0]
                    time, day = _when(voice, program["start"])
                    key = "guide_later_day" if day else "guide_later"
                    response.response_type = intent.IntentResponseType.QUERY_ANSWER
                    response.async_set_speech(
                        voice.say(
                            key, title=speakable(program["title"]), time=time, day=day,
                            channel=speakable(later.name),
                        )
                    )
                    return response
        if channel is None and (channel := _find(playlist, query, voice)) is None:
            raise intent.IntentHandleError(voice.say("channel_not_found", channel=query, playlist=playlist.title))
        if many:
            outcomes = await _async_tune_many(intent_obj, many, channel, playlist, bool(spoken_playlist))
            text = _speech_many(voice, outcomes, channel.name, "tuned", "tuned_some")
            response.async_set_speech(speech if speech and all(o.ok for o in outcomes) else text)
            return response
        try:
            await tv.async_play(channel, playlist, source=SOURCE_VOICE, context=intent_obj.context)
        except HomeAssistantError as err:
            raise intent.IntentHandleError(voice.say("tune_failed", tv=tv.name, error=err)) from err

        response.async_set_speech(speech or voice.say("tuned", tv=tv.name, channel=channel.name))
        return response


async def _async_go_back(intent_obj: intent.Intent, tvs: list[TV], voice: Voice) -> intent.IntentResponse:
    """Tune the TV back to the channel watched before this one. Several TVs: all of them to
    the first TV's last channel, at the same time."""
    tv = tvs[0]
    if len(tvs) > 1:
        if (last := tv.last_channel) is None:
            raise intent.IntentHandleError(voice.say("no_last_channel", tv=tv.name))
        outcomes = await async_last_together(tv, tvs[1:], source=SOURCE_VOICE, context=intent_obj.context)
        if outcomes is None:
            raise intent.IntentHandleError(voice.say("no_last_channel", tv=tv.name))
        for outcome in outcomes:
            if outcome.error is not None and not isinstance(outcome.error, Exception):
                raise outcome.error
        response = intent_obj.create_response()
        response.async_set_speech(_speech_many(voice, outcomes, last[0].name, "went_back", "went_back_some"))
        return response
    try:
        channel = await tv.async_play_last(source=SOURCE_VOICE, context=intent_obj.context)
    except HomeAssistantError as err:
        raise intent.IntentHandleError(voice.say("tune_failed", tv=tv.name, error=err)) from err
    if channel is None:
        raise intent.IntentHandleError(voice.say("no_last_channel", tv=tv.name))
    response = intent_obj.create_response()
    response.async_set_speech(voice.say("went_back", tv=tv.name, channel=speakable(channel.name)))
    return response


class LastChannelIntent(intent.IntentHandler):
    """Go back to the channel watched before (like a remote's Last button)."""

    intent_type = INTENT_LAST_CHANNEL
    description = (
        "Switches a TV controlled by IPTV Manager back to the channel it was on before the "
        "current one (like a remote's Last or Recall button). Asking again returns to where "
        "it was. Optionally give the room the TV is in."
    )

    @property
    def slot_schema(self) -> dict:
        return {
            _schema.Optional("area"): cv.string,
            _schema.Optional("tvs"): cv.string,
            _schema.Optional("tv_group"): cv.string,
        }

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        try:
            voice = Voice(intent_obj.language)
            slots = self.async_validate_slots(intent_obj.slots)
            data = _hub_data(intent_obj.hass, voice)
            tvs = list(data.tvs.values())
            if many := _slot_tvs(intent_obj.hass, voice, tvs, data.groups, slots):
                return await _async_go_back(intent_obj, many, voice)
            tv = _pick_tv(
                intent_obj.hass, voice, tvs, slots.get("area", {}).get("value"), intent_obj.device_id
            )
            return await _async_go_back(intent_obj, [tv], voice)
        except intent.IntentHandleError as err:
            return _spoken_error(intent_obj, err)


class SetPlaylistIntent(intent.IntentHandler):
    """Switch a TV to another of its playlists (providers)."""

    intent_type = INTENT_SET_PLAYLIST
    description = (
        "Switches the playlist (IPTV provider) a TV controlled by IPTV Manager uses for channel "
        "names and numbers. Give the playlist's name, or 'next' for the TV's next playlist, and "
        "optionally the room the TV is in."
    )

    @property
    def slot_schema(self) -> dict:
        return {
            _schema.Required("playlist"): intent.non_empty_string,
            _schema.Optional("area"): cv.string,
        }

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        try:
            return await self._async_handle(intent_obj)
        except intent.IntentHandleError as err:
            return _spoken_error(intent_obj, err)

    async def _async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        hass = intent_obj.hass
        voice = Voice(intent_obj.language)
        slots = self.async_validate_slots(intent_obj.slots)
        spoken = str(slots["playlist"]["value"]).strip()
        area_name = slots.get("area", {}).get("value")
        tv = _pick_tv(hass, voice, _hub_tvs(hass, voice), area_name, intent_obj.device_id)
        playlists = tv.playlists
        if len(playlists) < 2:
            raise intent.IntentHandleError(voice.say("one_playlist", tv=tv.name))
        if _clean_playlist_name(spoken, voice) in voice.words("next_words") | {NEXT_PLAYLIST}:
            active = tv.active
            index = playlists.index(active) if active in playlists else -1
            playlist = playlists[(index + 1) % len(playlists)]
        elif (playlist := _tv_playlist(tv, spoken, voice)) is None:
            raise intent.IntentHandleError(
                voice.say(
                    "no_such_playlist_list",
                    tv=tv.name,
                    playlist=spoken,
                    playlists=", ".join(p.title for p in playlists),
                )
            )
        response = intent_obj.create_response()
        if playlist is tv.active:
            response.async_set_speech(voice.say("playlist_already", tv=tv.name, playlist=playlist.title))
        else:
            tv.set_active(playlist)
            response.async_set_speech(voice.say("playlist_now", tv=tv.name, playlist=playlist.title))
        return response


class WhatsOnIntent(intent.IntentHandler):
    """Say what's on a channel now and next, from the program guide."""

    intent_type = INTENT_WHATS_ON
    description = (
        "Tells what program is on a channel now and what's next, from the IPTV program guide. "
        "Give the channel's name or number, or leave it out for the channel playing on the TV, "
        "and optionally the room the TV is in."
    )

    @property
    def slot_schema(self) -> dict:
        return {
            _schema.Optional("channel"): cv.string,
            _schema.Optional("area"): cv.string,
            _schema.Optional("playlist"): cv.string,
        }

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        try:
            return await self._async_handle(intent_obj)
        except intent.IntentHandleError as err:
            return _spoken_error(intent_obj, err)

    async def _async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        hass = intent_obj.hass
        voice = Voice(intent_obj.language)
        slots = self.async_validate_slots(intent_obj.slots)
        query = str(slots.get("channel", {}).get("value") or "").strip()
        if re.fullmatch(r"\d+\.0", query):
            query = query[:-2]
        area_name = slots.get("area", {}).get("value")
        spoken_playlist = slots.get("playlist", {}).get("value")
        tvs = _hub_tvs(hass, voice)
        # "what's on the bar TV": a TV's name instead of a channel (a channel with exactly
        # that name wins unless "TV" was said).
        named_tv = _tv_by_name(tvs, query, voice) if query and not area_name else None
        if named_tv is not None and not _said_tv(query, voice) and _channel_named(named_tv, query, voice):
            named_tv = None
        tv = named_tv or _pick_tv(hass, voice, tvs, area_name, intent_obj.device_id)

        # "what's on the TV" / no channel: the channel playing now.
        bare = " ".join(voice.strip_leading(query.split())).casefold()
        if named_tv is not None or not bare or bare in voice.words("now_words"):
            screen, app = tv.screen
            if screen != "iptv":
                # Off, or watching another app: say so instead of an old IPTV channel.
                response = intent_obj.create_response()
                response.response_type = intent.IntentResponseType.QUERY_ANSWER
                speech = voice.say("tv_off", tv=tv.name) if screen == "off" else voice.say(
                    "tv_on_app", tv=tv.name, app=speakable(app or "")
                )
                response.async_set_speech(speech)
                return response
            channel, playlist = tv.now_playing, tv.active
            if channel is None:
                raise intent.IntentHandleError(voice.say("nothing_playing", tv=tv.name))
        else:
            playlist = tv.active
            if spoken_playlist:
                if (playlist := _tv_playlist(tv, spoken_playlist, voice)) is None:
                    raise intent.IntentHandleError(
                        voice.say("no_such_playlist", tv=tv.name, playlist=spoken_playlist)
                    )
            else:
                query, named = _split_on_playlist(tv, query, voice)
                playlist = named or playlist
            if playlist is None or playlist.data is None:
                raise intent.IntentHandleError(voice.say("no_playlist_loaded", tv=tv.name))
            if (channel := _find(playlist, query, voice)) is None:
                raise intent.IntentHandleError(
                    voice.say("channel_not_found", channel=query, playlist=playlist.title)
                )

        programs = await playlist.async_programmes(channel) if playlist and playlist.has_epg else []
        response = intent_obj.create_response()
        response.response_type = intent.IntentResponseType.QUERY_ANSWER
        if not programs:
            response.async_set_speech(voice.say("no_program_info", channel=speakable(channel.name)))
            return response

        def when(timestamp: float) -> str:
            return _when(voice, timestamp)[0]

        current = programs[0]
        name, title = speakable(channel.name), speakable(current["title"])
        if len(programs) > 1:
            speech = voice.say(
                "whats_on", channel=name, title=title,
                end=when(current["end"]), next=speakable(programs[1]["title"]),
            )
        elif current.get("end"):
            speech = voice.say("whats_on_no_next", channel=name, title=title, end=when(current["end"]))
        else:
            speech = voice.say("whats_on_no_end", channel=name, title=title)
        response.async_set_speech(speech)
        return response


class FindProgramIntent(intent.IntentHandler):
    """Say which channel a show or game is on, and when, from the program guide. Never tunes."""

    intent_type = INTENT_FIND_PROGRAM
    description = (
        "Tells which channel a show or sports event is on and when, by searching the IPTV "
        "program guide (on now or within the next day). Only answers; it doesn't change the "
        "channel. Give the show or event (for example the Toronto Maple Leafs game), optionally "
        "the room the TV is in."
    )

    @property
    def slot_schema(self) -> dict:
        return {
            _schema.Required("program"): intent.non_empty_string,
            _schema.Optional("area"): cv.string,
            _schema.Optional("playlist"): cv.string,
        }

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        try:
            return await self._async_handle(intent_obj)
        except intent.IntentHandleError as err:
            return _spoken_error(intent_obj, err)

    async def _async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        hass = intent_obj.hass
        voice = Voice(intent_obj.language)
        slots = self.async_validate_slots(intent_obj.slots)
        query = str(slots["program"]["value"]).strip()
        area_name = slots.get("area", {}).get("value")
        spoken_playlist = slots.get("playlist", {}).get("value")
        tv = _pick_tv(hass, voice, _hub_tvs(hass, voice), area_name, intent_obj.device_id)

        if spoken_playlist:
            if (playlist := _tv_playlist(tv, spoken_playlist, voice)) is None:
                raise intent.IntentHandleError(voice.say("no_such_playlist", tv=tv.name, playlist=spoken_playlist))
            playlists = [playlist]
        else:
            query, named = _split_on_playlist(tv, query, voice)
            # The named playlist, else the active one first, then the TV's other playlists.
            playlists = [named] if named else [tv.active, *(p for p in tv.playlists if p is not tv.active)]
        playlists = [p for p in playlists if p is not None and p.data is not None]
        if not playlists:
            raise intent.IntentHandleError(voice.say("no_playlist_loaded", tv=tv.name))
        words, said_loop = _spoken_loop(_request_words(query, voice), voice)
        spoken = " ".join(_request_words(" ".join(words), voice)) or query
        # "what channel is 24/7 Seinfeld on": the 24/7 channel, no guide needed.
        loop = next((ch for p in playlists if (ch := _loop_channel(p, spoken)) is not None), None) if said_loop else None
        if said_loop and loop is None:
            spoken = " ".join(_request_words(query, voice)) or query  # no such 24/7 channel
        if loop is not None:
            response = intent_obj.create_response()
            response.response_type = intent.IntentResponseType.QUERY_ANSWER
            response.async_set_speech(voice.say("loop_channel", channel=speakable(loop.name)))
            return response
        with_guide = [p for p in playlists if p.guide is not None]
        if not with_guide:
            raise intent.IntentHandleError(voice.say("no_guide", playlist=playlists[0].title))

        hits = next((h for p in with_guide if (h := p.find_programs(spoken))), [])
        response = intent_obj.create_response()
        response.response_type = intent.IntentResponseType.QUERY_ANSWER
        if not hits:
            # Not in the guide, but maybe a 24/7 channel shows it ("Big Bang Theory").
            loop = next((ch for p in playlists if (ch := _loop_channel(p, spoken)) is not None), None)
            if loop is not None:
                response.async_set_speech(voice.say("program_channel", channel=speakable(loop.name)))
            else:
                response.async_set_speech(voice.say("program_not_found", title=spoken))
            return response

        # A team or event channel's guide often just repeats its name ("US: TORONTO MAPLE LEAFS"):
        # prefer a real program title, else say the channel.
        def placeholder(hit) -> bool:
            return loose_name(hit[1]["title"]) == loose_name(hit[0].name)

        channel, program = next((h for h in hits if not placeholder(h)), hits[0])
        title, name = speakable(program["title"]), speakable(channel.name)
        now = dt_util.utcnow().timestamp()
        if placeholder((channel, program)):
            speech = voice.say("program_channel", channel=name)
        elif program["start"] <= now:
            if program.get("end"):
                speech = voice.say("program_on_now", title=title, channel=name, end=_when(voice, program["end"])[0])
            else:
                speech = voice.say("program_on_now_no_end", title=title, channel=name)
        else:
            time, day = _when(voice, program["start"])
            key = "guide_later_day" if day else "guide_later"
            speech = voice.say(key, title=title, time=time, day=day, channel=name)
        response.async_set_speech(speech)
        return response
