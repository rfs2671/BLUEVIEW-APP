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

import { normalizeSaid, toCheckWords } from './problemSaid';
import { normalizeUsual } from './usuallyFine';
import { floorName } from '../components/modelViewerWords';
import { isOfflineError } from './offlineState';
import { LABELS } from './planWords';
import { stoppedWords } from './readingProgress';
import { SHEET_LEAD } from './sheetText';
import { monthDay } from './plainDates';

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

// A short stable fingerprint of a crop (page, box, outlines, marks): the same geometry always gives the same text.
function cropFingerprint(crop) {
  const sorted = (v) => {
    if (Array.isArray(v)) return v.map(sorted);
    if (v && typeof v === 'object') return Object.keys(v).sort().reduce((o, k) => { o[k] = sorted(v[k]); return o; }, {});
    return v;
  };
  const text = JSON.stringify(sorted(crop));
  let h = 5381;
  for (let n = 0; n < text.length; n += 1) h = ((h * 33) ^ text.charCodeAt(n)) >>> 0;
  return `${h.toString(36)}-${text.length}`;
}

const spot = (at) => (Array.isArray(at) && at.length === 2 && at.every((v) => typeof v === 'number' && Number.isFinite(v)) ? at : null);
const ownSaid = (p) => (typeof p.said === 'string' ? p.said.trim() : '');
const NOT_LOOKED = 'Where the lines cross was not worked out on this floor.';
/**
 * The floors where nobody worked out what crosses: [{ level, said }], once a floor. They are no places, and a floor of them is never said to have none.
 * The server's list is known by its name (it speaks of crossings) or by its row: no spot, no parts, no figure, and a
 * sentence that says it was not worked out (a place whose spot is not known is still a place).
 */
function floorsNotLooked(t) {
  const known = [t.ceiling, t.passes_through].flatMap((l) => (Array.isArray(l) ? l : [])).filter(wholeFloor);
  const named = Object.keys(t).filter((k) => /cross/i.test(k)).flatMap((k) => (Array.isArray(t[k]) ? t[k] : []))
    .map((p) => (typeof p === 'string' ? { level: p } : p)).filter((p) => p && p.level);
  const by = new Map();
  for (const p of [...named, ...known]) for (const l of [p.level, ...(Array.isArray(p.levels) ? p.levels : [])]) if (l && !by.has(String(l))) by.set(String(l), ownSaid(p) || String(p.why || '').trim() || NOT_LOOKED);
  return [...by].map(([level, said]) => ({ level, said }));
}
const wholeFloor = (p) => !!(p && p.level && /\bnot\b.{0,30}\b(?:worked out|checked|compared|looked at)\b/i.test(ownSaid(p)) && !spot(p.at) && !(Number(p.drop_in) > 0) && !(Array.isArray(p.ids) && p.ids.length));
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
      levels: cleanLevels(t.levels),
      notDrawn: (Array.isArray(t.not_drawn) ? t.not_drawn : []).filter((n) => n && n.what && n.why)
        .map((n) => ({ kind: String(n.kind || ''), what: String(n.what), why: String(n.why),
          // a server that joins its rows says which kinds of part each one is about, and on which floors
          ...(Array.isArray(n.kinds) && n.kinds.length ? { kinds: n.kinds.map(String) } : {}), ...(Array.isArray(n.levels) ? { levels: n.levels.map(String) } : {}) })),
      // where a duct and a drain, or two ducts, cross and the ceiling has to go under both
      // (the lines that still pass through another part stand in the same list, in the server's words)
      ceiling: [t.ceiling, t.passes_through].flatMap((l) => (Array.isArray(l) ? l : []))
        // (a kind of place this app does not know comes with the server's own sentence, and may have no drop or no spot)
        .filter((p) => p && p.level && ((Number(p.drop_in) > 0 && spot(p.at)) || ownSaid(p)) && !wholeFloor(p))
        .map((p) => ({ ...(ownSaid(p) ? { said: ownSaid(p) } : {}), level: String(p.level), levels: [...new Set([p.level, ...(Array.isArray(p.levels) ? p.levels : [])].filter(Boolean).map(String))], at: spot(p.at), dropIn: Number(p.drop_in) > 0 ? Number(p.drop_in) : null, clearIn: Number(p.clear_height_in) > 0 ? Number(p.clear_height_in) : null,
          because: (Array.isArray(p.because) ? p.because : []).map(String), sheets: (Array.isArray(p.sheets) ? p.sheets : []).map(String), ids: (Array.isArray(p.ids) ? p.ids : []).map(String) })),
      notLooked: floorsNotLooked(t),
      // the floors nothing proves to lie over the others: they stand beside the building, and the server says why
      alone: (Array.isArray(t.alone) ? t.alone : []).filter((p) => p && p.level && p.why).map((p) => ({ level: String(p.level), why: String(p.why).trim() })),
      // the drains that have no room for their legal fall, and how low the lowest line of each floor hangs, in the server's words
      noFall: (Array.isArray(t.no_room_to_fall) ? t.no_room_to_fall : []).filter((p) => p && p.level)
        .map((p) => ({ level: String(p.level), id: String(p.id == null ? '' : p.id), system: String(p.system || ''), sheet: String(p.sheet || ''), why: String(p.why || '') })),
      drops: (Array.isArray(t.drops) ? t.drops : []).filter((p) => p && p.level && ownSaid(p)).map((p) => ({ level: String(p.level), said: ownSaid(p) })),
      // how many doors the drawings mark on each floor, and how many of them are drawn
      doorMarks: (Array.isArray(t.door_marks) ? t.door_marks : []).filter((m) => m && m.level && Number(m.marked) >= 0)
        .map((m) => ({ level: String(m.level), marked: Number(m.marked), drawn: Number(m.drawn) || 0 })),
      typical: (Array.isArray(t.typical) ? t.typical : []).filter((x) => typeof x === 'string' && x).map(String),
      scaleNote: typeof t.scale === 'string' ? t.scale : '',
      floorPlans: (Array.isArray(t.floor_plans) ? t.floor_plans : []).filter((p) => p && p.level && p.url && p.box_ft),
      bytes: Number(t.bytes) > 0 ? Number(t.bytes) : null,
    });
  }
  // The latest drawings first: they are the ones shown unless somebody switches.
  out.sort((a, b) => (a.track === 'post_co' ? 0 : 1) - (b.track === 'post_co' ? 0 : 1));
  return out;
}

/** The levels the drawings print a height for that are not in the model: [{ level, label, why }]. */
function cleanLevels(l) {
  const o = l && typeof l === 'object' ? l : {};
  return {
    // the floors that ARE in the model, by the names the drawings give them
    shown: (Array.isArray(o.shown) ? o.shown : []).filter((m) => m && m.level && m.label).map((m) => ({ level: String(m.level), label: String(m.label) })),
    missing: (Array.isArray(o.missing) ? o.missing : [])
      .filter((m) => m && m.level)
      .map((m) => ({ level: String(m.level), label: String(m.label || ''), why: String(m.why || ''), ...(m.plain === true ? { plain: true } : {}) })),
  };
}

function cleanReasons(list) {
  return (Array.isArray(list) ? list : [])
    .filter((r) => r && (r.what || r.why))
    .map((r) => ({ what: String(r.what || ''), why: String(r.why || ''), ...(r.plain === true ? { plain: true } : {}), ...(typeof r.track === 'string' && r.track ? { track: r.track } : {}),
      ...(typeof r.line === 'string' && r.line ? { line: r.line } : {}),
      ...(typeof r.style_note === 'string' && r.style_note ? { styleNote: r.style_note } : {}) }));
}

// ── reading a server answer ──────────────────────────────────────────────────

const UNREADABLE = 'The server sent an answer this version of the app cannot read.';

/** { status: 'ready'|'not_ready', reason, tracks }. Anything else is "not ready". */
// The sheets that were not read are joined to the reason a building cannot be made ("...; A-101 could not be read"). They are named by themselves in
// `not_read` too: taken off again, so the reason is the reason.
function ownReason(b) {
  let r = b.reason ? String(b.reason) : '';
  for (const q of (Array.isArray(b.not_read) ? b.not_read : []).slice().reverse()) {
    const why = String((q && q.why) || '').replace(/\.+$/, '');
    if (why && r.endsWith(`; ${why}`)) r = r.slice(0, -why.length - 2);
  }
  return r || null;
}
export function normalizeModel(body) {
  const b = body && typeof body === 'object' ? body : {};
  const tracks = cleanTracks(b.tracks);
  if (b.status === 'ready' && tracks.some((t) => t.url)) {
    // A ready answer can still carry a reason: one set of drawings could not be built. Kept as `note`.
    // Or say that this is the building from before, while a newer one is made: that is no fault of a set of drawings.
    if (b.preparing === true) return { status: 'ready', reason: null, note: null, preparing: /could not be made/i.test(String(b.reason || '')) ? 'failed' : 'yes', madeOn: madeOnIso(b), tracks: tracks.filter((t) => t.url) };
    return { status: 'ready', reason: null, note: b.reason ? String(b.reason) : null, madeOn: madeOnIso(b), tracks: tracks.filter((t) => t.url) };
  }
  if (b.status === 'ready') {
    return { status: 'not_ready', reason: 'The model has no file yet.', tracks: [] };
  }
  if (b.status === 'not_ready') {
    return { status: 'not_ready', reason: ownReason(b), tracks: [], ...(b.preparing === true ? { preparing: 'first' } : {}) };
  }
  return { status: 'not_ready', reason: UNREADABLE, tracks: [] };
}

/** Said over the building from before, while a newer one is made ('yes'), and when that one could not be made ('failed'). */
export const PREPARING = {
  yes: 'The building from before. The new one comes here by itself.',
  failed: 'The new building could not be made. This is the one from before.',
  done: 'This is the new building.',
};

export const CLASH_STATUS = { flag: 'flag', withinTolerance: 'within_tolerance', planDifference: 'plan_difference' };

// the number of the drawing a place's picture is cut from ("A-103"), for the line under it; '' when the list does not say
function pictureSheet(i) {
  const s = i && i.crop && typeof i.crop === 'object' ? i.crop.sheet : '';
  return typeof s === 'string' ? s.trim().replace(/\.00$/, '') : '';
}

// The line under a picture: which drawing it is. A sketch is made from the numbers of the place and says so.
export function pictureWords(item, sketch) {
  const s = item && item.pictureSheet ? item.pictureSheet : '';
  if (sketch) return `A sketch, not a drawing: it is made from the sizes and places the app read${s ? ` and laid out as on drawing ${s}` : ''}.`;
  const key = item && item.pictureKey ? item.pictureKey : '';      // what each colour in it is
  return [s ? `The picture is cut from drawing ${s}.` : '', key].filter(Boolean).join(' ');
}

/**
 * An item with a status this app does not know is kept as a FLAG: the cautious
 * reading of something unread is that an engineer should look at it.
 */
// What an answer to a line is sent with: the server's mark of what the line showed ('' from a server that takes no answers), and who decides.
const forAnswer = (i) => ({ shown: typeof i.shown === 'string' ? i.shown : '', engineer: i.engineer !== false });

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
  const oneItem = (i, n) => ({
      id: String(i.id != null ? i.id : `item-${n}`),
      level: i.level == null || i.level === '' ? null : String(i.level),
      track: typeof i.track === 'string' ? i.track : null,
      a: String(i.a || ''),
      b: String(i.b || ''),
      where: String(i.where || ''),
      status: i.status === CLASH_STATUS.withinTolerance ? CLASH_STATUS.withinTolerance
        : i.status === CLASH_STATUS.planDifference ? CLASH_STATUS.planDifference : CLASH_STATUS.flag,
      note: String(i.note || ''),
      overlapIn: Number.isFinite(Number(i.overlap_in)) && i.overlap_in !== null && i.overlap_in !== '' ? Number(i.overlap_in) : null,
      sheets: Array.isArray(i.sheets) ? i.sheets.map(String).filter(Boolean) : (i.sheets ? [String(i.sheets)] : []),
      basis: basisWords(i.pair_basis),        // a sentence; an older server's record gives its sheet names
      counts: i.counts && typeof i.counts === 'object' ? i.counts : null,
      // CONCRETE: a pipe drawn as a symbol has no confirmed size, and a plan drawn once can stand for several floors.
      floorsText: typeof i.floors_text === 'string' ? i.floors_text : '',
      title: typeof i.title === 'string' ? i.title : '',
      place: typeof i.place === 'string' ? i.place : '',
      perFloor: Array.isArray(i.per_floor) ? i.per_floor.filter((p) => p && typeof p === 'object').map((p) => ({ floor: String(p.floor || ''), sheet: String(p.sheet || ''), text: String(p.text || '') })) : [],
      lessCertain: Array.isArray(i.less_certain_floors) ? i.less_certain_floors.map(String) : [],
      story: Array.isArray(i.story) ? i.story.map(String).filter(Boolean) : [],
      detail: Array.isArray(i.detail) ? i.detail.filter((d) => d && typeof d === 'object').map((d) => ({ label: String(d.label || ''), value: String(d.value || '') })) : [],
      hasCrop: !!(i.crop && typeof i.crop === 'object' && i.crop.page_id),
      // the picture's own fingerprint: a rerun that moves an outline keeps the id and hasCrop, so the screen refetches on this
      cropKey: i.crop && typeof i.crop === 'object' && i.crop.page_id ? cropFingerprint(i.crop) : '',
      pictureSheet: pictureSheet(i),
      pictureKey: typeof i.picture_key === 'string' ? i.picture_key : '',
      spot: i.spot && typeof i.spot === 'object' && Array.isArray(i.spot.wall) ? i.spot : null,
      sizeConfirmed: i.size_confirmed === false ? false : null,
      // a long list: the server marks the places past the first ones, by consequence
      more: i.more === true,
      typical: Array.isArray(i.typical_floors) ? i.typical_floors.map(String) : [],
      ...forAnswer(i),
      // one line can hold several places of one sort: each keeps its own words and picture
      places: (Array.isArray(i.places) ? i.places : []).filter((p) => p && typeof p === 'object').map((p, k) => oneItem({ ...p, places: null }, `${n}-${k}`)),
    });
  const items = (Array.isArray(b.items) ? b.items : []).filter((i) => i && typeof i === 'object').map(oneItem);
  const s = b.summary && typeof b.summary === 'object' ? b.summary : {};
  return {
    status: 'ready',
    reason: null,
    computedAt: madeOnIso(b),
    summary: { flags: Number(s.flags) || 0, withinTolerance: Number(s.within_tolerance) || 0, headline: typeof s.headline === 'string' ? s.headline : '',
               closePlaces: Number.isInteger(s.sensitivity) && s.sensitivity > 0 ? s.sensitivity : 0,
               headlineByTrack: s.headline_by_track && typeof s.headline_by_track === 'object' ? s.headline_by_track : null,
               closeByTrack: s.sensitivity_by_track && typeof s.sensitivity_by_track === 'object' ? s.sensitivity_by_track : null },
    // what the check had on each side, when the server says: {frames, pipes}, and a status per floor
    compared: s.compared && typeof s.compared === 'object' ? s.compared : null,
    beingUpdated: typeof b.being_updated === 'string' ? b.being_updated : '',
    noFloorChecked: Array.isArray(b.floors) && b.floors.length > 0 && b.floors.every((f) => f && f.status === 'not_checked'),
    items,
    inconsistencies: (Array.isArray(b.inconsistencies) ? b.inconsistencies : [])
      .filter((i) => i && typeof i === 'object')
      .map((i, n) => ({ id: String(i.id != null ? i.id : `inc-${n}`),
        level: i.level == null || i.level === '' ? null : String(i.level),
        track: typeof i.track === 'string' ? i.track : null,
        where: String(i.where || ''), note: String(i.note || ''), plain: String(i.plain || ''),
        // what to do comes from the server with the line itself, never one sentence added to every line of the group
        action: typeof i.action === 'string' ? i.action : '', ...forAnswer(i) })),
    // what people said of these lines, beside them (src/utils/problemAnswers.js)
    answers: normalizeSaid(b),
    // the places it does not ask for one by one (src/utils/usuallyFine.js)
    usual: normalizeUsual(b),
    neverChecked: typeof b.never_checked === 'string' ? b.never_checked : '',
    floorSummary: (Array.isArray(b.floor_summary) ? b.floor_summary : []).filter((f) => f && f.line)
      .map((f) => ({ track: typeof f.track === 'string' ? f.track : null, line: String(f.line) })),
    floorGroups: (Array.isArray(b.floor_groups) ? b.floor_groups : []).filter((f) => f && f.text)
      .map((f) => ({ track: typeof f.track === 'string' ? f.track : null, status: String(f.status || ''), text: String(f.text) })),
    // Places where the drawing has concrete the app could not read, and a pipe or sleeve crosses it: each with its picture.
    notChecked: cleanReasons((Array.isArray(b.not_checked) ? b.not_checked : []).filter((r) => !(r && r.crop && r.id))),
    unreadPlaces: (Array.isArray(b.not_checked) ? b.not_checked : [])
      .filter((r) => r && r.id && r.crop && typeof r.crop === 'object' && r.crop.page_id)
      .map((r) => ({ id: String(r.id), what: String(r.what || ''), why: String(r.why || ''), track: typeof r.track === 'string' ? r.track : null,
        hasCrop: true, cropKey: cropFingerprint(r.crop), pictureSheet: pictureSheet(r), pictureKey: typeof r.picture_key === 'string' ? r.picture_key : '', spot: null, crosses: r.crosses === true,
        count: Math.max(1, Math.floor(Number(r.places) || 1)), hatchIds: (Array.isArray(r.hatch_questions) ? r.hatch_questions : []).map(String), ...forAnswer(r) })),
    // the questions about a hatching: each stands for the lines above that name it (src/utils/hatchQuestions.js)
    hatchAsked: (Array.isArray(b.hatch_asked) ? b.hatch_asked : []).filter((q) => q && q.id).map((q) => ({ id: String(q.id), track: typeof q.track === 'string' ? q.track : null })),
    // one status for every floor with something to check: in full, partly, or not checked with the reason
    floors: (Array.isArray(b.floors) ? b.floors : []).filter((f) => f && f.text && f.status)
      .map((f) => ({ track: typeof f.track === 'string' ? f.track : null, level: String(f.level || ''), status: String(f.status), text: String(f.text) })),
    unreadLines: (Array.isArray(s.unread_lines) ? s.unread_lines : []).filter((u) => u && u.text)
      .map((u) => ({ track: typeof u.track === 'string' ? u.track : null, text: String(u.text) })),
    sheetsLeftOut: (Array.isArray(b.sheets_compared) ? b.sheets_compared : [])
      .filter((r) => r && r.state === 'not_compared' && ['plumbing', 'structural', 'sleeve'].includes(r.role))
      .map((r) => ({ track: typeof r.track === 'string' ? r.track : null, sheet: String(r.sheet || r.title || '') })),
    comparisons: (Array.isArray(b.comparisons) ? b.comparisons : []).filter((c) => c && typeof c === 'object')
      .map((c) => ({ track: typeof c.track === 'string' ? c.track : null, done: (Array.isArray(c.done) ? c.done : []).map(String) })),
    coverageCommon: (Array.isArray(b.coverage_common) ? b.coverage_common : []).map(String),
    coverageCommonByTrack: b.coverage_common_by_track && typeof b.coverage_common_by_track === 'object'
      ? Object.fromEntries(Object.entries(b.coverage_common_by_track).map(([t, l]) => [t, (Array.isArray(l) ? l : []).map(String)])) : null,
    coverage: (Array.isArray(b.coverage) ? b.coverage : [])
      .filter((c) => c && typeof c === 'object')
      .map((c, n) => ({ id: `cov-${n}`, track: typeof c.track === 'string' && c.track ? c.track : null, level: c.level == null || c.level === '' ? null : String(c.level),
        where: String(c.where || ''), typical: Array.isArray(c.typical_floors) ? c.typical_floors.map(String) : [],
        checked: (Array.isArray(c.checked) ? c.checked : []).map(String),
        notChecked: (Array.isArray(c.not_checked) ? c.not_checked : []).map(String) })),
  };
}

/** The date a list or model was made: computed_at, or made_at / built_at. ISO string or null. */
export function madeOnIso(o) {
  const v = o && (o.computed_at || o.made_at || o.built_at);
  return v && !Number.isNaN(new Date(v).getTime()) ? String(v) : null;
}

// ── a part's fetch state ─────────────────────────────────────────────────────
//
// A part's loader returns NOT_YET while the signed-in account is not known yet (nothing may be asked
// of the server before then). That is "still loading", never "loaded with nothing": a screen that
// treated it as loaded showed "Start here: read the drawings" over a job that had been read.
export const NOT_YET = Object.freeze({ notYet: true });

/** What a part holds once its loader has answered (or said NOT_YET). */
export function settlePart(result) {
  return result === NOT_YET ? { loadState: 'loading', data: null } : { loadState: 'ok', data: result };
}

/** What a card may say of a part of the page. "Not read yet" is old the moment a reading has ended: while the new answer is on its
 * way (lastKnown.showAgain) the card is being checked, it does not say that the drawings above it were never read. */
export function loadOf(part) {
  const p = part || {};
  return p.again && p.loadState === 'ok' && p.data && isNotReadReason(p.data.reason) ? 'loading' : p.loadState;
}

/** What a part holds when a (re)load starts: only a REAL answer already showing is kept (no flicker on a refresh). */
export function startPart(prev) {
  return prev && prev.loadState === 'ok' && prev.data != null ? prev : { loadState: 'loading', data: prev ? prev.data : null };
}

// ── the words ────────────────────────────────────────────────────────────────

// THE WORDS OF THE LIST, the same as in the Excel file (plan_clash.py ACTION_SITE, PROBLEMS_MEANING, close_line). No place is ever judged fine.
export const SITE_WORDS = 'Check on site';
export const PROBLEMS_MEANING = 'Places where the drawings do not fit together, to check before the work is built.';

/** The pill on a place that has a title. */
export function placeStatusLabel(status) {
  if (status === CLASH_STATUS.planDifference) return 'The plans differ';
  return status === CLASH_STATUS.withinTolerance ? SITE_WORDS : 'Needs an engineer';
}

/** What the Problems card says it is about: one sentence that is true of every kind of place. */
export function problemsMeaning() {
  return PROBLEMS_MEANING;
}

export function clashStatusLabel(status) {
  return status === CLASH_STATUS.withinTolerance ? SITE_WORDS : 'An engineer should look at this one';
}

/** Words an app user should never read, swapped for plain ones in text the server wrote. */
const SCRUBS = [
  [/\bsheet[- ]pairs?\b/gi, 'pair of drawings'],
  [/\bpost[-_]CO\b/gi, 'latest'],
  [/\bglyph pass\b/gi, 'drawing reading'],
  [/\bclash list\b/gi, 'problem list'],
  [/\bcomputed\b/gi, 'worked out'],
  [/\bstored\b/gi, 'saved'],
  [/\brows\b/gi, 'lines'],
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

// ── every reason the server can give, in plain words ─────────────────────────
//
// The server's reasons are written for engineers ("no plan rows are stored for
// this track: the glyph pass has not read it"). NOTHING the person reads is that
// text. Each reason is matched to a plain sentence here; a reason this list does
// not know gets FALLBACK_REASON, never the raw words. The raw text stays
// reachable behind a "More detail" tap for the office (see rawReason).
//
// THE CENSUS (git grep on backend/lib/plan_model3d.py, plan_clash.py and the
// plan-model3d / plan-clash / plan-glyphs routes in server.py): the model's
// not_ready reasons and per-element refusals, the clash route's not_ready
// reasons and not_checked reasons, the four standing limits, and the run
// route's refusals. planTools.test.cjs lists every one and asserts each maps.

// Once the drawings HAVE been read, some reasons cannot change by waiting: the reading looked and the
// drawings do not give it. Those are said as "cannot be made from these drawings", with the one next step.
// The rules are generic (what the reading did not get), never a claim about what the drawings contain.
const FINISHED_RULES = [
  // the walls are pixels (backend lib/plan_empty.pictures): no reading of this PDF will ever measure them, another PDF will
  [/on the architect's floor plans?(?: \(.+?\))? the walls are a picture, not drawn lines/i,
    (m) => `${m[0].charAt(0).toUpperCase()}${m[0].slice(1)}, so the app cannot measure them.`,
    'Ask the architect for the PDF exported straight from the drawing program, with the walls as lines. Add it here and read the drawings again.'],
  [/no level marks (?:are printed|with elevations)|fewer than two level marks/i,
    'The app could not read the elevation of two floors from them, so the floors cannot be stacked into a building.',
    'To get one, add a building section that prints the elevation of each floor (heights between floors alone are not enough), then read the drawings again.'],
  // backend lib/plan_named_levels: floors with an elevation were read, and what is short of their proof follows the colon
  [/the elevations printed at the floors on .+? could not be proven/i,
    'The app read elevations at the floors, but could not check them against a second drawing or a printed height, so it does not use them.',
    'Ask the office to check the floor elevations on the building section and the elevations.'],
  [/level marks do not agree/i,
    'The floor levels found on them do not match each other.',
    'Ask the office to check the floor levels.'],
  [/confirmed floor-to-floor/i,
    'The saved distance between floors does not match the floor levels found on them.',
    'Ask the office.'],
  [/structure step produced no rows|nothing to compare plumbing with/i,
    'The structural drawings could not be read for walls and braces, so pipes cannot be checked against them.',
    'If the structural drawings are not in this job, add them and read the drawings again. Otherwise ask the office.'],
  [/not run: no (structural|architect's) plan with a floor in its title was found: (.+)$/i,
    (m) => `None of the ${m[1].toLowerCase()} plans says in its title which floor it is: ${m[2].replace(/\.$/, '')}.`,
    'Ask the office to check the titles of these drawings.'],
  [/not run: no architect's plan was found in this set/i,
    "No architect's floor plan was found in this set, so the other drawings could not be laid on one.",
    "Add the architect's floor plans and read the drawings again."],
  [/not run: no structural plan could be put on its architect's plan/i,
    "None of the structural plans could be laid on the architect's plan of the same floor.",
    'Ask the office to check the floors in the titles of these drawings.'],
];
// A structural drawing that lies on the floor plan and is not used, because it may be of another version of it
// (backend lib/plan_parts.whose_words, lib/plan_model3d.unfit_framing): the place is right, the drawing may not be.
const OTHER_VERSION = /([\w./-]+): the structure of ([^:;]+?) is not used, because [^;]*?it may show another version of this floor/gi;
const otherVersions = (raw) => [...raw.matchAll(OTHER_VERSION)].map((m) =>
  `The structure of ${/^(?:roof|bulkhead|cellar|basement)$/i.test(m[2]) ? 'the ' : ''}${m[2]} is not compared or drawn: ${m[1].replace(/\.00$/, '')} does not match the architect's plan and may show another version of that floor.`).join(' ');
const said = (text, m) => (typeof text === 'function' ? text(m) : text);

/** { why, next } when a finished reading gave this reason and waiting will not change it; otherwise null. */
export function permanentReason(reason) {
  const raw = rawReason(reason);
  const hit = FINISHED_RULES.find(([re]) => re.test(raw));
  return hit ? { why: [said(hit[1], raw.match(hit[0])), otherVersions(raw)].filter(Boolean).join(' '), next: hit[2] } : null;
}

export const FALLBACK_REASON = 'This part could not be worked out from the drawings. Read the drawings again, or ask the office.';
export const NOT_READ_BADGE = 'Waiting for the drawings to be read';
const NOT_READ_REASON = 'The drawings have not been read yet.';

// A reason the server already wrote in plain words, naming each trade: shown as written.
const ALREADY_PLAIN = /^nothing (?:was compared|could be built)\b/i;

// [pattern, plain sentence]. A reason can match several: the sentences are joined.
const NEVER_MADE = /^The 3D building could not be made\b/i;
const REASON_RULES = [
  // a building that is being made, or was made again and failed: nobody has to read anything again for that
  [/3D building is being prepared/i, 'The 3D building is being made. It comes here by itself.'],
  [/newer 3D building could not be made/i, 'The new 3D building could not be made. This is the one from before.'],
  [NEVER_MADE, 'The 3D building could not be made. The app tries again when a drawing or an answer changes.'],
  FINISHED_RULES[0].slice(0, 2),
  [/^the drawings have not been read yet\.?$|no plan rows are stored|no clash list is stored|plan reading has not run|has not read it|not read yet|no rows? (?:are )?(?:stored|saved)/i, NOT_READ_REASON],
  [/older version of the (?:check|list)|must be run again/i, 'These results are from an older version. Read the drawings again to refresh them.'],
  // The pass's clash step had no walls or braces to work from (server.py: "the structure step produced no rows:
  // nothing to compare plumbing with"). That is about what the reading got, not about what the drawings hold
  // (a concrete building has shear walls, not steel), so it does not say "no steel".
  [/structure step produced no rows|nothing to compare plumbing with/i, 'The structural drawings could not be read for walls and braces, so there is nothing to check the pipes against yet.'],
  // The step that failed, with the drawings, when their titles say it (plan_sheet_kind.no_structure_why).
  ...FINISHED_RULES.filter(([re]) => /not run: no/.test(re.source)).map(([re, why]) => [re, why]),
  // Any other way the check stopped: the drawings were read, the problem check itself did not run.
  [/could not compare plumbing with structure(?!.*(?:structure step produced no rows|nothing to compare plumbing with|not run: no (?:structural|architect's) plan))/i, 'The problem check could not be run on the last reading, although the drawings were read.'],
  [/earlier list is out of date/i, 'The earlier list is out of date.'],
  [/no level marks (?:are printed|with elevations)|fewer than two level marks/i, 'The floor levels could not be found on the drawings, so the floors cannot be stacked into a 3D building yet.'],
  [/the elevations printed at the floors on .+? could not be proven/i, 'Elevations were found at the floors, but they could not be checked against a second drawing or a printed height, so the 3D building was not built.'],
  [/level marks do not agree/i, 'The floor levels found on the drawings do not match each other, so the 3D building was not built.'],
  [/confirmed floor-to-floor/i, 'The saved height between floors does not match the floor levels found on the drawings, so the 3D building was not built. Ask the office.'],
  [/level-to-level registration|model step|not lined up with each other yet/i, 'The floors have not been lined up yet. Read the drawings again.'],
  [/no single scale|could not prove (?:the|one) scale|prints no scale|sheet's scale|no length can be stated/i, 'One clear scale could not be found on the drawings, so lengths could not be worked out.'],
  [/no element could be placed|nothing that was read could be placed/i, 'Nothing could be placed in the 3D building yet.'],
  [/names no level|does not name one level|printed title/i, 'It could not be worked out which floor a drawing is.'],
  [/no height was read on the drawings for/i, 'No height could be read on the drawings for this floor and the one above it, so it is not drawn.'],
  [/no level mark is printed for|no level elevation is printed/i, 'A height for one of the floors could not be found on the drawings.'],
  [/no stored registration|does not register|registration to the (?:base|roof)|not placed(?!.*may show another version of this floor)|no polygon|no footprint|no registered polygon|placed on no plan/i, 'It could not be matched to the floor plan, so it was left out.'],
  [/is not used, because [^;]*may show another version of this floor/i, (m) => otherVersions(m.input)],
  [/(?:not placed on the architectural plan|structure pair|is not compared): [^;]*may show another version of this floor/i, 'This drawing does not match the architect\'s plan and may show another version of this floor, so it was left out.'],
  [/no model of this kind/i, 'This kind of item is not drawn in 3D.'],
  [/a line, not an outline|not convex/i, 'A clear outline for it could not be found on the drawing.'],
  [/below the slab/i, 'It sits below the ground floor, and no level for that could be found on the drawings.'],
  [/no pipe circle/i, 'The pipe could not be found on the drawing.'],
  [/prints no area|no label position/i, 'The size of the room could not be found on the drawing.'],
  [/stores no geometry/i, 'A clear shape for it could not be found on the drawing.'],
  [/drawn below/i, 'These walls are drawn on the floor below.'],
  [/stack pass failed/i, 'This plumbing drawing could not be read.'],
  [/no plumbing sheet is placed|no shear wall or braced frame is placed/i, 'No matching drawing could be found to compare it with.'],
  [/not shown to be one floor|series offset|numbered plan sheet|not in the track's index/i, 'Two drawings could not be shown to be the same floor, so they were not compared.'],
  [/no sheet prints a wall height|different wall heights/i, 'One clear wall height could not be found on the drawings.'],
  [/roof is checked only where/i, 'The roof is checked only where this list says so. Where it does not, no flag does not mean it is clear.'],
  [/rebar/i, 'The steel bars inside the concrete are not read. A pipe near them is never marked.'],
  [/slab penetrations|core or slab opening/i, 'We do not check whether each hole through a floor has been approved.'],
  [/duct runs are not read/i, 'Ducts are not checked, except the duct openings the sleeve drawing shows.'],
  [/scale could not be read/i, 'The scale of a drawing could not be found, so distances could not be worked out.'],
  [/sleeve sheet is not read|sleeve sheet does not|sleeve reader failed|sleeves are not placed|exactly one floor|architectural plans are titled/i, 'A drawing of floor sleeves could not be read or matched to its floor plan, so it was left out.'],
  [/nothing on the roof is checked/i, 'Nothing on the roof is checked. No flag there does not mean it is clear.'],
  [/could not tell[^.]*made of/i, 'The app could not tell from the drawings what the columns and walls are made of.'],
  [/building of steel studs/i, 'In a building of steel studs, pipes are checked only against its braced walls, posts, beams and bearing walls. Pipe sleeves through concrete are not looked at.'],
  [/mechanical duct runs are not read/i, 'Ducts are not checked against the steel. Only plumbing is.'],
  [/no pipe is compared with them/i, 'The other walls and columns on the structural drawing are not checked against the pipes.'],
  [/standing in one of them/i, 'At least one pipe stack is drawn inside one of them. Look at that by eye.'],
  [/plan-view comparison|height is proven/i, 'This compares the drawings from above. A pipe drawn through a wall may go above or below it, so every flag is for an engineer to look at.'],
  [/re-index is in progress|reindex/i, 'The drawings are still being sorted. Try again in a little while.'],
  [/already running/i, 'A reading is already running.'],
  [/model has no file/i, 'The 3D building has no file yet.'],
  [/cannot read|unreadable/i, 'This version of the app cannot show this. Update the app.'],
];

/** True when some rule above turns this reason into a plain sentence (the sentence then says everything). */
export function isRecognizedReason(reason) {
  const raw = rawReason(reason);
  return !!raw && (ALREADY_PLAIN.test(raw) || REASON_RULES.some(([re]) => re.test(raw)));
}

/**
 * What goes behind "More detail", for the office. A reason this file understands is already said in plain
 * words, so nothing is added (no "RuntimeError: ..." and no step names). Only a reason it does not understand
 * is kept, with any exception name taken off the front.
 */
export function officeText(reason) {
  const raw = rawReason(reason);
  if (!raw || isRecognizedReason(raw)) return '';
  return plain(raw).replace(/\b[A-Za-z_]*(?:Error|Exception)\b:?\s*/g, '').replace(/\s+/g, ' ').trim();
}

/** The raw server text for a reason: the engineer's words, kept for "More detail". */
export function rawReason(reason) {
  return String(reason == null ? '' : reason).replace(/\s+/g, ' ').trim();
}

/** The plain sentences for a server reason. Never raw text, never empty. */
export function plainReasons(reason) {
  const raw = rawReason(reason);
  if (!raw) return [];
  // the engineer's note in brackets at the end is not part of the sentence
  if (ALREADY_PLAIN.test(raw)) return [raw.replace(/\s*\([^()]*(?:\([^()]*\)[^()]*)*\)$/, '')];
  const out = [];
  for (const [re, text] of REASON_RULES) {
    const m = raw.match(re);
    if (m && !out.includes(said(text, m))) out.push(said(text, m));
  }
  return out.length ? out : [FALLBACK_REASON];
}

/** One plain line for a server reason ('' for no reason). Whole sentences: never cut. */
export function plainReason(reason) {
  return plainReasons(reason).join(' ');
}

/** True when the only thing the reason says is "the drawings have not been read". */
export function isNotReadReason(reason) {
  const r = plainReasons(reason);
  return r.length === 0 || (r.length === 1 && r[0] === NOT_READ_REASON);
}

/** What a "not checked" / "not shown" line is about, in plain words. */
export function plainWhat(what) {
  const raw = rawReason(what);
  if (!raw) return '';
  const lower = raw.toLowerCase();
  const fixed = {
    'the roof': 'The roof',
    'sleeves through concrete': 'Pipe sleeves through concrete',
    'ducts through shear walls': 'Ducts through steel walls',
    'anything with unproven height': 'Heights that are not proven',
  };
  if (fixed[lower]) return fixed[lower];
  const named = [
    [/^frame\b\s*/i, 'Steel frame '], [/^hold[_ ]down\b\s*/i, 'Hold-down '], [/^pipes?\b\s*/i, 'Pipes '],
    [/^stack\b\s*/i, 'Plumbing stack '], [/^plumbing sheet\b\s*/i, 'Plumbing drawing '],
    [/^structure pair\b\s*/i, 'Steel drawing '], [/^plumbing pair\b\s*/i, 'Plumbing drawing '],
  ];
  for (const [re, label] of named) if (re.test(raw)) return `${label}${raw.replace(re, '')}`.trim();
  const counted = raw.match(/^(\d+)\s+([A-Za-z_ -]+?)(?:\s+on\s+(.+))?$/);
  if (counted) {
    const kind = counted[2].trim().toLowerCase().replace(/[\s-]+/g, '_');
    const name = PART_NAMES[kind] || humanize(plain(counted[2]));
    return `${counted[1]} ${name.toLowerCase()}${Number(counted[1]) > 1 ? 's' : ''}${counted[3] ? ` on ${counted[3]}` : ''}`;
  }
  return humanize(plain(raw));
}

/** A not-checked / not-shown list, plain: [{ what, why, raw }]. `raw` is the engineer's text. */
export function plainReasonRows(rows) {
  return (Array.isArray(rows) ? rows : []).map((r) => ({
    what: plainWhat(r && r.what), why: plainReason(r && r.why) || FALLBACK_REASON,
    raw: [rawReason(r && r.what), rawReason(r && r.why)].filter(Boolean).join(': '),
    office: officeText(r && r.why),
  }));
}

/**
 * The clash list's "could not check" rows: the real reason first. A row the server worded is shown as worded; any other real
 * reason replaces the generic sentence. Only a raw exception keeps the generic one, with its text behind "More detail".
 */
export function clashReasonRows(rows) {
  return (Array.isArray(rows) ? rows : []).map((row) => {
    if (row && row.line) return { what: '', why: row.line, raw: row.line, office: '' };
    const r = plainReasonRows([row])[0];
    if (r.why !== FALLBACK_REASON || !r.office || /(?:Error|Exception)\b/.test(String(row && row.why))) return r;
    return { ...r, why: r.office.charAt(0).toUpperCase() + r.office.slice(1), office: '' };
  });
}

/** How many places rest on a distance smaller than the line-up error, in words. The server sends the NUMBER; any text it sends is the
 *  program's own and is never shown. */
export function marginLine(n) {
  if (!Number.isInteger(n) || n < 1) return '';
  return `${n} of these places ${n === 1 ? 'is' : 'are'} closer than the error of lining the drawings up. Measure ${n === 1 ? 'it' : 'them'} on site.`;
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

/** 'FLOOR_2' -> '2nd floor', 'MEZZANINE' -> 'Mezzanine': the same name the 3D building gives the floor. */
export function levelLabel(level) {
  return level == null || level === '' ? 'No level' : floorName(level);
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
/** The floor coverage and its common lines for ONE set (a floor of the other set is never shown as this set's). A list whose rows carry
 *  no track (an older list, or one track) is shown whole. */
export function coverageFor(clash, set) {
  const cov = (clash && clash.coverage) || [];
  const mine = cov.filter((c) => !c.track || !set || c.track === set);
  const by = clash && clash.coverageCommonByTrack;
  const common = by && set && Array.isArray(by[set]) ? by[set] : ((clash && clash.coverageCommon) || []);
  return { coverage: mine, common };
}

/** What could not be checked for ONE set: that set's own entries plus those that name no set (the standing limits). */
export function limitsFor(clash, set) {
  return ((clash && clash.notChecked) || []).filter((r) => !r.track || !set || r.track === set);
}

/** Which kinds of drawing the app looks for, sheet by sheet: "none found" never stands without it. */
export function styleNotesFor(clash, set) {
  return limitsFor(clash, set).filter((r) => r.styleNote);
}

/** The headline and the count of close places of ONE set. With two sets the server sends one of each per set (the all-sets ones add the two
 *  sets' counts); a list with one set shows its own as before. */
export function summaryFor(clash, set) {
  const s = (clash && clash.summary) || {};
  const hb = s.headlineByTrack;
  const sb = s.closeByTrack;
  return {
    headline: hb && set ? (typeof hb[set] === 'string' ? hb[set] : '') : (s.headline || ''),
    closePlaces: sb && set ? (Number.isInteger(sb[set]) ? sb[set] : 0) : (s.closePlaces || 0),
  };
}

/** "S-200: 5 concrete shapes could not be read", for ONE set. A list with any of these is not complete. */
export function unreadFor(clash, set) {
  const mine = (r) => !r.track || !set || r.track === set;
  return { lines: ((clash && clash.unreadLines) || []).filter(mine).map((u) => u.text),
    places: ((clash && clash.unreadPlaces) || []).filter(mine) };
}

/** The questions about a hatching that stand for this area: asked and counted there, never on its own. [] when it is asked by itself. */
export function coveredBy(clash, p) {
  const asked = new Set(((clash && clash.hatchAsked) || []).map((q) => q.id));
  return p.hatchIds && p.hatchIds.length && p.hatchIds.every((id) => asked.has(id)) ? p.hatchIds : [];
}

/** An area the app could not read, as a line: { title: where it is, place: one sentence of why, detail: the rest }. */
export function unreadWords(p) {
  const title = plain(p.what).replace(/^check on site:\s*/i, '');
  const [one, ...rest] = plain(p.why).split(/(?<=[.!?])\s+(?=[A-Z])/);
  return { title: title.charAt(0).toUpperCase() + title.slice(1), place: one || '', detail: rest.length ? [{ label: 'Why it is here', value: rest.join(' ') }] : [] };
}

/** How many places have something going through a thing the app could not read or name: counted with the list, never left out. A hatching that is asked
 *  about once counts once, as everywhere on the list. */
export function openPlaces(clash, set) {
  const asked = ((clash && clash.hatchAsked) || []).filter((q) => !q.track || !set || q.track === set).length;
  return unreadFor(clash, set).places.filter((p) => p.crosses && !coveredBy(clash, p).length).reduce((n, p) => n + (p.count || 1), asked);
}

export function floorsFor(clash, set) {
  return ((clash && clash.floors) || []).filter((f) => !f.track || !set || f.track === set);
}

/** The one line under the headline: which floors were checked, checked in part, not checked. '' for an older list. */
export function floorSummaryFor(clash, set) {
  const hit = ((clash && clash.floorSummary) || []).find((f) => !f.track || !set || f.track === set);
  return hit ? hit.line : '';
}

/** The floor lines with equal floors said once; an older list has one line per floor. */
export function floorGroupsFor(clash, set) {
  const mine = ((clash && clash.floorGroups) || []).filter((f) => !f.track || !set || f.track === set);
  return mine.length ? mine : floorsFor(clash, set);
}

/** "2 floors not checked", or '' when every floor was looked at. */
export function floorsNotChecked(clash, set) {
  const n = floorsFor(clash, set).filter((f) => f.status === 'not_checked').length;
  return n ? `${n} floor${n === 1 ? '' : 's'} not checked` : '';
}

/** "2 floors checked in part", or '' when no compared floor names a part that was left out (its sleeves, its steel, an unproven line-up). */
export function floorsInPart(clash, set) {
  const n = floorsFor(clash, set).filter((f) => f.status === 'partial').length;
  return n ? `${n} floor${n === 1 ? '' : 's'} checked in part` : '';
}

/** "1 drawing not compared", or '': a pipe, sleeve or structural plan that no floor line speaks of (its title names no floor the check can place). */
export function sheetsNotCompared(clash, set) {
  const n = ((clash && clash.sheetsLeftOut) || []).filter((r) => !r.track || !set || r.track === set).length;
  return n ? `${n} drawing${n === 1 ? '' : 's'} not compared` : '';
}

/** The kinds of comparison that were made on ONE set, in words. [] for an older list. */
export function comparedFor(clash, set) {
  return ((clash && clash.comparisons) || []).filter((c) => !c.track || !set || c.track === set).flatMap((c) => c.done);
}

/** The check had pipes and steel to compare, by its own count: a list from before the record of comparisons. */
const bothSides = (clash) => !!(clash && clash.compared && clash.compared.frames && clash.compared.pipes);

/** The list records no finished comparison of this set: rows with none made (a set that lacks a drawing gets such a row), or no record at
 *  all (an older list). Nothing found there means nothing. */
export function neverCompared(clash, set) {
  const c = (clash && clash.comparisons) || [];
  if (!c.length && bothSides(clash)) return false;
  return !c.some((x) => (!x.track || !set || x.track === set) && x.done.length > 0);
}

/** An older list that does not say what it compared: what is on it stands, but nothing is known about the rest. */
export function noRecord(clash) {
  return !((clash && clash.comparisons) || []).length && !bothSides(clash);
}

/** The words of an empty list of ONE set, `label` being the set's name: never "no problems" about what was not compared, and never
 *  without the places where a pipe goes through a thing the app could not name (openPlaces): they are listed under it. */
export function nothingFoundLine(clash, set, label) {
  const name = String(label || 'drawings').toLowerCase();
  const spots = openPlaces(clash, set);
  const see = spots ? ` ${spots === 1 ? 'One place' : `${spots} places`} to check on site ${spots === 1 ? 'is' : 'are'} listed below.` : '';
  if (nothingCompared(clash)) return `${nothingCompared(clash)}.${see}`;
  if (noRecord(clash)) return `This list does not say whether the ${name} were compared. Read the drawings again.${see}`;
  if (neverCompared(clash, set)) {
    const other = ((clash && clash.comparisons) || []).some((x) => x.track && x.track !== set && x.done.length > 0);
    return `The ${name} were not compared.${other ? ' Pick the other set above to see its list.' : ' See what was not checked below.'}${see}`;
  }
  if (spots) return `Nothing found for certain in the ${name}.${see}`;
  if (unreadFor(clash, set).lines.length) return `Nothing found in what could be read of the ${name}.`;
  return floorsNotChecked(clash, set) || floorsInPart(clash, set) || sheetsNotCompared(clash, set) ? `Nothing found in what was checked of the ${name}.` : `${LABELS.noProblems} of the ${name}.`;
}

/** The list a person sees first: without the places the server put under "more", until they ask for them. */
export function firstPlaces(items, all) {
  const list = items || [];
  const first = list.filter((i) => !i.more);
  return all || !first.length ? list : first;
}

/** Every place of a list, the ones a folded line holds in its stead: what the counts count. */
export function everyPlace(items) {
  return (items || []).flatMap((i) => (i.places && i.places.length ? i.places : [i]));
}

/** "See the 5 places" / "Hide the places" on a line that holds several; '' on any other. */
export function placesTap(item, open) {
  const n = item && item.places ? item.places.length : 0;
  if (!n) return '';
  return open ? 'Hide the places' : `See the ${n} places`;
}

export function filterClash(items, { track, level } = {}) {
  return (items || []).filter((i) => (!track || i.track === track)
    && (!level || i.level === level));
}

export function countClash(items) {
  let flags = 0;
  let within = 0;
  let diffs = 0;
  for (const i of everyPlace(items)) {
    if (i.status === CLASH_STATUS.withinTolerance) within += 1;
    else if (i.status === CLASH_STATUS.planDifference) diffs += 1;
    else flags += 1;
  }
  return { flags, withinTolerance: within, planDifferences: diffs };
}

function plural(n, one, many) {
  return `${n} ${n === 1 ? one : many}`;
}

/** "8 to check" / "Nothing to check". */
export function toCheckLine(flags) {
  return flags > 0 ? `${flags} to check` : 'Nothing to check';
}

// The number of a drawing: letters, a dash or not, and three figures or more ("S-101.00"). "D-1" and "HD4" are marks of a part.
const SHEET = `${SHEET_LEAD}[A-Z]{1,3}-?\\d{3,}(?:\\.\\d+)?`;

/** The place on the floor, when the server named one: without the drawing's number, the floor again, or the set. */
export function placeWords(item) {
  const level = String((item && item.level) || '');
  return plain(String((item && item.where) || '').replace(/\((?:filed|post_co)\)/gi, ''))
    .replace(new RegExp(`,?\\s*(?:\\bsheets?\\s+${SHEET_LEAD}[A-Z0-9][A-Z0-9.\\-]*|\\b${SHEET})`, 'gi'), '')
    .split(level || '\n').join('')
    .replace(/\s+/g, ' ').trim().replace(/^[,;\s]+|[,;\s]+$/g, '');
}

/** Where an item is, in words: its floor and the place. */
export function whereWords(item) {
  // a room's figure stays with its unit on a narrow screen (no-break space)
  if (item && item.place) return plain(item.place).replace(/(\d) (SF|LF)\b/g, '$1\u00a0$2');
  // no level is not a place: a line over several floors says its floors ("Floors 2 to 7"), never "No level"
  const level = item && item.level ? levelLabel(item.level) : '';
  const words = [level, placeWords(item)].filter(Boolean).join(', ');
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** "S-101.00 SW 1 (shear wall)" -> "shear wall SW 1"; "P-201.00 vent pipe" -> "a vent pipe". What it does not know stays as it is. */
function plainThing(label) {
  const t = plain(label).trim().replace(new RegExp(`^(?:${SHEET}\\s*,?\\s+)+`), '');
  if (/^stacks?$/i.test(t)) return 'pipes going up through the floors';
  const pipe = /^([a-z][a-z &/]*) pipes?$/i.exec(t);
  if (pipe) return `${/^[aeiou]/i.test(pipe[1]) ? 'an' : 'a'} ${pipe[1].toLowerCase()} pipe`;
  const wall = /^(.*?)\s*\(?\b((?:concrete )?shear wall|braced frame)\b\)?\s*(.*)$/i.exec(t);
  if (!wall) return t;
  const kind = wall[2].toLowerCase().replace('braced frame', 'steel brace');
  return `${kind}${wall[1] ? ` ${wall[1]}` : ''}${/hold-down/i.test(wall[3]) ? ' (its tied-down end)' : ''}`;
}

/** "Shear wall SW 1 meets a vent pipe". */
export function meetsLine(item) {
  if (item && item.title) return plain(item.title);
  const a = plainThing(item && item.a);
  const b = plainThing(item && item.b);
  const line = a && b ? `${a} meets ${b}` : a || b || 'Two things on the drawings meet';
  return line.charAt(0).toUpperCase() + line.slice(1);
}

/** Two drawings that put one pipe in two places, as a sentence; '' when the server's note is not that. */
export function disagreeLine(item) {
  const m = /^(\S+) drawn ([\d.]+) in off its stack position on (\S+?);/.exec(String((item && item.note) || ''));
  if (!m) return '';
  const ft = Math.round(Number(m[2]) / 12);
  const far = Number(m[2]) >= 12 ? `about ${ft} ft` : lengthWords(Number(m[2]));
  return `Pipe ${m[1]} is drawn ${far} away from where the other floors show it. See drawing ${m[3]}.`;
}

// The part of a place's note that its lines and its detail do not say already ('' when they say all of it).
function noteLeft(i) {
  let note = plain(i.note);
  if (!i.title) return note;
  const said = [...(i.story || []).map(plain), ...(i.detail || []).flatMap((d) => [`${d.label}: ${plain(d.value)}`, plain(d.value)]), i.title, plain(i.place)]
    .map((t) => String(t || '').trim().replace(/[.]+$/, '')).filter((t) => t.length > 2).sort((a, b) => b.length - a.length);
  for (const t of said) note = note.split(t).join(' ');
  note = note.replace(/\s+/g, ' ').replace(/(?:\s*[.;:,])+(?=\s|$)/g, '.').replace(/^[.\s]+/, '').trim();
  return note.split(/\s+/).filter((w) => /[a-z]{2}/i.test(w)).length >= 3 ? note : '';
}

/** The lines under an item's "Details" tap. Only what the server sent, and none of the engineers' own working notes. */
export function itemDetails(item) {
  const rows = [];
  const i = item || {};
  if (i.title && i.detail && i.detail.length) {
    for (const d of i.detail) rows.push({ label: d.label, value: plain(d.value) });
  }
  if (i.title && i.perFloor && i.perFloor.length) {
    for (const p of i.perFloor) rows.push({ label: `Floor ${p.floor}${p.sheet ? ` (${p.sheet})` : ''}`, value: plain(p.text) });
  }
  const c = i.counts || {};
  const pipes = [c.runs > 0 ? `${c.runs} running across` : '', c.risers > 0 ? `${c.risers} going up` : ''].filter(Boolean).join(', ');
  if (i.where && !i.title) rows.push({ label: 'Where', value: whereWords(i) });
  if (pipes && !i.title) rows.push({ label: 'Pipes here', value: pipes });
  if (i.overlapIn != null && i.overlapIn > 0) rows.push({ label: 'How far they overlap', value: lengthWords(i.overlapIn) });
  if (i.sheets && i.sheets.length && !rows.some((r) => r.label === 'Sheets')) rows.push({ label: 'Drawings', value: i.sheets.join(', ') });
  if (i.basis) rows.push({ label: 'Based on', value: plain(i.basis) });
  if (i.sizeConfirmed === false) rows.push({ label: 'Pipe size', value: 'Not known. This goes by where the middle of the pipe is.' });
  if (i.typical && i.typical.length > 1) rows.push({ label: 'Same on several floors', value: `One drawing for floors ${i.typical.join(', ')}. It is listed once for each floor.` });
  const note = noteLeft(i);
  if (note && !/^flag for engineer|\bmargins?\b|->/i.test(i.note)) rows.push({ label: 'Note', value: note });
  return rows;
}

/** "To check: 1st floor 6, 2nd floor 8.": they add up to the number on the card. */
export function floorsLine(groups) {
  const some = (groups || []).filter((g) => g.flags);
  return some.length ? `To check: ${some.map((g) => `${g.label.replace(/^[A-Z]/, (c) => c.toLowerCase())} ${g.flags}`).join(', ')}.` : '';
}

/** "1st floor: 4 for an engineer, 3 to check on site". A group that is no floor has its count in its own name. */
export function floorCount(g) {
  const n = [g.flags ? `${g.flags} for an engineer` : '', g.fine ? `${g.fine} to check on site` : '', g.differ ? `${g.differ} where the plans differ` : ''].filter(Boolean).join(', ');
  return n ? `${g.label}: ${n}` : g.label;
}

/**
 * Items grouped by floor, lowest floor first; inside a floor the ones to check
 * come first. [{ level, label, flags, fine, items }]. `building`: the floors of the 3D building from the bottom up, when it is there: it
 * knows where a mezzanine really is. `every`: the whole list when `items` are only its first places, so that a heading says of how many.
 */
export function groupByFloor(items, building = [], every) {
  if ((items || []).length && items.every((i) => i.title)) {
    // PLACES: engineer items first, then the ones to check on site; no floor headings (each place lists its own floors)
    const eng = items.filter((i) => i.status === CLASH_STATUS.flag);
    const site = items.filter((i) => i.status === CLASH_STATUS.withinTolerance);
    const diff = items.filter((i) => i.status === CLASH_STATUS.planDifference);
    // a heading over the first few says of how many: the rest are under "More places"
    const count = (shown, status) => {
      const n = everyPlace(shown).length;
      const of = everyPlace((every || items).filter((i) => i.status === status)).length;
      return of > n ? `${n} of ${of}` : `${n}`;
    };
    return [eng.length ? { level: null, label: `Needs an engineer (${count(eng, CLASH_STATUS.flag)})`, items: eng } : null,
            site.length ? { level: null, label: `Check on site (${count(site, CLASH_STATUS.withinTolerance)})`, items: site } : null,
            diff.length ? { level: null, label: `Where the plans differ (${count(diff, CLASH_STATUS.planDifference)})`, items: diff } : null].filter(Boolean);
  }
  const by = new Map();
  for (const it of items || []) {
    const key = it.level == null ? '' : it.level;
    if (!by.has(key)) by.set(key, []);
    by.get(key).push(it);
  }
  const keyed = [...by.keys()].filter((k) => k !== '');
  const order = keyed.every((k) => building.includes(k)) ? [...keyed].sort((a, b) => building.indexOf(a) - building.indexOf(b)) : sortLevels(keyed);
  if (by.has('')) order.push('');
  return order.map((k) => ({
    level: k === '' ? null : k,
    label: k === '' ? 'Floor not stated' : levelLabel(k),
    flags: countClash(by.get(k)).flags,
    fine: countClash(by.get(k)).withinTolerance,
    differ: countClash(by.get(k)).planDifferences,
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

// A name the program gave ("wall_stud_line", "duct-run") becomes words. A dash the drawings or a sentence print is part of
// what is said: "floors 4-6", "S-110.00" and "W-15" stay as they are.
function humanize(s) {
  const raw = String(s || '').replace(/_+/g, ' ').trim();
  const t = /^[a-z]+(?:-[a-z]+)+$/.test(raw) ? raw.replace(/-/g, ' ') : raw;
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
 *                (one that ran out of time is not that: the server may be up and still counting)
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
  if (bare && (/^(?:ECONNABORTED|ETIMEDOUT)$/.test(bare.code || '') || /timeout|timed out/i.test(bare.message || ''))) return { state: 'failed', status: null, slow: true };
  return { state: isOfflineError(bare) ? 'offline' : 'failed', status: null };
}

export const STATE_WORDS = {
  unavailable: 'Not ready yet: coming soon.',
  forbidden: 'Your account cannot open this. Ask an admin.',
  offline: 'You are offline. Connect to the internet and try again.',
  failed: 'Could not load this. Tap to try again.',
};

// ── the plan reading (plan-glyphs) ───────────────────────────────────────────

export const PLAN_READING_TAKES = 'up to an hour and a half';

function dateWords(iso) {
  const d = new Date(iso);
  if (!iso || Number.isNaN(d.getTime())) return null;
  return monthDay(d, true);
}

/** "Dec 15" (this year) or "Dec 15, 2025"; null when there is no usable date. `now` is for tests. */
export function shortDate(iso, now = new Date()) {
  const d = new Date(iso);
  if (!iso || Number.isNaN(d.getTime())) return null;
  return monthDay(d, d.getFullYear() !== now.getFullYear());
}

/**
 * "about 20 minutes left", from the seconds the status route estimates.
 * '' when there is no estimate: never a guess.
 */
export function etaWords(seconds) {
  const s = Number(seconds);
  if (seconds == null || seconds === '' || !Number.isFinite(s) || s < 0) return '';
  if (s < 60) return 'less than a minute left';
  const m = Math.round(s / 60);
  if (m <= 1) return 'about 1 minute left';
  if (m < 10) return `about ${m} minutes left`;
  if (m < 60) return `about ${Math.round(m / 5) * 5} minutes left`;
  const h = Math.round(m / 30) / 2;
  if (h === 1) return 'about 1 hour left';
  return `about ${h % 1 ? `${Math.floor(h)} and a half` : h} hours left`;
}

/**
 * GET .../plan-glyphs/status -> what the screen needs to know:
 *   { running, last_written_at, rows, reindex_in_flight,
 *     progress: { sheets_done, sheets_total, eta_s, ... } | null,
 *     last_result: { result: 'ok'|'failed'|'aborted'|'unknown'|'running', ended_at, error, why } }
 * hasData: the drawings have been read at least once. updatedAt: when, as an ISO string.
 */
export function describePlanReading(status) {
  const s = status && typeof status === 'object' ? status : null;
  if (!s) {
    return { known: false, queued: false, waitingLine: '', running: false, hasData: false, updatedAt: null, failedLast: false, stoppedLast: false, interrupted: false, stoppedWords: null,
             busyReindex: false, heldWhy: '', progressLine: '', done: 0, total: 0, fraction: null, etaLine: '', technical: '', reason: '', refused: false };
  }
  const lr = s.last_result && typeof s.last_result === 'object' ? s.last_result : {};
  const p = s.progress && typeof s.progress === 'object' ? s.progress : null;
  const done = Number(p && p.sheets_done) || 0;
  const total = Number(p && p.sheets_total) || 0;
  const stamp = lr.result === 'ok' && lr.ended_at ? lr.ended_at : (s.last_written_at || null);
  // A reading over no usable page is not a reading, whatever it recorded.
  const nothing = !!s.no_usable_pages && !(Number(s.rows) > 0);
  const hasData = !nothing && (lr.result === 'ok' || !!s.last_written_at || Number(s.rows) > 0);
  const busyReindex = !!(s.reindex_in_flight && (!Array.isArray(s.reindex_in_flight) || s.reindex_in_flight.length));
  const running = !!s.running;
  // Waiting its turn: one reading runs at a time across all jobs.
  const q = s.queue && typeof s.queue === 'object' ? s.queue : null;
  const queued = !running && !!q && q.state === 'queued';
  const wait = queued ? etaWords(q.eta_s) : '';
  const waitingLine = queued
    ? `${q.message || 'Your drawings are waiting their turn.'}${wait ? ` About ${wait.replace(/^about /, '').replace(/ left$/, '')} until it starts.` : ''}`
    : '';
  // The server that ran the reading ended (a restart or a crash): the reading STOPPED. It is said so, with a button to start again.
  const interrupted = !running && !queued && lr.interrupted === true;
  // 'aborted', and 'aborted: ...' with what stopped it (backend lib/plan_pass_progress.ENDS).
  const aborted = /^aborted/.test(String(lr.result || ''));
  const failedLast = !running && !queued && (lr.result === 'failed' || aborted || interrupted);
  const said = lr.summary && typeof lr.summary === 'object' ? lr.summary : {};
  const err = lr.error && typeof lr.error === 'object' ? JSON.stringify(lr.error) : (lr.error || lr.why || '');
  return {
    known: true,
    queued,
    waitingLine,
    running,
    hasData,
    cannotRead: nothing && typeof s.refused_reason === 'string' ? s.refused_reason : '',
    updatedAt: hasData && stamp && !Number.isNaN(new Date(stamp).getTime()) ? String(stamp) : null,
    failedLast,
    stoppedLast: failedLast && aborted,
    interrupted,
    stoppedWords: interrupted ? stoppedWords(lr, hasData) : null,
    busyReindex,
    heldWhy: busyReindex && typeof s.held_reason === 'string' ? s.held_reason : '',
    done,
    total,
    fraction: running && total > 0 ? Math.max(0, Math.min(1, done / total)) : null,
    etaLine: running ? etaWords(p && p.eta_s) : '',
    progressLine: running ? (total > 0 ? `Reading the drawings: ${done} of ${total} sheets done.` : 'Reading the drawings.') : '',
    // The engineer's text for "More detail": what the server said went wrong, if it said.
    technical: failedLast ? rawReason(err) : '',
    // Why it ended, always: the server's own words, else what the kind of end means.
    reason: !failedLast ? '' : [said.reason, said.newer].find((w) => typeof w === 'string' && w)
      || (aborted ? 'A drawing was read again while the drawings were being read, so nothing was saved.'
        : 'The app could not finish reading the drawings.'),    // never the crash screen's "Something went wrong"
    refused: failedLast && said.refused === true,
  };
}

/** The job as the reading box names it: its name, else its address ('' while neither is loaded). Whole, whatever its
 *  length: two jobs can differ only at the end (Building A or B, Brooklyn or Queens). The box wraps and scrolls. */
export function jobLabel(project) {
  const clean = (v) => String(v || '').replace(/\s+/g, ' ').trim();
  return clean(project && project.name) || clean(project && project.address);
}

/** The box before a reading. It always names the job: with no job there is no box (null). */
export function runConfirm(job) {
  if (!job) return null;
  return {
    title: `Read the drawings for ${job}?`,
    message: `This reads every sheet of the drawings. It can take ${PLAN_READING_TAKES}. You can leave this screen and come back.`,
    details: [
      'Your Excel list, the 3D building and the problem list are made from the new reading.',
      'If another job is being read, this one waits its turn and starts by itself.',
    ],
    confirmLabel: `Yes, read ${job}`,
    cancelLabel: 'Not now',
  };
}

/** What heads the message after a start was asked for: one that was refused never says it is reading, and one whose
 *  answer was lost on the way says neither. */
export function runHeading(outcome, job = '') {
  if (outcome && outcome.lost) return 'We could not tell if the reading started';
  if (!outcome || !outcome.started) return 'The reading did not start';
  return job ? `Reading the drawings for ${job}` : 'Reading the drawings';
}

/** The server's answer to POST .../plan-glyphs/run, in words (under runHeading). */
export function runOutcome(body, error, job = '') {
  if (error) {
    const status = error.response && Number(error.response.status) > 0 ? error.response.status : 0;
    const detail = error.response && error.response.data && error.response.data.detail;
    // No answer: the request may have reached the server all the same. Nor is a 502, 503 or 504 the server's answer: the
    // gateway before it got none.
    if ([502, 503, 504].includes(status)) return { started: false, lost: true, text: 'No answer came back. If no reading shows here in a minute, try again.' };
    if (!status) return { started: false, lost: true, text: 'No answer came back. Check the internet connection. If no reading shows here in a minute, try again.' };
    if (status === 403 || status === 401) {
      return { started: false, text: 'Your account cannot start a reading. Ask a company admin.' };
    }
    if (status === 409) {
      const reason = detail && typeof detail === 'object' ? detail.reason : null;
      // `plain`: the server's own words (which file waits, and until when).
      if (reason && detail.plain) return { started: false, text: String(reason) };
      return { started: false, text: reason ? plainReason(reason) : 'The drawings are still being sorted. Try again in a little while.' };
    }
    return { started: false, text: 'Tap the button to try again.' };
  }
  if (body && body.started === true && body.queued) {
    return { started: true, text: `${job ? `${job}: ` : ''}${body.message || 'Your drawings are waiting their turn.'} You can leave this screen; the reading starts by itself.` };
  }
  if (body && body.started === true) {
    return { started: true, text: `Reading started${job ? ` for ${job}` : ''}. It can take ${PLAN_READING_TAKES}. You can leave this screen.` };
  }
  // `plain`: the server wrote the reason for this screen (which file, why, what to do).
  const why = body && body.reason ? (body.plain ? String(body.reason) : plainReason(body.reason)) : null;
  return { started: false, text: why || 'Tap the button to try again.' };
}

// ── the one next step (the big box at the top of the screen) ─────────────────

/**
 * What the top of the screen says and offers, from the plan-reading status.
 *   kind: 'checking' | 'unread' | 'reading' | 'failed' | 'ready' | 'problem'
 *   button: { label, action: 'run' | 'retry', disabled, why } or null. `why` is the plain
 *   reason a button is switched off; it is always printed beside it.
 * `load` is the status part's load state; `mayRun` is the run gate; `online` the connection.
 */
const NOT_CHECKED = 'The drawings could not be checked just now';
export function readingHero({ load, reading, mayRun, online, starting, now, known, job, jobWhy }) {
  const offlineWhy = 'Connect to the internet first.';
  // `known` false = the real answer has not come yet: no read button may show before it does.
  if (load === 'loading' || (load === 'ok' && known === false)) return { kind: 'checking', title: 'Checking this job...', body: '', button: null };
  if (load !== 'ok') {
    const words = {
      offline: [NOT_CHECKED, 'Connect to the internet, then tap "Try again".'],
      forbidden: ['Your account cannot open this', 'Ask a company admin.'],
      unavailable: ['This is not ready yet', 'It is coming soon.'],
    }[load] || [NOT_CHECKED, 'Tap "Try again".'];
    const canRetry = load === 'offline' || load === 'failed';
    return { kind: 'problem', title: words[0], body: words[1],
             button: canRetry ? { label: 'Try again', action: 'retry', disabled: false, why: '' } : null };
  }
  const r = reading || describePlanReading(null);
  const noRun = mayRun ? '' : 'Ask a company admin to read the drawings.';
  const runButton = (label) => {
    if (!mayRun) return null;
    if (starting) return { label, action: 'run', disabled: true, busy: true, why: '' };
    if (!online) return { label, action: 'run', disabled: true, why: offlineWhy };
    // The box behind the button names the job: until the job is known, the button waits (`job` '' = not loaded).
    if (job === '') return { label, action: 'run', disabled: true, why: jobWhy || 'Getting the name of this job.' };
    if (r.busyReindex) return { label, action: 'run', disabled: true, why: r.heldWhy || 'The drawings are still being sorted. Try again in a little while.' };
    return { label, action: 'run', disabled: false, why: '' };
  };
  if (r.running) {
    // How far it is and how long it takes is the run's to say (readingProgress.js): one bar, one time.
    return {
      kind: 'reading', title: 'Reading the drawings now', body: 'Getting how far it is.',
      note: 'You can leave this screen and come back. The reading keeps going.', button: null,
    };
  }
  if (r.queued) {
    return {
      kind: 'waiting', title: `Waiting to read the drawings${job ? ` for ${job}` : ''}`, body: r.waitingLine,
      note: 'You can leave this screen and come back. The reading starts by itself.', button: null,
    };
  }
  // No page of any drawing could be read: say why, and offer no reading that would be refused.
  if (r.cannotRead) return { kind: 'problem', title: 'The drawings cannot be read yet', body: r.cannotRead, note: noRun, button: null };
  if (r.interrupted) {
    const w = r.stoppedWords;
    const button = runButton(w.startLabel);
    return { kind: 'failed', title: w.title, body: `${w.body}${button ? ` Tap "${button.label}" to read the drawings again.` : ''}`, note: noRun, button };
  }
  if (r.failedLast) {
    const button = runButton('Try again');
    const old = r.hasData ? ' The lists below are from the reading before.' : '';
    // Only a button that is there is named, and only once.
    const next = !button || /try again/i.test(r.reason) ? ''
      : r.refused ? ` Then tap "${button.label}".`
        : ` Tap "${button.label}".${r.stoppedLast ? '' : ' If it stops again, tell the LeveLog office.'}`;
    return {
      kind: 'failed',
      title: r.stoppedLast ? 'The last reading was stopped' : 'The last reading did not finish',
      body: `${r.reason}${next}${old}`,
      note: noRun, button,
    };
  }
  if (!r.hasData) {
    return {
      kind: 'unread', title: 'Start here: read the drawings',
      body: `LeveLog reads every sheet of your drawings. Then you get the Excel list, the 3D building and the problem list. It can take ${PLAN_READING_TAKES}. You can leave this screen.`,
      note: noRun, button: runButton('Read the drawings'),
    };
  }
  const when = shortDate(r.updatedAt, now);
  return {
    kind: 'ready', title: when ? `Drawings read on ${when}` : 'The drawings have been read',
    body: '', note: noRun, button: null, again: runButton('Read the drawings again'),
  };
}

/** "Update from drawings" beside the changed-drawings box starts the same reading as the button of the top box, so it is
 *  on and off with it, for the same reason. Off with a reason when the top box offers no reading at all. */
export function updateButton(hero) {
  const same = hero.again || (hero.button && hero.button.action === 'run' ? hero.button : null);
  if (same) return { disabled: !!same.disabled, why: same.why || '' };
  return { disabled: true, why: hero.button ? `Tap "${hero.button.label}" first.` : `${String(hero.title || '').replace(/\.+$/, '')}.` };
}

// ── the three cards ──────────────────────────────────────────────────────────

/**
 * What each big card says about itself. `load` is a part's load state
 * ('loading'|'ok'|'unavailable'|'forbidden'|'offline'|'failed'). Returns
 * { tone: 'wait'|'idle'|'ready'|'none'|'warn'|'stop', badge, note, detail } - the badge is
 * a whole plain sentence (never cut: the screen wraps it), the note is "Updated Dec 15" or '',
 * and `detail` is the server's own words, kept for the "More detail" tap.
 */
// The drawings WERE read, and nothing of this kind is stored: that is not "waiting". What is true then, by what is missing.
const NOTHING_CAME = {
  model: 'Cannot be made from these drawings. No walls, structure, rooms or pipes could be read from them. '
    + 'If the floor plans are not in this job, add them and read the drawings again. Otherwise ask the office.',
  problems: 'The last reading made no list of problems. Read the drawings again, or ask the office.',
};
function notReady(reason, finished, kind) {
  const plainLine = plainReason(reason);
  if (isNotReadReason(reason)) return finished ? { tone: 'stop', permanent: true, badge: NOTHING_CAME[kind] } : { tone: 'idle', badge: NOT_READ_BADGE };
  const perm = finished ? permanentReason(reason) : null;
  if (!perm && kind === 'model' && !isRecognizedReason(reason)) return { tone: 'stop', badge: 'Not ready yet. "More detail" says why.' };      // the server's own words, never a guess at what to do
  if (perm) return { tone: 'stop', permanent: true, badge: `Cannot be made from these drawings. ${perm.why} ${perm.next}` };
  return { tone: 'stop', badge: `Not ready yet: ${plainLine}` };
}

function detailOf(reason) {
  return officeText(reason);
}

function loadBadge(load) {
  if (load === 'loading') return { tone: 'wait', badge: 'Checking...', note: '' };
  if (load === 'unavailable') return { tone: 'stop', badge: 'Not ready yet: coming soon', note: '' };
  if (load === 'offline') return { tone: 'stop', badge: 'You are offline', note: '' };
  if (load === 'ok') return { tone: 'wait', badge: 'Checking...', note: '' };
  if (load === 'forbidden') return { tone: 'stop', badge: 'Your account cannot open this', note: '' };
  return { tone: 'stop', badge: 'Could not load. Tap to try again.', note: '' };
}

/**
 * `takeoff`: the counts behind the workbook, { load, data: { checked, not_checked } } from
 * GET .../takeoff-summary. The badge says what the list HOLDS: the green "Ready" is for
 * checked items only. The downloads stay open either way, because the list of what could not
 * be checked is itself useful.
 */
function itemWords(n) {
  return `${n} ${n === 1 ? 'item' : 'items'}`;
}

/** The walls of a set without wall layers, floor by floor, as the server words them (the downloads print the same
 * words): the length, who confirmed it or why there is none yet, and what was left out. */
export function wallFloorLines(data) {
  const floors = data && data.walls && Array.isArray(data.walls.floors) ? data.walls.floors : [];
  return floors.map((f) => [f.line, f.left_out, f.check].filter(Boolean).join(' ')).filter(Boolean);
}

/** What the finished numbers are: read by the app, checked by a person, never one word for both. */
function foundWords(checked, person) {
  if (!person) return `${itemWords(checked)} read from the drawings`;
  if (person >= checked) return `${itemWords(checked)} checked by a person`;
  return `${itemWords(checked - person)} read from the drawings, ${person} checked by a person`;
}

export function quantitiesCard({ load, reading, now, takeoff }) {
  if (load !== 'ok') {
    const b = loadBadge(load);
    // The status could not be read, but the workbook may still be there: leave the download open.
    return { ...b, canOpen: load !== 'loading' && load !== 'offline' };
  }
  const r = reading || describePlanReading(null);
  if (r.running) return { tone: 'wait', badge: 'Being made now. It is ready when the reading is done.', note: '', canOpen: false };
  if (!r.hasData) {
    return r.failedLast
      ? { tone: 'stop', badge: 'Not ready yet: the last reading did not finish', note: '', canOpen: false }
      : { tone: 'idle', badge: NOT_READ_BADGE, note: '', canOpen: false };
  }
  const when = shortDate(r.updatedAt, now);
  const note = when ? `Updated ${when}` : '';
  const t = takeoff || { load: 'unavailable', data: null };
  if (t.load === 'loading') return { tone: 'wait', badge: 'Counting what was read...', note, canOpen: true };
  const d = t.load === 'ok' && t.data && typeof t.data === 'object' ? t.data : null;
  const checked = d ? Math.max(0, Math.floor(Number(d.checked) || 0)) : null;
  const left = d ? Math.max(0, Math.floor(Number(d.not_checked) || 0)) : null;
  if (checked === null) {
    // The counts could not be had: say only what is known. Nothing here is promised as checked.
    if (t.load === 'failed' || t.load === 'offline') {
      return { tone: 'idle', note, canOpen: true, retry: true,
               badge: t.load === 'offline' ? 'You are offline, so the counts could not be loaded.'
                 : 'The counts could not be loaded just now. Tap "Try again". The list can still be downloaded.' };
    }
    return { tone: 'idle', badge: 'The list can be downloaded. It says how each number was found, or that it is not finished.', note, canOpen: true };
  }
  const leftOut = leftOutList(d, left);
  const person = Math.min(checked, Math.max(0, Math.floor(Number(d.checked_by_person) || 0)));
  const byPerson = person ? ` ${person} of them ${person === 1 ? 'was' : 'were'} checked by a person.` : '';
  // One plain line per trade, each comparing like with like (types of types, rooms of rooms): from the server.
  const lines = tradeLines(d);
  const wallLines = wallFloorLines(d);
  if (lines.length) {
    const anyCounted = d.by_trade.some((t) => t && Number(t.counted) > 0);
    // a count that is "at least" is still a count: the list above shows it
    const atLeast = d.by_trade.some((t) => t && Number(t.at_least) > 0);
    const soFar = d.by_trade.some((t) => t && Number(t.so_far) > 0);        // a person said walls are missing or wrong: it can go up or down
    if (!anyCounted && soFar && !atLeast) {
      return { tone: 'warn', canOpen: true, note, leftOut, lines, wallLines,
               badge: 'No count is final yet. The ones that say "not settled" are what is counted so far.'
                 + `${left > 0 ? ' Open "What was left out" to see what is missing and why.' : ''}` };
    }
    if (!anyCounted && atLeast) {
      return { tone: 'warn', canOpen: true, note, leftOut, lines, wallLines,
               badge: 'No count is final yet. The ones that say "at least" are what could be read so far.'
                 + `${left > 0 ? ' Open "What was left out" to see what is missing and why.' : ''}` };
    }
    if (!anyCounted) {
      return { tone: 'warn', canOpen: true, note, leftOut, lines, wallLines,
               badge: 'Nothing could be counted from these drawings yet. Open "What was left out" below to see what and why.' };
    }
    if (left === 0 && checked > 0 && lines.every((l) => !/ left out| not counted|could not be matched|nothing could be counted/i.test(l))) {
      return { tone: 'ready', badge: `Ready: ${foundWords(checked, person)}`, note, canOpen: true, leftOut, lines, wallLines };
    }
    return { tone: 'warn', canOpen: true, note, leftOut, lines, wallLines,
             badge: `Part of this could be counted. The lines below say how much, trade by trade.${left > 0 ? ' Open "What was left out" to see what is missing and why.' : ''}` };
  }
  if (checked === 0) {
    return { tone: 'warn', canOpen: true, note, leftOut,
             badge: left === 0 ? 'Nothing could be counted from these drawings. No tags, rooms or lists to count were found in them.'
               : 'Nothing could be counted from these drawings yet. Open "What was left out" below to see what and why.' };
  }
  if (left === 0) return { tone: 'ready', badge: `Ready: ${foundWords(checked, person)}`, note, canOpen: true, leftOut };
  const total = checked + left;
  // "Ready" is only for a list that is whole. Most of it left out is said first, in plain words.
  const badge = checked * 2 < total
    ? `Only some items could be counted: ${checked} counted, ${left} left out (rooms, tags and sheets, one by one). Open "What was left out" below to see what is missing and why.`
    : `${itemWords(checked)} counted. ${left} more (rooms, tags and sheets, one by one) were left out. Open "What was left out" below to see which and why.`;
  return { tone: 'warn', badge: `${badge}${byPerson}`, note, canOpen: true, leftOut };
}

/**
 * The headline, trade by trade. `by_trade` is a list on the takeoff-summary answer: [{ trade, text, counted, of, unit }],
 * `text` a plain sentence ("Doors and windows: 11 of 15 types counted."). Each compares like with like: types
 * of types, rooms of rooms, never one ratio across different things. Without the list (an older server) it is [].
 */
export function tradeLines(data) {
  const rows = data && Array.isArray(data.by_trade) ? data.by_trade : [];
  return rows.map((t) => (t && typeof t.text === 'string' ? t.text.trim() : '')).filter(Boolean);
}

/**
 * The lines the takeoff left out, grouped by plain reason, for the screen.
 * `left_out` is an optional list on the takeoff-summary answer: [{ trade, what, count }], one row per
 * (trade, reason). The summary route does not send it yet; without it `available` is false and the screen
 * points to the PDF, which ends with the "Not checked" list.
 * Returns { total, available, groups: [{ reason, count, parts: [{ trade, count }] }] }.
 */
export function leftOutList(data, total) {
  const rows = data && Array.isArray(data.left_out) ? data.left_out : null;
  if (!rows || !rows.length) return { total: total || 0, available: false, groups: [] };
  const by = new Map();
  for (const r of rows) {
    if (!r || typeof r !== 'object') continue;
    const n = Math.max(0, Math.floor(Number(r.count) || 0)) || 1;
    const reason = humanize(plain(rawReason(r.what))) || 'No reason was given';
    const g = by.get(reason) || { reason, count: 0, parts: [] };
    g.count += n;
    const trade = plain(rawReason(r.trade));
    if (trade) g.parts.push({ trade, count: n });
    by.set(reason, g);
  }
  const groups = [...by.values()].sort((a, b) => b.count - a.count);
  return { total: total || groups.reduce((s, g) => s + g.count, 0), available: groups.length > 0, groups };
}

/** Why the downloads are off, in plain words. */
export function downloadsWhy({ online, load, running }) {
  if (load === 'loading') return 'Checking this job...';
  if (!online) return 'You are offline. Connect to the internet to download.';
  if (load === 'offline' || load === 'failed') return 'The drawings could not be checked just now, so the downloads are off. Tap "Try again" at the top.';
  if (load === 'forbidden') return 'Your account cannot open this. Ask a company admin.';
  return running ? 'Ready after the reading is finished' : 'Ready after the drawings are read';
}

/**
 * The tone of the "Drawings read on ..." pill in the header: the green check is for a reading that gave
 * something usable (a checked list, a 3D building or a finished problem check). The date is true either
 * way; a reading that gave nothing usable is a neutral note, never the success green.
 */
export function readingTone({ quantities, model, problems }) {
  const usable = (c) => !!(c && c.canOpen && ['ready', 'none', 'info', 'warn'].includes(c.tone)
    && !/^Nothing could be/.test(c.badge || '') && !/^The list can be downloaded/.test(c.badge || ''));
  return usable(quantities) || usable(model) || usable(problems) ? 'ready' : 'info';
}

export function modelCard({ load, model, now, finished }) {
  if (load !== 'ok' || !model) return { ...loadBadge(load), canOpen: load === 'failed' };
  if (model.status === 'not_ready' && NEVER_MADE.test(model.reason || '')) return { tone: 'warn', badge: 'The 3D building could not be made.', note: 'The app tries again when a drawing or an answer changes.', detail: '', canOpen: false };
  if (model.preparing === 'first') return { tone: 'wait', badge: 'The building is being made', note: 'It comes here by itself.', detail: '', canOpen: false };
  if (model.status !== 'ready') {
    return { ...notReady(model.reason || NOT_READ_REASON, finished, 'model'), note: '', detail: detailOf(model.reason), canOpen: false };
  }
  const dates = model.tracks.map((t) => t.madeOn).filter(Boolean).sort();
  const when = shortDate(model.madeOn || dates[dates.length - 1], now);
  const part = model.preparing ? { yes: 'A new one is being made.', failed: 'The new one could not be made.' }[model.preparing] : model.note ? `One set of drawings could not be built. ${isRecognizedReason(model.note) ? plainReason(model.note) : '"More detail" says why.'}` : '';
  return { tone: 'ready', badge: 'Ready', note: [when ? `Updated ${when}` : '', part].filter(Boolean).join(' '),
           detail: model.note ? officeText(model.note) : '', canOpen: true };
}

/** What an item rests on, in words. The server sends the sheets and titles of its pair (or, for an older row, a line). */
export function basisWords(b) {
  if (!b) return '';
  if (typeof b !== 'object') return String(b);
  const sheets = (v) => (Array.isArray(v) ? v : [v]).filter(Boolean).map(String).join(', ');
  return [sheets(b.s) ? `Structure: ${sheets(b.s)}` : '', sheets(b.p) ? `Pipes: ${sheets(b.p)}` : ''].filter(Boolean).join('. ');
}

/** "Nothing was compared: ..." when the check had nothing on one side and the list records no comparison at all, else ''. */
export function nothingCompared(clash) {
  if (((clash && clash.comparisons) || []).some((c) => c.done.length)) return '';
  const got = clash && clash.compared;
  if (got && !(got.frames && got.pipes)) {
    const missing = [!got.pipes && 'no plumbing plans', !got.frames && 'no steel walls or braces'].filter(Boolean);
    return `${LABELS.nothingCompared}: ${missing.join(' and ')} were read`;
  }
  return clash && clash.noFloorChecked ? `${LABELS.nothingCompared}: no floor could be checked` : '';
}

/** Under an empty list of ONE set: what was compared, or that the list proves nothing. */
export function emptyClashLine(clash, set) {
  const done = comparedFor(clash, set);
  if (done.length) return `Compared: ${done.map(plain).join('; ')}.`;
  return bothSides(clash) ? LABELS.comparedLine : LABELS.comparedUnknown;
}

/** `set`: the chosen drawing set; the count is for that set only. */
export function problemsCard({ load, clash, set, now, finished, answered }) {
  if (load !== 'ok' || !clash) return { ...loadBadge(load), canOpen: load === 'failed', count: 0 };
  if (clash.status !== 'ready') {
    // Written for the reader already: shown as it is, never reworded into a general "not ready".
    if (String(clash.reason || '').startsWith(LABELS.nothingCompared)) {
      return { tone: 'warn', badge: clash.reason, note: '', canOpen: false, count: 0 };
    }
    return { ...notReady(clash.reason || NOT_READ_REASON, finished, 'problems'), note: '', detail: detailOf(clash.reason), canOpen: false, count: 0 };
  }
  const mine = filterClash(clash.items, { track: set });
  const { flags } = countClash(mine);
  const when = shortDate(clash.computedAt, now);
  const note = when ? `Updated ${when}` : '';
  // concrete the app could not read is said beside the count: the list is never shown as complete or clean over it
  const styles = styleNotesFor(clash, set);
  const unread = [floorsNotChecked(clash, set), unreadFor(clash, set).lines.length ? 'some concrete not read' : '',
    styles.some((r) => r.styleNote === 'not looked') ? 'some shapes not looked at' : ''].filter(Boolean).join(', ');
  const beside = (badge) => [badge, unread].filter(Boolean).join(', ');
  // a place where a pipe goes into something the app could not name is counted beside the list, never left to an empty list
  const spots = openPlaces(clash, set);
  const toSee = spots ? `${spots} ${mine.length ? 'more ' : ''}place${spots === 1 ? '' : 's'} to check on site` : '';
  if (mine.length === 0) {
    if (neverCompared(clash, set)) return { tone: 'warn', badge: [nothingCompared(clash) || (noRecord(clash) ? 'Not known what was compared' : 'These drawings were not compared'), toSee].filter(Boolean).join(', '), note, canOpen: true, count: 0 };
    const part = floorsInPart(clash, set) || (floorsNotChecked(clash, set) ? '' : sheetsNotCompared(clash, set));
    const open = unread || toSee || part;
    // Never the green of "all good": an empty list only speaks for what the app could check.
    return { tone: open ? 'warn' : 'info', badge: beside([open ? 'Nothing found yet' : LABELS.noProblems, toSee, part].filter(Boolean).join(', ')),
      note: [note, styles.length ? 'Shapes in a drawing style the app does not know are not listed' : ''].filter(Boolean).join('. '), canOpen: true, count: 0 };
  }
  // Some are answered: both numbers, and never the green of "all good", whatever the answers say.
  const said = toCheckWords(answered);
  if (said) return { tone: 'warn', badge: beside(said), note, canOpen: true, count: flags };
  if (mine.every((i) => i.title)) {
    // CONCRETE: two counts, the ones for an engineer and the ones to measure on site
    const { withinTolerance, planDifferences } = countClash(mine);
    const parts = [flags ? `${flags} for an engineer` : '', withinTolerance ? `${withinTolerance} to check on site` : '',
                   planDifferences ? `${planDifferences} where the plans differ` : ''].filter(Boolean);
    if (toSee) parts.push(toSee);
    return { tone: 'warn', badge: beside(parts.join(', ')), note, canOpen: true, count: flags };
  }
  const { withinTolerance: site } = countClash(mine);
  const plain_ = [flags ? toCheckLine(flags) : '', site ? `${site} to check on site` : ''].filter(Boolean).join(', ');
  return { tone: 'warn', badge: beside([plain_, toSee].filter(Boolean).join(', ')), note, canOpen: true, count: flags };
}

// ── the takeoff ──────────────────────────────────────────────────────────────

export function downloadErrorText(error) {
  const c = classifyFailure(error);
  if (c.state === 'unavailable') return 'The Excel list is not ready yet.';
  return STATE_WORDS[c.state] || STATE_WORDS.failed;
}
