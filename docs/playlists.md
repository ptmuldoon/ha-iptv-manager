# Playlists

Where the channels come from: adding an M3U link or Xtream login, the program guide, links for your IPTV apps and provider changes.

[Back to the README](../README.md)

## Adding a playlist

1. Choose **M3U playlist URL** or **Xtream Codes login** and give the playlist a name. The login or URL is checked before saving.
2. **Playlist settings**:
   - **Update the playlist every**: hours between downloads (default 24)
   - **Or refresh once a day at** (optional): a time of day instead, for example 04:00, so a provider that renumbers channels does it while nobody is watching. Then the interval above isn't used.
   - **Download the full program guide (for voice search)** (Xtream playlists only, off by default): also downloads the provider's whole guide (`xmltv.php`), keeping only your visible categories, so voice can find shows and games by name. It can be big: about 190 MB per download for a provider with 41,000 channels, stored as a 27 MB cache.
   - **Update the program guide every** (M3U playlists, and Xtream with the full guide): hours between guide downloads (default 12; see [Program guide for M3U playlists](#program-guide-for-m3u-playlists))
   - **Live TV only**: skip `/movie/` and `/series/` entries (M3U only; Xtream always loads live streams)
   - **Check channels before tuning** (on by default): see [Channels that are down](#channels-that-are-down).
   - **App identity (User-Agent)**: what the plugin calls itself when it talks to the provider (default `IPTVSmartersPlayer`, also on the first page). Many providers only answer IPTV apps; others get a redirect or a web page. If a login you know is good is refused, try another, e.g. `okhttp/4.12.0` or `TiviMate/5.1.6`.
3. **Channel filter**: which channels show up in the channel dropdowns, the card's search, next/previous, `play_channel` by name and the media browser. The filter belongs to the playlist, so every TV using it sees the same categories.
   - **Start from**: *All channels*, *US only* (categories starting with `USA` or `US`) or *US + 24/7 channels* (adds `24/7 | ...` categories). The default for new setups is US + 24/7. Once you've saved a checklist, *Keep my current category selection* is offered first so your own ticks aren't replaced.
   - **Hide adult (18+) categories**: on by default.
   - **Categories** (next page, under the playlist's ✎ once it has downloaded): a fold-out checklist of every category with its channel count, pre-ticked from the preset. NFHS Network and Flo Sports (thousands of event and high-school feeds) and adult categories start unticked. Ticked categories are listed first. Tick or untick anything, then submit.
   - Categories the provider adds later follow the preset you chose (and the adult setting), so a new US category shows up on its own with *US only*.
   - The full playlist is still downloaded and cached, so changing the filter takes effect without a new download. **Channel numbers never change**, and a typed number (number pad, `play_channel` with a number) reaches any channel, even a hidden one, because the IPTV app uses the provider's numbering.
   - Playlists set up before the channel filter was added show every channel until a filter is saved under the playlist's ✎ → *Settings*. An older "also hide" list (from before the category checklist) keeps working until you save the checklist.


**Saved channel list:** the last good copy of each playlist is saved in Home Assistant (`.storage`). After a restart it's used straight away instead of downloading again, and when a refresh fails the old list is kept, so the dropdowns, search, number pad, voice and favorites keep working. This is only the channel list: IPTV Manager never stores or passes on any video. Your TV's app or player always streams straight from the provider, so when the provider is down, nothing plays.

## Sorting and hiding categories (IPTV Manager page)

The **IPTV Manager** page in the sidebar (admins only) lists every category of a playlist in one table, so you can put the ones you use first and hide the rest:

| Column | What it does |
|---|---|
| ☰ (handle) | Drag the row up or down. |
| **Visible** | Tick to make the category visible, untick to hide it. Hidden categories move to the bottom of the page, under a *Hidden* divider. This is the same checklist as the playlist's ✎ → *Settings* → categories page, so the two always agree. |
| **Sort** | Type a number: lower numbers come first; equal numbers keep the playlist's order. Blank categories follow the numbered ones, in the playlist's order. |
| **Category** / **Channels** | The name and its channel count. *New* marks categories the provider added since the list was last saved. |

- **Typed numbers and ticks apply when you press Save.** Rows stay where they are while you edit (changed rows get a colored mark on the left); Save re-sorts the list, with visible categories first and hidden ones last. Hidden categories without a sort number are listed A to Z (they show up nowhere else, so their order only matters on this page); visible ones without a number keep the playlist's order, which is what the dropdowns show. Dragging moves the row straight away and keeps it on its own side of the divider.
- Dragging gives a number only where it's needed to keep the row where you dropped it, following the numbers you already use (1, 2, 3 or 10, 20, 30), and leaves the others alone:
  - between two numbers: the number above + 1 (dropped between 20 and 30: 21). With no room (between 2 and 3) it takes 3, and only the rows below that would then be out of order move up by one (3→4, 4→5, …) until there's a gap;
  - right after the last number: the next one in your step (5 → 6, or 30 → 40);
  - further down among blank rows: the blank rows in between get the next numbers too;
  - at the very top: one less than the top number (1 → 0, 20 → 19); in a section with no numbers yet: 10.
- **Search** and the **filter** (all, visible, hidden, with a sort number, new) narrow the list; *Show listed* / *Hide listed* tick or untick everything in it (for example, search `CA |` and hide them all). Dragging needs the search empty and the filter on *All categories*; typing a number always works.
- **Reset order** clears every number. Nothing is kept until you press **Save** (just above the list, in a row that stays in view while you scroll, and at the bottom); *Undo* reloads the saved state. Saving reloads IPTV Manager (a second or two), like saving the playlist's settings. With 2+ playlists, pick one with *Playlist:* at the start of the search row (switching asks first if you have unsaved changes).
- With *Hide adult (18+) categories* on, adult categories stay hidden and can't be ticked here.
- A hidden category keeps its sort number, so showing it again puts it back in place. A category that's briefly missing from a download keeps its tick and number too.
- **The order is for display only:** the category dropdown, the remote card, search, voice and the media browser follow it. **Tuning is unchanged.** Apps that tune by place in a category (TiviMate, Nobuffr, Waveo, iMPlayer) are still counted in the provider's order, because that's how the apps list them, and the [playlist links](#playlist-links-for-your-iptv-apps) keep the provider's order too. Apps that tune by number, stream id or link (TvLok, IPTV Deck, Nuvio) aren't affected at all. Hiding doesn't shift anything either: a typed number still reaches a hidden channel.
- Hidden categories drop out of the dropdowns, search, voice and the media browser (that's the point). For parental control use [Limits](tvs.md#limits-per-user) instead, which also cover voice and the actions.
- **Sidebar:** the page is in the sidebar by default. To take it out for everyone, open *Settings → Devices & services → IPTV Manager*, click the gear (*Configure*) and turn off *Show the IPTV Manager page in the sidebar*; the page still opens at `/iptv-manager` (bookmark it or link it from a dashboard button). To hide it just for yourself, long-press the *Home Assistant* title at the top of the sidebar and click ✕ next to IPTV Manager.
- The page is in English only for now.

**Changing a playlist later:** its ✎ on the IPTV Manager page offers *M3U playlist URL* (with the program guide link), *Xtream Codes login* (see *Changing provider or login* below) or *Settings* (name, refresh, user agent, channel filter and categories).

## Guide tab (IPTV Manager page)

The **Guide** tab of the IPTV Manager page in the sidebar (admins only) shows what's on as a timeline: channels down the side, three hours across, with a red line at the current time. The timeline **scrolls sideways** (swipe, trackpad, the scrollbar, or Shift + mouse wheel) from 3 hours back to as far as the guide goes, with the channel names pinned on the left; more programs load as you near either end. On a narrow screen such as a phone, an hour is never squeezed below a readable width (less time shows at once) and the channel column narrows.

- **TV, Playlist, Category:** the TV picker also lists your [TV groups](tvs.md#tv-groups-several-tvs-at-once) (2+ TVs). With a group, the guide shows its first TV's channels and **Play on <group>** changes every TV in it, like `play_channel` with `tv_group`: the other TVs get the same channel (by name on another playlist), and the pop-up says what didn't change and why. The TV decides the playlist (its active one; pick another if it has several), its ★ Favorites (listed first) and which channel is marked as playing. Categories are the visible ones, in your [sort order](#sorting-and-hiding-categories-iptv-manager-page).
- **Filters: On now, Live, Sports.** Press one or more to keep only the channels that match; press again to turn it off. *On now* keeps channels with a program on now. *Live* keeps channels with a program the guide marks live, and *Sports* those with a game or sports show (recognised by title), on now or in the next 26 hours. Together they narrow down: *Live* + *Sports* + *On now* = live sports on now. With *Live* or *Sports*, channels are listed by when their first match starts, other programs are faded, and 24/7 channels are left out. They work within the category shown (pick *All channels* for everything) and also apply to *Find a program*. They need the full guide.
- **Earlier / Now / Later** scroll the timeline a screen at a time (3 hours by default), from 3 hours back to as far as the guide goes (up to about 30 hours ahead; it stops where most channels' guide data runs out). **Jump to...** scrolls straight to a time: quick picks (*Now*, *Tonight, 8 PM*, *Tomorrow morning*, *afternoon* and *night*, while they're in the guide) and every hour the guide covers, grouped by day. 50 channels load at a time; *Show more channels* loads the next 50.
- **Click a program** (or a channel name, for what's on it now, or a search result): a small pop-up asks *Play this now?* with the title, times, minutes left and channel. **Play on <TV>** runs `play_channel` on that TV (limits and wake-up apply as usual) and the pop-up closes; *Cancel*, Esc or a click outside closes it without changing anything. For a program that starts later it asks *Not on yet. Tune to it when it starts?* (see *Tune at start* below), with *Play channel now* next to it. If the TV can't be changed, the error stays in the pop-up.
- **Remind me:** for a program that hasn't started, **Remind me** sends you a notification 5 minutes before it starts (card option `remind_before`; 0 = at the start). Marked 🔔 with a dotted outline in the timeline and listed under *Coming up* with *Cancel*; open the program again for *Don't remind me*. It doesn't change the TV.
  - It goes to every phone or tablet with the Home Assistant app that's signed in as you, with a **Play on <TV>** button that changes the TV (or the TV group picked) right away. Without the app, it's a notification in Home Assistant (the bell in the sidebar). The pop-up says which when you set it.
  - Reminders are yours: other people don't see them in their guide. Tunes at start are shown to everyone using that TV.
  - Kept across restarts, sent up to 10 minutes late if Home Assistant was down. The phone's *Play* button works until the program ends, but not after a restart.
  - Each one fires `iptv_manager_reminder` ([automations](automations.md#event-reminder)), for example to also announce it on a speaker.
- **Program details:** the pop-up also shows what the guide knows about the program: its description, and where the guide has them the episode (*S1 E5*) and episode title, categories and a *New* tag.
  - With a full guide, Home Assistant keeps the details in `<config>/.cache/iptv_manager/guide/<playlist id>.db` (about 30 MB for a large provider's guide), written with each guide download and looked up only when a pop-up opens, so they take no memory. After updating, they appear with the next guide download (or press the playlist's *Refresh* button).
  - Without a full guide (Xtream short guide), the description comes from the provider when it sends one.
- **Tune at start:** for a program that hasn't started, **Tune <TV> at start** sets the TV (or the TV group picked) to change to that channel when the program begins. It's marked ⏰ with a dashed outline in the timeline, and a *Coming up* list above the guide shows what's waiting for that TV, with *Cancel*. Open the program again for *Don't tune at start*.
  - At the start time Home Assistant runs `play_channel` (by the channel's name, so a renumbered playlist still works), as the person who set it: their [limits](tvs.md#limits-per-user) apply then, and a sleeping TV is woken as usual. It's then taken off the list.
  - Up to about 30 hours ahead, 100 at a time; one channel per TV per start time (a second program at the same time on the same TV is refused, also through a TV group).
  - Kept across restarts. If Home Assistant was down at the start time, it still tunes if it's back within 10 minutes and the program is still on; otherwise it's dropped.
  - Each one fires the `iptv_manager_tune_at_start` event with how it went ([automations](automations.md#event-tune-at-start)), for example to be told when it didn't work.
  - Anyone can cancel the ones they set; admins can cancel any.
- **Favorites:** tap the star (☆) by a channel to add it to the TV's favorites for that playlist (★, tap again to remove), or use *Add to favorites* in the Play pop-up. It's the same list as the [Favorites tab](tvs.md#favorites), the remote card's favorites and the *★ Favorites* category (which appears or updates right away). With a TV group picked, the stars are the lead TV's.
- **All channels and Find a channel:** the category list has *All channels* (every visible channel, after ★ Favorites). *Find a channel* (name or number) shows the matching channels of the category picked as guide rows, best match first (a number: that channel first); pick *All channels* to search them all. Changing the category keeps the search. Click a channel to play it, or star it.
- **Find a program:** searches titles on now or in the next 26 hours on the channels of the category picked (*All channels*: every visible category; *★ Favorites*: your favorites), 24/7 channels left out, on now first. Changing the category, TV or playlist runs the search again there. Voice ("what channel is the Hawks game on?") always searches every visible category.
- **Logos:** the channel column shows each channel's logo from the playlist (its number when there's none or it doesn't load). Home Assistant fetches the logos and keeps them, so your browser only talks to Home Assistant, never to the logo sites:
  - Kept in `<config>/.cache/iptv_manager/logos` (at most 40 MB, oldest dropped first), fetched again after 7 days; if that fails the old copy is shown. A logo that couldn't be fetched isn't tried again for 6 hours.
  - Only images (PNG, JPEG, GIF, WebP, AVIF, ICO, BMP; not SVG) up to 512 KB, only from public internet addresses (never your own network, also after redirects), and never links that carry a login or token.
  - The logo links are signed by Home Assistant, so they only fetch logos IPTV Manager handed out; they open without a login (an image can't send one) and show nothing but those public channel logos.
- **Which guide:** the whole timeline needs a full guide: Xtream playlists with **Download the full program guide** on, or M3U playlists with a [program guide](#program-guide-for-m3u-playlists). Without it, Xtream playlists show the provider's short guide (now and next) for up to 30 channels per page, and program search is off.
- Times are shown in your browser's time zone.

### Live and replays

Many providers mark live airings in the program title, usually with a small superscript "ᴸᶦᵛᵉ" (also "Live:" in front, "(Live)", or LIVE in capitals). IPTV Manager reads that mark:

- **Live:** a program with the mark. The guide shows a **LIVE** badge instead of the small tag.
- **Replay:** a game (a matchup after a label, like "NHL Hockey: Hawks at Kings" or "MLS | Harbor FC vs Springfield") *without* the mark, on a channel that does mark its live airings. Also any game called a classic, replay, encore, rewind or re-air. Replays are dimmed in the guide.
- **Not marked:** everything else, including games on channels that never mark anything live (there's no way to tell there).

Program descriptions are no help: a replay has the same description as the live airing. The rule is a good guess, not a guarantee; it depends on your provider marking live airings consistently. Voice uses it too (see [Voice](voice.md)).

### Scheduled tab (IPTV Manager page)

The **Scheduled** tab lists everything set to happen later, on every TV and for everyone, by day: each *tune at start* (the TV or TVs it changes, who set it, and whether by voice) and each *reminder* (whose it is, how many minutes before, and the TV its Play button uses), with the channel, its number and playlist, and how soon it is. Filter by *Tunes at start* / *Reminders* and by TV (a TV group's tune shows under each of its TVs). **Cancel** removes one; **Cancel all shown** removes everything the filters show, after asking. The list refreshes every 30 seconds while the tab is open. Like the rest of the page it's for admins; anyone can still see and cancel their own from the guide or by voice ("what's set to come on", "cancel the tune at start for ...").

**Teams followed** (under the list): type a team, pick *Remind me* (you get the reminders; pick the TV for their Play button and the minutes before) or *Put it on a TV* (a TV or TV group), and press **Follow**. Every **live** game of that team in the guide is then set as it shows up (replays skipped; the guide is checked every 30 minutes and covers about a day). Each row shows how the team is followed, who set it, and the next game; games set this way say *following <team>* in the list above. **Stop following** removes the follow and its waiting games, after asking. Also by voice: see [Voice](voice.md) (`IPTVFollowTeam`). Up to 20 teams.

### Guide card (dashboards)

<p align="center"><img src="../images/guide.png" alt="The guide card on a dashboard: what's playing on the TV above a timeline of ESPN channels found with Find a channel, with channel logos, favorite stars and a red line at the current time" width="100%"></p>

The same guide as a dashboard card: `custom:iptv-guide-card`. IPTV Manager loads it on every dashboard (no resource to add); pick **IPTV guide** in the card picker and set it up in the card editor (TV, TVs offered, TV group and category to start on, hours, title, height, and *What the card shows*; the TV group and category lists come from IPTV Manager, and you can also type a name), or write YAML:

```yaml
type: custom:iptv-guide-card
entity: media_player.living_room_onn_4k   # the TV it plays on (default: the first TV)
title: Guide                              # optional
```

| Option | Default | What it does |
|---|---|---|
| `entity` | first TV | The TV the guide is for: its playlist, favorites, channel playing, and where *Play* tunes. |
| `tvs` | all TVs | List of media players offered in the card's TV picker, in that order, plus the TV groups that have one of them. With one TV and no group the picker is hidden. |
| `tv_group` | none | A [TV group](tvs.md#tv-groups-several-tvs-at-once) (its name) to start on: *Play* changes all its TVs. With `entity` or `tvs` in the group, that TV leads; otherwise its first TV. |
| `category` | the TV's category | Category to start on, e.g. `"★ Favorites"`, `"All channels"` or `"USA | News"`. |
| `hours` | `3` | Hours on screen at once, 1 to 6 (the timeline scrolls for the rest). On a narrow card an hour is at least 160 pixels wide, so fewer hours may show. |
| `show_search` | `true` | The *Find a program* box (in the category picked; *All channels* searches them all). |
| `show_channel_search` | `true` | The *Find a channel* box (name or number, in the category picked; *All channels* searches them all). |
| `show_pickers` | `true` | `false` hides the TV and category pickers (time buttons stay). |
| `show_remind` | `true` | *Remind me* for programs that haven't started, the 🔔 marks and your reminders in the *Coming up* list. |
| `remind_before` | `5` | Minutes before the start that the reminder comes, 0 to 120 (0 = at the start). |
| `show_details` | `true` | Program details in the pop-up (description, episode, categories, *New*). `false`: title and times only. |
| `show_live` | `true` | A red **LIVE** badge on programs the guide marks live, and replays of games dimmed ("Replay" in the pop-up and the tooltip, "(replay)" in program search). `false`: titles as the provider writes them. See [Live and replays](#live-and-replays). |
| `show_jump` | `true` | The *Jump to...* list (tonight, tomorrow, or any hour in the guide). `false` leaves Earlier / Now / Later. |
| `show_filters` | `true` | The *On now*, *Live* and *Sports* filter buttons. |
| `filter` | none | Filters on at the start: `now`, `live`, `sports`, or a list such as `[live, sports]`. |
| `height` | none | e.g. `520px`: the channel list scrolls inside the card, with the time row kept on top. |
| `show_logos` | `true` | Channel logos in the channel column (from the playlist: Xtream `stream_icon`, M3U `tvg-logo`); the number is in the hover text and the Play pop-up. A channel without a logo, or whose logo doesn't load, shows its number. `false`: numbers only. |
| `show_favorites` | `true` | The ☆/★ by each channel and *Add to favorites* in the Play pop-up. `false`: no stars. |
| `show_tune_at_start` | `true` | *Tune at start* for programs that haven't started, the ⏰ marks and the list of waiting tunes. `false`: none of it (tunes set elsewhere still run). |
| `title` | none | Card title. |

- **Who can use it:** everyone signed in, not only admins. A person's [limits](tvs.md#limits-per-user) apply: categories and adult channels their limits block on that TV don't appear in the guide or in its search, and *Play* goes through `play_channel`, so time limits and daily minutes still refuse when they should.
- **Where it fits:** a **panel** view (one card filling the screen) for a full-screen guide on a tablet; in a **sections** view it takes the full width; inside a Bubble Card pop-up next to the [remote card](remote-card.md). The *Play* pop-up covers the screen (or the pop-up it's in).
- **A whole dashboard:** the [TV control dashboard](dashboard.md) puts what's playing, this card and folding remotes in each room, with YAML to copy.
- **Several TVs at once:** pick the TV group in the TV picker, or set `tv_group` to start on it:

  ```yaml
  type: custom:iptv-guide-card
  tv_group: Loft TVs
  ```

```yaml
# Full-screen guide view with a TV picker for two TVs
views:
  - title: Guide
    path: guide
    type: panel
    cards:
      - type: custom:iptv-guide-card
        tvs: [media_player.living_room_onn, media_player.bedroom_onn]
        hours: 4
```

## Program guide for M3U playlists

Xtream playlists get what's on now and next from the provider automatically. An M3U playlist needs a **program guide** in XMLTV format (an `.xml` or `.xml.gz` link, often called an *EPG URL*):

- **Automatic:** many M3U files name their guide in their first line (`#EXTM3U url-tvg="…"` or `x-tvg-url="…"`). IPTV Manager uses it when you leave the guide field empty.
- **Your own:** enter it in **Program guide URL (optional)** when adding the playlist, or later under the playlist's ✎ → *M3U playlist URL*. Several guides can be separated with commas; the first one wins for a channel that's in more than one. The link is checked when you save.

How it works:
- The guide is downloaded in the background after the playlist loads, then on its own schedule: **Update the program guide every** in the playlist's settings (default 12 hours, 1 to 168). It keeps programs until the next download plus 18 hours (at least 30 hours), so a longer interval stores more. **Refresh playlist** (button or `refresh_playlist`) downloads the guide too. After a failure it tries again every hour, and a *program guide not loaded* warning shows in **Settings → Repairs** until it works. Channels keep working either way.
- Channels are matched to the guide by their `tvg-id` first, then by name (also ignoring a country prefix like `US:`, quality tags like `HD` or `720p`, and text in brackets). Channels the guide doesn't cover simply show no program info. How many matched is shown in the diagnostics download (the IPTV Manager page → ⋮ → *Download diagnostics*, under *programme_guide*).
- Large guides are fine: the file is read as it downloads and only the playlist's channels for the next day or so are kept, so a guide of hundreds of MB doesn't need that much memory. Expect a 5 MB guide to take a few seconds.
- Like the playlist link, the guide link often contains your login. It's never written to the log, and diagnostics leave it out.

## When a login or URL is refused

The setup and ✎ forms show the reason in brackets, and the Home Assistant log has a line starting with `Playlist source check failed` (logins are never written to the log):

- **redirect to ...: the server didn't accept this client**: the provider only answers some apps. Change *App identity (User-Agent)*.
- **HTTP ..., a web page / not an Xtream reply**: wrong server address (use just `http://host:port`, not a `get.php` link), or the provider wants another app identity.
- **Login rejected / Account status is ...**: the provider answered and refused the username or password, or the account has expired.
- **no answer in time / Cannot connect to host**: the server is down, or not reachable from Home Assistant.

## Playlist links for your IPTV apps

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

## Channels that are down

Some channels don't work at the provider: event feeds between events (*ESPN+ 03: Marist vs. Canisius*), channels the provider has dropped or that are broken for a while. Tuned to one, the IPTV app shows an error or a black screen. With **Check channels before tuning** on (the default; in the playlist's settings), IPTV Manager asks the provider for the channel's stream just before tuning:

- **It works** (video starts): the TV is tuned as usual. Working channels answer in about 0.2-2 seconds, so that's the delay the check adds.
- **It's down**: the provider says the channel isn't there (404), its server fails, it sends a web page instead of video, or no video comes within 8 seconds. The TV **isn't tuned or woken**, and you're told why, with similar channels to try when the playlist has them ("US: ESPN isn't working at the provider right now: not found (HTTP 404). Try US: ESPN FHD."): on the remote card, as Assist's reply, or as the action's error. It also fires [`iptv_manager_channel_down`](automations.md#event-channel-down).
- **Next/previous** pass over a channel that's down and tune the next one that works; channels found down are skipped for half an hour without asking again.
- **Can't tell** (the server can't be reached, it refuses this client, too many connections): the TV is tuned anyway.

Notes:

- The check is one short connection to your provider, closed after about a second. If your account allows only one connection, a TV still playing another channel from it may briefly hold it; the check then can't tell, and the TV is tuned anyway.
- A channel that worked in the last minute isn't asked again, and several TVs tuning the same channel together share one check.
- Some providers send a "this event has ended" video instead of nothing. That's video, so it counts as working.
- A channel picked inside the IPTV app, and the app's own previous channel (*last channel* in apps that have one), aren't checked.
- **Check a channel yourself** without tuning anything: Developer tools → Actions → **Check channel** (`iptv_manager.check_channel`, with `channel` and an optional `playlist`). It answers `ok`, `down` or `unknown`, with the reason, the time it took and similar channels.

## Changing provider or login

A playlist's ✎ → *M3U playlist URL* or *Xtream Codes login* changes its source: a new M3U URL, or a new Xtream server, username or password. The URL or login is checked before saving.

- **Kept:** the playlist's entities and their IDs, its settings and the channel filter preset. TVs keep using it.
- **Same server and username** (e.g. a new password or stream format): leave the password empty to keep the saved one. The cached playlist and the category checklist are kept.
- **Another provider or account:** the old cached playlist is deleted, the new one downloads straight away, and the category checklist starts over from your preset. Review it under ✎ → *Settings*.
- Afterwards, check:
  - your IPTV app uses the same provider, so channel numbers match;
  - channel **names** used in automations, scripts or voice commands, which differ between providers.

## Subscription and login warnings

IPTV Manager raises a **Repairs** issue (*Settings → System → Repairs*):

- **Login refused** or **subscription has ended**: the playlist keeps its last channel list, and the issue's **Fix** button asks for the new login (Xtream) or playlist link (M3U), checks it, saves it and downloads the playlist again.
- **Subscription ends soon** (Xtream): a warning 7 days before the end date the provider reports. It goes away by itself once the renewed date shows up at the next download.
