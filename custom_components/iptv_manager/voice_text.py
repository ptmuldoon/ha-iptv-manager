"""Words and spoken replies of the voice intents, per language. No Home Assistant imports.

To add a language, add an entry to VOICE under its language code ("es", "de", "fr"...)
with any of the keys below, and add the matching sentences file
(custom_sentences/<language>/iptv_manager.yaml in the repository's examples folder).
Anything a language leaves out falls back to English, so a partial entry still works.

Word lists are compared in lower case. Replies are str.format templates; keep the
{placeholders} as they are.
"""

from __future__ import annotations

from typing import Any

VOICE: dict[str, dict[str, Any]] = {
    "en": {
        # Words dropped from the start of a spoken channel or playlist name ("the golf channel").
        "leading_words": ["the"],
        # Words dropped from the end of a spoken channel name ("golf channel" -> "golf").
        "channel_words": ["channel"],
        # Words dropped from the end of a spoken playlist name ("the Backup playlist").
        "playlist_words": ["playlist", "list", "provider"],
        # Playlist "names" that mean the TV's next playlist ("switch to the other playlist").
        "next_words": ["next", "other", "another"],
        # Words between a channel and a playlist name ("ESPN on Backup", "205 from Home").
        "from_words": ["on", "from"],
        "replies": {
            "tuned": "Switching {tv} to {channel}",
            "playlist_now": "{tv} is now using {playlist}",
            "playlist_already": "{tv} is already using {playlist}",
            "no_tvs": "IPTV Manager has no TVs set up",
            "no_area": "There's no area called {area}",
            "no_tv_in_area": "There's no IPTV TV in the {area}",
            "which_tv": "Which TV? Say the room, for example in the living room. TVs: {tvs}",
            "no_playlist_loaded": "{tv} has no playlist loaded",
            "no_such_playlist": "{tv} has no playlist called {playlist}",
            "no_such_playlist_list": "{tv} has no playlist called {playlist}. Playlists: {playlists}",
            "one_playlist": "{tv} only has one playlist",
            "channel_not_found": "I couldn't find {channel} in {playlist}",
            "tune_failed": "Couldn't change {tv}: {error}",
        },
    },
}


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
