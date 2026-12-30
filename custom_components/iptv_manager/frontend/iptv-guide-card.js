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
 *   height: 520px                         # scroll the channel list inside the card
 *   show_logos: true                      # channel logos (false: channel numbers)
 *   show_favorites: true                  # a star by each channel and in the Play pop-up to
 *                                         # add/remove it from the TV's favorites
 *   title: Guide
 * Plain JS, no build step; keep it ASCII.
 */
const GUIDE_VERSION = "0.7.2";
const GUIDE_PAGE = 50;
const GUIDE_TICK_MS = 60000;       // move the "now" line
const GUIDE_RELOAD_MS = 300000;    // reload the window while it shows "now"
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
.ggrid.scrolls { overflow-y: auto; }
.ggrid.scrolls .ghead { position: sticky; top: 0; z-index: 2; }
.gtools label { display: inline-flex; align-items: center; gap: 6px; }
.gtools .gfind { flex: 1 1 180px; }
.gtools .gchq { flex: 0 1 220px; min-width: 150px; }
.gnote { font-size: 13px; color: var(--secondary-text-color); margin: 6px 0; }
.gnote.error { color: var(--error-color, #db4437); }
.ggrid { border: 1px solid var(--divider-color); border-radius: 8px; overflow: hidden; }
.grow, .ghead { display: grid; grid-template-columns: 210px 1fr; border-top: 1px solid var(--divider-color); min-height: 46px; }
.ghead { border-top: none; min-height: 28px; background: var(--secondary-background-color, rgba(127,127,127,.08)); font-size: 12px; font-weight: 500; }
.grow.playing .gch { box-shadow: inset 4px 0 0 var(--primary-color); }
.gch { padding: 6px 8px; font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; cursor: pointer; border-right: 1px solid var(--divider-color); display: flex; align-items: center; gap: 6px; }
.ghead .gch { cursor: default; }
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
.gprog.cut-l { border-top-left-radius: 0; border-bottom-left-radius: 0; }
.gprog.cut-r { border-top-right-radius: 0; border-bottom-right-radius: 0; }
.gnone { position: absolute; left: 8px; top: 14px; font-size: 12px; color: var(--secondary-text-color); }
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
.gbox .gmsg.error { color: var(--error-color, #db4437); }
.gres { display: flex; gap: 8px; padding: 6px 2px; border-top: 1px solid var(--divider-color); cursor: pointer; }
.gres:first-of-type { border-top: none; }
.gres:hover .gt { text-decoration: underline; }
.gres .gwhen { color: var(--secondary-text-color); white-space: nowrap; min-width: 150px; font-size: 13px; }
.gres .gon { color: var(--primary-color); font-weight: 500; }
.gmore { text-align: center; margin: 10px 0; }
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
    <input type="search" class="gchq" placeholder="Find a channel (name or number)" aria-label="Find a channel">
    <button class="gprev" title="Earlier">&lsaquo; Earlier</button>
    <button class="gnow" title="Back to now">Now</button>
    <button class="gnext" title="Later">Later &rsaquo;</button>
    <input type="search" class="gfind" placeholder="Find a program (on now or in the next 26 hours)" aria-label="Find a program">
  </div>
  <div class="gresults" hidden></div>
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
    const $ = (q) => root.querySelector(q);
    this.grid = $(".ggrid");
    this.note = $(".gnote");
    this.detail = $(".gdetail");
    this.results = $(".gresults");
    $(".gtv").addEventListener("change", (ev) => this.pickTv(ev.target.value));
    $(".gpl").addEventListener("change", (ev) => { this.playlistId = ev.target.value; this.group = null; this.load(); });
    $(".ggroup").addEventListener("change", (ev) => { this.group = ev.target.value; this.load(); });
    $(".gchq").addEventListener("input", (ev) => {
      clearTimeout(this.chTimer);
      const q = ev.target.value.trim();
      this.chTimer = setTimeout(() => { if (q !== this.query) { this.query = q; this.load(); } }, 350);
    });
    $(".gprev").addEventListener("click", () => this.shift(-1));
    $(".gnext").addEventListener("click", () => this.shift(1));
    $(".gnow").addEventListener("click", () => { this.start = null; this.load(); });
    $(".gmore button").addEventListener("click", () => this.load(true));
    $(".gfind").addEventListener("input", (ev) => {
      clearTimeout(this.findTimer);
      const q = ev.target.value;
      this.findTimer = setTimeout(() => this.find(q), 350);
    });
    this.grid.addEventListener("click", (ev) => this._onGrid(ev));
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
    if (!this.data || (this.start === null && Date.now() - this.loadedAt > GUIDE_RELOAD_MS)) this.load();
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
    if (this.start === null && Date.now() - this.loadedAt > GUIDE_RELOAD_MS) { this.load(); return; }
    this.data.now = Date.now() / 1000;
    this.paintGrid();
  }

  shift(dir) {
    const base = this.data ? this.data.start : Date.now() / 1000;
    this.start = base + dir * this.hours * 3600;
    this.load();
  }

  async load(more = false) {
    const seq = ++this.seq;
    const msg = { type: "iptv_manager/guide", hours: this.hours, limit: GUIDE_PAGE, offset: more ? this.channels.length : 0 };
    if (this.player) msg.player = this.player;
    if (this.playlistId) msg.playlist_id = this.playlistId;
    if (this.group) msg.group = this.group;
    if (this.query) msg.query = this.query;
    if (more && this.data) msg.start = this.data.start;
    else if (this.start !== null) msg.start = this.start;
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
    this.paintTools();
    this.paintGrid();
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
    $(".gnow").disabled = this.start === null;
    $(".gprev").disabled = d.earlier === false;
    $(".gnext").disabled = d.later === false;
    const notes = [];
    if (!d.tvs.length) notes.push("Add a TV first.");
    else if (!d.loaded) notes.push("The playlist is still loading.");
    else if (!d.has_epg) notes.push("This playlist has no program guide (add a guide link under its Settings).");
    else if (!d.full_guide) notes.push("Showing the provider's short guide (now and next) for up to 30 channels. Turn on the full guide in the playlist's Settings for the whole timeline.");
    const shown = this.channels.length;
    const what = d.query ? `${d.group}: ${d.total} channel${d.total === 1 ? "" : "s"} matching "${d.query}"` : `${d.group}: ${d.total} channel${d.total === 1 ? "" : "s"}`;
    if (d.total) notes.push(`${what}${shown < d.total ? `, showing ${shown}` : ""}. ${dayClock(d.start, d.now)} to ${clock(d.end)}.`);
    this.note.textContent = notes.join(" ");
    $(".gmore").hidden = !(d.full_guide && shown < d.total);
  }

  paintGrid() {
    const d = this.data;
    if (!d) return;
    const span = d.end - d.start;
    const pct = (t) => ((Math.min(Math.max(t, d.start), d.end) - d.start) / span) * 100;
    let ticks = "";
    for (let t = d.start - (d.start % 1800) + (d.start % 1800 ? 1800 : 0); t < d.end; t += 1800) {
      ticks += `<div class="gtick" style="left:${pct(t).toFixed(3)}%">${esc(clock(t))}</div>`;
    }
    const nowIn = d.now >= d.start && d.now < d.end;
    const nowLine = nowIn ? `<div class="gnowline" style="left:${pct(d.now).toFixed(3)}%"></div>` : "";
    const rows = this.channels.map((ch, i) => {
      const progs = ch.programmes.map((p, j) => {
        const left = pct(p.start);
        const width = Math.max(pct(p.end) - left, 0.5);
        const cls = ["gprog"];
        if (p.start <= d.now && d.now < p.end) cls.push("now");
        if (p.start < d.start) cls.push("cut-l");
        if (p.end > d.end) cls.push("cut-r");
        const s = this.sel;
        if (s && s.row === ch && s.prog === p) cls.push("sel");
        const tip = `${p.title}, ${clock(p.start)} - ${clock(p.end)}`;
        return `<div class="${cls.join(" ")}" data-i="${i}" data-j="${j}" title="${esc(tip)}" style="left:${left.toFixed(3)}%;width:${width.toFixed(3)}%">${esc(p.title)}<span>${esc(clock(p.start))} - ${esc(clock(p.end))}</span></div>`;
      }).join("");
      const none = ch.programmes.length ? "" : `<div class="gnone">${ch.guide ? "Nothing in this time" : "No guide info"}</div>`;
      const playing = d.playing && d.playing === ch.name ? " playing" : "";
      const num = ch.number != null ? "#" + ch.number : "";
      const logo = this.cfg.show_logos !== false && ch.logo && !this.badLogos.has(ch.logo);
      const mark = logo
        ? `<span class="glogo"><img src="${esc(ch.logo)}" alt="" loading="lazy" referrerpolicy="no-referrer" data-logo="${esc(ch.logo)}"></span><span class="gnum" hidden>${num}</span>`
        : `<span class="gnum">${num}</span>`;
      const tip = `${num ? num + " " : ""}${ch.name}${ch.group ? " (" + ch.group + ")" : ""}`;
      return `<div class="grow${playing}"><div class="gch${logo ? " haslogo" : ""}" data-i="${i}" title="${esc(tip)}">${this._star(ch.name, i)}${mark}<span class="gname">${esc(ch.name)}</span></div><div class="glane">${progs}${none}${nowLine}</div></div>`;
    }).join("");
    const empty = this.channels.length ? "" : `<div class="grow"><div class="gch"></div><div class="glane"><div class="gnone">${esc(this.data && this.data.query ? `No channel in ${this.data.group} matches "${this.data.query}".${this.data.group !== "All channels" ? " Pick All channels to search them all." : ""}` : "No channels here.")}</div></div></div>`;
    this.grid.innerHTML = `<div class="ghead"><div class="gch">Channel</div><div class="glane">${ticks}${nowLine}</div></div>${rows}${empty}`;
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
    const play = this.detail.querySelector(".gplay");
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
    const where = `${ch.number != null ? "#" + ch.number + " " : ""}${ch.name}${ch.group ? " \u00b7 " + ch.group : ""}${ch.hidden ? " (hidden category)" : ""}`;
    const msg = this.msg ? `<div class="gmsg${this.msg[1] ? " error" : ""}">${esc(this.msg[0])}</div>` : "";
    const onNow = p && p.start <= now && now < p.end;
    const ask = !p ? "Play this channel?" : onNow ? "Play this now?" : p.end <= now ? "Already over. Play its channel now?" : "Not on yet. Play its channel now?";
    const canPlay = tv && ch.number != null && !this.busy;
    this.detail.innerHTML = `
      <div class="gbox" role="dialog" aria-modal="true" aria-label="${esc(ask)}">
        <div class="gq">${esc(ask)}</div>
        <div class="gt">${esc(p ? p.title : ch.name)}</div>
        ${when ? `<div class="gsub">${esc(when)}</div>` : ""}
        <div class="gwhere">${esc(where)}</div>
        ${tg ? `<div class="gwhere gtvs">${esc(this._names(tg))}</div>` : ""}
        ${msg}
        <div class="gbtns">
          ${this._showFavs() ? `<button class="gfav${favOn ? " on" : ""}" aria-pressed="${favOn}">${favOn ? "\u2605 In favorites" : "\u2606 Add to favorites"}</button>` : ""}
          <button class="gclose">Cancel</button>
          <button class="gplay primary" ${canPlay ? "" : "disabled"}>Play on ${esc(tg ? tg.name : tv ? tv.name : "the TV")}</button>
        </div>
      </div>`;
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

  /** Where Find a program looks: category, TV and playlist. */
  _where() { return [this.group, this.player, this.playlistId].join("|"); }

  async find(query) {
    const q = query.trim();
    if (!q) { this.found = []; this.results.hidden = true; this.results.innerHTML = ""; return; }
    const seq = ++this.findSeq;
    this.findWhere = this._where();
    const msg = { type: "iptv_manager/guide/search", query: q, limit: 30 };
    if (this.group) msg.group = this.group;  // the category shown (All channels = every one)
    if (this.player) msg.player = this.player;
    if (this.playlistId) msg.playlist_id = this.playlistId;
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
    if (!this.found.length) { this.results.textContent = `No program ${where} matches "${q}" on now or in the next 26 hours (24/7 channels left out).${hint}`; return; }
    const now = Date.now() / 1000;
    this.results.innerHTML = this.found.map((p, i) => {
      const on = p.start <= now && now < p.end;
      return `<div class="gres" data-i="${i}"><div class="gwhen">${on ? `<span class="gon">On now</span> until ${esc(clock(p.end))}` : esc(dayClock(p.start, now))}</div><div><span class="gt">${esc(p.title)}</span> <span class="gnum">\u00b7 ${p.number != null ? "#" + p.number + " " : ""}${esc(p.name)}</span></div></div>`;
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

  /** Card options (entity, tvs, category, hours, show_search, show_pickers, intro, height). */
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
    if (config.hours !== undefined && !(Number(config.hours) >= 1 && Number(config.hours) <= 6)) throw new Error("hours must be 1 to 6");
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

  static getStubConfig(hass) {
    const tv = Object.values((hass && hass.states) || {}).find(
      (s) => s.attributes && s.attributes.media_player && Array.isArray(s.attributes.playlists),
    );
    return tv ? { entity: tv.attributes.media_player } : {};
  }
}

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
