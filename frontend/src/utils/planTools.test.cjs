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
ok(M.canUsePlanTools({ role: 'pm' }) && M.canUsePlanTools({ role: 'pm', pm_access: 'assigned' }),
  'a Site Manager / PM on assigned jobs too (Roy 2026-12-14: admins and admin-permission accounts, PM and SM)');
ok(!M.canUsePlanTools({ role: 'cp' }) && !M.canUsePlanTools({ role: 'superintendent' })
  && !M.canUsePlanTools(null) && !M.canUsePlanTools({ role: 'site_device' }), 'not CP, super, device, nobody');
ok(M.canUsePlanTools({ role: 'owner', is_platform_operator: true }) && !M.canUsePlanTools({ role: 'owner' }),
  'the operator by the flag, never the retired "owner" role');
ok(M.canRunPlanReading({ role: 'admin' }) && M.canRunPlanReading({ role: 'pm', pm_access: 'full' })
  && !M.canRunPlanReading({ role: 'pm' }) && !M.canRunPlanReading({ role: 'pm', pm_access: 'assigned' })
  && !M.canRunPlanReading({ role: 'superintendent' }) && !M.canRunPlanReading({ role: 'cp' }),
  'running the reading stays admin / full-access PM: an assigned PM sees results, not the button');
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
ok(m.tracks[0].track === 'post_co' && m.tracks[1].track === 'filed', 'the latest drawings are listed first (they are the default)');
ok(m.tracks[1].label === 'Drawings filed with the city' && m.tracks[0].label === 'Latest drawings (after changes)', 'each set is named in plain words');
ok(m.tracks[0].refused[0].why === 'no section printed' && m.tracks[0].heightsBasis === 'printed elevations',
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
ok(M.sortLevels(new Set(c.items.map((i) => i.level))).join() === 'BELOW_SLAB,MEZZANINE,FLOOR_2,FLOOR_10,ROOF',
  'levels run basement, mezzanine, floors in NUMERIC order (2 before 10), roof last');
ok(M.clashTracks(c.items).join() === 'filed,post_co', 'the sets present');
const f1 = M.filterClash(c.items, { track: 'filed', level: 'FLOOR_2' });
ok(f1.length === 1 && f1[0].id === 'a', 'filter by set and level');
ok(M.filterClash(c.items, { track: 'post_co' }).every((i) => i.track === 'post_co'), 'a set filter never lets the other set in');
const cnt = M.countClash(M.filterClash(c.items, { track: 'filed' }));
ok(cnt.flags === 4 && cnt.withinTolerance === 1, 'counts: unknown counted as a flag');
ok(M.toCheckLine(8) === '8 to check' && M.toCheckLine(0) === 'Nothing to check', 'the count in plain words');

// ── the words ────────────────────────────────────────────────────────────────
ok(M.clashStatusLabel('flag') === 'Ask the engineer', 'flag wording');
ok(M.clashStatusLabel('within_tolerance') === 'Probably fine, check on site', 'within-margin wording');
ok(M.levelLabel('FLOOR_2') === 'Floor 2' && M.levelLabel('MEZZANINE') === 'Mezzanine' && M.levelLabel('3') === 'Level 3'
  && M.levelLabel(null) === 'No level', 'level labels');
ok(M.lengthWords(3.5) === '3 1/2 in' && M.lengthWords(18) === '1 ft 6 in' && M.lengthWords(12) === '1 ft' && M.lengthWords(30.25) === '2 ft 6 1/2 in'
  && M.lengthWords(null) === '' && M.lengthWords(-1) === '', 'lengths are said in feet and inches');
ok(M.plain('Residual 2 sigma; registration of the sheet-pair on post-CO track, a refused, unverified, verified modelled glyph with inconsistencies and tolerance, filed set')
  .search(/residual|sigma|registration|sheet-pair|post-CO|track|refused|verified|modelled|glyph|inconsisten|tolerance|filed set/i) === -1,
  'server words are scrubbed to plain ones');
ok(M.shortReason('The plan reading has not run for this project. More words after that.') === 'The plan reading has not run for this project'
  && M.shortReason('') === '' && M.shortReason('x'.repeat(200)).length <= 70, 'a reason is one short sentence');

// ── the drawing sets: one at a time, latest first ────────────────────────────
ok(M.setOptions(['filed', 'post_co']).map((o) => o.label).join() === 'Latest drawings,City-filed drawings', 'the switch: latest, then city-filed');
ok(M.defaultSet(['filed', 'post_co']) === 'post_co' && M.defaultSet(['filed']) === 'filed' && M.defaultSet([]) === null, 'the default is the latest drawings when there are any');

// ── a problem, in a line ─────────────────────────────────────────────────────
const itm = M.normalizeClash({ status: 'ready', items: [
  { id: 'a', level: 'FLOOR_2', track: 'filed', a: 'Duct D-1', b: 'Beam B-4', where: 'Gridline C/4, sheet M-102.00', status: 'flag',
    note: 'Overlap about 3.5 in.', overlap_in: 3.5, sheets: ['M-102.00', 'S-201.00'], pair_basis: 'both drawn on the same grid', residual_in: 0.4 }] }).items[0];
ok(M.meetsLine(itm) === 'Duct D-1 meets Beam B-4', 'one line: what meets what');
ok(M.whereWords(itm) === 'Floor 2, Gridline C/4', 'where, in words, without the drawing sheet');
const det = M.itemDetails(itm);
ok(det.map((r) => r.label).join() === 'Where,How far they overlap,Drawings,Based on,Note' && det[1].value === '3 1/2 in' && det[2].value === 'M-102.00, S-201.00',
  'the numbers and sheets live under Details, in feet and inches');
ok(!JSON.stringify(det).includes('0.4'), 'the leftover-gap number is not shown');
ok(M.itemDetails({}).length === 0, 'an item with nothing to say has no Details');
const grp = M.groupByFloor([
  { id: '1', level: 'FLOOR_10', status: 'flag' }, { id: '2', level: 'FLOOR_2', status: 'within_tolerance' },
  { id: '3', level: 'FLOOR_2', status: 'flag' }, { id: '4', level: null, status: 'flag' }, { id: '5', level: 'ROOF', status: 'flag' }]);
ok(grp.map((g) => g.label).join() === 'Floor 2,Floor 10,Roof,Floor not stated', 'grouped by floor, lowest first, floor-not-stated last');
ok(grp[0].items.map((i) => i.id).join() === '3,2', 'inside a floor the ones to check come first');
const pg = M.pageGroups(grp, 3);
ok(pg.reduce((n, g) => n + g.items.length, 0) === 3 && pg.length === 2, 'paging cuts across floors');

// ── the three cards ──────────────────────────────────────────────────────────
const NOW = new Date('2026-12-20T12:00:00Z');
const rd = (o) => M.describePlanReading(o);
const none = { running: false, last_written_at: null, rows: 0, last_result: { result: 'unknown' }, reindex_in_flight: [] };
const done = { running: false, last_written_at: '2026-12-15T10:00:00Z', rows: 5, last_result: { result: 'ok', ended_at: '2026-12-15T10:40:00Z' }, reindex_in_flight: [] };
const q1 = M.quantitiesCard({ load: 'ok', reading: rd(none), height: { inches: 120 }, heightLoad: 'ok', now: NOW });
ok(q1.badge === 'Not ready yet: drawings not read yet' && q1.canOpen === false && q1.tone === 'stop', 'quantities: nothing read yet -> a short sentence');
const q2 = M.quantitiesCard({ load: 'ok', reading: rd(done), height: { inches: 120 }, heightLoad: 'ok', now: NOW });
ok(q2.badge === 'Ready' && q2.note === 'Updated Dec 15' && q2.canOpen && !q2.needsHeight, 'quantities: ready, with the date');
ok(M.quantitiesCard({ load: 'ok', reading: rd(done), height: { inches: null }, heightLoad: 'ok', now: NOW }).needsHeight === true
  && M.quantitiesCard({ load: 'ok', reading: rd(done), height: null, heightLoad: 'unavailable', now: NOW }).needsHeight === false,
  'quantities: no floor height -> square feet need it; a server without the setting never asks');
ok(/reading the drawings now/.test(M.quantitiesCard({ load: 'ok', reading: rd({ running: true, progress: { sheets_done: 1, sheets_total: 9 } }), now: NOW }).badge), 'quantities: reading now');
ok(/did not finish/.test(M.quantitiesCard({ load: 'ok', reading: rd({ running: false, last_result: { result: 'failed' } }), now: NOW }).badge), 'quantities: a failed reading says so');
ok(M.quantitiesCard({ load: 'loading' }).tone === 'wait' && M.quantitiesCard({ load: 'offline' }).badge === 'You are offline'
  && /Tap to try again/.test(M.quantitiesCard({ load: 'failed' }).badge) && /coming soon/.test(M.quantitiesCard({ load: 'unavailable' }).badge), 'quantities: loading, offline, failed, not deployed');
const mc = M.modelCard({ load: 'ok', model: M.normalizeModel({ status: 'ready', made_at: '2026-12-05T10:00:00Z', tracks: [{ track: 'filed', url: '/a' }] }), now: NOW });
ok(mc.badge === 'Ready' && mc.note === 'Updated Dec 5' && mc.canOpen, '3D card: ready and its date');
ok(M.modelCard({ load: 'ok', model: M.normalizeModel({ status: 'not_ready', reason: 'The plan reading has not run. More.' }) }).badge === 'Not ready yet: The plan reading has not run'
  && !M.modelCard({ load: 'ok', model: M.normalizeModel({ status: 'not_ready', reason: 'x' }) }).canOpen, '3D card: not ready is one short sentence and does not open');
const cl = M.normalizeClash({ status: 'ready', computed_at: '2026-12-03T15:00:00Z', items: [
  { id: 'a', track: 'post_co', status: 'flag' }, { id: 'b', track: 'post_co', status: 'flag' }, { id: 'c', track: 'post_co', status: 'within_tolerance' }, { id: 'd', track: 'filed', status: 'flag' }] });
const pc = M.problemsCard({ load: 'ok', clash: cl, set: 'post_co', now: NOW });
ok(pc.badge === '2 to check' && pc.count === 2 && pc.note === 'Updated Dec 3' && pc.canOpen, 'problems card: the count for the chosen set only');
ok(M.problemsCard({ load: 'ok', clash: cl, set: 'filed', now: NOW }).badge === '1 to check', 'problems card: the other set has its own count');
ok(M.problemsCard({ load: 'ok', clash: M.normalizeClash({ status: 'ready', items: [] }), set: 'post_co', now: NOW }).badge === 'None found', 'problems card: none found');
ok(M.problemsCard({ load: 'ok', clash: M.normalizeClash({ status: 'ready', items: [{ id: 'w', track: 'post_co', status: 'within_tolerance' }] }), set: 'post_co', now: NOW }).badge === 'Nothing to check',
  'problems card: only "probably fine" items is nothing to check');
const pn = M.problemsCard({ load: 'ok', clash: M.normalizeClash({ status: 'not_ready', reason: 'The last run could not finish. Why.' }), set: 'post_co', now: NOW });
ok(pn.badge === 'Not ready yet: The last run could not finish' && !pn.canOpen && pn.count === 0, 'problems card: not ready shows only the reason');
ok(pc.tone === 'warn' && M.problemsCard({ load: 'ok', clash: cl, set: 'filed', now: NOW }).tone === 'warn',
  'a problem count above 0 is amber (warn), never the green of all-good');
ok(M.problemsCard({ load: 'ok', clash: M.normalizeClash({ status: 'ready', items: [{ id: 'w', track: 'post_co', status: 'within_tolerance' }] }), set: 'post_co', now: NOW }).tone === 'none'
  && M.problemsCard({ load: 'ok', clash: M.normalizeClash({ status: 'ready', items: [] }), set: 'post_co', now: NOW }).tone === 'none',
  'green only when there is nothing to check');
const longWhy = 'The plan reading has not been run for this project yet, so there is nothing to build a model from at all.';
const sr = M.shortReason(longWhy);
ok(sr.length <= 70 && sr.endsWith('\u2026') && !/\s\u2026$/.test(sr) && longWhy.startsWith(sr.slice(0, -1)) && /\w\u2026$/.test(sr) && longWhy[sr.length - 1] === ' ',
  'a long reason is cut at a word, at about 70 characters, ending with an ellipsis');
ok(M.fullReason(longWhy) === longWhy && M.fullReason('Short one.') === '', 'the full text goes under Details only when the card line is cut');
const mcLong = M.modelCard({ load: 'ok', model: M.normalizeModel({ status: 'not_ready', reason: longWhy }) });
ok(mcLong.badge.length <= 'Not ready yet: '.length + 70 && mcLong.detail === longWhy, 'the card carries the full reason as its detail');
ok(M.marginLine('Moving any wall 1 in would change 3 of the 24 items listed.') === '3 of these 24 depend on less than an inch. Check those on site.'
  && !/sensitivity|tolerance/i.test(M.marginLine('Sensitivity: tolerance 1 in')), 'the margin line, said plainly');
ok(M.shortDate('2026-12-15T10:00:00Z', NOW) === 'Dec 15' && M.shortDate('2025-03-02T10:00:00Z', NOW) === 'Mar 2, 2025' && M.shortDate('x', NOW) === null, 'short dates');

// ── a tapped part ────────────────────────────────────────────────────────────
ok(M.plainPart({ class: 'struct_post', level: 'FLOOR_2', tag: 'P1' }).name === 'Steel post P1' && M.plainPart({ class: 'struct_post', level: 'FLOOR_2' }).where === 'Floor 2', 'a post is a steel post');
ok(M.plainPart({ class: 'wall_stud_line' }).name === 'Wall' && M.plainPart({ class: 'plumbing_stack' }).name === 'Plumbing stack' && M.plainPart({ kind: 'beam' }).name === 'Beam', 'plain names');
ok(M.plainPart({ class: 'mystery_thing' }).name === 'Mystery thing' && M.plainPart(null).name === 'Part of the building' && M.plainPart({}).where === '', 'an unknown part is named from itself, never invented');

// ── failures: 404 is "not available yet", not an error ───────────────────────
const http = (status) => ({ response: { status } });
ok(M.classifyFailure(http(404)).state === 'unavailable', '404 -> not available yet');
ok(M.classifyFailure(http(403)).state === 'forbidden' && M.classifyFailure(http(401)).state === 'forbidden', '403 -> refused for this account');
ok(M.classifyFailure(http(500)).state === 'failed' && M.classifyFailure(http(503)).state === 'failed', '5xx -> failed (retry)');
ok(M.classifyFailure({ request: {}, message: 'Network Error', code: 'ERR_NETWORK' }).state === 'offline', 'no answer -> offline');
ok(M.classifyFailure({ request: {}, response: { status: 0 }, message: 'Network Error', code: 'ERR_NETWORK' }).state === 'offline',
  'a browser network failure (response object with status 0) is offline, not a server failure');
ok(M.classifyFailure(new TypeError('x is not a function')).state === 'failed', 'a client-side throw is a failure, not "offline"');
ok(/Not ready yet/.test(M.STATE_WORDS.unavailable) && !/error/i.test(M.STATE_WORDS.unavailable),
  '"not ready yet" does not call itself an error');

// ── the plan reading ─────────────────────────────────────────────────────────
const d1 = rd(done);
ok(d1.hasData && d1.updatedAt === '2026-12-15T10:40:00Z' && !d1.running && !d1.busyReindex && !d1.failedLast, 'last reading: has data, and when');
const d2 = rd({ running: true, progress: { sheets_done: 12, sheets_total: 40 }, last_result: { result: 'running' } });
ok(d2.running && d2.progressLine === 'Updating now: 12 of 40 drawings done.', 'progress while running');
ok(rd({ running: false, last_result: { result: 'failed', ended_at: '2026-12-01T00:00:00Z' } }).failedLast === true, 'failed is remembered');
ok(rd({ running: false, last_result: { result: 'unknown' } }).hasData === false, 'no record means no data');
ok(rd({ running: false, last_written_at: '2026-12-03T15:00:00Z', last_result: { result: 'unknown' } }).hasData === true, 'data written without a recorded end still counts as data');
ok(rd({ reindex_in_flight: [{ job_id: 1 }] }).busyReindex === true && rd({ reindex_in_flight: [] }).busyReindex === false, 're-index in flight blocks a start');
ok(rd(null).known === false, 'no status read');
ok(/about an hour/.test(M.RUN_CONFIRM.message) && !/start reading|read the plans/i.test(M.RUN_CONFIRM.title), 'the confirmation says how long it takes');
ok(M.runOutcome({ started: true }, null).started === true, 'run: started');
ok(/already running/.test(M.runOutcome({ started: false, reason: 'a pass is already running' }, null).text), 'run: the server\'s reason');
ok(/cannot start/.test(M.runOutcome(null, http(403)).text) && /sorted/.test(M.runOutcome(null, { response: { status: 409, data: { detail: {} } } }).text),
  'run: 403 and 409 in words');
ok(/offline/.test(M.runOutcome(null, { request: {}, code: 'ERR_NETWORK' }).text), 'run: offline');

// ── wiring: reachable, lazy, and never in the main bundle ────────────────────
const screen = read('app/projects/[id]/plan-tools.jsx');
const project = read('app/project/[id].jsx');
ok(/canUsePlanTools\(user\) \? \[\{ title: 'Takeoff & Model'[^\n]*\/plan-tools`/.test(project)
  && project.indexOf("title: 'Plans & Files'") < project.indexOf("title: 'Takeoff & Model'"),
  'the project screen opens it, from the tile after Plans & Files, for the allowed roles only');
ok(/canUsePlanTools\(user\)/.test(screen) && /canRunPlanReading\(user\)/.test(screen), 'the screen holds the same gates');
ok(/disabled=\{!canStart \|\| !isOnline\}/.test(screen) && /const canStart = mayRun\b/.test(screen), 'the update button is behind the run gate');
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
// Every word on the screen: the quoted strings and the JSX text, not the code around them.
function onScreenWords(src) {
  const code = src.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '').replace(/\{\/\*[\s\S]*?\*\/\}/g, '');
  const out = [];
  for (const m of code.matchAll(/'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\]|\\.)*)`/g)) out.push((m[1] || m[2] || m[3] || '').replace(/\$\{[^}]*\}/g, ''));
  for (const m of code.matchAll(/>([^<>{}]*[A-Za-z][^<>{}]*)</g)) out.push(m[1]);
  return out.filter((t) => /\s|^[A-Z]/.test(t)).join('\n');
}
const BANNED = /\b(track|registration|residual|sigma|sensitivity|refused|verified|modelled|inconsisten\w*|glyphs?|sheet-pairs?|tolerance|post-CO|filed set)\b|\bpass(ed|es)?\b|\bfail(ed|s|ure)?\b|100\s*%|accurate|guarantee/i;
const words = onScreenWords(screen) + '\n' + onScreenWords(read('src/components/ModelViewer.web.jsx')) + '\n' + onScreenWords(read('src/components/ModelViewer.jsx'));
const bad = words.split('\n').filter((l) => BANNED.test(l.replace(/width: '100%'/g, '').replace(/did not finish/g, '')));
ok(bad.length === 0, `the screen and the viewers never say a word Roy banned: ${bad.slice(0, 3).join(' | ') || 'clean'}`);
const helperWords = [
  M.clashStatusLabel('flag'), M.clashStatusLabel('within_tolerance'), M.RUN_CONFIRM.title, M.RUN_CONFIRM.message, ...M.RUN_CONFIRM.details,
  ...Object.values(M.STATE_WORDS), ...Object.values(M.TRACK_LABELS), ...M.SET_CHOICES.map((c) => c.label), M.FLOOR_HEIGHT_HELP,
  M.quantitiesCard({ load: 'ok', reading: rd(none) }).badge, M.quantitiesCard({ load: 'ok', reading: rd({ running: true }) }).badge,
  M.floorHeightConfirm(120).message, M.floorHeightConfirm(null).message, M.describeFloorHeight(null).line, M.downloadErrorText(http(404)),
].join('\n');
ok(!BANNED.test(helperWords.replace(/did not finish/g, '')), 'the helper wording never says a banned word');
ok(/Drawings disagree with each other/.test(screen) && /What we could not check/.test(screen) && /What is not shown/.test(screen)
  && /Which drawings\?/.test(screen) && /Start over/.test(screen) && /Drag to turn\. Pinch to zoom\./.test(screen)
  && /Set the floor height to get square feet/.test(screen) && /Update from drawings/.test(screen), 'the plain words Roy asked for are on the screen');
ok(/\{seen3d && cardM\.canOpen \?/.test(screen) && /useEffect\(\(\) => \{ if \(openCard === '3d'\) setSeen3d\(true\)/.test(screen),
  'the 3D viewer (and so three and the model file) mounts only after the 3D card is opened');
ok(/useState\(false\);\s*\n\s*useEffect\(\(\) => \{ if \(openCard/.test(screen) && !/<ModelViewer[\s\S]{0,40}$/.test(screen.split('return (\n    <AnimatedBackground>')[0]),
  'nothing mounts the viewer before the screen has chosen what to show');
ok(/minHeight: 52/.test(screen) && /minHeight: 48/.test(screen) && !/minHeight: 4[0-7]\b|height: 4[0-7]\b/.test(screen.replace(/ActivityIndicator/g, '')), 'touch targets are 48 points or more');
ok(!/horizontal/.test(screen), 'no sideways-scrolling rows (floor buttons wrap)');

// ── floor to floor height, made-on dates, inconsistencies (coordinator additions) ─
ok(M.parseFeetInches("10'-0\"").inches === 120 && M.parseFeetInches("10' 6\"").inches === 126 && M.parseFeetInches('10-6').inches === 126
  && M.parseFeetInches('10').inches === 120 && M.parseFeetInches('126in').inches === 126 && M.parseFeetInches('10ft 6in').inches === 126, 'feet and inches parse to inches');
ok(M.parseFeetInches('').inches === null && M.parseFeetInches('  ').inches === null, 'blank clears');
ok(/between 6'-0" to 20'-0"|between 6'-0" and|6'-0" to 20'-0"/.test(M.parseFeetInches("5'-0\"").error) && M.parseFeetInches("21'-0\"").error && M.parseFeetInches('abc').error,
  'out of range 72..240 and junk are refused with the range in words');
ok(M.parseFeetInches("6'-0\"").inches === 72 && M.parseFeetInches("20'-0\"").inches === 240, 'the range ends are allowed');
ok(M.formatFeetInches(120) === "10'-0\"" && M.formatFeetInches(126) === "10'-6\"", 'inches shown as feet and inches');
const fh = M.describeFloorHeight({ floor_to_floor_in: 120, confirmed_by: 'Pat Manager', confirmed_at: '2026-12-10T15:00:00Z' });
ok(fh.line === "10'-0\". Set by Pat Manager on Dec 10, 2026." && fh.inches === 120, 'who set it and when, from the server');
ok(M.describeFloorHeight({ floor_to_floor_in: null }).inches === null && /square feet/.test(M.describeFloorHeight(null).line), 'unset says linear feet only');
ok(/not ceiling height/.test(M.FLOOR_HEIGHT_HELP) && /square feet/.test(M.FLOOR_HEIGHT_HELP), 'the help line says what it is and what it is for');
ok(/10'-0"/.test(M.floorHeightConfirm(120).title) && /10'-0"/.test(M.floorHeightConfirm(120).message) && /Clear/.test(M.floorHeightConfirm(null).title), 'the confirmation states the value');
ok(M.floorSaveError({ response: { status: 422, data: { detail: "Must be 6'-0\" to 20'-0\"" } } }) === "Must be 6'-0\" to 20'-0\"", 'a 422 shows the server\'s message');
ok(/6'-0" to 20'-0"/.test(M.floorSaveError({ response: { status: 422, data: { detail: { code: 'x' } } } })), 'a 422 with no plain message still gives the range');
const made = M.normalizeClash({ status: 'ready', computed_at: '2026-12-03T15:00:00Z', summary: { flags: 1, within_tolerance: 0, sensitivity: 'A 1 in change flips 3 items.' },
  items: [{ id: 'a', track: 'filed', status: 'flag' }], inconsistencies: [{ id: 'i1', level: 'FLOOR_3', track: 'filed', where: 'Stack S-2', note: 'off the other floors' }] });
ok(M.shortDate(made.computedAt, new Date('2026-12-20')) === 'Dec 3' && made.summary.sensitivity === 'A 1 in change flips 3 items.', 'the date the list was made, and the margin line');
ok(made.inconsistencies.length === 1 && made.inconsistencies[0].where === 'Stack S-2' && made.items.length === 1, 'inconsistencies are kept apart from items');
const stale = M.normalizeClash({ status: 'not_ready', reason: 'the last pass could not run the comparison', computed_at: '2026-01-01T00:00:00Z',
  items: [{ id: 'old', status: 'flag' }], inconsistencies: [{ id: 'o' }], not_checked: [{ what: 'Roof', why: 'standing limit' }] });
ok(stale.status === 'not_ready' && stale.items.length === 0 && stale.inconsistencies.length === 0 && stale.computedAt === null && /could not run/.test(stale.reason)
  && stale.notChecked.length === 1, 'not_ready shows the reason and NO items, even when items are present');
ok(M.shortDate(null) === null && M.shortDate('garbage') === null, 'no date given, none shown');
const mm = M.normalizeModel({ status: 'ready', made_at: '2026-12-05T10:00:00Z', tracks: [{ track: 'filed', url: '/a', computed_at: '2026-12-04T10:00:00Z' }] });
ok(M.shortDate(mm.tracks[0].madeOn, new Date('2026-12-20')) === 'Dec 4' && M.shortDate(mm.madeOn, new Date('2026-12-20')) === 'Dec 5', 'model made-on date, per track or overall');
const ms = M.normalizeModel({ status: 'not_ready', reason: 'rebuild failed', made_at: '2026-01-01T00:00:00Z', tracks: [{ track: 'filed', url: '/old.glb' }] });
ok(ms.status === 'not_ready' && ms.tracks.length === 0 && ms.madeOn === undefined && ms.reason === 'rebuild failed', 'a not_ready model never shows an old model');
const scr = read('app/projects/[id]/plan-tools.jsx');
ok(/Drawings disagree with each other/.test(scr) && /heightPart\.loadState !== 'unavailable'/.test(scr), 'the screen has the disagreements section, and hides Settings height on 404');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
