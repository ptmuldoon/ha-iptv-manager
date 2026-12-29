# IPTV apps

Which IPTV apps work, how each one is tuned, and following channel changes made in the app.

[Back to the README](../README.md)

## Known apps

### Which app works best

Ranked by how well each app works with IPTV Manager, from tests on an onn 4K Pro (Android TV ADB) with a ~41,000-channel Xtream playlist (December 2026; Waveo on another, slower Android TV box). IPTV Deck and TvLok were timed side by side through IPTV Manager on the same box (onn 4K Pro 2nd gen, 2026-12-28, five tunes each after a warm-up): IPTV Deck's tunes returned in 0.7–5.2 s (average 1.8 s) and were confirmed 6–12 s after the tune, right 6 times of 6; TvLok's returned in 0.8–5.6 s (average 3.1 s) and were confirmed 5–9 s after, right 5 of 6 (the warm-up, when TvLok had to be opened first, played its last channel instead). The slowest tunes in both were the Android TV integration's ADB connection being busy:

| Rank | App | Tune time | Right channel? | Knows what's playing? | Watch out for |
|---|---|---|---|---|---|
| 1 | **IPTV Deck** | ~2 s | Exact: opens the channel from a link to its stream id (1.14 and later); the stream id IPTV Deck reports is checked in the background | Yes, by stream id, including changes made with the TV's own remote (1.14 and later) | Before 1.14: by name, and similar names can miss (US: ESPN opens US: ESPN 4K) |
| 2 | **TvLok** | ~3 s | Exact, by number | Yes, including changes made with the TV's own remote | An error box when it opens (an expired event, say) can swallow the number; so can TvLok still starting when IPTV Manager had to open it (raise the TV's app launch delay) |
| 3 | **Nuvio + IPTV** | ~1–10 s | Exact: opens the channel from a link to it, then checks the channel name Nuvio reports | Yes, by channel name, including changes made with the TV's own remote | A beta; with a very large playlist it can run out of memory when channels are changed quickly (it restarts itself); needs a backup saved in Nuvio
| 4 | **iMPlayer** | 12–48 s | Exact: opens the category, then checks the channel name on screen | Yes, by channel name (not yet checked live) | Slow, more so for categories far down its list |
| 5 | **Waveo** | 18–50 s | Exact: types the channel's place, or walks its group list, then checks the place and name Waveo reports | Yes, by place and channel name, including changes made with the TV's own remote | Must be playing a channel; a group with two channels of the same name can be off by one if Waveo's copy of the playlist is out of date |
| 6 | **Nobuffr** | ~40 s (last channel: one RIGHT press) | Exact: picks the group in its sidebar, checked on screen, then types the channel's place | No | Slow; plays one channel of the group on the way; can't tune while Nobuffr updates its data |
| 7 | **TiviMate** | ~13 s | Counts its way through the group list; can't be checked | From 6.0 (beta): by channel name, including changes made with the TV's own remote. 5.x: no | Must be playing full screen; hiding or moving groups in TiviMate throws the count off |

Apps tuned by playlist number (TvLok) need the same playlist numbers as IPTV Manager: if the provider renumbers channels, press **Refresh playlist** so both copies match.

| App | Package | How it's tuned |
|---|---|---|
| TvLok | `com.tvlok.app` | channel number. Tested on an onn 4K Pro. On Android TV (ADB), IPTV Manager also follows channel changes made in TvLok ([details](#following-channel-changes-made-in-the-app)) |
| TiviMate | `ar.tvplayer.tv` | group list, then channel. Tested on an onn 4K Pro (Android TV ADB), version 5.3.3; 6.0.0 Beta 2 tunes the same way and also reports the channel it plays (see [Following channel changes](#following-channel-changes-made-in-the-app)). TiviMate numbers channels 1, 2, 3 ... inside each group, and its screen can't be read (no text over ADB, black screenshots), so IPTV Manager walks the group list by counting, without checking: from full-screen play LEFT twice (the group list), Home (its top), DOWN to the channel's group (the list has *Favorites* and *All channels* first, then the playlist's groups in the provider's order), RIGHT, the channel's place in the group, and OK. About 13 s, mostly waiting for TiviMate. It goes wrong when TiviMate isn't playing full screen when the tune starts (its guide or settings open), or when groups are hidden, moved or added in TiviMate's group list, because each of those shifts the count; groups hidden at the end of the list (adult groups, say) don't matter. Next/previous tune the same way. *Last channel* (voice) presses RIGHT once, TiviMate's own previous channel (about 2 s); after changing channels in TiviMate with its remote, that's TiviMate's previous channel, which IPTV Manager can't see. Android TV Remote can't do this: there TiviMate gets the playlist number, which it doesn't use |
| iMPlayer | `com.myiptvonline.implayer` | category, then channel. Tested on an onn 4K Pro (Android TV ADB). iMPlayer numbers channels 1, 2, 3 ... inside each category, so IPTV Manager opens the channel's category first, then picks the channel. See [iMPlayer](#implayer) |
| Nuvio + IPTV | `com.nuvio.livetv` | a link to the channel, checked. Tested on an onn 4K Pro (Android TV ADB), version 1.2.0-beta.6.2. See [Nuvio + IPTV](#nuvio--iptv) |
| Waveo | `com.smartwave.wavetvplayer` | group list, then channel, checked. Tested on an Android TV box (Android TV ADB), version 2.2.3. See [Waveo](#waveo) |
| Nobuffr | `com.nobuffr.app` | group sidebar, then channel. Tested on an onn 4K Pro (Android TV ADB), after Nobuffr's 2026-12-10 update. Nobuffr now numbers channels 1, 2, 3 ... inside each group, and a number typed in its full-screen player opens that place in the group playing. IPTV Manager opens the guide (BACK) and the group sidebar (LEFT), reads which group is highlighted, moves to the channel's group and reads it again, then OK (the group's guide), OK (one of its channels plays), OK (full screen), checks that the player is showing, and types the channel's place in the group. About 40 s, mostly reading the screen. Because each step is checked, groups hidden or moved in Nobuffr are corrected for. It can't tune while Nobuffr updates its data (its screen can't be read then): wait and try again. *Last channel* presses RIGHT once, Nobuffr's own previous channel, the same as its remote. Nobuffr only records channels played from its guide, not ones whose number was typed, so after IPTV Manager's tunes that can be a different channel from the one IPTV Manager shows. IPTV Manager can't read back which channel Nobuffr plays (Nobuffr shows it only in its own web dashboard, which has no API) |
| IPTV Deck | `com.mistykuu.iptvdeck` | a link to the channel's stream id, checked (1.14 and later); by name before. Tested on an onn 4K Pro 2nd gen (Android TV ADB), version 1.14.1. See [IPTV Deck](#iptv-deck) |
| OTT Navigator | `studio.scillarium.ottnavigator` | channel number |
| Sparkle TV | `se.hedekonsult.sparkle` | channel number |
| IPTV Smarters Pro | `com.nst.iptvsmarterstvbox` | channel number |
| Perfect Player | `com.niklabs.pp` | channel number |
| VLC | `org.videolan.vlc` | stream link (sent to its video player) |
| MX Player / Pro | `com.mxtech.videoplayer.ad` / `.pro` | stream link (played from the start) |
| Just Player | `com.brouken.player` | stream link |
| Kodi (Android) | `org.xbmc.kodi` | stream link |

A package you type yourself is tuned by channel number.

**When a channel is changed on an Android player with a default app set:**
1. If the TV is off, it's turned on.
2. If the app isn't in front (checked with the player's `app_id`), it's launched and the plugin waits the launch delay.
3. The channel number is typed in, or the stream link is opened in the app.

A TV changes channel one request at a time: one sent while another is still typing waits for it, so two numbers never mix. A request for the channel that was just tuned, within 5 seconds, is dropped as a repeat (a double tap, or the card and a voice request at once). Next/previous presses in a row each move on a channel.

## iMPlayer

iMPlayer numbers channels inside the category it shows: the first channel of every category is 1. A typed number only reaches channels in the category on screen. So with iMPlayer, IPTV Manager tunes the way you would with the remote, using Android TV (ADB):

- **Same category as the channel playing:** it types the channel's place in that category, then checks that the right channel plays.
- **A channel watched recently:** when iMPlayer is playing full screen, IPTV Manager opens iMPlayer's *Last Viewed Channels* list (a long press of RIGHT), finds the channel among the rows on screen, moves to it and presses OK. About 12 to 14 seconds on an onn 4K Pro, against about 28 for a nearby category. Not used for a name the playlist has more than once (for example two channels named *US: ESPN*), since the list shows names only. When the channel isn't in the list, Back closes it and the categories are used.
- **Another category:** it opens the category list (left), moves to the channel's category, opens it (right), moves to the channel and presses OK.
- **Last channel** ("last channel" or "go back" by voice, `IPTVLastChannel`): when iMPlayer is playing full screen, IPTV Manager holds RIGHT for 1.5 seconds the way a remote does, iMPlayer's own "previous channel", and checks iMPlayer's media session for the channel's name. To hold a key like a remote, it uses Android's `uinput` tool to add a virtual keyboard for a few seconds; ADB's own long press makes iMPlayer open its *Last Viewed Channels* list instead, which IPTV Manager uses on boxes without `uinput` (see above). iMPlayer keeps its own history, which can differ from IPTV Manager's (a channel changed in another app, for example); then IPTV Manager goes through the categories as above. With iMPlayer's guide showing, holding RIGHT does nothing, so the categories are used straight away.

It reads iMPlayer's screen as text (Android's `uiautomator`, cut down on the device to the category and channel names) to know where it is and to correct a wrong guess. No picture is taken and no stream links are read. With an Xtream login, IPTV Manager uses the provider's category order, which is the order iMPlayer lists them in.

What you need:

- **The same playlist (or Xtream login) in iMPlayer**, with categories and channels in the provider's order (iMPlayer's default).
- **iMPlayer on its Live TV screen.** IPTV Manager presses back up to twice to leave a menu or dialog, but it won't go to Live TV from iMPlayer's home menu. iMPlayer reopens on Live TV when it was last left there.
- **Patience:** reading the screen takes about 3 seconds on an onn 4K Pro, and each press of a direction key about 25 ms. A channel in the same category takes about 12 seconds, a nearby category about 16 to 25. A channel far down a long list takes longer: *24/7: Game of Thrones* (212 categories away, number 388 of 2,000 in its category) took 48 seconds.

## Waveo

Waveo numbers channels 1, 2, 3 ... inside each group, and tells Android which place and channel it plays (its media session, for example *3. US: Cinemax Classics 5.1*). IPTV Manager uses that to know where Waveo is before every tune and to check the result. It needs Android TV (ADB):

- **Same group as the channel playing:** it types the channel's place in the full-screen player. About 18 to 30 seconds on the box tested, mostly waiting for ADB.
- **Another group:** Back (Waveo's guide), Back (its *Channel groups* list, with the playing group highlighted), up or down to the channel's group (counted from the playing group, in the provider's order), OK, the channel's place, OK (plays it in the guide's preview) and OK (full screen). About 35 to 50 seconds.
- **Checked:** afterwards it reads the place and name Waveo reports. If Waveo's copy of the playlist is a little out of date (a channel added or removed in a group), the place is off by that much: IPTV Manager sees the difference on the channel Waveo plays and corrects the typed place, then tries again (up to three times).
- **Last channel** tunes IPTV Manager's previous channel the same way; Waveo's own history isn't used.
- **Follows Waveo:** channel changes made with Waveo's remote, guide or number pad show up in Home Assistant about 15 to 35 seconds later.

What you need:

- **The same playlist (or Xtream login) in Waveo**, with groups and channels in the provider's order (Waveo's default). Refresh it in Waveo when the provider changes channels.
- **Waveo playing a channel.** IPTV Manager starts from what Waveo plays: from Waveo's guide or group list it presses OK until a channel plays full screen, but it won't start from Waveo's home screen or settings.
- A group that holds two channels with the same name can't always be told apart when Waveo's copy is out of date.

## Nuvio + IPTV

Nuvio + IPTV (`com.nuvio.livetv`, a fork of Nuvio with live TV) opens a channel straight from a link: `nuvio://livetv/channel/<key>`, the same links its Android TV home-screen rows use. No keys are pressed and channel numbers and group order don't matter. Through Android TV (ADB):

- **The link:** the key is Nuvio's id for the playlist, the channel's guide id (`tvg-id`) and its exact name, joined by `|` (a channel whose guide id and name appear more than once gets `#2`, `#3` ..., in playlist order). IPTV Manager builds it from its own copy of the playlist.
- **Nuvio's playlist id:** a random id Nuvio gives a playlist when you add it, kept inside the app. Nuvio also writes it into its backups in the box's *Download/Nuvio + IPTV* folder (it saves automatic ones itself). IPTV Manager reads only the ids out of the newest backups, on the box: the backups also hold your playlist login, which never leaves the box. With several playlists in Nuvio it tries each id and remembers the one that works.
- **Checked:** the same ADB call sends the link and watches Nuvio's media session on the box for up to 4 seconds until it reports the channel's name, then up to 20 seconds more for a cold start. On the box tested Nuvio switched in 0.3 to 1.5 seconds; through Home Assistant a tune takes about 1 to 10 seconds, mostly waiting for the Android TV integration's ADB connection. If the integration skips the command (its connection is busy), the link is sent again.
- **Not found:** with a key Nuvio doesn't know, Nuvio opens its guide and IPTV Manager reports that it didn't play the channel. That happens when the channel was added since Nuvio last refreshed the playlist (refresh it in Nuvio), or when the playlist was removed and added again in Nuvio (a new id: save a new backup in Nuvio's settings).
- **Follows Nuvio:** channel changes made in Nuvio itself show up in Home Assistant 15 to 30 seconds later (Nuvio reports the channel's name).

What you need:

- **The same playlist (or Xtream login) in Nuvio**, refreshed when the provider changes channels.
- **A backup on the TV:** Nuvio makes automatic ones; if IPTV Manager says there's none, save one in Nuvio's settings (on this TV).
- **The Android TV (ADB) integration.** Android TV Remote can't send the link.

Seen with Nuvio 1.2.0-beta.6.2 on an onn 4K Pro and a ~41,000-channel playlist: Nuvio's memory rises by about 400 MB during each channel change and falls back within a minute. After many quick changes in a row it ran out of memory and Android restarted it (about 30 seconds without a picture); the next changes worked again. That's inside Nuvio; a smaller playlist (groups hidden at the provider) should help.

## IPTV Deck

IPTV Deck (`com.mistykuu.iptvdeck`) 1.14 and later opens a channel from a link sent over ADB: `iptvplayer://play/channel?id=<id>`, to its *RemoteControl* screen ([IPTV Deck's home automation docs](https://iptv-deck.com/docs/watching/home-automation/)). No keys are pressed, and channel numbers, names and group order don't matter. Through Android TV (ADB):

- **The link:** for an Xtream playlist, the channel's stream id (the number in its stream link). For other playlists, its guide id (`tvg-id`), which isn't checked (guide ids can repeat). A channel with neither is asked for by name, as before.
- **Checked, in the background:** IPTV Deck reports what it plays, including the stream id, to ADB (its *now playing*: `content query --uri content://com.mistykuu.iptvdeck.nowplaying/current`, readable only by ADB and the system; IPTV Manager keeps only the state, title and stream id). The tune itself only sends the link and returns, like TvLok's; IPTV Manager then reads IPTV Deck's now playing for up to 20 seconds until it shows the channel's stream id. The result is in the TV's diagnostics (`last_tune_check`). On the box tested a tune returned in about 1 to 2 seconds through Home Assistant (average 1.8 s; sending the link takes under 0.1 s on the box, the rest is the Android TV integration updating the device after each command) and was confirmed 6 to 12 seconds later (each now-playing read takes about 1.5 s). If the integration skips the command (its connection is busy), the link is sent again.
- **Not found:** with an id IPTV Deck doesn't have, it keeps playing the channel it was on. The background check then logs a warning naming the channel still playing, and Home Assistant switches to showing that channel within about 30 seconds (following). That happens when the channel was added since IPTV Deck last refreshed the playlist (refresh it in IPTV Deck), when the profile watching isn't allowed to see it (a locked category, a Kids profile), or while IPTV Deck asks who is watching.
- **Follows IPTV Deck:** channel changes made in IPTV Deck itself show up in Home Assistant 15 to 30 seconds later, looked up by stream id (IPTV Deck can show a shorter name than the playlist's, "NBC 4" for "US | Local | NBC 4", so names wouldn't always match).
- **Older IPTV Deck:** before 1.14 there's no link and nothing to read. IPTV Manager notices (the link is refused), asks for the channel by name with Android's *play from search* instead, and tries the link again an hour later (after an update, say). By name, IPTV Deck plays the first channel whose name starts with the name asked for, so similar names can miss: see the IPTV Deck row under [Known apps](#known-apps).

What you need:

- **IPTV Deck 1.14 or later**, with the same playlist (an Xtream login, for checked tunes and following). IPTV Deck's *Control from other apps* setting isn't needed: it's for links from other apps, not ADB.
- **The Android TV (ADB) integration.** Android TV Remote can't send the link; there IPTV Deck gets the typed number, which works only up to 9999.

IPTV Deck can also send its own playback events to Home Assistant (a webhook) and show a Home Assistant panel on the TV; see its docs. Those are separate from IPTV Manager.

## Following channel changes made in the app

Changing channels works with TiviMate and the other IPTV apps (see [Known apps](#known-apps)). Reading the channel back from the app is different: only **TvLok**, **IPTV Deck 1.14+**, **iMPlayer**, **Waveo**, **TiviMate 6.0** and **Nuvio + IPTV** report it, on **Android TV (ADB)** devices. TvLok logs the stream it plays; IPTV Deck reports the stream id it plays to ADB; iMPlayer, Waveo, TiviMate 6.0 and Nuvio tell Android the channel's name (their media session), which IPTV Manager looks up exactly in the TV's playlists, so they need the same channel names as the playlist. There, IPTV Manager also notices channel changes you make in the app itself: with the TV's remote, the app's guide or its number pad. While the app is open, it asks the device every 15 seconds which stream the app last tuned, and looks up that stream in the TV's playlists. The channel dropdown, the remote card's now playing and program info, watch time and the channel changed event (`source: app`) then follow along.

- It's on by default. Turn it off in the TV's settings (✎ → *Settings* → *Follow channel changes made in the app*). The option only shows on TVs where it works.
- It needs an **Xtream** playlist (the stream id is in its links) and the playlist the app is playing in IPTV Manager.
- A channel counts once it has played for about 10 seconds, so flicking through channels doesn't log every one you pass. The change shows up 10 to 25 seconds after you switch.
- For TvLok it reads the app's own Android log over ADB; for IPTV Deck, its now playing. The device filters what it reads and removes the stream links (they contain your login) before anything is sent to Home Assistant.
- Limits can't stop a channel picked in the app, because it's already playing by then. Its watch time still counts.
- **TiviMate 6.0** (6.0.0 Beta 2, checked 2026-12-18) reports the channel's name; TiviMate 5.x doesn't (it logs nothing about channel changes and shows the channel only in its few-second banner), so on 5.x nothing is followed. 6.0 is still a beta: a later version could report it differently. IPTV Manager's own TiviMate tunes still aren't checked.
- **Reading the channel back works with TvLok, IPTV Deck 1.14+, iMPlayer, Waveo, TiviMate 6.0 and Nuvio + IPTV only.** IPTV Manager still changes channels in the other apps as usual, but it can't see changes made inside them: they don't report the channel they play in a way IPTV Manager can read (Nobuffr was checked too: it reports the channel only to its own web dashboard, which has no API, and its terms don't allow automated access). With those apps, and on Android TV Remote, Roku and Apple TV, IPTV Manager knows the channels it tuned itself.

**Checking IPTV Manager's own tunes (TvLok):** after typing a channel number, IPTV Manager waits up to 20 seconds for TvLok to report the stream it opened and compares it with the channel asked for:
- **The right channel:** nothing more happens.
- **Another channel:** the provider may have renumbered channels since the last refresh. The playlist is refreshed (at most every 10 minutes) and, if the channel has a new number, it's tuned once more by that number. If the number didn't change, a warning in the log says TvLok's own playlist may be out of date (refresh it in TvLok).
- **No channel at all:** usually the stream didn't start, or TvLok gives the channel its own number (see [App channel numbers](#app-channel-numbers)). It's noted in the log.

The last result is in the TV's diagnostics (`last_tune_check`).

## App channel numbers

Apps tuned by number (TvLok) normally use the playlist's numbers. Some let a channel carry **its own number** instead: in TvLok, a channel copied into a custom group can get a number like 206 for ESPN. TvLok then shows that number in its guide (*Channel: 2* in the channel's options), and typing the playlist number no longer opens the channel.

List those channels in the TV's settings (✎ → *Settings* → *App channel numbers*), one per line, with the channel's name (or its playlist number), `=` and the app's number:

```
US: ESPN = 206
US: ESPN 2 = 207
```

IPTV Manager then types the app's number for those channels and the playlist number for all others. Names match in any case; a name is safer than a playlist number, which can change when the provider renumbers. Apps that aren't tuned by playlist number (iMPlayer, Waveo, Nobuffr, TiviMate, IPTV Deck) ignore the list.
