"""Voice: IPTVPlayChannel ("watch ESPN", "put on channel 205 in the bedroom", "watch ESPN on
<playlist name>"), IPTVLastChannel ("go back", "last channel": the channel watched before),
IPTVSetPlaylist ("use the <playlist name> playlist", "switch to the next playlist") and
IPTVWhatsOn ("what's on ESPN", "what's on the TV"), IPTVFindProgram ("what channel is the
Hawks game on": answers from the program guide, never tunes) and IPTVTuneAtStart ("put the
Hawks game on when it starts", or "put it on when it starts" after asking about a program:
a tune at start, as in the guide), IPTVListScheduled ("what's set to come on": tunes at
start and the asker's reminders) and IPTVCancelScheduled ("cancel the Hawks game tune at
start", "cancel it", "cancel all tunes at start") and IPTVRemindMe ("remind me when the
Hawks game starts", "remind me 10 minutes before it starts": the asker's phone).

Home Assistant loads this file itself (intent platform). The handler also becomes a tool
for AI conversation agents. Sentences for the built-in Assist agent ship separately as
custom_sentences/en/iptv_manager.yaml (see the README), because an integration can't add
sentences to the built-in agent.
"""

from __future__ import annotations

import re
import time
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
from .epg import AIR_LIVE, AIR_REPLAY, loop_channel_title, loose_name, norm_name, title_matches, title_words
from .groups import Outcome, async_last_together, channel_for, find_group, join_names, run_together
from .limits import channel_blocked
from .models import search_channels
from .scheduled import KIND_REMIND, KIND_TUNE, REMIND_BEFORE, REMIND_BEFORE_MAX, check_new, clash, get_scheduler
from .follows import (
    FOLLOW_MAX, GAME, LISTING, asked_game, find_follows, named_show, same_follow, search_word, team_name,
)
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
INTENT_TUNE_AT_START = "IPTVTuneAtStart"
INTENT_LIST_SCHEDULED = "IPTVListScheduled"
INTENT_CANCEL_SCHEDULED = "IPTVCancelScheduled"
INTENT_REMIND_ME = "IPTVRemindMe"
INTENT_FOLLOW_TEAM = "IPTVFollowTeam"
INTENT_UNFOLLOW_TEAM = "IPTVUnfollowTeam"
INTENT_LIST_FOLLOWS = "IPTVListFollows"
IT_MEMORY = f"{DOMAIN}_voice_it"  # the program last answered about, per voice device ("put it on...")
IT_FOR = 600  # s it's remembered
# Tune at start by voice never changes the channel at once: a program that's only on now
# is answered ("already on"), so a loose match can't switch the TV unasked.
NEXT_PLAYLIST = "next"  # playlist slot value of "switch to the next / other playlist" (any language)
ALL_TVS = "all"  # tvs slot value of "on all the TVs" / "on the loft TVs" (any language)


async def async_setup_intents(hass: HomeAssistant) -> None:
    """Register the integration's intents."""
    intent.async_register(hass, PlayChannelIntent())
    intent.async_register(hass, SetPlaylistIntent())
    intent.async_register(hass, WhatsOnIntent())
    intent.async_register(hass, FindProgramIntent())
    intent.async_register(hass, LastChannelIntent())
    intent.async_register(hass, TuneAtStartIntent())
    intent.async_register(hass, ListScheduledIntent())
    intent.async_register(hass, CancelScheduledIntent())
    intent.async_register(hass, RemindMeIntent())
    intent.async_register(hass, FollowTeamIntent())
    intent.async_register(hass, UnfollowTeamIntent())
    intent.async_register(hass, ListFollowsIntent())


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


def _ask_tvs(
    hass: HomeAssistant, voice: Voice, tvs: list[TV], area_name: str | None, device_id: str | None
) -> list[TV]:
    """The TVs whose guides answer a question. Like _pick_tv, but where that would ask which
    TV, all of them (the area's, else every TV), the ones that are on first: an answer
    doesn't change any TV."""
    try:
        return [_pick_tv(hass, voice, tvs, area_name, device_id)]
    except intent.IntentHandleError:
        found = tvs
        if area_name:
            found = _area_tvs(hass, voice, tvs, area_name)  # an unknown area still says so
        elif device_id and (device := dr.async_get(hass).async_get(device_id)) and device.area_id:
            found = [tv for tv in tvs if _player_area(hass, tv.player) == device.area_id] or tvs
        return sorted(found, key=lambda tv: tv.is_asleep)


def _playlists_of(tvs: list[TV]) -> list[PlaylistCoordinator]:
    """The TVs' loaded playlists, each once: the active ones first."""
    pools = [tv.active for tv in tvs] + [p for tv in tvs for p in tv.playlists]
    return [p for p in dict.fromkeys(pools) if p is not None and p.data is not None]


def _name_words(text: str, voice: Voice) -> list[str]:
    """'the Lounge TV' -> ['lounge']: lower case, no leading article, no "TV" words."""
    words = voice.strip_leading([w for w in re.split(r"[^\w']+", text.casefold()) if w])
    return [w for w in words if w not in voice.words("tv_words")]


def _tv_by_name(tvs: list[TV], spoken: str, voice: Voice) -> TV | None:
    """The one TV whose name has every spoken word ("lounge TV" -> Loft Lounge TV), else None
    (no TV, or several: "loft TV")."""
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
    """'ESPN on the lounge TV' -> ('ESPN', Loft Lounge TV), unless the whole request is a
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
        tries.append(" ".join(shorter))  # "harbor city hawks game" -> "harbor city hawks"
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
    ("the Harbor City Hawks game" -> ["Harbor", "City", "Hawks"])."""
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


def _said_game(query: str, voice: Voice) -> bool:
    """"the Hawks game", "Hawks match": a game is meant, not any show with that name."""
    words = voice.strip_leading(query.split())
    while len(words) > 1 and words[-1].casefold() in voice.words("event_words") | voice.words("game_words"):
        if words[-1].casefold() in voice.words("game_words"):
            return True
        words = words[:-1]
    return False


def _find_games(playlists: list, asked: str, listings: bool) -> tuple[PlaylistCoordinator | None, list]:
    """(playlist, games of the team or competition asked about, best first) from the first
    playlist that has one, a live (or unmarked) one in any playlist before a replay; with
    `listings`, else an event channel's listing of it."""
    found = [(p, p.find_programs(search_word(asked))) for p in playlists]
    for kind in (GAME, LISTING) if listings else (GAME,):
        games = [(p, hits) for p, all_hits in found if (hits := [h for h in all_hits if asked_game(asked, h[1]["title"]) == kind])]
        if games:
            return next((g for g in games if any(h[1].get("air") != AIR_REPLAY for h in g[1])), games[0])
    return None, []


def _find_named(playlists: list, asked: str) -> tuple[PlaylistCoordinator | None, list]:
    """(playlist, airings) of the show called exactly that ("Squid Game")."""
    for playlist in playlists:
        if hits := [h for h in playlist.find_programs(asked) if named_show(asked, h[1]["title"])]:
            return playlist, hits
    return None, []


def _when(voice: Voice, timestamp: float) -> tuple[str, str | None]:
    """(local time, day name or None when it's today) for a reply."""
    local = dt_util.as_local(dt_util.utc_from_timestamp(timestamp))
    time = local.strftime(voice.text("time_format")).lstrip("0")
    today = dt_util.as_local(dt_util.utcnow()).date()
    return time, None if local.date() == today else local.strftime(voice.text("day_format"))


GUIDE_SOON = 15 * 60  # a program starting within 15 minutes is tuned now


def _air(voice: Voice, speech: str, program: dict) -> str:
    """'... It's live' / '... It's a replay' for a game the guide marks (else unchanged)."""
    air = program.get("air")
    if air == AIR_LIVE:
        return voice.say("air_live", text=speech)
    if air == AIR_REPLAY:
        return voice.say("air_replay", text=speech)
    return speech


def _air_title(voice: Voice, title: str, program: dict) -> str:
    """'<title> live' / 'a replay of <title>' (else the title)."""
    air = program.get("air")
    if air == AIR_LIVE:
        return voice.say("title_live", title=title)
    if air == AIR_REPLAY:
        return voice.say("title_replay", title=title)
    return title


def _replay_now(voice: Voice, speech: str, hits: list, best: dict, now: float) -> str:
    """After a later live (or unmarked) airing, 'A replay is on <channel> now' when one is."""
    if best.get("air") == AIR_REPLAY or best["start"] <= now:
        return speech
    replay = next((h for h in hits if h[1].get("air") == AIR_REPLAY and h[1]["start"] <= now), None)
    if replay is None:
        return speech
    return f"{speech}. {voice.say('replay_on_now', channel=speakable(replay[0].name))}"



def _spoken_error(intent_obj: intent.Intent, err: intent.IntentHandleError) -> intent.IntentResponse:
    """Answer with the reason ("I couldn't find ESPN in <playlist name>") instead of Assist's generic
    "An unexpected error occurred"."""
    response = intent_obj.create_response()
    response.async_set_error(intent.IntentResponseErrorCode.FAILED_TO_HANDLE, str(err))
    return response


def _asked_playlists(
    tvs: list[TV], query: str, spoken: str | None, voice: Voice, active_only: bool = False
) -> tuple[str, list[PlaylistCoordinator]]:
    """(query without "on <playlist>", the loaded playlists to answer from): the one named,
    else the TVs' active ones, then their others (not with `active_only`)."""
    named = None
    for tv in tvs:
        if spoken:
            named = _tv_playlist(tv, spoken, voice)
        else:
            rest, named = _split_on_playlist(tv, query, voice)
            query = rest if named is not None else query
        if named is not None:
            break
    if spoken and named is None:
        raise intent.IntentHandleError(voice.say("no_such_playlist", tv=tvs[0].name, playlist=spoken))
    if named is not None:
        playlists = [named] if named.data is not None else []
    else:
        playlists = _playlists_of(tvs)
        if active_only:
            playlists = [p for p in playlists if any(p is tv.active for tv in tvs)]
    if not playlists:
        raise intent.IntentHandleError(voice.say("no_playlist_loaded", tv=tvs[0].name))
    return query, playlists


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
    a TV group's name or other name ("the loft TVs" when a group is called that), "all /
    every / both TVs" (all of them), "all the loft TVs" / "the loft TVs" (the TVs in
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
    """'ESPN on all the loft TVs' -> ('ESPN', [the loft TVs]), unless the whole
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
        # "put on the Hawks game when it starts" heard by a plain play sentence
        query, at_start = _split_when_starts(query, voice)

        data = _hub_data(hass, voice)
        query, tv, many = _voice_tvs(hass, voice, intent_obj, data, slots, query)
        if at_start:
            return await _async_tune_at_start(intent_obj, voice, data, tv, many, query)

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
                if _said_game(query, voice):
                    # A show called that ("Squid Game"), else the game; no game: the name search.
                    full = " ".join(voice.strip_leading(query.split()))
                    hits = _find_named([playlist], full)[1] or _find_games([playlist], show, True)[1]
                else:
                    hits = playlist.find_programs(show)
                now = dt_util.utcnow().timestamp()
                if hits and hits[0][1]["start"] <= now + GUIDE_SOON:
                    channel, program = hits[0]
                    speech = _air(voice, voice.say(
                        "guide_tuned", title=speakable(program["title"]), channel=speakable(channel.name)
                    ), program)
                elif (channel := _loop_channel(playlist, show)) is None and hits:
                    # Later today or another day, and no 24/7 channel: say when and where.
                    later, program = hits[0]
                    _remember(hass, intent_obj, later, program, playlist)
                    time, day = _when(voice, program["start"])
                    key = "guide_later_day" if day else "guide_later"
                    response.response_type = intent.IntentResponseType.QUERY_ANSWER
                    speech = _air(voice, voice.say(
                        key, title=speakable(program["title"]), time=time, day=day, channel=speakable(later.name),
                    ), program)
                    response.async_set_speech(_replay_now(voice, speech, hits, program, now))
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
            tv.set_active(playlist, by_user=True)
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
        # "what's on the lounge TV": a TV's name instead of a channel (a channel with exactly
        # that name wins unless "TV" was said).
        named_tv = _tv_by_name(tvs, query, voice) if query and not area_name else None
        if named_tv is not None and not _said_tv(query, voice) and _channel_named(named_tv, query, voice):
            named_tv = None
        # "what's on the TV" / no channel: the channel playing now.
        bare = " ".join(voice.strip_leading(query.split())).casefold()
        if named_tv is not None or not bare or bare in voice.words("now_words"):
            tv = named_tv or _pick_tv(hass, voice, tvs, area_name, intent_obj.device_id)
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
            # A channel was named: which TV doesn't matter, so never ask.
            asked = _ask_tvs(hass, voice, tvs, area_name, intent_obj.device_id)
            query, playlists = _asked_playlists(asked, query, spoken_playlist, voice, active_only=True)
            playlist, channel = next(
                ((p, ch) for p in playlists if (ch := _find(p, query, voice)) is not None), (playlists[0], None)
            )
            if channel is None:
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
        name, title = speakable(channel.name), _air_title(voice, speakable(current["title"]), current)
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
        "channel. Give the show or event (for example the Harbor City Hawks game), optionally "
        "the room the TV is in."
    )

    @property
    def slot_schema(self) -> dict:
        return {
            _schema.Required("program"): intent.non_empty_string,
            _schema.Optional("area"): cv.string,
            _schema.Optional("playlist"): cv.string,
            _schema.Optional("team"): cv.string,  # set by "when do the ... play"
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
        tvs = _ask_tvs(hass, voice, _hub_tvs(hass, voice), area_name, intent_obj.device_id)
        query, playlists = _asked_playlists(tvs, query, spoken_playlist, voice)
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

        # "the Hawks game" and "when do the Hawks play" mean a game: a show about the team
        # isn't the answer. A show called exactly that is ("Squid Game", "the Simpsons").
        said_game = _said_game(query, voice)
        game = said_game or bool(slots.get("team", {}).get("value"))
        if game:
            full = " ".join(voice.strip_leading(query.split()))
            found_in, hits = _find_named(with_guide, full)
            if hits:
                game = False
            else:
                found_in, hits = _find_games(with_guide, spoken, True)
        else:
            found_in, hits = next(((p, h) for p in with_guide if (h := p.find_programs(spoken))), (None, []))
        response = intent_obj.create_response()
        response.response_type = intent.IntentResponseType.QUERY_ANSWER
        if not hits:
            # Not in the guide, but maybe a 24/7 channel shows it ("Big Bang Theory").
            show = full if said_game else spoken
            loop = next((ch for p in playlists if (ch := _loop_channel(p, show)) is not None), None)
            if loop is not None:
                response.async_set_speech(voice.say("program_channel", channel=speakable(loop.name)))
            elif game:
                speech = voice.say("game_not_found", team=team_name(spoken))
                # "when do the Golden Globes play": no game, but say what there is.
                near = None if said_game else next((h[0] for p in with_guide if (h := p.find_programs(spoken))), None)
                if near is not None:
                    speech = voice.say(
                        "game_closest", text=speech, title=speakable(near[1]["title"]), channel=speakable(near[0].name)
                    )
                response.async_set_speech(speech)
            else:
                response.async_set_speech(voice.say("program_not_found", title=spoken))
            return response

        # A team or event channel's guide often just repeats its name ("US: HARBOR CITY HAWKS"):
        # prefer a real program title, else say the channel.
        def placeholder(hit) -> bool:
            return loose_name(hit[1]["title"]) == loose_name(hit[0].name)

        channel, program = next((h for h in hits if not placeholder(h)), hits[0])
        _remember(hass, intent_obj, channel, program, found_in)  # for "put it on when it starts"
        title, name = speakable(program["title"]), speakable(channel.name)
        now = dt_util.utcnow().timestamp()
        if placeholder((channel, program)):
            speech = voice.say("program_channel", channel=name)
        elif program["start"] <= now:
            if program.get("end"):
                speech = voice.say("program_on_now", title=title, channel=name, end=_when(voice, program["end"])[0])
            else:
                speech = voice.say("program_on_now_no_end", title=title, channel=name)
            speech = _air(voice, speech, program)
        else:
            time, day = _when(voice, program["start"])
            key = "guide_later_day" if day else "guide_later"
            speech = _replay_now(voice, _air(voice, voice.say(key, title=title, time=time, day=day, channel=name), program), hits, program, now)
        if game and all(h[1].get("air") == AIR_REPLAY for h in hits):
            speech = voice.say("game_no_live", team=team_name(spoken), text=speech)
        response.async_set_speech(speech)
        return response


# ------------------------------------------------------------------ tune at start by voice
def _voice_tvs(
    hass: HomeAssistant, voice: Voice, intent_obj: intent.Intent, data: IPTVData, slots: dict, query: str
) -> tuple[str, TV, list[TV] | None]:
    """(query without the TVs, lead TV, several TVs or None) from the slots and the request:
    "on all the loft TVs", "on every TV", "on <TV group>", "on the lounge TV", the area, the
    voice device's TV or area, the only TV."""
    area_name = slots.get("area", {}).get("value")
    tvs = list(data.tvs.values())
    many = _slot_tvs(hass, voice, tvs, data.groups, slots)
    if many is None and not area_name:
        query, many = _split_on_many(hass, voice, tvs, data.groups, query)
    named_tv = None
    if many is None and not area_name:
        # "watch ESPN on the lounge TV": a TV named in the request.
        query, named_tv = _split_on_tv(tvs, query, voice)
    if many is not None and len(many) == 1:
        named_tv, many = many[0], None
    tv = (many[0] if many else None) or named_tv or _pick_tv(hass, voice, tvs, area_name, intent_obj.device_id)
    return query, tv, many


def _split_when_starts(query: str, voice: Voice) -> tuple[str, bool]:
    """'the Hawks game when it starts' -> ('the Hawks game', True)."""
    folded = " ".join(query.casefold().split())
    for phrase in sorted(voice.words("start_words"), key=len, reverse=True):
        if folded == phrase:
            return "", True
        if folded.endswith(" " + phrase):
            return " ".join(query.split()[: -len(phrase.split())]), True
    return query, False


def _remember(hass: HomeAssistant, intent_obj: intent.Intent, channel: Channel, program: dict, playlist) -> None:
    """The program just answered about, for "put it on when it starts" from the same device."""
    if playlist is None:
        return
    hass.data.setdefault(IT_MEMORY, {})[intent_obj.device_id or ""] = (
        time.time(), channel.name, {k: program[k] for k in ("title", "start", "end") if k in program}, playlist.playlist_id,
    )


def _recall(hass: HomeAssistant, intent_obj: intent.Intent) -> tuple[str, dict, str] | None:
    found = hass.data.get(IT_MEMORY, {}).get(intent_obj.device_id or "")
    if found is None or time.time() - found[0] > IT_FOR or found[2].get("end", 0) <= time.time():
        return None
    return found[1], found[2], found[3]


def _future_program(
    intent_obj: intent.Intent, voice: Voice, tv: TV, query: str, what_key: str, on_now_key: str
) -> tuple[PlaylistCoordinator, Channel, dict]:
    """(playlist, channel, program) of the program's next airing in the TV's guides, or the
    program just asked about for "it". A program only on now is answered (on_now_key), and
    so is a game ("the Hawks game") the guide doesn't have, or has only as a replay."""
    hass = intent_obj.hass
    raw = query.split()
    if raw and raw[-1].casefold() in voice.words("tv_joiners"):
        raw = raw[:-1]  # "put the Hawks game on when it starts"
    words = _request_words(" ".join(raw), voice)
    full = voice.strip_leading(raw)  # "the tonight show" -> "tonight show" (event word kept)
    playlists = [p for p in [tv.active, *(p for p in tv.playlists if p is not tv.active)] if p is not None and p.data is not None]
    if not playlists:
        raise intent.IntentHandleError(voice.say("no_playlist_loaded", tv=tv.name))
    if not words or set(w.casefold() for w in words) <= voice.words("it_words"):
        # "put it on when it starts": the program just asked about
        if (known := _recall(hass, intent_obj)) is None:
            raise intent.IntentHandleError(voice.say(what_key))
        name, program, pid = known
        pool = next((p for p in playlists if p.playlist_id == pid), None) or playlists[0]
        if (channel := pool.channel_by_name(name)) is None:
            raise intent.IntentHandleError(voice.say("channel_not_found", channel=speakable(name), playlist=pool.title))
    else:
        with_guide = [p for p in playlists if p.guide is not None]
        if not with_guide:
            raise intent.IntentHandleError(voice.say("no_guide", playlist=playlists[0].title))
        now = dt_util.utcnow().timestamp()
        real = lambda h: loose_name(h[1]["title"]) != loose_name(h[0].name)  # not a team channel's placeholder
        pool = hit = on_now = None
        replay = lambda h: h[1].get("air") == AIR_REPLAY
        asked = " ".join(words)
        game = _said_game(" ".join(raw), voice) and not _find_named(with_guide, " ".join(full))[1]
        if game:
            games = [(p, _find_games([p], asked, False)[1]) for p in with_guide]
            # every playlist's live (or unmarked) airings before any replay
            searches = [(p, [h for h in hits if replay(h) is again]) for again in (False, True) for p, hits in games]
        elif _said_game(" ".join(raw), voice):  # a show called that ("Squid Game")
            searches = [(p, _find_named([p], " ".join(full))[1]) for p in with_guide]
        else:
            # every word said first ("tonight show"), then without a trailing event word ("tonight")
            texts = dict.fromkeys(t for t in (" ".join(full), asked) if t)
            searches = ((p, p.find_programs(text)) for text in texts for p in with_guide)
        for p, hits in searches:
            later = [h for h in hits if h[1]["start"] > now]
            if later:
                pool, hit = p, next((h for h in later if real(h)), later[0])
                break
            on_now = on_now or next((h for h in hits if real(h)), hits[0] if hits else None)
        if game and hit is not None and replay(hit):
            if on_now is not None and not replay(on_now):
                hit = None  # the game itself is on now
            else:
                # Not what was meant, but there: "remind me to watch it" still sets it.
                _remember(hass, intent_obj, hit[0], hit[1], pool)
                clock, day = _when(voice, hit[1]["start"])
                raise intent.IntentHandleError(voice.say(
                    "game_only_replay", team=team_name(asked), title=speakable(hit[1]["title"]), channel=speakable(hit[0].name),
                    when=voice.say("when_day", day=day, time=clock) if day else voice.say("when_today", time=clock),
                    say_it=voice.text("say_remind_it" if what_key == "remind_what" else "say_put_it_on"),
                ))
        if hit is None:
            if on_now is not None:
                raise intent.IntentHandleError(
                    voice.say(on_now_key, title=speakable(on_now[1]["title"]), channel=speakable(on_now[0].name))
                )
            if game:
                raise intent.IntentHandleError(voice.say("game_not_found", team=team_name(asked)))
            raise intent.IntentHandleError(voice.say("program_not_found", title=" ".join(full or words)))
        channel, program = hit
    if program["start"] <= dt_util.utcnow().timestamp():  # "it" = a program that's on
        raise intent.IntentHandleError(voice.say(on_now_key, title=speakable(program["title"]), channel=speakable(channel.name)))
    return pool, channel, program


async def _async_tune_at_start(
    intent_obj: intent.Intent, voice: Voice, data: IPTVData, tv: TV, many: list[TV] | None, query: str
) -> intent.IntentResponse:
    """Find the program's next airing in the guide and set a tune at start for the TV (or
    TVs). Never tunes now: a program only on now gets an answer."""
    hass = intent_obj.hass
    pool, channel, program = _future_program(intent_obj, voice, tv, query, "tune_at_start_what", "tune_at_start_on_now")
    title, name = speakable(program["title"]), speakable(channel.name)
    response = intent_obj.create_response()
    now = dt_util.utcnow().timestamp()
    if channel_blocked(tv, data.limits, channel, SOURCE_VOICE, intent_obj.context):
        raise intent.IntentHandleError(voice.say("tune_at_start_blocked", channel=name, tv=tv.name))
    scheduler = get_scheduler(hass)
    if scheduler is None:
        raise intent.IntentHandleError(voice.say("tune_at_start_refused", reason="IPTV Manager is still starting"))
    targets = many or [tv]
    target = join_names([t.name for t in targets], voice.text("and_word"))
    new = {
        "player": tv.player,
        "tv_group": None,
        "players": [t.player for t in targets],
        "target_name": target,
        "playlist_id": pool.playlist_id,
        "channel": channel.name,
        "number": channel.number,
        "title": " ".join(str(program["title"]).split()) or channel.name,
        "start": program["start"],
        "end": program["end"],
        "user_id": intent_obj.context.user_id if intent_obj.context else None,
        "kind": KIND_TUNE,
        "source": SOURCE_VOICE,
    }
    clock, day = _when(voice, program["start"])
    if (other := clash(scheduler.entries, new)) is not None:
        if other["channel"] == new["channel"]:
            raise intent.IntentHandleError(voice.say("tune_at_start_already", tv=target, title=title))
        raise intent.IntentHandleError(
            voice.say("tune_at_start_clash", tv=other.get("target_name") or target, title=speakable(other["title"]), time=clock)
        )
    if (why := check_new(scheduler.entries, new, now)) is not None:
        raise intent.IntentHandleError(voice.say("tune_at_start_refused", reason=why))
    scheduler.add(new)
    key = "tune_at_start_set_day" if day else "tune_at_start_set"
    response.async_set_speech(_air(voice, voice.say(key, tv=target, channel=name, title=title, time=clock, day=day), program))
    return response


class TuneAtStartIntent(intent.IntentHandler):
    """Put a program on when it starts (a tune at start, like the guide's)."""

    intent_type = INTENT_TUNE_AT_START
    description = (
        "Sets a TV controlled by IPTV Manager to change to a show or sports event when it "
        "starts, by finding it in the IPTV program guide (within the next day). If it's on "
        "already, puts it on now. Give the show or event (for example the Harbor City Hawks "
        "game), optionally the room or TV. 'it' means the program the user just asked about."
    )

    @property
    def slot_schema(self) -> dict:
        return {
            _schema.Required("program"): intent.non_empty_string,
            _schema.Optional("area"): cv.string,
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
        query, _ = _split_when_starts(str(slots["program"]["value"]).strip(), voice)
        data = _hub_data(hass, voice)
        query, tv, many = _voice_tvs(hass, voice, intent_obj, data, slots, query)
        return await _async_tune_at_start(intent_obj, voice, data, tv, many, query)



# ------------------------------------------------------------------ remind me by voice
def _remind_tv(
    hass: HomeAssistant, voice: Voice, intent_obj: intent.Intent, data: IPTVData, slots: dict, query: str
) -> tuple[str, TV]:
    """(query without the TV, the TV whose Play button the reminder gets). Asked from a
    phone with several TVs and none named: the only TV that's on, else the first one, rather
    than asking which (the reminder is for the person; the TV only matters for Play)."""
    named = any(slots.get(k, {}).get("value") for k in ("area", "tvs", "tv_group"))
    try:
        query, tv, _many = _voice_tvs(hass, voice, intent_obj, data, slots, query)
        return query, tv
    except intent.IntentHandleError:
        if named:
            raise
    tvs = list(data.tvs.values())
    awake = [tv for tv in tvs if not tv.is_asleep]
    return query, (awake[0] if len(awake) == 1 else tvs[0])


async def _async_remind_me(
    intent_obj: intent.Intent, voice: Voice, data: IPTVData, tv: TV, query: str, before: int | None
) -> intent.IntentResponse:
    """Find the program's next airing and set a reminder for the person asking (their phones,
    else a Home Assistant notification), `before` minutes ahead (default REMIND_BEFORE).
    Needs a signed-in user: a voice speaker can't say whose phone."""
    user_id = intent_obj.context.user_id if intent_obj.context else None
    if user_id is None:
        raise intent.IntentHandleError(voice.say("remind_no_user"))
    pool, channel, program = _future_program(intent_obj, voice, tv, query, "remind_what", "remind_on_now")
    title, name = speakable(program["title"]), speakable(channel.name)
    if channel_blocked(tv, data.limits, channel, SOURCE_VOICE, intent_obj.context):
        raise intent.IntentHandleError(voice.say("tune_at_start_blocked", channel=name, tv=tv.name))
    if (scheduler := get_scheduler(intent_obj.hass)) is None:
        raise intent.IntentHandleError(voice.say("tune_at_start_refused", reason="IPTV Manager is still starting"))
    minutes = REMIND_BEFORE if before is None else max(0, min(REMIND_BEFORE_MAX, int(before)))
    new = {
        "player": tv.player,
        "tv_group": None,
        "players": [tv.player],
        "target_name": tv.name,
        "playlist_id": pool.playlist_id,
        "channel": channel.name,
        "number": channel.number,
        "title": " ".join(str(program["title"]).split()) or channel.name,
        "start": program["start"],
        "end": program["end"],
        "user_id": user_id,
        "kind": KIND_REMIND,
        "before": minutes,
        "source": SOURCE_VOICE,
    }
    if (why := check_new(scheduler.entries, new, dt_util.utcnow().timestamp())) is not None:
        raise intent.IntentHandleError(voice.say("tune_at_start_refused", reason=why))
    scheduler.add(new)
    clock, day = _when(voice, program["start"])
    when = voice.say("when_day", day=day, time=clock) if day else voice.say("when_today", time=clock)
    where = voice.text("remind_where_phone" if scheduler.phones_of(user_id) else "remind_where_ha")
    key = "remind_set_at_start" if minutes == 0 else "remind_set_one" if minutes == 1 else "remind_set"
    response = intent_obj.create_response()
    response.async_set_speech(_air(voice, voice.say(key, where=where, minutes=minutes, title=title, channel=name, when=when), program))
    return response


class RemindMeIntent(intent.IntentHandler):
    """Remind me before a program starts (a reminder, like the guide's Remind me)."""

    intent_type = INTENT_REMIND_ME
    description = (
        "Reminds the user before a show or sports event in the IPTV program guide starts "
        "(within the next day): a notification on their phone with a button to play it on the "
        "TV. Give the show or event, optionally minutes before (default 5) and the TV. 'it' "
        "means the program the user just asked about. Needs a signed-in user."
    )

    @property
    def slot_schema(self) -> dict:
        return {
            _schema.Required("program"): intent.non_empty_string,
            _schema.Optional("minutes"): cv.string,  # a number range: "10" or "10.0"
            _schema.Optional("area"): cv.string,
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
        query, _ = _split_when_starts(str(slots["program"]["value"]).strip(), voice)
        data = _hub_data(hass, voice)
        query, tv = _remind_tv(hass, voice, intent_obj, data, slots, query)
        spoken = str(slots.get("minutes", {}).get("value") or "").strip()
        before = int(float(spoken)) if re.fullmatch(r"\d+(\.0+)?", spoken) else None
        return await _async_remind_me(intent_obj, voice, data, tv, query, before)

# ------------------------------------------------------------------ what's set, and cancelling it
def _scope_tvs(
    hass: HomeAssistant, voice: Voice, data: IPTVData, slots: dict, query: str
) -> tuple[str, list[TV] | None]:
    """(query without the TVs, the TVs named) for listing or cancelling: the area's TVs, a
    TV group, "all the loft TVs", "the lounge TV". None = every TV (nothing named: what's set
    is the household's, wherever it was asked)."""
    tvs = list(data.tvs.values())
    if (many := _slot_tvs(hass, voice, tvs, data.groups, slots)) is not None:
        return query, many
    if area_name := slots.get("area", {}).get("value"):
        return query, _area_tvs(hass, voice, tvs, area_name)
    if query:
        query, many = _split_on_many(hass, voice, tvs, data.groups, query)
        if many:
            return query, many
        query, tv = _split_on_tv(tvs, query, voice)
        if tv is not None:
            return query, [tv]
    return query, None


def _visible_scheduled(entries: list[dict], players: set[str] | None, user_id: str | None, kind: str | None) -> list[dict]:
    """What voice can see, soonest first: tunes at start on these TVs (None = any), and the
    asker's own reminders (a voice satellite has no user, so it sees no reminders)."""
    found = []
    for e in entries:
        k = e.get("kind") if e.get("kind") == "remind" else "tune"
        if kind and k != kind:
            continue
        if players is not None and not players & set(e.get("players") or [e["player"]]):
            continue
        if k == "remind" and (user_id is None or e.get("user_id") != user_id):
            continue
        found.append(e)
    return sorted(found, key=lambda e: (e["start"], e.get("kind") == "remind"))


def _scheduled_item(voice: Voice, entry: dict, tv_names: dict[str, str]) -> str:
    """'the Hawks game at 7:00 PM on Living Room TV' / 'a reminder for ... Thursday at 8:00 PM'."""
    clock, day = _when(voice, entry["start"])
    when = voice.say("when_day", day=day, time=clock) if day else voice.say("when_today", time=clock)
    title = speakable(entry["title"])
    if entry.get("kind") == "remind":
        return voice.say("scheduled_remind", title=title, when=when)
    tv = entry.get("target_name") or tv_names.get(entry["player"]) or entry["player"]
    return voice.say("scheduled_tune", title=title, when=when, tv=tv)


def _scheduled_items(voice: Voice, entries: list[dict], tv_names: dict[str, str]) -> str:
    """The entries read out: at most `scheduled_spoken`, then 'and N more'."""
    most = int(voice.text("scheduled_spoken"))
    items = [_scheduled_item(voice, e, tv_names) for e in entries[:most]]
    if len(entries) > most:
        return ", ".join(items) + ", " + voice.say("and_more", more=len(entries) - most)
    return join_names(items, voice.text("and_word"))


def _match_scheduled(entries: list[dict], text: str, voice: Voice) -> list[dict]:
    """Entries whose title (or channel) has every word said: all of them first ("tonight
    show"), then without a trailing event word ("the Hawks game" -> "Hawks")."""
    raw = text.split()
    tries = [title_words(" ".join(voice.strip_leading(raw))), title_words(" ".join(_request_words(text, voice)))]
    for words in tries:
        if not words:
            continue
        hits = [e for e in entries if title_matches(words, e["title"]) or title_matches(words, e["channel"])]
        if hits:
            return hits
    return []


def _one_program(entries: list[dict]) -> bool:
    """Every entry is the same program (one title at one time, perhaps on several TVs)."""
    return len({(e["start"], loose_name(e["title"])) for e in entries}) == 1


class ListScheduledIntent(intent.IntentHandler):
    """What's set to come on when it starts (and the asker's reminders)."""

    intent_type = INTENT_LIST_SCHEDULED
    description = (
        "Lists the shows and events IPTV Manager is set to put on when they start (tune at "
        "start), soonest first, and the user's own reminders. Optionally for one room or TV."
    )

    @property
    def slot_schema(self) -> dict:
        return {
            _schema.Optional("area"): cv.string,
            _schema.Optional("tvs"): cv.string,
            _schema.Optional("tv_group"): cv.string,
            _schema.Optional("kind"): cv.string,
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
        data = _hub_data(hass, voice)
        _, tvs = _scope_tvs(hass, voice, data, slots, "")
        scheduler = get_scheduler(hass)
        user_id = intent_obj.context.user_id if intent_obj.context else None
        kind = slots.get("kind", {}).get("value") or None
        players = {tv.player for tv in tvs} if tvs is not None else None
        entries = _visible_scheduled(scheduler.entries if scheduler else [], players, user_id, kind)
        response = intent_obj.create_response()
        response.async_set_speech(_scheduled_speech(voice, entries, tvs, data, kind))
        return response


def _scheduled_speech(voice: Voice, entries: list[dict], tvs: list[TV] | None, data: IPTVData, kind: str | None = None) -> str:
    if not entries:
        if kind == KIND_REMIND:
            return voice.say("reminders_none")
        if tvs:
            return voice.say("scheduled_none_tv", tv=join_names([t.name for t in tvs], voice.text("and_word")))
        return voice.say("scheduled_none")
    items = _scheduled_items(voice, entries, {p: t.name for p, t in data.tvs.items()})
    if len(entries) == 1:
        return voice.say("scheduled_one", items=items)
    return voice.say("scheduled_many", count=len(entries), items=items)


async def _async_cancel_scheduled(
    intent_obj: intent.Intent, voice: Voice, data: IPTVData, scheduler, tvs: list[TV] | None,
    query: str, kind: str | None, every: bool,
) -> str:
    """Cancel what the request names and say what went. Nothing named ("cancel it", "cancel
    the tune at start"): the program just asked about, else the only one set. Several
    different programs match: ask which (nothing cancelled). "all": every one in scope."""
    hass = intent_obj.hass
    user_id = intent_obj.context.user_id if intent_obj.context else None
    players = {tv.player for tv in tvs} if tvs is not None else None
    scope = _visible_scheduled(scheduler.entries, players, user_id, kind)
    tv_names = {p: t.name for p, t in data.tvs.items()}
    if not scope:
        if kind == KIND_REMIND:
            raise intent.IntentHandleError(voice.say("reminders_none"))
        if tvs:
            raise intent.IntentHandleError(
                voice.say("scheduled_none_tv", tv=join_names([t.name for t in tvs], voice.text("and_word")))
            )
        raise intent.IntentHandleError(voice.say("scheduled_none"))
    raw = query.split()
    if raw and raw[-1].casefold() in voice.words("tv_joiners"):
        raw = raw[:-1]  # "don't put the Hawks game on when it starts"
    query = " ".join(raw)
    words = voice.strip_leading(raw)
    if every:
        # "cancel all tunes at start", or all of one program's ("cancel all the Hawks games")
        chosen = scope if not words or {w.casefold() for w in words} <= voice.words("it_words") else _match_scheduled(scope, query, voice)
        if not chosen:
            raise intent.IntentHandleError(
                voice.say("cancel_no_match", title=" ".join(words), items=_scheduled_items(voice, scope, tv_names))
            )
    elif not words or {w.casefold() for w in words} <= voice.words("it_words"):
        known = _recall(hass, intent_obj)
        chosen = [e for e in scope if known and e["channel"] == known[0] and e["start"] == known[1].get("start")]
        if not chosen:
            if not _one_program(scope):
                raise intent.IntentHandleError(voice.say("cancel_which", items=_scheduled_items(voice, scope, tv_names)))
            chosen = scope
    else:
        chosen = _match_scheduled(scope, query, voice)
        if not chosen:
            raise intent.IntentHandleError(
                voice.say("cancel_no_match", title=" ".join(words), items=_scheduled_items(voice, scope, tv_names))
            )
        if not _one_program(chosen):
            raise intent.IntentHandleError(voice.say("cancel_which", items=_scheduled_items(voice, chosen, tv_names)))
    # Whoever set it, or an admin (as in the guide); a voice satellite (no user) speaks for
    # the household, as when it sets one.
    admin = True
    if user_id is not None:
        user = await hass.auth.async_get_user(user_id)
        admin = user is not None and user.is_admin
    allowed = [e for e in chosen if admin or e.get("user_id") == user_id]
    if not allowed:
        raise intent.IntentHandleError(voice.say("cancel_not_yours", title=speakable(chosen[0]["title"])))
    for e in allowed:
        scheduler.remove(e["id"])
    return voice.say("cancelled", items=_scheduled_items(voice, allowed, tv_names))


class CancelScheduledIntent(intent.IntentHandler):
    """Cancel a tune at start (or the asker's reminder) by voice."""

    intent_type = INTENT_CANCEL_SCHEDULED
    description = (
        "Cancels a tune at start set in IPTV Manager (a show or event set to come on when it "
        "starts), or the user's own reminder. Give the show, event or channel; 'it' means "
        "the program just asked about; all = every one (optionally in a room or on a TV)."
    )

    @property
    def slot_schema(self) -> dict:
        return {
            _schema.Optional("program"): cv.string,
            _schema.Optional("area"): cv.string,
            _schema.Optional("tvs"): cv.string,
            _schema.Optional("tv_group"): cv.string,
            _schema.Optional("kind"): cv.string,
            _schema.Optional("all"): cv.string,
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
        query, _ = _split_when_starts(str(slots.get("program", {}).get("value") or "").strip(), voice)
        data = _hub_data(hass, voice)
        query, tvs = _scope_tvs(hass, voice, data, slots, query)
        if (scheduler := get_scheduler(hass)) is None:
            raise intent.IntentHandleError(voice.say("scheduled_none"))
        kind = slots.get("kind", {}).get("value") or None
        every = bool(slots.get("all", {}).get("value"))
        speech = await _async_cancel_scheduled(intent_obj, voice, data, scheduler, tvs, query, kind, every)
        response = intent_obj.create_response()
        response.async_set_speech(speech)
        return response


# ------------------------------------------------------------------ following a team
def _visible_follows(follows: list[dict], user_id: str | None, kind: str | None = None) -> list[dict]:
    """The follows a person hears about: every tune follow (the household's TVs) and their
    own reminder follows."""
    return [
        f for f in follows
        if (kind is None or f["kind"] == kind)
        and (f["kind"] == KIND_TUNE or (user_id is not None and f.get("user_id") == user_id))
    ]


def _follow_items(voice: Voice, follows: list[dict]) -> list[str]:
    """The asker's reminder follows together ("Hawks and Kings, with reminders for you"),
    then each TV follow ("Bears on Living Room TV")."""
    items = []
    if teams := [f["team"] for f in follows if f["kind"] == KIND_REMIND]:
        items.append(voice.say("follow_item_remind", team=join_names(teams, voice.text("and_word"))))
    items += [
        voice.say("follow_item_tune", team=f["team"], tv=f.get("target_name") or "the TV")
        for f in follows if f["kind"] != KIND_REMIND
    ]
    return items


async def _async_follow(
    intent_obj: intent.Intent, voice: Voice, data: IPTVData, slots: dict, team_said: str, kind: str, before: int | None
) -> str:
    """Follow a team: every live game of theirs in the guide becomes a reminder for the
    person asking (kind remind) or a tune at start on the TV (kind tune). Says the next one."""
    hass = intent_obj.hass
    team = team_name(team_said)
    if not search_word(team):
        raise intent.IntentHandleError(voice.say("follow_what"))
    user_id = intent_obj.context.user_id if intent_obj.context else None
    if kind == KIND_REMIND:
        if user_id is None:
            raise intent.IntentHandleError(voice.say("follow_no_user"))
        _, tv = _remind_tv(hass, voice, intent_obj, data, slots, "")
        targets = [tv]
    else:
        _, tv, many = _voice_tvs(hass, voice, intent_obj, data, slots, "")
        targets = many or [tv]
    if (scheduler := get_scheduler(hass)) is None:
        raise intent.IntentHandleError(voice.say("tune_at_start_refused", reason="IPTV Manager is still starting"))
    target = join_names([t.name for t in targets], voice.text("and_word"))
    new = {
        "team": team,
        "kind": kind,
        "player": tv.player,
        "players": [t.player for t in targets],
        "tv_group": None,
        "target_name": target,
        "user_id": user_id,
        "live_only": True,
        "source": SOURCE_VOICE,
    }
    minutes = 0
    if kind == KIND_REMIND:
        minutes = REMIND_BEFORE if before is None else max(0, min(REMIND_BEFORE_MAX, int(before)))
        new["before"] = minutes
    if (same := next((f for f in scheduler.follows if same_follow(f, new)), None)) is not None:
        raise intent.IntentHandleError(voice.say("follow_already", team=same["team"]))
    if len(scheduler.follows) >= FOLLOW_MAX:
        raise intent.IntentHandleError(voice.say("follow_full", max=FOLLOW_MAX))
    follow = scheduler.add_follow(new)
    await scheduler.async_scan([follow["id"]])
    if kind == KIND_REMIND:
        where = voice.text("remind_where_phone" if scheduler.phones_of(user_id) else "remind_where_ha")
        key = "follow_remind_at_start" if minutes == 0 else "follow_remind_one" if minutes == 1 else "follow_remind"
        speech = voice.say(key, where=where, minutes=minutes, team=follow["team"])
    else:
        speech = voice.say("follow_tune", team=follow["team"], tv=target)
    nxt = scheduler.next_of(follow["id"])
    if nxt is None:
        return speech + ". " + voice.say("follow_none_yet", team=follow["team"])
    clock, day = _when(voice, nxt["start"])
    when = voice.say("when_day", day=day, time=clock) if day else voice.say("when_today", time=clock)
    return speech + ". " + voice.say("follow_next", title=speakable(nxt["title"]), when=when, channel=speakable(nxt["channel"]))


async def _async_unfollow(intent_obj: intent.Intent, voice: Voice, scheduler, team_said: str, kind: str | None) -> str:
    """Stop following the team said (the asker's own reminders, or a TV's tunes); its
    waiting tunes and reminders go too."""
    hass = intent_obj.hass
    user_id = intent_obj.context.user_id if intent_obj.context else None
    team = team_name(team_said)
    if not search_word(team):
        raise intent.IntentHandleError(voice.say("follow_what"))
    chosen = find_follows(_visible_follows(scheduler.follows, user_id, kind), team)
    if not chosen:
        raise intent.IntentHandleError(voice.say("unfollow_none", team=team))
    admin = True  # a voice satellite (no user) speaks for the household
    if user_id is not None:
        user = await hass.auth.async_get_user(user_id)
        admin = user is not None and user.is_admin
    allowed = [f for f in chosen if admin or f.get("user_id") == user_id]
    if not allowed:
        raise intent.IntentHandleError(voice.say("unfollow_not_yours", team=chosen[0]["team"]))
    cancelled = sum(scheduler.remove_follow(f["id"]) or 0 for f in allowed)
    names = join_names(list(dict.fromkeys(f["team"] for f in allowed)), voice.text("and_word"))
    if cancelled:
        return voice.say("unfollowed_cancelled", team=names, count=cancelled)
    return voice.say("unfollowed", team=names)


def _follows_speech(voice: Voice, follows: list[dict]) -> str:
    if not follows:
        return voice.say("follows_none")
    items = join_names(_follow_items(voice, follows), voice.text("and_word"))
    return voice.say("follows_list", items=items)


class _TeamIntent(intent.IntentHandler):
    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        try:
            return await self._async_handle(intent_obj)
        except intent.IntentHandleError as err:
            return _spoken_error(intent_obj, err)

    async def _async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        raise NotImplementedError


class FollowTeamIntent(_TeamIntent):
    """Follow a team: remind me / put it on whenever they play live."""

    intent_type = INTENT_FOLLOW_TEAM
    description = (
        "Follows a sports team in the IPTV program guide: from now on, every live game of "
        "theirs gets a reminder for the user (kind remind, optionally minutes before) or is "
        "put on the TV when it starts (kind tune, optionally a room or TV). Replays are skipped."
    )

    @property
    def slot_schema(self) -> dict:
        return {
            _schema.Required("team"): intent.non_empty_string,
            _schema.Optional("kind"): cv.string,
            _schema.Optional("minutes"): cv.string,
            _schema.Optional("area"): cv.string,
            _schema.Optional("tvs"): cv.string,
            _schema.Optional("tv_group"): cv.string,
        }

    async def _async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        hass = intent_obj.hass
        voice = Voice(intent_obj.language)
        slots = self.async_validate_slots(intent_obj.slots)
        data = _hub_data(hass, voice)
        kind = KIND_TUNE if slots.get("kind", {}).get("value") == KIND_TUNE else KIND_REMIND
        spoken = str(slots.get("minutes", {}).get("value") or "").strip()
        before = int(float(spoken)) if re.fullmatch(r"\d+(\.0+)?", spoken) else None
        speech = await _async_follow(intent_obj, voice, data, slots, str(slots["team"]["value"]).strip(), kind, before)
        response = intent_obj.create_response()
        response.async_set_speech(speech)
        return response


class UnfollowTeamIntent(_TeamIntent):
    """Stop following a team."""

    intent_type = INTENT_UNFOLLOW_TEAM
    description = (
        "Stops following a sports team in IPTV Manager: no more reminders or tunes at start "
        "for its games (the waiting ones are cancelled)."
    )

    @property
    def slot_schema(self) -> dict:
        return {_schema.Required("team"): intent.non_empty_string, _schema.Optional("kind"): cv.string}

    async def _async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        hass = intent_obj.hass
        voice = Voice(intent_obj.language)
        slots = self.async_validate_slots(intent_obj.slots)
        _hub_data(hass, voice)
        if (scheduler := get_scheduler(hass)) is None:
            raise intent.IntentHandleError(voice.say("follows_none"))
        kind = slots.get("kind", {}).get("value") or None
        speech = await _async_unfollow(intent_obj, voice, scheduler, str(slots["team"]["value"]).strip(), kind)
        response = intent_obj.create_response()
        response.async_set_speech(speech)
        return response


class ListFollowsIntent(_TeamIntent):
    """Which teams are followed."""

    intent_type = INTENT_LIST_FOLLOWS
    description = "Lists the sports teams IPTV Manager follows (reminders for the user, or tunes at start on a TV)."

    @property
    def slot_schema(self) -> dict:
        return {}

    async def _async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        voice = Voice(intent_obj.language)
        scheduler = get_scheduler(intent_obj.hass)
        user_id = intent_obj.context.user_id if intent_obj.context else None
        follows = _visible_follows(scheduler.follows if scheduler else [], user_id)
        response = intent_obj.create_response()
        response.async_set_speech(_follows_speech(voice, follows))
        return response
