# Voice (Assist)

[Back to the README](../README.md)

IPTV Manager adds these intents:

- **`IPTVPlayChannel`**: "watch ESPN", "put on channel 205", "switch to Sky Sports in the bedroom", and "watch ESPN on <playlist name>" (or "… on the <playlist name> playlist") to take the channel from that playlist, which then becomes the TV's active playlist.
- **`IPTVLastChannel`**: "go back to the last channel", "last channel", "switch back", "flip back in the family room". Returns to the channel watched before this one, like a remote's *Last* button; saying it again returns to where you were. It also counts channels changed in the IPTV app itself, works across playlists (the old playlist becomes active again), and is remembered across restarts (by name and number, never the link). Plain "go back" works too, unless another of your sentence files already uses it (for example for the previous song); then say "go back to the last channel".
- **`IPTVWhatsOn`**: "what's on ESPN", "what's on channel 205", "what's on the TV" / "what am I watching" (the channel playing now), with an optional room. Assist answers from the program guide: "US: ESPN is showing Monday Night Football until 11:15 PM, then SportsCenter". Decorative tags such as ᴸᶦᵛᵉ and emoji are left out of the spoken answer. When the TV is off, or another app is open instead of the IPTV app, "what's on the TV" says so ("Family Room TV is on Prime Video", "Family Room TV is off") rather than naming the last IPTV channel.
- **`IPTVFindProgram`**: "what channel is the Maple Leafs game on?", "when is Monday Night Football on?", "where can I watch the Maple Leafs game?". Assist searches the program guide and only answers, it doesn't change the channel: "NHL Hockey: Maple Leafs at Bruins is on MSG now, until 9:30 PM" or "… starts at 7:00 PM on MSG". It searches the TV's active playlist first, then its other playlists (or just the one you name: "… on the <playlist name> playlist"). Needs a full guide, like guide search below.
- **`IPTVSetPlaylist`**: "use the <playlist name> playlist", "switch to the <playlist name> playlist in the bedroom", "change the playlist to <playlist name>", and "next playlist" / "switch to the other playlist" / "change the playlist" to move to the TV's next playlist.

- **AI conversation agents** (OpenAI, Anthropic, Google and others with *Control Home Assistant* turned on) can use it straight away; there's nothing to set up.
- **Home Assistant's built-in Assist agent** needs the sentences: copy [`examples/custom_sentences/en/iptv_manager.yaml`](https://github.com/ptmuldoon/ha-iptv-manager/blob/main/examples/custom_sentences/en/iptv_manager.yaml) into your config folder as `custom_sentences/en/iptv_manager.yaml`, then restart Home Assistant (or run the `conversation.reload` action).

How it works:

- **Shows and games:** "put on the Toronto Maple Leafs game", "watch Monday Night Football". IPTV Manager looks for the channel in this order: a channel number; a channel named exactly what you said ("ESPN", "Toronto Maple Leafs"); then the **program guide**, by title, tuned when the program is on now (or starts within 15 minutes); then a **24/7 channel** of that show ("put on Big Bang Theory" finds "24/7: The Big Bang Theory" when no station is airing it); then channel names. Say **"24/7"** to go straight to the 24/7 channel: "put on 24/7 Big Bang Theory" (also understood as "24-7", "247" or "twenty four seven"). 24/7 channels (names starting with *24/7*) are left out of the guide search, because their reruns would otherwise answer for live shows: "Monday Night Football" is also a *How I Met Your Mother* episode. A program on now (or starting within 15 minutes) is tuned and Assist says "Putting on NHL Hockey: Maple Leafs at Bruins on MSG". One that starts later isn't tuned (unless the show has a 24/7 channel); Assist says when and where ("Maple Leafs Live starts Tuesday at 12:00 PM on MSG Western New York"). Words like *game*, *match* and *show* at the end are ignored. Say team names in full: "Bills" alone also matches unrelated titles. Guide search needs a full guide: M3U playlists with a [program guide](playlists.md#program-guide-for-m3u-playlists), or Xtream playlists with **Download the full program guide** switched on.
- **Channel:** any name in the TV's active playlist, found with the same ranking as the channel search ("espn" finds "US: ESPN HD" before "NCAAF 01: ESPN"), or a channel number. "The" and a trailing "channel" are dropped if needed ("the golf channel" finds "Golf").
- **Which TV:** the TV you name ("watch ESPN on the bar TV", "what's on the Roku TV"); otherwise the one in the room you name ("in the bedroom"); otherwise the TV in the same area as the voice device you're talking to; otherwise the only TV. A TV's room is its media player's area (or its device's area).
  - **Naming a TV:** any words of its name in IPTV Manager, with or without "TV": "the bar TV", "the projector" and "basement bar TV" all find *Basement Bar TV* / *Basement Projector TV*. Words that fit several TVs ("basement TV") pick by room instead. A channel with exactly the spoken name wins unless you say "TV".
  - **Several TVs in one room:** the one that's on. When none or more than one is on, Assist asks which, naming them. With several TVs and no room, Assist asks too.
  - **Several TVs at once:** "watch ESPN on all the basement TVs", "put on CNN on the basement TVs" (plural *TVs* means every TV in that room), "on every TV" / "on all the TVs" / "on both TVs", or a [TV group](tvs.md#tv-groups-several-tvs-at-once) by name or other name ("on game day"). They're tuned at the same time; Assist names the TVs it switched and any that didn't change, with the reason. "Go back on all the basement TVs" returns them all to the first TV's last channel.
- **Playlist:** said by its name in IPTV Manager (capitals don't matter; "the" and a trailing "playlist" are fine). Only the TV's own playlists count. The playlist sentences need the word *playlist*, so they're never mistaken for a channel. Switching playlist doesn't change the app on the TV, which needs the same provider loaded.
- **Reply:** Assist says the channel it actually tuned ("Switching Family Room TV to US: ESPN HD") or the playlist now in use, so a wrong match is easy to spot. When something doesn't work it says why ("I couldn't find Golf in <playlist name>", "Family Room TV has no playlist called Backup").
- **Your own sentences win:** custom sentences with a fixed list of channel names (for example "watch ESPN" mapped to an exact channel) are preferred over the wildcard. Keep those for channels where you want a specific feed, and let IPTV Manager catch the rest. Name your own lists something other than `iptv_channel`, `iptv_channel_number`, `iptv_playlist` and `iptv_tv_group`.
- Speech-to-text can mishear unusual channel names. If a name keeps going wrong, add it to your own sentence list, or say the channel number.

## Voice speakers (Home Assistant Voice Preview Edition and others)

1. **Install the sentence file** above, if you use Home Assistant's built-in agent.
2. **Pick the assistant:** on the speaker's device page (*Settings → Devices & services → ESPHome → your speaker*), set **Assistant** to the voice assistant you use (*Settings → Voice assistants*).
3. **Put the speaker in the TV's area:** give the speaker the same **area** as the TV's media player, for example *Family Room*. Then "watch ESPN" tunes the TV in that room without naming it. A speaker in a room with no TV needs the room said: "watch ESPN in the family room".
4. **Try it:** "watch BBC News", "switch to channel 205". The speaker answers with the channel it tuned.

**Which conversation agent?**

- **Home Assistant (built-in agent):** recommended for TV control. It's quick, uses the sentence file, and needs no other setting.
- **An AI agent** (OpenAI, Anthropic, Google, Ollama...): turn on **Control Home Assistant** in the agent's settings, or it can talk but can't tune the TV. In the voice assistant, keep **Prefer handling commands locally** on. The built-in agent then handles "watch ESPN" straight from the sentence file, and the AI only answers what the sentences don't match (for example "what's on ESPN right now?").
- **Limits for voice speakers:** a speaker doesn't know who is talking, so a user's limit doesn't apply to it. Tick *Also voice commands without a user* in a limit to cover speakers (see [Limits (per user)](tvs.md#limits-per-user)).

## Other languages

IPTV Manager is in English for now: the settings screens and the voice commands and replies. Both are set up for translation, and contributions from native speakers are welcome:

- **Settings screens:** a translation is a copy of `strings.json` saved as `translations/<language>.json` (for example `es.json`), with the text translated. Home Assistant shows English for anything a translation leaves out.
- **Voice:** the filler words ("the", "channel", "playlist", "on") and the spoken replies for each language are kept in one table in `voice_text.py`, and the sentences go in `examples/custom_sentences/<language>/iptv_manager.yaml`. Assist uses the language of your voice assistant; anything a language doesn't have yet is answered in English.

To offer or ask for a language, open a [translation issue](https://github.com/ptmuldoon/ha-iptv-manager/issues/new?template=translation.yml) or send a pull request.
