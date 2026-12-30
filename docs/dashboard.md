# A TV control dashboard

[Back to the README](../README.md)

A dashboard just for the TVs: what's playing and the guide at the top of each room, with the remotes folded away underneath until you need them, and a full-screen guide for a tablet. It uses only IPTV Manager's two cards ([remote card](remote-card.md) and [guide card](playlists.md#guide-card-dashboards)) plus one card from HACS to fold the remotes.

<p align="center"><img src="../images/guide.png" alt="A room view of the dashboard: what's playing on the TV above the guide card, with channel logos, favorite stars and a red line at the current time" width="100%"></p>

## What's in it

| View | What it shows |
|---|---|
| **Living Room** (one TV) | *What's playing* (the remote card with only its now playing strip), the guide card under it, and the full remote in a folded **Remote** section on the side. |
| **Loft** (three TVs and a [TV group](tvs.md#tv-groups-several-tvs-at-once)) | A now playing strip per TV side by side, one guide card whose TV picker offers the three TVs and the *Loft TVs* group, then two folded sections: **Remote: all loft TVs** (channel changes go to the whole group) and **Remotes: each TV**. |
| **Guide** (panel view) | A full-screen guide for a wall tablet: a strip per TV across the top, then the guide card for every TV, 4 hours wide. |

## Before you start

- **IPTV Manager** set up with your TVs. Both cards load on their own; there's no dashboard resource to add.
- **[Expander Card](https://github.com/MelleD/lovelace-expander-card)** from HACS (*HACS → search "Expander Card" → Download*, then refresh the browser). It makes the folding *Remote* sections. Don't want it? Replace each `custom:expander-card` block with the card inside its `cards:` list; the remote is then always open.
- **Your entity IDs**: the examples use `media_player.living_room_tv`, `media_player.loft_lounge_tv`, `media_player.loft_projector_tv` and `media_player.loft_roku_tv`. Use the media players you added as TVs in IPTV Manager (*Settings → Devices & services → IPTV Manager*, or the TVs tab on the IPTV Manager page).
- **A TV group** for the Loft view's group remote: `tv_group: Loft TVs` is the group's name (or another name) from *+ Add TV group*. No group? Leave out the **Remote: all loft TVs** section.

## Create it

1. *Settings → Dashboards → + Add dashboard → New dashboard from scratch*. Title **TV Control**, icon `mdi:remote-tv`, then **Create**.
2. Open the new dashboard, press the pencil (*Edit dashboard*), then the three dots → **Raw configuration editor**.
3. Replace everything with the YAML below, change the entity IDs, names and group to yours, and **Save**.

Fewer TVs? Delete the views or cards you don't need: each view stands on its own. One TV in a room: copy the Living Room view. More TVs: add another now playing strip (`columns: 4` puts three in a row on a wide screen) and add the TV to the guide card's `tvs`.

## The YAML

```yaml
title: TV Control
views:
  - title: Living Room
    path: living-room
    icon: mdi:sofa
    type: sections
    max_columns: 4
    sections:
      - type: grid
        column_span: 4
        cards:
          - type: heading
            heading: What's playing
            icon: mdi:television-play
          - type: custom:iptv-remote-card
            entity: media_player.living_room_tv
            style: auto
            show_remote: false
            show_now_playing: true
            show_favorites: false
            show_dropdowns: false
            show_search: false
            show_playlist_picker: false
            show_app_picker: false
            name: Living Room TV
            grid_options:
              columns: full
          - type: heading
            heading: Guide
            icon: mdi:television-guide
          - type: custom:iptv-guide-card
            entity: media_player.living_room_tv
            height: 560px
            grid_options:
              columns: full
      - type: grid
        column_span: 1
        cards:
          - type: custom:expander-card
            title: Remote
            expanded: false
            cards:
              - type: custom:iptv-remote-card
                entity: media_player.living_room_tv
                style: auto
                show_now_playing: false
                show_numpad: false
                show_search: true
            grid_options:
              columns: full
  - title: Loft
    path: loft
    icon: mdi:stairs-up
    type: sections
    max_columns: 4
    sections:
      - type: grid
        column_span: 4
        cards:
          - type: heading
            heading: What's playing
            icon: mdi:television-play
          - type: custom:iptv-remote-card
            entity: media_player.loft_lounge_tv
            style: auto
            show_remote: false
            show_now_playing: true
            show_favorites: false
            show_dropdowns: false
            show_search: false
            show_playlist_picker: false
            show_app_picker: false
            name: Lounge
            grid_options:
              columns: 4
          - type: custom:iptv-remote-card
            entity: media_player.loft_projector_tv
            style: auto
            show_remote: false
            show_now_playing: true
            show_favorites: false
            show_dropdowns: false
            show_search: false
            show_playlist_picker: false
            show_app_picker: false
            name: Projector
            grid_options:
              columns: 4
          - type: custom:iptv-remote-card
            entity: media_player.loft_roku_tv
            style: auto
            show_remote: false
            show_now_playing: true
            show_favorites: false
            show_dropdowns: false
            show_search: false
            show_playlist_picker: false
            show_app_picker: false
            name: Roku
            grid_options:
              columns: 4
          - type: heading
            heading: Guide
            icon: mdi:television-guide
          - type: custom:iptv-guide-card
            entity: media_player.loft_lounge_tv
            tvs:
              - media_player.loft_lounge_tv
              - media_player.loft_projector_tv
              - media_player.loft_roku_tv
            height: 560px
            grid_options:
              columns: full
      - type: grid
        column_span: 1
        cards:
          - type: custom:expander-card
            title: "Remote: all loft TVs"
            expanded: false
            cards:
              - type: custom:iptv-remote-card
                entity: media_player.loft_projector_tv
                style: auto
                show_now_playing: false
                show_numpad: false
                show_search: true
                tv_group: Loft TVs
                name: Loft TVs
            grid_options:
              columns: full
      - type: grid
        column_span: 3
        cards:
          - type: custom:expander-card
            title: "Remotes: each TV"
            expanded: false
            cards:
              - type: grid
                columns: 3
                square: false
                cards:
                  - type: custom:iptv-remote-card
                    entity: media_player.loft_lounge_tv
                    style: auto
                    show_now_playing: false
                    show_numpad: false
                    show_search: true
                  - type: custom:iptv-remote-card
                    entity: media_player.loft_projector_tv
                    style: auto
                    show_now_playing: false
                    show_numpad: false
                    show_search: true
                  - type: custom:iptv-remote-card
                    entity: media_player.loft_roku_tv
                    style: auto
                    show_now_playing: false
                    show_numpad: false
                    show_search: true
            grid_options:
              columns: full
  - title: Guide
    path: guide
    icon: mdi:television-guide
    type: panel
    cards:
      - type: vertical-stack
        cards:
          - type: grid
            columns: 4
            square: false
            cards:
              - type: custom:iptv-remote-card
                entity: media_player.living_room_tv
                style: auto
                show_remote: false
                show_now_playing: true
                show_favorites: false
                show_dropdowns: false
                show_search: false
                show_playlist_picker: false
                show_app_picker: false
                name: Living Room
              - type: custom:iptv-remote-card
                entity: media_player.loft_lounge_tv
                style: auto
                show_remote: false
                show_now_playing: true
                show_favorites: false
                show_dropdowns: false
                show_search: false
                show_playlist_picker: false
                show_app_picker: false
                name: Lounge
              - type: custom:iptv-remote-card
                entity: media_player.loft_projector_tv
                style: auto
                show_remote: false
                show_now_playing: true
                show_favorites: false
                show_dropdowns: false
                show_search: false
                show_playlist_picker: false
                show_app_picker: false
                name: Projector
              - type: custom:iptv-remote-card
                entity: media_player.loft_roku_tv
                style: auto
                show_remote: false
                show_now_playing: true
                show_favorites: false
                show_dropdowns: false
                show_search: false
                show_playlist_picker: false
                show_app_picker: false
                name: Roku
          - type: custom:iptv-guide-card
            entity: media_player.living_room_tv
            hours: 4
            tvs:
              - media_player.living_room_tv
              - media_player.loft_lounge_tv
              - media_player.loft_projector_tv
              - media_player.loft_roku_tv
```

## Tips

- **Start the guide on the group:** add `tv_group: Loft TVs` to the Loft guide card, so *Play* changes all three TVs without picking the group first.
- **Guide height:** `height: 560px` makes the channel list scroll inside the card with the time row kept on top. Leave it out to let the card grow with the page.
- **Who can use it:** everyone signed in. A person's [limits](tvs.md#limits-per-user) apply to the guide and to every channel change.
- **Wall tablet:** the Guide view works well in kiosk mode; the *Play* pop-up asks before anything changes on a TV.
