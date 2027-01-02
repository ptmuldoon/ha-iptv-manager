# Entities, actions and events

For dashboards, automations and scripts.

[Back to the README](../README.md)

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
| `select.<tv>_iptv_app` | The TV's IPTV app (Android players), from the IPTV apps and video players (VLC, MX Player, Just Player, Kodi) installed on the box. ADB players list their apps, even asleep; Android TV Remote players only show the current app. Changing it saves the TV's settings and reloads IPTV Manager. Attributes: `apps` (`name`, `package`, `follows_channel`), `apps_listed`. |
| `button.<tv>_next_channel` / `_previous_channel` | Channel up / down |
| `sensor.<tv>_iptv_watch_time_today` | Minutes the TV spent on IPTV channels today. Resets at midnight, kept across restarts. Attribute `watching` |
| `sensor.<tv>_time_on_current_channel` | Minutes on the channel IPTV Manager last tuned; restarts at each channel change. Attributes `channel`, `watching` |

**IPTV channel attributes worth knowing** (for automations and templates):

- `channel_name`, `channel_number`, `channel_group`, `channel_logo`, `channel_favorite`: the channel IPTV Manager last tuned on this TV.
- `program_title`, `program_start`, `program_end`, `next_program_title`, `next_program_start`: what's on that channel now and next (Xtream playlists; empty when the provider has no guide for the channel). They update when the program changes.
- `favorites`: the TV's favorites in the active playlist, as `{name, number}`.

**How watch time is counted:** time counts while the TV's media player is on, IPTV Manager knows the channel (it tuned it), and the TV's IPTV app is the app in front (on players that report the open app). Opening Netflix or turning the TV off pauses it. On TVs that [follow the app](apps.md#following-channel-changes-made-in-the-app), changes made with the TV's remote are counted on the right channel (and an unknown channel becomes known). Elsewhere they aren't seen, so that time counts towards the last channel IPTV Manager tuned.

```yaml
# Turn the Living Room TV off after 3 hours of IPTV today
triggers:
  - trigger: numeric_state
    entity_id: sensor.living_room_tv_iptv_watch_time_today
    above: 180
actions:
  - action: media_player.turn_off
    target:
      entity_id: media_player.living_room_tv
```

## Event: channel changed

Every time IPTV Manager tunes a TV, it fires the **`iptv_manager_channel_changed`** event. That covers the remote card, `play_channel`, the channel dropdown, next/previous, channel up/down and voice. Use it in automations for logs, notifications or limits.

| Field | Example | Meaning |
|---|---|---|
| `entity_id` | `media_player.living_room_tv` | The TV's media player |
| `tv` | `Living Room TV` | The TV's name in IPTV Manager |
| `channel`, `number`, `group` | `US: ESPN`, `36132`, `USA \| Sports` | The channel tuned |
| `playlist`, `playlist_id` | `<playlist name>` | The TV's active playlist |
| `previous_channel` | `US: CNN` | The channel before (empty if IPTV Manager didn't know) |
| `source` | `action`, `dropdown`, `next_previous`, `voice`, `app` | How it was started. `action` is `play_channel`, which the remote card and scripts use. `app` is a change made in the IPTV app itself (see [Following channel changes made in the app](apps.md#following-channel-changes-made-in-the-app)) |
| `user_id`, `user_name` | `Pat` | The Home Assistant user who started it (empty for automations and the TV's own remote) |

The event carries the caller's context, so the Logbook and automation traces show which user or automation it came from.

On TVs that [follow the app](apps.md#following-channel-changes-made-in-the-app), changes made with the TV's remote or the app's guide fire it too, with `source: app` and no user. Elsewhere it only sees channel changes IPTV Manager makes itself.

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

## Event: tune at start

When a [tune at start](playlists.md#guide-tab-iptv-manager-page) set in the guide comes due, IPTV Manager fires **`iptv_manager_tune_at_start`** after trying it (the channel change itself also fires `iptv_manager_channel_changed`, with `source: action`).

| Field | Example | Meaning |
|---|---|---|
| `entity_id` | `media_player.living_room_tv` | The TV (with a TV group: its lead TV) |
| `tv_group` | `01JX...` | The TV group's id, or empty |
| `target` | `Loft TVs` | The TV's or the TV group's name |
| `channel`, `title`, `start` | `US: Sports Net Metro`, `Hawks Hockey`, `1767225600` | The channel, the program and its start (Unix time) |
| `ok` | `true` | Whether the channel changed |
| `error` | `Living Room TV is off ...` | Why not (empty when `ok`) |

```yaml
# Tell me when a tune at start didn't work
triggers:
  - trigger: event
    event_type: iptv_manager_tune_at_start
    event_data:
      ok: false
actions:
  - action: notify.mobile_app_your_phone
    data:
      message: >-
        {{ trigger.event.data.target }} didn't change to {{ trigger.event.data.channel }}
        for {{ trigger.event.data.title }}: {{ trigger.event.data.error }}
```

## Event: channel down

When a tune is stopped because the channel isn't working at the provider ([Channels that are down](playlists.md#channels-that-are-down)), IPTV Manager fires **`iptv_manager_channel_down`**.

| Field | Example | Meaning |
|---|---|---|
| `entity_id`, `tv` | `media_player.living_room_tv`, `Living Room TV` | The TV that wasn't tuned |
| `channel`, `number`, `group` | `US: ESPN`, `206`, `USA \| Sports` | The channel |
| `playlist`, `playlist_id` | `My IPTV`, `01JX...` | Its playlist |
| `reason` | `not found (HTTP 404)` | What the provider answered |
| `similar` | `["US: ESPN FHD"]` | Similar channels that weren't found down lately |
| `source`, `user_id` | `voice`, `a1b2...` | What started the change, and the Home Assistant user |

```yaml
# Tell me when a channel was down
triggers:
  - trigger: event
    event_type: iptv_manager_channel_down
actions:
  - action: notify.mobile_app_your_phone
    data:
      message: >-
        {{ trigger.event.data.channel }} isn't working ({{ trigger.event.data.reason }}).
        {% if trigger.event.data.similar %}Try {{ trigger.event.data.similar | join(' or ') }}.{% endif %}
```

## Event: reminder

When a [Remind me](playlists.md#guide-tab-iptv-manager-page) set in the guide comes due, IPTV Manager sends the notification and fires **`iptv_manager_reminder`**.

| Field | Example | Meaning |
|---|---|---|
| `entity_id`, `tv_group`, `target` | `media_player.living_room_tv`, empty, `Living Room TV` | The TV (or TV group) it was set from: where the phone's *Play* button tunes |
| `channel`, `number`, `title`, `start` | `US: Sports Net Metro`, `36130`, `Hawks Hockey`, `1767225600` | The program |
| `before` | `5` | Minutes before the start |
| `sent_to` | `["mobile_app_pats_phone"]` | Where it went (`persistent_notification` when there's no phone) |
| `error` | | Why it couldn't be sent, if so |

The event's context carries the user who set it.

```yaml
# Also say it on the living room speaker
triggers:
  - trigger: event
    event_type: iptv_manager_reminder
actions:
  - action: tts.speak
    target:
      entity_id: tts.home_assistant_cloud
    data:
      media_player_entity_id: media_player.living_room_speaker
      message: "{{ trigger.event.data.title }} starts soon on {{ trigger.event.data.channel }}."
```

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

**Voice / Assist:** built in; see [Voice (Assist)](voice.md).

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
- Apart from [TvLok, iMPlayer, Waveo, TiviMate 6.0 and Nuvio + IPTV on ADB devices](apps.md#following-channel-changes-made-in-the-app), the plugin only knows what it played itself. If you change channels with the TV remote, the dropdown, now playing and program info won't follow.
- Program info comes from the provider's Xtream guide (`get_short_epg`), asked for the channel playing only and cached until the program ends. M3U playlists use an XMLTV guide (see [Program guide for M3U playlists](playlists.md#program-guide-for-m3u-playlists)).
- Debug logging:
  ```yaml
  logger:
    logs:
      custom_components.iptv_manager: debug
  ```
