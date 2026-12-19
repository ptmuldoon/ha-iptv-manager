# Connecting devices

How each kind of device is added to Home Assistant, and how IPTV Manager changes its channel.

[Back to the README](../README.md)

## Connecting your TV device first

A TV has to be a media player in Home Assistant before it can be added. For Android devices, use the **Android TV** integration (ADB) where you can: it can type channel numbers into your IPTV app, list the installed apps, and send every remote key including long presses.

**Android TV / Google TV boxes** (onn 4K, NVIDIA Shield, Chromecast with Google TV, Sony, TCL and Hisense Google TVs):

1. Give the device a fixed IP address (a DHCP reservation in your router).
2. On the device, open *Settings → System → About* (the wording varies) and select **Build** 7 times to unlock *Developer options*.
3. In *Developer options*, turn on **USB debugging** and, if offered, **Network debugging** / **ADB over network**.
4. In Home Assistant, add the **Android TV** integration with the device's IP address (port 5555).
5. Accept the **Allow debugging?** prompt that appears on the TV, ticking *Always allow from this computer*.

**NVIDIA Shield TV / Shield TV Pro:** an Android TV box, set up with ADB like the boxes above:

1. Give the Shield a fixed IP address.
2. Open *Settings → Device Preferences → About* and select **Build** 7 times until it says you're a developer.
3. Open *Settings → Device Preferences → Developer options* and turn on **Network debugging**.
4. Add the **Android TV** integration with the Shield's IP address and accept the **Allow network debugging?** prompt on the TV (*Always allow*).
5. Add it as a TV in IPTV Manager. The remote card's `shield` style (with the Netflix button) is picked automatically.

Shield notes:

- The Shield usually stays reachable over ADB while it sleeps, so it can be woken and tuned from Home Assistant. If it stops responding, check *Settings → Device Preferences → Power* (sleep settings) and that Network debugging is still on.
- The Shield can also use the **Android TV Remote** integration (below), but ADB gives the full feature set.

**Android TV Remote** (no developer mode). Use this when you can't or don't want to turn on ADB. It works on Google TV and most Android TV devices, the ones the Google TV phone app can control. It doesn't work on Fire TV.

1. Give the device a fixed IP address.
2. In Home Assistant, add the **Android TV Remote** integration. It's usually discovered on its own under *Settings → Devices & services*; otherwise add it with the device's IP address.
3. Enter the pairing code that appears on the TV.
4. Add it as a TV in IPTV Manager. For the *IPTV app* step, open your IPTV app on the TV first, then tick **Search again**: this integration can only see the app that's open, not the full list.

Compared with ADB (**apps that need ADB:** TiviMate, iMPlayer, Waveo, Nuvio + IPTV, Nobuffr and IPTV Deck; *Add TV* warns you if you pick one of them):

- Channel numbers are sent with the integration's *channel* command, which sends the digits to the app that's open. Most IPTV apps accept them, but some ignore them. If yours does, use ADB, or set *How to change the channel* to `android_intent`: the stream then opens in Android's default video player instead of your IPTV app (this integration can't pick the app).
- Keys go through the device's `remote.*` entity, and long presses work.
- It can't list installed apps, so the remote card shows every app button.


**Fire TV / Fire TV Stick:** Fire OS is Android, so it works like the boxes above, with the same **Android TV** integration:

1. Give the Fire TV a fixed IP address.
2. Open *Settings → My Fire TV → About* and select the device name (e.g. *Fire TV Stick 4K*) 7 times until it says you're a developer.
3. In *Settings → My Fire TV → Developer options*, turn on **ADB debugging**. Turn on **Apps from unknown sources** too if your IPTV app was sideloaded.
4. Add the **Android TV** integration with the Fire TV's IP address and accept the **Allow USB debugging?** prompt on the TV (*Always allow*).
5. Add it as a TV in IPTV Manager. The remote card's `firetv` style is picked automatically.

Fire TV notes:

- Fire TV sticks go into deep sleep, and the ADB connection can drop until the stick wakes up. If key presses stop working, wake the stick (or turn it on from its media player) and try again.
- Some newer Fire TV models run Amazon's **Vega OS** instead of Fire OS. Vega OS isn't Android and has no ADB, so it can't be added this way. Check *Settings → My Fire TV → About*.
- Fire TV versions of apps sometimes have their own package names (for example YouTube is `com.amazon.firetv.youtube`). The *IPTV app* step lists what's actually installed.

**Roku** (Roku streaming sticks and boxes, and Roku TVs). Roku needs no developer mode:

1. Give the Roku a fixed IP address.
2. On the Roku, open *Settings → System → Advanced system settings → Control by mobile apps* and set **Network access** to **Default**. If key presses or app launches are refused, try **Permissive**. With access turned off, Home Assistant can't control it.
3. In Home Assistant, add the **Roku** integration. It's usually discovered on its own under *Settings → Devices & services*; otherwise add it with the Roku's IP address.
4. On a Roku TV, turn on *Settings → System → Power → Fast TV start* so it can be turned on from Home Assistant.
5. Add it as a TV in IPTV Manager (there's no IPTV app step: Android IPTV apps don't run on Roku). The remote card's `roku` style is picked automatically.

Roku notes:

- Channels play in Roku's built-in player (*Play on Roku*), not in an IPTV app, and only HLS (`.m3u8`), MP4 and MKV links open. Xtream playlists are switched to HLS automatically; an M3U playlist needs `.m3u8` links. See the *Roku* note under *How the channel gets changed*.
- Roku can't type channel numbers into anything, but the card's number pad, the channel dropdown, search and `play_channel` still tune by number or name, and channel up/down steps through the playlist.
- App buttons need the app installed on the Roku; buttons for missing apps are hidden.
- Roku support hasn't been tested on a real Roku yet. Reports are welcome.

**Apple TV** is added with Home Assistant's **Apple TV** integration (pair it, including AirPlay). Support is untested; see the *Apple TV* note under *How the channel gets changed*.

## How the channel gets changed

The plugin picks the method from the media player's integration. You can override it in the options or on each `play_channel` call.

| Method | Used for (auto) | What happens |
|---|---|---|
| `stream` | Kodi, Chromecast, VLC, DLNA, Roku, Apple TV, browser players, anything else | `media_player.play_media` with the stream URL. Cast/DLNA get the proper MIME type. Roku opens it in its built-in player, Apple TV over AirPlay (see *Roku* and *Apple TV* below). |
| `channel_number` | Android TV players when the default app is an IPTV app (TvLok, TiviMate, etc.). Also Android TV Remote with no app set. | Opens the app if needed, then types the channel number, like using a remote's number pad. On ADB devices it sends `KEYCODE_x` key events. Apps that number channels inside each group (TiviMate, iMPlayer, Waveo, Nobuffr) are tuned through their group list instead, and IPTV Deck by name (see [Known apps](apps.md#known-apps)). |
| `android_intent` | Android TV players when the default app is a video player (VLC, MX Player). Also ADB with no app set. | `am start -a VIEW -d <url>` opens the stream, targeted at the default app on ADB devices. Android TV Remote can't target an app, so Android chooses which app opens it. |

> **Roku:** channels play in Roku's built-in player (*Play on Roku*), which opens HLS (`.m3u8`), MP4 and MKV links but not MPEG-TS (`.ts`). For Xtream playlists the plugin asks the server for the HLS version of each channel automatically, on Roku players only. An M3U playlist needs `.m3u8` links. Roku can't type channel numbers, so tune by name (dropdowns, search, `play_channel`) or with channel up/down, which step through the playlist.

> **Apple TV (untested):** support is written from Home Assistant's Apple TV integration and hasn't been tried on a real Apple TV yet. Reports are welcome. IPTV apps on tvOS can't be controlled from outside, so channels are sent to the Apple TV over **AirPlay** and play in Apple's own player, not in an IPTV app. Pair the Apple TV integration including AirPlay. Like Roku, AirPlay needs HLS (`.m3u8`) or MP4: Xtream playlists are switched to HLS automatically, and an M3U playlist needs `.m3u8` links. The card's number pad and `play_channel` still tune by number or name; channel up/down steps through the playlist.

> **Channel numbers for `channel_number` mode:** the plugin uses `tvg-chno` from the M3U, or `num` from Xtream, and falls back to playlist position. Set your IPTV app to the same numbering. Apps that number channels 1, 2, 3 ... inside each group (iMPlayer, Waveo, Nobuffr, TiviMate) are handled differently: see [Known apps](apps.md#known-apps).
