"""Constants for IPTV Manager."""

DOMAIN = "iptv_manager"

# Config entry layout (sub-entries): one hub entry; playlists and TVs are config sub-entries.
ENTRY_VERSION = 2
SUBENTRY_PLAYLIST = "playlist"
SUBENTRY_TV = "tv"
SUBENTRY_LIMIT = "limit"
SUBENTRY_TV_GROUP = "tv_group"  # several TVs tuned together
CONF_ALIASES = "aliases"  # TV group: other names (voice and actions)
# Limit (per-user rules) settings
CONF_USERS = "users"  # Home Assistant user ids the limit applies to
CONF_INCLUDE_VOICE = "include_voice"  # also voice commands that come without a user
CONF_TVS = "tvs"  # media players; empty = every TV
CONF_BLOCK_ADULT = "block_adult"
CONF_BLOCKED_GROUPS = "blocked_groups"
CONF_ALLOWED_FROM = "allowed_from"  # "HH:MM:SS"
CONF_ALLOWED_UNTIL = "allowed_until"
CONF_DAILY_MINUTES = "daily_minutes"  # IPTV watch time on the TV today
EVENT_CHANNEL_BLOCKED = "iptv_manager_channel_blocked"
HUB_TITLE = "IPTV Manager"
CONF_PLAYER = "player"  # TV: its media player
CONF_PLAYLISTS = "playlists"  # TV: playlist sub-entry ids it can use (missing = every playlist)
CONF_VOLUME_PLAYER = "volume_player"  # TV: media player that takes the volume keys
CONF_FOLLOW_APP = "follow_app"  # TV: follow channel changes made in the app (default on)
CONF_FOLLOW_APP_PLAYLIST = "follow_app_playlist"  # TV: use the playlist the app plays from (default on)
CONF_APP_NUMBERS = "app_numbers"  # TV: {channel name or playlist number: the IPTV app's own number}
CONF_WAKE_MAC = "wake_mac"  # TV: Wake-on-LAN MAC of the box, sent before tuning when it is asleep
CONF_WAKE_VOLUME = "wake_volume_device"  # TV: also switch on the volume device (TV / soundbar)
CONF_LEGACY_IDS = "legacy_ids"  # hub: {older-layout config entry id: playlist sub-entry id}
CONF_ABSORBED = "absorbed_into"  # older-layout entry merged into the hub; removed after setup

CONF_SOURCE_TYPE = "source_type"
SOURCE_M3U = "m3u"
SOURCE_XTREAM = "xtream"

CONF_M3U_URL = "url"
CONF_EPG_URL = "epg_url"  # M3U: programme guide (XMLTV) link(s); empty = the one the playlist names
CONF_FULL_GUIDE = "full_guide"  # Xtream: also download the whole guide (xmltv.php), for voice search
CONF_SERVER = "server"
CONF_OUTPUT_FORMAT = "output_format"
OUTPUT_FORMATS = ["ts", "m3u8"]

CONF_UPDATE_INTERVAL = "update_interval"
CONF_REFRESH_TIME = "refresh_time"  # playlist: "HH:MM[:SS]" = refresh once a day then, instead of every N hours
CONF_MEDIA_PLAYERS = "media_players"  # older layout (before sub-entries) only
CONF_PLAY_METHOD = "play_method"
CONF_ANDROID_PACKAGE = "android_package"  # legacy (0.1.0), replaced by CONF_IPTV_APP
CONF_IPTV_APP = "iptv_app"
CONF_APP_LAUNCH_DELAY = "app_launch_delay"
CONF_APP_NAMES = "app_names"  # {package: name shown on the remote card}
CONF_APP_DISPLAY_NAME = "app_display_name"  # form field only
CONF_LIVE_ONLY = "live_only"
CONF_CHECK_CHANNELS = "check_channels"  # playlist: check a channel works at the provider before tuning
CONF_USER_AGENT = "user_agent"  # sent to the provider; some only answer known IPTV apps
DEFAULT_USER_AGENT = "IPTVSmartersPlayer"
CONF_VOLUME_PLAYERS = "volume_players"  # older layout (before sub-entries) only: {player: volume media_player}
CONF_CHANNEL_FILTER = "channel_filter"  # preset: FILTER_*
CONF_HIDDEN_GROUPS = "hidden_groups"  # 0.6.0 only: categories hidden on top of the preset
CONF_HIDE_ADULT = "hide_adult"
CONF_SHOWN_GROUPS = "shown_groups"  # category checklist: the ticked categories
CONF_KNOWN_GROUPS = "known_groups"  # every category the checklist listed (newer ones follow the preset)
CONF_CATEGORIES = "categories"  # form section only
CONF_GROUP_ORDER = "group_order"  # category page: {category: sort number}, display order only
FILTER_KEEP = "keep"  # form only: keep the saved checklist instead of applying a preset

# Channel filter presets (what's shown in dropdowns, search, next/previous, media browser).
# Channel numbers never change, and typing a number always works, even for hidden channels.
FILTER_ALL = "all"
FILTER_US = "us"
FILTER_US_247 = "us_247"
FILTER_PRESETS = [FILTER_ALL, FILTER_US, FILTER_US_247]
DEFAULT_CHANNEL_FILTER = FILTER_US_247  # form default for new setups; existing entries keep "all"

APP_NONE = "none"
DEFAULT_APP_LAUNCH_DELAY = 6  # seconds
DEFAULT_UPDATE_INTERVAL = 24  # hours
CONF_EPG_INTERVAL = "epg_update_interval"  # M3U: hours between programme guide downloads
DEFAULT_EPG_INTERVAL = 12  # hours
DEFAULT_CHECK_CHANNELS = True
DEFAULT_OUTPUT_FORMAT = "ts"

# How a channel is sent to a player.
METHOD_AUTO = "auto"  # pick based on the media player's integration
METHOD_STREAM = "stream"  # media_player.play_media with the stream URL
METHOD_CHANNEL_NUMBER = "channel_number"  # type the channel number into the IPTV app
METHOD_ANDROID_INTENT = "android_intent"  # open the stream URL in an Android app
PLAY_METHODS = [METHOD_AUTO, METHOD_STREAM, METHOD_CHANNEL_NUMBER, METHOD_ANDROID_INTENT]

# Remote keys that go to the volume player when one is set for a player.
VOLUME_KEYS = ("VOLUME_UP", "VOLUME_DOWN", "VOLUME_MUTE")

ALL_GROUPS = "All channels"
EVENT_CHANNEL_CHANGED = "iptv_manager_channel_changed"
EVENT_TUNE_AT_START = "iptv_manager_tune_at_start"  # scheduled.py: a tune at start ran (ok / error)
EVENT_CHANNEL_DOWN = "iptv_manager_channel_down"  # a tune was stopped: the channel isn't working at the provider
EVENT_REMINDER = "iptv_manager_reminder"  # scheduled.py: a Remind me was sent (sent_to / error)
# How a channel change was started (the event's "source").
SOURCE_ACTION = "action"  # play_channel (remote card, scripts, automations)
SOURCE_DROPDOWN = "dropdown"  # the TV's IPTV channel select
SOURCE_STEP = "next_previous"  # next/previous buttons, actions, channel up/down keys
SOURCE_VOICE = "voice"  # the IPTVPlayChannel intent
SOURCE_APP = "app"  # changed inside the IPTV app (seen by app_watch.py)
FAVORITES_GROUP = "★ Favorites"  # channel group of a TV's favorite channels
MAX_SELECT_OPTIONS = 500  # keeps select entity attributes a sane size

STORAGE_VERSION = 1
TV_STATE_STORE = f"{DOMAIN}.tv_state"  # {player: {"active": playlist id, "group": name}}

# Settings that belong to a playlist sub-entry (everything else in an older-layout entry was per TV).
PLAYLIST_SETTINGS = (
    "update_interval",
    "live_only",
    "user_agent",
    "channel_filter",
    "hidden_groups",
    "hide_adult",
    "shown_groups",
    "known_groups",
)

CARD_URL = "/iptv_manager/iptv-remote-card.js"
GUIDE_CARD_URL = "/iptv_manager/iptv-guide-card.js"  # custom:iptv-guide-card (+ the page's Guide tab)
PANEL_URL = "/iptv_manager/iptv-manager-panel.js"  # sidebar page: category order and shown
PANEL_PATH = "iptv-manager"  # its address: /iptv-manager
CONF_SHOW_PANEL = "show_panel"  # hub option: the page in the sidebar (default on; off = address only)
CARD_VERSION = "0.8.1"  # keep in step with manifest.json and the CARD_VERSION / GUIDE_VERSION / PANEL_VERSION in frontend/
