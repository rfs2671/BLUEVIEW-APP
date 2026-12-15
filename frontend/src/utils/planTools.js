/**
 * Project -> Takeoff & Model: the rules and the words for the screen
 * (app/projects/[id]/plan-tools.jsx).
 *
 * THREE PARTS, ONE SCREEN: the takeoff workbook, the 3D model, and the clash
 * list. The routes behind the last two are built by other lanes; this file
 * codes to the contract written in the SHIP brief:
 *
 *   GET /api/projects/{id}/plan-model3d
 *     { status: 'ready'|'not_ready', reason, tracks: [{ track: 'filed'|'post_co',
 *       label, url, elements: {kind: n}, refused: [{what, why}], heights_basis }] }
 *   GET /api/projects/{id}/plan-clash
 *     { status, reason, summary: {flags, within_tolerance},
 *       items: [{ id, level, track, a, b, where, status: 'flag'|'within_tolerance', note }],
 *       not_checked: [{what, why}] }
 *
 * THE WORDS ARE PART OF THE RULE. A clash item is "flag for engineer review" or
 * "within drawing tolerance, verify on site" - never pass, never fail. A line
 * the takeoff could not prove is "not verified - refused", with its reason.
 * Nothing on this screen says "100%" or "verified" without saying what was
 * checked, and the two drawing sets (the filed set and the owner's set) are
 * never added together or silently chosen between: every list and every model
 * is named by the set it came from.
 *
 * WHO MAY SEE IT is the server's rule on takeoff.xlsx, plan-glyphs/status and
 * plan-glyphs/run: all three carry get_admin_user, so a company admin, the
 * platform operator, or a PM whose permission level is "Same as admin". A PM on
 * "Assigned jobs only" is REFUSED by the server and is therefore not shown the
 * entry. Hiding the entry is a courtesy; the gate is the endpoint.
 */

import { isOfflineError } from './offlineState';

// ── who ──────────────────────────────────────────────────────────────────────

/**
 * Who sees Takeoff & Model (Roy, 2026-12-14: "admins only, and admin-permission
 * accounts like PM and SM, not super, CP"). Admin, the operator, and a Site
 * Manager / PM at EITHER access level; the server's gate is
 * get_project_admin_user + require_project_access, so a PM on "Assigned jobs
 * only" reaches only his assigned projects. Superintendent and CP never.
 */
export function canUsePlanTools(user) {
  const u = user || {};
  if (u.is_platform_operator === true) return true;
  const role = String(u.role || '').trim().toLowerCase();
  return role === 'admin' || role === 'pm';
}

/**
 * Starting the plan reading is narrower: its route keeps get_admin_user
 * (admin, operator, full-access PM). A PM on assigned jobs sees the results
 * but not the button.
 */
export function canRunPlanReading(user) {
  const u = user || {};
  if (u.is_platform_operator === true) return true;
  const role = String(u.role || '').trim().toLowerCase();
  if (role === 'admin') return true;
  return role === 'pm' && u.pm_access === 'full';
}

// ── the two drawing sets ─────────────────────────────────────────────────────

export const TRACK_LABELS = {
  filed: 'Drawings filed with the city',
  post_co: 'Latest drawings (after changes)',
};

/** The two-option switch: the latest drawings come first and are the default. */
export const SET_CHOICES = [
  { track: 'post_co', label: 'Latest drawings' },
  { track: 'filed', label: 'City-filed drawings' },
];

export function trackLabel(track, serverLabel) {
  if (TRACK_LABELS[track]) return TRACK_LABELS[track];
  return String(serverLabel || track || 'Drawings');
}

/** The switch's options for the drawing sets that exist, latest first. */
export function setOptions(tracks) {
  const have = new Set(tracks || []);
  return SET_CHOICES.filter((c) => have.has(c.track));
}

/** Latest drawings when there are any; else the first set there is; else null. */
export function defaultSet(tracks) {
  const opts = setOptions(tracks);
  if (opts.length) return opts[0].track;
  return (tracks && tracks[0]) || null;
}

function cleanTracks(list) {
  const seen = new Set();
  const out = [];
  for (const t of Array.isArray(list) ? list : []) {
    const track = t && typeof t.track === 'string' ? t.track : null;
    if (!track || seen.has(track)) continue;
    seen.add(track);
    out.push({
      track,
      madeOn: madeOnIso(t),
      label: trackLabel(track, t.label),
      url: typeof t.url === 'string' ? t.url : null,
      elements: t.elements && typeof t.elements === 'object' ? t.elements : {},
      refused: cleanReasons(t.refused),
      heightsBasis: typeof t.heights_basis === 'string' ? t.heights_basis : '',
    });
  }
  // The latest drawings first: they are the ones shown unless somebody switches.
  out.sort((a, b) => (a.track === 'post_co' ? 0 : 1) - (b.track === 'post_co' ? 0 : 1));
  return out;
}

function cleanReasons(list) {
  return (Array.isArray(list) ? list : [])
    .filter((r) => r && (r.what || r.why))
    .map((r) => ({ what: String(r.what || ''), why: String(r.why || '') }));
}

// ── reading a server answer ──────────────────────────────────────────────────

const UNREADABLE = 'The server sent an answer this version of the app cannot read.';

/** { status: 'ready'|'not_ready', reason, tracks }. Anything else is "not ready". */
export function normalizeModel(body) {
  const b = body && typeof body === 'object' ? body : {};
  const tracks = cleanTracks(b.tracks);
  if (b.status === 'ready' && tracks.some((t) => t.url)) {
    return { status: 'ready', reason: null, madeOn: madeOnIso(b), tracks: tracks.filter((t) => t.url) };
  }
  if (b.status === 'ready') {
    return { status: 'not_ready', reason: 'The model has no file yet.', tracks: [] };
  }
  if (b.status === 'not_ready') {
    return { status: 'not_ready', reason: b.reason ? String(b.reason) : null, tracks: [] };
  }
  return { status: 'not_ready', reason: UNREADABLE, tracks: [] };
}

export const CLASH_STATUS = { flag: 'flag', withinTolerance: 'within_tolerance' };

/**
 * An item with a status this app does not know is kept as a FLAG: the cautious
 * reading of something unread is that an engineer should look at it.
 */
export function normalizeClash(body) {
  const b = body && typeof body === 'object' ? body : {};
  if (b.status === 'not_ready') {
    // NOT READY SHOWS NO LIST, even if the server sent items: an old list must never read as current.
    return { status: 'not_ready', reason: b.reason ? String(b.reason) : null, computedAt: null,
             summary: null, items: [], inconsistencies: [], notChecked: cleanReasons(b.not_checked) };
  }
  if (b.status !== 'ready') {
    return { status: 'not_ready', reason: UNREADABLE, computedAt: null, summary: null, items: [], inconsistencies: [], notChecked: [] };
  }
  const items = (Array.isArray(b.items) ? b.items : [])
    .filter((i) => i && typeof i === 'object')
    .map((i, n) => ({
      id: String(i.id != null ? i.id : `item-${n}`),
      level: i.level == null || i.level === '' ? null : String(i.level),
      track: typeof i.track === 'string' ? i.track : null,
      a: String(i.a || ''),
      b: String(i.b || ''),
      where: String(i.where || ''),
      status: i.status === CLASH_STATUS.withinTolerance ? CLASH_STATUS.withinTolerance : CLASH_STATUS.flag,
      note: String(i.note || ''),
      overlapIn: Number.isFinite(Number(i.overlap_in)) && i.overlap_in !== null && i.overlap_in !== '' ? Number(i.overlap_in) : null,
      sheets: Array.isArray(i.sheets) ? i.sheets.map(String).filter(Boolean) : (i.sheets ? [String(i.sheets)] : []),
      basis: String(i.pair_basis || ''),
    }));
  const s = b.summary && typeof b.summary === 'object' ? b.summary : {};
  return {
    status: 'ready',
    reason: null,
    computedAt: madeOnIso(b),
    summary: { flags: Number(s.flags) || 0, withinTolerance: Number(s.within_tolerance) || 0,
               sensitivity: typeof s.sensitivity === 'string' ? s.sensitivity : '' },
    items,
    inconsistencies: (Array.isArray(b.inconsistencies) ? b.inconsistencies : [])
      .filter((i) => i && typeof i === 'object')
      .map((i, n) => ({ id: String(i.id != null ? i.id : `inc-${n}`),
        level: i.level == null || i.level === '' ? null : String(i.level),
        track: typeof i.track === 'string' ? i.track : null,
        where: String(i.where || ''), note: String(i.note || '') })),
    notChecked: cleanReasons(b.not_checked),
  };
}

/** The date a list or model was made: computed_at, or made_at / built_at. ISO string or null. */
export function madeOnIso(o) {
  const v = o && (o.computed_at || o.made_at || o.built_at);
  return v && !Number.isNaN(new Date(v).getTime()) ? String(v) : null;
}

// ── the words ────────────────────────────────────────────────────────────────

export function clashStatusLabel(status) {
  return status === CLASH_STATUS.withinTolerance ? 'Probably fine, check on site' : 'Ask the engineer';
}

/** Words an app user should never read, swapped for plain ones in text the server wrote. */
const SCRUBS = [
  [/\bsheet[- ]pairs?\b/gi, 'pair of drawings'],
  [/\bpost-CO\b/gi, 'latest'],
  [/\bresiduals?\b/gi, 'gap'],
  [/\bsigma\b/gi, 'margin'],
  [/\bsensitivity\b/gi, 'margin'],
  [/\bregist(?:ration|ered|er)\b/gi, 'lined up'],
  [/\btolerances?\b/gi, 'margin'],
  [/\bun-?verified\b/gi, 'not checked'],
  [/\bverified\b/gi, 'checked'],
  [/\brefused\b/gi, 'left out'],
  [/\bmodell?ed\b/gi, 'drawn'],
  [/\binconsisten(?:cy|cies|t)\b/gi, 'disagreement'],
  [/\bglyphs?\b/gi, 'symbol'],
  [/\btracks?\b/gi, 'set'],
  [/\bfiled set\b/gi, 'city-filed drawings'],
];

/** Plain words for text that came from the server. */
export function plain(text) {
  let t = String(text == null ? '' : text);
  for (const [re, to] of SCRUBS) t = t.replace(re, to);
  return t;
}

/** The first sentence of a reason, cut short, in plain words. */
export function shortReason(reason, max = 70) {
  const t = plain(reason).replace(/\s+/g, ' ').trim();
  if (!t) return '';
  const first = t.split(/(?<=[.!?])\s/)[0].replace(/\.$/, '');
  if (first.length <= max) return first;
  const cut = first.slice(0, max - 1);
  const atWord = cut.includes(' ') ? cut.slice(0, cut.lastIndexOf(' ')) : cut;
  return `${atWord.replace(/[\s,;:-]+$/, '')}\u2026`;
}

/** The whole reason, in plain words, for the card's Details; '' when the short line already says it all. */
export function fullReason(reason) {
  const t = plain(reason).replace(/\s+/g, ' ').trim();
  return t && t.replace(/\.$/, '') !== shortReason(reason) ? t : '';
}

/** "Moving any wall 1 in would change 3 of the 24 items listed." -> "3 of these 24 depend on less than an inch. Check those on site." */
export function marginLine(sensitivity) {
  const t = String(sensitivity == null ? '' : sensitivity);
  const m = t.match(/change\s+(\d+)\s+of\s+(?:the\s+)?(\d+)/i);
  if (m) return `${m[1]} of these ${m[2]} depend on less than an inch. Check those on site.`;
  return plain(t).trim();
}

/** 3.5 -> "3 1/2 in", 18 -> "1 ft 6 in", 12 -> "1 ft". Feet and inches, to the nearest half inch. */
export function lengthWords(inches) {
  const n = inches == null || inches === '' ? NaN : Number(inches);
  if (!Number.isFinite(n) || n < 0) return '';
  const half = Math.round(n * 2) / 2;
  const ft = Math.floor(half / 12);
  const inch = half - ft * 12;
  const frac = (x) => { const w = Math.floor(x); return `${w ? w : ''}${x % 1 ? `${w ? ' ' : ''}1/2` : ''}` || '0'; };
  if (ft === 0) return `${frac(inch)} in`;
  return inch === 0 ? `${ft} ft` : `${ft} ft ${frac(inch)} in`;
}

/** 'FLOOR_2' -> 'Floor 2', 'MEZZANINE' -> 'Mezzanine', '3' -> 'Level 3'. */
export function levelLabel(level) {
  if (level == null || level === '') return 'No level';
  const s = String(level).trim();
  if (/^\d+$/.test(s)) return `Level ${s}`;
  const t = s.replace(/[_-]+/g, ' ').toLowerCase();
  return t.charAt(0).toUpperCase() + t.slice(1);
}

function levelRank(level) {
  const s = String(level || '').toUpperCase();
  const m = s.match(/(-?\d+)/);
  if (/BELOW|BASEMENT|CELLAR/.test(s)) return -100 + (m ? Number(m[1]) : 0);
  if (/ROOF|BULKHEAD/.test(s)) return 1000;
  if (/MEZZ/.test(s)) return m ? Number(m[1]) + 0.5 : 1.5;   // unnumbered: the usual place, above the first floor
  if (m) return Number(m[1]);
  return 500;
}

/** Levels lowest first (basement ... floors ... mezzanine ... roof). */
export function sortLevels(levels) {
  return [...levels].sort((a, b) => levelRank(a) - levelRank(b) || String(a).localeCompare(String(b)));
}

/** The drawing sets present in a clash answer, filed first. */
export function clashTracks(items) {
  const set = new Set();
  for (const i of items || []) if (i && i.track) set.add(i.track);
  return [...set].sort((a, b) => (a === 'filed' ? 0 : 1) - (b === 'filed' ? 0 : 1));
}

/**
 * The items for one drawing set and (optionally) one level. A set is always
 * chosen: the two sets are never listed together.
 */
export function filterClash(items, { track, level } = {}) {
  return (items || []).filter((i) => (!track || i.track === track)
    && (!level || i.level === level));
}

export function countClash(items) {
  let flags = 0;
  let within = 0;
  for (const i of items || []) {
    if (i.status === CLASH_STATUS.withinTolerance) within += 1; else flags += 1;
  }
  return { flags, withinTolerance: within };
}

function plural(n, one, many) {
  return `${n} ${n === 1 ? one : many}`;
}

/** "8 to check" / "Nothing to check". */
export function toCheckLine(flags) {
  return flags > 0 ? `${flags} to check` : 'Nothing to check';
}

/** Where an item is, in words: its floor and the place, without the drawing sheet (that is a detail). */
export function whereWords(item) {
  const where = plain(item && item.where)
    .replace(/,?\s*\bsheets?\s+[A-Z0-9][A-Z0-9.\-]*/gi, '')
    .replace(/\s+/g, ' ').trim().replace(/^[,;\s]+|[,;\s]+$/g, '');
  return [levelLabel(item && item.level), where].filter(Boolean).join(', ');
}

/** "Duct D-1 meets Beam B-4". */
export function meetsLine(item) {
  const a = plain(item && item.a).trim();
  const b = plain(item && item.b).trim();
  if (a && b) return `${a} meets ${b}`;
  return a || b || 'Two things on the drawings meet';
}

/** The lines under an item's "Details" tap. Only what the server sent. */
export function itemDetails(item) {
  const rows = [];
  const i = item || {};
  if (i.where) rows.push({ label: 'Where', value: plain(i.where) });
  if (i.overlapIn != null) rows.push({ label: 'How far they overlap', value: lengthWords(i.overlapIn) });
  if (i.sheets && i.sheets.length) rows.push({ label: 'Drawings', value: i.sheets.join(', ') });
  if (i.basis) rows.push({ label: 'Based on', value: plain(i.basis) });
  if (i.note) rows.push({ label: 'Note', value: plain(i.note) });
  return rows;
}

/**
 * Items grouped by floor, lowest floor first; inside a floor the ones to check
 * come first. [{ level, label, items }]
 */
export function groupByFloor(items) {
  const by = new Map();
  for (const it of items || []) {
    const key = it.level == null ? '' : it.level;
    if (!by.has(key)) by.set(key, []);
    by.get(key).push(it);
  }
  const keyed = [...by.keys()].filter((k) => k !== '');
  const order = sortLevels(keyed);
  if (by.has('')) order.push('');
  return order.map((k) => ({
    level: k === '' ? null : k,
    label: k === '' ? 'Floor not stated' : levelLabel(k),
    items: [...by.get(k)].sort((x, y) => (x.status === CLASH_STATUS.flag ? 0 : 1) - (y.status === CLASH_STATUS.flag ? 0 : 1)),
  }));
}

/** The whole-number rows of a floor group list, cut to `limit` items for paging. */
export function pageGroups(groups, limit) {
  let left = limit;
  const out = [];
  for (const g of groups) {
    if (left <= 0) break;
    out.push({ ...g, items: g.items.slice(0, left) });
    left -= g.items.length;
  }
  return out;
}

// ── the 3D model ─────────────────────────────────────────────────────────────

function humanize(s) {
  const t = String(s || '').replace(/[_-]+/g, ' ').trim();
  return t ? t.charAt(0).toUpperCase() + t.slice(1) : '';
}

// What a model part is called when somebody taps it.
const PART_NAMES = {
  wall: 'Wall', wall_stud_line: 'Wall', struct_post: 'Steel post', post: 'Post', column: 'Column',
  slab: 'Floor slab', floor: 'Floor', beam: 'Beam', joist: 'Floor joist', duct: 'Duct',
  plumbing_stack: 'Plumbing stack', sprinkler_pipe: 'Sprinkler pipe', pipe: 'Pipe',
  opening_frame: 'Opening', gusset_plate: 'Steel plate', door: 'Door', window: 'Window',
  stair: 'Stairs', roof: 'Roof',
};

/**
 * What a tapped part says about itself, in plain words: { name, where }.
 * The GLB nodes carry `extras` ({ class|kind, level, tag, ... }). A part this
 * list does not know is named from its own class, never invented.
 */
export function plainPart(extras) {
  const e = extras && typeof extras === 'object' ? extras : {};
  const key = String(e.kind || e.class || e.layer || '').trim().toLowerCase();
  const base = PART_NAMES[key] || humanize(plain(key)) || 'Part of the building';
  const tag = e.tag ? ` ${String(e.tag)}` : '';
  return { name: `${base}${tag}`, where: e.level == null || e.level === '' ? '' : levelLabel(e.level) };
}

// ── failures ─────────────────────────────────────────────────────────────────

/**
 * What a failed request means for a part of the screen:
 *   offline      the request never reached a server
 *   unavailable  404: the route is not on the server yet. NOT an error.
 *   forbidden    403: the server refuses this account
 *   failed       anything else, with a retry
 */
export function classifyFailure(error) {
  // A browser whose request never got an answer still hands axios a response object, with status 0.
  if (error && error.response && Number(error.response.status) > 0) {
    const status = error.response.status;
    if (status === 404) return { state: 'unavailable', status };
    if (status === 401 || status === 403) return { state: 'forbidden', status };
    return { state: 'failed', status: status || null };
  }
  const bare = error ? { code: error.code, message: error.message, request: error.request } : null;
  return { state: isOfflineError(bare) ? 'offline' : 'failed', status: null };
}

export const STATE_WORDS = {
  unavailable: 'Not ready yet: coming soon.',
  forbidden: 'Your account cannot open this. Ask an admin.',
  offline: 'You are offline. Connect to the internet and try again.',
  failed: 'Could not load this. Tap to try again.',
};

// ── the plan reading (plan-glyphs) ───────────────────────────────────────────

export const PLAN_READING_TAKES = 'about an hour';

function dateWords(iso) {
  const d = new Date(iso);
  if (!iso || Number.isNaN(d.getTime())) return null;
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
}

/** "Dec 15" (this year) or "Dec 15, 2025"; null when there is no usable date. `now` is for tests. */
export function shortDate(iso, now = new Date()) {
  const d = new Date(iso);
  if (!iso || Number.isNaN(d.getTime())) return null;
  const sameYear = d.getFullYear() === now.getFullYear();
  return d.toLocaleDateString('en-US', sameYear ? { month: 'short', day: 'numeric' }
    : { month: 'short', day: 'numeric', year: 'numeric' });
}

/**
 * GET .../plan-glyphs/status -> what the screen needs to know:
 *   { running, last_written_at, rows, reindex_in_flight,
 *     progress: { sheets_done, sheets_total, ... } | null,
 *     last_result: { result: 'ok'|'failed'|'aborted'|'unknown'|'running', ended_at, error, why } }
 * hasData: the drawings have been read at least once. updatedAt: when, as an ISO string.
 */
export function describePlanReading(status) {
  const s = status && typeof status === 'object' ? status : null;
  if (!s) return { known: false, running: false, hasData: false, updatedAt: null, failedLast: false, busyReindex: false, progressLine: '' };
  const lr = s.last_result && typeof s.last_result === 'object' ? s.last_result : {};
  const p = s.progress && typeof s.progress === 'object' ? s.progress : null;
  const done = Number(p && p.sheets_done);
  const total = Number(p && p.sheets_total);
  const stamp = lr.result === 'ok' && lr.ended_at ? lr.ended_at : (s.last_written_at || null);
  const hasData = lr.result === 'ok' || !!s.last_written_at || Number(s.rows) > 0;
  const busyReindex = !!(s.reindex_in_flight && (!Array.isArray(s.reindex_in_flight) || s.reindex_in_flight.length));
  return {
    known: true,
    running: !!s.running,
    hasData,
    updatedAt: hasData && stamp && !Number.isNaN(new Date(stamp).getTime()) ? String(stamp) : null,
    failedLast: !s.running && (lr.result === 'failed' || lr.result === 'aborted'),
    busyReindex,
    progressLine: s.running ? (total > 0 ? `Updating now: ${done || 0} of ${total} drawings done.` : 'Updating now.') : '',
  };
}

export const RUN_CONFIRM = {
  title: 'Update from the drawings?',
  message: `This reads all the drawings again. It takes ${PLAN_READING_TAKES}. You can leave this screen.`,
  details: [
    'Quantities, 3D and problems are made again from the new reading.',
    'Only one update can run at a time.',
  ],
  confirmLabel: 'Start the update',
  cancelLabel: 'Not now',
};

/** The server's answer to POST .../plan-glyphs/run, in words. */
export function runOutcome(body, error) {
  if (error) {
    const status = error.response && Number(error.response.status) > 0 ? error.response.status : 0;
    const detail = error.response && error.response.data && error.response.data.detail;
    if (!status) return { started: false, text: 'You are offline. The update did not start.' };
    if (status === 403 || status === 401) {
      return { started: false, text: 'Your account cannot start an update.' };
    }
    if (status === 409) {
      const reason = detail && typeof detail === 'object' ? detail.reason : null;
      return { started: false, text: reason ? plain(reason) : 'The drawings are being sorted. Try again later.' };
    }
    return { started: false, text: 'The update did not start. Try again.' };
  }
  if (body && body.started === true) return { started: true, text: `Update started. It takes ${PLAN_READING_TAKES}.` };
  const why = body && body.reason ? plain(body.reason) : null;
  return { started: false, text: why ? `Did not start: ${why}.` : 'The update did not start.' };
}

// ── the three cards ──────────────────────────────────────────────────────────

/**
 * What each big card says about itself. `load` is a part's load state
 * ('loading'|'ok'|'unavailable'|'forbidden'|'offline'|'failed'). Returns
 * { tone: 'wait'|'ready'|'none'|'stop', badge, note } - the badge is one short
 * sentence, the note is "Updated Dec 15" or ''.
 */
function notReady(reason) {
  const r = shortReason(reason);
  return r ? `Not ready yet: ${r}` : 'Not ready yet';
}

function detailOf(reason) {
  return fullReason(reason);
}

function loadBadge(load) {
  if (load === 'loading') return { tone: 'wait', badge: 'Checking...', note: '' };
  if (load === 'unavailable') return { tone: 'stop', badge: notReady('coming soon'), note: '' };
  if (load === 'offline') return { tone: 'stop', badge: 'You are offline', note: '' };
  if (load === 'forbidden') return { tone: 'stop', badge: 'Your account cannot open this', note: '' };
  return { tone: 'stop', badge: 'Could not load. Tap to try again.', note: '' };
}

export function quantitiesCard({ load, reading, height, heightLoad, now }) {
  if (load !== 'ok') {
    const b = loadBadge(load);
    // The status could not be read, but the workbook may still be there: leave the download open.
    return { ...b, canOpen: load !== 'loading' && load !== 'offline', needsHeight: false };
  }
  const r = reading || describePlanReading(null);
  const needsHeight = heightLoad === 'ok' && (!height || height.inches == null);
  if (r.running) return { tone: 'wait', badge: notReady('reading the drawings now'), note: '', canOpen: false, needsHeight: false };
  if (!r.hasData) {
    return { tone: 'stop', badge: notReady(r.failedLast ? 'the last reading did not finish' : 'drawings not read yet'),
             note: '', canOpen: false, needsHeight: false };
  }
  const when = shortDate(r.updatedAt, now);
  return { tone: 'ready', badge: 'Ready', note: when ? `Updated ${when}` : '', canOpen: true, needsHeight };
}

export function modelCard({ load, model, now }) {
  if (load !== 'ok' || !model) return { ...loadBadge(load), canOpen: load === 'failed' };
  if (model.status !== 'ready') return { tone: 'stop', badge: notReady(model.reason || 'drawings not read yet'), note: '', detail: detailOf(model.reason), canOpen: false };
  const dates = model.tracks.map((t) => t.madeOn).filter(Boolean).sort();
  const when = shortDate(model.madeOn || dates[dates.length - 1], now);
  return { tone: 'ready', badge: 'Ready', note: when ? `Updated ${when}` : '', canOpen: true };
}

/** `set`: the chosen drawing set; the count is for that set only. */
export function problemsCard({ load, clash, set, now }) {
  if (load !== 'ok' || !clash) return { ...loadBadge(load), canOpen: load === 'failed', count: 0 };
  if (clash.status !== 'ready') {
    return { tone: 'stop', badge: notReady(clash.reason || 'drawings not read yet'), note: '', detail: detailOf(clash.reason), canOpen: false, count: 0 };
  }
  const mine = filterClash(clash.items, { track: set });
  const { flags } = countClash(mine);
  const when = shortDate(clash.computedAt, now);
  const note = when ? `Updated ${when}` : '';
  if (mine.length === 0) return { tone: 'none', badge: 'None found', note, canOpen: true, count: 0 };
  return { tone: flags > 0 ? 'warn' : 'none', badge: toCheckLine(flags), note, canOpen: true, count: flags };
}

// ── the takeoff ──────────────────────────────────────────────────────────────

export function downloadErrorText(error) {
  const c = classifyFailure(error);
  if (c.state === 'unavailable') return 'The Excel list is not ready yet.';
  return STATE_WORDS[c.state] || STATE_WORDS.failed;
}

// ── floor to floor height (plan-settings) ────────────────────────────────────

export const FLOOR_MIN_IN = 72;
export const FLOOR_MAX_IN = 240;
export const FLOOR_HEIGHT_HELP = 'From one floor to the next floor, not ceiling height. We use it to work out square feet.';
export const FLOOR_RANGE_WORDS = "6'-0\" to 20'-0\"";

/** 120 -> 10'-0"; 126.5 -> 10'-6 1/2" is not needed: inches keep a decimal. */
export function formatFeetInches(inches) {
  const n = Number(inches);
  if (!Number.isFinite(n)) return '';
  const ft = Math.floor(n / 12);
  const inch = Math.round((n - ft * 12) * 100) / 100;
  return `${ft}'-${inch}"`;
}

/**
 * What a person typed -> { inches } or { error }. Accepts 10'-6", 10' 6", 10-6, 10ft 6in,
 * 10 (feet) and 126in. Blank is { inches: null }: the setting is cleared.
 */
export function parseFeetInches(text) {
  const t = String(text == null ? '' : text).trim().toLowerCase();
  if (!t) return { inches: null };
  let inches = null;
  let m = t.match(/^(\d+(?:\.\d+)?)\s*(?:in|")$/);
  if (m) inches = Number(m[1]);
  else {
    m = t.match(/^(\d+)\s*(?:'|ft)?\s*-?\s*(?:(\d+(?:\.\d+)?)\s*(?:"|in)?)?$/);
    if (m) inches = Number(m[1]) * 12 + (m[2] ? Number(m[2]) : 0);
  }
  if (inches == null || !Number.isFinite(inches)) {
    return { error: `Type feet and inches, like 10'-0". Allowed: ${FLOOR_RANGE_WORDS}.` };
  }
  if (inches < FLOOR_MIN_IN || inches > FLOOR_MAX_IN) {
    return { error: `The floor height must be between ${FLOOR_RANGE_WORDS}.` };
  }
  return { inches };
}

/** GET plan-settings -> what the section shows. */
export function describeFloorHeight(settings) {
  const s = settings && typeof settings === 'object' ? settings : {};
  const inches = Number.isFinite(Number(s.floor_to_floor_in)) && s.floor_to_floor_in !== null ? Number(s.floor_to_floor_in) : null;
  if (inches == null) {
    return { inches: null, value: '', line: 'Not set yet. Without it we can give feet, not square feet.' };
  }
  const who = s.confirmed_by ? String(s.confirmed_by) : null;
  const when = dateWords(s.confirmed_at);
  const by = who ? `Set by ${who}${when ? ` on ${when}` : ''}.` : '';
  return { inches, value: formatFeetInches(inches), line: `${formatFeetInches(inches)}. ${by}`.trim() };
}

export function floorHeightConfirm(inches) {
  return inches == null
    ? { title: 'Clear the floor height?', message: 'We can give feet, not square feet, until you set it again.', confirmLabel: 'Clear it' }
    : { title: `Save ${formatFeetInches(inches)}?`,
        message: `We will use ${formatFeetInches(inches)} from one floor to the next to work out square feet. `
          + 'You are telling us this height. We did not read it from the drawings.',
        confirmLabel: 'Save height' };
}

/** The server's own 422 words when it sent a plain string; else a safe line. */
export function floorSaveError(error) {
  const status = error && error.response && Number(error.response.status);
  const detail = error && error.response && error.response.data && error.response.data.detail;
  if (status === 422 && typeof detail === 'string' && detail) return detail;
  if (status === 422 && Array.isArray(detail) && detail[0] && typeof detail[0].msg === 'string') return detail[0].msg;
  if (status === 422) return `The floor height must be between ${FLOOR_RANGE_WORDS}.`;
  const c = classifyFailure(error);
  return c.state === 'unavailable' ? 'This setting is not available yet.' : STATE_WORDS[c.state] || STATE_WORDS.failed;
}
