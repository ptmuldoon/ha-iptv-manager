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
        # Words dropped from the end of a request for a show or event ("the Maple Leafs game").
        "event_words": ["game", "match", "fight", "race", "event", "show", "live"],
        # Spoken forms of "24/7" before a show ("put on twenty four seven Seinfeld"): only that
        # show's 24/7 channel. Digit forms (24/7, 24-7, 24 7, 247) are understood in any language.
        "loop_words": ["twenty four seven", "twenty-four seven", "24 seven"],
        # "Channel" names that mean the channel watched before this one ("go to the last channel").
        "last_words": ["last channel", "previous channel", "last", "last one", "recall"],
        # "Channel" names that mean the channel playing now ("what's on the TV").
        "now_words": ["tv", "television", "now", "this", "here"],
        # Words left out when a TV is named ("the bar TV" -> "bar" matches "Basement Bar TV").
        "tv_words": ["tv", "television", "tele"],
        # Words before a TV's name at the end of a request ("ESPN on the bar TV").
        "tv_joiners": ["on", "in"],
        # Several TVs at once: "ESPN on all the basement TVs", "on every TV", "on both TVs".
        "all_words": ["all", "every", "both", "each"],
        # Words between those and the TVs ("all of the TVs").
        "all_fillers": ["of", "the"],
        # Plural TV words: "the basement TVs" means every TV in the basement.
        "many_tv_words": ["tvs", "televisions", "teles", "tellies"],
        # Joins the last two names in a list ("Bar TV and Projector TV").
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
            "program_not_found": "I couldn't find {title} in the program guide for the next day",
            "no_guide": "{playlist} has no program guide to search",
            "whats_on": "{channel} is showing {title} until {end}, then {next}",
            "whats_on_no_next": "{channel} is showing {title} until {end}",
            "whats_on_no_end": "{channel} is showing {title}",
            "no_program_info": "There's no program info for {channel}",
            "nothing_playing": "I don't know what {tv} is playing. Ask about a channel, for example what's on ESPN",
            "tv_off": "{tv} is off",
            "tv_on_app": "{tv} is on {app}",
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
