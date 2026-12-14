<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="custom_components/iptv_manager/brand/dark_logo@2x.png">
    <img src="custom_components/iptv_manager/brand/logo@2x.png" alt="IPTV Manager" width="480">
  </picture>
</p>

# IPTV Manager for Home Assistant

> **Disclaimer:** This plugin is provided for educational purposes only. It does not contain, host, stream or distribute any media, channels, playlists or provider logins. It only reads a playlist URL or login that **you** enter, and sends remote-control commands to your own devices and apps. You are responsible for making sure the IPTV service you use is legal where you live and that you have the right to access its content.

A custom integration that loads an IPTV channel list from an **M3U URL** or an **Xtream Codes login**, refreshes it every _X_ hours, and changes the channel on your media players and IPTV apps.

> **Beta (0.5):** Tested on an **onn 4K Pro** with the **Android TV (ADB)** integration. The other devices below are supported from their Home Assistant integrations' documentation but haven't been tried on real hardware yet. If you try one, please send a [device report](https://github.com/ptmuldoon/ha-iptv-manager/issues/new?template=device_report.yml), good or bad. See [CHANGELOG.md](CHANGELOG.md) for what's in each version.
>
> | Device | Home Assistant integration | Status |
> |---|---|---|
> | onn 4K Pro | Android TV (ADB) | Tested |
> | Other Android TV / Google TV boxes and TVs | Android TV (ADB) | Should work (same method), not tested |
> | Android TV / Google TV devices | Android TV Remote | Not tested |
> | NVIDIA Shield | Android TV (ADB) | Not tested |
> | Fire TV / Fire TV Stick | Android TV (ADB) | Not tested |
> | Roku | Roku | Not tested |
> | Apple TV | Apple TV | Not tested |
> | Kodi, Chromecast, VLC, DLNA | their own integrations | Not tested |

> **Requirements**
> - **Home Assistant 2026.11 or newer** to install from the Marketplace (2025.3 or newer for a manual install).
> - **The TV must already be in Home Assistant** through its own integration: IPTV Manager controls devices through it and doesn't connect to them itself.
> - **Android TV, Google TV, Fire TV and NVIDIA Shield boxes need the Android TV (ADB) integration**, with developer mode and network debugging turned on in the box (steps: [Connecting your TV device first](#connecting-your-tv-device-first)). ADB is what lets IPTV Manager tune TiviMate, iMPlayer, Nobuffr and IPTV Deck, list the installed apps, and follow channel changes made in the app. The **Android TV Remote** integration (no developer mode) works only with apps that take the playlist's channel numbers (TvLok), or by opening channels in Android's default video player (the `android_intent` method); *Add TV* warns you if the app you pick needs ADB.
> - **An IPTV app on Android boxes with the same playlist or Xtream login** as IPTV Manager (see below).
> - **Roku, Apple TV, Kodi, Chromecast and similar players** need only their usual Home Assistant integration: they play the stream straight from the playlist.

> **Before you start: set up the same playlist in your IPTV app.** On Android TV, Google TV, Fire TV and NVIDIA Shield devices, IPTV Manager doesn't play the channels itself. It opens your IPTV app and changes the channel as you would with the remote: it types the channel number in apps that accept the playlist's numbers (TvLok), and in apps that number channels 1, 2, 3 ... inside each group (TiviMate, iMPlayer, Nobuffr) it opens the channel's group and picks the channel by its place there (see [Known apps](#known-apps)). So the IPTV app on each of those devices must already have **the same playlist or Xtream login** that you add to IPTV Manager, with the same channel list: the playlist's numbering for apps tuned by number, and the same groups in the same order for the others (don't hide or move groups in the app). If the app uses a different provider, a different playlist or its own numbering, the wrong channel opens. [Playlist links](#playlist-links-for-your-iptv-apps) give the app exactly IPTV Manager's copy.
>
> Roku, Apple TV, Kodi, Chromecast and similar players don't need an IPTV app: they play the stream directly from the playlist you add here. The same goes for Android devices set to open channels in a video player such as VLC or MX Player (the `android_intent` method).

> **How IPTV Manager talks to your devices:** it doesn't connect to them itself. It sends commands through the Home Assistant integration that controls each device (Android TV, Roku, Apple TV...), and reads only what that integration already reports, such as whether the TV is on and which app is open, plus the list of installed apps on ADB devices. It can't see inside most IPTV apps; on Android TV (ADB) devices with TvLok it reads which channel the app is playing from the app's log, so changes made with the TV's remote are followed too (see [Following channel changes made in the app](#following-channel-changes-made-in-the-app)). Apart from downloading your playlist and program guide from your provider, nothing leaves your home.

> **Voice control (optional):** say "watch ESPN", "put on channel 205", "switch to Sky Sports in the bedroom", ask "what's on ESPN?", or switch provider with "use the <playlist name> playlist".
> - **AI conversation agents** (with *Control Home Assistant* turned on) work with no setup.
> - **Home Assistant's built-in Assist** needs one file: copy [`examples/custom_sentences/en/iptv_manager.yaml`](https://github.com/ptmuldoon/ha-iptv-manager/blob/main/examples/custom_sentences/en/iptv_manager.yaml) to `custom_sentences/en/iptv_manager.yaml` in your Home Assistant config folder, then restart Home Assistant.
> - To pick the right TV by voice, put each TV's media player (or its device) in the same **area** as the voice device in that room. Voice speaker setup: see [Voice speakers](#voice-speakers-home-assistant-voice-preview-edition-and-others).
>
> Details are in [Voice (Assist)](#voice-assist).

> **Remote card:** a dashboard remote with styles modelled on the onn, Fire TV, NVIDIA Shield, Roku and Apple TV remotes, a channel number pad, category and channel dropdowns, search, and playlist and IPTV app pickers. Add the TV in IPTV Manager first, then edit a dashboard → **Add card** → **IPTV Remote** and pick the TV's media player. There's no resource to add. Details are in [Dashboard remote](#dashboard-remote).

<p align="center"><img src="images/remote-styles.png" alt="The remote card's eight styles side by side: onn 4K, onn 4K Pro, Fire TV, Google TV Streamer, NVIDIA Shield, Roku, Apple TV 4K and Classic grid" width="100%"></p>

## Features

- **Two source types**: M3U/M3U8 URL, or Xtream Codes (server + username + password, via `player_api.php`)
- **Scheduled refresh** every 1 to 168 hours, or once a day at a time you pick, plus a *Refresh playlist* button and service
- **Offline cache**: the last good playlist is saved to `.storage`, so channels work after a restart even if the provider is down. A failed refresh keeps the old list.
- **Playlists and TVs set up separately**: add each provider once, add each TV once, then pick which playlists each TV can use
- **Per TV**: an *IPTV channel* dropdown, a *Channel group* select, *Next / Previous channel* buttons and, with several playlists, an *IPTV playlist* select, all on the TV's own device page
- **Services**: `play_channel` (by number or fuzzy name), `next_channel`, `previous_channel`, `refresh_playlist`, `search_channels` and `get_programs` (return results), `add_favorite` / `remove_favorite`
- **Favorites per TV**: star the channel playing on the remote card (or use `add_favorite`), tune favorites with one tap, and pick the *★ Favorites* channel group so the channel dropdown and next/previous only use your favorites
- **What's on now**: the current and next program of the channel playing, on the remote card and as attributes. Xtream playlists use the provider's guide; M3U playlists use an XMLTV guide (EPG URL), found automatically when the playlist names one ([details](#program-guide-for-m3u-playlists))
- **Subscription and login warnings** (Repairs): a *Fix* button when the provider refuses the login or the subscription has ended, and a warning a week before an Xtream subscription runs out. A *Subscription expires* sensor per Xtream playlist
- **Diagnostics download** for bug reports, with logins and playlist links removed
- **Watch time per TV**: minutes on IPTV today and minutes on the current channel, for limits and reminders
- **Per-user limits**: block adult channels or chosen groups, allow IPTV only at certain times, or set a daily limit, for chosen Home Assistant users (and voice speakers)
- **Follows the app** (reading the channel back: TvLok on Android TV ADB only; tuning works with every app): channel changes made with the TV's remote or the app's guide update the dropdown, now playing, watch time and the channel changed event
- **Channel changed event** (`iptv_manager_channel_changed`) with the TV, channel, playlist, how it was started and the Home Assistant user, for logs, notifications and limits
- **Several providers**: a TV can use several playlists: one is *active* (picked with its IPTV playlist select, on the remote card or with `set_active_playlist`), and channel numbers always come from the active playlist, so a TV is never tuned with another provider's numbers. The TV's IPTV app never changes when you switch.
- **Media browser**: *Media → IPTV → playlist → group → channel* plays on any player that accepts stream URLs
- **Voice**: an `IPTVPlayChannel` intent for Assist and AI conversation agents ("watch ESPN in the bedroom"), tuning the TV in the room you're in

## How the channel gets changed

The plugin picks the method from the media player's integration. You can override it in the options or on each `play_channel` call.

| Method | Used for (auto) | What happens |
|---|---|---|
| `stream` | Kodi, Chromecast, VLC, DLNA, Roku, Apple TV, browser players, anything else | `media_player.play_media` with the stream URL. Cast/DLNA get the proper MIME type. Roku opens it in its built-in player, Apple TV over AirPlay (see *Roku* and *Apple TV* below). |
| `channel_number` | Android TV players when the default app is an IPTV app (TvLok, TiviMate, etc.). Also Android TV Remote with no app set. | Opens the app if needed, then types the channel number, like using a remote's number pad. On ADB devices it sends `KEYCODE_x` key events. Apps that number channels inside each group (TiviMate, iMPlayer, Nobuffr) are tuned through their group list instead, and IPTV Deck by name (see [Known apps](#known-apps)). |
| `android_intent` | Android TV players when the default app is a video player (VLC, MX Player). Also ADB with no app set. | `am start -a VIEW -d <url>` opens the stream, targeted at the default app on ADB devices. Android TV Remote can't target an app, so Android chooses which app opens it. |

> **Roku:** channels play in Roku's built-in player (*Play on Roku*), which opens HLS (`.m3u8`), MP4 and MKV links but not MPEG-TS (`.ts`). For Xtream playlists the plugin asks the server for the HLS version of each channel automatically, on Roku players only. An M3U playlist needs `.m3u8` links. Roku can't type channel numbers, so tune by name (dropdowns, search, `play_channel`) or with channel up/down, which step through the playlist.

> **Apple TV (untested):** support is written from Home Assistant's Apple TV integration and hasn't been tried on a real Apple TV yet. Reports are welcome. IPTV apps on tvOS can't be controlled from outside, so channels are sent to the Apple TV over **AirPlay** and play in Apple's own player, not in an IPTV app. Pair the Apple TV integration including AirPlay. Like Roku, AirPlay needs HLS (`.m3u8`) or MP4: Xtream playlists are switched to HLS automatically, and an M3U playlist needs `.m3u8` links. The card's number pad and `play_channel` still tune by number or name; channel up/down steps through the playlist.

> **Channel numbers for `channel_number` mode:** the plugin uses `tvg-chno` from the M3U, or `num` from Xtream, and falls back to playlist position. Set your IPTV app to the same numbering. Apps that number channels 1, 2, 3 ... inside each group (iMPlayer, Nobuffr, TiviMate) are handled differently: see [Known apps](#known-apps).

## Install

**Marketplace (Home Assistant 2026.11 and newer):**

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=ptmuldoon&repository=ha-iptv-manager&category=integration)

Select the button above to open IPTV Manager in your Home Assistant's Marketplace, then select **Install**. Or add it by hand:

1. Go to *Settings → Marketplace* and select **Add from link** (top right).
2. Enter `ptmuldoon/ha-iptv-manager`, type *Integration*, and select **Add**.
3. Open **IPTV Manager**, select **Install**, and confirm the version.
4. Set it up from the screen that opens, or later from *Settings → Devices & services → Add integration → IPTV Manager*.

After installing, this button starts the setup:

[![Open your Home Assistant instance and start setting up IPTV Manager.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=iptv_manager)

Updates show up in the Marketplace when a new release is published. Restart Home Assistant after updating.

**Manual:** copy `custom_components/iptv_manager` from the [latest release](https://github.com/ptmuldoon/ha-iptv-manager/releases) to `custom_components/iptv_manager` in your Home Assistant config folder and restart Home Assistant.

Requires Home Assistant 2026.11 or newer for the Marketplace; a manual install works on 2025.3 or newer.

## Setup

IPTV Manager has two parts, each with its own button on its page (*Settings → Devices & services → IPTV Manager*):

- **Playlists** (**Add playlist**): where the channels come from: an M3U URL or an Xtream Codes login, how often it downloads, and which categories are shown.
- **TVs** (**Add TV**): the media players you control. Each TV has its IPTV app, volume device and play method, and a list of the playlists it can use.
- **Limits** (**Add limit**, optional): per-user rules such as blocked groups, allowed hours or a daily limit. See *Limits (per user)*.

Add the integration once (*Add integration → IPTV Manager*). It asks for your first playlist, then offers to add a TV straight away.

### Adding a playlist

1. Choose **M3U playlist URL** or **Xtream Codes login** and give the playlist a name. The login or URL is checked before saving.
2. **Playlist settings**:
   - **Update the playlist every**: hours between downloads (default 24)
   - **Or refresh once a day at** (optional): a time of day instead, for example 04:00, so a provider that renumbers channels does it while nobody is watching. Then the interval above isn't used.
   - **Download the full program guide (for voice search)** (Xtream playlists only, off by default): also downloads the provider's whole guide (`xmltv.php`), keeping only your visible categories, so voice can find shows and games by name. It can be big: about 190 MB per download for a provider with 41,000 channels, stored as a 27 MB cache.
   - **Update the program guide every** (M3U playlists, and Xtream with the full guide): hours between guide downloads (default 12; see [Program guide for M3U playlists](#program-guide-for-m3u-playlists))
   - **Live TV only**: skip `/movie/` and `/series/` entries (M3U only; Xtream always loads live streams)
   - **App identity (User-Agent)**: what the plugin calls itself when it talks to the provider (default `IPTVSmartersPlayer`, also on the first page). Many providers only answer IPTV apps; others get a redirect or a web page. If a login you know is good is refused, try another, e.g. `okhttp/4.12.0` or `TiviMate/5.1.6`.
3. **Channel filter**: which channels show up in the channel dropdowns, the card's search, next/previous, `play_channel` by name and the media browser. The filter belongs to the playlist, so every TV using it sees the same categories.
   - **Start from**: *All channels*, *US only* (categories starting with `USA` or `US`) or *US + 24/7 channels* (adds `24/7 | ...` categories). The default for new setups is US + 24/7. Once you've saved a checklist, *Keep my current category selection* is offered first so your own ticks aren't replaced.
   - **Hide adult (18+) categories**: on by default.
   - **Categories** (next page, under the playlist's ✎ once it has downloaded): a fold-out checklist of every category with its channel count, pre-ticked from the preset. NFHS Network and Flo Sports (thousands of event and high-school feeds) and adult categories start unticked. Ticked categories are listed first. Tick or untick anything, then submit.
   - Categories the provider adds later follow the preset you chose (and the adult setting), so a new US category shows up on its own with *US only*.
   - The full playlist is still downloaded and cached, so changing the filter takes effect without a new download. **Channel numbers never change**, and a typed number (number pad, `play_channel` with a number) reaches any channel, even a hidden one, because the IPTV app uses the provider's numbering.
   - Playlists set up before 0.6.0 show everything until a filter is saved under the playlist's ✎ → *Settings*. A 0.6.0 "also hide" list keeps working until you save the checklist.


**Changing a playlist later:** its ✎ on the IPTV Manager page offers *M3U playlist URL* (with the program guide link), *Xtream Codes login* (see *Changing provider or login* below) or *Settings* (name, refresh, user agent, channel filter and categories).

### Program guide for M3U playlists

Xtream playlists get what's on now and next from the provider automatically. An M3U playlist needs a **program guide** in XMLTV format (an `.xml` or `.xml.gz` link, often called an *EPG URL*):

- **Automatic:** many M3U files name their guide in their first line (`#EXTM3U url-tvg="…"` or `x-tvg-url="…"`). IPTV Manager uses it when you leave the guide field empty.
- **Your own:** enter it in **Program guide URL (optional)** when adding the playlist, or later under the playlist's ✎ → *M3U playlist URL*. Several guides can be separated with commas; the first one wins for a channel that's in more than one. The link is checked when you save.

How it works:
- The guide is downloaded in the background after the playlist loads, then on its own schedule: **Update the program guide every** in the playlist's settings (default 12 hours, 1 to 168). It keeps programs until the next download plus 18 hours (at least 30 hours), so a longer interval stores more. **Refresh playlist** (button or `refresh_playlist`) downloads the guide too. After a failure it tries again every hour, and a *program guide not loaded* warning shows in **Settings → Repairs** until it works. Channels keep working either way.
- Channels are matched to the guide by their `tvg-id` first, then by name (also ignoring a country prefix like `US:`, quality tags like `HD` or `720p`, and text in brackets). Channels the guide doesn't cover simply show no program info. How many matched is shown in the diagnostics download (the IPTV Manager page → ⋮ → *Download diagnostics*, under *programme_guide*).
- Large guides are fine: the file is read as it downloads and only the playlist's channels for the next day or so are kept, so a guide of hundreds of MB doesn't need that much memory. Expect a 5 MB guide to take a few seconds.
- Like the playlist link, the guide link often contains your login. It's never written to the log, and diagnostics leave it out.

### When a login or URL is refused

The setup and ✎ forms show the reason in brackets, and the Home Assistant log has a line starting with `Playlist source check failed` (logins are never written to the log):

- **redirect to ...: the server didn't accept this client**: the provider only answers some apps. Change *App identity (User-Agent)*.
- **HTTP ..., a web page / not an Xtream reply**: wrong server address (use just `http://host:port`, not a `get.php` link), or the provider wants another app identity.
- **Login rejected / Account status is ...**: the provider answered and refused the username or password, or the account has expired.
- **no answer in time / Cannot connect to host**: the server is down, or not reachable from Home Assistant.


### Connecting your TV device first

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

Compared with ADB (**apps that need ADB:** TiviMate, iMPlayer, Nobuffr and IPTV Deck; *Add TV* warns you if you pick one of them):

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

### Adding a TV

1. **Media player**: the players found in Home Assistant and how each would be controlled. Players that are already a TV aren't offered again.
2. **IPTV app** (Android TV players only): apps found on the player are listed first; likely IPTV apps are marked ✓.
   - *Android TV / Fire TV (ADB)* players list every app you've installed (`pm list packages -3`). Likely IPTV apps (TiviMate, TiviLok, TiviDeck, Nobuffr, iMPlayer and other names with a word starting *tivi*, *ott*, *xtream* and the like, or containing *iptv*) are marked ✓ and listed first. Big streaming apps (Paramount+ is `com.cbs.ott`, say) aren't.
   - *Android TV Remote* players (common on Google TV devices such as the onn 4K or Chromecast with Google TV) can't list installed apps, only the one that's open. Open your IPTV app on the TV, tick **Search again**, and submit.
   - If a search fails (ADB not connected, TV off, on the home screen), the step says why.
   - You can type any Android package name if your app isn't listed. To find an app's package name, open the app, then look at the player's `app_id` attribute in *Developer tools → States*.
   - **Name shown on the remote**: the label for the IPTV button on the remote card, e.g. `TvLok` for `com.tvlok.app`. Leave it empty to use the TV's name for the app, a known name, or a name made from the package.
   - **Wait after launching the app**: how long to give the app to start before sending the channel (default 6 s).
   - **Switching apps later:** on Android players the TV also gets an **IPTV app** select (`select.<tv>_iptv_app`) with the IPTV apps installed on the box. The remote card shows it as a dropdown before the playlist picker when the box has two or more IPTV apps. Picking one is the same as changing the app here: the play method goes back to `auto`, everything else stays, and IPTV Manager reloads. Use it on dashboards or in automations. Only TvLok's channel changes are followed (see the select's `apps` attribute, `follows_channel`).
3. **Volume and channel changes**:
   - **Volume device**: another media player, like the TV or soundbar, that gets the volume up, volume down and mute keys. Use this when the streaming box can't change the volume itself (for example an onn box on a TV whose volume is controlled by IR). Leave it empty to send volume keys to the player.
   - **How to change the channel**: `auto` is right for most setups.
4. **Playlists** (when you have two or more): tick the playlists this TV can use. With every playlist ticked, playlists you add later are included too.

Each TV gets, on its own device page: an **IPTV channel** dropdown, a **Channel group** select, **Next / Previous channel** buttons and, with two or more playlists, an **IPTV playlist** select.

**Changing a TV later:** its ✎ offers *Active playlist* (switches at once) or *Settings* (the IPTV app, volume, play method and playlists).

### Waking the TV (Wake-on-LAN)

**Usually nothing to set up.** When the box is off but Home Assistant can still reach it (its media player shows *off*, not *unavailable*), IPTV Manager switches it on before tuning, opening an app or pressing power on the remote card, the same as the power button on its remote. Most boxes then switch the TV on and to the right input over HDMI-CEC (*Anynet+* on Samsung, *SimpLink* on LG, *Bravia Sync* on Sony); if pressing power on the box's own remote turns your TV on, this works too. A TV that's still starting up can miss the box's "switch to me" message and come up on another input, so with the **Android TV (ADB)** integration IPTV Manager has the box send it again (HDMI-CEC *One Touch Play*) once the TV is on: a few seconds after the volume device reports it's on, or 10 seconds after the wake when there's no volume device. It's skipped when the TV has already switched to the box by itself, because some TVs (a Samsung here) stop answering HDMI-CEC after a second message.

Two optional TV settings (the TV's ✎ → *Settings*, on the *Volume and channel changes* page), both off unless you set them:

- **Wake-on-LAN MAC address:** for a box that drops off the network when asleep. When Home Assistant can't reach the box (deep sleep, ADB disconnected), or its integration can't switch it on, IPTV Manager sends a Wake-on-LAN packet first, waits up to 30 seconds for the box to come back, then switches it on. The form shows the MAC Home Assistant already knows for the box, so you can copy it. Many Android TV boxes only wake over **Ethernet**, not Wi-Fi. Check that Wake-on-LAN (or *Network standby*) is allowed in the box's settings, if it has the option.
- **Also switch on the volume device:** before tuning, the volume device (your TV or soundbar, chosen on the same page) is switched on if it's off. IPTV Manager uses its own *turn on* when its integration supports that, and otherwise sends Wake-on-LAN to the MAC Home Assistant knows for it (Samsung and LG TVs, for example). Use this only when the TV doesn't come on with the box over HDMI-CEC: if it does, leave this off. On a Samsung with Anynet+ on, waking it over the network as well was followed by its HDMI-CEC going silent, after which it ignored the box's power-off until it was unplugged.

The packet is sent by IPTV Manager itself, as a broadcast on your Home Assistant's network, so Home Assistant's own *Wake on LAN* integration isn't needed. It doesn't cross VLANs or subnets. Power **off** isn't changed: the power key still sends the box's own power key.

### Several playlists on one TV

- **Active playlist:** each TV uses one playlist at a time for its channel list, search, number pad, `play_channel`, next/previous and dropdowns. Switch it with the TV's **IPTV playlist** select, the **playlist picker** at the top of the remote card, the TV's ✎ → *Active playlist*, or the `iptv_manager.set_active_playlist` action. Tuning a channel from another playlist (`play_channel` with `playlist:`) also makes it active. The choice is kept across restarts. Switching resets the channel group to *All channels*.
- **IPTV playlist select:** `select.<tv>_iptv_playlist`, with one option per playlist. Use it on dashboards, in automations (trigger on its state, or `select.select_option`) and with Assist. It always matches the card's picker.
- **The IPTV app stays the same:** the app, launch delay and play method belong to the TV, whichever playlist is active. Load each provider in that app.
- **Names:** set a playlist's name when you add it, or change it under its ✎ → *Settings*. Entity IDs don't change when you rename.

```yaml
action: iptv_manager.set_active_playlist
data:
  entity_id: media_player.living_room_onn_4k
  playlist: Provider B
```

### Playlist links for your IPTV apps

IPTV Manager can hand its copy of each playlist to your IPTV apps as an M3U link, with a guide (XMLTV) link. Apps that read it get exactly IPTV Manager's channel list: the same groups in the same order, each channel in the same place in its group, and the playlist numbers as channel numbers. Apps that tune by place in a group (TiviMate, Nobuffr, iMPlayer) then can't drift from IPTV Manager when the provider adds or removes channels.

Get the links with the **Get playlist links** action (Developer tools → Actions → `iptv_manager.get_playlist_links`, admins only). The first call turns them on:

```yaml
playlists:
  - playlist: My IPTV
    m3u: http://192.168.1.10:8123/api/iptv_manager/share/<secret>/playlist.m3u
    guide: http://192.168.1.10:8123/api/iptv_manager/share/<secret>/guide.xml
    guide_available: true
```

In the app, add a playlist by **M3U link** with the `m3u` link (and the `guide` link as its EPG, if the app doesn't pick it up from the playlist). Set the app to update the playlist on start or daily.

- **Only devices on your local network** get an answer; others get "403".
- **The files contain your provider's stream links, which hold your Xtream login.** Share the links only with your own devices. `new_links: true` makes new links (the old ones stop working); `turn_off: true` turns them off.
- The whole playlist is in the file, not just the groups shown in Home Assistant: apps count groups that way.
- Video still comes straight from the provider; only the channel list comes from Home Assistant. If Home Assistant is down, the app keeps the copy it has.
- The guide has what IPTV Manager keeps: titles and times for the channels Home Assistant shows, about 30 hours ahead. Without a guide (an Xtream playlist without *Full guide*, or an M3U playlist without a guide link) the guide link answers "404".

### Changing provider or login

A playlist's ✎ → *M3U playlist URL* or *Xtream Codes login* changes its source: a new M3U URL, or a new Xtream server, username or password. The URL or login is checked before saving.

- **Kept:** the playlist's entities and their IDs, its settings and the channel filter preset. TVs keep using it.
- **Same server and username** (e.g. a new password or stream format): leave the password empty to keep the saved one. The cached playlist and the category checklist are kept.
- **Another provider or account:** the old cached playlist is deleted, the new one downloads straight away, and the category checklist starts over from your preset. Review it under ✎ → *Settings*.
- Afterwards, check:
  - your IPTV app uses the same provider, so channel numbers match;
  - channel **names** used in automations, scripts or voice commands, which differ between providers.

### Upgrading from an older setup

Setups from before playlists and TVs were separated (one entry per playlist, TVs ticked inside each playlist) are converted automatically on the first start:

- every playlist entry becomes a playlist, and the oldest entry becomes **IPTV Manager**;
- every media player ticked in a playlist becomes a TV. Its IPTV app, launch delay and play method come from its oldest playlist; its volume device from the first playlist that had one; its playlists are the ones it was ticked in; its active playlist is kept;
- **entity IDs are kept**: the oldest playlist's channel dropdown, next/previous buttons and channel group select become the TV's, and each playlist keeps its refresh button and sensors. A TV's duplicate dropdowns and buttons from its other playlists are removed;
- the old entries are removed once IPTV Manager has started.

Make a Home Assistant backup before updating. Actions that used `config_entry_id` keep working for now (a warning is logged); use `playlist:` with the playlist's name instead. Anything that read the per-playlist channel dropdowns' `active` or `config_entry_id` attributes should use the TV's IPTV playlist select instead.

### Known apps

#### Which app works best

Ranked by how well each app works with IPTV Manager, from tests on an onn 4K Pro (Android TV ADB) with a ~41,000-channel Xtream playlist (December 2026):

| Rank | App | Tune time | Right channel? | Knows what's playing? | Watch out for |
|---|---|---|---|---|---|
| 1 | **TvLok** | ~1 s | Exact, by number | Yes, including changes made with the TV's own remote | An error box when it opens (an expired event, say) can swallow the number |
| 2 | **iMPlayer** | 12–48 s | Exact: opens the category, then checks the channel name on screen | Yes, by channel name (not yet checked live) | Slow, more so for categories far down its list |
| 3 | **Nobuffr** | ~40 s (last channel: one RIGHT press) | Exact: picks the group in its sidebar, checked on screen, then types the channel's place | No | Slow; plays one channel of the group on the way; can't tune while Nobuffr updates its data |
| 4 | **TiviMate** | ~13 s | Counts its way through the group list; can't be checked | No | Must be playing full screen; hiding or moving groups in TiviMate throws the count off |
| 5 | **IPTV Deck** | ~3 s | By name: unique names work, similar names can miss (US: ESPN opens US: ESPN 4K) | No | Its 4-digit number limit and loose name match can only be fixed in the app |

Apps tuned by playlist number (TvLok) need the same playlist numbers as IPTV Manager: if the provider renumbers channels, press **Refresh playlist** so both copies match.

| App | Package | How it's tuned |
|---|---|---|
| TvLok | `com.tvlok.app` | channel number. Tested on an onn 4K Pro. On Android TV (ADB), IPTV Manager also follows channel changes made in TvLok ([details](#following-channel-changes-made-in-the-app)) |
| TiviMate | `ar.tvplayer.tv` | group list, then channel. Tested on an onn 4K Pro (Android TV ADB), version 5.3.3. TiviMate numbers channels 1, 2, 3 ... inside each group, and its screen can't be read (no text over ADB, black screenshots), so IPTV Manager walks the group list by counting, without checking: from full-screen play LEFT twice (the group list), Home (its top), DOWN to the channel's group (the list has *Favorites* and *All channels* first, then the playlist's groups in the provider's order), RIGHT, the channel's place in the group, and OK. About 13 s, mostly waiting for TiviMate. It goes wrong when TiviMate isn't playing full screen when the tune starts (its guide or settings open), or when groups are hidden, moved or added in TiviMate's group list, because each of those shifts the count; groups hidden at the end of the list (adult groups, say) don't matter. Next/previous tune the same way. *Last channel* (voice) presses RIGHT once, TiviMate's own previous channel (about 2 s); after changing channels in TiviMate with its remote, that's TiviMate's previous channel, which IPTV Manager can't see. Android TV Remote can't do this: there TiviMate gets the playlist number, which it doesn't use |
| iMPlayer | `com.myiptvonline.implayer` | category, then channel. Tested on an onn 4K Pro (Android TV ADB). iMPlayer numbers channels 1, 2, 3 ... inside each category, so IPTV Manager opens the channel's category first, then picks the channel. See [iMPlayer](#implayer) |
| Nobuffr | `com.nobuffr.app` | group sidebar, then channel. Tested on an onn 4K Pro (Android TV ADB), after Nobuffr's 2026-12-10 update. Nobuffr now numbers channels 1, 2, 3 ... inside each group, and a number typed in its full-screen player opens that place in the group playing. IPTV Manager opens the guide (BACK) and the group sidebar (LEFT), reads which group is highlighted, moves to the channel's group and reads it again, then OK (the group's guide), OK (one of its channels plays), OK (full screen), checks that the player is showing, and types the channel's place in the group. About 40 s, mostly reading the screen. Because each step is checked, groups hidden or moved in Nobuffr are corrected for. It can't tune while Nobuffr updates its data (its screen can't be read then): wait and try again. *Last channel* presses RIGHT once, Nobuffr's own previous channel, the same as its remote. Nobuffr only records channels played from its guide, not ones whose number was typed, so after IPTV Manager's tunes that can be a different channel from the one IPTV Manager shows. IPTV Manager can't read back which channel Nobuffr plays (Nobuffr shows it only in its own web dashboard, which has no API) |
| IPTV Deck | `com.mistykuu.iptvdeck` | channel name. Tested on an onn 4K Pro (Android TV ADB), version 1.11.0. IPTV Manager asks IPTV Deck for each channel by its full name with Android's *play from search*, the request Google Assistant sends, because IPTV Deck's numbers can't be relied on: it takes at most 4 typed digits (16025 opens channel 5), and after a channel is opened by name its numbers count within that channel's category or search results. IPTV Deck picks its closest match: unique names land exactly (24/7: Star Wars Movies), but a name with close variants can land on one of them (US: ESPN opens US: ESPN 4K). Needs the Android TV (ADB) integration; with Android TV Remote the number is typed, so only channels up to 9999 work. IPTV Manager can't read back which channel IPTV Deck plays IPTV Deck plays the first channel whose name *starts with* the name asked for, going through the groups in the provider's order: "US: CNN" opens US: CNN, but "US: ESPN" opens "US: ESPN 4K" from a 4K group listed first. IPTV Manager predicts this from the playlist and logs a warning naming the channel IPTV Deck will probably open instead (on a ~41,000-channel playlist, 10 of 237 US sports and news channels). Only IPTV Deck can change which channel it picks |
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

### iMPlayer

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

## Entities

**Per playlist** (on the playlist's device):

| Entity | Purpose |
|---|---|
| `sensor.<playlist>_channels` | Channel count (attributes: group count, channels and groups shown by the channel filter, source, whether the last refresh worked) |
| `sensor.<playlist>_last_refresh` | When the playlist was last downloaded |
| `sensor.<playlist>_subscription_expires` | Xtream only: when the subscription ends (unknown if it never does). Attributes: `status`, `max_connections`, `active_connections`, `trial`. Filled in at the first download after installing. |
| `button.<playlist>_refresh_playlist` | Download the playlist now |

**Per TV** (on the TV's own device):

| Entity | Purpose |
|---|---|
| `select.<tv>_iptv_channel` | Pick a channel from the active playlist to tune the TV. Shows at most 500 channels, so pick a group first on big playlists. Its attributes (`media_player`, `iptv_app`, `playlist_id`, `playlist_name`, `playlists`, `channel_*`, `favorites`, `program_*`) feed the remote card. |
| `select.<tv>_channel_group` | Group of the active playlist for the channel dropdown and next/previous. *★ Favorites* limits both to the TV's favorites. Tuning a channel (card, dropdown, action, voice, or in the IPTV app) switches it to that channel's group, except next/previous (they stay in the group) and *★ Favorites* when the channel is a favorite. |
| `select.<tv>_iptv_playlist` | Active playlist (only with two or more playlists) |
| `select.<tv>_iptv_app` | The TV's IPTV app (Android players), from the IPTV apps installed on the box. ADB players list their apps, even asleep; Android TV Remote players only show the current app. Changing it saves the TV's settings and reloads IPTV Manager. Attributes: `apps` (`name`, `package`, `follows_channel`), `apps_listed`. |
| `button.<tv>_next_channel` / `_previous_channel` | Channel up / down |
| `sensor.<tv>_iptv_watch_time_today` | Minutes the TV spent on IPTV channels today. Resets at midnight, kept across restarts. Attribute `watching` |
| `sensor.<tv>_time_on_current_channel` | Minutes on the channel IPTV Manager last tuned; restarts at each channel change. Attributes `channel`, `watching` |

**IPTV channel attributes worth knowing** (for automations and templates):

- `channel_name`, `channel_number`, `channel_group`, `channel_logo`, `channel_favorite`: the channel IPTV Manager last tuned on this TV.
- `program_title`, `program_start`, `program_end`, `next_program_title`, `next_program_start`: what's on that channel now and next (Xtream playlists; empty when the provider has no guide for the channel). They update when the program changes.
- `favorites`: the TV's favorites in the active playlist, as `{name, number}`.

**How watch time is counted:** time counts while the TV's media player is on, IPTV Manager knows the channel (it tuned it), and the TV's IPTV app is the app in front (on players that report the open app). Opening Netflix or turning the TV off pauses it. On TVs that [follow the app](#following-channel-changes-made-in-the-app), changes made with the TV's remote are counted on the right channel (and an unknown channel becomes known). Elsewhere they aren't seen, so that time counts towards the last channel IPTV Manager tuned.

```yaml
# Turn the Family Room TV off after 3 hours of IPTV today
triggers:
  - trigger: numeric_state
    entity_id: sensor.family_room_tv_iptv_watch_time_today
    above: 180
actions:
  - action: media_player.turn_off
    target:
      entity_id: media_player.family_room_tv_adb
```


### Following channel changes made in the app

Changing channels works with TiviMate and the other IPTV apps (see [Known apps](#known-apps)). Reading the channel back from the app is different: only **TvLok** and **iMPlayer** report it, on **Android TV (ADB)** devices. TvLok logs the stream it plays; iMPlayer tells Android the channel's name (its media session), which IPTV Manager looks up exactly in the TV's playlists, so it needs the same channel names as the playlist (not yet checked live). There, IPTV Manager also notices channel changes you make in the app itself: with the TV's remote, the app's guide or its number pad. While the app is open, it asks the device every 15 seconds which stream the app last tuned, and looks up that stream in the TV's playlists. The channel dropdown, the remote card's now playing and program info, watch time and the channel changed event (`source: app`) then follow along.

- It's on by default. Turn it off in the TV's settings (✎ → *Settings* → *Follow channel changes made in the app*). The option only shows on TVs where it works.
- It needs an **Xtream** playlist (the stream id is in its links) and the playlist the app is playing in IPTV Manager.
- A channel counts once it has played for about 10 seconds, so flicking through channels doesn't log every one you pass. The change shows up 10 to 25 seconds after you switch.
- It reads the app's own Android log over ADB. The device filters the lines and removes the stream links (they contain your login) before anything is sent to Home Assistant.
- Limits can't stop a channel picked in the app, because it's already playing by then. Its watch time still counts.
- **Reading the channel back works with TvLok and iMPlayer only.** IPTV Manager still changes channels in TiviMate and the other apps as usual, but it can't see changes made inside them: they don't report the channel they play in a way IPTV Manager can read (TiviMate was checked: it logs nothing about channel changes and shows the channel only in its few-second banner. Nobuffr was checked too: it reports the channel only to its own web dashboard, which has no API, and its terms don't allow automated access). With those apps, and on Android TV Remote, Roku and Apple TV, IPTV Manager knows the channels it tuned itself.

**Checking IPTV Manager's own tunes (TvLok):** after typing a channel number, IPTV Manager waits up to 20 seconds for TvLok to report the stream it opened and compares it with the channel asked for:
- **The right channel:** nothing more happens.
- **Another channel:** the provider may have renumbered channels since the last refresh. The playlist is refreshed (at most every 10 minutes) and, if the channel has a new number, it's tuned once more by that number. If the number didn't change, a warning in the log says TvLok's own playlist may be out of date (refresh it in TvLok).
- **No channel at all:** usually the stream didn't start, or TvLok gives the channel its own number (see [App channel numbers](#app-channel-numbers)). It's noted in the log.

The last result is in the TV's diagnostics (`last_tune_check`).

### App channel numbers

Apps tuned by number (TvLok) normally use the playlist's numbers. Some let a channel carry **its own number** instead: in TvLok, a channel copied into a custom group can get a number like 206 for ESPN. TvLok then shows that number in its guide (*Channel: 2* in the channel's options), and typing the playlist number no longer opens the channel.

List those channels in the TV's settings (✎ → *Settings* → *App channel numbers*), one per line, with the channel's name (or its playlist number), `=` and the app's number:

```
US: ESPN = 206
US: ESPN 2 = 207
```

IPTV Manager then types the app's number for those channels and the playlist number for all others. Names match in any case; a name is safer than a playlist number, which can change when the provider renumbers. Apps that aren't tuned by number (iMPlayer, IPTV Deck) ignore the list.

### Favorites

Each TV has its own favorites, one list per playlist (channel names differ between providers). They're saved by channel name, so they survive the provider renumbering channels.

- **Add or remove:** the last entry of the card's **Favorites** dropdown (*☆ Add … to favorites* / *Remove …*, for the channel playing), the ☆ star in the card's now-playing box, or the `iptv_manager.add_favorite` / `remove_favorite` actions (with a channel name or number, or nothing for the channel playing).
- **Tune:** pick one in the card's **Favorites** dropdown (gold star; set `favorites_style: buttons` for a row of buttons instead), or pick from the channel dropdown with the *★ Favorites* group selected.
- **Small dropdown:** on big playlists, selecting *★ Favorites* in the *Channel group* select makes the channel dropdown short and next/previous step through your favorites only.
- A favorite that the provider removes or renames stops showing until a channel with that exact name is back.

### Limits (per user)

**+ Add limit** on the IPTV Manager page creates rules that are checked before IPTV Manager changes the channel. Each limit has:

- **Users:** the Home Assistant users it applies to. Changes they start count: the remote card, the channel dropdown, next/previous, actions and scripts they run, and voice on their phone.
- **Also voice commands without a user:** voice speakers (such as Home Assistant Voice) don't know who is talking. Tick this to cover them too, for everyone using them.
- **TVs:** which TVs; empty means all.
- **Rules**, any combination:
  - *Block adult channels* (18+, XXX, Adult categories);
  - *Blocked channel groups*, picked from your playlists' groups;
  - *Allowed from / until*, e.g. 07:00 until 21:00, or past midnight;
  - *Daily limit (minutes)*: 0 (the default) means unlimited. Otherwise no new channels once the TV's *IPTV watch time today* reaches it. That counts everyone's viewing on that TV.

A refused change shows its reason ("ESPN can't be watched: IPTV is allowed from 07:00 until 21:00 (Kids)") on the card, in the dropdown, or as Assist's reply. Next/previous skip channels in blocked groups. Each refusal fires **`iptv_manager_channel_blocked`** (`tv`, `channel`, `group`, `limit`, `reason`, `source`, `user_name`...) so you can be notified.

Limits only cover IPTV Manager. They don't stop the TV's own remote, the IPTV app's own channel list, or other apps. For a real lock, also use the IPTV app's parental PIN, or turn the TV off with an automation (for example when *IPTV watch time today* goes over the limit).

### Subscription and login warnings

IPTV Manager raises a **Repairs** issue (*Settings → System → Repairs*):

- **Login refused** or **subscription has ended**: the playlist keeps its last channel list, and the issue's **Fix** button asks for the new login (Xtream) or playlist link (M3U), checks it, saves it and downloads the playlist again.
- **Subscription ends soon** (Xtream): a warning 7 days before the end date the provider reports. It goes away by itself once the renewed date shows up at the next download.

## Dashboard remote

<p align="center"><img src="images/remote-styles.png" alt="The remote card's eight styles side by side: onn 4K, onn 4K Pro, Fire TV, Google TV Streamer, NVIDIA Shield, Roku, Apple TV 4K and Classic grid" width="100%"></p>

The integration includes a remote-control card. It loads automatically, so you don't need to add a dashboard resource. After installing or updating, refresh your browser (or restart the Companion app).

**Setting up the card:**

1. Add the TV in IPTV Manager first (*Add TV*). The card gets the channel list, IPTV app, volume device and playlists from that TV; on a media player that isn't a TV in IPTV Manager, only the remote keys work.
2. Refresh the browser (or restart the Companion app) once after installing or updating IPTV Manager, so the card's code loads.
3. Edit a dashboard → **Add card** → search **IPTV Remote**.
4. Pick the TV's **media player** as the entity: the same player you chose in *Add TV* (for an ADB device, the `media_player` from the Android TV integration).
5. Leave **Remote style** on `auto` to get the style that matches the device, or pick one.
6. Turn off what you don't need: now playing, number pad, category and channel dropdowns, search, playlist picker, IPTV app picker.

The card also works inside a pop-up (for example a Bubble Card pop-up): put it in the pop-up's stack like any other card.

If the card shows *Custom element doesn't exist: iptv-remote-card*, refresh the browser with the cache cleared (Ctrl+F5, or clear the Companion app's cache under *Settings → Companion app → Troubleshooting*).

Or in YAML:

```yaml
type: custom:iptv-remote-card
entity: media_player.living_room_onn_4k
style: auto        # auto | onn | onn_pro | firetv | streamer | appletv | shield | roku | classic
name: Living Room  # optional title
show_remote: true       # false: no remote, just now playing, favorites, dropdowns and search (a compact now-playing card)
show_now_playing: true  # the channel / open-app box (what's on now with a progress bar, what's next, a favorite star); false hides it
show_favorites: true    # the TV's favorite channels
favorites_style: dropdown  # dropdown (gold star; also adds/removes the channel playing) or buttons
show_numpad: false  # channel number pad (off by default: pick channels by name, dropdown or search)
show_dropdowns: true  # category and channel dropdowns (the TV's Channel group and IPTV channel selects)
show_search: true  # channel search box
show_playlist_picker: true  # playlist dropdown when the player is in several playlists
show_app_picker: true  # IPTV app dropdown when the box has several IPTV apps (switching reloads IPTV Manager)
hide_missing_apps: true     # hide app buttons for apps not installed on the device (ADB, Roku, Apple TV)
voice_button: assist  # assist: Home Assistant Assist for this TV; device: the box's own assistant (Google, Alexa); none: no voice key
assist_pipeline:      # optional Assist pipeline id (empty: your preferred pipeline)
assist_speak: true    # speak Assist's answer on the phone or tablet
transparent: false    # true: no card background or shadow (for a card inside a pop-up)
```

**Voice button (Assist for this TV).** The remote's mic key (assistant, voice or search, depending on the style) talks to **Home Assistant Assist** through your phone's or tablet's microphone. The request is sent as coming from this card's TV, so "watch ESPN" or "what's on" act on this TV, the way a Voice PE speaker picks the TV in its room. Anything else Assist understands works too ("turn off the family room lights").
- Press the mic key and speak. It stops by itself when you pause (or press it again). What was heard and Assist's answer show in a strip at the top of the card, and the answer is spoken on the phone (`assist_speak: false` to keep it silent).
- A follow-up within 5 minutes continues the conversation (for example answering "Which TV?").
- Browsers only allow the microphone on secure pages: the Home Assistant app, or Home Assistant over **https** (Nabu Casa or your own certificate). On a plain `http://` address, or without a microphone, the mic key opens a text box: type the request instead.
- It uses your preferred Assist pipeline (its speech-to-text and conversation agent), or the one set in `assist_pipeline`.
- The Classic grid style shows it as a wide *Ask Home Assistant* button under the playback keys.
- `voice_button: none` hides the voice key. `voice_button: device` sends the key to the box instead, opening its own assistant (Google Assistant, Alexa, Roku search), which listens through the real remote.

**Category and channel dropdowns** sit under the number pad, above search. *Category* lists *All channels*, *★ Favorites* and the categories visible in the active playlist (the ones ticked in the playlist's category filter). Picking one sets the TV's *Channel group*, so the device page and next/previous follow it too. Tuning a channel any other way than next/previous switches the category to that channel's group (*★ Favorites* stays when the channel is a favorite). *Channel* lists that category's channels and tunes the one you pick. A dropdown lists at most 500 channels (to keep Home Assistant's database small). For *All channels* or a category with more, it shows the first 500 and says how many there are, for example *Showing the first 500 of 2,000 channels in this category*; search, the number pad and favorites reach the rest. When the channel playing isn't in the list, the dropdown shows it as *Playing: …*.

**Styles** (layout and colors modelled on each remote, without brand logos):

| Style | Buttons |
|---|---|
| `onn` (onn 4K / Google TV) | White body with a black D-pad, in the style of the onn HD remote: power, input, assistant, settings, D-pad, back/home/guide, VOL and CH rockers, mute, black app buttons |
| `onn_pro` (onn 4K Pro) | Matched to the real remote: slate-blue body, power and star, profile / white mic key / settings, a white D-pad ring, back / white Home key / TV (guide), the blue *Free TV* pill (opens the IPTV app), +/− and channel rockers with a small mute key between, and white YouTube / Netflix / Disney+ / Paramount+ pills. The profile key sends `PROFILE_SWITCH` (Google TV profiles). |
| `firetv` (Fire TV Stick) | Voice, power, D-pad, back/home/menu, rewind/play/fast-forward, VOL and CH rockers, mute, guide, settings, app buttons |
| `streamer` (Google TV Streamer) | Light "porcelain" remote: D-pad, back/home, assistant, mute, VOL and CH rockers, favorite (star), app buttons, input, power |
| `appletv` (Apple TV 4K) | Silver Siri Remote: power top right, black clickpad (no OK label), Back (‹) and TV keys, Play/Pause above Mute beside a tall volume pill, app buttons. Picked by `auto` for players whose device mentions Apple. Keys and apps work on Apple TV players too (untested; see *Apple TV* above) |
| `shield` (NVIDIA SHIELD TV / Pro) | Black backlit 2019 SHIELD remote: power and settings (≡), navigation ring, back/home, fast-forward / play-pause / rewind beside voice and volume keys, an oval Netflix key, then IPTV and YouTube pills. Picked by `auto` for NVIDIA / SHIELD devices. The SHIELD runs Android TV, so every key works over ADB |
| `roku` (Roku) | Roku Voice Remote: power, back/home, purple D-pad and OK, instant replay / voice / options (✱), rewind / play-pause / fast-forward, volume and mute, app pills. Picked by `auto` for Roku devices and Roku TVs. Every key works on Roku players too (see below) |
| `classic` (not a device) | A full-width grid of rounded, icon-only buttons in your dashboard's colours, matching Bubble Card buttons: back/up/home, left/OK/right, VOL+/VOL- stacked, down/mute stacked, CH (page) up/down stacked, rewind/play/fast-forward, then app buttons with icons. Never picked by `auto`. |

`auto` picks *Fire TV* for Amazon devices, *Streamer* for a device whose model says "Streamer", *onn 4K Pro* when the model says "4K Pro", and *onn* for everything else. If auto picks the wrong one, set `style` yourself.

**onn 4K Pro notes:** reviews confirm the star button (top right), Back/Home under the D-pad with Guide to the right, the big blue button between the D-pad and volume, and the four app keys. Power top left and the voice/settings row follow the older onn remote this one is based on.

You can change what the two special buttons do:
```yaml
type: custom:iptv-remote-card
entity: media_player.living_room_onn_4k
style: onn_pro
star:                  # default: switch TV input, like the real star button
  key: TV_INPUT
big_button:            # default: open your default IPTV app
  name: TiviMate
# big_button: { name: "Guide", key: GUIDE }
# big_button: { name: "TiviDeck", app: com.example.tivideck }
```

**Next to the remote:**
- **Now playing**: channel logo, number, name and group (or the open app when the plugin didn't change the channel)
- **Number pad**: type `105` and it tunes after a short pause, or press ✓. This uses `play_channel`, so the IPTV app is opened first if needed.
- **Channel search**: type part of a name and tap a result to tune.

**Behaviour:**
- Holding the D-pad, volume or channel buttons repeats them.
- Holding **Back** for half a second sends a long press (Android TV players), which many IPTV apps use for "last channel". A quick tap is a normal Back.
- The highlighted app button opens your default IPTV app.
- Phones vibrate on button presses in the Companion app.

**How the keys reach the device:**
- **Android TV Remote**: through its `remote.*` entity (`remote.send_command`)
- **Android TV / Fire TV (ADB)**: as key events over ADB
- **Roku** (Roku integration): keys go to the Roku's `remote.*` entity (`up`, `select`, `back`, `home`, `replay`, `info`, `search`, `volume_up`, ...). Roku has no long press (a hold is a normal press), no number keys and no settings key. Channel up/down steps through the playlist. App buttons open Roku apps by name or numeric Roku app id (`app: "Netflix"` or `app: "12"`); the Android packages of YouTube, Netflix, Prime Video, Disney+, Paramount+, Plex, Emby, Hulu, Max, Peacock and Spotify are matched to the same apps on Roku. The IPTV-app button is hidden, since Android IPTV apps don't run on Roku.
- **Apple TV** (Apple TV integration, *untested*): keys go to the Apple TV's `remote.*` entity (`up`, `select`, `menu` for Back, `home` for the TV button, `play_pause`, `skip_forward`, `volume_up`, ...). Power wakes or sleeps it. Long press works on the D-pad, select, Back and TV. There are no number keys and no mute (set a volume device on the TV for mute). App buttons open Apple TV apps by name (`app: "Netflix"`); the same Android packages as for Roku are matched to the Apple TV apps of the same name, and buttons for apps the Apple TV doesn't have are hidden.
- **Other players**: volume, mute, play/pause and power use standard media player actions. Channel up/down steps through the playlist.
- **Volume device set on the TV**: volume up, volume down and mute go to that media player instead (`media_player.volume_up` / `volume_down` / `volume_mute`), from the card and from `iptv_manager.send_key`.

**Custom app buttons.** In the card editor, open **App button 1** to **4**: each replaces one of the style's app buttons with *The style's own*, a preset (the TV's IPTV app, YouTube, Netflix, Prime Video, Disney+, Paramount+, Hulu, YouTube TV, Tubi, Plex, Emby, Jellyfin, Kodi, VLC, MX Player), *Other app* (type its package) or *No button*. Each can have its own button text, or an icon instead of text. Presets are pills in the app's colour: Plex, Emby and Kodi show their icon from Home Assistant's icon set, the others their name (Home Assistant has no Jellyfin icon). Button text set for a slot shows the text instead of the preset's icon. Emby opens whichever Emby app the device has (`com.mb.android` or the Android TV build `tv.emby.embyatv`). With the Fire TV style, YouTube, Prime Video and Hulu use their Fire TV packages. The Jellyfin and Kodi packages, Emby's Android TV build and the Fire TV ones haven't been checked on a device yet.

In YAML, an `apps:` list replaces all of the style's buttons (the editor's slots are then not used); an entry can name a preset and change any part of it:
```yaml
apps:
  - preset: plex
  - preset: jellyfin
    name: Movies             # button text
  - preset: kodi
    icon: mdi:kodi           # an icon instead of the text
  - name: IPTV               # no app → opens the playlist's default IPTV app
```

Or spell each button out:
```yaml
type: custom:iptv-remote-card
entity: media_player.living_room_onn_4k
apps:
  - name: TiviMate
    app: ar.tvplayer.tv
  - name: TiviDeck
    app: com.example.tivideck   # copy the app_id from Developer tools → States
  - name: YouTube
    app: com.google.android.youtube.tv
    icon: mdi:youtube        # optional; shown instead of the text
  - name: IPTV               # no app → opens the playlist's default IPTV app
```

**Apps that aren't installed are hidden.** On players connected with the Android TV (ADB) integration, the card asks the device which apps it has (cached for 6 hours); Roku and Apple TV report their apps themselves. The card hides the buttons for missing ones, both a style's default apps and your own `apps:` list. The IPTV app button always stays. When the list can't be read (device asleep, ADB off, other player types), every button is shown. Turn it off with `hide_missing_apps: false`. Leave `apps:` out to get each style's default buttons.

**Services the card uses** (you can call them from automations and scripts too):
```yaml
action: iptv_manager.send_key
data:
  entity_id: media_player.living_room_onn_4k
  key: DPAD_CENTER   # any Android key name: HOME, BACK, GUIDE, CHANNEL_UP, MEDIA_PLAY_PAUSE, 5, ...
  hold: false        # true = long press (Android TV only), e.g. BACK -> last channel
---
action: iptv_manager.launch_app
data:
  entity_id: media_player.living_room_onn_4k
  app: ar.tvplayer.tv   # leave out to open the default IPTV app
---
action: iptv_manager.add_favorite      # or remove_favorite
data:
  entity_id: media_player.living_room_onn_4k
  channel: ESPN   # leave out for the channel playing now
```

**What's on** (Xtream playlists, or M3U playlists with a guide):
```yaml
action: iptv_manager.get_programs
data:
  channel: ESPN
response_variable: guide
# guide.programs = [{title, start, end}, ...] (now, then next)
```

### Now playing card

The remote card with `show_remote: false` is a ready-made version of this: now playing with a progress bar, favorites, the dropdowns and search. Or use a standard Markdown card that shows the channel playing, with its logo, the program on now (until when) and what's next, so there's nothing to install: edit a dashboard → **Add card** → **Markdown**, switch to the code editor and paste this. Replace the entity with your TV's **IPTV channel** select (on the TV's device page).

```yaml
type: markdown
title: Now playing
content: >-
  {% set e = 'select.iptv_living_room_shield_channel' %}
  {% set name = state_attr(e, 'channel_name') %}
  {% if name %}
  {% set logo = state_attr(e, 'channel_logo') %}
  {% if logo %}<img src="{{ logo }}" width="56" align="right">{% endif %}
  **{{ state_attr(e, 'channel_number') }} · {{ name }}**

  {% set now = state_attr(e, 'program_title') %}
  {% if now %}
  ▶ **{{ now }}**
  {%- set end = state_attr(e, 'program_end') %}
  {%- if end %} · until {{ as_timestamp(end) | timestamp_custom('%-I:%M %p') }}{% endif %}

  {% set nxt = state_attr(e, 'next_program_title') %}
  {% if nxt %}
  ⏭ Next: {{ nxt }}
  {%- set ns = state_attr(e, 'next_program_start') %}
  {%- if ns %} · {{ as_timestamp(ns) | timestamp_custom('%-I:%M %p') }}{% endif %}
  {% endif %}
  {% else %}
  _No program info for this channel_
  {% endif %}
  {% else %}
  _Nothing playing from IPTV Manager_
  {% endif %}
```

- It updates by itself when the channel or program changes, including channel changes made in the app on TVs that [follow the app](#following-channel-changes-made-in-the-app).
- Program info comes from the active playlist's guide: the provider's for Xtream, or the [XMLTV guide](#program-guide-for-m3u-playlists) for M3U. Channels the guide doesn't cover show *No program info for this channel*.
- For 24-hour times, change `'%-I:%M %p'` to `'%H:%M'` (twice).
- To show it only while the TV is on, add a visibility condition to the card:
  ```yaml
  visibility:
    - condition: state
      entity: media_player.living_room_shield
      state_not: ["off", "standby", "unavailable"]
  ```

## Event: channel changed

Every time IPTV Manager tunes a TV, it fires the **`iptv_manager_channel_changed`** event. That covers the remote card, `play_channel`, the channel dropdown, next/previous, channel up/down and voice. Use it in automations for logs, notifications or limits.

| Field | Example | Meaning |
|---|---|---|
| `entity_id` | `media_player.family_room_tv_adb` | The TV's media player |
| `tv` | `Family Room TV` | The TV's name in IPTV Manager |
| `channel`, `number`, `group` | `US: ESPN`, `17132`, `USA \| Sports` | The channel tuned |
| `playlist`, `playlist_id` | `<playlist name>` | The TV's active playlist |
| `previous_channel` | `US: CNN` | The channel before (empty if IPTV Manager didn't know) |
| `source` | `action`, `dropdown`, `next_previous`, `voice`, `app` | How it was started. `action` is `play_channel`, which the remote card and scripts use. `app` is a change made in the IPTV app itself (see [Following channel changes made in the app](#following-channel-changes-made-in-the-app)) |
| `user_id`, `user_name` | `Pat` | The Home Assistant user who started it (empty for automations and the TV's own remote) |

The event carries the caller's context, so the Logbook and automation traces show which user or automation it came from.

On TVs that [follow the app](#following-channel-changes-made-in-the-app), changes made with the TV's remote or the app's guide fire it too, with `source: app` and no user. Elsewhere it only sees channel changes IPTV Manager makes itself.

**Examples:**

```yaml
# Notify when someone tunes a channel in an adult or late-night group
triggers:
  - trigger: event
    event_type: iptv_manager_channel_changed
conditions:
  - "{{ 'adult' in (trigger.event.data.group or '') | lower }}"
actions:
  - action: notify.mobile_app_your_phone
    data:
      message: >-
        {{ trigger.event.data.user_name or 'Someone' }} put {{ trigger.event.data.channel }}
        on {{ trigger.event.data.tv }}
```

```yaml
# Write every channel change to the Logbook, with who started it
triggers:
  - trigger: event
    event_type: iptv_manager_channel_changed
actions:
  - action: logbook.log
    data:
      name: "{{ trigger.event.data.tv }}"
      message: >-
        {{ trigger.event.data.number }} {{ trigger.event.data.channel }} via {{ trigger.event.data.source }}
        {{ ('by ' ~ trigger.event.data.user_name) if trigger.event.data.user_name else '' }}
```

## Voice (Assist)

IPTV Manager adds these intents:

- **`IPTVPlayChannel`**: "watch ESPN", "put on channel 205", "switch to Sky Sports in the bedroom", and "watch ESPN on <playlist name>" (or "… on the <playlist name> playlist") to take the channel from that playlist, which then becomes the TV's active playlist.
- **`IPTVLastChannel`**: "go back to the last channel", "last channel", "switch back", "flip back in the family room". Returns to the channel watched before this one, like a remote's *Last* button; saying it again returns to where you were. It also counts channels changed in the IPTV app itself, works across playlists (the old playlist becomes active again), and is remembered across restarts (by name and number, never the link). Plain "go back" works too, unless another of your sentence files already uses it (for example for the previous song); then say "go back to the last channel".
- **`IPTVWhatsOn`**: "what's on ESPN", "what's on channel 205", "what's on the TV" / "what am I watching" (the channel playing now), with an optional room. Assist answers from the program guide: "US: ESPN is showing Monday Night Football until 11:15 PM, then SportsCenter". Decorative tags such as ᴸᶦᵛᵉ and emoji are left out of the spoken answer. When the TV is off, or another app is open instead of the IPTV app, "what's on the TV" says so ("Family Room TV is on Prime Video", "Family Room TV is off") rather than naming the last IPTV channel.
- **`IPTVFindProgram`**: "what channel is the Maple Leafs game on?", "when is Monday Night Football on?", "where can I watch the Maple Leafs game?". Assist searches the program guide and only answers, it doesn't change the channel: "NHL Hockey: Maple Leafs at Bruins is on MSG now, until 9:30 PM" or "… starts at 7:00 PM on MSG". It searches the TV's active playlist first, then its other playlists (or just the one you name: "… on the <playlist name> playlist"). Needs a full guide, like guide search below.
- **`IPTVSetPlaylist`**: "use the <playlist name> playlist", "switch to the <playlist name> playlist in the bedroom", "change the playlist to <playlist name>", and "next playlist" / "switch to the other playlist" / "change the playlist" to move to the TV's next playlist.

- **AI conversation agents** (OpenAI, Anthropic, Google and others with *Control Home Assistant* turned on) can use it straight away; there's nothing to set up.
- **Home Assistant's built-in Assist agent** needs the sentences: copy [`examples/custom_sentences/en/iptv_manager.yaml`](https://github.com/ptmuldoon/ha-iptv-manager/blob/main/examples/custom_sentences/en/iptv_manager.yaml) into your config folder as `custom_sentences/en/iptv_manager.yaml`, then restart Home Assistant (or run the `conversation.reload` action).

How it works:

- **Shows and games:** "put on the Toronto Maple Leafs game", "watch Monday Night Football". IPTV Manager looks for the channel in this order: a channel number; a channel named exactly what you said ("ESPN", "Toronto Maple Leafs"); then the **program guide**, by title, tuned when the program is on now (or starts within 15 minutes); then a **24/7 channel** of that show ("put on Big Bang Theory" finds "24/7: The Big Bang Theory" when no station is airing it); then channel names. Say **"24/7"** to go straight to the 24/7 channel: "put on 24/7 Big Bang Theory" (also understood as "24-7", "247" or "twenty four seven"). 24/7 channels (names starting with *24/7*) are left out of the guide search, because their reruns would otherwise answer for live shows: "Monday Night Football" is also a *How I Met Your Mother* episode. A program on now (or starting within 15 minutes) is tuned and Assist says "Putting on NHL Hockey: Maple Leafs at Bruins on MSG". One that starts later isn't tuned (unless the show has a 24/7 channel); Assist says when and where ("Maple Leafs Live starts Tuesday at 12:00 PM on MSG Western New York"). Words like *game*, *match* and *show* at the end are ignored. Say team names in full: "Bills" alone also matches unrelated titles. Guide search needs a full guide: M3U playlists with a [program guide](#program-guide-for-m3u-playlists), or Xtream playlists with **Download the full program guide** switched on.
- **Channel:** any name in the TV's active playlist, found with the same ranking as the channel search ("espn" finds "US: ESPN HD" before "NCAAF 01: ESPN"), or a channel number. "The" and a trailing "channel" are dropped if needed ("the golf channel" finds "Golf").
- **Which TV:** the TV you name ("watch ESPN on the bar TV", "what's on the Roku TV"); otherwise the one in the room you name ("in the bedroom"); otherwise the TV in the same area as the voice device you're talking to; otherwise the only TV. A TV's room is its media player's area (or its device's area).
  - **Naming a TV:** any words of its name in IPTV Manager, with or without "TV": "the bar TV", "the projector" and "basement bar TV" all find *Basement Bar TV* / *Basement Projector TV*. Words that fit several TVs ("basement TV") pick by room instead. A channel with exactly the spoken name wins unless you say "TV".
  - **Several TVs in one room:** the one that's on. When none or more than one is on, Assist asks which, naming them. With several TVs and no room, Assist asks too.
- **Playlist:** said by its name in IPTV Manager (capitals don't matter; "the" and a trailing "playlist" are fine). Only the TV's own playlists count. The playlist sentences need the word *playlist*, so they're never mistaken for a channel. Switching playlist doesn't change the app on the TV, which needs the same provider loaded.
- **Reply:** Assist says the channel it actually tuned ("Switching Family Room TV to US: ESPN HD") or the playlist now in use, so a wrong match is easy to spot. When something doesn't work it says why ("I couldn't find Golf in <playlist name>", "Family Room TV has no playlist called Backup").
- **Your own sentences win:** custom sentences with a fixed list of channel names (for example "watch ESPN" mapped to an exact channel) are preferred over the wildcard. Keep those for channels where you want a specific feed, and let IPTV Manager catch the rest. Name your own lists something other than `iptv_channel`, `iptv_channel_number` and `iptv_playlist`.
- Speech-to-text can mishear unusual channel names. If a name keeps going wrong, add it to your own sentence list, or say the channel number.

### Voice speakers (Home Assistant Voice Preview Edition and others)

1. **Install the sentence file** above, if you use Home Assistant's built-in agent.
2. **Pick the assistant:** on the speaker's device page (*Settings → Devices & services → ESPHome → your speaker*), set **Assistant** to the voice assistant you use (*Settings → Voice assistants*).
3. **Put the speaker in the TV's area:** give the speaker the same **area** as the TV's media player, for example *Family Room*. Then "watch ESPN" tunes the TV in that room without naming it. A speaker in a room with no TV needs the room said: "watch ESPN in the family room".
4. **Try it:** "watch BBC News", "switch to channel 205". The speaker answers with the channel it tuned.

**Which conversation agent?**

- **Home Assistant (built-in agent):** recommended for TV control. It's quick, uses the sentence file, and needs no other setting.
- **An AI agent** (OpenAI, Anthropic, Google, Ollama...): turn on **Control Home Assistant** in the agent's settings, or it can talk but can't tune the TV. In the voice assistant, keep **Prefer handling commands locally** on. The built-in agent then handles "watch ESPN" straight from the sentence file, and the AI only answers what the sentences don't match (for example "what's on ESPN right now?").
- **Limits for voice speakers:** a speaker doesn't know who is talking, so a user's limit doesn't apply to it. Tick *Also voice commands without a user* in a limit to cover speakers (see *Limits (per user)*).

### Other languages

IPTV Manager is in English for now: the settings screens and the voice commands and replies. Both are set up for translation, and contributions from native speakers are welcome:

- **Settings screens:** a translation is a copy of `strings.json` saved as `translations/<language>.json` (for example `es.json`), with the text translated. Home Assistant shows English for anything a translation leaves out.
- **Voice:** the filler words ("the", "channel", "playlist", "on") and the spoken replies for each language are kept in one table in `voice_text.py`, and the sentences go in `examples/custom_sentences/<language>/iptv_manager.yaml`. Assist uses the language of your voice assistant; anything a language doesn't have yet is answered in English.

To offer or ask for a language, open a [translation issue](https://github.com/ptmuldoon/ha-iptv-manager/issues/new?template=translation.yml) or send a pull request.

## Examples

**Tune by name or number**
```yaml
action: iptv_manager.play_channel
data:
  entity_id: media_player.living_room_shield
  channel: "ESPN"        # or 105
```
A name picks the best match among the channels your filter shows, the same order as the card's search: the exact name, then the name without its provider tag ("US: ESPN" for `ESPN`), then names starting with it as a whole word ("ESPN 2", not "ESPN+ 01: ..."), then names starting with it, containing it, or containing all its words. In a tie a TV channel beats a radio one (a name starting with "Radio", or a radio or SiriusXM category), then playlist order.

**Force a method for one call** (e.g. send the URL to Kodi even if auto picked something else)
```yaml
action: iptv_manager.play_channel
data:
  entity_id: media_player.kodi
  channel: "BBC One"
  group: "UK"
  method: stream
```

**Use a different app for one call**
```yaml
action: iptv_manager.play_channel
data:
  entity_id: media_player.bedroom_firetv
  channel: 105
  app: org.videolan.vlc   # or "none" to skip opening an app
```

**Voice / Assist:** built in; see *Voice (Assist)* above.

**Search from a script**
```yaml
action: iptv_manager.search_channels
data:
  query: "sports hd"
  limit: 10
response_variable: found
```
The response leaves out stream URLs, because Xtream URLs include your password.

**Dashboard card**
```yaml
type: entities
entities:
  - select.iptv_channel_group
  - select.iptv_living_room_shield_channel
  - button.iptv_living_room_shield_previous_channel
  - button.iptv_living_room_shield_next_channel
```

## Notes

- Xtream stream URLs follow `http://server:port/live/<user>/<pass>/<stream_id>.<ts|m3u8>`. Choose **HLS** for Chromecast and browsers, and **MPEG-TS** for Kodi/VLC.
- Very large playlists (50k+ entries) are parsed off the event loop. Only counts are stored in entity attributes, so the recorder database stays small.
- Apart from [TvLok on ADB devices](#following-channel-changes-made-in-the-app), the plugin only knows what it played itself. If you change channels with the TV remote, the dropdown, now playing and program info won't follow.
- Program info comes from the provider's Xtream guide (`get_short_epg`), asked for the channel playing only and cached until the program ends. M3U playlists use an XMLTV guide (see [Program guide for M3U playlists](#program-guide-for-m3u-playlists)).
- Debug logging:
  ```yaml
  logger:
    logs:
      custom_components.iptv_manager: debug
  ```
