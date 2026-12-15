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
  filed: 'Filed set',
  post_co: "Owner's set (after change orders)",
};

export function trackLabel(track, serverLabel) {
  if (TRACK_LABELS[track]) return TRACK_LABELS[track];
  return String(serverLabel || track || 'Drawing set');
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
  // The filed set first: it is the set on file with the city.
  out.sort((a, b) => (a.track === 'filed' ? 0 : 1) - (b.track === 'filed' ? 0 : 1));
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

/** "List made on Dec 3, 2026" / "Model made on ..."; null when the server gave no date. */
export function madeOnLine(what, iso) {
  const w = dateWords(iso);
  return w ? `${what} made on ${w}` : null;
}

// ── the words ────────────────────────────────────────────────────────────────

export function clashStatusLabel(status) {
  return status === CLASH_STATUS.withinTolerance
    ? 'Within drawing tolerance, verify on site'
    : 'Flag for engineer review';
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

/** Distinct levels of a list of clash items, lowest first. */
export function levelsOf(items) {
  const set = new Set();
  for (const i of items || []) if (i && i.level != null && i.level !== '') set.add(i.level);
  return sortLevels(set);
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

/** "3 flagged for engineer review, 12 within drawing tolerance". */
export function clashCountsLine({ flags, withinTolerance }) {
  return `${plural(flags, 'item', 'items')} flagged for engineer review, `
    + `${withinTolerance} within drawing tolerance (verify on site)`;
}

// ── the 3D model ─────────────────────────────────────────────────────────────

function humanize(s) {
  const t = String(s || '').replace(/[_-]+/g, ' ').trim();
  return t ? t.charAt(0).toUpperCase() + t.slice(1) : '';
}

/**
 * What a tapped element says about itself. The GLB nodes carry `extras`
 * ({ class|kind, sheet, level, quantity_status|status }); a field the node does
 * not carry is shown as not recorded rather than guessed.
 */
export function elementInfo(extras) {
  const e = extras && typeof extras === 'object' ? extras : {};
  const kind = e.kind || e.class || e.layer || '';
  const status = e.status != null ? e.status : e.quantity_status;
  return {
    kind: humanize(kind) || 'Element',
    sheet: e.sheet ? String(e.sheet) : 'Sheet not recorded',
    level: levelLabel(e.level),
    status: elementStatusLabel(status),
    tag: e.tag ? String(e.tag) : '',
  };
}

export function elementStatusLabel(status) {
  const s = String(status == null ? '' : status).trim().toLowerCase();
  if (!s) return 'Status not recorded';
  if (s === 'verified') return 'Confirmed from the drawing';
  if (/unverified|not printed|unknown|refused/.test(s)) return 'Not verified, verify on site';
  return 'Provisional, verify on site';
}

/** Counts by kind, biggest first: [{ kind: 'Joist', n: 1065 }]. */
export function elementCounts(elements) {
  return Object.entries(elements || {})
    .map(([k, n]) => ({ kind: humanize(k), n: Number(n) || 0 }))
    .filter((r) => r.n > 0)
    .sort((a, b) => b.n - a.n || a.kind.localeCompare(b.kind));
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
  unavailable: 'Not available yet. This part has not been switched on for the server this app talks to.',
  forbidden: 'Your account is not allowed to open this. A company admin, or a project manager set to "Same as admin", can.',
  offline: 'You are offline. Reconnect to load this.',
  failed: 'The server could not return this. Try again.',
};

// ── the plan reading (plan-glyphs) ───────────────────────────────────────────

export const PLAN_READING_TAKES = 'about an hour';

function dateWords(iso) {
  const d = new Date(iso);
  if (!iso || Number.isNaN(d.getTime())) return null;
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
}

/**
 * GET .../plan-glyphs/status -> what the screen shows.
 *   { running, last_written_at, rows, reindex_in_flight,
 *     progress: { sheets_done, sheets_total, ... } | null,
 *     last_result: { result: 'ok'|'failed'|'aborted'|'unknown'|'running', ended_at, error, why } }
 */
export function describePlanReading(status) {
  const s = status && typeof status === 'object' ? status : null;
  if (!s) return { known: false, running: false, lines: [], busyReindex: false };
  const lr = s.last_result && typeof s.last_result === 'object' ? s.last_result : {};
  const result = lr.result;
  const when = dateWords(lr.ended_at) || dateWords(s.last_written_at);
  const lines = [];
  const p = s.progress && typeof s.progress === 'object' ? s.progress : null;
  if (s.running) {
    const done = Number(p && p.sheets_done);
    const total = Number(p && p.sheets_total);
    lines.push(total > 0 ? `Reading now: ${done || 0} of ${total} sheets done.` : 'Reading now.');
  } else if (result === 'ok') {
    lines.push(when ? `Last plan reading finished on ${when}.` : 'Last plan reading finished.');
  } else if (result === 'failed') {
    lines.push(when ? `Last plan reading did not finish (${when}).` : 'Last plan reading did not finish.');
  } else if (result === 'aborted') {
    lines.push(when ? `Last plan reading was stopped early (${when}).` : 'Last plan reading was stopped early.');
  } else if (when) {
    lines.push(`The server has plan data written on ${when}, but did not record how that reading ended.`);
  } else {
    lines.push('No plan reading is recorded for this project.');
  }
  if (!s.running && result === 'failed' && lr.error) lines.push(`Reason: ${String(lr.error).slice(0, 200)}`);
  if (s.reindex_in_flight && (Array.isArray(s.reindex_in_flight) ? s.reindex_in_flight.length : true)) {
    lines.push('Drawings are being re-indexed. A reading can start when that is done.');
  }
  return {
    known: true,
    running: !!s.running,
    busyReindex: !!(s.reindex_in_flight && (!Array.isArray(s.reindex_in_flight) || s.reindex_in_flight.length)),
    lines,
  };
}

export const RUN_CONFIRM = {
  title: 'Read the plans now?',
  message: `Reading the plans takes ${PLAN_READING_TAKES}. It reads every drawing sheet of this project `
    + 'again and replaces the readings the takeoff, the model and the clash list are built from.',
  details: [
    'You can leave this screen. It keeps running on the server.',
    'Only one reading can run at a time.',
    'Anything it cannot prove from the drawing stays listed as not verified - refused.',
  ],
  confirmLabel: 'Start reading',
  cancelLabel: 'Not now',
};

/** The server's answer to POST .../plan-glyphs/run, in words. */
export function runOutcome(body, error) {
  if (error) {
    const status = error.response && Number(error.response.status) > 0 ? error.response.status : 0;
    const detail = error.response && error.response.data && error.response.data.detail;
    if (!status) return { started: false, text: 'You are offline. The reading was not started.' };
    if (status === 403 || status === 401) {
      return { started: false, text: 'Your account is not allowed to start a plan reading.' };
    }
    if (status === 409) {
      const reason = detail && typeof detail === 'object' ? detail.reason : null;
      return { started: false, text: reason ? String(reason) : 'Drawings are being re-indexed. Try again when that is done.' };
    }
    return { started: false, text: 'The reading was not started. Try again.' };
  }
  if (body && body.started === true) return { started: true, text: `Reading started. It takes ${PLAN_READING_TAKES}.` };
  const why = body && body.reason ? String(body.reason) : null;
  return { started: false, text: why ? `Not started: ${why}.` : 'Not started.' };
}

// ── the takeoff ──────────────────────────────────────────────────────────────

export const TAKEOFF_COVERS = [
  'Every quantity the drawings prove, per trade, with its sheets, file, page and drawing set.',
  'A "Not verified - refused" sheet lists each line the drawings could not prove, with the reason. '
    + 'Those lines are left out of the quantities, not estimated.',
  'The filed set and the owner\'s set are kept apart. They are never added together.',
];

export function downloadErrorText(error) {
  const c = classifyFailure(error);
  if (c.state === 'unavailable') return 'The workbook is not available yet.';
  return STATE_WORDS[c.state] || STATE_WORDS.failed;
}

// ── floor to floor height (plan-settings) ────────────────────────────────────

export const FLOOR_MIN_IN = 72;
export const FLOOR_MAX_IN = 240;
export const FLOOR_HEIGHT_HELP = 'Finished floor to finished floor, not ceiling height. The takeoff uses it for square feet.';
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
    return { error: `Floor to floor height must be between ${FLOOR_RANGE_WORDS}.` };
  }
  return { inches };
}

/** GET plan-settings -> what the section shows. */
export function describeFloorHeight(settings) {
  const s = settings && typeof settings === 'object' ? settings : {};
  const inches = Number.isFinite(Number(s.floor_to_floor_in)) && s.floor_to_floor_in !== null ? Number(s.floor_to_floor_in) : null;
  if (inches == null) {
    return { inches: null, value: '', line: 'No floor to floor height is set. The takeoff gives linear feet only.' };
  }
  const who = s.confirmed_by ? String(s.confirmed_by) : null;
  const when = dateWords(s.confirmed_at);
  const by = who ? `Confirmed by ${who}${when ? ` on ${when}` : ''}.` : 'Who confirmed it was not recorded.';
  return { inches, value: formatFeetInches(inches), line: `Set to ${formatFeetInches(inches)}. ${by}` };
}

export function floorHeightConfirm(inches) {
  return inches == null
    ? { title: 'Clear the floor to floor height?', message: 'The takeoff will give linear feet only until a height is set again.', confirmLabel: 'Clear it' }
    : { title: `Save ${formatFeetInches(inches)}?`,
        message: `Floor to floor height ${formatFeetInches(inches)} will be recorded as confirmed by you, today. `
          + 'The takeoff uses it for square feet. It is a height you are stating, not one read from the drawings.',
        confirmLabel: 'Save height' };
}

/** The server's own 422 words when it sent a plain string; else a safe line. */
export function floorSaveError(error) {
  const status = error && error.response && Number(error.response.status);
  const detail = error && error.response && error.response.data && error.response.data.detail;
  if (status === 422 && typeof detail === 'string' && detail) return detail;
  if (status === 422 && Array.isArray(detail) && detail[0] && typeof detail[0].msg === 'string') return detail[0].msg;
  if (status === 422) return `Floor to floor height must be between ${FLOOR_RANGE_WORDS}.`;
  const c = classifyFailure(error);
  return c.state === 'unavailable' ? 'This setting is not available yet.' : STATE_WORDS[c.state] || STATE_WORDS.failed;
}
