/*
 * IPTV Manager sidebar page. Tabs: Categories (sort, show and hide a playlist's
 * categories), Favorites (each TV's favorites per playlist: order, add, remove, copy) and
 * TVs (each TV's status and quick actions).
 *
 * Plain JS, no build step, ASCII only. Talks to the integration over WebSocket:
 *   iptv_manager/categories       -> every category, in the page's order
 *   iptv_manager/categories/save  -> ticked categories + sort numbers (reloads IPTV Manager)
 *   iptv_manager/favorites        -> TVs, their playlists, a TV's favorites in order
 *   iptv_manager/favorites/search -> channels to add (number or name)
 *   iptv_manager/favorites/save   -> a TV's favorites for a playlist (no reload)
 *   iptv_manager/tvs              -> every TV's status (TVs tab); its quick actions call the
 *                                    integration's own actions (play_channel, last_channel ...)
 * The order is for display (dropdowns, remote card, media browser, search). Tuning keeps
 * counting categories in the provider's order, so no app tunes differently.
 */
const PANEL_VERSION = "0.7.2";
const STEP = 10;
const RELOAD_TRIES = 30;
const PENDING = "Unsaved changes: Save to apply them and re-sort the list.";
const TAB_KEY = "iptv_manager_panel_tab";
const TABS = ["cats", "favs", "tvs", "guide", "sched"];
const TV_POLL_MS = 10000;
const SCHED_POLL_MS = 30000;
const GUIDE_URL = "/iptv_manager/iptv-guide-card.js";  // <iptv-guide-view> (the Guide tab)

function esc(text) {
  return String(text).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

/** Sort numbers for one section after a row was dropped at place `p` (sorts: the section's
 *  numbers in list order, null = blank). Changes as few numbers as it can, following the
 *  numbers already there (1, 2, 3 or 10, 20, 30):
 *  - between two numbered rows: the number above + 1; rows below that would then be out of
 *    order move up by one, only until there's room again (2|3 -> 3, then 3->4, 4->5 ...);
 *  - after the last numbered row: the number above + the step between the two numbers above
 *    it (at most 10; 10 when there's only one and it ends in 0, else 1);
 *  - among blank rows further down: the blanks in between are numbered too, same step, so the
 *    row stays where it was dropped;
 *  - at the top: one less than the number below (not below 0); no numbers yet: 10. */
function numberDrop(sorts, p) {
  const s = sorts.slice();
  s[p] = null;
  let k = -1;
  for (let i = p - 1; i >= 0; i--) if (s[i] !== null) { k = i; break; }
  let k2 = -1;
  for (let i = k - 1; i >= 0; i--) if (s[i] !== null) { k2 = i; break; }
  let step = STEP;
  if (k >= 0 && k2 >= 0 && s[k] > s[k2]) step = Math.min(s[k] - s[k2], STEP);
  else if (k >= 0) step = s[k] > 0 && s[k] % STEP === 0 ? STEP : 1;
  const below = p + 1 < s.length ? s[p + 1] : null;
  if (k < 0) {
    if (p === 0) {
      s[0] = below !== null ? Math.max(0, below - 1) : STEP;
    } else {
      for (let i = 0; i <= p; i++) s[i] = (i + 1) * STEP;
    }
  } else {
    let prev = s[k];
    for (let i = k + 1; i < p; i++) { prev += step; s[i] = prev; }
    s[p] = below !== null ? prev + 1 : prev + step;
  }
  for (let i = p + 1; i < s.length && s[i] !== null && s[i] <= s[i - 1]; i++) s[i] = s[i - 1] + 1;
  return s.map((n) => (n === null ? null : Math.min(n, 99999)));
}

function byName(a, b) {
  return a.name.localeCompare(b.name, undefined, { sensitivity: "base", numeric: true }) || a.index - b.index;
}

function byOrder(a, b) {
  // Visible categories first, hidden ones last (as saved: the list re-sorts only when
  // loaded or saved). Visible: the same rule as models.ordered_groups (numbered first by
  // number, then the blanks in playlist order: what the dropdowns show). Hidden (shown
  // nowhere else): numbered first by number, then the blanks A to Z.
  if (a.section !== b.section) return a.section ? -1 : 1;
  const an = a.sort === null, bn = b.sort === null;
  if (an !== bn) return an ? 1 : -1;
  if (!an && a.sort !== b.sort) return a.sort - b.sort;
  if (!a.section && an) return byName(a, b);
  return a.index - b.index;
}

const STYLE = `
:host { display: block; height: 100%; background: var(--primary-background-color);
  color: var(--primary-text-color); font-family: var(--ha-font-family-body, Roboto, sans-serif); }
.page { display: flex; flex-direction: column; height: 100%; }
header { display: flex; align-items: center; gap: 8px; height: var(--header-height, 56px);
  padding: 0 12px; box-sizing: border-box; flex: none;
  background: var(--app-header-background-color, var(--primary-color));
  color: var(--app-header-text-color, #fff); border-bottom: var(--app-header-border-bottom, none); }
header .title { font-size: 20px; flex: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pick { display: flex; align-items: center; gap: 6px; font-size: 14px; font-weight: 500; flex: none; }
.pick[hidden] { display: none; }
.pick select { font: inherit; font-weight: 400; font-size: 14px; padding: 6px 8px; border-radius: 6px; max-width: 60vw;
  border: 1px solid var(--divider-color, #ccc); background: var(--card-background-color, #fff); color: var(--primary-text-color); }
.scroll { flex: 1; overflow: auto; }
.wrap { max-width: 980px; margin: 0 auto; padding: 16px; box-sizing: border-box; }
.card { background: var(--card-background-color, #fff); border-radius: var(--ha-card-border-radius, 12px);
  border: 1px solid var(--divider-color, #e0e0e0); }
.intro { padding: 12px 16px; color: var(--secondary-text-color); font-size: 14px; line-height: 1.45; }
.tools { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding: 12px 16px;
  border-top: 1px solid var(--divider-color, #e0e0e0); }
.tools input[type=search] { flex: 1 1 220px; min-width: 160px; }
input, select.filter { font: inherit; font-size: 14px; padding: 6px 8px; border-radius: 6px;
  border: 1px solid var(--divider-color, #ccc); background: var(--card-background-color, #fff);
  color: var(--primary-text-color); box-sizing: border-box; }
button { font: inherit; font-size: 14px; padding: 6px 12px; border-radius: 18px; cursor: pointer;
  border: 1px solid var(--divider-color, #ccc); background: transparent; color: var(--primary-text-color); }
button.primary { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: transparent; }
button:disabled { opacity: .45; cursor: default; }
.sticky { position: sticky; top: 0; z-index: 3; background: var(--card-background-color, #fff); }
.actions { display: flex; align-items: center; gap: 8px; padding: 8px 16px;
  border-top: 1px solid var(--divider-color, #e0e0e0); }
.summary { flex: 1; font-size: 13px; color: var(--secondary-text-color); }
.head, .row { display: grid; grid-template-columns: 40px 56px 88px 1fr 84px; align-items: center; }
.head { font-size: 12px; font-weight: 500; text-transform: uppercase; letter-spacing: .04em;
  color: var(--secondary-text-color); padding: 6px 0; border-top: 1px solid var(--divider-color, #e0e0e0); }
.head > div, .row > div { padding: 0 6px; }
.row { min-height: 44px; border-top: 1px solid var(--divider-color, #eee); background: var(--card-background-color, #fff); }
.row:nth-child(even) { background: var(--secondary-background-color, #f6f7fb); }
.row.hidden .name, .row.hidden .count { opacity: .5; }
.row.dragging { opacity: .35; }
.row.changed { box-shadow: inset 4px 0 0 var(--primary-color); }
.row.flash { animation: flash 1.2s; }
@keyframes flash { from { background: rgba(3,169,244,.25); } }
.drop-line { height: 3px; background: var(--primary-color); margin: -2px 0 -1px; position: relative; z-index: 2; }
.handle { display: flex; justify-content: center; cursor: grab; touch-action: none; color: var(--secondary-text-color);
  user-select: none; height: 44px; align-items: center; }
.handle.off { cursor: not-allowed; opacity: .3; }
.check { display: flex; justify-content: center; }
.check input { width: 18px; height: 18px; cursor: pointer; accent-color: var(--primary-color); }
.sort input { width: 72px; text-align: right; }
.name { overflow-wrap: anywhere; font-size: 14px; padding-top: 6px !important; padding-bottom: 6px !important; }
.count { text-align: right; font-size: 13px; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
.badge { display: inline-block; font-size: 11px; padding: 1px 6px; border-radius: 8px; margin-left: 6px;
  vertical-align: 1px; background: var(--secondary-background-color, #eee); color: var(--secondary-text-color); }
.badge.new { background: var(--primary-color); color: var(--text-primary-color, #fff); }
.divider { padding: 8px 12px; font-size: 12px; font-weight: 500; text-transform: uppercase;
  letter-spacing: .04em; color: var(--secondary-text-color); background: var(--secondary-background-color, #eef0f4);
  border-top: 1px solid var(--divider-color, #e0e0e0); }
.empty { padding: 24px 16px; text-align: center; color: var(--secondary-text-color); }
.bar { position: sticky; bottom: 0; display: flex; gap: 8px; align-items: center; flex-wrap: wrap;
  padding: 10px 16px; margin-top: 12px; border-radius: var(--ha-card-border-radius, 12px);
  background: var(--card-background-color, #fff); border: 1px solid var(--divider-color, #e0e0e0);
  box-shadow: 0 -2px 8px rgba(0,0,0,.08); }
.bar .status { flex: 1; font-size: 13px; color: var(--secondary-text-color); min-width: 180px; }
.bar .status.error { color: var(--error-color, #db4437); }
.tabs { display: flex; gap: 2px; padding: 0 8px; flex: none; overflow-x: auto;
  background: var(--app-header-background-color, var(--primary-color)); }
.tabs button { border: none; border-radius: 0; background: transparent; padding: 10px 16px;
  color: var(--app-header-text-color, #fff); opacity: .7; font-weight: 500; border-bottom: 3px solid transparent; }
.tabs button.on { opacity: 1; border-bottom-color: var(--app-header-text-color, #fff); }
.view[hidden] { display: none; }
.fhead, .frow { display: grid; grid-template-columns: 40px 44px 1fr 1fr 80px 48px; align-items: center; }
.fhead { font-size: 12px; font-weight: 500; text-transform: uppercase; letter-spacing: .04em;
  color: var(--secondary-text-color); padding: 6px 0; border-top: 1px solid var(--divider-color, #e0e0e0); }
.fhead > div, .frow > div { padding: 0 6px; }
.frow { min-height: 44px; border-top: 1px solid var(--divider-color, #eee); background: var(--card-background-color, #fff); }
.frow:nth-child(even) { background: var(--secondary-background-color, #f6f7fb); }
.frow.dragging { opacity: .35; }
.frow.changed { box-shadow: inset 4px 0 0 var(--primary-color); }
.frow.missing .fname { opacity: .55; }
.frow.flash { animation: flash 1.2s; }
.fpos, .fnum { font-size: 13px; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
.fnum { text-align: right; }
.fname { overflow-wrap: anywhere; font-size: 14px; padding-top: 6px !important; padding-bottom: 6px !important; }
.fgroup { overflow-wrap: anywhere; font-size: 13px; color: var(--secondary-text-color); }
.fdel { display: flex; justify-content: center; }
.fdel button, .fres button { padding: 3px 10px; font-size: 13px; }
.fhandle { display: flex; justify-content: center; cursor: grab; touch-action: none; color: var(--secondary-text-color);
  user-select: none; height: 44px; align-items: center; }
.fadd { display: flex; flex-direction: column; gap: 0; padding: 0 16px 12px; }
.fadd input { width: 100%; }
.fres { display: grid; grid-template-columns: 64px 1fr auto auto; gap: 8px; align-items: center; padding: 6px 4px;
  border-top: 1px solid var(--divider-color, #eee); font-size: 14px; }
.fres .fgroup { text-align: right; }
.fcopy { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding: 12px 16px; font-size: 14px;
  border-top: 1px solid var(--divider-color, #e0e0e0); }
.fpicks { display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: center; padding: 12px 16px;
  border-top: 1px solid var(--divider-color, #e0e0e0); }
.fpicks label { display: flex; align-items: center; gap: 6px; font-size: 14px; font-weight: 500; }
.fpicks select, .fcopy select { font: inherit; font-size: 14px; padding: 6px 8px; border-radius: 6px; max-width: 60vw;
  border: 1px solid var(--divider-color, #ccc); background: var(--card-background-color, #fff); color: var(--primary-text-color); }
.fpicks label[hidden], .fcopy[hidden] { display: none; }
.tvgrid { display: grid; grid-template-columns: repeat(auto-fill, minmax(380px, 1fr)); gap: 16px; }
.tvcard { padding: 14px 16px; display: flex; flex-direction: column; gap: 8px; font-size: 14px; }
.tvtop { display: flex; align-items: center; gap: 8px; }
.tvname { font-size: 17px; font-weight: 500; flex: 1; overflow-wrap: anywhere; }
.dot { width: 10px; height: 10px; border-radius: 50%; background: var(--disabled-text-color, #999); flex: none; }
.dot.on { background: var(--success-color, #43a047); }
.dot.bad { background: var(--error-color, #db4437); }
.tvstate { font-size: 13px; color: var(--secondary-text-color); }
.tvplay { font-size: 15px; }
.tvplay .muted, .tvline .muted { color: var(--secondary-text-color); font-size: 13px; }
.tvline { display: flex; flex-wrap: wrap; gap: 4px 14px; align-items: center; color: var(--primary-text-color); }
.tvline label { display: flex; align-items: center; gap: 6px; }
.tvline select { font: inherit; font-size: 14px; padding: 4px 6px; border-radius: 6px; max-width: 50vw;
  border: 1px solid var(--divider-color, #ccc); background: var(--card-background-color, #fff); color: var(--primary-text-color); }
.tvwarn { font-size: 13px; line-height: 1.45; padding: 8px 10px; border-radius: 8px;
  background: rgba(245,124,0,.12); border-left: 4px solid var(--warning-color, #f57c00); }
.tvwarn button { margin-left: 6px; padding: 3px 10px; font-size: 13px; }
.tvcheck { font-size: 13px; color: var(--secondary-text-color); overflow-wrap: anywhere; }
.tvcheck.warn { color: var(--warning-color, #f57c00); }
.tvbtns { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.tvbtns .grow { flex: 1; }
.tvbtns a { color: var(--primary-color); text-decoration: none; font-size: 13px; }
.tvfind input { width: 100%; }
.tvres { display: grid; grid-template-columns: 64px 1fr auto; gap: 8px; align-items: center; padding: 5px 2px;
  border-top: 1px solid var(--divider-color, #eee); }
.tvres button { padding: 3px 10px; font-size: 13px; }
.tvmsg { font-size: 13px; color: var(--secondary-text-color); min-height: 1em; }
.tvmsg.error { color: var(--error-color, #db4437); }
.stools { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding: 12px 16px;
  border-top: 1px solid var(--divider-color, #e0e0e0); }
.stools select { font: inherit; font-size: 14px; padding: 6px 8px; border-radius: 6px; max-width: 60vw;
  border: 1px solid var(--divider-color, #ccc); background: var(--card-background-color, #fff); color: var(--primary-text-color); }
.stools .grow { flex: 1; }
.srow { display: grid; grid-template-columns: 84px 1fr auto; gap: 4px 12px; align-items: center; padding: 10px 16px;
  border-top: 1px solid var(--divider-color, #eee); font-size: 14px; }
.stime { font-variant-numeric: tabular-nums; font-weight: 500; }
.stime .muted, .sinfo .muted { display: block; font-weight: 400; font-size: 12px; color: var(--secondary-text-color); }
.stitle { font-size: 15px; overflow-wrap: anywhere; }
.skind { font-size: 12px; font-weight: 500; padding: 1px 6px; border-radius: 8px; margin-right: 6px; white-space: nowrap;
  background: rgba(3,169,244,.14); color: var(--primary-text-color); }
.skind.remind { background: rgba(255,152,0,.18); }
.sinfo { font-size: 13px; color: var(--secondary-text-color); overflow-wrap: anywhere; margin-top: 2px; }
.srow button { padding: 3px 10px; font-size: 13px; }
.srow.going { opacity: .45; }
.smsg { padding: 8px 16px 12px; }
.fcard { margin-top: 16px; }
.fhead { font-size: 16px; font-weight: 500; padding: 12px 16px 0; }
.fadd input.fteam { flex: 1 1 200px; font: inherit; font-size: 14px; padding: 6px 8px; border-radius: 6px;
  border: 1px solid var(--divider-color, #ccc); background: var(--card-background-color, #fff); color: var(--primary-text-color); }
.fadd .fmin { width: 3em; font: inherit; font-size: 14px; padding: 6px 4px; border-radius: 6px; text-align: right;
  border: 1px solid var(--divider-color, #ccc); background: var(--card-background-color, #fff); color: var(--primary-text-color); }
.fminl { font-size: 14px; white-space: nowrap; }
.frow { display: grid; grid-template-columns: 1fr auto; gap: 4px 12px; align-items: center; padding: 10px 16px;
  border-top: 1px solid var(--divider-color, #e0e0e0); }
.frow .fteamname { font-weight: 500; }
.frow button { padding: 3px 10px; font-size: 13px; }
.frow.going { opacity: .45; }
.fmsg { padding: 8px 16px 12px; }
@media (max-width: 600px) {
  .tvgrid { grid-template-columns: 1fr; }
  .srow { grid-template-columns: 64px 1fr; }
  .srow > div:last-child { grid-column: 2; }
  .fhead, .frow { grid-template-columns: 34px 30px 1fr 60px 44px; }
  .fhead .fgroup, .frow .fgroup { display: none; }
  .fres { grid-template-columns: 52px 1fr auto; }
  .fres .fgroup { display: none; }
  .head, .row { grid-template-columns: 34px 40px 70px 1fr 56px; }
  .sort input { width: 58px; }
  .wrap { padding: 8px; }
}
`;

class IPTVManagerPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._rows = [];
    this._playlists = [];
    this._playlistId = null;
    this._loaded = false;
    this._hideAdult = false;
    this._dirty = false;
    this._search = "";
    this._filter = "all";
    this._status = "";
    this._error = false;
    this._busy = false;
    this._drag = null;
    this._onUnload = (ev) => {
      if (this._dirty || (this._favs && this._favs.dirty)) { ev.preventDefault(); ev.returnValue = ""; }
    };
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (this._menu) this._menu.hass = hass;
    if (this._guide) this._guide.hass = hass;
    if (first) {
      this._build();
      this._load();
    }
  }

  get hass() { return this._hass; }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._menu) this._menu.narrow = narrow;
  }

  set panel(panel) { this._panel = panel; }

  connectedCallback() {
    window.addEventListener("beforeunload", this._onUnload);
    if (this._tvs && this._tab === "tvs") this._tvs.show();
    if (this._guide && this._tab === "guide") this._guide.show();
  }

  disconnectedCallback() {
    window.removeEventListener("beforeunload", this._onUnload);
    if (this._tvs) this._tvs.hide();
    if (this._guide) this._guide.hide();
  }

  // ------------------------------------------------------------------ data
  async _load(playlistId, tries = 1) {
    this._busy = true;
    this._paintBar();
    for (let attempt = 1; ; attempt++) {
      try {
        const msg = { type: "iptv_manager/categories" };
        const wanted = playlistId || this._playlistId;
        if (wanted) msg.playlist_id = wanted;
        const res = await this._hass.callWS(msg);
        this._playlists = res.playlists || [];
        this._playlistId = res.playlist_id;
        this._loaded = !!res.loaded;
        this._hideAdult = !!res.hide_adult;
        // section = the side of the divider (visible / hidden) as saved; saved = values
        // as loaded, so changed rows can be marked until Save re-sorts the list.
        this._rows = (res.categories || []).map((r) => ({
          ...r, section: r.shown, saved: { shown: r.shown, sort: r.sort },
        }));
        this._rows.sort(byOrder);
        this._dirty = false;
        this._busy = false;
        this._paintPlaylists();
        this._paintList();
        this._paintBar();
        return true;
      } catch (err) {
        const code = err && err.code;
        if (attempt < tries && (code === "not_loaded" || code === "not_found")) {
          if (code === "not_found") playlistId = this._playlistId = null;
          await new Promise((r) => setTimeout(r, 1000));
          continue;
        }
        this._busy = false;
        this._setStatus((err && err.message) || "Couldn't load the categories.", true);
        return false;
      }
    }
  }

  async _save() {
    if (!this._dirty || this._busy) return;
    const order = {};
    for (const r of this._rows) if (r.sort !== null) order[r.name] = r.sort;
    this._busy = true;
    this._setStatus("Saving...");
    try {
      const res = await this._hass.callWS({
        type: "iptv_manager/categories/save",
        playlist_id: this._playlistId,
        listed: this._rows.map((r) => r.name),
        shown: this._rows.filter((r) => r.shown).map((r) => r.name),
        order,
      });
      this._dirty = false;
      if (!res.changed) {
        this._busy = false;
        this._setStatus("Nothing changed.");
        return;
      }
      this._setStatus("Saved. IPTV Manager is reloading...");
      await new Promise((r) => setTimeout(r, 1500));
      if (await this._load(this._playlistId, RELOAD_TRIES)) this._setStatus("Saved.");
    } catch (err) {
      this._busy = false;
      this._setStatus((err && err.message) || "Couldn't save.", true);
    }
  }

  _changed(status) {
    this._dirty = true;
    this._status = status || "";
    this._error = false;
    this._paintBar();
  }

  _setStatus(text, error = false) {
    this._status = text;
    this._error = error;
    this._paintBar();
  }

  _locked(row) { return this._hideAdult && row.adult; }

  _isChanged(row) { return row.shown !== row.saved.shown || row.sort !== row.saved.sort; }

  _matches(row) {
    if (this._filter === "shown" && !row.shown) return false;
    if (this._filter === "hidden" && row.shown) return false;
    if (this._filter === "numbered" && row.sort === null) return false;
    if (this._filter === "new" && !row.new) return false;
    const q = this._search.trim().toLowerCase();
    return !q || row.name.toLowerCase().includes(q);
  }

  _canDrag() { return !this._search.trim() && this._filter === "all" && !this._busy; }

  // ----------------------------------------------------------------- render
  _build() {
    const root = this.shadowRoot;
    root.innerHTML = `
      <style>${STYLE}</style>
      <div class="page">
        <header>
          <span class="menu"></span>
          <div class="title">IPTV Manager</div>
        </header>
        <nav class="tabs">
          <button data-tab="cats" class="on">Categories</button>
          <button data-tab="favs">Favorites</button>
          <button data-tab="tvs">TVs</button>
          <button data-tab="guide">Guide</button>
          <button data-tab="sched">Scheduled</button>
        </nav>
        <div class="scroll">
          <div class="wrap">
           <div class="view cats">
            <div class="card">
              <div class="intro">
                Tick the categories to make visible in the channel dropdowns, the remote card, search,
                voice and the media browser. Type sort numbers (lower numbers come first, blank ones
                follow in the playlist's order) or drag a row by its handle. Typed numbers and ticks are
                applied when you press Save: the list then re-sorts, with hidden categories last.
                The order only changes what you see here; your IPTV apps tune exactly as before.
              </div>
              <div class="tools">
                <label class="pick" hidden>Playlist:
                  <select class="playlist"></select>
                </label>
                <input type="search" class="search" placeholder="Search categories">
                <select class="filter" title="Show">
                  <option value="all">All categories</option>
                  <option value="shown">Visible only</option>
                  <option value="hidden">Hidden only</option>
                  <option value="numbered">With a sort number</option>
                  <option value="new">New since last save</option>
                </select>
                <button class="tick" title="Make every category in the list below visible">Show listed</button>
                <button class="untick" title="Hide every category in the list below">Hide listed</button>
                <button class="reset" title="Clear every sort number (back to the playlist's order)">Reset order</button>
              </div>
              <div class="sticky">
              <div class="actions">
                <div class="summary"></div>
                <button class="revert top" title="Undo changes">Undo</button>
                <button class="save top primary" title="Save and re-sort">Save</button>
              </div>
              <div class="head"><div></div><div>Visible</div><div>Sort</div><div>Category</div><div style="text-align:right">Channels</div></div>
              </div>
              <div class="list"></div>
            </div>
            <div class="bar">
              <div class="status"></div>
              <button class="revert">Undo changes</button>
              <button class="save primary">Save</button>
            </div>
           </div>
           <div class="view favs" hidden>${FAVORITES_HTML}</div>
           <div class="view tvs" hidden><div class="tvgrid"></div></div>
           <div class="view guide" hidden><iptv-guide-view></iptv-guide-view></div>
           <div class="view sched" hidden>${SCHED_HTML}</div>
          </div>
        </div>
      </div>`;
    const menu = document.createElement("ha-menu-button");
    menu.hass = this._hass;
    menu.narrow = this._narrow;
    root.querySelector(".menu").appendChild(menu);
    this._menu = menu;

    this._cv = root.querySelector(".view.cats");
    const $ = (sel) => this._cv.querySelector(sel);
    this._list = $(".list");
    this._scroller = root.querySelector(".scroll");
    $(".search").addEventListener("input", (ev) => { this._search = ev.target.value; this._paintList(); });
    $(".filter").addEventListener("change", (ev) => { this._filter = ev.target.value; this._paintList(); });
    $(".tick").addEventListener("click", () => this._bulk(true));
    $(".untick").addEventListener("click", () => this._bulk(false));
    $(".reset").addEventListener("click", () => this._resetOrder());
    this._cv.querySelectorAll(".save").forEach((b) => b.addEventListener("click", () => this._save()));
    this._cv.querySelectorAll(".revert").forEach((b) => b.addEventListener("click", () => this._load()));
    $(".playlist").addEventListener("change", (ev) => {
      if (this._dirty && !window.confirm("Discard your unsaved changes to this playlist?")) {
        ev.target.value = this._playlistId;
        return;
      }
      this._load(ev.target.value);
    });

    this._list.addEventListener("change", (ev) => this._onListChange(ev));
    this._list.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && ev.target.matches(".sort input")) ev.target.blur();
    });
    // Sort boxes take digits only (plain text boxes: no spin arrows, no mouse-wheel changes).
    this._list.addEventListener("input", (ev) => {
      if (!ev.target.matches(".sort input")) return;
      const digits = ev.target.value.replace(/[^0-9]/g, "").slice(0, 5);
      if (digits !== ev.target.value) ev.target.value = digits;
    });
    this._list.addEventListener("pointerdown", (ev) => this._dragStart(ev));
    this._paintBar();

    this._favs = new FavoritesView(this, root.querySelector(".view.favs"));
    this._tvs = new TVsView(this, root.querySelector(".view.tvs"));
    this._sched = new ScheduledView(this, root.querySelector(".view.sched"));
    // The guide is shared with the dashboard card (iptv-guide-card.js, loaded on every page;
    // fetched here too in case it isn't yet).
    if (!customElements.get("iptv-guide-view")) {
      try { import(GUIDE_URL).catch(() => {}); } catch (e) { /* no dynamic import */ }
    }
    const guide = root.querySelector("iptv-guide-view");
    customElements.whenDefined("iptv-guide-view").then(() => {
      guide.setConfig({ intro: true });
      guide.hass = this._hass;
      this._guide = guide;  // set only once it works (an early .hass would hide its setter)
      if (this._tab === "guide" && this.isConnected) guide.show();
    });
    root.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => this._showTab(b.dataset.tab)));
    let tab = "cats";
    try { tab = window.localStorage.getItem(TAB_KEY) || "cats"; } catch (e) { /* private mode */ }
    if (tab !== "cats") this._showTab(tab);
  }

  /** Switch tab (each keeps its unsaved changes); the Favorites tab loads on first show. */
  _showTab(tab) {
    if (!TABS.includes(tab)) tab = "cats";
    const root = this.shadowRoot;
    root.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
    for (const t of TABS) root.querySelector(`.view.${t}`).hidden = tab !== t;
    this._tab = tab;
    try { window.localStorage.setItem(TAB_KEY, tab); } catch (e) { /* private mode */ }
    if (tab === "favs") this._favs.show();
    if (tab === "tvs") this._tvs.show();
    else this._tvs.hide();
    if (tab === "sched") this._sched.show();
    else this._sched.hide();
    if (this._guide) {
      if (tab === "guide") this._guide.show();
      else this._guide.hide();
    }
  }

  _paintPlaylists() {
    const sel = this._cv.querySelector(".playlist");
    sel.innerHTML = this._playlists
      .map((p) => `<option value="${esc(p.id)}">${esc(p.title)}</option>`)
      .join("");
    sel.value = this._playlistId || "";
    sel.closest(".pick").hidden = this._playlists.length < 2;
  }

  _rowHtml(row, i) {
    const locked = this._locked(row);
    const badges =
      (row.new ? '<span class="badge new">New</span>' : "") +
      (locked ? '<span class="badge" title="Hide adult categories is on in the playlist settings">Adult: hidden</span>' : "");
    const drag = this._canDrag();
    return `<div class="row${row.shown ? "" : " hidden"}${this._isChanged(row) ? " changed" : ""}" data-i="${i}">
      <div class="handle${drag ? "" : " off"}" title="${drag ? "Drag to move" : "Clear the search and show all categories to drag"}">
        <ha-icon icon="mdi:drag-horizontal-variant"></ha-icon></div>
      <div class="check"><input type="checkbox" ${row.shown ? "checked" : ""} ${locked ? "disabled" : ""}
        aria-label="${esc(row.name)} visible"></div>
      <div class="sort"><input type="text" inputmode="numeric" pattern="[0-9]*" maxlength="5" autocomplete="off"
        value="${row.sort === null ? "" : row.sort}" aria-label="Sort number for ${esc(row.name)}"></div>
      <div class="name">${esc(row.name)}${badges}</div>
      <div class="count">${Number(row.channels).toLocaleString()}</div>
    </div>`;
  }

  _paintList(flashName) {
    if (!this._list) return;
    this._paintSummary();
    if (!this._playlists.length) {
      this._list.innerHTML = '<div class="empty">Add a playlist to IPTV Manager first.</div>';
      return;
    }
    if (!this._loaded) {
      this._list.innerHTML = '<div class="empty">This playlist hasn\'t downloaded yet.</div>';
      return;
    }
    this._paintRows(flashName);
  }

  _paintSummary() {
    const shown = this._rows.filter((r) => r.shown);
    const channels = (rows) => rows.reduce((n, r) => n + (r.channels || 0), 0);
    this._cv.querySelector(".summary").textContent = this._rows.length
      ? `${shown.length.toLocaleString()} of ${this._rows.length.toLocaleString()} categories visible \u00b7 ` +
        `${channels(shown).toLocaleString()} of ${channels(this._rows).toLocaleString()} channels`
      : "";
  }

  _paintRows(flashName) {
    const html = [];
    const hiddenCount = this._rows.filter((r) => !r.section).length;
    let divided = false;
    this._rows.forEach((row, i) => {
      if (!this._matches(row)) return;
      if (!row.section && !divided && this._filter === "all") {
        html.push(`<div class="divider">Hidden (${hiddenCount.toLocaleString()})</div>`);
        divided = true;
      }
      html.push(this._rowHtml(row, i));
    });
    this._list.innerHTML = html.length ? html.join("") : '<div class="empty">No categories match.</div>';
    if (flashName !== undefined) {
      const i = this._rows.findIndex((r) => r.name === flashName);
      const el = this._list.querySelector(`.row[data-i="${i}"]`);
      if (el) {
        el.classList.add("flash");
        if (el.scrollIntoView) el.scrollIntoView({ block: "nearest" });
      }
    }
  }

  _paintBar() {
    const root = this._cv;
    if (!root) return;
    const status = root.querySelector(".bar .status");
    if (!status) return;
    status.textContent = this._status || (this._dirty ? "Unsaved changes." : "");
    status.classList.toggle("error", this._error);
    root.querySelectorAll(".save, .revert").forEach((b) => { b.disabled = !this._dirty || this._busy; });
  }

  // ----------------------------------------------------------------- edits
  _onListChange(ev) {
    const rowEl = ev.target.closest(".row");
    if (!rowEl) return;
    const row = this._rows[Number(rowEl.dataset.i)];
    if (!row) return;
    if (ev.target.type === "checkbox") {
      row.shown = ev.target.checked;
      rowEl.classList.toggle("hidden", !row.shown);
      rowEl.classList.toggle("changed", this._isChanged(row));
      this._changed(PENDING);
      this._paintSummary();
      return;
    }
    if (ev.target.matches(".sort input")) {
      const text = ev.target.value.trim();
      let value = null;
      if (text !== "") {
        value = Number(text);
        if (!Number.isInteger(value) || value < 0 || value > 99999) {
          ev.target.value = row.sort === null ? "" : row.sort;
          this._setStatus("Sort numbers are whole numbers from 0 to 99999.", true);
          return;
        }
      }
      if (value === row.sort) return;
      row.sort = value;
      rowEl.classList.toggle("changed", this._isChanged(row));
      this._changed(PENDING);
    }
  }

  _bulk(show) {
    let n = 0;
    for (const row of this._rows) {
      if (!this._matches(row) || this._locked(row) || row.shown === show) continue;
      row.shown = show;
      n++;
    }
    if (!n) return;
    this._changed(`${show ? "Showing" : "Hiding"} ${n} more categor${n === 1 ? "y" : "ies"}. ${PENDING}`);
    this._paintList();
  }

  _resetOrder() {
    if (!this._rows.some((r) => r.sort !== null)) return;
    for (const row of this._rows) row.sort = null;
    this._changed("Sort numbers cleared: Save to go back to the playlist's order.");
    this._paintList();
  }

  /** [first, end) list indexes of the section (visible or hidden, as saved) row `i` is in. */
  _section(i) {
    const visible = this._rows.filter((r) => r.section).length;
    return this._rows[i].section ? [0, visible] : [visible, this._rows.length];
  }

  /** Move row `from` to place `to` (0-based, in the full list, inside its own section)
   *  and give numbers only where needed to keep it there (see numberDrop). */
  _move(from, to) {
    const [first, end] = this._section(from);
    to = Math.min(Math.max(to, first), end - 1);
    if (to === from) return;
    const [row] = this._rows.splice(from, 1);
    this._rows.splice(to, 0, row);
    const section = this._rows.slice(first, end);
    numberDrop(section.map((r) => r.sort), to - first).forEach((n, i) => { section[i].sort = n; });
    this._changed();
    this._paintList(row.name);
  }

  // ------------------------------------------------------------------ drag
  _dragStart(ev) {
    const handle = ev.target.closest(".handle");
    if (!handle || !this._canDrag() || (ev.button !== undefined && ev.button !== 0)) return;
    const rowEl = handle.closest(".row");
    ev.preventDefault();
    const rows = Array.from(this._list.querySelectorAll(".row"));
    this._drag = {
      from: Number(rowEl.dataset.i),
      rowEl,
      rows,
      to: Number(rowEl.dataset.i),
      line: document.createElement("div"),
      y: ev.clientY,
      timer: null,
    };
    this._drag.line.className = "drop-line";
    rowEl.classList.add("dragging");
    try { handle.setPointerCapture(ev.pointerId); } catch (e) { /* older browsers */ }
    const move = (e) => this._dragMove(e.clientY);
    const end = (e) => {
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", end);
      handle.removeEventListener("pointercancel", end);
      this._dragEnd(e.type !== "pointercancel");
    };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", end);
    handle.addEventListener("pointercancel", end);
    this._dragMove(ev.clientY);
    this._drag.timer = setInterval(() => this._autoScroll(), 30);
  }

  _dragMove(y) {
    const d = this._drag;
    if (!d) return;
    d.y = y;
    // Insertion place: before the first row whose middle is below the pointer.
    let place = d.rows.length;
    for (let k = 0; k < d.rows.length; k++) {
      const r = d.rows[k].getBoundingClientRect();
      if (y < r.top + r.height / 2) { place = k; break; }
    }
    // A row stays in its own section (visible or hidden): tick or untick it to move it across.
    const [first, end] = this._section(d.from);
    place = Math.min(Math.max(place, first), end);
    const divider = this._list.querySelector(".divider");
    if (place === end && end < d.rows.length && divider) this._list.insertBefore(d.line, divider);
    else if (place < d.rows.length) this._list.insertBefore(d.line, d.rows[place]);
    else this._list.appendChild(d.line);
    // Rows are the full list while dragging (no search or filter), so place = list index.
    d.to = place > d.from ? place - 1 : place;
  }

  _autoScroll() {
    const d = this._drag;
    if (!d || !this._scroller) return;
    const box = this._scroller.getBoundingClientRect();
    const edge = 48;
    let dy = 0;
    if (d.y < box.top + edge) dy = -Math.ceil((box.top + edge - d.y) / 3);
    else if (d.y > box.bottom - edge) dy = Math.ceil((d.y - (box.bottom - edge)) / 3);
    if (dy) {
      this._scroller.scrollTop += dy;
      this._dragMove(d.y);
    }
  }

  _dragEnd(drop) {
    const d = this._drag;
    if (!d) return;
    clearInterval(d.timer);
    d.line.remove();
    d.rowEl.classList.remove("dragging");
    this._drag = null;
    if (drop) this._move(d.from, d.to);
  }
}


// ===================================================================== favorites tab
const FAVORITES_HTML = `
  <div class="card">
    <div class="intro">
      Favorites belong to a TV and a playlist. They're listed in this order in the remote card's
      favorites and in the TV's &#9733; Favorites category. Drag to reorder, remove with &times;,
      or search below to add channels. Changes apply when you press Save.
    </div>
    <div class="fpicks">
      <label class="fpick-tv">TV: <select class="fav-tv"></select></label>
      <label class="fpick-pl">Playlist: <select class="fav-pl"></select></label>
    </div>
    <div class="fadd">
      <input type="search" class="fav-search" placeholder="Add a channel: type a name or a channel number" autocomplete="off">
      <div class="fav-results"></div>
    </div>
    <div class="sticky">
      <div class="actions">
        <div class="fav-summary summary"></div>
        <button class="fav-revert" title="Undo changes">Undo</button>
        <button class="fav-save primary" title="Save the favorites">Save</button>
      </div>
      <div class="fhead"><div></div><div>#</div><div>Channel</div><div class="fgroup">Category</div><div style="text-align:right">Number</div><div></div></div>
    </div>
    <div class="fav-list"></div>
    <div class="fcopy">
      <span>Copy the saved list to</span>
      <select class="fav-copy"></select>
      <button class="fav-copybtn">Copy</button>
    </div>
  </div>
  <div class="bar">
    <div class="status fav-status"></div>
    <button class="fav-revert">Undo changes</button>
    <button class="fav-save primary">Save</button>
  </div>`;

class FavoritesView {
  constructor(panel, root) {
    this.panel = panel;
    this.root = root;
    this.tvs = [];
    this.player = null;
    this.playlistId = null;
    this.loaded = false;
    this.rows = [];
    this.saved = [];
    this.dirty = false;
    this.busy = false;
    this.status = "";
    this.error = false;
    this.started = false;
    this.results = [];
    this.searchTimer = null;
    this.searchSeq = 0;
    this.drag = null;
    const $ = (sel) => root.querySelector(sel);
    this.list = $(".fav-list");
    $(".fav-tv").addEventListener("change", (ev) => {
      if (!this._confirmDiscard()) { ev.target.value = this.player; return; }
      this.load(ev.target.value, null);
    });
    $(".fav-pl").addEventListener("change", (ev) => {
      if (!this._confirmDiscard()) { ev.target.value = this.playlistId; return; }
      this.load(this.player, ev.target.value);
    });
    $(".fav-search").addEventListener("input", (ev) => this._queueSearch(ev.target.value));
    $(".fav-results").addEventListener("click", (ev) => {
      const b = ev.target.closest("button[data-add]");
      if (b) this._add(Number(b.dataset.add));
    });
    root.querySelectorAll(".fav-save").forEach((b) => b.addEventListener("click", () => this.save()));
    root.querySelectorAll(".fav-revert").forEach((b) => b.addEventListener("click", () => this.load(this.player, this.playlistId)));
    $(".fav-copybtn").addEventListener("click", () => this._copy());
    this.list.addEventListener("click", (ev) => {
      const b = ev.target.closest("button[data-del]");
      if (b) this._remove(Number(b.dataset.del));
    });
    this.list.addEventListener("pointerdown", (ev) => this._dragStart(ev));
    this._paintBar();
  }

  get hass() { return this.panel._hass; }

  show() {
    if (!this.started) {
      this.started = true;
      this.load();
    }
  }

  _confirmDiscard() {
    return !this.dirty || window.confirm("Discard your unsaved changes to these favorites?");
  }

  // ---------------------------------------------------------------- data
  async load(player, playlistId) {
    this.busy = true;
    this._paintBar();
    try {
      const msg = { type: "iptv_manager/favorites" };
      if (player) msg.player = player;
      if (playlistId) msg.playlist_id = playlistId;
      const res = await this.hass.callWS(msg);
      this.tvs = res.tvs || [];
      this.player = res.player;
      this.playlistId = res.playlist_id;
      this.loaded = !!res.loaded;
      this.rows = (res.favorites || []).map((r) => ({ ...r }));
      this.saved = this.rows.map((r) => r.name);
      this.dirty = false;
      this.busy = false;
      this.status = "";
      this.error = false;
      this.results = [];
      this.root.querySelector(".fav-search").value = "";
      this._paintPicks();
      this._paintResults();
      this._paintList();
      this._paintBar();
      return true;
    } catch (err) {
      this.busy = false;
      this._setStatus((err && err.message) || "Couldn't load the favorites.", true);
      return false;
    }
  }

  async save() {
    if (!this.dirty || this.busy) return;
    this.busy = true;
    this._setStatus("Saving...");
    try {
      const names = this.rows.map((r) => r.name);
      const res = await this.hass.callWS({
        type: "iptv_manager/favorites/save", player: this.player, playlist_id: this.playlistId, names,
      });
      this.saved = names;
      this.dirty = false;
      this.busy = false;
      this._paintList();
      this._paintCopy();
      this._setStatus(res.changed ? "Saved." : "Nothing changed.");
    } catch (err) {
      this.busy = false;
      this._setStatus((err && err.message) || "Couldn't save.", true);
    }
  }

  async _copy() {
    const sel = this.root.querySelector(".fav-copy");
    const target = this.tvs.find((t) => t.player === sel.value);
    if (!target || this.busy) return;
    if (this.dirty) {
      this._setStatus("Save or undo your changes first: Copy uses the saved list.", true);
      return;
    }
    const me = this.tvs.find((t) => t.player === this.player);
    const pl = (me && me.playlists.find((p) => p.id === this.playlistId)) || { title: "" };
    const n = this.saved.length;
    if (!window.confirm(`Replace ${target.name}'s favorites on ${pl.title} with this list (${n} channel${n === 1 ? "" : "s"})?`)) return;
    this.busy = true;
    this._paintBar();
    try {
      await this.hass.callWS({
        type: "iptv_manager/favorites/save", player: target.player, playlist_id: this.playlistId, names: this.saved,
      });
      this.busy = false;
      this._setStatus(`Copied to ${target.name}.`);
    } catch (err) {
      this.busy = false;
      this._setStatus((err && err.message) || "Couldn't copy.", true);
    }
  }

  _queueSearch(text) {
    clearTimeout(this.searchTimer);
    const query = text.trim();
    if (!query) {
      this.results = [];
      this._paintResults();
      return;
    }
    this.searchTimer = setTimeout(() => this._search(query), 250);
  }

  async _search(query) {
    if (!this.playlistId) return;
    const seq = ++this.searchSeq;
    try {
      const res = await this.hass.callWS({
        type: "iptv_manager/favorites/search", playlist_id: this.playlistId, query, limit: 20,
      });
      if (seq !== this.searchSeq) return;  // a newer search is on its way
      this.results = res.channels || [];
      this._paintResults(query);
    } catch (err) {
      this._setStatus((err && err.message) || "Search failed.", true);
    }
  }

  // --------------------------------------------------------------- edits
  _changed(text) {
    this.dirty = true;
    this.status = text || "Unsaved changes: Save to apply them.";
    this.error = false;
    this._paintBar();
  }

  _setStatus(text, error = false) {
    this.status = text;
    this.error = error;
    this._paintBar();
  }

  _add(i) {
    const ch = this.results[i];
    if (!ch || this.rows.some((r) => r.name === ch.name)) return;
    this.rows.push({ ...ch, missing: false });
    this._changed(`Added ${ch.name}. Unsaved changes: Save to apply them.`);
    this._paintList(ch.name);
    this._paintResults();
  }

  _remove(i) {
    const [row] = this.rows.splice(i, 1);
    if (!row) return;
    this._changed(`Removed ${row.name}. Unsaved changes: Save to apply them.`);
    this._paintList();
    this._paintResults();
  }

  _move(from, to) {
    to = Math.min(Math.max(to, 0), this.rows.length - 1);
    if (to === from) return;
    const [row] = this.rows.splice(from, 1);
    this.rows.splice(to, 0, row);
    this._changed();
    this._paintList(row.name);
  }

  // -------------------------------------------------------------- render
  _paintPicks() {
    const tvSel = this.root.querySelector(".fav-tv");
    tvSel.innerHTML = this.tvs.map((t) => `<option value="${esc(t.player)}">${esc(t.name)}</option>`).join("");
    tvSel.value = this.player || "";
    const me = this.tvs.find((t) => t.player === this.player);
    const plSel = this.root.querySelector(".fav-pl");
    const playlists = me ? me.playlists : [];
    plSel.innerHTML = playlists.map((p) => `<option value="${esc(p.id)}">${esc(p.title)}</option>`).join("");
    plSel.value = this.playlistId || "";
    this.root.querySelector(".fpick-pl").hidden = playlists.length < 2;
    this._paintCopy();
  }

  _paintCopy() {
    // Other TVs that use this playlist.
    const others = this.tvs.filter((t) => t.player !== this.player && t.playlists.some((p) => p.id === this.playlistId));
    const sel = this.root.querySelector(".fav-copy");
    sel.innerHTML = others.map((t) => `<option value="${esc(t.player)}">${esc(t.name)}</option>`).join("");
    this.root.querySelector(".fcopy").hidden = !others.length;
  }

  _paintResults(query) {
    const box = this.root.querySelector(".fav-results");
    const have = new Set(this.rows.map((r) => r.name));
    if (!this.results.length) {
      box.innerHTML = query ? '<div class="empty">No channels match.</div>' : "";
      return;
    }
    box.innerHTML = this.results.map((ch, i) => `<div class="fres">
        <div class="fnum">${ch.number}</div>
        <div class="fname">${esc(ch.name)}${ch.hidden ? '<span class="badge" title="In a hidden category">Hidden category</span>' : ""}</div>
        <div class="fgroup">${esc(ch.group || "")}</div>
        <div>${have.has(ch.name) ? '<span class="badge">Added</span>' : `<button data-add="${i}">Add</button>`}</div>
      </div>`).join("");
  }

  _paintList(flashName) {
    const tvs = this.tvs.length;
    const summary = this.root.querySelector(".fav-summary");
    summary.textContent = this.player ? `${this.rows.length} favorite${this.rows.length === 1 ? "" : "s"}` : "";
    if (!tvs) {
      this.list.innerHTML = '<div class="empty">Add a TV to IPTV Manager first.</div>';
      return;
    }
    if (!this.playlistId) {
      this.list.innerHTML = '<div class="empty">This TV has no playlist.</div>';
      return;
    }
    if (!this.rows.length) {
      this.list.innerHTML = '<div class="empty">No favorites yet. Search above to add some.</div>';
      return;
    }
    this.list.innerHTML = this.rows.map((r, i) => {
      const changed = this.saved[i] !== r.name;
      const badge = r.missing
        ? '<span class="badge" title="The playlist has no channel with this name right now; it is kept until you remove it">Not in the playlist</span>'
        : r.hidden ? '<span class="badge" title="In a hidden category">Hidden category</span>' : "";
      return `<div class="frow${changed ? " changed" : ""}${r.missing ? " missing" : ""}" data-i="${i}">
        <div class="fhandle" title="Drag to move"><ha-icon icon="mdi:drag-horizontal-variant"></ha-icon></div>
        <div class="fpos">${i + 1}</div>
        <div class="fname">${esc(r.name)}${badge}</div>
        <div class="fgroup">${esc(r.group || "")}</div>
        <div class="fnum">${r.number === null || r.number === undefined ? "" : r.number}</div>
        <div class="fdel"><button data-del="${i}" title="Remove from favorites" aria-label="Remove ${esc(r.name)}">&times;</button></div>
      </div>`;
    }).join("");
    if (flashName !== undefined) {
      const i = this.rows.findIndex((r) => r.name === flashName);
      const el = this.list.querySelector(`.frow[data-i="${i}"]`);
      if (el) {
        el.classList.add("flash");
        if (el.scrollIntoView) el.scrollIntoView({ block: "nearest" });
      }
    }
  }

  _paintBar() {
    const status = this.root.querySelector(".fav-status");
    if (!status) return;
    status.textContent = this.status || (this.dirty ? "Unsaved changes." : "");
    status.classList.toggle("error", this.error);
    this.root.querySelectorAll(".fav-save, .fav-revert").forEach((b) => { b.disabled = !this.dirty || this.busy; });
    const copy = this.root.querySelector(".fav-copybtn");
    if (copy) copy.disabled = this.busy;
  }

  // ---------------------------------------------------------------- drag
  _dragStart(ev) {
    const handle = ev.target.closest(".fhandle");
    if (!handle || this.busy || (ev.button !== undefined && ev.button !== 0)) return;
    const rowEl = handle.closest(".frow");
    ev.preventDefault();
    const from = Number(rowEl.dataset.i);
    this.drag = {
      from, to: from, rowEl, y: ev.clientY, timer: null,
      rows: Array.from(this.list.querySelectorAll(".frow")),
      line: document.createElement("div"),
    };
    this.drag.line.className = "drop-line";
    rowEl.classList.add("dragging");
    try { handle.setPointerCapture(ev.pointerId); } catch (e) { /* older browsers */ }
    const move = (e) => this._dragMove(e.clientY);
    const end = (e) => {
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", end);
      handle.removeEventListener("pointercancel", end);
      this._dragEnd(e.type !== "pointercancel");
    };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", end);
    handle.addEventListener("pointercancel", end);
    this._dragMove(ev.clientY);
    this.drag.timer = setInterval(() => this._autoScroll(), 30);
  }

  _dragMove(y) {
    const d = this.drag;
    if (!d) return;
    d.y = y;
    let place = d.rows.length;
    for (let k = 0; k < d.rows.length; k++) {
      const r = d.rows[k].getBoundingClientRect();
      if (y < r.top + r.height / 2) { place = k; break; }
    }
    if (place < d.rows.length) this.list.insertBefore(d.line, d.rows[place]);
    else this.list.appendChild(d.line);
    d.to = place > d.from ? place - 1 : place;
  }

  _autoScroll() {
    const d = this.drag;
    const scroller = this.panel._scroller;
    if (!d || !scroller) return;
    const box = scroller.getBoundingClientRect();
    const edge = 48;
    let dy = 0;
    if (d.y < box.top + edge) dy = -Math.ceil((box.top + edge - d.y) / 3);
    else if (d.y > box.bottom - edge) dy = Math.ceil((d.y - (box.bottom - edge)) / 3);
    if (dy) {
      scroller.scrollTop += dy;
      this._dragMove(d.y);
    }
  }

  _dragEnd(drop) {
    const d = this.drag;
    if (!d) return;
    clearInterval(d.timer);
    d.line.remove();
    d.rowEl.classList.remove("dragging");
    this.drag = null;
    if (drop) this._move(d.from, d.to);
  }
}

// ========================================================================== TVs tab
function minutes(seconds) {
  const m = Math.round(seconds / 60);
  if (m < 60) return `${m} min`;
  return `${Math.floor(m / 60)} h ${m % 60} min`;
}

const SCHED_HTML = `
  <div class="card">
    <div class="intro">
      Everything set to happen later, on every TV and for everyone: <b>tunes at start</b> (the TV changes
      to the channel when the program begins) and <b>reminders</b> (a notification on the person's phone,
      or in Home Assistant, before it starts). Set them with <i>Tune at start</i> or <i>Remind me</i> in the
      guide, or by voice ("put the game on when it starts", "remind me when it starts").
    </div>
    <div class="stools">
      <select class="skindsel" title="Show">
        <option value="">Tunes and reminders</option>
        <option value="tune">Tunes at start</option>
        <option value="remind">Reminders</option>
      </select>
      <select class="stvsel" title="TV"><option value="">All TVs</option></select>
      <span class="grow"></span>
      <button class="scancelall" disabled>Cancel all shown</button>
    </div>
    <div class="slist"><div class="empty">Loading...</div></div>
    <div class="tvmsg smsg"></div>
  </div>
  <div class="card fcard">
    <div class="fhead">Teams followed</div>
    <div class="intro">
      Follow a team and every <b>live</b> game of theirs in the guide gets a reminder or is put on a TV when it
      starts. Replays are skipped. The guide is checked every 30 minutes; games show up in the list above
      as they appear (the guide covers about a day). Also by voice: "remind me whenever the Hawks play",
      "put the Hawks on whenever they play", "stop following the Hawks".
    </div>
    <div class="stools fadd">
      <input class="fteam" type="text" maxlength="100" placeholder="Team, e.g. Harbor City Hawks" aria-label="Team">
      <select class="fkind" aria-label="How">
        <option value="remind">Remind me</option>
        <option value="tune">Put it on a TV</option>
      </select>
      <select class="ftv" aria-label="TV"></select>
      <label class="fminl"><input class="fmin" type="text" inputmode="numeric" maxlength="3" value="5" aria-label="Minutes before"> min before</label>
      <button class="fgo">Follow</button>
    </div>
    <div class="flist"></div>
    <div class="tvmsg fmsg"></div>
  </div>`;

/** The Scheduled tab: every waiting tune at start and reminder (iptv_manager/schedule/list),
 * by day, with Cancel (iptv_manager/schedule/remove). */
class ScheduledView {
  constructor(panel, root) {
    this.panel = panel;
    this.root = root;
    this.list = root.querySelector(".slist");
    this.msg = root.querySelector(".smsg");
    this.entries = null;
    this.tvs = [];
    this.kind = "";
    this.tv = "";
    this.going = new Set();
    this.visible = false;
    this.timer = null;
    root.querySelector(".skindsel").addEventListener("change", (ev) => { this.kind = ev.target.value; this.paint(); });
    root.querySelector(".stvsel").addEventListener("change", (ev) => { this.tv = ev.target.value; this.paint(); });
    root.querySelector(".scancelall").addEventListener("click", () => this.cancelAll());
    this.follows = [];
    this.groups = [];
    this.followMax = 20;
    this.fq = (sel) => root.querySelector(sel);
    this.fq(".fkind").addEventListener("change", () => this.paintFollowForm());
    this.fq(".fgo").addEventListener("click", () => this.follow());
    this.fq(".fteam").addEventListener("keydown", (ev) => { if (ev.key === "Enter") this.follow(); });
    this.fq(".fmin").addEventListener("input", (ev) => { ev.target.value = ev.target.value.replace(/\D/g, ""); });
    this.fq(".flist").addEventListener("click", (ev) => {
      const b = ev.target.closest("button[data-fid]");
      if (b) this.unfollow(b.dataset.fid);
    });
    this.list.addEventListener("click", (ev) => {
      const b = ev.target.closest("button[data-id]");
      if (b) this.cancel([b.dataset.id]);
    });
  }

  get hass() { return this.panel._hass; }

  show() {
    this.visible = true;
    this.refresh();
    clearInterval(this.timer);
    this.timer = setInterval(() => this.refresh(), SCHED_POLL_MS);
  }

  hide() {
    this.visible = false;
    clearInterval(this.timer);
    this.timer = null;
  }

  async refresh() {
    if (!this.hass) return;
    try {
      const res = await this.hass.callWS({ type: "iptv_manager/schedule/list" });
      this.entries = res.entries || [];
      this.tvs = res.tvs || [];
      this.follows = res.follows || [];
      this.groups = res.tv_groups || [];
      if (res.follow_max) this.followMax = res.follow_max;
      this.paintTvs();
      this.paint();
      this.paintFollowForm();
      this.paintFollows();
    } catch (err) {
      if (this.entries === null) this.list.innerHTML = `<div class="empty">${esc((err && err.message) || "Couldn't load what's scheduled.")}</div>`;
      else this.say((err && err.message) || "Couldn't refresh.", true);
    }
  }

  say(text, error = false) {
    this.msg.textContent = text;
    this.msg.classList.toggle("error", error);
  }

  paintTvs() {
    const sel = this.root.querySelector(".stvsel");
    if (this.tv && !this.tvs.some((t) => t.player === this.tv)) this.tv = "";
    sel.innerHTML = '<option value="">All TVs</option>'
      + this.tvs.map((t) => `<option value="${esc(t.player)}">${esc(t.name)}</option>`).join("");
    sel.value = this.tv;
    sel.hidden = this.tvs.length < 2;
  }

  shown() {
    return (this.entries || []).filter((e) => (!this.kind || e.kind === this.kind)
      && (!this.tv || (e.players || [e.player]).includes(this.tv)));
  }

  paint() {
    if (!this.visible || this.entries === null) return;
    const rows = this.shown();
    const all = this.root.querySelector(".scancelall");
    const live = rows.filter((e) => !this.going.has(e.id));
    all.disabled = !live.length;
    all.textContent = live.length > 1 ? `Cancel all ${live.length} shown` : "Cancel all shown";
    if (!rows.length) {
      const what = this.kind === "tune" ? "No tunes at start" : this.kind === "remind" ? "No reminders" : "Nothing";
      const where = this.tv ? ` for ${(this.tvs.find((t) => t.player === this.tv) || {}).name || "this TV"}` : "";
      this.list.innerHTML = `<div class="empty">${esc(what + where)} set.</div>`;
      return;
    }
    let html = "";
    let day = null;
    const now = Date.now();
    for (const e of rows) {
      const label = dayLabel(e.start * 1000, now);
      if (label !== day) {
        html += `<div class="divider">${esc(label)}</div>`;
        day = label;
      }
      html += this.rowHtml(e, now);
    }
    this.list.innerHTML = html;
  }

  rowHtml(e, now) {
    const remind = e.kind === "remind";
    const number = e.number !== null && e.number !== undefined ? ` #${e.number}` : "";
    const on = e.start * 1000 <= now ? '<span class="muted">started</span>' : `<span class="muted">${esc(fromNow(e.start * 1000, now))}</span>`;
    const by = !e.set_by ? "a voice speaker" : e.mine ? "you" : e.set_by;
    const how = e.follow ? ` (following ${esc(e.follow)})` : e.set_by && e.source === "voice" ? " by voice" : "";
    const info = remind
      ? `${e.before ? `${e.before} min before` : "When it starts"}, for ${esc(by)}${how} \u00B7 Play button: ${esc(e.target_name)}`
      : `${esc(e.target_name)} \u00B7 set by ${esc(by)}${how}`;
    return `<div class="srow${this.going.has(e.id) ? " going" : ""}">
      <div class="stime">${esc(clockText(e.start * 1000))}${on}</div>
      <div>
        <div class="stitle"><span class="skind ${remind ? "remind" : "tune"}">${remind ? "\uD83D\uDD14 Reminder" : "\u23F0 Tune at start"}</span>${esc(e.title)}</div>
        <div class="sinfo">${esc(e.channel)}${number}${e.playlist ? " \u00B7 " + esc(e.playlist) : ""}</div>
        <div class="sinfo">${info}</div>
      </div>
      <div><button data-id="${esc(e.id)}"${this.going.has(e.id) ? " disabled" : ""}>Cancel</button></div>
    </div>`;
  }

  async cancel(ids) {
    ids = ids.filter((id) => !this.going.has(id));
    if (!ids.length) return;
    ids.forEach((id) => this.going.add(id));
    this.paint();
    let failed = 0;
    let error = "";
    for (const id of ids) {
      try {
        await this.hass.callWS({ type: "iptv_manager/schedule/remove", schedule_id: id });
        this.entries = (this.entries || []).filter((e) => e.id !== id);
      } catch (err) {
        failed++;
        error = (err && err.message) || "That didn't work.";
      }
      this.going.delete(id);
    }
    if (failed) this.say(failed === ids.length && ids.length === 1 ? error : `${failed} of ${ids.length} couldn't be cancelled: ${error}`, true);
    else this.say(ids.length === 1 ? "Cancelled." : `Cancelled ${ids.length}.`);
    this.paint();
    this.refresh();
  }

  paintFollowForm() {
    const sel = this.fq(".ftv");
    const tune = this.fq(".fkind").value === "tune";
    const was = sel.value;
    const tvs = this.tvs.map((t) => `<option value="${esc(t.player)}">${esc(t.name)}</option>`).join("");
    const groups = tune && this.groups.length
      ? `<optgroup label="TV groups">${this.groups.map((g) => `<option value="g:${esc(g.id)}">${esc(g.name)}</option>`).join("")}</optgroup>`
      : "";
    sel.innerHTML = groups ? `<optgroup label="TVs">${tvs}</optgroup>${groups}` : tvs;
    if ([...sel.options].some((o) => o.value === was)) sel.value = was;
    // a reminder goes to the person; the TV is only its Play button's
    sel.title = tune ? "The TV (or TV group) to put the games on" : "The TV the reminder's Play button uses";
    sel.hidden = !tune && this.tvs.length < 2;
    this.fq(".fminl").hidden = tune;
    this.fq(".fgo").disabled = this.busy || this.follows.length >= this.followMax || !this.tvs.length;
  }

  paintFollows() {
    const list = this.fq(".flist");
    if (!this.follows.length) {
      list.innerHTML = '<div class="empty">No teams followed.</div>';
      return;
    }
    const now = Date.now();
    list.innerHTML = this.follows.map((f) => {
      const by = !f.set_by ? "a voice speaker" : f.mine ? "you" : f.set_by;
      const how = f.kind === "remind"
        ? `\uD83D\uDD14 Reminders for ${esc(by)}, ${f.before ? `${f.before} min before` : "when it starts"}`
        : `\u23F0 Put on ${esc(f.target_name)} at the start \u00B7 set by ${esc(by)}`;
      const n = f.next;
      const next = n
        ? `Next: ${esc(n.title)}, ${esc(dayLabel(n.start * 1000, now))} ${esc(clockText(n.start * 1000))} on ${esc(n.channel)}${f.waiting > 1 ? ` (+${f.waiting - 1} more)` : ""}`
        : "No live game in the guide yet";
      const going = this.going.has("f:" + f.id);
      return `<div class="frow${going ? " going" : ""}">
        <div><div class="fteamname">${esc(f.team)}</div><div class="sinfo">${how}</div><div class="sinfo">${next}</div></div>
        <div><button data-fid="${esc(f.id)}"${going ? " disabled" : ""}>Stop following</button></div>
      </div>`;
    }).join("");
  }

  async follow() {
    const team = this.fq(".fteam").value.trim();
    if (!team) { this.fsay("Type a team first.", true); this.fq(".fteam").focus(); return; }
    if (this.busy) return;
    const kind = this.fq(".fkind").value;
    const where = this.fq(".ftv").value || (this.tvs[0] || {}).player;
    const msg = { type: "iptv_manager/follow/add", team, kind };
    if (where && where.startsWith("g:")) {
      const g = this.groups.find((x) => x.id === where.slice(2));
      msg.tv_group = where.slice(2);
      msg.player = (this.tvs[0] || {}).player;
      if (!g) return;
    } else msg.player = where;
    if (kind === "remind") msg.before = Math.min(120, parseInt(this.fq(".fmin").value || "5", 10) || 0);
    this.busy = true;
    this.paintFollowForm();
    this.fsay("Following " + team + "...");
    try {
      const res = await this.hass.callWS(msg);
      this.fq(".fteam").value = "";
      this.fsay(res.next
        ? `Following ${res.team}. Next live game: ${res.next.title}, ${dayLabel(res.next.start * 1000, Date.now())} ${clockText(res.next.start * 1000)}.`
        : `Following ${res.team}. No live game in the guide yet; it's checked every 30 minutes.`);
    } catch (err) {
      this.fsay((err && err.message) || "That didn't work.", true);
    }
    this.busy = false;
    this.paintFollowForm();
    this.refresh();
  }

  async unfollow(id) {
    const f = this.follows.find((x) => x.id === id);
    if (!f || this.going.has("f:" + id)) return;
    const waiting = f.waiting ? ` Its ${f.waiting === 1 ? "waiting game is" : f.waiting + " waiting games are"} cancelled too.` : "";
    if (!window.confirm(`Stop following ${f.team}?${waiting}`)) return;
    this.going.add("f:" + id);
    this.paintFollows();
    try {
      await this.hass.callWS({ type: "iptv_manager/follow/remove", follow_id: id });
      this.follows = this.follows.filter((x) => x.id !== id);
      this.fsay(`Stopped following ${f.team}.`);
    } catch (err) {
      this.fsay((err && err.message) || "That didn't work.", true);
    }
    this.going.delete("f:" + id);
    this.paintFollows();
    this.refresh();
  }

  fsay(text, error = false) {
    const m = this.fq(".fmsg");
    m.textContent = text;
    m.classList.toggle("error", error);
  }

  cancelAll() {
    const ids = this.shown().filter((e) => !this.going.has(e.id)).map((e) => e.id);
    if (!ids.length) return;
    const what = ids.length === 1 ? "this one" : `all ${ids.length}`;
    if (!window.confirm(`Cancel ${what}? This can't be undone.`)) return;
    this.cancel(ids);
  }
}

function clockText(ms) {
  return new Date(ms).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

function dayLabel(ms, now) {
  const d = new Date(ms);
  const start = (t) => { const x = new Date(t); x.setHours(0, 0, 0, 0); return x.getTime(); };
  const days = Math.round((start(ms) - start(now)) / 86400000);
  if (days === 0) return "Today";
  if (days === 1) return "Tomorrow";
  if (days === -1) return "Yesterday";
  return d.toLocaleDateString([], { weekday: "long", month: "short", day: "numeric" });
}

function fromNow(ms, now) {
  const mins = Math.max(0, Math.round((ms - now) / 60000));
  if (mins < 1) return "now";
  if (mins < 60) return `in ${mins} min`;
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return `in ${h} h${m ? ` ${m} min` : ""}`;
}

class TVsView {
  constructor(panel, root) {
    this.panel = panel;
    this.root = root;
    this.grid = root.querySelector(".tvgrid");
    this.tvs = [];
    this.entryId = null;
    this.timer = null;
    this.visible = false;
    this.msgs = {};      // player -> [text, error]
    this.results = {};   // player -> search results
    this.queries = {};   // player -> search text
    this.searchTimers = {};
    this.grid.addEventListener("click", (ev) => this._onClick(ev));
    this.grid.addEventListener("change", (ev) => this._onChange(ev));
    this.grid.addEventListener("input", (ev) => this._onInput(ev));
  }

  get hass() { return this.panel._hass; }

  show() {
    this.visible = true;
    this.refresh();
    clearInterval(this.timer);
    this.timer = setInterval(() => this.refresh(), TV_POLL_MS);
  }

  hide() {
    this.visible = false;
    clearInterval(this.timer);
    this.timer = null;
  }

  async refresh() {
    try {
      const res = await this.hass.callWS({ type: "iptv_manager/tvs" });
      this.tvs = res.tvs || [];
      this.entryId = res.entry_id;
      this.paint();
    } catch (err) {
      if (!this.tvs.length) this.grid.innerHTML = `<div class="card empty">${esc((err && err.message) || "Couldn't load the TVs.")}</div>`;
    }
  }

  _tv(player) { return this.tvs.find((t) => t.player === player); }

  _card(player) { return Array.from(this.grid.querySelectorAll(".tvcard")).find((c) => c.dataset.p === player); }

  _say(player, text, error = false) {
    this.msgs[player] = [text, error];
    const card = this._card(player);
    const el = card && card.querySelector(".tvmsg");
    if (el) { el.textContent = text; el.classList.toggle("error", error); }
  }

  async _act(player, service, data, doing) {
    this._say(player, doing);
    try {
      await this.hass.callService("iptv_manager", service, { entity_id: player, ...data });
      this._say(player, "Done.");
    } catch (err) {
      this._say(player, (err && err.message) || "That didn't work.", true);
    }
    this.refresh();
    setTimeout(() => this.refresh(), 4000);
  }

  _onClick(ev) {
    const b = ev.target.closest("button[data-act]");
    if (!b) return;
    const card = b.closest(".tvcard");
    const player = card.dataset.p;
    const tv = this._tv(player);
    if (!tv) return;
    const act = b.dataset.act;
    if (act === "last") this._act(player, "last_channel", {}, "Going back to the last channel...");
    else if (act === "up") this._act(player, "next_channel", {}, "Channel up...");
    else if (act === "down") this._act(player, "previous_channel", {}, "Channel down...");
    else if (act === "useapp") this._act(player, "set_active_playlist", { playlist: b.dataset.pl }, "Switching playlist...");
    else if (act === "play") {
      const ch = (this.results[player] || [])[Number(b.dataset.i)];
      if (!ch) return;
      this.results[player] = [];
      this.queries[player] = "";
      this._act(player, "play_channel", { channel: String(ch.number), playlist: tv.playlist_id }, `Tuning ${ch.name}...`);
      this.paint();
    }
  }

  _onChange(ev) {
    if (!ev.target.matches("select.tvpl")) return;
    const player = ev.target.closest(".tvcard").dataset.p;
    this._act(player, "set_active_playlist", { playlist: ev.target.value }, "Switching playlist...");
  }

  _onInput(ev) {
    if (!ev.target.matches(".tvfind input")) return;
    const player = ev.target.closest(".tvcard").dataset.p;
    const query = ev.target.value;
    this.queries[player] = query;
    clearTimeout(this.searchTimers[player]);
    if (!query.trim()) {
      this.results[player] = [];
      this._paintResults(player);
      return;
    }
    this.searchTimers[player] = setTimeout(() => this._search(player, query.trim()), 250);
  }

  async _search(player, query) {
    const tv = this._tv(player);
    if (!tv || !tv.playlist_id) return;
    try {
      const res = await this.hass.callWS({ type: "iptv_manager/favorites/search", playlist_id: tv.playlist_id, query, limit: 8 });
      if (this.queries[player] && this.queries[player].trim() !== query) return;
      this.results[player] = res.channels || [];
      this._paintResults(player);
    } catch (err) {
      this._say(player, (err && err.message) || "Search failed.", true);
    }
  }

  _paintResults(player) {
    const card = this._card(player);
    const box = card && card.querySelector(".tvresults");
    if (box) box.innerHTML = this._resultsHtml(player);
  }

  _resultsHtml(player) {
    const list = this.results[player] || [];
    if (!list.length) return (this.queries[player] || "").trim() ? '<div class="tvmsg">No channels match.</div>' : "";
    return list.map((ch, i) => `<div class="tvres">
        <div class="fnum">${ch.number}</div>
        <div class="fname">${esc(ch.name)}${ch.hidden ? '<span class="badge">Hidden category</span>' : ""}</div>
        <div><button data-act="play" data-i="${i}">Play</button></div>
      </div>`).join("");
  }

  paint() {
    if (!this.visible) return;
    if (!this.tvs.length) {
      this.grid.innerHTML = '<div class="card empty">Add a TV to IPTV Manager first.</div>';
      return;
    }
    // Keep focus and typing in a search box across repaints.
    const active = this.panel.shadowRoot.activeElement;
    const focused = active && active.closest && active.closest(".tvcard") && active.matches(".tvfind input")
      ? active.closest(".tvcard").dataset.p : null;
    const caret = focused ? active.selectionStart : null;
    this.grid.innerHTML = this.tvs.map((tv) => this._cardHtml(tv)).join("");
    if (focused) {
      const card = this._card(focused);
      const input = card && card.querySelector(".tvfind input");
      if (input) { input.focus(); try { input.setSelectionRange(caret, caret); } catch (e) { /* ok */ } }
    }
  }

  _cardHtml(tv) {
    const st = tv.state;
    const off = st === "off" || st === "standby";
    const bad = st === "unavailable" || st === "unknown";
    const dot = bad ? "bad" : off ? "" : "on";
    let stateText = bad ? "Unavailable" : off ? "Off" : "On";
    if (!off && !bad && tv.screen === "app" && tv.other_app) stateText += ` \u00b7 ${tv.other_app} in front`;
    else if (!off && !bad && tv.app_name) stateText += ` \u00b7 ${tv.app_name}`;
    if (tv.tuning) stateText += " \u00b7 changing channel...";
    const np = tv.now_playing;
    const playing = np
      ? `${esc(np.name)} <span class="muted">#${np.number}${np.group ? " \u00b7 " + esc(np.group) : ""}</span>`
      : '<span class="muted">Channel not known yet (shows after the next channel change)</span>';
    const pls = tv.playlists.length > 1
      ? `<label title="The playlist IPTV Manager uses for this TV's channel numbers. It must match the playlist loaded in the TV's app.">IPTV Manager playlist: <select class="tvpl">${tv.playlists.map((p) => `<option value="${esc(p.id)}"${p.id === tv.playlist_id ? " selected" : ""}>${esc(p.title)}</option>`).join("")}</select></label>`
      : `<span>IPTV Manager playlist: ${esc((tv.playlists[0] || {}).title || "none")}</span>`;
    const appName = tv.app_name || "The app";
    const cur = tv.playlists.find((p) => p.id === tv.playlist_id);
    const mismatch = tv.playlist_mismatch && tv.app_playlist
      ? `<div class="tvwarn">${esc(appName)} last played from <b>${esc(tv.app_playlist.title)}</b>, but IPTV Manager uses `
        + `<b>${esc((cur || {}).title || "another playlist")}</b> for this TV, so channels it tunes may not match. `
        + `<button data-act="useapp" data-pl="${esc(tv.app_playlist.id)}">Use ${esc(tv.app_playlist.title)}</button></div>`
      : "";
    const check = tv.last_tune_check;
    const warn = check && !/confirmed/.test(check);
    const msg = this.msgs[tv.player] || ["", false];
    const settings = this.entryId ? `/config/integrations/integration/iptv_manager` : "";
    return `<div class="card tvcard" data-p="${esc(tv.player)}">
      <div class="tvtop"><span class="dot ${dot}"></span><div class="tvname">${esc(tv.name)}</div></div>
      <div class="tvstate">${esc(stateText)}</div>
      <div class="tvplay">${playing}</div>
      <div class="tvline">
        <span>App: ${esc(tv.app_name || "none (stream to the player)")}</span>
        ${pls}
        <span>Follow app: ${tv.follows_app ? "on" : "off"}${tv.follows_app && tv.playlists.length > 1 ? ` \u00b7 app's playlist: ${tv.follows_app_playlist ? "followed" : "not followed"}` : ""}</span>
      </div>
      ${mismatch}
      ${check ? `<div class="tvcheck${warn ? " warn" : ""}">Last tune check: ${esc(check)}</div>` : ""}
      <div class="tvline muted">
        <span class="muted">Watched today: ${minutes(tv.watch_seconds_today || 0)}</span>
        <span class="muted">${tv.favorites} favorite${tv.favorites === 1 ? "" : "s"}</span>
        ${tv.groups.length ? `<span class="muted">TV groups: ${esc(tv.groups.join(", "))}</span>` : ""}
      </div>
      <div class="tvfind"><input type="search" placeholder="Play a channel: name or number" autocomplete="off"
        value="${esc(this.queries[tv.player] || "")}"></div>
      <div class="tvresults">${this._resultsHtml(tv.player)}</div>
      <div class="tvbtns">
        <button data-act="last" ${tv.last_channel ? `title="Back to ${esc(tv.last_channel.name)}"` : "disabled"}>Last channel</button>
        <button data-act="down" title="Previous channel in the TV's category">Ch &minus;</button>
        <button data-act="up" title="Next channel in the TV's category">Ch +</button>
        <span class="grow"></span>
        ${settings ? `<a href="${settings}" title="Change this TV's settings (app, playlists, wake-up ...)">Settings</a>` : ""}
      </div>
      <div class="tvmsg${msg[1] ? " error" : ""}">${esc(msg[0])}</div>
    </div>`;
  }
}

if (!customElements.get("iptv-manager-panel")) {
  customElements.define("iptv-manager-panel", IPTVManagerPanel);
}
window.IPTV_MANAGER_PANEL_VERSION = PANEL_VERSION;
