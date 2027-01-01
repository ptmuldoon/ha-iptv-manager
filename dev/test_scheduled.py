"""Tune at start (scheduled.py): rules, timers, saving, firing play_channel.
Run: python dev/test_scheduled.py

Home Assistant is stubbed: timers are recorded instead of run, the store is in memory,
and play_channel is a fake service.
"""
import asyncio, importlib.util, pathlib, sys, types

_here = pathlib.Path(__file__).resolve().parents[1]
PKG = _here if (_here / "models.py").exists() else _here / "custom_components" / "iptv_manager"

# ------------------------------------------------------------------ Home Assistant stubs
def mod(name, **attrs):
    m = types.ModuleType(name); m.__dict__.update(attrs); sys.modules[name] = m; return m

class Context:
    def __init__(self, user_id=None): self.user_id = user_id

timers = []  # [kind, when, callback, cancelled]
scans = []   # the follow scans' timers, kept apart: [kind, delay, callback, cancelled]
def _timer(kind):
    def make(hass, *args):
        if kind == "interval":
            cb, delay = args
            t = ["interval", delay, cb, False]
            scans.append(t)
            return lambda: t.__setitem__(3, True)
        if kind == "later":
            delay, cb = args
            t = ["later", delay, cb, False]
        else:
            cb, when = args
            t = ["at", when, cb, False]
        (scans if getattr(cb, "__name__", "") == "scan" else timers).append(t)
        return lambda: t.__setitem__(3, True)
    return make

STORE = {}
class Store:
    def __init__(self, hass, version, key): self.key = key
    async def async_load(self): return STORE.get(self.key)
    def async_delay_save(self, func, delay):
        saved = func()
        STORE[self.key] = {"entries": [dict(e) for e in saved["entries"]], "follows": [{**f, "seen": dict(f.get("seen") or {})} for f in saved.get("follows", [])]}

class ConfigEntryState:
    LOADED = "loaded"; NOT_LOADED = "not_loaded"

import datetime as _dt, re as _re
mod("homeassistant"); mod("homeassistant.helpers")
mod("homeassistant.core", CALLBACK_TYPE=object, Context=Context, Event=object, HomeAssistant=object, callback=lambda f: f)
_dtu = mod("homeassistant.util.dt", as_local=lambda d: d.astimezone(_dt.timezone(_dt.timedelta(hours=-5))))
mod("homeassistant.util", dt=_dtu, slugify=lambda t: _re.sub(r"[^a-z0-9]+", "_", t.lower().replace("'", "")).strip("_"))  # like HA: quotes dropped
mod("homeassistant.helpers.event", async_call_later=_timer("later"), async_track_point_in_utc_time=_timer("at"),
    async_track_time_interval=_timer("interval"))
mod("homeassistant.helpers.storage", Store=Store)
mod("homeassistant.config_entries", ConfigEntryState=ConfigEntryState)

pkg = types.ModuleType("iptv"); pkg.__path__ = [str(PKG)]; sys.modules["iptv"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"iptv.{name}", PKG / f"{name}.py")
    m = importlib.util.module_from_spec(spec); sys.modules[f"iptv.{name}"] = m; spec.loader.exec_module(m)
    return m
const = load("const")
S = load("scheduled")

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg; ok += 1

NOW = 1_800_000_000.0
def entry(**kw):
    e = {"player": "media_player.living_room", "tv_group": None, "players": ["media_player.living_room"],
         "target_name": "Living Room TV", "playlist_id": "pl1", "channel": "US: Sports Net Metro",
         "number": 36130, "title": "Hawks Hockey", "start": NOW + 3600, "end": NOW + 3600 + 7200, "user_id": "u1"}
    e.update(kw); return e

# ------------------------------------------------------------------ rules
e = entry()
check(S.due(e, NOW) == "wait", "before the start: wait")
check(S.due(e, e["start"]) == "fire" and S.due(e, e["start"] + S.LATE_OK) == "fire", "at the start and up to LATE_OK late: fire")
check(S.due(e, e["start"] + S.LATE_OK + 1) == "drop", "later than that: drop")
check(S.due(entry(end=NOW + 3700), NOW + 3700) == "drop", "program over: drop")

check(S.check_new([], e, NOW) is None, "a fine new entry")
check("running time" in S.check_new([], entry(end=NOW + 3600), NOW), "no running time")
check("already started" in S.check_new([], entry(start=NOW - 5), NOW), "started already")
check("too far" in S.check_new([], entry(start=NOW + 32 * 3600, end=NOW + 33 * 3600), NOW), "too far ahead")
check("already set" in S.check_new([e], entry(), NOW), "the same one twice")
other = entry(channel="US: News 1", title="Evening News")
check("already tunes to Evening News" in S.check_new([other], e, NOW), "same TV, same start, another channel: clash")
check(S.check_new([entry(start=NOW + 7200, end=NOW + 9000)], e, NOW) is None, "another start: fine")
grp = entry(player="media_player.loft_lounge", players=["media_player.loft_lounge", "media_player.living_room"], tv_group="g1", target_name="Loft TVs")
check("Loft TVs already tunes" in S.check_new([grp], e, NOW), "a group with this TV at the same start: clash")
check(S.check_new([entry(player="media_player.loft_roku", players=["media_player.loft_roku"])], e, NOW) is None, "another TV: fine")
full = [entry(start=NOW + 100 + i, end=NOW + 9000) for i in range(S.SCHEDULE_MAX)]
check("cancel some" in S.check_new(full, e, NOW), "too many")
check("user_id" not in S.public(e) and S.public(e)["title"] == "Hawks Hockey", "public: no user id")
check(S.entry_players({"player": "a", "players": ["a", "b"]}) == ["a", "b"], "entry_players")

# ------------------------------------------------------------------ reminder rules
r = entry(kind="remind", before=5)
check(S.run_at(r) == NOW + 3600 - 300 and S.run_at(e) == NOW + 3600 and S.run_at(entry(kind="remind", before=0)) == NOW + 3600, "run_at")
check(S.due(r, NOW + 3600 - 301) == "wait" and S.due(r, NOW + 3600 - 300) == "fire", "reminder due 5 min early")
check(S.kind_of({}) == "tune" and S.kind_of(r) == "remind", "kind_of (old entries = tune)")
check(S.clash([e], r) is None and S.check_new([e], r, NOW) is None, "a reminder doesn't clash with a tune")
check(S.check_new([r], entry(), NOW) is None, "a tune doesn't clash with a reminder")
check("already be reminded" in S.check_new([r], entry(kind="remind", before=10), NOW), "same user, same program: once")
check(S.check_new([r], entry(kind="remind", before=5, user_id="u2"), NOW) is None, "another user may set one too")
check(S.check_new([r], entry(kind="remind", start=NOW + 7200, end=NOW + 9000), NOW) is None, "another program")
tt = S.reminder_text(entry(), "8:00 PM", 5)
check(tt == ("Hawks Hockey starts in 5 minutes", "8:00 PM on US: Sports Net Metro (36130)."), f"text: {tt}")
TAG = "\u1d38\u1da6\u1d5b\u1d49"
check(S.reminder_text(entry(title=f"NHL Hockey: Hawks at Kings  {TAG}"), "8:00 PM", 5)[0] == "Live: NHL Hockey: Hawks at Kings starts in 5 minutes",
      "a live tag becomes 'Live: ' in front")
check(S.reminder_text(entry(title="Hawks at Kings (Live)"), "8:00 PM", 5)[0].startswith("Live: Hawks at Kings starts")
      and S.reminder_text(entry(title="Live: Hawks at Kings"), "8:00 PM", 5)[0].startswith("Live: Hawks at Kings starts")
      and S.reminder_text(entry(title="Hawks at Kings LIVE"), "8:00 PM", 5)[0].startswith("Hawks at Kings LIVE starts"),
      "(Live) moved to the front; Live: and capital LIVE kept as they are")
check(S.reminder_text(entry(number=None), "8:00 PM", 0)[0] == "Hawks Hockey starts now" and S.reminder_text(entry(), "8:00 PM", 1)[0].endswith("1 minute"), "text: now / 1 minute")
has = lambda d, n: n in {"mobile_app_pats_phone", "mobile_app_pats_tablet", "mobile_app_kims_phone"}
mob = [("u1", "Pat's Phone"), ("u1", "Pat's Tablet"), ("u2", "Kim's Phone"), ("u1", "Old Phone"), (None, "x")]
check(S.phone_services(mob, "u1", has) == ["mobile_app_pats_phone", "mobile_app_pats_tablet"], "the user's phones that have a notify service")
check(S.phone_services(mob, None, has) == [] and S.phone_services(mob, "u3", has) == [], "no user / no phone")

# ------------------------------------------------------------------ scheduler with a fake hass
class Bus:
    def __init__(self): self.events = []; self.listeners = {}
    def async_fire(self, kind, data, context=None): self.events.append((kind, data, context.user_id if context else None))
    def async_listen(self, kind, cb):
        self.listeners.setdefault(kind, []).append(cb)
        return lambda: self.listeners[kind].remove(cb)

class Services:
    def __init__(self): self.calls = []; self.fail = None; self.known = set(); self.fail_notify = set()
    def has_service(self, domain, name): return (domain, name) in self.known
    async def async_call(self, domain, service, data, blocking=False, context=None):
        self.calls.append((domain, service, dict(data), context.user_id if context else None))
        if domain == "notify" and service in self.fail_notify: raise RuntimeError("phone gone")
        if self.fail and domain == "iptv_manager": raise self.fail

class Channel:
    def __init__(self, name, number): self.name, self.number = name, number

class Pool:
    def __init__(self, chans): self.chans = {c.name: c for c in chans}
    def channel_by_name(self, n): return self.chans.get(n)

class Data:
    def __init__(self, pool): self.pool = pool
    def playlist(self, pid): return self.pool if pid == "pl1" else None

class Hub:
    def __init__(self, pool, state="loaded"):
        self.state, self.data, self.runtime_data = state, {}, Data(pool)

class Hass:
    def __init__(self):
        self.bus, self.services, self.tasks, self.hubs, self.phones = Bus(), Services(), [], [], []
        self.config_entries = types.SimpleNamespace(async_entries=lambda d: self.phones if d == "mobile_app" else self.hubs)
    def async_create_task(self, coro, name=None): self.tasks.append(coro)

S.time.time = lambda: CLOCK[0]
CLOCK = [NOW]

async def run_tasks(hass):
    while hass.tasks:
        await hass.tasks.pop(0)

async def main():
    hass = Hass()
    pool = Pool([Channel("US: Sports Net Metro", 36199)])  # renumbered since it was set
    hass.hubs = [Hub(pool)]
    sch = await S.async_setup_scheduler(hass)
    check(hass.data[S.SCHEDULER] is sch and S.get_scheduler(hass) is sch, "scheduler stored")
    a = sch.add({k: v for k, v in entry().items()})
    check(len(timers) == 1 and timers[0][0] == "at" and timers[0][1].timestamp() == NOW + 3600, "timer at the start")
    check(STORE[S.STORE_KEY]["entries"][0]["id"] == a["id"], "saved")
    check(sch.for_players({"media_player.living_room"})[0]["id"] == a["id"] and not sch.for_players({"media_player.x"}), "for_players")
    check("user_id" not in sch.for_players({"media_player.living_room"})[0], "for_players: public")

    # fire on time: plays by the current number of the same name, as the user who set it
    CLOCK[0] = NOW + 3600
    timers[0][2](None); await run_tasks(hass)
    call = hass.services.calls[-1]
    check(call[:2] == ("iptv_manager", "play_channel") and call[2] == {"entity_id": "media_player.living_room", "channel": "36199", "playlist": "pl1"}, "play_channel by today's number")
    check(call[3] == "u1", "as the user who set it")
    check(not sch.entries and STORE[S.STORE_KEY]["entries"] == [], "forgotten after firing")
    ev = hass.bus.events[-1]
    check(ev[0] == const.EVENT_TUNE_AT_START == "iptv_manager_tune_at_start" and ev[1]["ok"] and ev[1]["error"] is None and ev[2] == "u1", "event ok")

    # a group; the name is gone from the playlist -> the saved number
    CLOCK[0] = NOW
    g = sch.add(entry(channel="Gone Channel", number=36111, tv_group="g1", players=["media_player.living_room", "media_player.loft_lounge"], target_name="Loft TVs"))
    CLOCK[0] = NOW + 3600
    timers[-1][2](None); await run_tasks(hass)
    check(hass.services.calls[-1][2] == {"entity_id": "media_player.living_room", "channel": "36111", "playlist": "pl1", "tv_group": "g1"}, "group + saved number")

    # failure: event with the error, entry gone
    CLOCK[0] = NOW
    sch.add(entry())
    hass.services.fail = RuntimeError("Living Room TV is off and can't be woken")
    CLOCK[0] = NOW + 3601
    timers[-1][2](None); await run_tasks(hass)
    ev = hass.bus.events[-1]
    check(not ev[1]["ok"] and "can't be woken" in ev[1]["error"] and not sch.entries, "failure reported, entry gone")
    hass.services.fail = None

    # IPTV Manager still loading: wait and try again
    CLOCK[0] = NOW
    sch.add(entry())
    hass.hubs = [Hub(pool, state="not_loaded")]
    n = len(hass.services.calls)
    CLOCK[0] = NOW + 3600
    timers[-1][2](None); await run_tasks(hass)
    check(len(hass.services.calls) == n and timers[-1][0] == "later" and timers[-1][1] == S.WAIT_FOR_HUB, "hub not loaded: retry later")
    hass.hubs = [Hub(pool)]
    timers[-1][2](None); await run_tasks(hass)
    check(len(hass.services.calls) == n + 1, "then fires")

    # fired early (clock moved): re-armed
    CLOCK[0] = NOW
    sch.add(entry())
    timers[-1][2](None); await run_tasks(hass)
    check(len(sch.entries) == 1 and timers[-1][0] == "at", "early: re-armed at the start")

    # remove cancels the timer
    t = timers[-1]
    check(sch.remove(sch.entries[0]["id"]) and t[3] and not sch.entries, "remove cancels")
    check(not sch.remove("nope"), "remove unknown")

    # reminders: to the user's phones with a Play button, then Play pressed on the phone
    timers.clear()
    CLOCK[0] = NOW
    hass.phones = [types.SimpleNamespace(data={"user_id": "u1", "device_name": "Pat's Phone"}),
                   types.SimpleNamespace(data={"user_id": "u2", "device_name": "Kim's Phone"})]
    hass.services.known = {("notify", "mobile_app_pats_phone"), ("notify", "mobile_app_kims_phone")}
    rm = sch.add(entry(kind="remind", before=5, tv_group="g1", target_name="Loft TVs"))
    check(timers[-1][1].timestamp() == NOW + 3600 - 300, "reminder timer 5 min before")
    view = sch.for_players({"media_player.living_room"}, "u1")
    check(view and view[0]["kind"] == "remind" and view[0]["mine"] and "user_id" not in view[0], "own reminder listed, marked mine")
    check(sch.for_players({"media_player.living_room"}, "u2") == [] and sch.for_players({"media_player.living_room"}) == [], "others don't see it")
    n = len(hass.services.calls)
    CLOCK[0] = NOW + 3600 - 300
    timers[-1][2](None); await run_tasks(hass)
    sent = hass.services.calls[n:]
    check(len(sent) == 1 and sent[0][:2] == ("notify", "mobile_app_pats_phone"), f"sent to the setter's phone only: {sent}")
    body = sent[0][2]
    check(body["title"] == "Hawks Hockey starts in 5 minutes" and body["message"].startswith("3:00 PM on US: Sports Net Metro") is not None, "title + message")
    act = body["data"]["actions"][0]
    check(act["action"] == S.ACTION_PREFIX + rm["id"] and act["title"] == "Play on Loft TVs" and body["data"]["tag"].endswith(rm["id"]), "Play button")
    check(not any(c[0] == "iptv_manager" for c in sent), "a reminder doesn't change the TV")
    ev = hass.bus.events[-1]
    check(ev[0] == const.EVENT_REMINDER == "iptv_manager_reminder" and ev[1]["sent_to"] == ["mobile_app_pats_phone"] and ev[1]["error"] is None and ev[2] == "u1", "reminder event")
    check(not sch.get(rm["id"]), "reminder gone from the list once sent")
    # Play pressed on the phone -> play_channel as that user, on the TV group
    cb = hass.bus.listeners[S.EVENT_PHONE_ACTION][0]
    cb(types.SimpleNamespace(data={"action": "SOMETHING_ELSE"})); await run_tasks(hass)
    cb(types.SimpleNamespace(data={"action": S.ACTION_PREFIX + "unknown"})); await run_tasks(hass)
    check(hass.services.calls[-1][0] == "notify", "other actions ignored")
    cb(types.SimpleNamespace(data={"action": act["action"]})); await run_tasks(hass)
    pc = hass.services.calls[-1]
    check(pc[:2] == ("iptv_manager", "play_channel") and pc[2]["tv_group"] == "g1" and pc[3] == "u1", "Play on the phone tunes, as the user")
    CLOCK[0] = NOW + 3600 + 7300
    k = len(hass.services.calls)
    cb(types.SimpleNamespace(data={"action": act["action"]})); await run_tasks(hass)
    check(len(hass.services.calls) == k, "after the program: Play does nothing")
    # no phone (or it fails): a Home Assistant notification
    CLOCK[0] = NOW
    hass.services.fail_notify = {"mobile_app_pats_phone"}
    rm2 = sch.add(entry(kind="remind", before=0))
    CLOCK[0] = NOW + 3600
    timers[-1][2](None); await run_tasks(hass)
    last = hass.services.calls[-1]
    check(last[:2] == ("persistent_notification", "create") and last[2]["notification_id"].endswith(rm2["id"]) and "starts now" in last[2]["title"], "fallback: Home Assistant notification")
    check(hass.bus.events[-1][1]["sent_to"] == ["persistent_notification"], "event says where")
    hass.services.fail_notify = set()
    # a reminder doesn't wait for IPTV Manager to load
    CLOCK[0] = NOW
    rm3 = sch.add(entry(kind="remind", before=5))
    hass.hubs = [Hub(pool, state="not_loaded")]
    CLOCK[0] = NOW + 3600 - 300
    timers[-1][2](None); await run_tasks(hass)
    check(hass.services.calls[-1][0] == "notify" and not sch.get(rm3["id"]), "reminder sent while IPTV Manager loads")
    hass.hubs = [Hub(pool)]

    # restart: drops the old and broken, fires a missed one that's still on, keeps future ones
    STORE[S.STORE_KEY] = {"entries": [
        {**entry(), "id": "future"},
        {**entry(start=NOW - 120, end=NOW + 3000), "id": "missed"},
        {**entry(start=NOW - 3600, end=NOW + 3000), "id": "toolate"},
        {"id": "broken"},
    ]}
    CLOCK[0] = NOW
    timers.clear()
    hass2 = Hass(); hass2.hubs = [Hub(pool)]
    sch2 = await S.async_setup_scheduler(hass2)
    check([e["id"] for e in sch2.entries] == ["future", "missed"], "restart keeps future + missed-but-on")
    check(len(STORE[S.STORE_KEY]["entries"]) == 2, "and saves the cleanup")
    missed = next(t for t in timers if t[1].timestamp() == NOW - 120)
    missed[2](None); await run_tasks(hass2)
    check(hass2.services.calls and not sch2.get("missed"), "missed start tuned at once")

    # too late at fire time: dropped with an event
    sch2.entries[0]["start"] = NOW - 3600
    timers[-2][2](None); await run_tasks(hass2)
    check(not sch2.entries and not hass2.bus.events[-1][1]["ok"] and "Missed" in hass2.bus.events[-1][1]["error"], "too late: dropped")

    sch2.add(entry())
    sch2.async_shutdown()
    check(timers[-1][3], "shutdown cancels timers")
    check(hass2.bus.listeners[S.EVENT_PHONE_ACTION] == [], "and stops listening for phone buttons")

# ------------------------------------------------------------------ following a team
BLOCKED = set()
sys.modules["iptv.limits"] = types.SimpleNamespace(channel_blocked=lambda tv, limits, ch, source, ctx: ch.name in BLOCKED)
TAG = "\u1d38\u1da6\u1d5b\u1d49"

class GuidePool:
    def __init__(self, pid, hits):
        self.playlist_id, self.hits, self.guide, self.data, self.asked = pid, hits, object(), object(), []
        self.chans = {c.name: c for c, _ in hits}
    def find_programs(self, text, ahead):
        self.asked.append((text, ahead)); return list(self.hits)
    def channel_by_name(self, n): return self.chans.get(n)

class FollowData:
    def __init__(self, tvs, pools):
        self.tvs, self.limits, self.pools = tvs, [], pools
    def playlist(self, pid): return next((p for p in self.pools if p.playlist_id == pid), None)

async def follow_main():
    hass = Hass()
    hass.data = {}
    STORE.clear(); scans.clear()
    metro, net = Channel("US: Sports Net Metro", 36130), Channel("Hockey Net", 36140)
    home = GuidePool("pl1", [
        (metro, {"title": f"NHL Hockey : Hawks at Kings {TAG}", "start": NOW + 7200, "end": NOW + 18000, "air": "live"}),
        (net, {"title": "NHL Hockey : Hawks at Kings", "start": NOW + 20000, "end": NOW + 30000, "air": "replay"}),
        (net, {"title": f"NHL Hockey : Bears at Hawks {TAG}", "start": NOW + 90000, "end": NOW + 99000, "air": "live"}),
    ])
    backup = GuidePool("pl2", [(metro, {"title": f"NHL Hockey : Hawks at Kings {TAG}", "start": NOW + 7200, "end": NOW + 18000, "air": "live"})])
    tv = types.SimpleNamespace(player="media_player.living_room", name="Living Room TV", active=home, playlists=[home, backup])
    data = FollowData({"media_player.living_room": tv}, [home, backup])
    hub = types.SimpleNamespace(state="loaded", data={}, runtime_data=data)
    CLOCK[0] = NOW
    sch = await S.async_setup_scheduler(hass)
    check(scans and scans[0][0] == "later" and scans[1][0] == "interval" and scans[1][1].total_seconds() == 1800, "scan soon after start, then every 30 min")
    new = {"team": "the Harbor City Hawks", "kind": "remind", "before": 10, "player": tv.player, "players": [tv.player],
           "tv_group": None, "target_name": "Living Room TV", "user_id": "u1", "live_only": True, "source": "page"}
    check(S.check_follow([], new) is None, "a fine follow")
    check("signed-in" in S.check_follow([], {**new, "user_id": None}), "a reminder follow needs a user")
    check("which team" in S.check_follow([], {**new, "team": "the"}), "no team")
    f = sch.add_follow(new)
    check(f["team"] == "Harbor City Hawks" and f["seen"] == {} and STORE[S.STORE_KEY]["follows"][0]["id"] == f["id"], "added and saved")
    check("already followed" in S.check_follow(sch.follows, new), "the same follow twice")
    check(await sch.async_scan() == 0 and not sch.entries, "IPTV Manager not loaded: nothing")
    hass.hubs = [hub]
    check(await sch.async_scan([f["id"]]) == 2, "two live games set")
    check(home.asked[0] == ("hawks", S.SCHEDULE_AHEAD), "searched by the team's name word, the whole guide window")
    e1, e2 = sorted(sch.entries, key=lambda e: e["start"])
    check(e1["kind"] == "remind" and e1["before"] == 10 and e1["playlist_id"] == "pl1" and e1["start"] == NOW + 7200
          and e1["follow_id"] == f["id"] and e1["source"] == "follow" and e1["user_id"] == "u1", "the live airing from the active playlist")
    check(e2["channel"] == "Hockey Net" and e2["start"] == NOW + 90000, "the next game too")
    check(sch.next_of(f["id"])["id"] == e1["id"], "next_of")
    check(len(STORE[S.STORE_KEY]["follows"][0]["seen"]) == 2, "games remembered (saved)")
    check(await sch.async_scan() == 0 and len(sch.entries) == 2, "scanning again adds nothing")
    sch.remove(e1["id"])
    check(await sch.async_scan() == 0 and len(sch.entries) == 1, "a cancelled game stays cancelled")
    rows = S.schedule_rows(sch.entries, {tv.player: tv.name}, {"u1": "Alex"}, {"pl1": "Home"}, "u1")
    check(rows[0]["follow"] == "Harbor City Hawks", "Scheduled tab row says which follow set it")
    fr = S.follow_rows(sch.follows, sch.entries, {tv.player: tv.name}, {"u1": "Alex"}, "u1")
    check(fr[0]["team"] == "Harbor City Hawks" and fr[0]["waiting"] == 1 and fr[0]["next"]["start"] == NOW + 90000
          and fr[0]["mine"] and fr[0]["set_by"] == "Alex" and fr[0]["before"] == 10 and "user_id" not in fr[0] and "seen" not in fr[0],
          "follow rows: next game, no user ids")

    # a tune follow: a blocked channel is skipped; a clash with a tune set by hand isn't overridden
    BLOCKED.add("Hockey Net")
    hand = sch.add(entry(channel="US: News 1", title="Evening News", start=NOW + 7200, end=NOW + 9000))
    t = sch.add_follow({**new, "kind": "tune", "user_id": None})
    check(await sch.async_scan([t["id"]]) == 0 and sch.next_of(t["id"]) is None, "clash and blocked: nothing set")
    check(len(sch.follows[1]["seen"]) == 1, "the clashing game is remembered (not retried every scan); the blocked one wasn't found")
    BLOCKED.clear()
    sch.remove(hand["id"])

    # stop following: its waiting games go too
    check(sch.remove_follow(f["id"]) == 1 and not any(e.get("follow_id") == f["id"] for e in sch.entries), "stop following cancels its games")
    check(sch.remove_follow(f["id"]) is None and sch.get_follow(t["id"]) is not None, "gone; the other follow stays")

    # old games forgotten; a restart keeps the follows
    sch.follows[0]["seen"] = {"old game": NOW - 7200}
    await sch.async_scan()
    check("old game" not in sch.follows[0]["seen"], "seen pruned")
    STORE[S.STORE_KEY]["follows"].append({"id": "bad"})
    sch2 = S.TuneScheduler(hass); await sch2.async_load()
    check([x["id"] for x in sch2.follows] == [t["id"]], "restart: follows kept, broken ones dropped")
    sch.async_shutdown()
    check(all(x[3] for x in scans[:2]), "shutdown stops the scans")

# hass.data is a plain dict in Home Assistant
Hass.data = {}
asyncio.run(main())
asyncio.run(follow_main())

# the WebSocket side and the card wiring exist
ws = (PKG / "websocket.py").read_text()
check('"iptv_manager/schedule/add"' in ws and '"iptv_manager/schedule/remove"' in ws, "commands")
check("ws_schedule_add)" in ws and "ws_schedule_remove)" in ws, "registered")
check('"scheduled": _scheduled_for(hass, tv, connection.user.id)' in ws, "the guide sends the waiting tunes and your reminders")
check("user_filter(entry.runtime_data.limits, tv, connection.user.id)" in ws.split("def ws_schedule_add")[1], "limits checked when setting")
check('vol.In([KIND_TUNE, KIND_REMIND])' in ws and 'result["notify"]' in ws, "kind + before; says where reminders go")
check(ws.count("_scheduled_for(hass, tv, connection.user.id)") == 3, "lists are per user (own reminders)")
init = (PKG / "__init__.py").read_text()
check("await async_setup_scheduler(hass)" in init, "set up once in async_setup")
# ------------------------------------------------------------------ the Scheduled tab's rows
T0 = 1_900_000_000
ents = [
    {"id": "r1", "kind": "remind", "before": 10, "title": "Late Show", "channel": "US: Late TV", "number": 7, "start": T0 + 3600,
     "end": T0 + 7200, "player": "media_player.lr", "players": ["media_player.lr"], "target_name": "Living Room TV",
     "playlist_id": "pl1", "user_id": "u2", "source": "voice"},
    {"id": "t1", "title": "Hawks Hockey", "channel": "US: Sports Net Metro", "number": 36130, "start": T0 + 3600, "end": T0 + 9000,
     "player": "media_player.lounge", "players": ["media_player.lounge", "media_player.proj"], "tv_group": "g1",
     "target_name": "Loft TVs", "playlist_id": "pl1", "user_id": "u1"},
    {"id": "t0", "kind": "tune", "title": "Morning News", "channel": "US: News 1", "start": T0, "end": T0 + 600,
     "player": "media_player.gone", "playlist_id": "old", "user_id": None, "source": "voice"},
]
rows = S.schedule_rows(ents, {"media_player.lr": "Living Room TV", "media_player.lounge": "Loft Lounge TV", "media_player.proj": "Loft Projector TV"},
                       {"u1": "Alex", "u2": ""}, {"pl1": "Home"}, "u1")
check([r["id"] for r in rows] == ["t0", "t1", "r1"], "soonest first, a tune before a reminder at the same time")
t0, t1, r1 = rows
check(t0["set_by"] is None and t0["source"] == "voice" and t0["playlist"] == "" and t0["number"] is None, "voice speaker: no user; gone playlist: blank")
check(t0["tvs"] == ["media_player.gone"] and t0["target_name"] == "media_player.gone" and t0["before"] is None, "a TV that's gone keeps its entity id")
check(t1["set_by"] == "Alex" and t1["mine"] and t1["source"] == "guide" and t1["tvs"] == ["Loft Lounge TV", "Loft Projector TV"] and t1["tv_group"] == "g1", "group tune")
check(r1["kind"] == "remind" and r1["before"] == 10 and r1["run_at"] == T0 + 3000 and r1["set_by"] == "Someone" and not r1["mine"], "reminder: minutes before, run time, nameless user")
check(all("user_id" not in r and "url" not in r for r in rows), "no user ids or links sent")

card = (PKG / "frontend" / "iptv-guide-card.js").read_text()
check("iptv_manager/schedule/add" in card and "show_tune_at_start" in card, "card")
print(f"OK: {ok} checks")
