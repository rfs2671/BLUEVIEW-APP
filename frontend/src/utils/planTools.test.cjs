// Run: node src/utils/planTools.test.cjs
// Takeoff & Model: who sees it, how the model and clash answers are read, what
// each state says, and that the entry point and the lazy 3D library are wired.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const M = loadEsm('src/utils/planTools.js');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}

// ── who: the server's rule on takeoff.xlsx, plan-glyphs/status and /run ─────
ok(M.canUsePlanTools({ role: 'admin' }), 'a company admin');
ok(M.canUsePlanTools({ role: 'pm', pm_access: 'full' }), 'a PM set to "Same as admin"');
ok(!M.canUsePlanTools({ role: 'pm' }) && !M.canUsePlanTools({ role: 'pm', pm_access: 'assigned' }),
  'a PM on "Assigned jobs only" is refused by the server, so not shown it');
ok(!M.canUsePlanTools({ role: 'cp' }) && !M.canUsePlanTools({ role: 'superintendent' })
  && !M.canUsePlanTools(null) && !M.canUsePlanTools({ role: 'site_device' }), 'not CP, super, device, nobody');
ok(M.canUsePlanTools({ role: 'owner', is_platform_operator: true }) && !M.canUsePlanTools({ role: 'owner' }),
  'the operator by the flag, never the retired "owner" role');
ok(M.canRunPlanReading({ role: 'admin' }) && !M.canRunPlanReading({ role: 'pm' }), 'running the reading: same gate');
// The predicate must agree with the app's own isCompanyAdmin for every role.
const auth = read('src/context/AuthContext.js');
ok(/export function isCompanyAdmin\(user\) \{\s*return isAccountAdmin\(user\) \|\| isFullAccessPm\(user\);/.test(auth),
  'AuthContext.isCompanyAdmin is still admin/operator/full PM (planTools mirrors it)');

// ── the model answer ─────────────────────────────────────────────────────────
const MODEL = {
  status: 'ready', reason: null,
  tracks: [
    { track: 'post_co', label: 'Owner', url: '/api/projects/p1/plan-model3d/post_co.glb', elements: { joist: 3 },
      refused: [{ what: 'Roof framing', why: 'no section printed' }], heights_basis: 'printed elevations' },
    { track: 'filed', label: 'Filed', url: '/api/projects/p1/plan-model3d/filed.glb', elements: { wall: 2, joist: 5 }, refused: [] },
  ],
};
const m = M.normalizeModel(MODEL);
ok(m.status === 'ready' && m.tracks.length === 2, 'a ready model has its tracks');
ok(m.tracks[0].track === 'filed' && m.tracks[1].track === 'post_co', 'the filed set is listed first');
ok(m.tracks[0].label === 'Filed set' && /Owner's set/.test(m.tracks[1].label), 'each set is named in plain words');
ok(m.tracks[1].refused[0].why === 'no section printed' && m.tracks[1].heightsBasis === 'printed elevations',
  'refusals and the heights basis come through');
const nr = M.normalizeModel({ status: 'not_ready', reason: 'plan reading has not run', tracks: [] });
ok(nr.status === 'not_ready' && nr.reason === 'plan reading has not run', 'not ready keeps the server\'s reason');
ok(M.normalizeModel({ status: 'ready', tracks: [] }).status === 'not_ready', '"ready" with no file is not ready');
ok(M.normalizeModel({ status: 'ready', tracks: [{ track: 'filed', label: 'x' }] }).status === 'not_ready',
  'a track with no url is not a model');
ok(M.normalizeModel(null).status === 'not_ready' && M.normalizeModel('x').status === 'not_ready'
  && M.normalizeModel({ status: 'weird' }).status === 'not_ready', 'junk is not ready, never a crash');
ok(M.normalizeModel({ status: 'ready', tracks: [{ track: 'filed', url: '/a' }, { track: 'filed', url: '/b' }] }).tracks.length === 1,
  'one track is never listed twice');

// ── the clash answer ─────────────────────────────────────────────────────────
const CLASH = {
  status: 'ready', reason: null, summary: { flags: 2, within_tolerance: 1 },
  items: [
    { id: 'a', level: 'FLOOR_2', track: 'filed', a: 'Duct D-1', b: 'Beam B-4', where: 'Gridline C/4', status: 'flag', note: 'overlap 3 in' },
    { id: 'b', level: 'FLOOR_10', track: 'filed', a: 'Pipe P-9', b: 'Wall W-2', where: 'Corridor', status: 'within_tolerance', note: '' },
    { id: 'c', level: 'FLOOR_2', track: 'post_co', a: 'Duct D-1', b: 'Beam B-5', where: 'C/5', status: 'flag', note: '' },
    { id: 'd', level: 'BELOW_SLAB', track: 'filed', a: 'x', b: 'y', where: '', status: 'surprise', note: '' },
    { id: 'e', level: 'ROOF', track: 'filed', a: 'x', b: 'y', where: '', status: 'flag', note: '' },
    { id: 'f', level: 'MEZZANINE', track: 'filed', a: 'x', b: 'y', where: '', status: 'flag', note: '' },
  ],
  not_checked: [{ what: 'Sprinkler heads', why: 'no sheet' }],
};
const c = M.normalizeClash(CLASH);
ok(c.status === 'ready' && c.items.length === 6 && c.summary.flags === 2 && c.summary.withinTolerance === 1, 'a ready list');
ok(c.items[3].status === 'flag', 'a status the app does not know is kept as a FLAG, never as cleared');
ok(M.normalizeClash({ status: 'not_ready', reason: 'no model yet' }).reason === 'no model yet', 'not ready keeps its reason');
ok(M.normalizeClash(undefined).status === 'not_ready', 'no answer is not ready');
ok(c.notChecked[0].what === 'Sprinkler heads', 'what was not checked is kept');
ok(M.levelsOf(c.items).join() === 'BELOW_SLAB,MEZZANINE,FLOOR_2,FLOOR_10,ROOF',
  'levels run basement, mezzanine, floors in NUMERIC order (2 before 10), roof last');
ok(M.clashTracks(c.items).join() === 'filed,post_co', 'the sets present, filed first');
const f1 = M.filterClash(c.items, { track: 'filed', level: 'FLOOR_2' });
ok(f1.length === 1 && f1[0].id === 'a', 'filter by set and level');
ok(M.filterClash(c.items, { track: 'post_co' }).every((i) => i.track === 'post_co'), 'a set filter never lets the other set in');
const cnt = M.countClash(M.filterClash(c.items, { track: 'filed' }));
ok(cnt.flags === 4 && cnt.withinTolerance === 1, 'counts: unknown counted as a flag');
ok(M.clashCountsLine({ flags: 1, withinTolerance: 0 }) === '1 item flagged for engineer review, 0 within drawing tolerance (verify on site)',
  'the counts line');

// ── the words ────────────────────────────────────────────────────────────────
ok(M.clashStatusLabel('flag') === 'Flag for engineer review', 'flag wording');
ok(M.clashStatusLabel('within_tolerance') === 'Within drawing tolerance, verify on site', 'tolerance wording');
const allWords = [
  M.clashStatusLabel('flag'), M.clashStatusLabel('within_tolerance'), M.clashCountsLine({ flags: 3, withinTolerance: 4 }),
  ...M.TAKEOFF_COVERS, M.RUN_CONFIRM.message, ...M.RUN_CONFIRM.details, ...Object.values(M.STATE_WORDS),
  M.elementStatusLabel('verified'), M.elementStatusLabel('unverified'), M.elementStatusLabel('provisional'),
].join(' ');
ok(!/\bpass(ed|es)?\b|\bfail(ed|s|ure)?\b|100\s*%|accurate|guarantee/i.test(allWords.replace(/did not finish/g, '')),
  'no pass / fail / 100% / accurate anywhere in the shared wording');
ok(/not verified - refused/i.test(M.TAKEOFF_COVERS.join(' ')), 'the takeoff says refused lines are listed as not verified - refused');
ok(M.levelLabel('FLOOR_2') === 'Floor 2' && M.levelLabel('MEZZANINE') === 'Mezzanine' && M.levelLabel('3') === 'Level 3'
  && M.levelLabel(null) === 'No level', 'level labels');

// ── a tapped element ─────────────────────────────────────────────────────────
const el = M.elementInfo({ class: 'wall_stud_line', sheet: 'A-104.00', level: 'FLOOR_2', quantity_status: 'verified', tag: 'W1' });
ok(el.kind === 'Wall stud line' && el.sheet === 'A-104.00' && el.level === 'Floor 2' && el.status === 'Confirmed from the drawing' && el.tag === 'W1',
  'kind, sheet, level, status');
ok(M.elementInfo({}).sheet === 'Sheet not recorded' && M.elementInfo({}).status === 'Status not recorded' && M.elementInfo(null).kind === 'Element',
  'a missing field is said to be missing, not guessed');
ok(M.elementStatusLabel('unverified') === 'Not verified, verify on site' && M.elementStatusLabel('count not printed') === 'Not verified, verify on site',
  'unverified is never shown as confirmed');
ok(M.elementStatusLabel('provisional_on_floor_to_EL_pairing') === 'Provisional, verify on site', 'provisional says verify on site');
ok(M.elementInfo({ kind: 'beam', status: 'verified' }).kind === 'Beam', 'kind/status keys win when the model carries them');
ok(M.elementCounts({ joist: 5, wall: 2, none: 0 })[0].kind === 'Joist' && M.elementCounts({ none: 0 }).length === 0, 'element counts');

// ── failures: 404 is "not available yet", not an error ───────────────────────
const http = (status) => ({ response: { status } });
ok(M.classifyFailure(http(404)).state === 'unavailable', '404 -> not available yet');
ok(M.classifyFailure(http(403)).state === 'forbidden' && M.classifyFailure(http(401)).state === 'forbidden', '403 -> refused for this account');
ok(M.classifyFailure(http(500)).state === 'failed' && M.classifyFailure(http(503)).state === 'failed', '5xx -> failed (retry)');
ok(M.classifyFailure({ request: {}, message: 'Network Error', code: 'ERR_NETWORK' }).state === 'offline', 'no answer -> offline');
ok(M.classifyFailure({ request: {}, response: { status: 0 }, message: 'Network Error', code: 'ERR_NETWORK' }).state === 'offline',
  'a browser network failure (response object with status 0) is offline, not a server failure');
ok(M.classifyFailure(new TypeError('x is not a function')).state === 'failed', 'a client-side throw is a failure, not "offline"');
ok(/not been switched on|Not available yet/.test(M.STATE_WORDS.unavailable) && !/error/i.test(M.STATE_WORDS.unavailable),
  '"not available yet" does not call itself an error');

// ── the plan reading ─────────────────────────────────────────────────────────
const d1 = M.describePlanReading({ running: false, last_written_at: '2026-12-03T15:00:00Z',
  last_result: { result: 'ok', ended_at: '2026-12-03T15:00:00Z' }, reindex_in_flight: [] });
ok(/finished on Dec 3, 2026/.test(d1.lines[0]) && !d1.running && !d1.busyReindex, 'last reading: date and status');
const d2 = M.describePlanReading({ running: true, progress: { sheets_done: 12, sheets_total: 40 }, last_result: { result: 'running' } });
ok(d2.running && d2.lines[0] === 'Reading now: 12 of 40 sheets done.', 'progress while running');
ok(/did not finish/.test(M.describePlanReading({ running: false, last_result: { result: 'failed', ended_at: '2026-12-01T00:00:00Z', error: 'boom' } }).lines[0]),
  'failed is said as did not finish');
ok(/No plan reading is recorded/.test(M.describePlanReading({ running: false, last_result: { result: 'unknown' } }).lines[0]), 'no record');
ok(/did not record how that reading ended/.test(M.describePlanReading({ running: false, last_written_at: '2026-12-03T15:00:00Z', last_result: { result: 'unknown' } }).lines[0]),
  'data with no recorded end is not called finished');
ok(M.describePlanReading({ reindex_in_flight: [{ job_id: 1 }] }).busyReindex === true && M.describePlanReading({ reindex_in_flight: [] }).busyReindex === false,
  're-index in flight blocks a start');
ok(M.describePlanReading(null).known === false, 'no status read');
ok(/about an hour/.test(M.RUN_CONFIRM.message), 'the confirmation says how long it takes');
ok(M.runOutcome({ started: true }, null).started === true, 'run: started');
ok(/already running/.test(M.runOutcome({ started: false, reason: 'a pass is already running' }, null).text), 'run: the server\'s reason');
ok(/not allowed/.test(M.runOutcome(null, http(403)).text) && /re-indexed/.test(M.runOutcome(null, { response: { status: 409, data: { detail: {} } } }).text),
  'run: 403 and 409 in words');
ok(/offline/.test(M.runOutcome(null, { request: {}, code: 'ERR_NETWORK' }).text), 'run: offline');

// ── wiring: reachable, lazy, and never in the main bundle ────────────────────
const screen = read('app/projects/[id]/plan-tools.jsx');
const project = read('app/project/[id].jsx');
ok(/canUsePlanTools\(user\) \? \[\{ title: 'Takeoff & Model'[^\n]*\/plan-tools`/.test(project)
  && project.indexOf("title: 'Plans & Files'") < project.indexOf("title: 'Takeoff & Model'"),
  'the project screen opens it, from the tile after Plans & Files, for the allowed roles only');
ok(/canUsePlanTools\(user\)/.test(screen) && /canRunPlanReading\(user\)/.test(screen), 'the screen holds the same gates');
const web = read('src/components/ModelViewer.web.jsx');
ok(/import\('three'\)/.test(web) && /import\('three\/examples\/jsm\/loaders\/GLTFLoader\.js'\)/.test(web), 'the 3D library is a dynamic import');
const stat = /^\s*import[^;]*from\s+['"]three(\/[^'"]*)?['"]/m;
const walk = (d, out = []) => {
  for (const n of fs.readdirSync(d, { withFileTypes: true })) {
    if (n.name === 'node_modules') continue;
    const p = path.join(d, n.name);
    if (n.isDirectory()) walk(p, out); else if (/\.(jsx?|tsx?)$/.test(n.name) && !/\.test\./.test(n.name)) out.push(p);
  }
  return out;
};
const staticThree = [...walk(path.join(ROOT, 'src')), ...walk(path.join(ROOT, 'app'))]
  .filter((p) => stat.test(fs.readFileSync(p, 'utf8')));
ok(staticThree.length === 0, `no file imports three statically (that would be in everyone's bundle): ${staticThree.join(', ') || 'none'}`);
ok(!/from 'three/.test(read('src/components/ModelViewer.jsx')) && !/three/.test(read('src/components/ModelViewer.jsx').replace(/[^\n]*\/\/[^\n]*|\/\*[\s\S]*?\*\//g, '')),
  'the phone version has no 3D library');
ok(/"three": "\d/.test(read('package.json')) && !/react-native-gl|expo-gl|expo-three/.test(read('package.json')),
  'three is exact-pinned, pure JavaScript, and no native module was added');
ok(!/\bpass(ed|es)?\b|\bfail(ed|s|ure)?\b|pass\/fail|100%|accurate/i.test(screen.replace(/width: '100%'/g, '').replace(/'failed'|\.failed/g, '').replace(/\/\/[^\n]*/g, '')),
  'the screen\'s own text has no pass, fail, 100% or accurate');
ok(/The 3D model is not ready\. \$\{model\.reason/.test(screen) && /The clash list is not ready\. \$\{clash\.reason/.test(screen),
  'a not-ready part prints the server\'s reason');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
