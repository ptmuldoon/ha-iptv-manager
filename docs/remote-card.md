# Dashboard remote card

[Back to the README](../README.md)

<p align="center"><img src="../images/remote-styles.png" alt="The remote card's eight styles side by side: onn 4K, onn 4K Pro, Fire TV, Google TV Streamer, NVIDIA Shield, Roku, Apple TV 4K and Classic grid" width="100%"></p>

The integration includes a remote-control card. It loads automatically, so you don't need to add a dashboard resource. For a program guide on a dashboard there's also the [guide card](playlists.md#guide-card-dashboards); the remote card's now playing strip sits well above it. A whole dashboard built from both cards, ready to copy: [TV control dashboard](dashboard.md). After installing or updating, refresh your browser (or restart the Companion app).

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
show_app_picker: true  # IPTV app dropdown when the box has several IPTV apps or video players (switching reloads IPTV Manager)
hide_missing_apps: true     # hide app buttons for apps not installed on the device (ADB, Roku, Apple TV)
voice_button: assist  # assist: Home Assistant Assist for this TV; device: the box's own assistant (Google, Alexa); none: no voice key
assist_pipeline:      # optional Assist pipeline id (empty: your preferred pipeline)
assist_speak: true    # speak Assist's answer on the phone or tablet
transparent: false    # true: no card background or shadow (for a card inside a pop-up)
tvs:                  # optional: other TVs that change channel together with this one
  - media_player.loft_lounge_tv
tv_group: Loft TVs  # optional: or a TV group (see TV groups)
```

With `tvs` or `tv_group`, channel changes on the card go to every TV at once: the channel dropdown, favorites, number pad, search results and channel up/down. Back, Home, the D-pad, volume, power and app buttons stay on the card's own `entity`. A line under the title says which TVs follow.

**Voice button (Assist for this TV).** The remote's mic key (assistant, voice or search, depending on the style) talks to **Home Assistant Assist** through your phone's or tablet's microphone. The request is sent as coming from this card's TV, so "watch ESPN" or "what's on" act on this TV, the way a Voice PE speaker picks the TV in its room. Anything else Assist understands works too ("turn off the living room lights").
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
| `appletv` (Apple TV 4K) | Silver Siri Remote: power top right, black clickpad (no OK label), Back (‹) and TV keys, Play/Pause above Mute beside a tall volume pill, app buttons. Picked by `auto` for players whose device mentions Apple. Keys and apps work on Apple TV players too (untested; see the *Apple TV* note in [Connecting devices](devices.md#how-the-channel-gets-changed)) |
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

## Now playing card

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

- It updates by itself when the channel or program changes, including channel changes made in the app on TVs that [follow the app](apps.md#following-channel-changes-made-in-the-app).
- Program info comes from the active playlist's guide: the provider's for Xtream, or the [XMLTV guide](playlists.md#program-guide-for-m3u-playlists) for M3U. Channels the guide doesn't cover show *No program info for this channel*.
- For 24-hour times, change `'%-I:%M %p'` to `'%H:%M'` (twice).
- To show it only while the TV is on, add a visibility condition to the card:
  ```yaml
  visibility:
    - condition: state
      entity: media_player.living_room_shield
      state_not: ["off", "standby", "unavailable"]
  ```
