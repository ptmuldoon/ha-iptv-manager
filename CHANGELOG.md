# Changelog

## 0.5.0 (not released yet): first public beta

Tested on an onn 4K Pro with the Android TV (ADB) integration. Other devices are supported but not yet tested on real hardware; see the device table at the top of the README. Device reports are welcome.

- **Playlists:** M3U links and Xtream Codes logins, refreshed every 1 to 168 hours, cached so channels keep working while the provider is down. Category filter per playlist.
- **TVs:** each TV has its IPTV app, volume device, play method and the playlists it can use. A channel dropdown, channel group select, next/previous buttons and (with several playlists) a playlist select on the TV's device page.
- **Devices:** Android TV / Google TV / Fire TV / NVIDIA Shield (Android TV ADB or Android TV Remote integration), Roku (Play on Roku), Apple TV (AirPlay; untested), Kodi, Chromecast, DLNA, VLC and other players that accept a stream link.
- **Actions:** `play_channel`, `next_channel`, `previous_channel`, `search_channels`, `set_active_playlist`, `refresh_playlist`, `send_key`, `launch_app`.
- **Remote card** with a program progress bar, an option to hide the remote (`show_remote: false`) for a compact now-playing card, and eight styles (onn 4K, onn 4K Pro, Fire TV, Google TV Streamer, NVIDIA Shield, Roku, Apple TV 4K, Classic grid), number pad, category and channel dropdowns, search, playlist picker and app buttons that hide apps the device doesn't have.
- **Voice:** `IPTVPlayChannel` ("watch ESPN", "watch ESPN on My IPTV"), `IPTVWhatsOn` ("what's on ESPN?", "what's on the TV?", answered from the program guide). Asking for a show or game ("put on the Buffalo Sabres game") searches the program guide first: tuned when it's on now, otherwise Assist says when and where. `IPTVFindProgram` ("what channel is the Sabres game on?") only answers where and when. Xtream playlists can download the full guide (`xmltv.php`) for guide search. `IPTVSetPlaylist` ("use the My IPTV playlist", "next playlist"). Intents for Assist and AI conversation agents, with sentences to copy for the built-in agent. Picks the TV in the room you name, or the room you're in, and says why when a request can't be done.
- **Repairs:** a warning with a *Fix* button when a provider refuses the login or the subscription has ended, and a warning a week before an Xtream subscription runs out. A *Subscription expires* sensor for Xtream playlists.
- **Favorites per TV** (one list per playlist, saved by channel name): a star on the remote card, favorite buttons, a *★ Favorites* channel group for the dropdown and next/previous, and `add_favorite` / `remove_favorite` actions.
- **What's on now**: current and next program on the remote card and as attributes, plus a `get_programs` action. Xtream playlists use the provider's guide. M3U playlists use an XMLTV guide (EPG URL): the one the playlist names (`url-tvg` / `x-tvg-url`) or one entered in the playlist's settings, read as it downloads, refreshed on its own schedule (default every 12 hours, and with Refresh playlist), matched by `tvg-id` then by name, with a Repairs warning when it can't be loaded.
- **Watch time per TV**: *IPTV watch time today* (resets at midnight, kept across restarts) and *Time on current channel* sensors. Time counts while the TV is on, the channel is known and the IPTV app is in front.
- **Per-user limits** (*Add limit*): block adult channels or chosen groups, allowed hours and a daily limit for chosen Home Assistant users and voice speakers, checked before every tune, with an `iptv_manager_channel_blocked` event.
- **`iptv_manager_channel_changed` event** on every tune, with the TV, channel, playlist, source (card/action, dropdown, next/previous, voice, app) and Home Assistant user.
- **Follows channel changes made in the app** (Android TV ADB with TvLok, Xtream playlists): the TV's remote and the app's guide update the dropdown, now playing, program info, watch time and the channel changed event (`source: app`). Read from the app's log every 15 seconds; links are removed on the device.
- **Wake-on-LAN** (optional, per TV): wake the box before tuning, opening an app or pressing power when it's off or unreachable, and optionally switch on the volume device (TV or soundbar) with its own turn on or Wake-on-LAN.
- **Ready for translation:** voice words and replies live in one per-language table (`voice_text.py`, English for now), and a translation issue form explains how to add a language.
- **Diagnostics download** for bug reports, with logins and playlist links removed.
- **Media browser:** Media → IPTV → playlist → group → channel.
