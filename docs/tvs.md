# TVs

Adding a TV, waking it, several playlists per TV, TV groups, favorites and per-user limits.

[Back to the README](../README.md)

## Adding a TV

1. **Media player**: the players found in Home Assistant and how each would be controlled. Players that are already a TV aren't offered again.
2. **IPTV app** (Android TV players only): apps found on the player are listed first; likely IPTV apps are marked ✓.
   - *Android TV / Fire TV (ADB)* players list every app you've installed (`pm list packages -3`). Likely IPTV apps (TiviMate, TiviLok, TiviDeck, Nobuffr, iMPlayer, Waveo, Nuvio + IPTV and other names with a word starting *tivi*, *ott*, *xtream* and the like, or containing *iptv*) are marked ✓ and listed first. Big streaming apps (Paramount+ is `com.cbs.ott`, say) aren't.
   - *Android TV Remote* players (common on Google TV devices such as the onn 4K or Chromecast with Google TV) can't list installed apps, only the one that's open. Open your IPTV app on the TV, tick **Search again**, and submit.
   - If a search fails (ADB not connected, TV off, on the home screen), the step says why.
   - You can type any Android package name if your app isn't listed. To find an app's package name, open the app, then look at the player's `app_id` attribute in *Developer tools → States*.
   - **Name shown on the remote**: the label for the IPTV button on the remote card, e.g. `TvLok` for `com.tvlok.app`. Leave it empty to use the TV's name for the app, a known name, or a name made from the package.
   - **Wait after launching the app**: how long to give the app to start before sending the channel (default 6 s).
   - **Switching apps later:** on Android players the TV also gets an **IPTV app** select (`select.<tv>_iptv_app`) with the IPTV apps installed on the box, then the video players installed on it (VLC, MX Player, Just Player, Kodi), which get the stream link. The remote card shows it as a dropdown before the playlist picker when the box has two or more IPTV apps. Picking one is the same as changing the app here: the play method goes back to `auto`, everything else stays, and IPTV Manager reloads. Use it on dashboards or in automations. Only TvLok's channel changes are followed (see the select's `apps` attribute, `follows_channel`).
3. **Volume and channel changes**:
   - **Volume device**: another media player, like the TV or soundbar, that gets the volume up, volume down and mute keys. Use this when the streaming box can't change the volume itself (for example an onn box on a TV whose volume is controlled by IR). Leave it empty to send volume keys to the player.
   - **How to change the channel**: `auto` is right for most setups.
4. **Playlists** (when you have two or more): tick the playlists this TV can use. With every playlist ticked, playlists you add later are included too.

Each TV gets, on its own device page: an **IPTV channel** dropdown, a **Channel group** select, **Next / Previous channel** buttons and, with two or more playlists, an **IPTV playlist** select.

**Changing a TV later:** its ✎ offers *Active playlist* (switches at once) or *Settings* (the IPTV app, volume, play method and playlists).

## TVs tab (IPTV Manager page)

The **TVs** tab of the IPTV Manager page in the sidebar (admins only) shows a card per TV, refreshed every 10 seconds while it's open:

- **Status:** on / off / unavailable, the IPTV app (or the other app in front, e.g. *YouTube in front*), and *changing channel...* while IPTV Manager tunes it.
- **Playing:** the channel, its number and category. Kept across Home Assistant restarts: it's shown again once the TV is on with the IPTV app in front. If the channel was changed in the app while Home Assistant was down, and the app no longer reports that change, the old channel shows until the next one. *Channel not known yet* means IPTV Manager hasn't seen a channel on this TV.
- **Setup:** app, IPTV Manager playlist, whether changes made in the app (and the app's playlist) are followed, the last tune check (orange when the app played something else), watch time today, favorites count and TV groups.
- **Quick actions:** play a channel (type a name or number, then *Play*), *Last channel*, *Ch −* / *Ch +* (within the TV's category), and a playlist switch for TVs with several playlists. They run the same actions as your dashboards and automations (`play_channel`, `last_channel`, `previous_channel` / `next_channel`, `set_active_playlist`), so limits and wake-up apply as usual. They change the real TV straight away.
- **Playlist warning:** when the app was last seen playing a channel of another of the TV's playlists than the one IPTV Manager uses, an orange box says so, with a *Use <playlist>* button. Typed channel numbers only fit the playlist loaded in the app. See [Follow the app's playlist](#follow-the-apps-playlist).
- **Settings** opens the IPTV Manager integration page, where each TV's ✎ changes its app, playlists and wake-up.

## Waking the TV (Wake-on-LAN)

**Usually nothing to set up.** When the box is off but Home Assistant can still reach it (its media player shows *off*, not *unavailable*), IPTV Manager switches it on before tuning, opening an app or pressing power on the remote card, the same as the power button on its remote. Most boxes then switch the TV on and to the right input over HDMI-CEC (*Anynet+* on Samsung, *SimpLink* on LG, *Bravia Sync* on Sony); if pressing power on the box's own remote turns your TV on, this works too. A TV that's still starting up can miss the box's "switch to me" message and come up on another input, so with the **Android TV (ADB)** integration IPTV Manager has the box send it again (HDMI-CEC *One Touch Play*) once the TV is on: a few seconds after the volume device reports it's on, or 10 seconds after the wake when there's no volume device. It's skipped when the TV has already switched to the box by itself, because some TVs (a Samsung here) stop answering HDMI-CEC after a second message.

Two optional TV settings (the TV's ✎ → *Settings*, on the *Volume and channel changes* page), both off unless you set them:

- **Wake-on-LAN MAC address:** for a box that drops off the network when asleep. When Home Assistant can't reach the box (deep sleep, ADB disconnected), or its integration can't switch it on, IPTV Manager sends a Wake-on-LAN packet first, waits up to 30 seconds for the box to come back, then switches it on. The form shows the MAC Home Assistant already knows for the box, so you can copy it. Many Android TV boxes only wake over **Ethernet**, not Wi-Fi. Check that Wake-on-LAN (or *Network standby*) is allowed in the box's settings, if it has the option.
- **Also switch on the volume device:** before tuning, the volume device (your TV or soundbar, chosen on the same page) is switched on if it's off. IPTV Manager uses its own *turn on* when its integration supports that, and otherwise sends Wake-on-LAN to the MAC Home Assistant knows for it (Samsung and LG TVs, for example). Use this only when the TV doesn't come on with the box over HDMI-CEC: if it does, leave this off. On a Samsung with Anynet+ on, waking it over the network as well was followed by its HDMI-CEC going silent, after which it ignored the box's power-off until it was unplugged.

The packet is sent by IPTV Manager itself, as a broadcast on your Home Assistant's network, so Home Assistant's own *Wake on LAN* integration isn't needed. It doesn't cross VLANs or subnets. Power **off** isn't changed: the power key still sends the box's own power key.

## Several playlists on one TV

- **Active playlist:** each TV uses one playlist at a time for its channel list, search, number pad, `play_channel`, next/previous and dropdowns. Switch it with the TV's **IPTV playlist** select, the **playlist picker** at the top of the remote card, the TV's ✎ → *Active playlist*, or the `iptv_manager.set_active_playlist` action. Tuning a channel from another playlist (`play_channel` with `playlist:`) also makes it active. The choice is kept across restarts. Switching resets the channel group to *All channels*.
- **IPTV playlist select:** `select.<tv>_iptv_playlist`, with one option per playlist. Use it on dashboards, in automations (trigger on its state, or `select.select_option`) and with Assist. It always matches the card's picker.
- **The IPTV app stays the same:** the app, launch delay and play method belong to the TV, whichever playlist is active. Load each provider in that app.
- **Follow the app's playlist:** see below.
- **Names:** set a playlist's name when you add it, or change it under its ✎ → *Settings*. Entity IDs don't change when you rename.

```yaml
action: iptv_manager.set_active_playlist
data:
  entity_id: media_player.living_room_onn_4k
  playlist: Provider B
```

### Follow the app's playlist

Apps that tune by typed channel number (such as TvLok) can only open channels of the playlist loaded in the app. If IPTV Manager uses *Provider A* for the TV while the app plays *Provider B*, a typed number means another channel, or nothing.

With **Follow the app's playlist** on (TV ✎ → *Settings*, shown when the TV follows the app and has two or more playlists; on by default):

- When the app is seen playing a channel of another of the TV's playlists (it changed channel by itself, or right after a tune), IPTV Manager switches the TV to that playlist and logs it.
- A channel asked for from the other playlist is tuned from the app's playlist instead: the same name, else the closest name. If that playlist has nothing like it, it's tuned as asked, with a warning in the log.
- A playlist you pick yourself (dropdown, card, action, voice, settings) wins until the app is next seen on another one.
- Apps that open a stream link or a channel id (VLC, MX Player, IPTV Deck, Nuvio) aren't affected: they play from any playlist.

Off: nothing is switched or translated; the TVs tab shows the warning and the log names the app's playlist when a tune doesn't show.

IPTV Manager knows the app's playlist only from the channels the app plays (TvLok logs each one's stream id). It can't read the app's playlist setting, so after switching the playlist inside the app, the next channel it plays tells IPTV Manager.

## TV groups (several TVs at once)

Change the channel on several TVs together, for example every TV in the loft on movie night. The TVs start at the same moment; each one tunes with its own IPTV app and method, so one with a slow app (or one that's off and has to wake up) doesn't hold up the others. They finish when their own apps do, so pictures may be a few seconds apart.

- **Without a group:** give `play_channel`, `next_channel`, `previous_channel`, `last_channel` or `send_key` several TVs in `entity_id`.
- **+ Add TV group** on the IPTV Manager page: a name (for example *Loft TVs*), two or more TVs, and optional other names separated by commas (*upstairs, movie night*). Use the name (or another name) as `tv_group` in actions, on the remote card and by voice. The [guide](playlists.md#guide-tab-iptv-manager-page) lists the groups in its TV picker, so a program can be played on the whole group. The TVs don't need the same IPTV app. When they have no playlist in common, the setup says so and still lets you save the group.
- **Which channel each TV gets:** the channel is looked up on the first TV (the first in `entity_id`, else the group's first TV) in its active playlist. Each other TV gets the same channel from its own active playlist: the same channel when it uses the same playlist, otherwise the channel with the same name, else the closest name.
- **Next / previous** move the first TV through its channel group; the others go to the channel it picked, at the same time, so TVs on different categories don't drift apart. **Last channel** takes every TV to the first TV's last channel.
- **When one TV can't change** (the channel isn't in its playlist, a limit blocks it, it's unreachable), the others still change. The action's error, or Assist's reply, names the TV and the reason ("Changed Loft Lounge TV. Not changed: Loft Roku TV: ...").
- Limits still apply per TV and per user, and each TV fires its own `iptv_manager_channel_changed` event.

```yaml
action: iptv_manager.play_channel
data:
  tv_group: Loft TVs
  channel: ESPN
```

```yaml
action: iptv_manager.next_channel
data:
  entity_id:
    - media_player.loft_lounge_tv
    - media_player.loft_projector
```

On the remote card, `tvs:` (a list of TVs) or `tv_group:` makes channel changes go to the other TVs too ([card options](remote-card.md)). By voice: "watch ESPN on all the loft TVs", "on the loft TVs", "on every TV", "on Loft TVs" (a group by name), and "go back on all the TVs".

## Favorites

Each TV has its own favorites, one list per playlist (channel names differ between providers). They're saved by channel name, so they survive the provider renumbering channels.

- **Add or remove:** the last entry of the card's **Favorites** dropdown (*☆ Add … to favorites* / *Remove …*, for the channel playing), the ☆ star in the card's now-playing box, or the `iptv_manager.add_favorite` / `remove_favorite` actions (with a channel name or number, or nothing for the channel playing).
- **Tune:** pick one in the card's **Favorites** dropdown (gold star; set `favorites_style: buttons` for a row of buttons instead), or pick from the channel dropdown with the *★ Favorites* group selected.
- **Small dropdown:** on big playlists, selecting *★ Favorites* in the *Channel group* select makes the channel dropdown short and next/previous step through your favorites only.
- A favorite that the provider removes or renames stops showing until a channel with that exact name is back.
- **Favorites tab** (the **IPTV Manager** page in the sidebar, admins only): pick a TV and, if it has several, a playlist. The list shows each favorite's place, category and number.
  - **Reorder** by dragging the handle, **remove** with ×, **add** by typing a name or a channel number in the search box (channels in hidden categories can be added too, and are marked).
  - Nothing changes until you press **Save** (above the list or at the bottom); **Undo** goes back to the saved list. Saving updates the remote card at once, no reload.
  - A favorite the playlist doesn't have right now is marked *Not in the playlist* and kept until you remove it.
  - **Copy the saved list to** another TV that uses the same playlist (it replaces that TV's list for that playlist, after asking).

## Limits (per user)

**+ Add limit** on the IPTV Manager page creates rules that are checked before IPTV Manager changes the channel. Each limit has:

- **Users:** the Home Assistant users it applies to. Changes they start count: the remote card, the channel dropdown, next/previous, actions and scripts they run, and voice on their phone. These are Home Assistant logins, not profiles on the TV (such as Google TV profiles) or in the IPTV app: IPTV Manager can't tell who is using the TV itself.
- **Also voice commands without a user:** voice speakers (such as Home Assistant Voice) don't know who is talking. Tick this to cover them too, for everyone using them.
- **TVs:** which TVs; empty means all.
- **Rules**, any combination:
  - *Block adult channels* (18+, XXX, Adult categories);
  - *Blocked channel groups*, picked from your playlists' groups;
  - *Allowed from / until*, e.g. 07:00 until 21:00, or past midnight;
  - *Daily limit (minutes)*: 0 (the default) means unlimited. Otherwise no new channels once the TV's *IPTV watch time today* reaches it. That counts everyone's viewing on that TV.

A refused change shows its reason ("ESPN can't be watched: IPTV is allowed from 07:00 until 21:00 (Kids)") on the card, in the dropdown, or as Assist's reply. Next/previous skip channels in blocked groups. Each refusal fires **`iptv_manager_channel_blocked`** (`tv`, `channel`, `group`, `limit`, `reason`, `source`, `user_name`...) so you can be notified.

Limits only cover IPTV Manager. They don't stop the TV's own remote, the IPTV app's own channel list, or other apps. For a real lock, also use the IPTV app's parental PIN, or turn the TV off with an automation (for example when *IPTV watch time today* goes over the limit).

## Upgrading from an older setup

Setups from before playlists and TVs were separated (one entry per playlist, TVs ticked inside each playlist) are converted automatically on the first start:

- every playlist entry becomes a playlist, and the oldest entry becomes **IPTV Manager**;
- every media player ticked in a playlist becomes a TV. Its IPTV app, launch delay and play method come from its oldest playlist; its volume device from the first playlist that had one; its playlists are the ones it was ticked in; its active playlist is kept;
- **entity IDs are kept**: the oldest playlist's channel dropdown, next/previous buttons and channel group select become the TV's, and each playlist keeps its refresh button and sensors. A TV's duplicate dropdowns and buttons from its other playlists are removed;
- the old entries are removed once IPTV Manager has started.

Make a Home Assistant backup before updating. Actions that used `config_entry_id` keep working for now (a warning is logged); use `playlist:` with the playlist's name instead. Anything that read the per-playlist channel dropdowns' `active` or `config_entry_id` attributes should use the TV's IPTV playlist select instead.
