/* IPTV Manager: program guide (custom:iptv-guide-card and the Guide tab of the IPTV Manager page).
 *
 * Card options (YAML):
 *   type: custom:iptv-guide-card
 *   entity: media_player.living_room      # the TV it plays on (default: the first TV)
 *   tvs: [media_player.a, media_player.b] # TVs offered in its TV picker (default: all)
 *   tv_group: Loft TVs                    # start on this TV group: Play tunes all its TVs
 *     The TV picker also lists the TV groups (2+ TVs) set up under IPTV Manager (with tvs:
 *     the groups that have one of those TVs). With a group, the guide shows its first TV's
 *     channels; the other TVs get the same channel (by name on another playlist).
 *   category: "USA | News"                # starting category (default: the TV's); "All channels" = every one
 *   hours: 3                              # 1 to 6
 *   show_search: true                     # program search box (in the category shown)
 *   show_channel_search: true             # "Find a channel" box (name or number, in the category shown)
 *   show_pickers: true                    # TV and category pickers
 *   show_remind: true                     # "Remind me" for programs not on yet: a notification
 *                                         # on your phones (Home Assistant app, with a Play
 *                                         # button) or in Home Assistant
 *   remind_before: 5                      # minutes ahead (0 = at the start), 0 to 120
 *   show_details: true                    # program details in the pop-up (description, episode,
 *                                         # categories, New) when the guide has them
 *   show_live: true                       # LIVE badge on games the guide marks live, and
 *                                         # replays of games dimmed (from the provider's
 *                                         # live marks in titles)
 *   show_filters: true                    # On now / Live / Sports buttons (they combine; need
 *                                         # the full guide)
 *   filter: [live, sports]                # filters on at the start: now, live, sports
 *   show_jump: true                       # "Jump to" list: tonight, tomorrow, or any hour the
 *                                         # guide has data for (3 hours back to ~30 ahead)
 *   height: 520px                         # scroll the channel list inside the card
 *   show_logos: true                      # channel logos (false: channel numbers)
 *   show_favorites: true                  # a star by each channel and in the Play pop-up to
 *                                         # add/remove it from the TV's favorites
 *   show_tune_at_start: true              # "Tune at start" for programs not on yet (the TV, or
 *                                         # the TV group, changes channel when it begins) and
 *                                         # the list of waiting tunes with Cancel
 *   title: Guide
 * Plain JS, no build step; keep it ASCII.
 */
const GUIDE_VERSION = "0.8.1";
const GUIDE_PAGE = 50;
const GUIDE_TICK_MS = 60000;       // move the "now" line
const GUIDE_RELOAD_MS = 300000;    // reload the programs while "now" is in view
const GUIDE_PAGE_MAX = 100;        // channels per request (the server's cap)
const GUIDE_LOAD_BEFORE = 2 * 3600; // a fresh load: this much before the spot viewed...
const GUIDE_LOAD_AFTER = 6 * 3600;  // ...and this much after what's on screen
const GUIDE_EXTEND = 6 * 3600;      // scrolling near a loaded edge loads this much more
const GUIDE_EDGE = 1800;            // how near (s) the edge counts as near
const GUIDE_MIN_PXH = 160;          // narrowest hour (px): a phone shows less time and scrolls
const GUIDE_DONE_MS = 1200;        // the play pop-up closes this long after "Done."

function esc(text) {
  return String(text).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

const GUIDE_STYLE = `
:host { display: block; color: var(--primary-text-color); font-family: var(--ha-font-family-body, Roboto, sans-serif); }
.gwrap.framed { background: var(--card-background-color, #fff); border-radius: var(--ha-card-border-radius, 12px);
  border: 1px solid var(--divider-color, #e0e0e0); }
.gwrap > .ggrid, .gwrap > .gnote, .gwrap > .gresults, .gwrap > .gmore { margin-left: 12px; margin-right: 12px; }
.gwrap > .ggrid { margin-bottom: 12px; }
.intro { padding: 12px 16px; color: var(--secondary-text-color); font-size: 14px; line-height: 1.45; }
.intro[hidden], [hidden] { display: none !important; }
.tools { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding: 12px; }
.framed .tools { border-top: 1px solid var(--divider-color, #e0e0e0); }
input, select { font: inherit; font-size: 14px; padding: 6px 8px; border-radius: 6px;
  border: 1px solid var(--divider-color, #ccc); background: var(--card-background-color, #fff);
  color: var(--primary-text-color); box-sizing: border-box; max-width: 100%; }
button { font: inherit; font-size: 14px; padding: 6px 12px; border-radius: 18px; cursor: pointer;
  border: 1px solid var(--divider-color, #ccc); background: transparent; color: var(--primary-text-color); }
button.primary { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: transparent; }
button:disabled { opacity: .45; cursor: default; }
.gfilters { display: inline-flex; gap: 6px; flex-wrap: wrap; }
.gflt[aria-pressed="true"] { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: transparent; }
.ggrid.scrolls { overflow-y: auto; }
.ggrid.scrolls .ghead { position: sticky; top: 0; z-index: 3; }
.gtools label { display: inline-flex; align-items: center; gap: 6px; }
.gtools .gfind { flex: 1 1 180px; }
.gtools .gchq { flex: 0 1 220px; min-width: 150px; }
.gnote { font-size: 13px; color: var(--secondary-text-color); margin: 6px 0; }
.gnote.error { color: var(--error-color, #db4437); }
.ggrid { border: 1px solid var(--divider-color); border-radius: 8px; overflow-x: auto; overflow-y: hidden; overscroll-behavior-x: contain; }
.grow, .ghead { display: grid; grid-template-columns: var(--gchw, 210px) var(--glw, 1fr); width: calc(var(--gchw, 210px) + var(--glw, 0px)); min-width: 100%; border-top: 1px solid var(--divider-color); min-height: 46px; }
.ghead { border-top: none; min-height: 28px; background: var(--secondary-background-color, rgba(127,127,127,.08)); font-size: 12px; font-weight: 500; }
.grow.playing .gch { box-shadow: inset 4px 0 0 var(--primary-color); }
.gch { padding: 6px 8px; font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; cursor: pointer; border-right: 1px solid var(--divider-color); display: flex; align-items: center; gap: 6px;
  position: sticky; left: 0; z-index: 2; background: var(--card-background-color, #fff); }
.ghead .gch { cursor: default; z-index: 4; background: var(--secondary-background-color, var(--card-background-color, #fff)); }
.gch:hover .gname { text-decoration: underline; }
.gnum { color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
.glogo { flex: none; width: 56px; height: 34px; display: flex; align-items: center; justify-content: center;
  border-radius: 4px; background: rgba(127,127,127,.12); }
.glogo img { max-width: 52px; max-height: 30px; object-fit: contain; display: block; }
.glane { position: relative; overflow: hidden; }
.gtick { position: absolute; top: 0; bottom: 0; padding: 6px 4px; border-left: 1px solid var(--divider-color); white-space: nowrap; }
.gprog { position: absolute; top: 3px; bottom: 3px; padding: 3px 6px; box-sizing: border-box; border-radius: 6px; border: 1px solid var(--divider-color); background: var(--card-background-color); font-size: 12px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; cursor: pointer; }
.gprog.now { background: rgba(3,169,244,.12); border-color: rgba(3,169,244,.45); }
.gprog.sel { outline: 2px solid var(--primary-color); }
.gprog span { display: block; color: var(--secondary-text-color); font-size: 11px; }
.gprog .glive { display: inline-block; margin-right: 4px; padding: 0 4px; border-radius: 4px; font-size: 10px; font-weight: 700;
  letter-spacing: .03em; line-height: 15px; vertical-align: 1px; background: var(--error-color, #db4437); color: #fff; }
.gprog.replay { opacity: .6; }
.gprog.off { opacity: .35; }
.gprog.replay.sel, .gprog.off.sel, .gprog.off:hover { opacity: 1; }
.gres .glive { display: inline-block; margin-right: 4px; padding: 0 4px; border-radius: 4px; font-size: 10px; font-weight: 700;
  line-height: 15px; vertical-align: 1px; background: var(--error-color, #db4437); color: #fff; }
.gres .greplay { color: var(--secondary-text-color); font-size: 12px; }
.gprog.cut-l { border-top-left-radius: 0; border-bottom-left-radius: 0; }
.gprog.cut-r { border-top-right-radius: 0; border-bottom-right-radius: 0; }
.gnone { position: sticky; left: calc(var(--gchw, 210px) + 8px); display: inline-block; padding-top: 14px; font-size: 12px; color: var(--secondary-text-color); }
.gnowline { position: absolute; top: 0; bottom: 0; width: 2px; background: var(--error-color, #db4437); pointer-events: none; z-index: 1; }
.gresults { border: 1px solid var(--divider-color); border-radius: 8px; padding: 10px 12px; margin: 8px 0; font-size: 14px; }
.gdetail { position: fixed; inset: 0; z-index: 20; background: rgba(0,0,0,.45); display: flex; align-items: center; justify-content: center; padding: 16px; }
.gdetail[hidden] { display: none; }
.gbox { background: var(--card-background-color, #fff); color: var(--primary-text-color); border-radius: 12px; box-shadow: 0 8px 28px rgba(0,0,0,.35); width: 100%; max-width: 420px; padding: 18px 20px 14px; font-size: 14px; }
.gbox .gq { font-size: 13px; color: var(--secondary-text-color); margin-bottom: 6px; }
.gbox .gt { font-weight: 500; font-size: 17px; }
.gbox .gsub { color: var(--secondary-text-color); margin: 4px 0 2px; }
.gbox .gwhere { margin: 0 0 14px; }
.gbox .gtvs { margin-top: -10px; }
.gbox .gbtns { display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap; }
.gbox .gfav { margin-right: auto; }
.gstar { flex: none; border: 0; background: none; padding: 2px; margin: 0; border-radius: 4px; font-size: 18px; line-height: 1;
  color: var(--secondary-text-color); opacity: .5; cursor: pointer; }
.gstar:hover, .gstar:focus-visible { opacity: 1; }
.gstar.on, .gfav.on { color: var(--warning-color, #f4b400); opacity: 1; }
.gstar:disabled { cursor: default; }
.gbox .gmsg { margin: 0 0 10px; font-size: 13px; }
.gbox .gep { margin: 2px 0 0; font-weight: 500; }
.gbox .gcat { color: var(--secondary-text-color); font-size: 12px; margin: 2px 0 0; }
.gbox .gdesc { margin: 8px 0 4px; line-height: 1.45; max-height: 9.5em; overflow-y: auto; white-space: pre-line; }
.gbox .gnew { display: inline-block; vertical-align: middle; margin-left: 6px; padding: 0 6px; border-radius: 8px; font-size: 11px; font-weight: 500;
  background: var(--primary-color); color: var(--text-primary-color, #fff); }
.gbox .gair { display: inline-block; vertical-align: middle; margin-left: 6px; padding: 0 6px; border-radius: 8px; font-size: 11px; font-weight: 500;
  background: var(--secondary-text-color); color: var(--card-background-color, #fff); }
.gbox .gair.live { background: var(--error-color, #db4437); color: #fff; }
.gbox .gmsg.error { color: var(--error-color, #db4437); }
.gres { display: flex; gap: 8px; padding: 6px 2px; border-top: 1px solid var(--divider-color); cursor: pointer; }
.gres:first-of-type { border-top: none; }
.gres:hover .gt { text-decoration: underline; }
.gres .gwhen { color: var(--secondary-text-color); white-space: nowrap; min-width: 150px; font-size: 13px; }
.gres .gon { color: var(--primary-color); font-weight: 500; }
.gmore { text-align: center; margin: 10px 0; }
.gprog.sched { border: 2px dashed var(--primary-color); }
.gprog.sched::before { content: "\\23F0  "; }
.gprog.remind:not(.sched) { border: 2px dotted var(--primary-color); }
.gprog.remind::before { content: "\\1F514  "; }
.gprog.sched.remind::before { content: "\\23F0\\1F514  "; }
.gsched .gkind { color: var(--secondary-text-color); white-space: nowrap; font-size: 12px; }
.gsched { border: 1px solid var(--divider-color); border-radius: 8px; padding: 6px 12px; margin: 8px 0; font-size: 13px; }
.gsched .gsh { font-weight: 500; margin: 2px 0 4px; }
.gsched .gsi { display: flex; gap: 8px; align-items: center; padding: 4px 0; border-top: 1px solid var(--divider-color); }
.gsched .gsi:first-of-type { border-top: none; }
.gsched .gsi .gwhen { color: var(--secondary-text-color); white-space: nowrap; min-width: 110px; }
.gsched .gsi .gwhat { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.gsched .gsi button { padding: 2px 10px; font-size: 13px; }
.gwrap > .gsched { margin-left: 12px; margin-right: 12px; }
@media (max-width: 600px) { .grow, .ghead { grid-template-columns: 130px 1fr; } }
`;

const GUIDE_HTML = `
<div class="gwrap">
  <div class="intro">
    What's on, from the playlist's program guide. Pick a TV (its playlist, favorites and the channel
    playing), a category and a time. Click a program or a channel: a pop-up asks whether to play it on
    the TV, and nothing changes on the TV until you press Play.
  </div>
  <div class="tools gtools">
    <label class="gtvw">TV: <select class="gtv"></select></label>
    <label class="gplw" hidden>Playlist: <select class="gpl"></select></label>
    <label class="ggw">Category: <select class="ggroup"></select></label>
    <span class="gfilters" role="group" aria-label="Show only">
      <button class="gflt" data-f="now" aria-pressed="false" title="Only channels with a program on now">On now</button>
      <button class="gflt" data-f="live" aria-pressed="false" title="Only channels with a live program (as the guide marks it), now or in the next 26 hours">Live</button>
      <button class="gflt" data-f="sports" aria-pressed="false" title="Only channels with a game or sports show, now or in the next 26 hours">Sports</button>
    </span>
    <input type="search" class="gchq" placeholder="Find a channel (name or number)" aria-label="Find a channel">
    <button class="gprev" title="Earlier">&lsaquo; Earlier</button>
    <button class="gnow" title="Back to now">Now</button>
    <button class="gnext" title="Later">Later &rsaquo;</button>
    <select class="gjump" aria-label="Jump to a day and time"></select>
    <input type="search" class="gfind" placeholder="Find a program (on now or in the next 26 hours)" aria-label="Find a program">
  </div>
  <div class="gresults" hidden></div>
  <div class="gsched" hidden></div>
  <div class="gdetail" hidden></div>
  <div class="gnote"></div>
  <div class="ggrid"></div>
  <div class="gmore" hidden><button>Show more channels</button></div>
</div>`;

function clock(t) {
  return new Date(t * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

function dayClock(t, now) {
  const d = new Date(t * 1000);
  const today = new Date(now * 1000);
  const tomorrow = new Date(now * 1000 + 86400000);
  const same = (a, b) => a.toDateString() === b.toDateString();
  const day = same(d, today) ? "" : same(d, tomorrow) ? "Tomorrow " : d.toLocaleDateString([], { weekday: "short" }) + " ";
  return day + clock(t);
}

/** The card's `filter` option (one or a list) as filter names. */
function guideFilters(value) {
  const list = value === undefined || value === null ? [] : [].concat(value);
  return ["now", "live", "sports"].filter((f) => list.includes(f));
}

class GuideView {
  constructor(host, root, cfg) {
    this.host = host;
    this.root = root;
    this.cfg = cfg || {};
    this.data = null;
    this.channels = [];
    this.player = this.cfg.entity || (this.cfg.tvs && this.cfg.tvs[0]) || null;
    this.playlistId = this.cfg.playlist || null;
    this.group = this.cfg.category || null;
    this.tvGroup = null;     // a TV group's id: Play tunes all its TVs
    this.filters = new Set(guideFilters(this.cfg.filter));  // "now", "live", "sports"
    this.query = "";         // "Find a channel": filters the category's rows
    this.wantGroup = typeof this.cfg.tv_group === "string" ? this.cfg.tv_group.trim() : "";
    this.start = null;       // null = now
    this.hours = Math.min(Math.max(Number(this.cfg.hours) || 3, 1), 6);
    this.sel = null;         // {row, prog} or {program} from search
    this.visible = false;
    this.ticker = null;
    this.loadedAt = 0;
    this.seq = 0;
    this.findSeq = 0;
    this.found = [];
    this.details = new Map();  // "playlist|channel|start" -> details, null (none) or "wait"
    const $ = (q) => root.querySelector(q);
    this.grid = $(".ggrid");
    this.note = $(".gnote");
    this.detail = $(".gdetail");
    this.results = $(".gresults");
    this.schedBox = $(".gsched");
    this.schedBox.addEventListener("click", (ev) => {
      const b = ev.target.closest(".gsx");
      if (b) this.unschedule(b.dataset.id, b.dataset.kind);
    });
    $(".gtv").addEventListener("change", (ev) => this.pickTv(ev.target.value));
    $(".gpl").addEventListener("change", (ev) => { this.playlistId = ev.target.value; this.group = null; this.load(); });
    $(".ggroup").addEventListener("change", (ev) => { this.group = ev.target.value; this.load(); });
    $(".gchq").addEventListener("input", (ev) => {
      clearTimeout(this.chTimer);
      const q = ev.target.value.trim();
      this.chTimer = setTimeout(() => { if (q !== this.query) { this.query = q; this.load(); } }, 350);
    });
    $(".gfilters").addEventListener("click", (ev) => {
      const b = ev.target.closest(".gflt");
      if (!b) return;
      const f = b.dataset.f;
      if (!this.filters.delete(f)) this.filters.add(f);
      this._paintFilters();
      this.load();
    });
    $(".gprev").addEventListener("click", () => this.shift(-1));
    $(".gnext").addEventListener("click", () => this.shift(1));
    $(".gjump").addEventListener("change", (ev) => {
      const v = ev.target.value;
      if (v === "now") this.goTo(null);
      else if (v) this.goTo(Number(v));
    });
    $(".gnow").addEventListener("click", () => this.goTo(null));
    $(".gmore button").addEventListener("click", () => this.load(true));
    $(".gfind").addEventListener("input", (ev) => {
      clearTimeout(this.findTimer);
      const q = ev.target.value;
      this.findTimer = setTimeout(() => this.find(q), 350);
    });
    this.grid.addEventListener("click", (ev) => this._onGrid(ev));
    // The timeline scrolls sideways: follow it, and load more near a loaded edge.
    this.range = null;       // {lo, hi}: the stretch of time loaded
    this.viewAt = null;      // the time at the left edge of what's on screen
    this.grid.addEventListener("scroll", () => {
      if (this.scrollFrame) return;
      const later = typeof requestAnimationFrame === "function" ? requestAnimationFrame : (f) => setTimeout(f, 16);
      this.scrollFrame = later(() => { this.scrollFrame = null; this._onScroll(); });
    }, { passive: true });
    if (typeof ResizeObserver === "function") {
      this.resizer = new ResizeObserver(() => {
        const w = this.grid.clientWidth;
        if (!this.data || !w || w === this.gridWidth) return;
        this.paintGrid();
        this._setView(this.viewAt, false);
      });
      this.resizer.observe(this.grid);
    }
    // A logo that doesn't load: show the channel number instead (and skip it from now on).
    this.badLogos = new Set();
    this.grid.addEventListener("error", (ev) => {
      const img = ev.target;
      if (!img || img.tagName !== "IMG") return;
      this.badLogos.add(img.dataset.logo);
      const cell = img.closest(".gch");
      img.parentNode.remove();
      if (cell) { cell.classList.remove("haslogo"); const n = cell.querySelector(".gnum"); if (n) n.hidden = false; }
    }, true);
    this.results.addEventListener("click", (ev) => {
      const r = ev.target.closest(".gres");
      if (r) this.select({ program: this.found[Number(r.dataset.i)] });
    });
    this.detail.addEventListener("click", (ev) => {
      if (ev.target.closest(".gplay")) this.play();
      else if (ev.target.closest(".gat")) this.schedule();
      else if (ev.target.closest(".gunat")) { const e = this._schedOf(this._target()); if (e) this.unschedule(e.id); }
      else if (ev.target.closest(".grem")) this.schedule("remind");
      else if (ev.target.closest(".gunrem")) { const e = this._remindOf(this._target()); if (e) this.unschedule(e.id, "remind"); }
      else if (ev.target.closest(".gfav")) { const t = this._target(); if (t) this.toggleFav(t.channel.name); }
      else if (ev.target.closest(".gclose") || ev.target === this.detail) this.select(null);  // Cancel or outside
    });
    this._onKey = (ev) => { if (ev.key === "Escape" && this.sel) this.select(null); };
  }

  get hass() { return this.host._hass; }

  /** The TVs to offer: all, or the card's `tvs` list (in that order). */
  _tvs(all) {
    const only = this.cfg.tvs;
    if (!only || !only.length) return all;
    return only.map((p) => all.find((t) => t.player === p)).filter(Boolean);
  }

  /** The TV groups to offer: all, or with `tvs`, those with one of the card's TVs. */
  _groups(d) {
    const all = (d && d.tv_groups) || [];
    const only = this.cfg.tvs;
    if (!only || !only.length) return all;
    return all.filter((g) => g.players.some((p) => only.includes(p)));
  }

  /** The chosen TV group (null: one TV). */
  _tvGroup() {
    return (this.tvGroup && this._groups(this.data).find((g) => g.id === this.tvGroup)) || null;
  }

  /** TV picker: a player, or "g:<id>" for a TV group (its first TV leads). */
  pickTv(value) {
    if (value.startsWith("g:")) {
      const g = this._groups(this.data).find((x) => "g:" + x.id === value);
      if (!g) return;
      this.tvGroup = g.id;
      if (g.players.includes(this.player)) { this.paintTools(); this.paintDetail(); return; }
      this.player = g.players[0];
    } else {
      this.tvGroup = null;
      if (value === this.player) { this.paintTools(); this.paintDetail(); return; }
      this.player = value;
    }
    this.playlistId = null;
    this.group = null;
    this.load();
  }

  show() {
    this.visible = true;
    window.addEventListener("keydown", this._onKey);
    if (!this.data) this.load();
    else if (Date.now() - this.loadedAt > GUIDE_RELOAD_MS && this._nowInView()) this.load(false, true);
    clearInterval(this.ticker);
    this.ticker = setInterval(() => this.tick(), GUIDE_TICK_MS);
  }

  hide() {
    this.visible = false;
    window.removeEventListener("keydown", this._onKey);
    clearInterval(this.ticker);
    this.ticker = null;
    clearTimeout(this.closeTimer);
    if (this.sel) this.select(null);
  }

  tick() {
    if (!this.visible || !this.data) return;
    // fresh programs while "now" is on screen (not under an open pop-up)
    if (Date.now() - this.loadedAt > GUIDE_RELOAD_MS && this._nowInView() && !this.sel) { this.load(false, true); return; }
    this.data.now = Date.now() / 1000;
    this.paintGrid();
    this._paintNav();
    this.paintSched();
  }

  /** The whole timeline: from the first window's start (on the half hour) to where the
   * guide ends. */
  _timeline() {
    const d = this.data;
    const first = d.first != null ? d.first : d.start;
    const t0 = Math.min(first - (first % 1800), d.start);
    const end = d.limit_end != null ? d.limit_end : d.last != null ? d.last + this.hours * 3600 : d.end;
    const t1 = Math.max(end, d.end, t0 + this.hours * 3600);
    return { t0, t1 };
  }

  _nowStart() { const now = Date.now() / 1000; return now - (now % 1800); }

  _nowInView() {
    if (this.viewAt == null) return this.start === null;
    const now = Date.now() / 1000;
    return now >= this.viewAt && now < this.viewAt + this.hours * 3600;
  }

  /** Earlier / Later: scroll by what's on screen. */
  shift(dir) {
    if (!this.data) return;
    const base = this.goal != null ? this.goal : this.viewAt;
    this._setView(base + dir * this.hours * 3600, true);
    this.start = this.goal != null ? this.goal : this.viewAt;
  }

  /** Now (t null) or a Jump to time: scroll there, loading it first if it isn't loaded. */
  goTo(t) {
    const v = t === null ? this._nowStart() : t;
    this.start = t;
    const r = this.range;
    if (this.data && r && v >= r.lo && v + this.hours * 3600 <= r.hi) { this._setView(v, true); return; }
    this.load();
  }

  /** Put time t at the left edge (kept inside the timeline). */
  _setView(t, smooth) {
    if (!this.data) return;
    const { t0, t1 } = this._timeline();
    const v = Math.min(Math.max(t == null ? this._nowStart() : t, t0), Math.max(t1 - this.hours * 3600, t0));
    this.viewAt = v;
    const x = ((v - t0) / 3600) * this.pxh;
    this.goal = smooth ? v : null;
    // a glide that's interrupted (the scrollbar grabbed) never gets there: read the real spot
    clearTimeout(this.goalTimer);
    if (smooth) this.goalTimer = setTimeout(() => { this.goal = null; this._onScroll(); }, 1000);
    if (typeof this.grid.scrollTo === "function") {
      try { this.grid.scrollTo({ left: x, behavior: smooth ? "smooth" : "auto" }); } catch (e) { this.grid.scrollLeft = x; }
    } else {
      this.grid.scrollLeft = x;
    }
    this._paintNav();
    this._checkEdges();
  }

  _onScroll() {
    if (!this.data || !this.pxh || !this.grid.clientWidth) return;  // not laid out (hidden tab)
    const { t0 } = this._timeline();
    const v = t0 + (this.grid.scrollLeft / this.pxh) * 3600;
    if (this.goal != null && Math.abs(v - this.goal) > 60) { this.viewAt = v; this._paintNav(); return; }  // still gliding
    this.goal = null;
    clearTimeout(this.goalTimer);
    if (Math.abs(v - this.viewAt) < 30) { this._paintNav(); return; }
    this.viewAt = v;
    this.start = v;
    this._paintNav();
    this._checkEdges();
  }

  /** Near a loaded edge (and the timeline goes on): load the next stretch. */
  _checkEdges() {
    const r = this.range;
    if (!r || !this.data || this.extending) return;
    const { t0, t1 } = this._timeline();
    const at = this.goal != null ? this.goal : this.viewAt;
    const done = this.edgeDone || {};
    if (at - GUIDE_EDGE < r.lo && r.lo > t0 && !done[-1]) this._extend(-1);
    else if (at + this.hours * 3600 + GUIDE_EDGE > r.hi && r.hi < t1 && !done[1]) this._extend(1);
  }

  /** The request's TV, playlist, category and channel search. */
  _msg(extra) {
    const msg = { type: "iptv_manager/guide", hours: this.hours, ...extra };
    if (this.player) msg.player = this.player;
    if (this.playlistId) msg.playlist_id = this.playlistId;
    if (this.group) msg.group = this.group;
    if (this.query) msg.query = this.query;
    if (this.filters.size) msg.filters = [...this.filters];
    return msg;
  }

  /** With filters: the moment they were worked out for, so that more channels and more
   * time come from the same list. */
  _filterAt() {
    const at = this.data && this.data.filter_at;
    return this.filters.size && at != null ? { filter_at: at } : {};
  }

  _paintFilters() {
    const d = this.data;
    this.root.querySelectorAll(".gflt").forEach((b) => {
      b.setAttribute("aria-pressed", String(this.filters.has(b.dataset.f)));
      b.disabled = !!d && !d.full_guide;  // the short guide can't be filtered
    });
  }

  /** What the filters leave, in words: "live sports on now". */
  _filterText() {
    const f = new Set((this.data && this.data.filters) || []);
    const what = f.has("live") ? (f.has("sports") ? "live sports" : "live programs") : f.has("sports") ? "sports" : "programs";
    return f.size ? `${what}${f.has("now") ? " on now" : " now or in the next 26 hours"}` : "";
  }

  /** Why the list is empty. */
  _emptyText() {
    const d = this.data;
    const all = d.group !== "All channels" ? " Pick All channels to search them all." : "";
    const filt = this._filterText();
    if (d.query) return `No channel in ${d.group} matches "${d.query}"${filt ? ` with ${filt}` : ""}.${all}`;
    if (filt) return `No ${filt} in ${d.group}.${all}`;
    return "No channels here.";
  }

  /** Load the next stretch of time for the channels shown and add it to their rows. */
  async _extend(dir) {
    const r = this.range;
    const { t0, t1 } = this._timeline();
    const lo = dir < 0 ? Math.max(t0, r.lo - GUIDE_EXTEND) : r.hi;
    const hi = dir < 0 ? r.lo : Math.min(t1, r.hi + GUIDE_EXTEND);
    if (hi - lo < 60) return;
    const seq = this.seq;
    this.extending = true;
    let got = null;
    try {
      const rows = [];
      const count = Math.max(this.channels.length, 1);
      for (let off = 0; off < count; off += GUIDE_PAGE_MAX) {
        const res = await this.hass.callWS(this._msg({ start: lo, end: hi, offset: off, limit: Math.min(GUIDE_PAGE_MAX, count - off), ...this._filterAt() }));
        if (seq !== this.seq) return;  // the TV, category or time changed meanwhile
        if (!got) got = { lo: res.start, hi: res.end };
        rows.push(...res.channels);
        if (res.channels.length < GUIDE_PAGE_MAX) break;
      }
      rows.forEach((row, i) => {
        const ch = this.channels[i];
        if (!ch || ch.name !== row.name) return;
        const seen = new Set(ch.programmes.map((p) => p.start + "|" + p.title));
        const add = row.programmes.filter((p) => !seen.has(p.start + "|" + p.title));
        if (add.length) ch.programmes = ch.programmes.concat(add).sort((a, b) => a.start - b.start);
      });
    } catch (err) {
      if (seq !== this.seq) return;
      this.note.textContent = (err && err.message) || "Couldn't load more of the guide.";
      this.note.classList.add("error");
      return;
    } finally {
      if (seq === this.seq) this.extending = false;
    }
    const grown = { lo: Math.min(r.lo, got ? got.lo : lo), hi: Math.max(r.hi, got ? got.hi : hi) };
    // nothing more came back that way (the guide's edge): stop asking until the next fresh load
    if (grown.lo === r.lo && grown.hi === r.hi) (this.edgeDone = this.edgeDone || {})[dir] = true;
    this.range = grown;
    this.paintGrid();
    this._paintNav();
    this._checkEdges();
  }

  /** A fresh load around the spot to view (`start`, or now); `more` = the next page of
   * channels for the stretch loaded; `keep` = the same stretch again (fresh programs),
   * staying where the timeline is scrolled. */
  async load(more = false, keep = false) {
    const seq = ++this.seq;
    this.extending = false;
    const view = this.start !== null ? this.start : this._nowStart();
    const msg = this._msg({ limit: GUIDE_PAGE, offset: more ? this.channels.length : 0 });
    if (more) Object.assign(msg, this._filterAt());
    if ((more || keep) && this.range) {
      msg.start = this.range.lo;
      msg.end = this.range.hi;
      if (keep) msg.limit = Math.min(GUIDE_PAGE_MAX, Math.max(GUIDE_PAGE, this.channels.length));
    } else {
      msg.start = view - GUIDE_LOAD_BEFORE;
      msg.end = view + this.hours * 3600 + GUIDE_LOAD_AFTER;
    }
    this.note.classList.remove("error");
    this.note.textContent = "Loading the guide...";
    let res;
    try {
      res = await this.hass.callWS(msg);
    } catch (err) {
      if (seq !== this.seq) return;
      this.note.textContent = (err && err.message) || "Couldn't load the guide.";
      this.note.classList.add("error");
      return;
    }
    if (seq !== this.seq) return;  // a newer request was sent meanwhile
    this.loadedAt = Date.now();
    this.data = res;
    if (this.wantGroup) {  // the card's tv_group: by name or id, once
      const want = this.wantGroup.toLowerCase();
      const g = this._groups(res).find((x) => x.id === this.wantGroup || x.name.toLowerCase() === want);
      this.wantGroup = "";
      if (g) {
        this.tvGroup = g.id;
        if (!g.players.includes(res.player)) { this.player = g.players[0]; this.playlistId = null; this.group = null; this.load(); return; }
      }
    }
    this.player = res.player;
    const tg = this._tvGroup();
    if (tg && !tg.players.includes(res.player)) this.tvGroup = null;
    this.playlistId = res.playlist_id;
    this.group = res.group;
    this.channels = more ? this.channels.concat(res.channels) : res.channels;
    if (!more && this.sel && this.sel.row) this.sel = null;
    if (!more) { this.range = { lo: res.start, hi: res.end }; this.edgeDone = {}; }
    const fresh = !more && !keep;
    if (fresh || this.viewAt == null) this.viewAt = view;
    this.paintTools();
    this.paintGrid();
    this._setView(this.viewAt, false);
    this.paintSched();
    this.paintDetail();
    // Find a program follows the category (and TV / playlist): search again where it moved
    const box = this.root.querySelector(".gfind");
    if (!more && box && box.value.trim() && this._where() !== this.findWhere) this.find(box.value);
  }

  paintTools() {
    const d = this.data;
    const $ = (q) => this.root.querySelector(q);
    const tvs = this._tvs(d.tvs);
    const tgs = this._groups(d);
    const opts = tvs.map((t) => `<option value="${esc(t.player)}">${esc(t.name)}</option>`).join("");
    const gopts = tgs.map((g) => `<option value="g:${esc(g.id)}">${esc(g.name)} (${g.players.length} TVs)</option>`).join("");
    $(".gtv").innerHTML = tgs.length ? `<optgroup label="TVs">${opts}</optgroup><optgroup label="TV groups">${gopts}</optgroup>` : opts;
    const tg = this._tvGroup();
    $(".gtv").value = tg ? "g:" + tg.id : (d.player || "");
    $(".gtvw").hidden = tvs.length < 2 && !tgs.length && !!this.cfg.card;
    const tv = d.tvs.find((t) => t.player === d.player);
    const pls = tv ? tv.playlists : [];
    $(".gplw").hidden = pls.length < 2;
    $(".gpl").innerHTML = pls.map((p) => `<option value="${esc(p.id)}">${esc(p.title)}${tv.active === p.id ? " (active)" : ""}</option>`).join("");
    $(".gpl").value = d.playlist_id || "";
    $(".ggroup").innerHTML = d.groups.map((g) => `<option>${esc(g)}</option>`).join("");
    $(".ggroup").value = d.group || "";
    this._paintFilters();
    $(".gjump").innerHTML = this._jumpOptions(d);
    $(".gjump").value = "";
    const notes = [];
    if (!d.tvs.length) notes.push("Add a TV first.");
    else if (!d.loaded) notes.push("The playlist is still loading.");
    else if (!d.has_epg) notes.push("This playlist has no program guide (add a guide link under its Settings).");
    else if (!d.full_guide) notes.push("Showing the provider's short guide (now and next) for up to 30 channels. Turn on the full guide in the playlist's Settings for the whole timeline.");
    const shown = this.channels.length;
    const what = d.query ? `${d.group}: ${d.total} channel${d.total === 1 ? "" : "s"} matching "${d.query}"` : `${d.group}: ${d.total} channel${d.total === 1 ? "" : "s"}`;
    const filt = this._filterText();
    if (d.total) notes.push(`${what}${filt ? ` with ${filt}` : ""}${shown < d.total ? `, showing ${shown}` : ""}.`);
    this.noteBase = notes.join(" ");
    this.note.textContent = this.noteBase;
    this._paintNav();
    $(".gmore").hidden = !(d.full_guide && shown < d.total);
  }

  /** Earlier / Now / Later, and the time on screen in the note. */
  _paintNav() {
    const d = this.data;
    if (!d || this.viewAt == null) return;
    const $ = (q) => this.root.querySelector(q);
    const { t0, t1 } = this._timeline();
    const v = this.goal != null ? this.goal : this.viewAt;
    $(".gprev").disabled = v <= t0 + 60;
    $(".gnext").disabled = v + this.hours * 3600 >= t1 - 60;
    $(".gnow").disabled = Math.abs(v - this._nowStart()) < 600;
    if (this.note.classList.contains("error") || !d.total) return;
    const shown = `${dayClock(v, d.now)} to ${clock(v + this.hours * 3600)}.`;
    this.note.textContent = this.noteBase ? `${this.noteBase} ${shown}` : shown;
  }

  /** Column and hour widths: `hours` fill the space, never narrower than GUIDE_MIN_PXH
   * an hour (a phone shows less and scrolls); a narrow card gets a narrower channel column. */
  _metrics() {
    const w = this.grid.clientWidth || 0;
    this.gridWidth = w;
    const width = w || 900;
    this.chw = width < 560 ? 120 : 210;
    this.pxh = Math.max(GUIDE_MIN_PXH, (width - this.chw - 2) / this.hours);
  }

  paintGrid() {
    const d = this.data;
    if (!d) return;
    this._metrics();
    const { t0, t1 } = this._timeline();
    const px = (t) => ((Math.min(Math.max(t, t0), t1) - t0) / 3600) * this.pxh;
    const laneW = px(t1);
    let ticks = "";
    for (let t = t0 - (t0 % 1800) + (t0 % 1800 ? 1800 : 0); t < t1; t += 1800) {
      ticks += `<div class="gtick" style="left:${px(t).toFixed(1)}px">${esc(clock(t))}</div>`;
    }
    const nowIn = d.now >= t0 && d.now < t1;
    const nowLine = nowIn ? `<div class="gnowline" style="left:${px(d.now).toFixed(1)}px"></div>` : "";
    const fade = (d.filters || []).some((f) => f !== "now");  // Live / Sports: the others fade
    const rows = this.channels.map((ch, i) => {
      const progs = ch.programmes.map((p, j) => {
        const left = px(p.start);
        const width = Math.max(px(p.end) - left, 4);
        const cls = ["gprog"];
        if (p.start <= d.now && d.now < p.end) cls.push("now");
        if (p.start < t0) cls.push("cut-l");
        if (p.end > t1) cls.push("cut-r");
        const s = this.sel;
        if (s && s.row === ch && s.prog === p) cls.push("sel");
        const at = this._schedOf({ channel: ch, prog: p });
        if (at) cls.push("sched");
        const rem = this._remindOf({ channel: ch, prog: p });
        if (rem) cls.push("remind");
        const air = this._air(p);
        if (air) cls.push(air);
        if (fade && !p.match) cls.push("off");
        const tip = `${p.title}, ${clock(p.start)} - ${clock(p.end)}${air === "replay" ? " (replay)" : ""}${at ? " (tunes at start on " + at.target_name + ")" : ""}${rem ? " (reminder set)" : ""}`;
        return `<div class="${cls.join(" ")}" data-i="${i}" data-j="${j}" title="${esc(tip)}" style="left:${left.toFixed(1)}px;width:${width.toFixed(1)}px">${air === "live" ? '<b class="glive">LIVE</b>' : ""}${esc(this._title(p))}<span>${esc(clock(p.start))} - ${esc(clock(p.end))}</span></div>`;
      }).join("");
      const none = ch.programmes.length ? "" : `<div class="gnone">${ch.guide ? "No programs listed here" : "No guide info"}</div>`;
      const playing = d.playing && d.playing === ch.name ? " playing" : "";
      const num = ch.number != null ? "#" + ch.number : "";
      const logo = this.cfg.show_logos !== false && ch.logo && !this.badLogos.has(ch.logo);
      const mark = logo
        ? `<span class="glogo"><img src="${esc(ch.logo)}" alt="" loading="lazy" referrerpolicy="no-referrer" data-logo="${esc(ch.logo)}"></span><span class="gnum" hidden>${num}</span>`
        : `<span class="gnum">${num}</span>`;
      const tip = `${num ? num + " " : ""}${ch.name}${ch.group ? " (" + ch.group + ")" : ""}`;
      return `<div class="grow${playing}"><div class="gch${logo ? " haslogo" : ""}" data-i="${i}" title="${esc(tip)}">${this._star(ch.name, i)}${mark}<span class="gname">${esc(ch.name)}</span></div><div class="glane">${progs}${none}${nowLine}</div></div>`;
    }).join("");
    const empty = this.channels.length ? "" : `<div class="grow"><div class="gch"></div><div class="glane"><div class="gnone">${esc(this._emptyText())}</div></div></div>`;
    // keep where the list is scrolled (both ways) across the repaint
    const x = this.grid.scrollLeft, y = this.grid.scrollTop;
    this.grid.style.setProperty("--gchw", this.chw + "px");
    this.grid.style.setProperty("--glw", laneW.toFixed(1) + "px");
    this.grid.innerHTML = `<div class="ghead"><div class="gch">Channel</div><div class="glane">${ticks}${nowLine}</div></div>${rows}${empty}`;
    this.grid.scrollLeft = x;
    this.grid.scrollTop = y;
  }

  /** The Jump to list: quick picks (now, tonight, tomorrow), then every hour the guide
   * covers, by day. Values are window starts (the server rounds them to the half hour). */
  _jumpOptions(d) {
    const now = d.now || Date.now() / 1000;
    const first = d.first != null ? d.first : now - 3 * 3600;
    const last = d.last != null ? d.last : now + 30 * 3600 - this.hours * 3600;
    const at = (base, days, hour) => { const x = new Date(base * 1000); x.setDate(x.getDate() + days); x.setHours(hour, 0, 0, 0); return x.getTime() / 1000; };
    const quick = [["now", "Now"]];
    const picks = [[0, 20, "Tonight"], [1, 8, "Tomorrow morning"], [1, 13, "Tomorrow afternoon"], [1, 20, "Tomorrow night"]];
    for (const [days, hour, label] of picks) {
      const t = at(now, days, hour);
      if (t > now && t <= last) quick.push([String(t), `${label}, ${clock(t)}`]);
    }
    const opt = ([v, label]) => `<option value="${esc(v)}">${esc(label)}</option>`;
    let html = `<option value="">Jump to...</option><optgroup label="Quick">${quick.map(opt).join("")}</optgroup>`;
    const day = (t) => {
      const d0 = new Date(t * 1000).toDateString();
      const rel = (n) => new Date(now * 1000 + n * 86400000).toDateString();
      return d0 === rel(0) ? "Today" : d0 === rel(1) ? "Tomorrow" : d0 === rel(-1) ? "Yesterday"
        : new Date(t * 1000).toLocaleDateString([], { weekday: "long" });
    };
    const start = new Date(first * 1000);
    start.setMinutes(0, 0, 0);
    let t = start.getTime() / 1000;
    if (t < first) t += 3600;
    let group = null, items = "";
    for (; t <= last; t += 3600) {
      const g = day(t);
      if (g !== group) { if (group) html += `<optgroup label="${esc(group)}">${items}</optgroup>`; group = g; items = ""; }
      items += opt([String(t), `${g === "Today" ? "" : g + " "}${clock(t)}`]);
    }
    if (group) html += `<optgroup label="${esc(group)}">${items}</optgroup>`;
    return html;
  }

  _onGrid(ev) {
    const star = ev.target.closest(".gstar");
    if (star) {
      const row = this.channels[Number(star.dataset.i)];
      if (row) this.toggleFav(row.name);
      return;
    }
    const prog = ev.target.closest(".gprog");
    if (prog) {
      const row = this.channels[Number(prog.dataset.i)];
      this.select({ row, prog: row.programmes[Number(prog.dataset.j)] });
      return;
    }
    const ch = ev.target.closest(".grow .gch[data-i]");
    if (ch) {
      const row = this.channels[Number(ch.dataset.i)];
      const now = this.data.now;
      this.select({ row, prog: row.programmes.find((p) => p.start <= now && now < p.end) || null });
    }
  }

  _favs() { return new Set((this.data && this.data.favorites) || []); }

  _showFavs() { return this.cfg.show_favorites !== false && !!this.data && !!this.data.player; }

  /** The star by a channel: tap to add it to / remove it from the TV's favorites. */
  _star(name, i) {
    if (!this._showFavs()) return "";
    const on = this._favs().has(name);
    const tv = this.data.tvs.find((x) => x.player === this.data.player);
    const label = `${on ? "Remove " + name + " from" : "Add " + name + " to"} ${tv ? tv.name + "'s" : "the"} favorites`;
    return `<button class="gstar${on ? " on" : ""}" data-i="${i}" aria-pressed="${on}" aria-label="${esc(label)}" title="${esc(label)}">${on ? "\u2605" : "\u2606"}</button>`;
  }

  /** Add / remove a favorite (the guide's TV and playlist; a group: its lead TV). Shown at
   * once; put back if Home Assistant says no. */
  async toggleFav(name) {
    const d = this.data;
    if (!d || !d.player || !this._showFavs()) return;
    this.favBusy = this.favBusy || new Set();
    if (this.favBusy.has(name)) return;
    const on = this._favs().has(name);
    const flip = (add) => { const f = this._favs(); if (add) f.add(name); else f.delete(name); d.favorites = Array.from(f); };
    flip(!on);
    this.favBusy.add(name);
    this.paintGrid();
    this.paintDetail();
    try {
      await this.hass.callService("iptv_manager", on ? "remove_favorite" : "add_favorite", {
        entity_id: d.player, channel: name, playlist: d.playlist_id,
      });
      this.favBusy.delete(name);
      // The Favorites category: comes or goes, and its rows change
      const hadCat = d.groups.includes("\u2605 Favorites");
      if (d.group === "\u2605 Favorites" || hadCat !== (d.favorites.length > 0)) { if (!this.sel) this.load(); else this.reloadAfter = true; }
    } catch (err) {
      this.favBusy.delete(name);
      if (this.data === d) flip(on);
      this.note.textContent = (err && err.message) || "Couldn't change the favorites.";
      this.note.classList.add("error");
      if (this.sel) this.msg = [this.note.textContent, true];
    }
    this.paintGrid();
    this.paintDetail();
  }

  select(sel) {
    if (!sel && this.reloadAfter) { this.reloadAfter = false; this.sel = null; this.load(); }
    clearTimeout(this.closeTimer);
    this.sel = sel;
    this.msg = null;
    this.busy = false;
    this.paintDetail();
    this.paintGrid();
    const play = this.detail.querySelector(".gbtns .primary");
    if (sel && play && !play.disabled && play.focus) play.focus();
  }

  _target() {
    const s = this.sel;
    if (!s) return null;
    if (s.program) return { channel: s.program, prog: s.program };
    return { channel: s.row, prog: s.prog };
  }

  paintDetail() {
    const t = this._target();
    this.detail.hidden = !t;
    if (!t) { this.detail.innerHTML = ""; return; }
    const d = this.data;
    const now = Date.now() / 1000;
    const ch = t.channel;
    const tv = d.tvs.find((x) => x.player === d.player);
    const tg = this._tvGroup();
    const favOn = this._favs().has(ch.name);
    const p = t.prog;
    let when = "";
    if (p) {
      const on = p.start <= now && now < p.end;
      const left = Math.round((p.end - now) / 60);
      when = on ? `On now, ${clock(p.start)} - ${clock(p.end)} (${left} min left)` : p.end <= now ? `Was on ${dayClock(p.start, now)} - ${clock(p.end)}` : `${dayClock(p.start, now)} - ${clock(p.end)}`;
    }
    const info = p ? this._details(ch.name, p.start) : null;
    const where = `${ch.number != null ? "#" + ch.number + " " : ""}${ch.name}${ch.group ? " \u00b7 " + ch.group : ""}${ch.hidden ? " (hidden category)" : ""}`;
    const msg = this.msg ? `<div class="gmsg${this.msg[1] ? " error" : ""}">${esc(this.msg[0])}</div>` : "";
    const onNow = p && p.start <= now && now < p.end;
    const later = !!p && p.start > now;
    const at = this._schedOf(t);
    const offerAt = later && this._showAt();
    const rem = this._remindOf(t);
    const offerRem = later && this._showRemind();
    const ask = !p ? "Play this channel?" : onNow ? "Play this now?" : p.end <= now ? "Already over. Play its channel now?"
      : at ? "Set to tune at start." : offerAt ? "Not on yet. Tune to it when it starts?" : rem ? "Reminder set." : offerRem ? "Not on yet. Remind you when it starts?" : "Not on yet. Play its channel now?";
    const canPlay = tv && ch.number != null && !this.busy;
    const target = tg ? tg.name : tv ? tv.name : "the TV";
    const atLine = at ? `<div class="gwhere gatline">${esc(at.target_name || target)} changes to it at ${esc(dayClock(at.start, now))}.</div>` : "";
    const remLine = rem ? `<div class="gwhere gremline">You'll be reminded at ${esc(dayClock(rem.start - 60 * (rem.before || 0), now))}${rem.before ? ` (${rem.before} min before)` : ""}.</div>` : "";
    const laterBtns = offerAt || offerRem;
    const playBtn = `<button class="gplay${laterBtns ? "" : " primary"}" ${canPlay ? "" : "disabled"}>${laterBtns ? "Play channel now" : "Play on " + esc(target)}</button>`;
    const remBtn = !offerRem ? "" : rem
      ? `<button class="gunrem" ${this.busy ? "disabled" : ""}>Don't remind me</button>`
      : `<button class="grem${offerAt ? "" : " primary"}" ${!this.busy ? "" : "disabled"}>Remind me</button>`;
    const atBtn = !offerAt ? "" : at
      ? `<button class="gunat" ${this.busy ? "disabled" : ""}>Don't tune at start</button>`
      : `<button class="gat primary" ${tv && !this.busy ? "" : "disabled"}>Tune ${esc(target)} at start</button>`;
    this.detail.innerHTML = `
      <div class="gbox" role="dialog" aria-modal="true" aria-label="${esc(ask)}">
        <div class="gq">${esc(ask)}</div>
        <div class="gt">${esc(p ? this._title(p) : ch.name)}${p && this._air(p) ? `<span class="gair ${this._air(p)}">${this._air(p) === "live" ? "Live" : "Replay"}</span>` : ""}${info && info.new ? `<span class="gnew">New</span>` : ""}</div>
        ${info && (info.episode || info.subtitle) ? `<div class="gep">${esc([info.episode, info.subtitle].filter(Boolean).join(" \u00b7 "))}</div>` : ""}
        ${when ? `<div class="gsub">${esc(when)}</div>` : ""}
        ${info && info.category ? `<div class="gcat">${esc(info.category)}</div>` : ""}
        ${info && info.desc ? `<div class="gdesc">${esc(info.desc)}</div>` : ""}
        <div class="gwhere">${esc(where)}</div>
        ${tg ? `<div class="gwhere gtvs">${esc(this._names(tg))}</div>` : ""}
        ${atLine}
        ${remLine}
        ${msg}
        <div class="gbtns">
          ${this._showFavs() ? `<button class="gfav${favOn ? " on" : ""}" aria-pressed="${favOn}">${favOn ? "\u2605 In favorites" : "\u2606 Add to favorites"}</button>` : ""}
          <button class="gclose">Cancel</button>
          ${playBtn}
          ${remBtn}
          ${atBtn}
        </div>
      </div>`;
  }

  /** A program's details for the pop-up: known (object), none (null) or not yet asked
   * (asks Home Assistant once and repaints the pop-up when they arrive). */
  _details(name, start) {
    const d = this.data;
    if (this.cfg.show_details === false || !d || !d.playlist_id) return null;
    const key = `${d.playlist_id}|${name}|${start}`;
    if (this.details.has(key)) { const v = this.details.get(key); return v === "wait" ? null : v; }
    this.details.set(key, "wait");
    if (this.details.size > 300) this.details.delete(this.details.keys().next().value);
    const msg = { type: "iptv_manager/guide/details", playlist_id: d.playlist_id, channel: name, start };
    if (d.player) msg.player = d.player;
    this.hass.callWS(msg).then((res) => {
      this.details.set(key, (res && res.details) || null);
      const t = this._target();
      if (t && t.prog && t.channel.name === name && t.prog.start === start && this.data && this.data.playlist_id === d.playlist_id) {
        const focused = this.root.activeElement && this.detail.contains(this.root.activeElement) ? this.root.activeElement.className : "";
        this.paintDetail();
        const again = focused && this.detail.querySelector("." + focused.split(" ")[0]);
        if (again && again.focus) again.focus();  // keep the keyboard focus on the same button
      }
    }, () => { this.details.delete(key); });
    return null;
  }

  /** "Lounge TV, Projector TV and Roku TV" for a TV group. */
  _names(g) {
    const names = g.players.map((p) => { const t = this.data.tvs.find((x) => x.player === p); return t ? t.name : p; });
    return names.length > 1 ? names.slice(0, -1).join(", ") + " and " + names[names.length - 1] : names.join("");
  }

  async play() {
    const t = this._target();
    const d = this.data;
    if (!t || !d || !d.player || this.busy) return;
    const sel = this.sel;
    const tg = this._tvGroup();
    this.busy = true;
    this.msg = ["Changing channel..."];
    this.paintDetail();
    try {
      const body = { entity_id: d.player, channel: String(t.channel.number), playlist: d.playlist_id };
      if (tg) body.tv_group = tg.id;  // the lead first, then the group's other TVs
      await this.hass.callService("iptv_manager", "play_channel", body);
      this.msg = ["Done."];
      d.playing = t.channel.name;
      this.paintGrid();
      this.closeTimer = setTimeout(() => { if (this.sel === sel) this.select(null); }, GUIDE_DONE_MS);
    } catch (err) {
      this.msg = [(err && err.message) || "That didn't work.", true];
    }
    if (this.sel !== sel) return;  // closed meanwhile
    this.busy = false;
    this.paintDetail();
  }

  _showAt() { return this.cfg.show_tune_at_start !== false && !!this.data && !!this.data.player; }

  _showRemind() { return this.cfg.show_remind !== false && !!this.data && !!this.data.player; }

  _remindBefore() {
    const n = Number(this.cfg.remind_before);
    return this.cfg.remind_before === undefined || !Number.isFinite(n) ? 5 : Math.min(Math.max(Math.round(n), 0), 120);
  }

  /** A waiting entry for a program (same channel, start and playlist) of one kind. */
  _entryOf(t, kind) {
    const d = this.data;
    if (!t || !t.prog || !d || !d.scheduled || !d.scheduled.length) return null;
    return d.scheduled.find((e) => (e.kind || "tune") === kind && e.channel === t.channel.name && e.start === t.prog.start && e.playlist_id === d.playlist_id) || null;
  }

  /** "live" / "replay" for a game the guide marks (null: not marked, or the option is off). */
  _air(p) {
    if (!p || this.cfg.show_live === false) return null;
    return p.air === "live" || p.air === "replay" ? p.air : null;
  }

  /** The title to show: with the LIVE badge, the provider's small superscript tag goes. */
  _title(p) {
    return this._air(p) === "live" ? p.title.replace(/\s*\u1D38\u1DA6\u1D5B\u1D49\s*/g, " ").trim() : p.title;
  }

  /** The waiting tune at start for a program, any target. */
  _schedOf(t) { return this._showAt() ? this._entryOf(t, "tune") : null; }

  /** Your reminder for a program. */
  _remindOf(t) { return this._showRemind() ? this._entryOf(t, "remind") : null; }

  /** The list of waiting tunes at start for this TV (and its groups), with Cancel. */
  paintSched() {
    const d = this.data;
    const now = Date.now() / 1000;
    const shown = (e) => ((e.kind || "tune") === "remind" ? this._showRemind() : this._showAt());
    const list = (d.scheduled || []).filter((e) => e.start > now - 60 && shown(e));
    this.schedBox.hidden = !list.length;
    if (!list.length) { this.schedBox.innerHTML = ""; return; }
    this.schedBox.innerHTML = `<div class="gsh">Coming up (${list.length})</div>` + list.map((e) => {
      const remind = e.kind === "remind";
      const kind = remind ? "\uD83D\uDD14 Reminder" : "\u23F0 Tunes " + e.target_name;
      const what = `${e.title} \u00b7 ${e.channel}`;
      return `<div class="gsi"><span class="gwhen">${esc(dayClock(e.start, now))}</span><span class="gwhat" title="${esc(what)}">${esc(what)}</span><span class="gkind">${esc(kind)}</span><button class="gsx" data-id="${esc(e.id)}" data-kind="${remind ? "remind" : "tune"}" aria-label="${esc((remind ? "Cancel reminder: " : "Cancel tune at start: ") + e.title)}">Cancel</button></div>`;
    }).join("");
  }

  /** Tune at start (the TV or TV group changes to the channel when the program begins) or
   * Remind me (a notification remind_before minutes ahead, with a Play button). */
  async schedule(kind = "tune") {
    const t = this._target();
    const d = this.data;
    if (!t || !t.prog || !d || !d.player || this.busy) return;
    const sel = this.sel;
    const tg = this._tvGroup();
    this.busy = true;
    this.msg = ["Setting it..."];
    this.paintDetail();
    try {
      const msg = {
        type: "iptv_manager/schedule/add", player: d.player, playlist_id: d.playlist_id,
        channel: t.channel.name, title: t.prog.title, start: t.prog.start, end: t.prog.end,
      };
      if (tg) msg.tv_group = tg.id;
      if (kind === "remind") { msg.kind = "remind"; msg.before = this._remindBefore(); }
      const res = await this.hass.callWS(msg);
      if (this.data === d) d.scheduled = res.scheduled;
      if (kind === "remind") {
        const at = clock(Math.max(t.prog.start - 60 * msg.before, Date.now() / 1000));
        this.msg = [res.notify === "phone"
          ? `Done. You'll get a notification on your phone at ${at}, with a Play button.`
          : `Done. You'll get a notification in Home Assistant at ${at} (no phone with the Home Assistant app is linked to your user).`];
      } else {
        this.msg = [`Done. ${tg ? tg.name : (d.tvs.find((x) => x.player === d.player) || {}).name || "The TV"} changes to it at ${clock(t.prog.start)}.`];
      }
      this.paintGrid();
      this.paintSched();
      this.closeTimer = setTimeout(() => { if (this.sel === sel) this.select(null); }, GUIDE_DONE_MS * (kind === "remind" ? 3 : 2));
    } catch (err) {
      this.msg = [(err && err.message) || "Couldn't set it.", true];
    }
    if (this.sel !== sel) return;
    this.busy = false;
    this.paintDetail();
  }

  async unschedule(id, kind = "tune") {
    const d = this.data;
    if (!d || !id) return;
    try {
      const res = await this.hass.callWS({ type: "iptv_manager/schedule/remove", schedule_id: id, player: d.player });
      if (this.data === d) d.scheduled = res.scheduled;
      if (this.sel) this.msg = [kind === "remind" ? "No reminder now." : "It won't tune at start."];
    } catch (err) {
      const text = (err && err.message) || "Couldn't cancel it.";
      if (this.sel) this.msg = [text, true];
      else { this.note.textContent = text; this.note.classList.add("error"); }
    }
    this.paintGrid();
    this.paintSched();
    this.paintDetail();
  }

  /** Where Find a program looks: category, TV and playlist. */
  _where() { return [this.group, this.player, this.playlistId, [...this.filters].sort()].join("|"); }

  async find(query) {
    const q = query.trim();
    if (!q) { this.found = []; this.results.hidden = true; this.results.innerHTML = ""; return; }
    const seq = ++this.findSeq;
    this.findWhere = this._where();
    const msg = { type: "iptv_manager/guide/search", query: q, limit: 30 };
    if (this.group) msg.group = this.group;  // the category shown (All channels = every one)
    if (this.player) msg.player = this.player;
    if (this.playlistId) msg.playlist_id = this.playlistId;
    if (this.filters.size) msg.filters = [...this.filters];
    let res;
    try { res = await this.hass.callWS(msg); } catch (err) {
      this.results.hidden = false;
      this.results.textContent = (err && err.message) || "Search failed.";
      return;
    }
    if (seq !== this.findSeq) return;
    this.found = res.programs || [];
    this.results.hidden = false;
    if (!res.full_guide) { this.results.textContent = "Program search needs the playlist's full guide (turn it on under the playlist's Settings)."; return; }
    const where = res.group && res.group !== "All channels" ? `in ${res.group}` : "in the visible categories";
    const hint = res.group && res.group !== "All channels" ? " Pick All channels to search them all." : "";
    if (!this.found.length) { this.results.textContent = `No program ${where} matches "${q}" on now or in the next 26 hours (24/7 channels left out).${this.filters.size ? " The filters above apply here too." : ""}${hint}`; return; }
    const now = Date.now() / 1000;
    this.results.innerHTML = this.found.map((p, i) => {
      const on = p.start <= now && now < p.end;
      return `<div class="gres" data-i="${i}"><div class="gwhen">${on ? `<span class="gon">On now</span> until ${esc(clock(p.end))}` : esc(dayClock(p.start, now))}</div><div>${this._air(p) === "live" ? '<b class="glive">LIVE</b>' : ""}<span class="gt">${esc(this._title(p))}</span>${this._air(p) === "replay" ? ' <span class="greplay">(replay)</span>' : ""} <span class="gnum">\u00b7 ${p.number != null ? "#" + p.number + " " : ""}${esc(p.name)}</span></div></div>`;
    }).join("");
  }
}

// ------------------------------------------------------------------ elements
/** <iptv-guide-view>: the guide itself (the IPTV Manager page's Guide tab and the card). */
class IPTVGuideView extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._cfg = {};
    this._view = null;
    this._active = false;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._view) this._build();
  }

  get hass() { return this._hass; }

  /** Card options (entity, tvs, category, filter, hours, show_search, show_pickers, intro, height). */
  setConfig(cfg) {
    this._cfg = { ...(cfg || {}) };
    if (this._view) { this._view.hide(); this._view = null; this._build(); }
  }

  _build() {
    if (!this._hass) return;
    const cfg = this._cfg;
    this.shadowRoot.innerHTML = `<style>${GUIDE_STYLE}</style>${GUIDE_HTML}`;
    const r = this.shadowRoot;
    const wrap = r.querySelector(".gwrap");
    wrap.classList.toggle("framed", !cfg.card);
    r.querySelector(".intro").hidden = !cfg.intro;
    r.querySelector(".gfind").hidden = cfg.show_search === false;
    r.querySelector(".gchq").hidden = cfg.show_channel_search === false;
    r.querySelector(".gfilters").hidden = cfg.show_filters === false;
    r.querySelector(".gjump").hidden = cfg.show_jump === false;
    if (cfg.show_pickers === false) r.querySelectorAll(".gtvw, .ggw").forEach((el) => { el.hidden = true; el.dataset.off = "1"; });
    if (cfg.height) {
      const grid = r.querySelector(".ggrid");
      grid.style.maxHeight = String(cfg.height);
      grid.classList.add("scrolls");
    }
    this._view = new GuideView(this, r, cfg);
    if (cfg.show_pickers === false) {
      const paint = this._view.paintTools.bind(this._view);
      this._view.paintTools = () => { paint(); r.querySelectorAll("[data-off]").forEach((el) => { el.hidden = true; }); };
    }
    if (this._active) this._view.show();
  }

  show() { this._active = true; if (this._view) this._view.show(); }

  hide() { this._active = false; if (this._view) this._view.hide(); }

  get view() { return this._view; }

  get ticker() { return this._view ? this._view.ticker : null; }
}

/** custom:iptv-guide-card: the guide on a dashboard. */
class IPTVGuideCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
  }

  setConfig(config) {
    if (!config || typeof config !== "object") throw new Error("Invalid configuration");
    if (config.tvs !== undefined && !Array.isArray(config.tvs)) throw new Error("tvs must be a list of media players");
    if (config.tv_group !== undefined && typeof config.tv_group !== "string") throw new Error("tv_group must be a TV group's name");
    if (config.filter !== undefined && guideFilters(config.filter).length !== [].concat(config.filter).length) throw new Error("filter must be now, live or sports (or a list of them)");
    if (config.hours !== undefined && !(Number(config.hours) >= 1 && Number(config.hours) <= 6)) throw new Error("hours must be 1 to 6");
    if (config.remind_before !== undefined && !(Number(config.remind_before) >= 0 && Number(config.remind_before) <= 120)) throw new Error("remind_before must be 0 to 120 minutes");
    this._config = config;
    const title = config.title ? `<div class="title">${esc(config.title)}</div>` : "";
    this.shadowRoot.innerHTML = `<style>
      ha-card { overflow: hidden; }
      .title { padding: 12px 16px 0; font-size: 20px; font-weight: 400; }
    </style><ha-card>${title}<iptv-guide-view></iptv-guide-view></ha-card>`;
    this._guide = this.shadowRoot.querySelector("iptv-guide-view");
    this._guide.setConfig({ ...config, card: true, intro: false });
    if (this._hass) this._guide.hass = this._hass;
    if (this.isConnected) this._guide.show();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._guide) this._guide.hass = hass;
  }

  connectedCallback() { if (this._guide) this._guide.show(); }

  disconnectedCallback() { if (this._guide) this._guide.hide(); }

  getCardSize() { return 9; }

  getGridOptions() { return { columns: 12, min_columns: 6, rows: "auto" }; }

  static getConfigElement() { return document.createElement("iptv-guide-card-editor"); }

  static getStubConfig(hass) {
    const tv = Object.values((hass && hass.states) || {}).find(
      (s) => s.attributes && s.attributes.media_player && Array.isArray(s.attributes.playlists),
    );
    return tv ? { entity: tv.attributes.media_player } : {};
  }
}

/** Options that are on (or set) unless the YAML says otherwise: the editor shows them
 * filled in and leaves them out of the YAML while they keep their default. */
const GUIDE_DEFAULTS = {
  hours: 3, show_pickers: true, show_search: true, show_channel_search: true, show_filters: true, show_jump: true,
  show_logos: true, show_favorites: true, show_tune_at_start: true, show_remind: true, remind_before: 5, show_details: true,
  show_live: true,
};
const GUIDE_SWITCHES = [
  ["show_pickers", "TV and category pickers"],
  ["show_channel_search", "Find a channel box"],
  ["show_search", "Find a program box"],
  ["show_filters", "Filter buttons: On now, Live, Sports"],
  ["show_jump", "Jump to a day or time"],
  ["show_logos", "Channel logos (off: channel numbers)"],
  ["show_favorites", "Favorite stars"],
  ["show_tune_at_start", "Tune at start (programs not on yet) and the waiting list"],
  ["show_remind", "Remind me (a notification before a program starts)"],
  ["show_details", "Program details in the pop-up (description, episode)"],
  ["show_live", "LIVE badges on live games, replays dimmed"],
];

/** The guide card's editor in the dashboard: Home Assistant's own form, with the TV's
 * categories and the TV groups as choices (asked from the guide). */
class IPTVGuideCardEditor extends HTMLElement {
  constructor() {
    super();
    this._config = {};
    this._lists = { groups: [], tvGroups: [] };
    this._listsFor = null;
  }

  setConfig(config) {
    this._config = { ...(config || {}) };
    this._loadLists();
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._loadLists();
    this._render();
  }

  get hass() { return this._hass; }

  /** Categories of the card's TV and the TV groups, once per TV. */
  _loadLists() {
    if (!this._hass || !this._hass.callWS) return;
    const player = this._config.entity || (Array.isArray(this._config.tvs) && this._config.tvs[0]) || "";
    if (player === this._listsFor) return;
    this._listsFor = player;
    const msg = { type: "iptv_manager/guide", hours: 1, limit: 1 };
    if (player) msg.player = player;
    this._hass.callWS(msg).then((res) => {
      if (this._listsFor !== player) return;
      this._lists = {
        groups: (res.groups || []).filter((g) => typeof g === "string"),
        tvGroups: (res.tv_groups || []).map((g) => g.name),
      };
      this._render();
    }, () => {});
  }

  _schema() {
    const pick = (values) => values.map((v) => ({ value: v, label: v }));
    return [
      { name: "entity", selector: { entity: { domain: "media_player" } } },
      { name: "tvs", selector: { entity: { domain: "media_player", multiple: true } } },
      { name: "tv_group", selector: { select: { mode: "dropdown", custom_value: true, options: pick(this._lists.tvGroups) } } },
      { name: "category", selector: { select: { mode: "dropdown", custom_value: true, options: pick(this._lists.groups) } } },
      { name: "filter", selector: { select: { mode: "list", multiple: true, options: [
        { value: "now", label: "On now" }, { value: "live", label: "Live" }, { value: "sports", label: "Sports" }] } } },
      { name: "hours", selector: { number: { min: 1, max: 6, step: 1, mode: "slider" } } },
      { name: "title", selector: { text: {} } },
      { name: "height", selector: { text: {} } },
      { name: "remind_before", selector: { number: { min: 0, max: 120, step: 5, mode: "box", unit_of_measurement: "min" } } },
      {
        type: "expandable", name: "shown", flatten: true, title: "What the card shows",
        schema: GUIDE_SWITCHES.map(([name]) => ({ name, selector: { boolean: {} } })),
      },
    ];
  }

  _render() {
    if (!this._hass) return;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.addEventListener("value-changed", (ev) => this._changed(ev));
      this._form.computeLabel = (s) => ({
        entity: "TV (where Play tunes; default: the first TV)",
        tvs: "TVs offered in the TV picker (empty: all)",
        tv_group: "Start on this TV group (Play tunes all its TVs)",
        category: "Start on this category (empty: the TV's own)",
        filter: "Start with these filters on",
        hours: "Hours on screen",
        title: "Title",
        height: "Height (e.g. 520px: the list scrolls inside the card)",
        remind_before: "Remind me this many minutes before the start",
        ...Object.fromEntries(GUIDE_SWITCHES),
      })[s.name];
      this._form.computeHelper = (s) =>
        s.name === "tvs" ? "With one TV and no TV group, the TV picker is hidden." :
        s.name === "category" ? "Also \u2605 Favorites or All channels." : undefined;
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.schema = this._schema();
    this._form.data = { ...GUIDE_DEFAULTS, ...this._config, filter: guideFilters(this._config.filter) };
  }

  /** The form's values -> the card's YAML: defaults and blanks left out. */
  _changed(ev) {
    ev.stopPropagation();
    const value = (ev.detail && ev.detail.value) || {};
    const config = { ...this._config, ...value };
    for (const key of Object.keys(config)) {
      const v = config[key];
      const blank = v === undefined || v === null || v === "" || (Array.isArray(v) && !v.length);
      if (blank || (key in GUIDE_DEFAULTS && v === GUIDE_DEFAULTS[key])) delete config[key];
    }
    if (config.hours !== undefined) config.hours = Math.min(Math.max(Math.round(Number(config.hours)) || 3, 1), 6);
    if (config.hours === GUIDE_DEFAULTS.hours) delete config.hours;
    this._config = config;
    this._loadLists();  // the TV changed: its categories
    this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
  }
}

if (!customElements.get("iptv-guide-card-editor")) customElements.define("iptv-guide-card-editor", IPTVGuideCardEditor);
if (!customElements.get("iptv-guide-view")) customElements.define("iptv-guide-view", IPTVGuideView);
if (!customElements.get("iptv-guide-card")) {
  customElements.define("iptv-guide-card", IPTVGuideCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "iptv-guide-card",
    name: "IPTV guide",
    description: "What's on per category from IPTV Manager's program guide; tap a program to play it on a TV.",
    preview: false,
  });
}
