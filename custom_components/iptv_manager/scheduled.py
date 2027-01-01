"""Tune at start and Remind me, for programs in the guide.

Set from the guide (WebSocket iptv_manager/schedule/add). Saved in
.storage/iptv_manager.scheduled, so a restart keeps them. Two kinds:
- "tune": at the start the scheduler calls play_channel on the TV (or TV group) as the user
  who set it (their limits apply then too) and fires iptv_manager_tune_at_start.
- "remind": `before` minutes ahead it notifies the user who set it: their phones (Home
  Assistant app, with a "Play on <TV>" button) or, without one, a Home Assistant
  notification; fires iptv_manager_reminder.
Each runs once and is then forgotten. A time missed while Home Assistant was down still
runs if it's at most LATE_OK late and the program is still on.
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from homeassistant.core import CALLBACK_TYPE, Context, Event, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_point_in_utc_time, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util, slugify

from .const import DOMAIN, EVENT_REMINDER, EVENT_TUNE_AT_START
from .epg import live_title
from .follows import FOLLOW_MAX, FOLLOW_SCAN, pick_games, prune_seen, same_follow, search_word, team_name

_LOGGER = logging.getLogger(__name__)

STORE_KEY = f"{DOMAIN}.scheduled"
SCHEDULER = f"{DOMAIN}_scheduler"
SCHEDULE_MAX = 100           # entries kept at once
SCHEDULE_AHEAD = 31 * 3600   # the guide holds ~30 h
LATE_OK = 600                # run a missed time up to 10 min late
WAIT_FOR_HUB = 15            # s between tries while IPTV Manager is still loading
KIND_TUNE = "tune"
KIND_REMIND = "remind"
REMIND_BEFORE = 5            # minutes, default
REMIND_BEFORE_MAX = 120
ACTION_PREFIX = "IPTV_MANAGER_PLAY_"  # phone notification button -> play the channel
EVENT_PHONE_ACTION = "mobile_app_notification_action"


# ------------------------------------------------------------------ rules (no HA calls)
def kind_of(entry: dict) -> str:
    return KIND_REMIND if entry.get("kind") == KIND_REMIND else KIND_TUNE


def run_at(entry: dict) -> float:
    """When it runs: the start (tune) or `before` minutes earlier (reminder)."""
    if kind_of(entry) == KIND_REMIND:
        return entry["start"] - 60 * int(entry.get("before") or 0)
    return entry["start"]


def due(entry: dict, now: float) -> str:
    """'wait' (ahead), 'fire' (time reached, not too late, program not over) or 'drop'."""
    at = run_at(entry)
    if now < at:
        return "wait"
    if now <= at + LATE_OK and now < entry["end"]:
        return "fire"
    return "drop"


def entry_players(entry: dict, group_players: list[str] | None = None) -> list[str]:
    """The TVs an entry tunes: its TV, then its group's TVs (when known)."""
    return list(dict.fromkeys([entry["player"], *(group_players or entry.get("players") or [])]))


def clash(entries: list[dict], new: dict) -> dict | None:
    """A tune at start that already changes one of the same TVs at the same start (None: no
    clash). The same program on the same target again counts too (a repeat). Reminders
    never clash: they change nothing."""
    if kind_of(new) != KIND_TUNE:
        return None
    mine = set(new.get("players") or [new["player"]])
    for e in entries:
        if kind_of(e) == KIND_TUNE and e["start"] == new["start"] and mine & set(e.get("players") or [e["player"]]):
            return e
    return None


def check_new(entries: list[dict], new: dict, now: float) -> str | None:
    """Why the new entry can't be added, or None."""
    if new["end"] <= new["start"]:
        return "That program has no running time."
    if new["start"] <= now:
        return "That program has already started: play its channel now instead."
    if new["start"] > now + SCHEDULE_AHEAD:
        return "That's too far ahead (the guide covers about 30 hours)."
    if len(entries) >= SCHEDULE_MAX:
        return f"There are already {SCHEDULE_MAX} tunes and reminders waiting; cancel some first."
    if kind_of(new) == KIND_REMIND:
        for e in entries:
            if (
                kind_of(e) == KIND_REMIND and e["start"] == new["start"] and e["channel"] == new["channel"]
                and e.get("user_id") == new.get("user_id")
            ):
                return "You'll already be reminded of that."
        return None
    if (other := clash(entries, new)) is not None:
        if other["channel"] == new["channel"] and other.get("tv_group") == new.get("tv_group"):
            return "That's already set to tune at start."
        return f"{other.get('target_name') or 'That TV'} already tunes to {other['title']} ({other['channel']}) then."
    return None


def public(entry: dict) -> dict:
    """What the guide gets (no user id; `mine` instead when asked for a user)."""
    return {k: v for k, v in entry.items() if k != "user_id"}


def schedule_rows(
    entries: list[dict], tv_names: dict[str, str], user_names: dict[str, str], playlist_titles: dict[str, str],
    me: str | None,
) -> list[dict]:
    """Every waiting tune and reminder for the Scheduled tab, soonest first: who set it
    (None: a voice speaker, which has no user), the TVs it changes by name, the playlist."""
    rows = []
    for e in sorted(entries, key=lambda e: (e["start"], kind_of(e) == KIND_REMIND, e.get("target_name") or "")):
        uid = e.get("user_id")
        players = entry_players(e)
        rows.append({
            "id": e["id"],
            "kind": kind_of(e),
            "title": e["title"],
            "channel": e["channel"],
            "number": e.get("number"),
            "start": e["start"],
            "end": e["end"],
            "run_at": run_at(e),
            "before": int(e.get("before") or 0) if kind_of(e) == KIND_REMIND else None,
            "player": e["player"],
            "players": players,
            "target_name": e.get("target_name") or ", ".join(tv_names.get(p, p) for p in players),
            "tvs": [tv_names.get(p, p) for p in players],
            "tv_group": e.get("tv_group"),
            "playlist": playlist_titles.get(e.get("playlist_id"), ""),
            "set_by": user_names.get(uid) or "Someone" if uid else None,  # None: a voice speaker
            "source": e.get("source") or "guide",
            "follow": e.get("follow_team"),  # the team whose follow set it
            "mine": uid is not None and uid == me,
        })
    return rows


def follow_rows(
    follows: list[dict], entries: list[dict], tv_names: dict[str, str], user_names: dict[str, str], me: str | None
) -> list[dict]:
    """The teams followed, by team name: how (remind / tune which TVs), who, the next game set."""
    rows = []
    for f in sorted(follows, key=lambda f: (f["team"].casefold(), f["kind"])):
        uid = f.get("user_id")
        players = f.get("players") or [f["player"]]
        mine = sorted((e for e in entries if e.get("follow_id") == f["id"]), key=lambda e: e["start"])
        rows.append({
            "id": f["id"],
            "team": f["team"],
            "kind": f["kind"],
            "before": int(f.get("before") or 0) if f["kind"] == KIND_REMIND else None,
            "player": f["player"],
            "players": players,
            "target_name": f.get("target_name") or ", ".join(tv_names.get(p, p) for p in players),
            "tvs": [tv_names.get(p, p) for p in players],
            "live_only": f.get("live_only", True),
            "set_by": user_names.get(uid) or "Someone" if uid else None,
            "mine": uid is not None and uid == me,
            "waiting": len(mine),
            "next": {k: mine[0][k] for k in ("id", "title", "channel", "number", "start")} if mine else None,
        })
    return rows


def check_follow(follows: list[dict], new: dict) -> str | None:
    """Why the follow can't be added, or None."""
    if not search_word(new.get("team") or ""):
        return "Say which team to follow."
    if new["kind"] == KIND_REMIND and not new.get("user_id"):
        return "A reminder needs a signed-in user."
    if any(same_follow(f, new) for f in follows):
        return "That team is already followed like that."
    if len(follows) >= FOLLOW_MAX:
        return f"There are already {FOLLOW_MAX} teams followed; stop following one first."
    return None


def reminder_text(entry: dict, clock: str, minutes_left: int) -> tuple[str, str]:
    """(title, message) of a reminder notification."""
    number = f" ({entry['number']})" if entry.get("number") is not None else ""
    when = "now" if minutes_left <= 0 else f"in {minutes_left} minute{'s' if minutes_left != 1 else ''}"
    title = f"{live_title(entry['title'])} starts {when}"  # the provider's superscript Live tag -> "Live: "
    message = f"{clock} on {entry['channel']}{number}."
    return title, message


def phone_services(mobile_entries: list[tuple[str | None, str]], user_id: str | None, has_service) -> list[str]:
    """notify services (mobile_app_<device>) of the user's phones and tablets."""
    if not user_id:
        return []
    found = []
    for owner, device_name in mobile_entries:
        name = f"mobile_app_{slugify(device_name)}"
        if owner == user_id and device_name and has_service("notify", name):
            found.append(name)
    return list(dict.fromkeys(found))


# ------------------------------------------------------------------ scheduler
class TuneScheduler:
    """The waiting tunes and reminders and their timers (one for the whole integration:
    entry reloads don't touch it)."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store: Store = Store(hass, 1, STORE_KEY)
        self.entries: list[dict] = []
        self.follows: list[dict] = []
        self._scan_unsub: list[CALLBACK_TYPE] = []
        self._timers: dict[str, CALLBACK_TYPE] = {}
        # reminders sent, by id, until their program ends: the phone's Play button
        self._sent: dict[str, dict] = {}
        self._unlisten: CALLBACK_TYPE | None = None

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        now = time.time()
        self.entries = [e for e in data.get("entries", []) if _valid(e) and due(e, now) != "drop"]
        for entry in self.entries:
            self._arm(entry)
        self.follows = [f for f in data.get("follows", []) if _valid_follow(f)]
        if len(self.entries) != len(data.get("entries", [])):
            self._save()
        self._unlisten = self.hass.bus.async_listen(EVENT_PHONE_ACTION, self._on_phone_action)

        @callback
        def scan(_now: Any = None) -> None:
            if self.follows:
                self.hass.async_create_task(self.async_scan(), f"{DOMAIN} follow scan")

        # the first scan once IPTV Manager (and its guides) had time to load, then regularly
        self._scan_unsub = [
            async_call_later(self.hass, 90, scan),
            async_track_time_interval(self.hass, scan, timedelta(seconds=FOLLOW_SCAN)),
        ]

    def for_players(self, players: set[str], user_id: str | None = None) -> list[dict]:
        """Waiting tunes set for any of these TVs, and this user's own reminders for them,
        soonest first (`mine`: set by this user)."""
        found = [
            e for e in self.entries
            if players & set(e.get("players") or [e["player"]])
            and (kind_of(e) == KIND_TUNE or (user_id is not None and e.get("user_id") == user_id))
        ]
        return [
            {**public(e), "kind": kind_of(e), "mine": user_id is not None and e.get("user_id") == user_id}
            for e in sorted(found, key=lambda e: (e["start"], kind_of(e)))
        ]

    def get(self, entry_id: str) -> dict | None:
        return next((e for e in self.entries if e["id"] == entry_id), None)

    def add(self, new: dict) -> dict:
        """Add a checked entry (check_new first) and set its timer."""
        entry = {**new, "id": uuid.uuid4().hex[:12], "created": time.time()}
        self.entries.append(entry)
        self._arm(entry)
        self._save()
        return entry

    # ---------------------------------------------------------- following a team
    def get_follow(self, follow_id: str) -> dict | None:
        return next((f for f in self.follows if f["id"] == follow_id), None)

    def add_follow(self, new: dict) -> dict:
        """Add a checked follow (check_follow first); async_scan([id]) finds its games."""
        follow = {**new, "team": team_name(new["team"]), "id": uuid.uuid4().hex[:12], "created": time.time(), "seen": {}}
        self.follows.append(follow)
        self._save()
        return follow

    def remove_follow(self, follow_id: str) -> int | None:
        """Stop following; its waiting tunes and reminders go too. How many, None: no such follow."""
        if self.get_follow(follow_id) is None:
            return None
        self.follows = [f for f in self.follows if f["id"] != follow_id]
        mine = [e["id"] for e in self.entries if e.get("follow_id") == follow_id]
        for entry_id in mine:
            self.remove(entry_id)
        self._save()
        return len(mine)

    def next_of(self, follow_id: str) -> dict | None:
        """The follow's soonest waiting entry."""
        mine = [e for e in self.entries if e.get("follow_id") == follow_id]
        return min(mine, key=lambda e: e["start"]) if mine else None

    async def async_scan(self, only: list[str] | None = None) -> int:
        """Look for the follows' new games in the guides and set them. How many were set."""
        hub = _hub_loaded(self.hass)
        if hub is None:
            return 0
        from .const import SOURCE_ACTION
        from .limits import channel_blocked

        data = hub.runtime_data
        now = time.time()
        added = 0
        changed = False
        for follow in [f for f in self.follows if only is None or f["id"] in only]:
            tv = data.tvs.get(follow["player"])
            if tv is None:
                continue
            seen = prune_seen(follow.get("seen") or {}, now)
            changed |= seen != follow.get("seen")
            follow["seen"] = seen
            context = Context(user_id=follow.get("user_id"))
            pools = [p for p in [tv.active, *(p for p in tv.playlists if p is not tv.active)] if p is not None]
            hits = []
            for pool in pools:
                if pool.guide is None or pool.data is None:
                    continue
                for channel, program in pool.find_programs(search_word(follow["team"]), SCHEDULE_AHEAD):
                    if not channel_blocked(tv, data.limits, channel, SOURCE_ACTION, context):
                        hits.append((pool.playlist_id, channel, program))
            for key, entry in pick_games(follow, hits, now):
                follow["seen"][key] = entry.get("end") or now + 6 * 3600
                changed = True
                if not entry:
                    continue  # on now: nothing to set
                if (why := check_new(self.entries, entry, now)) is not None:
                    _LOGGER.info("Following %s: %s not set: %s", follow["team"], entry["title"], why)
                    continue
                self.add(entry)
                added += 1
                _LOGGER.info(
                    "Following %s: %s set for %s on %s",
                    follow["team"], "reminder" if entry["kind"] == KIND_REMIND else "tune at start", entry["title"], entry["channel"],
                )
        if changed:
            self._save()
        return added

    def remove(self, entry_id: str) -> bool:
        before = len(self.entries)
        self.entries = [e for e in self.entries if e["id"] != entry_id]
        if (cancel := self._timers.pop(entry_id, None)) is not None:
            cancel()
        if len(self.entries) != before:
            self._save()
            return True
        return False

    @callback
    def async_shutdown(self) -> None:
        for cancel in [*self._timers.values(), *self._scan_unsub]:
            cancel()
        self._timers.clear()
        self._scan_unsub = []
        if self._unlisten is not None:
            self._unlisten()
            self._unlisten = None

    def _save(self) -> None:
        self._store.async_delay_save(lambda: {"entries": self.entries, "follows": self.follows}, 1)

    def _arm(self, entry: dict, delay: float | None = None) -> None:
        if (cancel := self._timers.pop(entry["id"], None)) is not None:
            cancel()

        @callback
        def fire(_now: Any = None) -> None:
            self._timers.pop(entry["id"], None)
            self.hass.async_create_task(self._async_fire(entry["id"]), f"{DOMAIN} {kind_of(entry)}")

        if delay is not None:
            self._timers[entry["id"]] = async_call_later(self.hass, delay, fire)
        else:
            when = datetime.fromtimestamp(run_at(entry), timezone.utc)
            self._timers[entry["id"]] = async_track_point_in_utc_time(self.hass, fire, when)

    async def _async_fire(self, entry_id: str) -> None:
        entry = self.get(entry_id)
        if entry is None:
            return
        now = time.time()
        state = due(entry, now)
        if state == "wait":  # the clock moved: try again at the time
            self._arm(entry)
            return
        remind = kind_of(entry) == KIND_REMIND
        if state == "drop":
            _LOGGER.warning(
                "%s skipped (too late): %s on %s", "Reminder" if remind else "Tune at start", entry["title"], entry["channel"]
            )
            self.remove(entry_id)
            if remind:
                self._remind_event(entry, [], "Missed: Home Assistant wasn't running at the time")
            else:
                self._event(entry, False, "Missed: Home Assistant wasn't running at the start time")
            return
        if remind:
            self.remove(entry_id)
            await self._async_remind(entry, now)
            return
        if not _hub_loaded(self.hass):  # just after a restart: wait for IPTV Manager
            self._arm(entry, WAIT_FOR_HUB)
            return
        self.remove(entry_id)
        _LOGGER.info("Tune at start: %s on %s (%s)", entry["title"], entry["channel"], entry.get("target_name"))
        error = await self._async_play(entry)
        if error is not None:
            _LOGGER.warning("Tune at start of %s on %s didn't work: %s", entry["title"], entry["channel"], error)
        self._event(entry, error is None, error)

    async def _async_play(self, entry: dict) -> str | None:
        """play_channel for an entry as the user who set it; the error text, or None."""
        players = entry.get("players") or [entry["player"]]
        # A TV group by id; several TVs named by voice ("on all the loft TVs") as a list,
        # the lead first.
        many = not entry.get("tv_group") and len(players) > 1
        data: dict[str, Any] = {
            "entity_id": entry_players(entry) if many else entry["player"],
            "channel": entry["channel"],
            "playlist": entry["playlist_id"],
        }
        if entry.get("tv_group"):
            data["tv_group"] = entry["tv_group"]
        # By name: numbers can change when the playlist refreshes. The exact name wins the
        # lookup; the number is the fallback when the name is gone.
        pool = _pool(self.hass, entry["playlist_id"])
        channel = pool.channel_by_name(entry["channel"]) if pool is not None else None
        if channel is not None:
            data["channel"] = str(channel.number)
        elif entry.get("number") is not None:
            data["channel"] = str(entry["number"])
        try:
            await self.hass.services.async_call(
                DOMAIN, "play_channel", data, blocking=True, context=Context(user_id=entry.get("user_id"))
            )
        except Exception as err:  # noqa: BLE001 - reported, never raised into the event loop
            return str(err) or type(err).__name__
        return None

    # ---------------------------------------------------------- reminders
    def phones_of(self, user_id: str | None) -> list[str]:
        mobile = [
            (e.data.get("user_id"), e.data.get("device_name") or "")
            for e in self.hass.config_entries.async_entries("mobile_app")
        ]
        return phone_services(mobile, user_id, self.hass.services.has_service)

    async def _async_remind(self, entry: dict, now: float) -> None:
        local = dt_util.as_local(datetime.fromtimestamp(entry["start"], timezone.utc))
        clock = local.strftime("%I:%M %p").lstrip("0")
        title, message = reminder_text(entry, clock, round((entry["start"] - now) / 60))
        target = entry.get("target_name") or "the TV"
        sent: list[str] = []
        for service in self.phones_of(entry.get("user_id")):
            data = {
                "title": title,
                "message": message,
                "data": {
                    "tag": f"iptv_manager_{entry['id']}",
                    "group": "iptv_manager",
                    "actions": [{"action": f"{ACTION_PREFIX}{entry['id']}", "title": f"Play on {target}"}],
                },
            }
            try:
                await self.hass.services.async_call("notify", service, data, blocking=True)
                sent.append(service)
            except Exception as err:  # noqa: BLE001 - try the next phone
                _LOGGER.warning("Reminder for %s: %s didn't take it: %s", entry["title"], service, err)
        if not sent:  # no phone (or none took it): a notification in Home Assistant
            try:
                await self.hass.services.async_call(
                    "persistent_notification", "create",
                    {"title": title, "message": f"{message} Play it on {target} from the guide.",
                     "notification_id": f"iptv_manager_{entry['id']}"},
                    blocking=True,
                )
                sent.append("persistent_notification")
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Reminder for %s couldn't be shown: %s", entry["title"], err)
        _LOGGER.info("Reminder: %s on %s (sent to %d)", entry["title"], entry["channel"], len(sent))
        self._sent[entry["id"]] = entry
        for old in [k for k, e in self._sent.items() if e["end"] < now]:
            self._sent.pop(old, None)
        self._remind_event(entry, sent, None if sent else "Nowhere to send it")

    @callback
    def _on_phone_action(self, event: Event) -> None:
        action = str(event.data.get("action") or "")
        if not action.startswith(ACTION_PREFIX):
            return
        entry = self._sent.get(action[len(ACTION_PREFIX):])
        if entry is None or time.time() >= entry["end"]:
            return
        self.hass.async_create_task(self._async_play_from_phone(entry), f"{DOMAIN} reminder play")

    async def _async_play_from_phone(self, entry: dict) -> None:
        _LOGGER.info("Reminder: Play pressed for %s on %s (%s)", entry["title"], entry["channel"], entry.get("target_name"))
        error = await self._async_play(entry)
        if error is not None:
            _LOGGER.warning("Reminder: playing %s on %s didn't work: %s", entry["title"], entry["channel"], error)

    def _remind_event(self, entry: dict, sent: list[str], error: str | None) -> None:
        self.hass.bus.async_fire(
            EVENT_REMINDER,
            {
                "entity_id": entry["player"],
                "tv_group": entry.get("tv_group"),
                "target": entry.get("target_name"),
                "channel": entry["channel"],
                "number": entry.get("number"),
                "title": entry["title"],
                "start": entry["start"],
                "before": entry.get("before"),
                "sent_to": sent,
                "error": error,
            },
            context=Context(user_id=entry.get("user_id")),
        )

    def _event(self, entry: dict, ok: bool, error: str | None) -> None:
        self.hass.bus.async_fire(
            EVENT_TUNE_AT_START,
            {
                "entity_id": entry["player"],
                "tv_group": entry.get("tv_group"),
                "target": entry.get("target_name"),
                "channel": entry["channel"],
                "title": entry["title"],
                "start": entry["start"],
                "ok": ok,
                "error": error,
            },
            context=Context(user_id=entry.get("user_id")),
        )


def _valid(entry: Any) -> bool:
    try:
        return bool(entry["id"] and entry["player"] and entry["channel"] and entry["playlist_id"]) and (
            float(entry["start"]) < float(entry["end"])
        )
    except (KeyError, TypeError, ValueError):
        return False


def _valid_follow(follow: Any) -> bool:
    try:
        return bool(follow["id"] and follow["team"] and follow["player"]) and follow["kind"] in (KIND_TUNE, KIND_REMIND)
    except (KeyError, TypeError):
        return False


def _hub_loaded(hass: HomeAssistant):
    from homeassistant.config_entries import ConfigEntryState

    from .const import CONF_ABSORBED

    return next(
        (
            e
            for e in hass.config_entries.async_entries(DOMAIN)
            if e.state is ConfigEntryState.LOADED and not e.data.get(CONF_ABSORBED)
        ),
        None,
    )


def _pool(hass: HomeAssistant, playlist_id: str):
    hub = _hub_loaded(hass)
    return hub.runtime_data.playlist(playlist_id) if hub is not None else None


async def async_setup_scheduler(hass: HomeAssistant) -> TuneScheduler:
    scheduler = TuneScheduler(hass)
    await scheduler.async_load()
    hass.data[SCHEDULER] = scheduler
    return scheduler


def get_scheduler(hass: HomeAssistant) -> TuneScheduler | None:
    return hass.data.get(SCHEDULER)
