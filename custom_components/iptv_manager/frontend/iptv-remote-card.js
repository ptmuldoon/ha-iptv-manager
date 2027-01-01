/*
 * IPTV Remote Card for Home Assistant (served by the IPTV Manager integration).
 *
 *   type: custom:iptv-remote-card
 *   entity: media_player.onn_4k
 *   style: auto | onn | onn_pro | firetv | streamer | appletv | shield | roku | classic
 *   voice_button: assist (default: Home Assistant Assist for this TV) | device (the box's assistant) | none
 *   transparent: true (no card background, for pop-ups)
 *   tvs: [media_player.lounge, media_player.roku]   (optional: also change these TVs' channel)
 *   tv_group: Loft TVs                         (optional: also change this TV group's channel)
 *     With tvs or tv_group, channel picks (dropdown, favorites, number pad, search) and
 *     channel up/down go to every TV at once; other keys and volume stay on `entity`.
 *
 * Button layouts are modelled on common streaming-device remotes. Brand logos are
 * not reproduced; app buttons are plain text pills you can configure.
 */

const CARD_VERSION = "0.8.0";

/* --------------------------------------------------------------- buttons */
const BUTTONS = {
  POWER: { icon: "mdi:power", label: "Power", cls: "power" },
  TV_INPUT: { icon: "mdi:import", label: "Input" },
  ASSIST: { icon: "mdi:microphone", label: "Assistant", cls: "voice" },
  SEARCH: { icon: "mdi:microphone", label: "Voice / search", cls: "voice" },
  SETTINGS: { icon: "mdi:cog-outline", label: "Settings" },
  PROFILE_SWITCH: { icon: "mdi:account", label: "Profile" },
  BACK: { icon: "mdi:arrow-left", label: "Back (hold: long press)", hold: true },
  HOME: { icon: "mdi:home-outline", label: "Home" },
  MENU: { icon: "mdi:menu", label: "Menu" },
  GUIDE: { icon: "mdi:television-guide", label: "Guide" },
  INFO: { icon: "mdi:information-outline", label: "Info" },
  BOOKMARK: { icon: "mdi:star-outline", label: "Favorite" },
  VOLUME_MUTE: { icon: "mdi:volume-off", label: "Mute" },
  MEDIA_REWIND: { icon: "mdi:rewind", label: "Rewind", repeat: true },
  MEDIA_PLAY_PAUSE: { icon: "mdi:play-pause", label: "Play / pause" },
  MEDIA_FAST_FORWARD: { icon: "mdi:fast-forward", label: "Fast forward", repeat: true },
  CAPTIONS: { icon: "mdi:closed-caption-outline", label: "Captions" },
  MEDIA_SKIP_BACKWARD: { icon: "mdi:replay", label: "Instant replay" },
  // Single keys used by the "classic" grid style.
  DPAD_UP: { icon: "mdi:chevron-up", label: "Up", repeat: true },
  DPAD_DOWN: { icon: "mdi:chevron-down", label: "Down", repeat: true },
  DPAD_LEFT: { icon: "mdi:chevron-left", label: "Left", repeat: true },
  DPAD_RIGHT: { icon: "mdi:chevron-right", label: "Right", repeat: true },
  DPAD_CENTER: { icon: "mdi:circle-outline", label: "OK" },
  VOLUME_UP: { icon: "mdi:volume-plus", label: "Volume up", repeat: true },
  VOLUME_DOWN: { icon: "mdi:volume-minus", label: "Volume down", repeat: true },
  CHANNEL_UP: { icon: "mdi:chevron-double-up", label: "Channel / page up", repeat: true },
  CHANNEL_DOWN: { icon: "mdi:chevron-double-down", label: "Channel / page down", repeat: true },
};

/* ------------------------------------------------------------ app presets
 * For the app buttons (card editor slots, or `- preset: plex` in an `apps:` list).
 * Text pills in the app's colour; brand logos are not reproduced. fire_app: the
 * package on Fire TV, used with the firetv style. app (or fire_app) may list several
 * packages: the first one the device has is used (the first when that's unknown).
 * Checked on an onn 4K Pro (2026-12-13): YouTube, Netflix, Prime Video, Disney+,
 * Paramount+, Hulu, YouTube TV, Tubi, Plex, Emby (com.mb.android), VLC, MX Player.
 * Emby's Android TV build, Jellyfin, Kodi and the Fire TV packages are not checked.
 * icon: shown instead of the name (HA's icon set has Plex, Emby and Kodi, not Jellyfin);
 * button text set for the slot (or `name:` in YAML) shows the text instead.
 */
const APP_PRESETS = {
  iptv: { label: "IPTV app (the TV's)", name: "IPTV" },
  youtube: { name: "YouTube", app: "com.google.android.youtube.tv", fire_app: "com.amazon.firetv.youtube", color: "#e62117" },
  netflix: { name: "Netflix", app: "com.netflix.ninja", color: "#e50914" },
  prime: { name: "Prime Video", app: "com.amazon.amazonvideo.livingroom", fire_app: "com.amazon.avod", color: "#00a8e1" },
  disney: { name: "Disney+", app: "com.disney.disneyplus", color: "#1f4fbf" },
  paramount: { name: "Paramount+", app: "com.cbs.ott", color: "#0064ff" },
  hulu: { name: "Hulu", app: "com.hulu.livingroomplus", fire_app: "com.hulu.plus", color: "#1ce783" },
  youtube_tv: { name: "YouTube TV", app: "com.google.android.youtube.tvunplugged", color: "#ff0033" },
  tubi: { name: "Tubi", app: "com.tubitv", color: "#a970ff" },
  plex: { name: "Plex", app: "com.plexapp.android", color: "#e5a00d", icon: "mdi:plex" },
  emby: { name: "Emby", app: ["com.mb.android", "tv.emby.embyatv"], color: "#52b54b", icon: "mdi:emby" },
  jellyfin: { name: "Jellyfin", app: "org.jellyfin.androidtv", color: "#aa5cc3" },
  kodi: { name: "Kodi", app: "org.xbmc.kodi", color: "#17b2e7", icon: "mdi:kodi" },
  vlc: { name: "VLC", app: "org.videolan.vlc", color: "#ff8800" },
  mx: { name: "MX Player", app: "com.mxtech.videoplayer.ad", color: "#1e88e5" },
};
const APP_SLOTS = 4;

/** An app button from a preset key (null if unknown), for the given style. */
function presetApp(key, skinName, installed) {
  const p = APP_PRESETS[key];
  if (!p) return null;
  const a = { name: p.name };
  const choices = [].concat(skinName === "firetv" && p.fire_app ? p.fire_app : p.app || []);
  const app = choices.find((c) => installed?.has(c)) || choices[0];
  if (app) a.app = app;
  if (p.color) a.color = p.color;
  if (p.icon) a.icon = p.icon;
  return a;
}

/* ------------------------------------------------------------------ skins
 * Layout tokens: a key from BUTTONS, null (spacer), or a widget:
 *   DPAD, VOLUME (rocker), CHANNEL (rocker), PLAYBACK (rewind/play/ff row), APPS
 * Inside a row, an array of keys stacks them vertically.
 * Optional skin fields: icons (key -> mdi icon override), ok_label (D-pad centre text,
 * default "OK"), plain_volume / plain_channel (rockers without the VOL / CH label),
 * classes (key -> extra CSS class, e.g. "white" for a white round key).
 */
const SKINS = {
  // White body with a black D-pad, in the style of the onn HD remote (the user's choice,
  // 2026-12-13; the 4K Pro keeps its dark body and white D-pad).
  onn: {
    label: "onn 4K",
    vars: {
      "--body": "linear-gradient(180deg,#fbfbfa 0%,#e9e9e6 100%)",
      "--edge": "#cfcfcb",
      "--btn": "#f1f1ef",
      "--btn-fg": "#2a2a2c",
      "--rocker": "#ebebe8",
      "--ring": "#1c1c1e",
      "--ring-fg": "#f2f2f2",
      "--center": "#2a2a2d",
      "--app": "#1f1f21",
      "--app-fg": "#f5f5f5",
      "--voice": "#1a73e8",
      "--w": "196px",
      "--radius": "98px 98px 90px 90px / 80px 80px 70px 70px",
      "--dpad": "160px",
    },
    layout: [
      ["POWER", null, "TV_INPUT"],
      ["ASSIST", null, "SETTINGS"],
      "DPAD",
      ["BACK", "HOME", "GUIDE"],
      ["VOLUME", "VOLUME_MUTE", "CHANNEL"],
      "APPS",
    ],
    apps: [
      { name: "IPTV" },
      { name: "YouTube", app: "com.google.android.youtube.tv" },
      { name: "Netflix", app: "com.netflix.ninja" },
      { name: "Prime Video", app: "com.amazon.amazonvideo.livingroom" },
    ],
  },
  // onn 4K Pro (2024, backlit remote). Confirmed by reviews: star button top right
  // (replaces the older input button), Back/Home under the D-pad with Guide right of
  // Home, a large blue "Free TV" button between the D-pad and the volume keys, mute,
  // channel, backlit keys, app keys for YouTube, Netflix, Disney+ and Paramount+.
  // Inferred from the older onn remote it is based on: power top left, voice and
  // settings on the second row.
  onn_pro: {
    // Matched to a photo of the real remote: slate-blue body, white D-pad ring, white
    // mic and Home keys, blue Free TV pill, white app pills with coloured names.
    label: "onn 4K Pro",
    vars: {
      "--body": "linear-gradient(180deg,#383e55 0%,#31374c 100%)",
      "--edge": "#272c3d",
      "--btn": "#4e5565",
      "--btn-fg": "#ffffff",
      "--rocker": "#52586d",
      "--power": "#ffffff",
      "--ring": "#fcfdff",
      "--ring-fg": "#343a50",
      "--center": "#343a50",
      "--app": "#ffffff",
      "--app-fg": "#1f2330",
      "--voice": "#8ab4f8",
      "--white-fg": "#343a50",
      "--big": "#16a1fe",
      "--big-fg": "#ffffff",
      "--w": "198px",
      "--radius": "40px",
      "--dpad": "150px",
    },
    ok_label: "",
    plain_volume: true,
    plain_channel: true,
    icons: { STAR: "mdi:star", PROFILE_SWITCH: "mdi:account", SETTINGS: "mdi:cog", HOME: "mdi:home", GUIDE: "mdi:television-classic" },
    classes: { ASSIST: "white mic", HOME: "white" },
    layout: [
      ["POWER", null, "STAR"],
      ["PROFILE_SWITCH", "ASSIST", "SETTINGS"],
      "DPAD",
      ["BACK", "HOME", "GUIDE"],
      "BIG",
      ["VOLUME", "VOLUME_MUTE", "CHANNEL"],
      "APPS",
    ],
    apps: [
      { name: "YouTube", app: "com.google.android.youtube.tv", color: "#e62117" },
      { name: "Netflix", app: "com.netflix.ninja", color: "#e50914" },
      { name: "Disney+", app: "com.disney.disneyplus", color: "#1f4fbf" },
      { name: "Paramount+", app: "com.cbs.ott", color: "#0064ff" },
    ],
    star: { key: "TV_INPUT", label: "Star (input)" },
    big: { name: "IPTV" },
  },
  firetv: {
    label: "Fire TV",
    vars: {
      "--body": "linear-gradient(180deg,#2a2a2b 0%,#1b1b1c 100%)",
      "--edge": "#0e0e0f",
      "--btn": "#2b2b2c",
      "--btn-fg": "#e6e6e6",
      "--ring": "#202021",
      "--ring-fg": "#cfcfcf",
      "--center": "#2d2d2e",
      "--app": "#303032",
      "--app-fg": "#f4f4f4",
      "--voice": "#36c2f0",
      "--w": "176px",
      "--radius": "88px / 70px",
      "--dpad": "150px",
    },
    layout: [
      ["SEARCH", null, "POWER"],
      "DPAD",
      ["BACK", "HOME", "MENU"],
      "PLAYBACK",
      ["VOLUME", "VOLUME_MUTE", "CHANNEL"],
      ["GUIDE", "SETTINGS"],
      "APPS",
    ],
    apps: [
      { name: "IPTV" },
      { name: "Netflix", app: "com.netflix.ninja" },
      { name: "YouTube", app: "com.amazon.firetv.youtube" },
      { name: "Prime Video", app: "com.amazon.avod" },
    ],
  },
  // Apple TV 4K Siri Remote (2021 and later, silver aluminium): power top right, a
  // black clickpad, Back and TV keys under it, then Play/Pause above Mute on the left
  // beside a tall volume pill on the right. Siri is on the side, so it isn't drawn.
  // App pills are added at the bottom like the other styles (the real remote has none).
  appletv: {
    label: "Apple TV 4K",
    vars: {
      "--body": "linear-gradient(90deg,#c4c6c9 0%,#e9ebed 38%,#f3f4f5 50%,#dcdee1 72%,#c7c9cc 100%)",
      "--edge": "#a7a9ad",
      "--btn": "#1d1d1f",
      "--btn-fg": "#f5f5f7",
      "--ring": "#1d1d1f",
      "--ring-fg": "#8e8e93",
      "--center": "#1d1d1f",
      "--app": "#1d1d1f",
      "--app-fg": "#f5f5f7",
      "--voice": "#0a84ff",
      "--power": "#f5f5f7",
      "--w": "164px",
      "--radius": "34px",
      "--dpad": "136px",
    },
    ok_label: "",
    plain_volume: true,
    icons: { BACK: "mdi:chevron-left", HOME: "mdi:television", VOLUME_MUTE: "mdi:volume-mute" },
    layout: [
      [null, null, "POWER"],
      "DPAD",
      ["BACK", "HOME"],
      [["MEDIA_PLAY_PAUSE", "VOLUME_MUTE"], "VOLUME"],
      "APPS",
    ],
    apps: [
      { name: "IPTV" },
      { name: "YouTube", app: "com.google.android.youtube.tv" },
      { name: "Netflix", app: "com.netflix.ninja" },
      { name: "Prime Video", app: "com.amazon.amazonvideo.livingroom" },
    ],
  },
  // NVIDIA SHIELD remote (2019, ships with the SHIELD TV Pro): black, backlit keys.
  // From NVIDIA's "Know your SHIELD TV" guide: Power and Settings (remappable, a
  // menu icon) on the first row, the navigation ring with Select in the middle,
  // Back and Home, then Fast-forward / Play-pause / Rewind down the left and Voice /
  // Volume up / Volume down down the right, and an oval Netflix key at the bottom.
  // The IPTV/YouTube pills under it are extras, like on the other styles.
  shield: {
    label: "NVIDIA SHIELD",
    vars: {
      "--body": "linear-gradient(90deg,#141414 0%,#232323 50%,#151515 100%)",
      "--edge": "#050505",
      "--btn": "#1e1e1e",
      "--btn-fg": "#f2f2f2",
      "--ring": "#1b1b1b",
      "--ring-fg": "#d0d0d0",
      "--center": "#242424",
      "--app": "#262626",
      "--app-fg": "#f2f2f2",
      "--voice": "#76b900",
      "--power": "#f2f2f2",
      "--big": "linear-gradient(180deg,#2b2b2b 0%,#1f1f1f 100%)",
      "--big-fg": "#f2f2f2",
      "--glow": "0 0 4px rgba(255,255,255,.45)",
      "--w": "168px",
      "--radius": "30px",
      "--dpad": "140px",
    },
    ok_label: "",
    plain_volume: true,
    icons: { SETTINGS: "mdi:menu" },
    layout: [
      ["POWER", null, "SETTINGS"],
      "DPAD",
      ["BACK", "HOME"],
      [["MEDIA_FAST_FORWARD", "MEDIA_PLAY_PAUSE", "MEDIA_REWIND"], ["ASSIST", "VOLUME"]],
      "BIG",
      "APPS",
    ],
    big: { name: "Netflix", app: "com.netflix.ninja" },
    apps: [
      { name: "IPTV" },
      { name: "YouTube", app: "com.google.android.youtube.tv" },
    ],
  },
  // Roku Voice Remote: black body, the purple D-pad and OK, Back and Home above it,
  // Instant replay / voice / options (*) under it, then rewind, play-pause and fast
  // forward, and app shortcut keys at the bottom (plain pills here). Volume and mute
  // sit on the real remote's side; here they're a row above the apps.
  roku: {
    label: "Roku",
    vars: {
      "--body": "linear-gradient(180deg,#262626 0%,#161616 100%)",
      "--edge": "#070707",
      "--btn": "#1f1f1f",
      "--btn-fg": "#f0f0f0",
      "--ring": "linear-gradient(180deg,#7b45ad 0%,#5b2c8a 100%)",
      "--ring-fg": "#ffffff",
      "--center": "#6c3c97",
      "--app": "#2a2a2a",
      "--app-fg": "#f0f0f0",
      "--voice": "#b48be3",
      "--power": "#f0f0f0",
      "--w": "176px",
      "--radius": "44px 44px 52px 52px",
      "--dpad": "146px",
    },
    icons: { BACK: "mdi:arrow-left", HOME: "mdi:home", MENU: "mdi:asterisk" },
    layout: [
      [null, null, "POWER"],
      ["BACK", null, "HOME"],
      "DPAD",
      ["MEDIA_SKIP_BACKWARD", "SEARCH", "MENU"],
      "PLAYBACK",
      ["VOLUME_DOWN", "VOLUME_MUTE", "VOLUME_UP"],
      "APPS",
    ],
    apps: [
      { name: "IPTV" },
      { name: "YouTube", app: "com.google.android.youtube.tv" },
      { name: "Netflix", app: "com.netflix.ninja" },
      { name: "Prime Video", app: "com.amazon.amazonvideo.livingroom" },
    ],
  },
  // Not modelled on a device: a full-width grid of rounded, icon-only buttons in the
  // dashboard's own colours (matches Bubble Card buttons). A cell that is an array
  // stacks its keys vertically.
  classic: {
    label: "Classic grid",
    grid: true,
    vars: {
      "--g-btn": "var(--bubble-button-background-color, var(--bubble-main-background-color, var(--secondary-background-color)))",
      "--g-fg": "var(--primary-text-color)",
      "--g-app": "rgb(60,60,70)",
      "--g-app-fg": "#ffffff",
      "--g-accent": "var(--primary-color)",
      "--g-h": "52px",
      "--g-r": "26px",
    },
    layout: [
      ["BACK", "DPAD_UP", "HOME"],
      ["DPAD_LEFT", "DPAD_CENTER", "DPAD_RIGHT"],
      [["VOLUME_UP", "VOLUME_DOWN"], ["DPAD_DOWN", "VOLUME_MUTE"], ["CHANNEL_UP", "CHANNEL_DOWN"]],
      ["MEDIA_REWIND", "MEDIA_PLAY_PAUSE", "MEDIA_FAST_FORWARD"],
      ["ASSIST"],
      "APPS",
    ],
    apps: [
      { name: "IPTV" },
      { name: "YouTube", app: "com.google.android.youtube.tv", icon: "mdi:youtube" },
      { name: "Netflix", app: "com.netflix.ninja", icon: "mdi:netflix" },
      { name: "Prime Video", app: "com.amazon.amazonvideo.livingroom", icon: "mdi:play-box" },
    ],
  },
  streamer: {
    label: "Google TV Streamer",
    vars: {
      "--body": "linear-gradient(180deg,#f3f2ee 0%,#e4e2dc 100%)",
      "--edge": "#c9c6be",
      "--btn": "#fbfaf7",
      "--btn-fg": "#3c3b39",
      "--ring": "#e9e7e1",
      "--ring-fg": "#56544f",
      "--center": "#f7f6f2",
      "--app": "#fbfaf7",
      "--app-fg": "#2f2e2c",
      "--voice": "#1a73e8",
      "--power": "#3c3b39",
      "--w": "190px",
      "--radius": "95px / 64px",
      "--dpad": "158px",
    },
    layout: [
      "DPAD",
      ["BACK", null, "HOME"],
      ["ASSIST", null, "VOLUME_MUTE"],
      ["VOLUME", "BOOKMARK", "CHANNEL"],
      "APPS",
      ["TV_INPUT", null, "POWER"],
    ],
    apps: [
      { name: "IPTV" },
      { name: "YouTube", app: "com.google.android.youtube.tv" },
      { name: "Netflix", app: "com.netflix.ninja" },
    ],
  },
};

const CSS = `
:host { display: block; }
ha-card { overflow: hidden; }
/* transparent: true, for a card inside a pop-up or another card's background */
ha-card.transparent { background: none; box-shadow: none; border: none; }
.wrap { display: flex; flex-wrap: wrap; gap: 20px; justify-content: center; align-items: flex-start; padding: 18px 12px; }
.together { width: 100%; display: flex; align-items: center; justify-content: center; gap: 4px; font-size: 0.8rem; color: var(--secondary-text-color); margin: 2px 0 -4px; }
.together ha-icon { --mdc-icon-size: 16px; }
.title { width: 100%; text-align: center; font-weight: 500; font-size: 1.05rem; color: var(--primary-text-color); margin: -4px 0 -6px; }

/* remote body */
.remote {
  width: var(--w); box-sizing: border-box; padding: 26px 18px 30px;
  border-radius: var(--radius); background: var(--body);
  box-shadow: 0 0 0 1px var(--edge), 0 14px 30px rgba(0,0,0,.35), inset 0 1px 0 rgba(255,255,255,.10), inset 0 -2px 6px rgba(0,0,0,.25);
  display: flex; flex-direction: column; align-items: center; gap: 14px; color: var(--btn-fg);
}
.row { display: flex; width: 100%; justify-content: space-between; align-items: center; }
.row.n2 { justify-content: space-evenly; }
.spacer { width: 40px; height: 40px; }
button { font: inherit; -webkit-tap-highlight-color: transparent; touch-action: manipulation; user-select: none; -webkit-user-select: none; cursor: pointer; }
.btn {
  width: 40px; height: 40px; border-radius: 50%; border: none; padding: 0;
  background: var(--btn); color: var(--btn-fg); display: grid; place-items: center;
  box-shadow: 0 2px 3px rgba(0,0,0,.35), inset 0 1px 0 rgba(255,255,255,.08);
  transition: transform .06s ease, filter .06s ease;
}
.btn ha-icon { --mdc-icon-size: 20px; }
.btn.power ha-icon { color: var(--power, #e5484d); }
.btn.voice ha-icon { color: var(--voice); }
.pressed, .btn:active { transform: scale(.93); filter: brightness(1.3); }
:focus-visible { outline: 2px solid var(--voice); outline-offset: 2px; }

/* d-pad */
.dpad { position: relative; width: var(--dpad); height: var(--dpad); border-radius: 50%;
  background: var(--ring); box-shadow: 0 3px 6px rgba(0,0,0,.35), inset 0 1px 0 rgba(255,255,255,.08); }
.dpad .dir { position: absolute; width: 34%; height: 34%; border: none; background: transparent; color: var(--ring-fg);
  display: grid; place-items: center; border-radius: 50%; }
.dpad .dir ha-icon { --mdc-icon-size: 22px; opacity: .75; }
.dpad .dir.pressed { background: rgba(127,127,127,.18); transform: none; filter: none; }
.dpad .up { top: 1%; left: 33%; } .dpad .down { bottom: 1%; left: 33%; }
.dpad .left { left: 1%; top: 33%; } .dpad .right { right: 1%; top: 33%; }
.dpad .ok { position: absolute; inset: 28%; border-radius: 50%; border: none; background: var(--center); color: var(--ring-fg);
  box-shadow: 0 2px 5px rgba(0,0,0,.4), inset 0 1px 0 rgba(255,255,255,.1); font-size: 11px; letter-spacing: .08em; font-weight: 600; }

/* rockers */
.rocker { width: 40px; height: 96px; border-radius: 20px; background: var(--rocker, var(--btn)); display: flex; flex-direction: column;
  overflow: hidden; box-shadow: 0 2px 3px rgba(0,0,0,.35), inset 0 1px 0 rgba(255,255,255,.08); }
.rocker button { flex: 1; border: none; background: transparent; color: var(--btn-fg); display: grid; place-items: center; padding: 0; }
.rocker button ha-icon { --mdc-icon-size: 18px; }
.rocker button.pressed { background: rgba(127,127,127,.22); transform: none; }
.rocker .lbl { font-size: 9px; letter-spacing: .1em; text-align: center; opacity: .6; line-height: 1; }

/* stacked keys (a column inside a row) */
.stack { display: flex; flex-direction: column; gap: 14px; }

/* Apple TV clickpad: one glass surface with a faint inner circle, no OK text */
.remote.appletv .dpad { box-shadow: 0 2px 4px rgba(0,0,0,.35), inset 0 0 0 1px rgba(255,255,255,.06); }
.remote.appletv .dpad .ok { box-shadow: inset 0 0 0 1px rgba(255,255,255,.14); }
.remote.appletv .dpad .dir ha-icon { --mdc-icon-size: 18px; opacity: .55; }
.remote.appletv .btn, .remote.appletv .rocker { box-shadow: 0 1px 2px rgba(0,0,0,.45), inset 0 1px 0 rgba(255,255,255,.06); }

/* Roku: white arrows on the purple pad, a bold OK */
.remote.roku .dpad .dir ha-icon { opacity: .95; }
.remote.roku .dpad .ok { color: #fff; font-size: 13px; box-shadow: 0 2px 5px rgba(0,0,0,.45), inset 0 1px 0 rgba(255,255,255,.18); }

/* SHIELD: the Netflix key is a short oval, not a full-width pill */
.remote.shield .big { width: 64%; height: 32px; border-radius: 16px; font-size: 12px; }

/* white round keys (onn 4K Pro mic and Home) */
.btn.white { background: #ffffff; color: var(--white-fg, #333); box-shadow: 0 2px 4px rgba(0,0,0,.35); }
.btn.white.mic ha-icon { color: #4285f4; }

/* onn 4K Pro: smaller mute key between the rockers, bolder white D-pad, app pill names */
.remote.onn .btn, .remote.onn .rocker { box-shadow: 0 1px 3px rgba(0,0,0,.22), inset 0 1px 0 #fff; }
.remote.onn .app { box-shadow: 0 1px 3px rgba(0,0,0,.3); }
.remote.onn_pro .btn[data-key="VOLUME_MUTE"] { width: 32px; height: 32px; }
.remote.onn_pro .dpad { box-shadow: 0 3px 6px rgba(0,0,0,.35); }
.remote.onn_pro .dpad .dir ha-icon { opacity: .35; }
.remote.onn_pro .dpad .ok { box-shadow: 0 1px 3px rgba(0,0,0,.35); }
.remote.onn_pro .app { font-weight: 700; box-shadow: 0 1px 2px rgba(0,0,0,.3); }

/* playback row */
.row.playback .btn { width: 36px; height: 36px; }

/* apps */
.apps { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; width: 100%; }
.app.icon { display: grid; place-items: center; padding: 0; }
.app.icon ha-icon { --mdc-icon-size: 20px; }
.app { height: 30px; border-radius: 15px; border: none; background: var(--app); color: var(--app-fg);
  font-size: 11px; font-weight: 600; letter-spacing: .03em; padding: 0 8px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  box-shadow: 0 2px 3px rgba(0,0,0,.3), inset 0 1px 0 rgba(255,255,255,.08); }
.app.iptv { box-shadow: 0 0 0 1.5px var(--voice), 0 2px 3px rgba(0,0,0,.3); }
.app.pressed { transform: scale(.96); filter: brightness(1.25); }

/* big pill button (onn 4K Pro "Free TV" position) */
.big { width: 100%; height: 38px; border-radius: 19px; border: none; background: var(--big); color: var(--big-fg);
  font-size: 13px; font-weight: 700; letter-spacing: .04em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  box-shadow: 0 3px 6px rgba(0,0,0,.4), inset 0 1px 0 rgba(255,255,255,.25); }
.big.pressed { transform: scale(.97); filter: brightness(1.15); }

/* backlit keys */
.remote.lit ha-icon { filter: drop-shadow(0 0 3px rgba(190,210,255,.6)); }
.remote.lit .app, .remote.lit .ok, .remote.lit .lbl { text-shadow: var(--glow); }

/* playlist and IPTV app pickers (only when there's more than one to choose from) */
.plbar { width: 100%; display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 8px 16px; color: var(--primary-text-color); }
.plbar label { display: flex; align-items: center; gap: 8px; min-width: 0; max-width: 100%; }
.plbar ha-icon { --mdc-icon-size: 20px; color: var(--secondary-text-color); }
.plbar select { height: 36px; min-width: 150px; max-width: 100%; border-radius: 10px; border: 1px solid var(--divider-color);
  background: var(--card-background-color); color: var(--primary-text-color); padding: 0 10px; font: inherit; }

/* classic grid style */
.classic { flex: 1 1 260px; max-width: 420px; display: flex; flex-direction: column; gap: 10px; }
.grow { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }
.grow.one { grid-template-columns: 1fr; }
.gbtn.wide { display: flex; align-items: center; justify-content: center; gap: 8px; font: inherit; font-size: .95rem; }
.gstack { display: flex; flex-direction: column; gap: 10px; }
.gbtn { height: var(--g-h); border-radius: var(--g-r); border: none; padding: 0; background: var(--g-btn); color: var(--g-fg);
  display: grid; place-items: center; transition: transform .06s ease, filter .06s ease; }
.gbtn ha-icon { --mdc-icon-size: 24px; }
.gbtn.pressed { transform: scale(.96); filter: brightness(1.3); }
.gapps { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 6px; }
.gapp { height: var(--g-h); border-radius: var(--g-r); border: none; background: var(--g-app); color: var(--g-app-fg);
  display: flex; align-items: center; gap: 10px; padding: 0 16px; font-size: 14px; font-weight: 500; text-align: left; min-width: 0; }
.gapp span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.gapp ha-icon { --mdc-icon-size: 22px; flex: none; }
.gapp.iptv { box-shadow: inset 0 0 0 2px var(--g-accent); }
.gapp.pressed { transform: scale(.97); filter: brightness(1.25); }

/* IPTV panel */
.panel { flex: 1 1 230px; max-width: 320px; display: flex; flex-direction: column; gap: 14px; }
.now { display: flex; gap: 12px; align-items: center; min-height: 52px; padding: 8px 10px; border-radius: 12px;
  background: var(--secondary-background-color); }
.now img { width: 48px; height: 36px; object-fit: contain; border-radius: 4px; background: rgba(0,0,0,.08); }
.now .ph { width: 48px; height: 36px; display: grid; place-items: center; color: var(--secondary-text-color); }
.now .t { font-weight: 500; color: var(--primary-text-color); line-height: 1.2; }
.now .s { font-size: .82rem; color: var(--secondary-text-color); }
.now .info { flex: 1; min-width: 0; }
.now .p { font-size: .85rem; color: var(--primary-text-color); opacity: .9; margin: 2px 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.now .p .nx { display: block; font-size: .78rem; color: var(--secondary-text-color); overflow: hidden; text-overflow: ellipsis; }
.now .fav { flex: none; background: none; border: 0; padding: 6px; border-radius: 50%; color: var(--secondary-text-color); cursor: pointer; }
.now .fav.on { color: #f5b301; }
.now .bar { height: 3px; border-radius: 2px; background: var(--divider-color); margin: 4px 0 3px; overflow: hidden; }
.now .bar span { display: block; height: 100%; background: var(--primary-color); border-radius: 2px; }
/* show_remote: false - the panel alone, full width */
.wrap.compact { padding: 14px 14px; }
.wrap.compact .panel { max-width: none; flex-basis: 100%; }
.favs { display: flex; flex-wrap: wrap; gap: 6px; }
.favs:empty { display: none; }
.favs button { border: 1px solid var(--divider-color); background: var(--card-background-color); color: var(--primary-text-color);
  border-radius: 16px; padding: 5px 11px; font-size: .85rem; cursor: pointer; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.favs button .num { color: var(--secondary-text-color); margin-right: 5px; font-variant-numeric: tabular-nums; }
.favs button.pressed { filter: brightness(.9); transform: scale(.97); }
.entry { height: 40px; border-radius: 10px; display: grid; place-items: center; font-size: 1.4rem; font-variant-numeric: tabular-nums;
  letter-spacing: .15em; background: var(--secondary-background-color); color: var(--primary-text-color); }
.entry.empty { font-size: .9rem; letter-spacing: normal; color: var(--secondary-text-color); }
.pad { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.pad button { height: 42px; border-radius: 10px; border: 1px solid var(--divider-color); background: var(--card-background-color);
  color: var(--primary-text-color); font-size: 1.1rem; font-variant-numeric: tabular-nums; }
.pad button.go { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: transparent; }
.pad button.pressed { filter: brightness(.9); transform: scale(.97); }
.favdd label { display: flex; align-items: center; gap: 8px; }
.favdd ha-icon { --mdc-icon-size: 20px; color: var(--iptv-favorite-color, #f5b301); flex: none; }
.favdd select { flex: 1; min-width: 0; height: 38px; border-radius: 10px; border: 1px solid var(--divider-color);
  background: var(--card-background-color); color: var(--primary-text-color); padding: 0 8px; font: inherit; }
.favdd[hidden] { display: none; }
.dd { display: flex; flex-direction: column; gap: 8px; }
.dd label { display: flex; align-items: center; gap: 8px; }
.dd ha-icon { --mdc-icon-size: 20px; color: var(--secondary-text-color); flex: none; }
.dd select { flex: 1; min-width: 0; height: 38px; border-radius: 10px; border: 1px solid var(--divider-color);
  background: var(--card-background-color); color: var(--primary-text-color); padding: 0 8px; font: inherit; }
.dd .hint { font-size: .8rem; color: var(--secondary-text-color); }
.dd .hint:empty { display: none; }
.dd[hidden] { display: none; }
.search input { width: 100%; box-sizing: border-box; height: 38px; border-radius: 10px; border: 1px solid var(--divider-color);
  padding: 0 12px; background: var(--card-background-color); color: var(--primary-text-color); font: inherit; }
.results { max-height: 230px; overflow-y: auto; margin-top: 6px; display: flex; flex-direction: column; }
.results button { display: flex; align-items: center; gap: 10px; text-align: left; border: none; background: transparent;
  color: var(--primary-text-color); padding: 6px 4px; border-radius: 8px; }
.results button:hover { background: var(--secondary-background-color); }
.results img, .results .ph { width: 32px; height: 24px; object-fit: contain; flex: none; color: var(--secondary-text-color); }
.results .num { color: var(--secondary-text-color); font-variant-numeric: tabular-nums; min-width: 2.5em; }
.results .grp { margin-left: auto; font-size: .75rem; color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 40%; }
.muted { color: var(--secondary-text-color); font-size: .85rem; padding: 4px; }
/* Assist strip: what was heard and the answer (voice button) */
.assist { display: flex; flex-direction: column; gap: 4px; margin: 0 0 10px; padding: 8px 12px; border-radius: 12px;
  background: var(--secondary-background-color, rgba(127,127,127,.12)); font-size: .9rem; line-height: 1.3; }
.assist[hidden], .assist [hidden] { display: none; }
.assist .said { color: var(--secondary-text-color); font-style: italic; }
.assist .reply { color: var(--primary-text-color); }
.assist .reply.err { color: var(--error-color, #db4437); }
.assist input { font: inherit; padding: 6px 10px; border-radius: 8px; border: 1px solid var(--divider-color); background: var(--card-background-color); color: var(--primary-text-color); }
.listening { animation: iptv-listen 1.1s ease-in-out infinite; }
@keyframes iptv-listen { 50% { box-shadow: 0 0 0 7px rgba(234, 67, 53, .45); } }
`;

// The voice key runs Home Assistant Assist as if asked from this TV (its device), so "watch
// ESPN" tunes this TV. voice_button: device sends the key to the box's own assistant instead.
const VOICE_KEYS = new Set(["ASSIST", "SEARCH"]);
const ASSIST_MAX_MS = 15000; // stop listening after this long even without a pause
const ASSIST_CHUNK = 4096; // samples per audio message sent to Home Assistant
const RECORDER_WORKLET = `class IptvRecorder extends AudioWorkletProcessor {
  process(inputs) { const ch = inputs[0] && inputs[0][0]; if (ch) this.port.postMessage(ch.slice(0)); return true; }
}
registerProcessor("iptv-recorder", IptvRecorder);`;

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/** Options the card uses when the YAML leaves them out. */
const REMOTE_DEFAULTS = {
  show_remote: true, show_now_playing: true, show_favorites: true, favorites_style: "dropdown", show_numpad: false,
  show_dropdowns: true, show_search: true, show_playlist_picker: true, show_app_picker: true, voice_button: "assist",
  assist_speak: true, hide_missing_apps: true, transparent: false,
};

class IPTVRemoteCard extends HTMLElement {
  setConfig(config) {
    if (!config || !config.entity) throw new Error("Set 'entity' to a media player");
    if (config.style && config.style !== "auto" && !SKINS[config.style]) {
      throw new Error(`Unknown style '${config.style}'. Use auto, ${Object.keys(SKINS).join(", ")}`);
    }
    this._config = { ...REMOTE_DEFAULTS, ...config };
    this._rendered = false;
    if (this._hass) this._render();
  }

  connectedCallback() {
    // Move the program progress bar on every minute.
    clearInterval(this._tick);
    this._tick = setInterval(() => {
      if (!this._hass || !this._rendered) return;
      this._lastNow = undefined;
      this._updateNowPlaying();
    }, 60000);
  }

  disconnectedCallback() {
    clearInterval(this._tick);
    // Leaving the page: release the microphone and end any Assist run.
    this._assistStopRecording();
    this._assistUnsub?.();
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._config) return;
    // Re-draw when the TV's IPTV app changes (so the big button / IPTV button show
    // the new app's name), or when its playlists or active playlist change.
    const a = this._linkedSelect()?.attributes || {};
    const appName = a.iptv_app_name || null;
    const appSel = this._appSelect();
    const playlists = `${a.playlist_id || ""}|${(a.playlists || []).map((p) => `${p.id}:${p.name}`).join(",")}`
      + `|${appSel ? `${appSel.state}:${(appSel.attributes.options || []).join(",")}` : ""}`;
    if (!this._rendered || appName !== this._appName || playlists !== this._playlists) {
      this._appName = appName;
      this._playlists = playlists;
      this._render();
    }
    this._updateNowPlaying();
  }

  /** Open an app; with no package, the playlist's default IPTV app. */
  _launch(app) {
    return this._call("launch_app", app ? { app } : this._playlistData({}));
  }

  getCardSize() { return 9; }
  getGridOptions() { return { columns: 12, min_columns: 6 }; }

  static getConfigElement() { return document.createElement("iptv-remote-card-editor"); }

  /** The editor's form (Home Assistant's ha-form schema, labels and help). */
  static configForm() {
    return {
      schema: [
        { name: "entity", required: true, selector: { entity: { domain: "media_player" } } },
        { name: "tvs", selector: { entity: { domain: "media_player", multiple: true } } },
        { name: "tv_group", selector: { text: {} } },
        {
          name: "style",
          selector: {
            select: {
              mode: "dropdown",
              options: [
                { value: "auto", label: "Auto (match the device)" },
                { value: "onn", label: "onn 4K" },
                { value: "onn_pro", label: "onn 4K Pro" },
                { value: "firetv", label: "Fire TV Stick" },
                { value: "streamer", label: "Google TV Streamer" },
                { value: "appletv", label: "Apple TV 4K (Siri Remote)" },
                { value: "shield", label: "NVIDIA SHIELD" },
                { value: "roku", label: "Roku" },
                { value: "classic", label: "Classic grid (Bubble style)" },
              ],
            },
          },
        },
        { name: "name", selector: { text: {} } },
        { name: "show_remote", selector: { boolean: {} } },
        { name: "show_numpad", selector: { boolean: {} } },
        { name: "show_now_playing", selector: { boolean: {} } },
        { name: "show_favorites", selector: { boolean: {} } },
        {
          name: "favorites_style",
          selector: { select: { mode: "dropdown", options: [
            { value: "dropdown", label: "Dropdown (with add / remove)" },
            { value: "buttons", label: "Buttons" },
          ] } },
        },
        { name: "show_dropdowns", selector: { boolean: {} } },
        { name: "show_search", selector: { boolean: {} } },
        { name: "show_playlist_picker", selector: { boolean: {} } },
        { name: "show_app_picker", selector: { boolean: {} } },
        { name: "hide_missing_apps", selector: { boolean: {} } },
        {
          name: "voice_button",
          selector: { select: { mode: "dropdown", options: [
            { value: "assist", label: "Home Assistant Assist, for this TV" },
            { value: "device", label: "The box's own assistant (Google, Alexa...)" },
            { value: "none", label: "Hide the voice button" },
          ] } },
        },
        { name: "assist_pipeline", selector: { assist_pipeline: { include_last_used: false } } },
        { name: "assist_speak", selector: { boolean: {} } },
        { name: "transparent", selector: { boolean: {} } },
        ...Array.from({ length: APP_SLOTS }, (_, i) => ({
          type: "expandable",
          name: `app_slot_${i + 1}`,
          flatten: true,
          title: `App button ${i + 1}`,
          schema: [
            {
              name: `app_${i + 1}`,
              selector: { select: { mode: "dropdown", options: [
                { value: "default", label: "The style's own" },
                ...Object.entries(APP_PRESETS).map(([value, p]) => ({ value, label: p.label || p.name })),
                { value: "custom", label: "Other app (type its package below)" },
                { value: "none", label: "No button" },
              ] } },
            },
            { name: `app_${i + 1}_app`, selector: { text: {} } },
            { name: `app_${i + 1}_name`, selector: { text: {} } },
            { name: `app_${i + 1}_icon`, selector: { icon: {} } },
          ],
        })),
      ],
      computeHelper: (s) =>
        /^app_1$/.test(s.name) ? "Not used when the card's YAML has an apps: list." :
        s.name === "tvs" ? "Channel changes (dropdown, favorites, number pad, search, channel up/down) also go to these TVs, at the same time. Other keys and volume stay on the media player above." :
        s.name === "tv_group" ? "Or the name of a TV group set up under IPTV Manager." : undefined,
      computeLabel: (s) =>
        /^app_\d+$/.test(s.name) ? "App" :
        /^app_\d+_app$/.test(s.name) ? "Package (for Other app, e.g. com.example.app)" :
        /^app_\d+_name$/.test(s.name) ? "Button text (empty: the app's name)" :
        /^app_\d+_icon$/.test(s.name) ? "Icon instead of text (optional)" :
        ({ entity: "Media player", tvs: "Also change the channel on", tv_group: "Also change the channel on this TV group", style: "Remote style", name: "Title", show_remote: "Show the remote (off: just now playing, favorites, dropdowns and search)", show_now_playing: "Show now playing", show_favorites: "Show favorite channels", favorites_style: "Favorites as", show_numpad: "Show channel number pad", show_dropdowns: "Show category and channel dropdowns", show_search: "Show channel search", show_playlist_picker: "Show playlist picker (players in several playlists)", show_app_picker: "Show IPTV app picker (boxes with several IPTV apps)", hide_missing_apps: "Hide app buttons for apps that aren't installed (ADB, Roku, Apple TV)", voice_button: "Voice button", assist_pipeline: "Assist pipeline (empty: your preferred one)", assist_speak: "Speak Assist's answer on this phone or tablet", transparent: "Transparent background (inside a pop-up)" }[s.name]),
    };
  }

  static getStubConfig(hass) {
    const linked = Object.values(hass.states).find((s) => s.entity_id.startsWith("select.") && s.attributes.media_player && "channel_name" in s.attributes);
    const any = Object.keys(hass.states).find((e) => e.startsWith("media_player."));
    return { entity: linked ? linked.attributes.media_player : any || "media_player.example", style: "auto" };
  }

  /* ----------------------------------------------------------- helpers */
  _skinName() {
    const style = this._config.style;
    if (style && style !== "auto") return style;
    const ent = this._hass.entities?.[this._config.entity];
    const dev = ent?.device_id ? this._hass.devices?.[ent.device_id] : undefined;
    const text = `${dev?.manufacturer || ""} ${dev?.model || ""} ${dev?.name || ""} ${this._config.entity}`.toLowerCase();
    if (/amazon|fire ?tv|firestick|aft/.test(text)) return "firetv";
    if (/streamer/.test(text)) return "streamer";
    if (/apple/.test(text)) return "appletv";
    if (/nvidia|shield/.test(text)) return "shield";
    if (/roku/.test(text)) return "roku";
    if (/4k ?pro|onn.*pro/.test(text)) return "onn_pro";
    return "onn";
  }

  /** The player's channel selects, one per playlist it's in. */
  /** The TV's IPTV channel select (its attributes describe the TV for the card). */
  _linkedSelects() {
    return Object.values(this._hass.states).filter(
      (s) => s.entity_id.startsWith("select.") && s.attributes.media_player === this._config.entity && "channel_name" in s.attributes
    );
  }

  /** The TV's IPTV app select (Android boxes), if it has one. */
  _appSelect() {
    return Object.values(this._hass.states).find(
      (s) => s.entity_id.startsWith("select.") && s.attributes.media_player === this._config.entity && Array.isArray(s.attributes.apps)
    );
  }

  /** The active playlist's channel select (its data drives search, number pad, now playing). */
  _linkedSelect() {
    const all = this._linkedSelects();
    return all.find((s) => Array.isArray(s.attributes.playlists)) || all[0];
  }

  _haptic(type = "light") {
    this.dispatchEvent(new CustomEvent("haptic", { detail: type, bubbles: true, composed: true }));
  }

  _toast(message) {
    this.dispatchEvent(new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true }));
  }

  async _call(service, data = {}) {
    try {
      await this._hass.callService("iptv_manager", service, { entity_id: this._config.entity, ...data });
    } catch (err) {
      this._toast(err?.message || String(err));
    }
  }

  /** "Channels also change on: Lounge TV, Roku TV" under the title (tvs / tv_group). */
  _togetherHint() {
    const together = this._together();
    if (!together) return "";
    const names = together.extra.map((e) => this._hass?.states[e]?.attributes.friendly_name || e);
    if (together.group) names.push(together.group);
    return `<div class="together"><ha-icon icon="mdi:television-shimmer"></ha-icon>Channels also change on: ${esc(names.join(", "))}</div>`;
  }

  /** The other TVs that change channel together with this one (tvs / tv_group options). */
  _together() {
    const extra = [].concat(this._config.tvs || []).filter((e) => typeof e === "string" && e && e !== this._config.entity);
    const group = typeof this._config.tv_group === "string" ? this._config.tv_group.trim() : "";
    return extra.length || group ? { extra, group } : null;
  }

  /** A channel action for this TV and, with tvs / tv_group, the others too. Together, the
   * channel comes from this TV's active playlist and each other TV finds it in its own, so
   * the playlist is only sent when `keepPlaylist` (a search result from a given playlist). */
  async _tuneAll(service, data = {}, keepPlaylist = false) {
    const together = this._together();
    if (!together) return this._call(service, data);
    const body = { ...data, entity_id: [this._config.entity, ...together.extra] };
    if (together.group) body.tv_group = together.group;
    if (!keepPlaylist) delete body.playlist;
    try {
      await this._hass.callService("iptv_manager", service, body);
    } catch (err) {
      this._toast(err?.message || String(err));
    }
  }

  _key(key, hold = false) {
    if (!hold && (key === "CHANNEL_UP" || key === "CHANNEL_DOWN") && this._together()) return this._tuneAll("send_key", { key });
    return this._call("send_key", hold ? { key, hold: true } : { key });
  }

  /** Press handling with hold-to-repeat and keyboard support. */
  _bind(el, fn, repeat = false) {
    let delay, interval;
    const stop = () => { clearTimeout(delay); clearInterval(interval); el.classList.remove("pressed"); };
    el.addEventListener("pointerdown", (ev) => {
      if (ev.button !== undefined && ev.button !== 0) return;
      ev.preventDefault();
      el.setPointerCapture?.(ev.pointerId);
      el.classList.add("pressed");
      this._haptic();
      fn();
      if (repeat) delay = setTimeout(() => (interval = setInterval(fn, 220)), 450);
    });
    ["pointerup", "pointercancel", "lostpointercapture"].forEach((t) => el.addEventListener(t, stop));
    el.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); fn(); }
    });
  }

  /** Tap = normal press on release; hold past HOLD_MS = long press (sent once). */
  _bindHold(el, fn) {
    const HOLD_MS = 500;
    let timer = null;
    const reset = () => { clearTimeout(timer); timer = null; el.classList.remove("pressed"); };
    el.addEventListener("pointerdown", (ev) => {
      if (ev.button !== undefined && ev.button !== 0) return;
      ev.preventDefault();
      el.setPointerCapture?.(ev.pointerId);
      el.classList.add("pressed");
      this._haptic();
      clearTimeout(timer);
      timer = setTimeout(() => { timer = null; this._haptic("medium"); fn(true); }, HOLD_MS);
    });
    el.addEventListener("pointerup", () => { if (timer) fn(false); reset(); });
    ["pointercancel", "lostpointercapture"].forEach((t) => el.addEventListener(t, reset));
    el.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); fn(false); }
    });
  }

  /* ------------------------------------------------------------ assist */
  _voiceAssist() { return !["device", "none"].includes(this._config.voice_button); }

  /** Voice key: start listening, or stop when already listening. Without a microphone
   * (a page that isn't https, an old browser), a text box asks instead. */
  _assist() {
    if (this._rec) return this._assistStopRecording();
    const canRecord = window.isSecureContext && navigator.mediaDevices?.getUserMedia && window.AudioWorkletNode;
    if (!canRecord) return this._assistAsk();
    this._assistListen();
  }

  _assistAsk() {
    const box = this.shadowRoot?.querySelector(".assist");
    const input = box?.querySelector(".ask");
    if (!input) return;
    clearTimeout(this._assistHide);
    input.hidden = !input.hidden;
    box.hidden = input.hidden && !this._assistState?.visible;
    if (!input.hidden) input.focus();
  }

  /** Show what was heard and the answer; hide the strip a while after the run ends. */
  _assistShow(said, reply, error = false) {
    // Kept on the card, so a redraw (installed apps arriving, an app switch) keeps it.
    const st = (this._assistState ||= { said: "", reply: "", error: false });
    st.visible = true;
    if (said !== undefined) st.said = said;
    if (reply !== undefined) { st.reply = reply; st.error = !!error; }
    clearTimeout(this._assistHide);
    this._assistPaint();
  }

  _assistPaint() {
    const box = this.shadowRoot?.querySelector(".assist");
    const st = this._assistState;
    if (!box || !st) return;
    box.hidden = !st.visible && box.querySelector(".ask").hidden;
    box.querySelector(".said").textContent = st.said;
    const el = box.querySelector(".reply");
    el.textContent = st.reply;
    el.classList.toggle("err", st.error);
  }

  _assistDone() {
    clearTimeout(this._assistHide);
    this._assistHide = setTimeout(() => {
      if (this._assistState) this._assistState.visible = false;
      this._assistPaint();
    }, 12000);
  }

  _setListening(on) {
    this.shadowRoot?.querySelectorAll("[data-key]").forEach((el) => {
      if (VOICE_KEYS.has(el.dataset.key)) el.classList.toggle("listening", on);
    });
  }

  _assistText(text) {
    this._assistShow(`\u201c${text}\u201d`, "\u2026");
    this._assistRun({ text }, false).catch((err) => { this._assistShow(undefined, err?.message || String(err), true); this._assistDone(); });
  }

  async _assistListen() {
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch (err) {
      this._assistShow("", `Microphone not available (${err?.message || err}). Type instead:`, true);
      return this._assistAsk();
    }
    const ctx = new AudioContext();
    const url = URL.createObjectURL(new Blob([RECORDER_WORKLET], { type: "text/javascript" }));
    try {
      await ctx.audioWorklet.addModule(url);
    } finally {
      URL.revokeObjectURL(url);
    }
    const node = new AudioWorkletNode(ctx, "iptv-recorder");
    ctx.createMediaStreamSource(stream).connect(node);
    // Audio is queued until Home Assistant names the stream's handler id (run-start).
    this._audio = { handler: null, queue: [], ended: false };
    this._rec = { stream, ctx, node, parts: [], length: 0 };
    node.port.onmessage = (ev) => this._assistAudio(ev.data);
    this._setListening(true);
    this._haptic("medium");
    this._assistShow("Listening\u2026", "");
    this._recTimer = setTimeout(() => this._assistStopRecording(), ASSIST_MAX_MS);
    try {
      await this._assistRun({ sample_rate: ctx.sampleRate }, true);
    } catch (err) {
      this._assistStopRecording();
      this._assistShow("", err?.message || String(err), true);
      this._assistDone();
    }
  }

  /** Recorder frames (float) -> 16-bit PCM messages of ASSIST_CHUNK samples. */
  _assistAudio(frame, flush = false) {
    const rec = this._rec;
    if (!rec) return;
    if (frame) { rec.parts.push(frame); rec.length += frame.length; }
    if (!rec.length || (!flush && rec.length < ASSIST_CHUNK)) return;
    const pcm = new Int16Array(rec.length);
    let i = 0;
    for (const part of rec.parts) for (const v of part) pcm[i++] = Math.max(-1, Math.min(1, v)) * 0x7fff;
    rec.parts = [];
    rec.length = 0;
    this._assistSend(new Uint8Array(pcm.buffer));
  }

  /** One binary message: the handler id byte, then the audio (none = end of audio). */
  _assistSend(bytes) {
    const audio = this._audio;
    if (!audio) return;
    if (audio.handler === null) return void audio.queue.push(bytes);
    const msg = new Uint8Array(1 + bytes.length);
    msg[0] = audio.handler;
    msg.set(bytes, 1);
    this._hass.connection.socket.send(msg);
  }

  _assistStopRecording() {
    clearTimeout(this._recTimer);
    const rec = this._rec;
    if (!rec) return;
    this._assistAudio(null, true);
    this._rec = null;
    rec.stream.getTracks().forEach((t) => t.stop());
    rec.ctx.close().catch(() => {});
    this._setListening(false);
    const audio = this._audio;
    if (audio && !audio.ended) {
      audio.ended = true;
      if (audio.handler !== null) this._assistSend(new Uint8Array(0));
    }
  }

  /** Run the Assist pipeline as this TV's device, so IPTV Manager's intents pick this TV. */
  async _assistRun(input, audio) {
    const ent = this._hass.entities?.[this._config.entity];
    const msg = {
      type: "assist_pipeline/run",
      start_stage: audio ? "stt" : "intent",
      end_stage: this._config.assist_speak === false ? "intent" : "tts",
      input,
    };
    if (ent?.device_id) msg.device_id = ent.device_id;
    if (this._config.assist_pipeline) msg.pipeline = this._config.assist_pipeline;
    // Keep the conversation for follow-ups ("which TV?" -> "the bar") for 5 minutes.
    if (this._assistConv && Date.now() - this._assistConvAt < 300000) msg.conversation_id = this._assistConv;
    this._assistUnsub?.();
    let unsub = null;
    let finished = false;
    const finish = () => {
      finished = true;
      if (unsub) { unsub(); unsub = null; }
      if (this._assistUnsub === stop) this._assistUnsub = null;
      this._assistDone();
    };
    const stop = () => finish();
    this._assistUnsub = stop;
    unsub = await this._hass.connection.subscribeMessage((ev) => {
      const d = ev.data || {};
      switch (ev.type) {
        case "run-start": {
          const a = this._audio;
          if (audio && a) {
            a.handler = d.runner_data?.stt_binary_handler_id ?? null;
            if (a.handler !== null) {
              a.queue.splice(0).forEach((b) => this._assistSend(b));
              if (a.ended) this._assistSend(new Uint8Array(0));
            }
          }
          break;
        }
        case "stt-vad-end":
          this._assistStopRecording();
          break;
        case "stt-end":
          this._assistStopRecording();
          this._assistShow(d.stt_output?.text ? `\u201c${d.stt_output.text}\u201d` : "", "\u2026");
          break;
        case "intent-end": {
          const out = d.intent_output || {};
          const resp = out.response || {};
          if (out.conversation_id) { this._assistConv = out.conversation_id; this._assistConvAt = Date.now(); }
          this._assistShow(undefined, resp.speech?.plain?.speech || "Done", resp.response_type === "error");
          break;
        }
        case "tts-end":
          if (d.tts_output?.url) {
            try {
              new Audio(this._hass.hassUrl(d.tts_output.url)).play()?.catch?.(() => {});
            } catch (_err) { /* no audio output: the answer is on the card */ }
          }
          break;
        case "error":
          this._assistStopRecording();
          this._assistShow(undefined, d.message || d.code || "Assist failed", true);
          finish();
          break;
        case "run-end":
          finish();
          break;
      }
    }, msg);
    if (finished && unsub) { unsub(); unsub = null; }
  }

  /* ------------------------------------------------------------ render */
  /** Fetch the player's installed packages once (retry after 5 min if unknown). */
  _loadInstalled() {
    const entity = this._config.entity;
    if (this._config.hide_missing_apps === false || !this._hass?.callWS || this._installedPending) return;
    const fresh = this._installedFor === entity && (this._installed || Date.now() - this._installedAt < 300000);
    if (fresh) return;
    this._installedPending = true;
    this._hass
      .callWS({ type: "iptv_manager/installed_apps", entity_id: entity })
      .then((res) => (Array.isArray(res?.packages) ? new Set(res.packages) : null))
      .catch(() => null)
      .then((installed) => {
        const changed = this._installedFor !== entity || String([...(installed || [])]) !== String([...(this._installed || [])]);
        this._installed = installed;
        this._installedFor = entity;
        this._installedAt = Date.now();
        this._installedPending = false;
        if (changed && this._rendered) this._render();
      });
  }

  _render() {
    const skinName = this._skinName();
    const skin = SKINS[skinName];
    const root = this.shadowRoot || this.attachShadow({ mode: "open" });
    const vars = Object.entries(skin.vars).map(([k, v]) => `${k}:${v}`).join(";");
    const sel = this._linkedSelect();
    const iptvName = sel?.attributes.iptv_app_name || "IPTV";
    // Hide buttons for apps that aren't on the device (ADB players report their
    // packages; when the list is unknown every button is shown).
    this._loadInstalled();
    const installed = this._config.hide_missing_apps !== false ? this._installed : null;
    // The IPTV app (e.g. TvLok) is hidden too when the device doesn't have it (a Roku).
    const iptvApp = sel?.attributes.iptv_app && sel.attributes.iptv_app !== "none" ? sel.attributes.iptv_app : null;
    const apps = this._appButtons(skin, skinName)
      .map((a) => (a.app ? a : { ...a, name: a.name === "IPTV" ? iptvName : a.name, iptv: true }))
      .filter((a) => !installed || installed.has(a.iptv ? iptvApp || "" : a.app) || (a.iptv && !iptvApp));

    // Configurable buttons: { key: "TV_INPUT" } sends a key, { app: "pkg" } opens an
    // app, {} opens the playlist's default IPTV app.
    const star = this._config.star || skin.star || { key: "BOOKMARK" };
    const big = this._config.big_button || skin.big || {};
    const bigLabel = big.name && big.name !== "IPTV" ? big.name : iptvName;
    this._actions = { star, big };

    const btn = (key) => {
      if (key === null) return `<span class="spacer"></span>`;
      if (Array.isArray(key)) return `<div class="stack">${key.map(btn).join("")}</div>`;
      if (key === "STAR") {
        const label = esc(star.label || star.name || "Star");
        return `<button class="btn" data-action="star" title="${label}" aria-label="${label}"><ha-icon icon="${skin.icons?.STAR || "mdi:star-outline"}"></ha-icon></button>`;
      }
      if (key === "VOLUME") return this._rocker(skin.plain_volume ? "" : "VOL", "VOLUME_UP", "VOLUME_DOWN", "mdi:plus", "mdi:minus");
      if (key === "CHANNEL") return this._rocker(skin.plain_channel ? "" : "CH", "CHANNEL_UP", "CHANNEL_DOWN", "mdi:chevron-up", "mdi:chevron-down");
      const b = BUTTONS[key];
      if (VOICE_KEYS.has(key) && this._config.voice_button === "none") return `<span class="spacer"></span>`;
      return `<button class="btn ${b.cls || ""} ${skin.classes?.[key] || ""}" data-key="${key}" ${b.repeat ? "data-repeat" : ""} ${b.hold ? "data-hold" : ""} title="${b.label}" aria-label="${b.label}"><ha-icon icon="${skin.icons?.[key] || b.icon}"></ha-icon></button>`;
    };

    const body = skin.grid ? this._gridBody(skin, apps) : skin.layout.map((item) => {
      if (item === "DPAD") {
        return `<div class="dpad">
          <button class="dir up" data-key="DPAD_UP" data-repeat aria-label="Up"><ha-icon icon="mdi:chevron-up"></ha-icon></button>
          <button class="dir left" data-key="DPAD_LEFT" data-repeat aria-label="Left"><ha-icon icon="mdi:chevron-left"></ha-icon></button>
          <button class="dir right" data-key="DPAD_RIGHT" data-repeat aria-label="Right"><ha-icon icon="mdi:chevron-right"></ha-icon></button>
          <button class="dir down" data-key="DPAD_DOWN" data-repeat aria-label="Down"><ha-icon icon="mdi:chevron-down"></ha-icon></button>
          <button class="ok" data-key="DPAD_CENTER" aria-label="OK">${esc(skin.ok_label ?? "OK")}</button>
        </div>`;
      }
      if (item === "BIG" && installed && !installed.has(big.app || iptvApp || "") && (big.app || iptvApp)) return "";
      if (item === "BIG") return `<button class="big" data-action="big" title="${esc(bigLabel)}">${esc(bigLabel)}</button>`;
      if (item === "PLAYBACK") return `<div class="row playback">${["MEDIA_REWIND", "MEDIA_PLAY_PAUSE", "MEDIA_FAST_FORWARD"].map(btn).join("")}</div>`;
      if (item === "APPS") {
        return `<div class="apps">${apps
          .map((a, i) => `<button class="app ${a.iptv ? "iptv" : ""} ${a.icon ? "icon" : ""}" data-app="${i}" title="Open ${esc(a.name)}" aria-label="Open ${esc(a.name)}"${a.color ? ` style="color:${esc(a.color)}"` : ""}>${a.icon ? `<ha-icon icon="${esc(a.icon)}"></ha-icon>` : esc(a.name)}</button>`)
          .join("")}</div>`;
      }
      return `<div class="row ${item.length === 2 ? "n2" : ""}">${item.map(btn).join("")}</div>`;
    }).join("");

    const title = this._config.name ?? "";
    const pad = this._config.show_numpad
      ? `<div class="entry empty">Enter channel number</div>
         <div class="pad">${[1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => `<button data-digit="${n}">${n}</button>`).join("")}
           <button data-digit="del" aria-label="Delete"><ha-icon icon="mdi:backspace-outline"></ha-icon></button>
           <button data-digit="0">0</button>
           <button data-digit="go" class="go" aria-label="Tune"><ha-icon icon="mdi:check"></ha-icon></button></div>`
      : "";
    const now = this._config.show_now_playing ? `<div class="now"></div>` : "";
    const favs = !this._config.show_favorites ? ""
      : this._config.favorites_style === "buttons" ? `<div class="favs"></div>`
      : `<div class="favdd"><label title="Favorites"><ha-icon icon="mdi:star"></ha-icon><select class="fav" aria-label="Favorites"></select></label></div>`;
    const dropdowns = this._config.show_dropdowns
      ? `<div class="dd">
           <label title="Category"><ha-icon icon="mdi:folder-play"></ha-icon><select class="grp" aria-label="Category"></select></label>
           <label title="Channel"><ha-icon icon="mdi:television-classic"></ha-icon><select class="chn" aria-label="Channel"></select></label>
           <div class="hint"></div></div>`
      : "";
    const search = this._config.show_search
      ? `<div class="search"><input type="search" placeholder="Search channels\u2026" aria-label="Search channels"><div class="results"></div></div>`
      : "";

    const lists = sel?.attributes.playlists || [];
    const playlistPicker = this._config.show_playlist_picker !== false && lists.length > 1
      ? `<label title="Playlist"><ha-icon icon="mdi:playlist-play"></ha-icon><select class="pl" aria-label="Playlist">${lists
          .map((p) => `<option value="${esc(p.id)}" ${p.id === sel.attributes.playlist_id ? "selected" : ""}>${esc(p.name || "Playlist")}</option>`)
          .join("")}</select></label>`
      : "";
    // IPTV app picker: only when the box has two or more IPTV apps. Switching reloads
    // IPTV Manager for a few seconds, so it's a dropdown, not a long press.
    const appSel = this._appSelect();
    const appOptions = appSel?.attributes.options || [];
    const appPicker = this._config.show_app_picker !== false && appOptions.length > 1
      ? `<label title="IPTV app"><ha-icon icon="mdi:application-cog"></ha-icon><select class="app" aria-label="IPTV app">${appOptions
          .map((o) => `<option value="${esc(o)}" ${o === appSel.state ? "selected" : ""}>${esc(o)}</option>`)
          .join("")}</select></label>`
      : "";
    const picker = playlistPicker || appPicker ? `<div class="plbar">${appPicker}${playlistPicker}</div>` : "";

    root.innerHTML = `<style>${CSS}</style>
      <ha-card class="${this._config.transparent ? "transparent" : ""}">
        <div class="wrap ${this._config.show_remote === false ? "compact" : ""}">
          ${title ? `<div class="title">${esc(title)}</div>` : ""}
          ${this._togetherHint()}
          ${picker}
          ${this._voiceAssist() ? `<div class="assist" hidden aria-live="polite"><div class="said"></div><div class="reply"></div><input type="text" class="ask" placeholder="Ask Home Assistant\u2026" aria-label="Ask Home Assistant" hidden></div>` : ""}
          ${this._config.show_remote === false ? "" : `<div class="${skin.grid ? "classic" : `remote ${skinName} ${skin.vars["--glow"] ? "lit" : ""}`}" style="${vars}" aria-label="${skin.label} remote">${body}</div>`}
          ${now || favs || pad || dropdowns || search ? `<div class="panel">${now}${favs}${pad}${dropdowns}${search}</div>` : ""}
        </div>
      </ha-card>`;

    root.querySelectorAll("[data-key]").forEach((el) => {
      if (VOICE_KEYS.has(el.dataset.key) && this._voiceAssist()) return this._bind(el, () => this._assist());
      if (el.hasAttribute("data-hold")) this._bindHold(el, (long) => this._key(el.dataset.key, long));
      else this._bind(el, () => this._key(el.dataset.key), el.hasAttribute("data-repeat"));
    });
    root.querySelectorAll("[data-action]").forEach((el) => {
      const action = this._actions[el.dataset.action];
      this._bind(el, () => (action.key ? this._key(action.key) : this._launch(action.app)));
    });
    root.querySelectorAll("[data-app]").forEach((el) => {
      const app = apps[Number(el.dataset.app)];
      this._bind(el, () => this._launch(app.app));
    });
    root.querySelector(".assist .ask")?.addEventListener("keydown", (ev) => {
      if (ev.key !== "Enter") return;
      const text = ev.target.value.trim();
      if (!text) return;
      ev.target.value = "";
      ev.target.hidden = true;
      this._assistText(text);
    });
    this._setListening(!!this._rec);
    this._assistPaint();
    this._digits = "";
    root.querySelectorAll("[data-digit]").forEach((el) => this._bind(el, () => this._digit(el.dataset.digit)));
    root.querySelector(".plbar .pl")?.addEventListener("change", (ev) => {
      this._haptic();
      this._call("set_active_playlist", { playlist: ev.target.value });
    });
    root.querySelector(".plbar .app")?.addEventListener("change", (ev) => {
      const app = this._appSelect();
      if (!app || ev.target.value === app.state) return;
      this._toast(`Switching the IPTV app to ${ev.target.value}\u2026`);
      // Redraw afterwards either way, so a failed switch shows the app still in use.
      this._pick(app.entity_id, ev.target.value).finally(() => { this._playlists = undefined; });
    });
    root.querySelector(".favdd .fav")?.addEventListener("change", (ev) => {
      const a = this._linkedSelect()?.attributes || {};
      const list = Array.isArray(a.favorites) ? a.favorites : [];
      const value = ev.target.value;
      this._haptic();
      if (value === "toggle") {
        this._call(a.channel_favorite ? "remove_favorite" : "add_favorite", this._playlistData({}));
      } else if (value.startsWith("f:") && list[Number(value.slice(2))]) {
        this._tuneAll("play_channel", this._playlistData({ channel: list[Number(value.slice(2))].name }));
      }
      // Back to the channel playing (or the placeholder) until the TV reports the change.
      this._lastFavs = undefined;
      this._updateFavorites();
    });
    root.querySelector(".dd .grp")?.addEventListener("change", (ev) => {
      const group = this._groupSelect();
      if (group) this._pick(group.entity_id, ev.target.value);
    });
    root.querySelector(".dd .chn")?.addEventListener("change", (ev) => {
      const sel = this._linkedSelect();
      if (!sel || !ev.target.value) return;
      // Options read "number \u00b7 name". Together: tune every TV by that number.
      const number = ev.target.value.split(" \u00b7 ")[0].trim();
      if (this._together() && /^\d+$/.test(number)) {
        this._haptic();
        this._tuneAll("play_channel", { channel: number });
      } else this._pick(sel.entity_id, ev.target.value);
    });
    this._lastDd = undefined;
    const input = root.querySelector(".search input");
    if (input) {
      let t;
      input.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => this._search(input.value), 300); });
    }
    this._rendered = true;
    this._lastNow = undefined;
    this._lastFavs = undefined;
    this._updateNowPlaying();
  }

  /** Body of a grid style: rows of three cells; an array cell stacks its keys. */
  /** The app buttons: the card's `apps:` list (entries may name a `preset`), else the
   * style's own, with the editor's slots (app_1..app_4) replacing them one by one. */
  _appButtons(skin, skinName) {
    const c = this._config;
    if (Array.isArray(c.apps)) {
      return c.apps.map((a) => {
        if (!a || !a.preset) return a;
        const { preset, ...own } = a;
        const base = presetApp(preset, skinName, this._installed) || {};
        if (own.name && !own.icon) delete base.icon; // own text replaces the preset's icon
        return { ...base, ...own };
      }).filter((a) => a && (a.name || a.app));
    }
    const base = skin.apps || [];
    const out = [];
    for (let i = 0; i < Math.max(APP_SLOTS, base.length); i++) {
      const n = i + 1;
      const choice = i < APP_SLOTS ? c[`app_${n}`] : undefined;
      let a;
      if (!choice || choice === "default") a = base[i] ? { ...base[i] } : null;
      else if (choice === "none") a = null;
      else if (choice === "custom") a = c[`app_${n}_app`] ? { name: c[`app_${n}_app`], app: String(c[`app_${n}_app`]).trim() } : null;
      else a = presetApp(choice, skinName, this._installed);
      if (!a) continue;
      if (i < APP_SLOTS && c[`app_${n}_name`]) { a.name = c[`app_${n}_name`]; delete a.icon; }
      if (i < APP_SLOTS && c[`app_${n}_icon`]) a.icon = c[`app_${n}_icon`];
      out.push(a);
    }
    return out;
  }

  _gridBody(skin, apps) {
    const key = (k, wide = false) => {
      const b = BUTTONS[k];
      const text = wide && VOICE_KEYS.has(k) ? `<span>${this._voiceAssist() ? "Ask Home Assistant" : esc(b.label)}</span>` : "";
      return `<button class="gbtn ${wide ? "wide" : ""}" data-key="${k}" ${b.repeat ? "data-repeat" : ""} ${b.hold ? "data-hold" : ""} title="${b.label}" aria-label="${b.label}"><ha-icon icon="${b.icon}"></ha-icon>${text}</button>`;
    };
    return skin.layout.map((row) => {
      if (Array.isArray(row) && row.length === 1 && typeof row[0] === "string") {
        if (VOICE_KEYS.has(row[0]) && this._config.voice_button === "none") return "";
        return `<div class="grow one">${key(row[0], true)}</div>`;
      }
      if (row === "APPS") {
        return `<div class="gapps">${apps
          .map((a, i) => {
            const icon = a.icon || (a.iptv ? "mdi:television-play" : "mdi:application-outline");
            return `<button class="gapp ${a.iptv ? "iptv" : ""}" data-app="${i}" title="Open ${esc(a.name)}"><ha-icon icon="${esc(icon)}"></ha-icon><span>${esc(a.name)}</span></button>`;
          })
          .join("")}</div>`;
      }
      return `<div class="grow">${row.map((cell) => (Array.isArray(cell) ? `<div class="gstack">${cell.map(key).join("")}</div>` : key(cell))).join("")}</div>`;
    }).join("");
  }

  _rocker(label, upKey, downKey, upIcon, downIcon) {
    return `<div class="rocker">
      <button data-key="${upKey}" data-repeat aria-label="${label || "Volume"} up"><ha-icon icon="${upIcon}"></ha-icon></button>
      ${label ? `<span class="lbl">${label}</span>` : ""}
      <button data-key="${downKey}" data-repeat aria-label="${label || "Volume"} down"><ha-icon icon="${downIcon}"></ha-icon></button>
    </div>`;
  }

  /* ------------------------------------------ category / channel dropdowns */
  /** The TV's channel group select (visible categories, All channels, Favorites). */
  _groupSelect() {
    return Object.values(this._hass.states).find(
      (s) => s.entity_id.startsWith("select.") && s.attributes.media_player === this._config.entity && s.attributes.channel_groups
    );
  }

  async _pick(entityId, option) {
    this._haptic();
    try {
      await this._hass.callService("select", "select_option", { entity_id: entityId, option });
    } catch (err) {
      this._toast(err?.message || String(err));
      this._lastDd = undefined;
      this._updateDropdowns();
    }
  }

  _updateDropdowns() {
    const box = this.shadowRoot?.querySelector(".dd");
    if (!box) return;
    const group = this._groupSelect();
    const sel = this._linkedSelect();
    const groups = group?.attributes.options || [];
    const channels = sel?.attributes.options || [];
    const key = JSON.stringify([group?.state, groups, sel?.state, channels, sel?.attributes.channel_number, sel?.attributes.channel_name, sel?.attributes.channels_in_group]);
    if (key === this._lastDd) return;
    this._lastDd = key;
    box.hidden = !group || !sel;
    if (box.hidden) return;
    const opt = (v, cur) => `<option value="${esc(v)}" ${v === cur ? "selected" : ""}>${esc(v)}</option>`;
    box.querySelector(".grp").innerHTML = groups.map((g) => opt(g, group.state)).join("");
    // The channel playing may not be in this list (another category, or past the first 500).
    const a = sel.attributes;
    const inList = channels.includes(sel.state);
    const first = !channels.length
      ? `<option value="" selected disabled>No channels in this category</option>`
      : inList ? ""
      : `<option value="" selected disabled>${a.channel_name ? `Playing: ${esc(a.channel_number)} \u00b7 ${esc(a.channel_name)}` : "Choose a channel\u2026"}</option>`;
    box.querySelector(".chn").innerHTML = first + channels.map((c) => opt(c, sel.state)).join("");
    // The entity lists at most 500 channels; channels_in_group is the category's real size.
    // The channel playing is added past the 500 when it's not among them: don't count it.
    const listed = Math.min(channels.length, 500);
    const total = Number(a.channels_in_group) || listed;
    const allChannels = group.state === groups[0];
    const capped = total > listed || (allChannels && listed >= 500);
    const count = total > listed ? `${listed} of ${total.toLocaleString()}` : `${listed}`;
    box.querySelector(".hint").textContent = !capped ? ""
      : allChannels ? `Showing the first ${count} channels. Pick a category to see all of its channels.`
      : `Showing the first ${count} channels in this category. Use search or the number pad for the rest.`;
  }

  /* -------------------------------------------------- now playing panel */
  _updateNowPlaying() {
    this._updateDropdowns();
    this._updateFavorites();
    const box = this.shadowRoot?.querySelector(".now");
    if (!box) return;
    const sel = this._linkedSelect();
    const player = this._hass.states[this._config.entity];
    const a = sel?.attributes || {};
    const key = JSON.stringify([a.channel_name, a.channel_number, a.channel_logo, a.channel_favorite, a.program_title, a.program_end,
      a.next_program_title, player?.state, player?.attributes.app_name]);
    if (key === this._lastNow) return;
    this._lastNow = key;
    const playerName = player?.attributes.friendly_name || this._config.entity;
    if (a.channel_name) {
      const time = (iso) => (iso ? new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : "");
      const until = time(a.program_end);
      // How far into the current program we are (moved on every minute by the timer).
      const t0 = Date.parse(a.program_start || ""), t1 = Date.parse(a.program_end || "");
      const pct = t1 > t0 ? Math.min(100, Math.max(0, ((Date.now() - t0) / (t1 - t0)) * 100)) : null;
      const bar = a.program_title && pct !== null ? `<div class="lounge" role="progressbar" aria-valuenow="${Math.round(pct)}" aria-valuemin="0" aria-valuemax="100" aria-label="Program progress"><span style="width:${pct.toFixed(1)}%"></span></div>` : "";
      const prog = a.program_title
        ? `<div class="p" title="${esc(a.program_title)}">${esc(a.program_title)}${until ? ` \u00b7 until ${esc(until)}` : ""}${
            a.next_program_title ? `<span class="nx">Next: ${esc(a.next_program_title)}${a.next_program_start ? ` \u00b7 ${esc(time(a.next_program_start))}` : ""}</span>` : ""}</div>`
        : "";
      const fav = sel
        ? `<button class="fav ${a.channel_favorite ? "on" : ""}" title="${a.channel_favorite ? "Remove from favorites" : "Add to favorites"}" aria-label="${a.channel_favorite ? "Remove from favorites" : "Add to favorites"}" aria-pressed="${a.channel_favorite ? "true" : "false"}"><ha-icon icon="${a.channel_favorite ? "mdi:star" : "mdi:star-outline"}"></ha-icon></button>`
        : "";
      box.innerHTML = `${a.channel_logo ? `<img src="${esc(a.channel_logo)}" alt="" referrerpolicy="no-referrer">` : `<div class="ph"><ha-icon icon="mdi:television-classic"></ha-icon></div>`}
        <div class="info"><div class="t">${esc(a.channel_number)} \u00b7 ${esc(a.channel_name)}</div>${prog}${bar}<div class="s">${esc(a.channel_group || "")} \u00b7 ${esc(playerName)}</div></div>${fav}`;
      box.querySelector("img")?.addEventListener("error", (e) => e.target.remove());
      box.querySelector(".fav")?.addEventListener("click", () => {
        this._haptic();
        this._call(a.channel_favorite ? "remove_favorite" : "add_favorite", this._playlistData({}));
      });
    } else {
      // Show "TvLok" rather than "com.tvlok.app" when the open app is the default IPTV app.
      const appId = player?.attributes.app_id;
      const app = appId && appId === a.iptv_app && a.iptv_app_name
        ? a.iptv_app_name
        : player?.attributes.app_name || appId;
      box.innerHTML = `<div class="ph"><ha-icon icon="mdi:television-classic"></ha-icon></div>
        <div><div class="t">${esc(playerName)}</div><div class="s">${player ? esc(player.state) : "not found"}${app ? ` \u00b7 ${esc(app)}` : ""}</div></div>`;
    }
  }

  /* --------------------------------------------------------- favorites */
  _updateFavorites() {
    if (this.shadowRoot?.querySelector(".favdd")) return this._updateFavoritesDropdown();
    const row = this.shadowRoot?.querySelector(".favs");
    if (!row) return;
    const a = this._linkedSelect()?.attributes || {};
    const list = Array.isArray(a.favorites) ? a.favorites : [];
    const key = JSON.stringify([a.playlist_id, list]);
    if (key === this._lastFavs) return;
    this._lastFavs = key;
    row.innerHTML = list
      .map((f, i) => `<button data-fav="${i}" title="Watch ${esc(f.name)}"><span class="num">${esc(f.number)}</span>${esc(f.name)}</button>`)
      .join("");
    row.querySelectorAll("[data-fav]").forEach((el) => this._bind(el, () =>
      this._tuneAll("play_channel", this._playlistData({ channel: list[Number(el.dataset.fav)].name }))));
  }

  // Favorites as a dropdown: pick one to tune it; the last entry adds or removes the
  // channel playing (the now-playing star may be hidden).
  _updateFavoritesDropdown() {
    const box = this.shadowRoot.querySelector(".favdd");
    const a = this._linkedSelect()?.attributes || {};
    const list = Array.isArray(a.favorites) ? a.favorites : [];
    const key = JSON.stringify([a.playlist_id, list, a.channel_name, a.channel_favorite]);
    if (key === this._lastFavs) return;
    this._lastFavs = key;
    const playing = list.findIndex((f) => f.name === a.channel_name);
    const head = playing >= 0 ? ""
      : `<option value="" selected disabled>${list.length ? "Favorites\u2026" : "No favorites yet"}</option>`;
    const items = list.map((f, i) =>
      `<option value="f:${i}" ${i === playing ? "selected" : ""}>\u2605 ${f.number ? `${esc(f.number)} \u00b7 ` : ""}${esc(f.name)}</option>`).join("");
    const toggle = a.channel_name
      ? `<option value="" disabled>\u2500\u2500\u2500\u2500\u2500\u2500</option><option value="toggle">${a.channel_favorite
          ? `Remove ${esc(a.channel_name)} from favorites`
          : `\u2606 Add ${esc(a.channel_name)} to favorites`}</option>`
      : "";
    box.querySelector("select").innerHTML = head + items + toggle;
    box.hidden = !list.length && !a.channel_name;
  }

  /* ------------------------------------------------------------ numpad */
  _digit(d) {
    clearTimeout(this._digitTimer);
    if (d === "del") this._digits = this._digits.slice(0, -1);
    else if (d === "go") return this._tune();
    else if (this._digits.length < 5) this._digits += d;
    const entry = this.shadowRoot.querySelector(".entry");
    entry.textContent = this._digits || "Enter channel number";
    entry.classList.toggle("empty", !this._digits);
    if (this._digits) this._digitTimer = setTimeout(() => this._tune(), 1800);
  }

  async _tune() {
    clearTimeout(this._digitTimer);
    const digits = this._digits;
    this._digits = "";
    const entry = this.shadowRoot.querySelector(".entry");
    if (!digits) return;
    entry.textContent = `Tuning ${digits}\u2026`;
    await this._tuneAll("play_channel", this._playlistData({ channel: digits }));
    entry.textContent = "Enter channel number";
    entry.classList.add("empty");
  }

  _playlistData(data) {
    const playlist = this._linkedSelect()?.attributes.playlist_id;
    return playlist ? { ...data, playlist } : data;
  }

  /* ------------------------------------------------------------ search */
  async _search(query) {
    const list = this.shadowRoot.querySelector(".results");
    query = query.trim();
    if (!query) { list.innerHTML = ""; return; }
    let channels = [];
    try {
      const res = await this._hass.callWS({
        type: "call_service",
        domain: "iptv_manager",
        service: "search_channels",
        service_data: this._playlistData({ query, limit: 30 }),
        return_response: true,
      });
      channels = res?.response?.channels || [];
    } catch (err) {
      list.innerHTML = `<div class="muted">${esc(err?.message || err)}</div>`;
      return;
    }
    if (!channels.length) { list.innerHTML = `<div class="muted">No channels match \u201c${esc(query)}\u201d.</div>`; return; }
    list.innerHTML = channels.map((c, i) => `<button data-i="${i}">
        ${c.logo ? `<img src="${esc(c.logo)}" alt="" referrerpolicy="no-referrer" loading="lazy">` : `<span class="ph"><ha-icon icon="mdi:television-classic"></ha-icon></span>`}
        <span class="num">${esc(c.number)}</span><span>${esc(c.name)}</span><span class="grp">${esc(c.group)}</span></button>`).join("");
    list.querySelectorAll("img").forEach((img) => img.addEventListener("error", () => img.remove()));
    list.querySelectorAll("button").forEach((el) => el.addEventListener("click", () => {
      const c = channels[Number(el.dataset.i)];
      this._haptic();
      this._tuneAll("play_channel", { channel: String(c.number), playlist: c.playlist_id }, true);
    }));
  }
}

/** What the editor shows for options the YAML leaves out: the card's defaults, "Auto" style
 * and "The style's own" app buttons. Values equal to these stay out of the YAML. */
const REMOTE_EDITOR_DEFAULTS = {
  ...REMOTE_DEFAULTS, style: "auto",
  ...Object.fromEntries(Array.from({ length: APP_SLOTS }, (_, i) => [`app_${i + 1}`, "default"])),
};

/** The remote card's editor: Home Assistant's form, with default-on options shown ticked. */
class IPTVRemoteCardEditor extends HTMLElement {
  constructor() {
    super();
    this._config = {};
  }

  setConfig(config) {
    this._config = { ...(config || {}) };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  get hass() { return this._hass; }

  _render() {
    if (!this._hass) return;
    if (!this._form) {
      const spec = IPTVRemoteCard.configForm();
      this._form = document.createElement("ha-form");
      this._form.schema = spec.schema;
      this._form.computeLabel = spec.computeLabel;
      this._form.computeHelper = spec.computeHelper;
      this._form.addEventListener("value-changed", (ev) => this._changed(ev));
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.data = { ...REMOTE_EDITOR_DEFAULTS, ...this._config };
  }

  /** The form's values -> the card's YAML: defaults and blanks left out. */
  _changed(ev) {
    ev.stopPropagation();
    const config = { ...this._config, ...((ev.detail && ev.detail.value) || {}) };
    for (const key of Object.keys(config)) {
      const v = config[key];
      const blank = v === undefined || v === null || v === "" || (Array.isArray(v) && !v.length);
      if (blank || (key in REMOTE_EDITOR_DEFAULTS && v === REMOTE_EDITOR_DEFAULTS[key])) delete config[key];
    }
    this._config = config;
    this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
  }
}

customElements.get("iptv-remote-card-editor") || customElements.define("iptv-remote-card-editor", IPTVRemoteCardEditor);
customElements.get("iptv-remote-card") || customElements.define("iptv-remote-card", IPTVRemoteCard);
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "iptv-remote-card")) {
  window.customCards.push({
    type: "iptv-remote-card",
    name: "IPTV Remote",
    description: "Streaming-device style remote with channel number pad and search (IPTV Manager).",
    preview: true,
  });
}
console.info(`%c IPTV-REMOTE-CARD %c ${CARD_VERSION} `, "background:#1a73e8;color:#fff;border-radius:3px 0 0 3px", "background:#333;color:#fff;border-radius:0 3px 3px 0");
