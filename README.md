<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="custom_components/iptv_manager/brand/dark_logo@2x.png">
    <img src="custom_components/iptv_manager/brand/logo@2x.png" alt="IPTV Manager" width="480">
  </picture>
</p>

# IPTV Manager for Home Assistant

Change IPTV channels on your TVs from Home Assistant: from a dashboard remote, by voice, or in automations. IPTV Manager loads your channel list from an **M3U link** or an **Xtream Codes login**, keeps it up to date, and tunes the IPTV app on your TV (or plays the stream directly on players such as Roku, Apple TV, Kodi or Chromecast).

> **Disclaimer:** IPTV Manager doesn't contain, host or distribute any media, channels, playlists or logins. It only reads a playlist or login that **you** enter, and sends remote-control commands to your own devices. You're responsible for making sure the IPTV service you use is legal where you live.

<p align="center"><img src="images/remote-styles.png" alt="The remote card's eight styles side by side: onn 4K, onn 4K Pro, Fire TV, Google TV Streamer, NVIDIA Shield, Roku, Apple TV 4K and Classic grid" width="100%"></p>

## Features

- **Dashboard remote card** in eight styles (onn, Fire TV, Shield, Roku, Apple TV and more), with now playing, favorites, channel search and a number pad
- **Voice**: "watch ESPN", "put on channel 205", "what's on ESPN?", "go back to the last channel", "watch ESPN on all the loft TVs"
- **Several TVs at once**: tune a group of TVs to the same channel together
- **Program guide** with channel logos, as a **guide card** for dashboards and a tab on the IPTV Manager page: a timeline of what's on per category or across all channels, find a channel or a program, see its description, tap to play on a TV or a whole TV group (now, or automatically when a program starts), and star channels to add them to favorites ([Guide](docs/playlists.md#guide-tab-iptv-manager-page))
- **What's on now and next**, from the provider's guide or an XMLTV guide
- **Favorites** and a **channel filter** per playlist (hide categories or adult channels), plus an **IPTV Manager sidebar page**: sort, show and hide categories (drag and drop or sort numbers); order, add, remove and copy each TV's favorites; see each TV's status with quick channel controls; and the program guide
- **Per-user limits** for chosen Home Assistant users (not profiles on the TV or in the IPTV app): blocked groups, allowed hours or a daily time limit
- **Watch time** sensors, a **channel changed** event, and actions for scripts
- **Several providers** per TV, each switchable from the card, a select or voice
- **Channels that are down** at the provider (off-air event feeds, broken channels) aren't tuned: you're told why, with a similar channel to try, and next/previous skip them
- **Saved channel list**: dropdowns, search and voice keep working after a restart or a failed refresh (the video itself always comes from your provider)
- **Subscription and login warnings** in Repairs
- **Media browser**: *Media → IPTV → playlist → group → channel* plays on any player that accepts stream links

<p align="center"><img src="images/guide.png" alt="The guide card on a dashboard: what's playing on the TV above a timeline of ESPN channels found with Find a channel, with channel logos, favorite stars and a red line at the current time" width="100%"></p>

## Supported devices

> **Beta:** tested on an **onn 4K Pro** with the Android TV (ADB) integration. Other devices are supported based on their Home Assistant integrations but haven't been tried on real hardware yet. If you try one, please send a [device report](https://github.com/ptmuldoon/ha-iptv-manager/issues/new?template=device_report.yml), good or bad.

| Device | Home Assistant integration | How channels are changed | Status |
|---|---|---|---|
| onn 4K Pro | Android TV (ADB) | Your IPTV app | Tested |
| Other Android TV / Google TV boxes, NVIDIA Shield, Fire TV | Android TV (ADB) | Your IPTV app | Should work, not tested |
| Android TV / Google TV devices | Android TV Remote | Your IPTV app (channel-number apps only) | Not tested |
| Roku, Apple TV | Roku, Apple TV | Built-in player | Not tested |
| Kodi, Chromecast, VLC, DLNA | their own integrations | Plays the stream | Not tested |

See [CHANGELOG.md](CHANGELOG.md) for what's in each version.

## Before you start

- **Home Assistant 2026.11 or newer** for the Marketplace (2025.3 or newer for a manual install).
- **The TV must already be in Home Assistant** through its own integration. IPTV Manager sends commands through that integration and never connects to devices itself.
- **Android boxes (Android TV, Google TV, Fire TV, Shield): use the Android TV (ADB) integration** where you can. It's needed for TiviMate, iMPlayer, Waveo, Nuvio + IPTV, Nobuffr and IPTV Deck. See [Connecting your TV device first](#connecting-your-tv-device-first).
- **Android boxes: set up the same playlist or Xtream login in your IPTV app.** IPTV Manager doesn't play the channel itself there. It opens your IPTV app and changes the channel the way you would with the remote, so the app needs the same channel list. Roku, Apple TV, Kodi and Chromecast don't need an app.

Nothing leaves your home apart from downloading your playlist and program guide from your provider.

## Install

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=ptmuldoon&repository=ha-iptv-manager&category=integration)

Select the button above, then **Install**. Or add it by hand: *Settings → Marketplace → Add from link* (top right), enter `ptmuldoon/ha-iptv-manager`, type *Integration*, then open **IPTV Manager** and **Install**.

**Manual:** copy `custom_components/iptv_manager` from the [latest release](https://github.com/ptmuldoon/ha-iptv-manager/releases) into your Home Assistant config folder's `custom_components` folder.

Restart Home Assistant after installing or updating.

## Quick start

[![Open your Home Assistant instance and start setting up IPTV Manager.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=iptv_manager)

1. **Add a playlist:** *Settings → Devices & services → Add integration → IPTV Manager*. Enter an M3U link or Xtream login, then pick which channel categories to show. ([Playlists](docs/playlists.md))
2. **Add a TV:** pick its media player and, on Android boxes, its IPTV app. Setup offers this right after the first playlist, and later there's **Add TV** on the IPTV Manager page. ([TVs](docs/tvs.md))
3. **Add the remote card:** edit a dashboard → **Add card** → **IPTV Remote**, and pick the TV's media player. There's no resource to add. Refresh the browser once after installing. ([Remote card](docs/remote-card.md))
4. **Optional: voice.** AI conversation agents work as they are. Home Assistant's built-in Assist needs one file: copy [`examples/custom_sentences/en/iptv_manager.yaml`](https://github.com/ptmuldoon/ha-iptv-manager/blob/main/examples/custom_sentences/en/iptv_manager.yaml) to `custom_sentences/en/` in your config folder and restart. ([Voice](docs/voice.md))

## Connecting your TV device first

A TV has to be a media player in Home Assistant before it can be added. For Android boxes, add the **Android TV** integration (ADB):

1. Give the box a fixed IP address (a DHCP reservation in your router).
2. Turn on developer mode: in the box's *About* settings, select **Build** (or the device name on Fire TV) 7 times.
3. In *Developer options*, turn on **USB debugging** / **Network debugging** (**ADB debugging** on Fire TV).
4. Add the **Android TV** integration with the box's IP address and accept the **Allow debugging?** prompt on the TV (*Always allow*).

Steps for NVIDIA Shield, Fire TV, Android TV Remote (no developer mode), Roku and Apple TV are in [Connecting devices](docs/devices.md).

## Which IPTV app works best

From tests on an onn 4K Pro (Android TV ADB) with a ~41,000-channel playlist (IPTV Deck and TvLok timed side by side through IPTV Manager, 2026-12-28):

| Rank | App | Tune time | Notes |
|---|---|---|---|
| 1 | **IPTV Deck** | ~2 s | Exact, opened from a link to the channel's stream id and checked (1.14 and later). Also follows channel changes made in IPTV Deck. Older versions: by name, and similar names can miss |
| 2 | **TvLok** | ~3 s | Exact, by channel number; the first tune after TvLok has to open can miss. Also follows channel changes made with the TV's own remote |
| 3 | **Nuvio + IPTV** | ~1–10 s | Exact, opened from a link to the channel and checked. Also follows channel changes made in Nuvio. A beta: with a very large playlist, quick channel changes can make it restart |
| 4 | **iMPlayer** | 12–48 s | Exact, checks the channel name on screen. Slower for categories far down its list |
| 5 | **Waveo** | 18–50 s | Exact, checked through the place and name Waveo reports. Also follows channel changes made in Waveo |
| 6 | **Nobuffr** | ~40 s | Exact, checked on screen. Can't tune while Nobuffr updates its data |
| 7 | **TiviMate** | ~13 s | Counts its way through the group list. Don't hide or move groups in TiviMate. Also follows channel changes made in TiviMate 6.0 (beta) and later |

Other apps that accept channel numbers (OTT Navigator, Sparkle TV, IPTV Smarters, Perfect Player) and video players (VLC, MX Player, Just Player, Kodi) work too. Details in [IPTV apps](docs/apps.md).

## Examples

```yaml
# Tune by name or number
action: iptv_manager.play_channel
data:
  entity_id: media_player.living_room_shield
  channel: ESPN        # or 105
```

```yaml
# Several TVs at once, using a TV group
action: iptv_manager.play_channel
data:
  tv_group: Loft TVs
  channel: ESPN
```

Also available: `next_channel`, `previous_channel`, `last_channel`, `search_channels`, `get_programs`, `check_channel`, `refresh_playlist`, `set_active_playlist`, `add_favorite`, `send_key` and `launch_app`. See [Entities, actions and events](docs/automations.md).

## Documentation

| Page | What's in it |
|---|---|
| [Playlists](docs/playlists.md) | M3U and Xtream setup, channel filter, program guide, the guide card and Guide tab, login errors, playlist links for your apps, changing provider |
| [TVs](docs/tvs.md) | Adding a TV, Wake-on-LAN, several playlists, TV groups, favorites, per-user limits, upgrading |
| [Connecting devices](docs/devices.md) | Android TV, Shield, Fire TV, Roku and Apple TV setup, and how each one is tuned |
| [IPTV apps](docs/apps.md) | Each app in detail, following channel changes made in the app, app channel numbers |
| [TV control dashboard](docs/dashboard.md) | A ready-made dashboard to copy: what's playing, the guide and folding remotes per room, plus a full-screen guide |
| [Remote card](docs/remote-card.md) | Card options, styles, voice button, custom app buttons, a now playing card (for the guide card, see [Playlists](docs/playlists.md#guide-card-dashboards)) |
| [Voice](docs/voice.md) | What you can say, how the TV is picked, voice speakers, other languages |
| [Entities, actions and events](docs/automations.md) | Entities, the channel changed event, action examples, notes and debug logging |

## Help and contributing

- **Bugs and device reports:** open an [issue](https://github.com/ptmuldoon/ha-iptv-manager/issues). A diagnostics download (IPTV Manager page → ⋮ → *Download diagnostics*) helps, and has logins and playlist links removed.
- **Translations** are welcome: see [Other languages](docs/voice.md#other-languages).
