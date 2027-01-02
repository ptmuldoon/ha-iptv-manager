"""Words and spoken replies of the voice intents, per language. No Home Assistant imports.

To add a language, add an entry to VOICE under its language code ("es", "de", "fr"...)
with any of the keys below, and add the matching sentences file
(custom_sentences/<language>/iptv_manager.yaml in the repository's examples folder).
Anything a language leaves out falls back to English, so a partial entry still works.

Word lists are compared in lower case. Replies are str.format templates; keep the
{placeholders} as they are.
"""

from __future__ import annotations

import re
from typing import Any
import unicodedata

VOICE: dict[str, dict[str, Any]] = {
    "en": {
        # Words dropped from the start of a spoken channel or playlist name ("the golf channel").
        "leading_words": ["the"],
        # Words dropped from the end of a spoken channel name ("golf channel" -> "golf").
        "channel_words": ["channel"],
        # Words dropped from the end of a spoken playlist name ("the <playlist name> playlist").
        "playlist_words": ["playlist", "list", "provider"],
        # Playlist "names" that mean the TV's next playlist ("switch to the other playlist").
        "next_words": ["next", "other", "another"],
        # Words between a channel and a playlist name ("ESPN on <playlist name>", "205 from <playlist name>").
        "from_words": ["on", "from"],
        # Words dropped from the end of a request for a show or event ("the Hawks game").
        "game_words": ["game", "games", "match", "matches"],
        "event_words": ["game", "match", "fight", "race", "event", "show", "live"],
        # Spoken forms of "24/7" before a show ("put on twenty four seven Seinfeld"): only that
        # show's 24/7 channel. Digit forms (24/7, 24-7, 24 7, 247) are understood in any language.
        "loop_words": ["twenty four seven", "twenty-four seven", "24 seven"],
        # "Channel" names that mean the channel watched before this one ("go to the last channel").
        "last_words": ["last channel", "previous channel", "last", "last one", "recall"],
        # "Channel" names that mean the channel playing now ("what's on the TV").
        "now_words": ["tv", "television", "now", "this", "here"],
        # Words left out when a TV is named ("the lounge TV" -> "lounge" matches "Loft Lounge TV").
        "tv_words": ["tv", "television", "tele"],
        # Words before a TV's name at the end of a request ("ESPN on the lounge TV").
        "tv_joiners": ["on", "in"],
        # Several TVs at once: "ESPN on all the loft TVs", "on every TV", "on both TVs".
        "all_words": ["all", "every", "both", "each"],
        # Words between those and the TVs ("all of the TVs").
        "all_fillers": ["of", "the"],
        # Plural TV words: "the loft TVs" means every TV in the loft.
        "many_tv_words": ["tvs", "televisions", "teles", "tellies"],
        # Endings that ask for a tune at start ("put the Hawks game on when it starts").
        # Must cover every ending the sentences allow: a missed one would tune at once.
        "start_words": [f"{a} it {b}" for a in ("when", "once", "as soon as") for b in ("starts", "begins", "comes on")]
        + ["when it's on", "when it is on", "at the start"],
        # A program meant as "the one I just asked about" ("put it on when it starts").
        "it_words": ["it", "that", "this", "that one", "this one", "the show", "show", "the game", "game"],
        # Where a reminder goes, in "I'll remind you {where} ...".
        "remind_where_phone": "on your phone",
        "say_remind_it": "say remind me to watch it",
        "say_put_it_on": "say put it on when it starts",
        "remind_where_ha": "in Home Assistant",
        # Items read out before "and N more" when listing what's set to come on.
        "scheduled_spoken": 4,
        # Joins the last two names in a list ("Lounge TV and Projector TV").
        "and_word": "and",
        # strftime format for times in replies ("8:30 PM").
        "time_format": "%-I:%M %p",
        # strftime format for a day other than today ("Tuesday").
        "day_format": "%A",
        "replies": {
            "tuned": "Switching {tv} to {channel}",
            "went_back": "Switching {tv} back to {channel}",
            "tuned_some": "Switching {tvs} to {channel}. {failed} didn't change: {error}",
            "went_back_some": "Switching {tvs} back to {channel}. {failed} didn't change: {error}",
            "none_tuned": "None of the TVs changed: {error}",
            "no_tv_named": "There's no TV or TV group called {tv}",
            "no_last_channel": "{tv} has no earlier channel to go back to",
            "playlist_now": "{tv} is now using {playlist}",
            "playlist_already": "{tv} is already using {playlist}",
            "no_tvs": "IPTV Manager has no TVs set up",
            "no_area": "There's no area called {area}",
            "no_tv_in_area": "There's no IPTV TV in the {area}",
            "which_tv": "Which TV? Say the room or the TV, for example on the living room TV. TVs: {tvs}",
            "which_tv_in_area": "Which TV in the {area}? {tvs}",
            "no_playlist_loaded": "{tv} has no playlist loaded",
            "no_such_playlist": "{tv} has no playlist called {playlist}",
            "no_such_playlist_list": "{tv} has no playlist called {playlist}. Playlists: {playlists}",
            "one_playlist": "{tv} only has one playlist",
            "channel_not_found": "I couldn't find {channel} in {playlist}",
            "tune_failed": "Couldn't change {tv}: {error}",
            "guide_tuned": "Putting on {title} on {channel}",
            "guide_later": "{title} starts at {time} on {channel}",
            "guide_later_day": "{title} starts {day} at {time} on {channel}",
            "program_on_now": "{title} is on {channel} now, until {end}",
            "program_on_now_no_end": "{title} is on {channel} now",
            "program_channel": "The guide has no program for it, but there's a channel: {channel}",
            "loop_channel": "That's on {channel}",
            # Live and replays of games (from the guide's live marks).
            "air_live": "{text}. It's live",
            "air_replay": "{text}. It's a replay",
            "title_live": "{title} live",
            "title_replay": "a replay of {title}",
            "replay_on_now": "A replay is on {channel} now",
            "program_not_found": "I couldn't find {title} in the program guide for the next day",
            "game_not_found": "I couldn't find a {team} game in the program guide for the next day",
            "game_closest": "{text}. The closest is {title} on {channel}",
            "game_no_live": "There's no live {team} game in the program guide for the next day. {text}",
            "game_only_replay": "There's no live {team} game in the program guide for the next day, only a replay: {title} on {channel}, {when}. For that one, {say_it}",
            "no_guide": "{playlist} has no program guide to search",
            "whats_on": "{channel} is showing {title} until {end}, then {next}",
            "whats_on_no_next": "{channel} is showing {title} until {end}",
            "whats_on_no_end": "{channel} is showing {title}",
            "no_program_info": "There's no program info for {channel}",
            "nothing_playing": "I don't know what {tv} is playing. Ask about a channel, for example what's on ESPN",
            "tv_off": "{tv} is off",
            "tv_on_app": "{tv} is on {app}",
            "tune_at_start_set": "OK. {tv} will switch to {channel} at {time} for {title}",
            "tune_at_start_set_day": "OK. {tv} will switch to {channel} {day} at {time} for {title}",
            "tune_at_start_already": "{tv} is already set to put on {title} when it starts",
            "tune_at_start_clash": "{tv} is already set to put on {title} at {time}. Cancel that in the guide first",
            "tune_at_start_blocked": "{channel} isn't allowed on {tv}",
            "tune_at_start_on_now": "{title} is already on, on {channel}. I didn't change the channel",
            "tune_at_start_what": "Which program? For example, put the Hawks game on when it starts",
            "tune_at_start_refused": "I couldn't set that: {reason}",
            # What's set (IPTVListScheduled) and cancelling it (IPTVCancelScheduled).
            "when_today": "at {time}",
            "when_day": "{day} at {time}",
            "scheduled_tune": "{title} {when} on {tv}",
            "scheduled_remind": "a reminder for {title} {when}",
            "and_more": "and {more} more",
            "scheduled_none": "Nothing is set to come on when it starts",
            "scheduled_none_tv": "Nothing is set to come on when it starts on {tv}",
            "reminders_none": "You have no TV reminders",
            "scheduled_one": "One thing is set: {items}",
            "scheduled_many": "{count} things are set: {items}",
            "cancelled": "OK, cancelled {items}",
            "cancel_no_match": "Nothing set matches {title}. Set: {items}",
            "cancel_which": "Which one? {items}",
            "cancel_not_yours": "Only the person who set {title}, or an admin, can cancel it",
            # Remind me by voice (IPTVRemindMe).
            "remind_set": "OK. I'll remind you {where} {minutes} minutes before {title} starts, {when} on {channel}",
            "remind_set_one": "OK. I'll remind you {where} 1 minute before {title} starts, {when} on {channel}",
            "remind_set_at_start": "OK. I'll remind you {where} when {title} starts, {when} on {channel}",
            "remind_no_user": "I don't know who's asking, so I can't send you a reminder. Ask from the Home Assistant app, or use Remind me in the guide",
            "remind_on_now": "{title} is already on, on {channel}",
            "remind_what": "Which program? For example, remind me when the Hawks game starts",
            # Following a team (IPTVFollowTeam, IPTVUnfollowTeam, IPTVListFollows).
            "follow_remind": "OK. I'll remind you {where} {minutes} minutes before every live {team} game",
            "follow_remind_one": "OK. I'll remind you {where} 1 minute before every live {team} game",
            "follow_remind_at_start": "OK. I'll remind you {where} when every live {team} game starts",
            "follow_tune": "OK. I'll put every live {team} game on {tv} when it starts",
            "follow_next": "The next one is {title}, {when} on {channel}",
            "follow_none_yet": "There's no live {team} game in the guide yet. I'll keep checking",
            "follow_what": "Which team? For example, remind me whenever the Hawks play",
            "follow_no_user": "I don't know who's asking, so I can't send you reminders. Ask from the Home Assistant app, or follow the team on the IPTV Manager page",
            "follow_already": "I'm already following {team} like that",
            "follow_full": "I'm already following {max} teams. Stop following one first",
            "unfollowed": "OK. I've stopped following {team}",
            "unfollowed_cancelled": "OK. I've stopped following {team} and cancelled {count} waiting",
            "unfollow_none": "I'm not following {team}",
            "unfollow_not_yours": "Only the person who followed {team}, or an admin, can stop it",
            "follows_none": "I'm not following any teams",
            "follows_list": "I'm following {items}",
            "follow_item_remind": "{team} with reminders for you",
            "follow_item_tune": "{team} on {tv}",
        },
    },
}


def speakable(text: str) -> str:
    """Text for a speaker: without decoration such as superscript tags ("ᴸᶦᵛᵉ", "ᴺᵉʷ") and
    emoji, with tidy spacing ("NFL Football : Dallas" -> "NFL Football: Dallas")."""
    kept = "".join(
        " " if unicodedata.category(ch) in ("Lm", "So", "Sk", "Cf") else ch for ch in text
    )
    kept = re.sub(r"\s+([:,.!?])", r"\1", kept)
    return re.sub(r"\s{2,}", " ", kept).strip(" -|·")


class Voice:
    """The words and replies for one conversation language (English when unknown)."""

    def __init__(self, language: str | None) -> None:
        code = (language or "en").replace("_", "-").casefold()
        self.language = code
        self._tables = [VOICE[c] for c in dict.fromkeys((code, code.split("-")[0], "en")) if c in VOICE]

    def _get(self, key: str) -> Any:
        for table in self._tables:
            if key in table:
                return table[key]
        raise KeyError(key)

    def text(self, key: str) -> str:
        """A plain setting such as time_format."""
        return str(self._get(key))

    def words(self, key: str) -> set[str]:
        return {w.casefold() for w in self._get(key)}

    def say(self, key: str, **values: Any) -> str:
        for table in self._tables:
            if key in table.get("replies", {}):
                return str(table["replies"][key]).format(**values)
        raise KeyError(key)

    # -------------------------------------------------------------- helpers
    def strip_leading(self, words: list[str]) -> list[str]:
        """Drop one leading article ("the")."""
        if words and words[0].casefold() in self.words("leading_words"):
            return words[1:]
        return words

    def strip_trailing(self, words: list[str], key: str) -> list[str]:
        """Drop one trailing word of a list ("channel", "playlist")."""
        if words and words[-1].casefold() in self.words(key):
            return words[:-1]
        return words
