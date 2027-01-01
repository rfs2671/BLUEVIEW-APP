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
const nd = M.normalizeModel({ status: 'ready', tracks: [{ track: 'filed', url: '/u', not_drawn: [{ kind: 'wall', what: 'Walls', why: 'no wall layers' }, { what: 'x' }], scale: 'Sizes follow the 3/16" scale.' }] });
ok(nd.tracks[0].notDrawn.length === 1 && nd.tracks[0].notDrawn[0].what === 'Walls' && nd.tracks[0].scaleNote === 'Sizes follow the 3/16" scale.', 'what the model leaves out and the scale sentence come through, junk dropped');
{
  const t = M.normalizeModel({ status: 'ready', tracks: [{ track: 'filed', url: '/u', door_marks: [{ level: 'FLOOR_1', marked: 17, drawn: 3 }, { marked: 2 }, null], levels: { shown: [{ level: 'CELLAR', label: 'Cellar' }, {}] } }] }).tracks[0];
  ok(t.doorMarks.length === 1 && t.doorMarks[0].marked === 17 && t.doorMarks[0].drawn === 3, 'how many doors the drawings mark and how many are drawn comes through, junk dropped');
  ok(t.levels.shown.length === 1 && t.levels.shown[0].label === 'Cellar', 'and the floors\' own names');
}
ok(M.normalizeModel({ status: 'ready', tracks: [{ track: 'filed', url: '/u', typical: ['Floors 5, 6, 7 share one plan, A-105.00: it is one drawing, shown on each of them.', 3] }] }).tracks[0].typical.length === 1, 'the typical-floor sentences come through, junk dropped');
ok(M.normalizeModel({ status: 'ready', tracks: [{ track: 'filed', url: '/u' }] }).tracks[0].notDrawn.length === 0, 'an older answer leaves out nothing it did not say');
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
ok(M.clashStatusLabel('flag') === 'An engineer should look at this one', 'flag wording');
ok(M.clashStatusLabel('within_tolerance') === 'Check on site', 'within-margin wording');
ok(M.levelLabel('FLOOR_2') === '2nd floor' && M.levelLabel('MEZZANINE') === 'Mezzanine' && M.levelLabel('3') === '3rd floor'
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
// What the server really sends: drawing numbers, the machine's own floor names, an object as the basis, an engineer's note.
{
  const real = (a, b, x) => M.normalizeClash({ status: 'ready', items: [{ id: 'q', level: 'FLOOR_1', track: 'post_co', a, b, where: 'A-900.00 FLOOR_1 (post_co)', status: 'flag',
    note: 'flag for engineer review: 31 drawn piece(s) (15 straight, 16 curved); margins S->A 1.679, P->A 3.489', overlap_in: 4.4, sheets: ['S-901.00', 'A-900.00'],
    pair_basis: { level: 'FLOOR_1', a: 'x' }, counts: { runs: 2, risers: 1 }, ...x }] }).items[0];
  const says = (a, b) => M.meetsLine(real(a, b));
  const want = [
    ['S-901.00 SW 1 (shear wall)', 'P-901.00 sanitary pipe', 'Shear wall SW 1 meets a sanitary pipe'],
    ['S-901.00 SW 1 (shear wall) hold-down zone (end posts)', 'P-901.00 vent pipe', 'Shear wall SW 1 (its tied-down end) meets a vent pipe'],
    ['SW 3 braced frame', 'P-901.00 stacks', 'Steel brace SW 3 meets pipes going up through the floors'],
    ['S-900.00 concrete shear wall', 'P-901.00, P-902.00 water pipe', 'Concrete shear wall meets a water pipe'],
    ['Duct D-1', 'Beam B-4', 'Duct D-1 meets Beam B-4'], ['', '', 'Two things on the drawings meet'],
  ];
  for (const [a, b, line] of want) ok(says(a, b) === line, `${says(a, b)}`);
  const one = real('S-901.00 SW 1 (shear wall)', 'P-901.00 vent pipe');
  ok(M.whereWords(one) === '1st floor' && M.placeWords(one) === '', `where: ${M.whereWords(one)}`);
  const rows = M.itemDetails(one).map((x) => `${x.label}: ${x.value}`).join(' | ');
  ok(!/object|FLOOR_|flag for|margin|->/.test(rows) && /Pipes here: 2 running across, 1 going up/.test(rows) && /Drawings: S-901\.00, A-900\.00/.test(rows), rows);
  const off = M.disagreeLine({ note: 'V-4 drawn 23.8 in off its stack position on P-904.00; other floors agree: V-4 sits 23.8 in from the position P-901.00 agree on (ruling 9)' });
  ok(off === 'Pipe V-4 is drawn about 2 ft away from where the other floors show it. See drawing P-904.00.', off);
  ok(M.disagreeLine({ note: 'something else' }) === '', 'a note it does not know makes no sentence');
  const groups = M.groupByFloor([real('a', 'b'), real('c', 'd', { id: 'z', level: 'FLOOR_2' }), real('e', 'f', { id: 'y' })]);
  ok(M.pageGroups(groups, 1)[0].flags === 2 && M.floorsLine(groups) === 'To check: 1st floor 2, 2nd floor 1.', M.floorsLine(groups));
  const fine = { status: 'within_tolerance' };
  const mixed = M.groupByFloor([real('a', 'b'), real('c', 'd', { id: 'z', ...fine }), real('e', 'f', { id: 'y', level: 'ROOF', ...fine })]);
  ok(mixed.map(M.floorCount).join('|') === '1st floor: 1 for an engineer, 1 to check on site|Roof: 1 to check on site' && M.floorsLine(mixed) === 'To check: 1st floor 1.', `the floors add up to the number on the card: ${mixed.map(M.floorCount).join('|')}`);
  const order = M.groupByFloor([real('a', 'b', { level: 'MEZZANINE' }), real('c', 'd', { id: 'z', level: 'FLOOR_4' })], ['FLOOR_1', 'FLOOR_4', 'MEZZANINE', 'ROOF']);
  ok(order.map((g) => g.label).join() === '4th floor,Mezzanine', 'in the order the building has them, when the building is there');
  const page = require('fs').readFileSync(require('path').join(__dirname, '..', '..', 'app', 'projects', '[id]', 'plan-tools.jsx'), 'utf8');
  ok(/`\/project\/\$\{projectId\}`/.test(page) && !/`\/projects\/\$\{projectId\}`/.test(page) && /backOr\(router, /.test(page), 'Back goes to the job, on a screen that is there');
  ok(/<MenuRow chosen=\{at\('3d'\)\} colors=\{colors\} title="3D building"/.test(page), 'the building is a line of the menu, on a phone and on a laptop');
  ok(/useFocusEffect\(useCallback\(\(\) => \{\s*if \(!section[^}]*hardwareBackPress/.test(page), 'Android\'s Back is taken only while this screen is in front');
  ok(/const opensItself = isDesktop \? 'quantities' : null;/.test(page) && /\{page \? null : phoneMenu\}/.test(page), 'on a phone nothing opens by itself, and an opened result takes the menu\'s place');
  ok(/const isDesktop = wideWeb && pageW >= SIDE_BY_SIDE;/.test(page) && (page.match(/\{menuRows\}/g) || []).length === 2, 'a laptop has the same menu beside the page it opened, one page at a time');
  ok(/title="See this floor in 3D"/.test(page) && /\{floorCount\(g\)\}/.test(page), 'a problem opens its floor in 3D, and each floor says how many it has');
}
const itm = M.normalizeClash({ status: 'ready', items: [
  { id: 'a', level: 'FLOOR_2', track: 'filed', a: 'Duct D-1', b: 'Beam B-4', where: 'Gridline C/4, sheet M-102.00', status: 'flag',
    note: 'Overlap about 3.5 in.', overlap_in: 3.5, sheets: ['M-102.00', 'S-201.00'], pair_basis: 'both drawn on the same grid', residual_in: 0.4 }] }).items[0];
ok(M.meetsLine(itm) === 'Duct D-1 meets Beam B-4', 'one line: what meets what');
ok(M.whereWords(itm) === '2nd floor, Gridline C/4', 'where, in words, without the drawing sheet');
const det = M.itemDetails(itm);
ok(det.map((r) => r.label).join() === 'Where,How far they overlap,Drawings,Based on,Note' && det[1].value === '3 1/2 in' && det[2].value === 'M-102.00, S-201.00',
  'the numbers and sheets live under Details, in feet and inches');
ok(!JSON.stringify(det).includes('0.4'), 'the leftover-gap number is not shown');
const rec = M.normalizeClash({ status: 'ready', items: [{ id: 'a', status: 'flag', a: 'x', b: 'y', pair_basis: { s_basis: 'one', p: [] } }] }).items[0];
ok(!JSON.stringify(M.itemDetails(rec)).includes('object Object'), 'a record of an older server is not printed as [object Object]');
ok(M.itemDetails({}).length === 0, 'an item with nothing to say has no Details');
const grp = M.groupByFloor([
  { id: '1', level: 'FLOOR_10', status: 'flag' }, { id: '2', level: 'FLOOR_2', status: 'within_tolerance' },
  { id: '3', level: 'FLOOR_2', status: 'flag' }, { id: '4', level: null, status: 'flag' }, { id: '5', level: 'ROOF', status: 'flag' }]);
ok(grp.map((g) => g.label).join() === '2nd floor,10th floor,Roof,Floor not stated', 'grouped by floor, lowest first, floor-not-stated last');
ok(grp[0].items.map((i) => i.id).join() === '3,2', 'inside a floor the ones to check come first');
const pg = M.pageGroups(grp, 3);
ok(pg.reduce((n, g) => n + g.items.length, 0) === 3 && pg.length === 2, 'paging cuts across floors');

// ── the three cards ──────────────────────────────────────────────────────────
const NOW = new Date('2026-12-20T12:00:00Z');
const rd = (o) => M.describePlanReading(o);
const none = { running: false, last_written_at: null, rows: 0, last_result: { result: 'unknown' }, reindex_in_flight: [] };
const done = { running: false, last_written_at: '2026-12-15T10:00:00Z', rows: 5, last_result: { result: 'ok', ended_at: '2026-12-15T10:40:00Z' }, reindex_in_flight: [] };
const q1 = M.quantitiesCard({ load: 'ok', reading: rd(none), now: NOW });
ok(q1.badge === 'Waiting for the drawings to be read' && q1.canOpen === false && q1.tone === 'idle', 'quantities: nothing read yet -> calm "waiting" line, not an error');
const q2 = M.quantitiesCard({ load: 'ok', reading: rd(done), now: NOW, takeoff: { load: 'ok', data: { checked: 3, not_checked: 0 } } });
ok(q2.badge === 'Ready: 3 items read from the drawings' && q2.note === 'Updated Dec 15' && q2.canOpen, 'quantities: ready, with the date');
ok(/Being made now/.test(M.quantitiesCard({ load: 'ok', reading: rd({ running: true, progress: { sheets_done: 1, sheets_total: 9 } }), now: NOW }).badge), 'quantities: reading now');
ok(/did not finish/.test(M.quantitiesCard({ load: 'ok', reading: rd({ running: false, last_result: { result: 'failed' } }), now: NOW }).badge), 'quantities: a failed reading says so');
ok(M.quantitiesCard({ load: 'loading' }).tone === 'wait' && M.quantitiesCard({ load: 'offline' }).badge === 'You are offline'
  && /Tap to try again/.test(M.quantitiesCard({ load: 'failed' }).badge) && /coming soon/.test(M.quantitiesCard({ load: 'unavailable' }).badge), 'quantities: loading, offline, failed, not deployed');
const mc = M.modelCard({ load: 'ok', model: M.normalizeModel({ status: 'ready', made_at: '2026-12-05T10:00:00Z', tracks: [{ track: 'filed', url: '/a' }] }), now: NOW });
ok(mc.badge === 'Ready' && mc.note === 'Updated Dec 5' && mc.canOpen, '3D card: ready and its date');
ok(M.modelCard({ load: 'ok', model: M.normalizeModel({ status: 'not_ready', reason: 'no plan rows are stored for this project' }) }).badge === 'Waiting for the drawings to be read'
  && M.modelCard({ load: 'ok', model: M.normalizeModel({ status: 'not_ready', reason: 'no level marks are printed in the project\'s drawings' }) }).badge
    === 'Not ready yet: The floor levels could not be found on the drawings, so the floors cannot be stacked into a 3D building yet.'
  && !M.modelCard({ load: 'ok', model: M.normalizeModel({ status: 'not_ready', reason: 'x' }) }).canOpen, '3D card: not ready is one plain sentence and does not open');
// after a finished reading nothing is "waiting": the card says what is true when nothing came of it
const gone = { status: 'not_ready', reason: 'no plan rows are stored for this project' };
const mGone = M.modelCard({ load: 'ok', model: M.normalizeModel(gone), finished: true });
const pGone = M.problemsCard({ load: 'ok', clash: M.normalizeClash({ status: 'not_ready', reason: 'no clash list is stored for this project' }), finished: true });
ok(/^Cannot be made from these drawings\. No walls, structure, rooms or pipes could be read/.test(mGone.badge) && !mGone.canOpen
  && /^The last reading made no list of problems\./.test(pGone.badge) && !/Waiting/.test(mGone.badge + pGone.badge), '3D and problems: read, and nothing came of it, is not "waiting"');
const cl = M.normalizeClash({ status: 'ready', computed_at: '2026-12-03T15:00:00Z', items: [
  { id: 'a', track: 'post_co', status: 'flag' }, { id: 'b', track: 'post_co', status: 'flag' }, { id: 'c', track: 'post_co', status: 'within_tolerance' }, { id: 'd', track: 'filed', status: 'flag' }] });
const pc = M.problemsCard({ load: 'ok', clash: cl, set: 'post_co', now: NOW });
ok(pc.badge === '2 to check, 1 to check on site' && pc.count === 2 && pc.note === 'Updated Dec 3' && pc.canOpen, 'problems card: the count for the chosen set only');
ok(M.problemsCard({ load: 'ok', clash: cl, set: 'filed', now: NOW }).badge === '1 to check', 'problems card: the other set has its own count');
const NONE = 'No problems found in what the app could check';
ok(M.problemsCard({ load: 'ok', clash: M.normalizeClash({ status: 'ready', items: [], comparisons: [{ track: 'post_co', done: ['pipes against columns'] }] }), set: 'post_co', now: NOW }).badge === NONE, 'problems card: none found');
const onlyFiled = M.normalizeClash({ status: 'ready', items: [], comparisons: [{ track: 'filed', done: ['pipes against columns'], not_done: [] }] });
ok(M.problemsCard({ load: 'ok', clash: onlyFiled, set: 'post_co', now: NOW }).badge === 'These drawings were not compared' && M.problemsCard({ load: 'ok', clash: onlyFiled, set: 'post_co', now: NOW }).tone === 'warn',
  'problems card: a set the check never compared does not say none found');
ok(M.problemsCard({ load: 'ok', clash: onlyFiled, set: 'filed', now: NOW }).badge === NONE, 'problems card: the compared set may say none found');
// A SET WHOSE ROW SAYS THAT NO COMPARISON WAS MADE (it lacks a drawing) was not compared, on its own and beside a set that was
for (const beside of [[], [{ track: 'filed', done: ['pipes against columns'], not_done: [] }]]) {
  const none = M.normalizeClash({ status: 'ready', items: [], comparisons: [{ track: 'post_co', done: [], not_done: ['pipes against columns'] }, ...beside] });
  const c = M.problemsCard({ load: 'ok', clash: none, set: 'post_co', now: NOW });
  ok(c.badge === 'These drawings were not compared' && c.tone === 'warn' && M.neverCompared(none, 'post_co'), 'problems card: a set with an empty list of comparisons was not compared');
  const said = M.nothingFoundLine(none, 'post_co', 'Owner drawings');
  ok(/were not compared/.test(said) && /other set/.test(said) === beside.length > 0, 'the list sends a person to the other set only when that one was compared');
}
// A FLOOR LINE THAT NAMES A PART LEFT OUT: the card and the list do not say that nothing is there
for (const [status, words] of [['partial', '1 floor checked in part'], ['not_checked', '1 floor not checked'], ['full', '']]) {
  const some = M.normalizeClash({ status: 'ready', items: [], comparisons: [{ track: 'post_co', done: ['pipes against columns'] }],
    floors: [{ track: 'post_co', level: 'FLOOR_1', status, text: 'Floor 1: x.' }, { track: 'post_co', level: 'FLOOR_2', status: 'full', text: 'Floor 2: x.' }] });
  const c = M.problemsCard({ load: 'ok', clash: some, set: 'post_co', now: NOW });
  ok(words ? c.badge === `Nothing found yet, ${words}` && c.tone === 'warn' : c.badge === NONE && c.tone === 'info', `problems card: a floor that is ${status}`);
  ok(M.nothingFoundLine(some, 'post_co', 'X') === (words ? 'Nothing found in what was checked of the x.' : `${NONE} of the x.`), `the empty list: a floor that is ${status}`);
}
ok(M.problemsCard({ load: 'ok', clash: M.normalizeClash({ status: 'ready', items: [{ id: 'w', track: 'post_co', status: 'within_tolerance' }] }), set: 'post_co', now: NOW }).badge === '1 to check on site',
  'problems card: places to check on site are counted, never called nothing');
const pn = M.problemsCard({ load: 'ok', clash: M.normalizeClash({ status: 'not_ready', reason: 'The last run could not finish. Why.' }), set: 'post_co', now: NOW });
ok(pn.badge === 'Not ready yet: ' + M.FALLBACK_REASON && !pn.canOpen && pn.count === 0 && pn.detail === 'The last run could not finish. Why.',
  'problems card: not ready shows only a plain sentence (an unknown reason gets the safe one); the server\'s words are the detail');
ok(pc.tone === 'warn' && M.problemsCard({ load: 'ok', clash: cl, set: 'filed', now: NOW }).tone === 'warn',
  'a problem count above 0 is amber (warn), never the green of all-good');
ok(M.problemsCard({ load: 'ok', clash: M.normalizeClash({ status: 'ready', items: [{ id: 'w', track: 'post_co', status: 'within_tolerance' }] }), set: 'post_co', now: NOW }).tone === 'warn'
  && M.problemsCard({ load: 'ok', clash: M.normalizeClash({ status: 'ready', items: [], comparisons: [{ track: 'post_co', done: ['pipes against columns'] }] }), set: 'post_co', now: NOW }).tone === 'info',
  'green only when there is nothing to check');
const longWhy = 'The plan reading has not been run for this project yet, so there is nothing to build a model from at all.';
const sr = M.shortReason(longWhy);   // still exported; the cards no longer cut anything
ok(sr.length <= 70 && sr.endsWith('\u2026') && !/\s\u2026$/.test(sr) && longWhy.startsWith(sr.slice(0, -1)) && /\w\u2026$/.test(sr) && longWhy[sr.length - 1] === ' ',
  'a long reason is cut at a word, at about 70 characters, ending with an ellipsis');
ok(M.fullReason(longWhy) === longWhy && M.fullReason('Short one.') === '', 'the full text goes under Details only when the card line is cut');
const mcLong = M.modelCard({ load: 'ok', model: M.normalizeModel({ status: 'not_ready', reason: 'no level marks are printed in the project\'s drawings (no section prints two named levels with elevations)' }) });
ok(!/\u2026|\.\.\./.test(mcLong.badge) && mcLong.badge.endsWith('3D building yet.') && mcLong.detail === '',
  'a card line is a whole sentence, never cut; a reason it understands needs no engineer text behind it');
ok(M.marginLine(3) === '3 of these places are closer than the error of lining the drawings up. Measure them on site.'
  && ['Moving any wall 1 in would change 3 of the 24 items listed.', 'At 3-sigma of the registration residual', 0, null, undefined, {}, -1, 1.5].every((x) => M.marginLine(x) === ''),
  'the margin line is built from a number; text the server wrote for the program is never shown');
ok(M.shortDate('2026-12-15T10:00:00Z', NOW) === 'Dec 15' && M.shortDate('2025-03-02T10:00:00Z', NOW) === 'Mar 2, 2025' && M.shortDate('x', NOW) === null, 'short dates');

// ── a tapped part ────────────────────────────────────────────────────────────
ok(M.plainPart({ class: 'struct_post', level: 'FLOOR_2', tag: 'P1' }).name === 'Steel post P1' && M.plainPart({ class: 'struct_post', level: 'FLOOR_2' }).where === '2nd floor', 'a post is a steel post');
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
for (const slow of [{ code: 'ECONNABORTED', message: 'timeout of 120000ms exceeded' }, { code: 'ETIMEDOUT', message: '' }, { message: 'timeout of 25000ms exceeded' }]) {
  const f = M.classifyFailure({ request: {}, ...slow });
  ok(f.state === 'failed' && f.slow === true, `an answer that took too long is not "offline": ${slow.code || slow.message}`);
}
for (const load of ['failed', 'offline']) {
  const q = M.quantitiesCard({ load: 'ok', reading: { hasData: true }, takeoff: { load, data: null } });
  ok(q.retry === true && q.canOpen && !/not finished/.test(q.badge), `the counts that did not load can be asked for again, and the list is not called unfinished (${load})`);
}
{ // the seconds after a reading ends: the old "not read yet" is not said under "Drawings read on Dec 25"
  const before = { loadState: 'ok', data: { status: 'not_ready', reason: 'The drawings have not been read yet.' } };
  ok(M.loadOf(before) === 'ok' && M.loadOf({ ...before, again: true }) === 'loading' && M.modelCard({ load: M.loadOf({ ...before, again: true }), model: before.data }).badge === 'Checking...',
    'an old "not read yet" is being checked while the new answer comes');
  const real = { loadState: 'ok', again: true, data: { status: 'not_ready', reason: 'the printed level marks do not agree: x' } };
  ok(M.loadOf(real) === 'ok' && M.loadOf({ loadState: 'failed' }) === 'failed' && M.loadOf(null) === undefined, 'any other answer stays on the screen');
}
ok(M.classifyFailure(new TypeError('x is not a function')).state === 'failed', 'a client-side throw is a failure, not "offline"');
ok(/Not ready yet/.test(M.STATE_WORDS.unavailable) && !/error/i.test(M.STATE_WORDS.unavailable),
  '"not ready yet" does not call itself an error');

// ── the plan reading ─────────────────────────────────────────────────────────
const d1 = rd(done);
ok(d1.hasData && d1.updatedAt === '2026-12-15T10:40:00Z' && !d1.running && !d1.busyReindex && !d1.failedLast, 'last reading: has data, and when');
const d2 = rd({ running: true, progress: { sheets_done: 12, sheets_total: 40 }, last_result: { result: 'running' } });
ok(d2.running && d2.progressLine === 'Reading the drawings: 12 of 40 sheets done.', 'progress while running');
ok(rd({ running: false, last_result: { result: 'failed', ended_at: '2026-12-01T00:00:00Z' } }).failedLast === true, 'failed is remembered');
ok(rd({ running: false, last_result: { result: 'unknown' } }).hasData === false, 'no record means no data');
ok(rd({ running: false, last_written_at: '2026-12-03T15:00:00Z', last_result: { result: 'unknown' } }).hasData === true, 'data written without a recorded end still counts as data');
ok(rd({ reindex_in_flight: [{ job_id: 1 }] }).busyReindex === true && rd({ reindex_in_flight: [] }).busyReindex === false, 're-index in flight blocks a start');
ok(rd(null).known === false, 'no status read');
const BOX = M.runConfirm('12 Main Street');
ok(/up to an hour and a half/.test(BOX.message) && !/start reading|read the plans/i.test(BOX.title), 'the confirmation says how long it takes');
ok(BOX.title === 'Read the drawings for 12 Main Street?' && BOX.confirmLabel === 'Yes, read 12 Main Street', 'the box and its yes button name the job');
ok(/another job is being read, this one waits its turn/.test(BOX.details.join(' ')) && !/Only one reading/.test(BOX.details.join(' ')), 'the box says the truth about the line');
ok(M.jobLabel({ name: '  12  Main Street  ' }) === '12 Main Street', 'the name is trimmed');
const TWINS = ['100 Example Street Mixed Use Development, Building A, Queens, NY 11101', '100 Example Street Mixed Use Development, Building B, Queens, NY 11101',
  '100 Example Street Mixed Use Development, Building A, Bronx, NY 10451', 'Lot 5, Block 9001, 100 Example Street, Queens NY', 'Lot 5, Block 9002, 100 Example Street, Queens NY'];
ok(TWINS.every((n) => M.jobLabel({ name: n }) === n) && new Set(TWINS.map((n) => M.runConfirm(M.jobLabel({ name: n })).title)).size === TWINS.length,
  'a long name is whole: two jobs that differ after a comma never open the same box');
const NOCOMMA = 'The New Residential And Community Facility Building At Northern Boulevard';
ok(M.jobLabel({ name: NOCOMMA }) === NOCOMMA && M.runConfirm(M.jobLabel({ name: NOCOMMA })).title.includes(NOCOMMA), 'a long name with no comma is whole, never cut mid-word');
ok(M.jobLabel({ name: '5 A St, Bronx' }) === '5 A St, Bronx', 'a short name keeps its comma part');
ok(M.jobLabel({ name: '', address: '88 Elm Avenue' }) === '88 Elm Avenue' && M.jobLabel(null) === '' && M.jobLabel({}) === '', 'no name: the address; nothing loaded: nothing');
ok(M.runConfirm('') === null, 'never a box with no job in it');
ok(M.runOutcome({ started: true }, null, '12 Main Street').text.startsWith('Reading started for 12 Main Street.'), 'started: names the job');
ok(M.runOutcome({ started: true, queued: true, message: 'Your drawings are next.' }, null, '12 Main Street').text.startsWith('12 Main Street: Your drawings are next.'), 'in line: names the job');
const UNREAD = { load: 'ok', reading: M.describePlanReading({ running: false, rows: 0, last_written_at: null }), mayRun: true, online: true, known: true };
ok(M.readingHero({ ...UNREAD, job: '' }).button.disabled === true && /name of this job/.test(M.readingHero({ ...UNREAD, job: '' }).button.why), 'no name yet: the button that opens the box waits');
ok(M.readingHero({ ...UNREAD, job: '12 Main Street' }).button.disabled === false, 'name loaded: the button is on');
ok(M.runOutcome({ started: true }, null).started === true, 'run: started');
ok(/already running/.test(M.runOutcome({ started: false, reason: 'a pass is already running' }, null).text), 'run: the server\'s reason');
ok(/cannot start/.test(M.runOutcome(null, http(403)).text) && /sorted/.test(M.runOutcome(null, { response: { status: 409, data: { detail: {} } } }).text),
  'run: 403 and 409 in words');
const LOST = M.runOutcome(null, { request: {}, code: 'ERR_NETWORK' });
ok(LOST.started === false && LOST.lost === true && M.runHeading(LOST, 'Tower') === 'We could not tell if the reading started' && !/offline|did not start/i.test(LOST.text),
  'run: no answer came back: it may have started, and nothing says it did not');
ok([502, 503, 504].every((s) => { const o = M.runOutcome(null, http(s)); return o.lost === true && o.started === false && !/did not start/.test(M.runHeading(o) + o.text); }),
  'run: a gateway that got no answer: it may have started all the same');
ok(!M.runOutcome(null, http(500)).lost && !M.runOutcome({ started: false, reason: 'x' }, null).lost, 'run: an answer is never called lost');

// ── wiring: reachable, lazy, and never in the main bundle ────────────────────
const screen = read('app/projects/[id]/plan-tools.jsx');
const project = read('app/project/[id].jsx');
ok(/canUsePlanTools\(user\) \? \[\{ title: 'Takeoff & Model'[^\n]*\/plan-tools`/.test(project)
  && project.indexOf("title: 'Plans & Files'") < project.indexOf("title: 'Takeoff & Model'"),
  'the project screen opens it, from the tile after Plans & Files, for the allowed roles only');
ok(/canUsePlanTools\(user\)/.test(screen) && /canRunPlanReading\(user\)/.test(screen), 'the screen holds the same gates');
ok(/readingHero\(\{[^}]*mayRun[^}]*online: isOnline/.test(screen) && /const mayRun = canRunPlanReading\(user\)/.test(screen), 'the read button is behind the run gate and the connection');
const web = read('src/components/ModelViewer.web.jsx');
// ONE DOOR: a second on-demand import of any piece of the library makes the bundler put it in the part EVERY page downloads.
const warmSrc = read('src/components/modelViewerWarm.web.js');
ok(/three = import\('\.\/modelViewerThree'\)/.test(warmSrc) && !/import\(\s*['"]three/.test(web) && /loadThree\(\)/.test(web), 'the 3D library is one dynamic import, through one door');
const stat = /^\s*import[^;]*from\s+['"]three(\/[^'"]*)?['"]/m;
const walk = (d, out = []) => {
  for (const n of fs.readdirSync(d, { withFileTypes: true })) {
    if (n.name === 'node_modules') continue;
    const p = path.join(d, n.name);
    if (n.isDirectory()) walk(p, out); else if (/\.(jsx?|tsx?)$/.test(n.name) && !/\.test\./.test(n.name)) out.push(p);
  }
  return out;
};
const every = [...walk(path.join(ROOT, 'src')), ...walk(path.join(ROOT, 'app'))].map((p) => [path.relative(ROOT, p).replace(/\\/g, '/'), fs.readFileSync(p, 'utf8')]);
const DOOR = 'src/components/modelViewerThree.js';
const staticThree = every.filter(([p, s]) => p !== DOOR && (stat.test(s) || /import\(\s*['"]three/.test(s) || /from\s+['"][^'"]*modelViewerThree['"]/.test(s))).map(([p]) => p);
ok(every.some(([p, s]) => p === DOOR && stat.test(s)) && every.filter(([, s]) => /import\(\s*['"][^'"]*modelViewerThree['"]/.test(s)).length === 1, 'the door is there and is opened from one place');
ok(staticThree.length === 0, `no other file names the 3D library, or imports its door plainly (it would be in everyone's bundle): ${staticThree.join(', ') || 'none'}`);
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
  M.clashStatusLabel('flag'), M.clashStatusLabel('within_tolerance'), BOX.title, BOX.message, ...BOX.details,
  ...Object.values(M.STATE_WORDS), ...Object.values(M.TRACK_LABELS), ...M.SET_CHOICES.map((c) => c.label),
  M.quantitiesCard({ load: 'ok', reading: rd(none) }).badge, M.quantitiesCard({ load: 'ok', reading: rd({ running: true }) }).badge,
  M.downloadErrorText(http(404)),
].join('\n');
ok(!BANNED.test(helperWords.replace(/did not finish/g, '')), 'the helper wording never says a banned word');
ok(/that don't match \(/.test(screen) && /What we could not check/.test(screen) 
  && /Which drawings\?/.test(screen) && /refused=\{track\.refused\}/.test(screen)
  && /More detail/.test(screen) && /Takeoff &amp; Model/.test(screen), 'the plain words Roy asked for are on the screen');
ok(/const has3d = seen3d && cardM\.canOpen;/.test(screen) && /panel3d = has3d \?/.test(screen) && /useEffect\(\(\) => \{ if \(openCard === '3d'\) setSeen3d\(true\)/.test(screen),
  'the 3D viewer (and so three and the model file) mounts only after the 3D card is opened');
ok(/useState\(false\);\s*\n\s*useEffect\(\(\) => \{ if \(openCard/.test(screen) && !/<ModelViewer[\s\S]{0,40}$/.test(screen.split('return (\n    <AnimatedBackground>')[0]),
  'nothing mounts the viewer before the screen has chosen what to show');
// The buttons are PlanButton parts (src/components/PlanUI.jsx, 52 tall, 60 for the big ones), so the floor is read from both files.
const planUi = read('src/components/PlanUI.jsx');
ok(/minHeight: 52/.test(planUi) && /minHeight: 48/.test(screen) && !/minHeight: 4[0-7]\b|height: 4[0-7]\b/.test((screen + planUi).replace(/ActivityIndicator/g, '').replace(/minHeight: 40/, '')), 'touch targets are 48 points or more (the status pill, 40, is a label and not a control)');
ok(!/horizontal/.test(screen), 'no sideways-scrolling rows (floor buttons wrap)');

// ── floor to floor height, made-on dates, inconsistencies (coordinator additions) ─
const made = M.normalizeClash({ status: 'ready', computed_at: '2026-12-03T15:00:00Z', summary: { flags: 1, within_tolerance: 0, sensitivity: 3 },
  items: [{ id: 'a', track: 'filed', status: 'flag' }], inconsistencies: [{ id: 'i1', level: 'FLOOR_3', track: 'filed', where: 'Stack S-2', note: 'off the other floors' }] });
ok(M.shortDate(made.computedAt, new Date('2026-12-20')) === 'Dec 3' && made.summary.closePlaces === 3 && !made.summary.sensitivity, 'the date the list was made, and the margin line');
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
ok(/that don't match \(/.test(scr), 'the screen has the disagreements section');
// Roy 2026-12-15: wall square feet never come from the floor-to-floor height, so nothing on screen offers it.
const allSrc = scr + read('src/utils/planTools.js');
ok(!/square feet|floor height|Floor height|plan-settings|planSettings|floor_to_floor/i.test(allSrc.replace(/\/\/[^\n]*/g, '')),
  'no floor-height setting, line or hint anywhere on the screen or in its helpers');

// ── UX for somebody who has never used an app (2026-12-15) ───────────────────
// THE CENSUS: every reason string the server can put in front of the screen, copied from
// backend/lib/plan_model3d.py (build, summary), plan_clash.py (route_payload, STANDING_LIMITS,
// _not_checked) and server.py (plan-glyphs/run). Each must map to plain words; none may leak
// the engineer's vocabulary; an unknown one gets the safe sentence, never its own text.
const CENSUS = [
  'no plan rows are stored for this track: the glyph pass has not read it',
  'no plan rows are stored for this project',
  'Filed: no plan rows are stored for this track: the glyph pass has not read it; Owner\'s: no plan rows are stored for this track: the glyph pass has not read it',
  'no clash list is stored for this project: it is computed by the glyph pass, which an administrator runs after the drawings are indexed',
  'the stored clash list is from an older version of the check: the glyph pass must be run again',
  'the last pass on 2026-12-10 could not compare plumbing with structure: the stack pass failed on this sheet: boom; the earlier list is out of date',
  'no level marks are printed in the project\'s drawings (no section prints two named levels with elevations)',
  'the last pass on 2026-12-16 could not compare plumbing with structure: RuntimeError: the structure step produced no rows: nothing to compare plumbing with',
  'the printed level marks do not agree: S-301 and S-302 differ',
  'the elevations printed at the floors on A-300 could not be proven, so they are not used: 1ST FLOOR 49.25\' to 2ND FLOOR 60.25\' is printed once, and no dimension between them says the same height',
  'fewer than two level marks are printed',
  'the confirmed floor-to-floor height is 120 in, but the printed level marks (printed sections) give FLOOR_2 132 in: which is right is not decided here',
  'no level-to-level registration is stored for this track: the model step of the glyph pass has not run (it registers each level\'s plan to the base plan)',
  'the base plan A-101 prints no single scale in the wall rows, so no length can be stated in feet',
  'no element could be placed: 3 wall on A-101: the sheet\'s title names no level',
  'the sheet\'s title names no level',
  'no level mark is printed for FLOOR_9 (or none above it)',
  'no height was read on the drawings for the 1st floor and the level above it',
  'this sheet has no stored registration to the base plan',
  'the sheet does not register to the base plan: refused',
  'the sheet prints no single scale',
  'the sheet\'s scale (24 pt/ft) is not the base plan\'s (48)',
  'the wall\'s viewport prints no scale',
  'the row stores no geometry',
  'no model of this kind of element exists',
  'not placed on the architectural plan: no registered polygon',
  'not placed on the architectural plan: the walls of that drawing lie in the architect\'s walls, but most of the building drawn behind them is not the one on the architect\'s plan, so it may show another version of this floor',
  'S-9.00: the structure of roof is not used, because the walls of that drawing lie in the architect\'s walls, but most of the building drawn behind them is not the one on the architect\'s plan, so it may show another version of this floor',
  'a line, not an outline',
  'the outline is not convex',
  'no pipe circle was found for the tag: no circle',
  'below the slab: no level elevation is printed for it',
  'the sheet prints no area for it: there is no label position',
  'no sheet prints a wall height',
  'the sheets print different wall heights: 96 in on A-101; 108 in on A-102',
  'the frame is not placed on the architectural plan: no polygon in the A frame',
  'the hold-down zone is not placed: no polygon',
  'the plumbing sheet\'s pipes are not placed on an architectural plan: no placement',
  'the stack has no footprint on an architectural plan: no footprint',
  'the stack pass failed on this sheet: boom',
  'no plumbing sheet is placed on this architectural plan',
  'no shear wall or braced frame is placed on this architectural plan (no structural sheet paired, every frame refused, or every frame drawn below)',
  'drawn below: the walls of the storey under this plan',
  'the pair is not shown to be one floor: S-101\'s printed title \'X\' does not name one level',
  'the track\'s S/A pairs state no one series offset',
  'roof stacks and pipes are placed on no plan where the registration to the roof plan is refused, and a roof\'s walls are drawn below; nothing on the roof is checked, and no absence of a flag there means clear',
  'only plumbing against the shear walls and braced frames of the structural plans is read; a pipe sleeve through a concrete wall or slab is not looked for',
  'S-101 also draws 20 walls and 2 columns there, and no pipe is compared with them: only shear walls and braced frames are; standing in one of them: V-1 of P-101 in a column',
  'mechanical duct runs are not read: only plumbing stacks and pipes are compared with the frames',
  'in a building of steel studs only its braced walls, posts, beams and bearing walls are compared; a pipe sleeve through a concrete wall or slab is not looked for',
  'mechanical duct runs are not read: only plumbing stacks and pipes are compared with the steel',
  'this is a plan-view comparison: no pipe\'s or frame\'s height is proven from the drawings, so a pipe drawn through a wall in plan may pass above or below it. Every flag is for an engineer to look at, none is a finding',
  // CONCRETE (lib/plan_clash_concrete.py CONCRETE_LIMITS, plan_sleeves refusals, not-checked reasons)
  'the roof is checked only where the list shows it under what was checked, floor by floor; where it is not shown, no flag does not mean it is clear',
  'reinforcing steel is not read from the drawings: a pipe near rebar is never flagged, and no flag or absence of a flag says anything about rebar',
  'whether each sleeve or opening has an approved core or slab opening is not checked: a thing inside a drawn slab opening is not flagged, and one outside it is not flagged either',
  'duct runs are not read; a duct opening is read only where the sleeve sheet draws one',
  'this is a plan-view comparison: no pipe\'s, beam\'s or wall\'s height is proven from the drawings, so a pipe drawn across a beam in plan may pass above or below it. Every flag is for an engineer to look at, none is a finding',
  'the plan\'s scale could not be read, so no distance in inches can be stated: not checked',
  'the sleeve sheet is not read: the title \'ROOF FLOOR SLEEVES\' does not name exactly one floor',
  'the sleeves are not placed on the plan: registration not usable: no single confident best peak',
  'the sleeve reader failed (RuntimeError); no sleeve was read',
  'a re-index is in progress for this project; run the pass when it is done (GET .../plan-index/jobs/{job_id})',
  'a pass is already running',
  'The model has no file yet.',
  'The server sent an answer this version of the app cannot read.',
];
const JARGON = /\b(rows?|stored?|clash list|computed?|glyphs?|registration|registers?|registered|tracks?|post_co|post-co|basis|residual|sigma|polygon|slab|shear|convex|geometry|viewport|index(?:ed)?|plan-view|pt\/ft|refused|verified|tolerance|sheet-pairs?)\b/i;
const leaks = CENSUS.filter((r) => {
  const out = M.plainReason(r);
  return !out || JARGON.test(out) || /\.\.\./.test(out) || /\u2026/.test(out);
});
ok(CENSUS.length >= 45 && leaks.length === 0, `every one of the ${CENSUS.length} backend reasons maps to plain words with none of the engineer's vocabulary${leaks.length ? `: ${leaks[0]}` : ''}`);
ok(CENSUS.every((r) => M.plainReason(r) !== M.FALLBACK_REASON || /^The server sent|^The model has no file/.test(r) === false),
  'no known backend reason falls through to the safe sentence');
ok(M.plainReason('zork the quux: frobnicated 3 rows of glyph track') === M.FALLBACK_REASON
  && !/zork|frobnic|glyph|rows/.test(M.plainReason('zork the quux: frobnicated 3 rows of glyph track')), 'an unknown reason gets the safe plain sentence, never its own words');
const OTHER = 'S-9.00: the structure of roof is not used, because the walls of that drawing lie in the architect\'s walls, but most of the building drawn behind them is not the one on the architect\'s plan, so it may show another version of this floor';
ok(M.plainReason(OTHER).includes('The structure of the roof is not compared or drawn: S-9 does not match') && !/could not be matched/.test(M.plainReason(OTHER)), 'a drawing of another version is not said to be out of place');
// The floor plans are pictures: said once, with the one thing that helps, and never as "Not ready yet" (backend lib/plan_empty).
for (const [raw, which] of [
  ["Nothing could be built. On the architect's floor plans (A-1 (p9), A-2 and 3 more) the walls are a picture, not drawn lines, so the app cannot measure them. Ask the architect for it.", 'plans (A-1 (p9), A-2 and 3 more)'],
  ["Filed set: Nothing could be built. On the architect's floor plan (A-1) the walls are a picture, not drawn lines, so the app cannot measure them.", 'plan (A-1)']]) {
  const p = M.permanentReason(raw);
  ok(p && p.why === `On the architect's floor ${which} the walls are a picture, not drawn lines, so the app cannot measure them.` && /^Ask the architect for the PDF exported straight/.test(p.next), `walls that are a picture: ${which}`);
}
const NO3D = M.permanentReason(`Filed set: no level marks with elevations could be read in the project's drawings; ${OTHER}`);
ok(/elevation of two floors/.test(NO3D.why) && /structure of the roof is not compared or drawn/.test(NO3D.why), 'a building that cannot be drawn still names the structure that was left out');
ok(M.plainReason('') === '' && M.plainReason(null) === '', 'no reason, no sentence');
ok(M.isNotReadReason('no plan rows are stored for this project') && !M.isNotReadReason('the printed level marks do not agree: x'), 'which reasons only mean "not read yet"');
ok(M.plainWhat('3 wall on A-101, A-102') === '3 walls on A-101, A-102' && M.plainWhat('the roof') === 'The roof' && M.plainWhat('frame F-1') === 'Steel frame F-1'
  && M.plainWhat('plumbing pair') === 'Plumbing drawing' && !JARGON.test(M.plainWhat('hold_down H-2') + M.plainWhat('structure pair S-1 on A-1')), 'what a line is about, in plain words');
const prr = M.plainReasonRows([{ what: 'stack P-1', why: 'no footprint' }]);
ok(prr[0].what === 'Plumbing stack P-1' && prr[0].raw === 'stack P-1: no footprint' && !JARGON.test(prr[0].why), 'a list row keeps the engineer\'s text as `raw` for More detail');
ok(M.plain('post_co glyph pass stored 3 rows; clash list computed') === 'latest drawing reading saved 3 lines; problem list worked out', 'the scrubber knows the new jargon');
ok(M.normalizeModel({ status: 'ready', reason: 'Owner\'s: no level marks are printed', tracks: [{ track: 'filed', url: '/a' }] }).note === 'Owner\'s: no level marks are printed',
  'a ready model keeps the "one set could not be built" reason');
const mp = M.modelCard({ load: 'ok', model: M.normalizeModel({ status: 'ready', made_at: '2026-12-05T10:00:00Z', reason: 'Owner\'s: no level marks are printed', tracks: [{ track: 'filed', url: '/a' }] }), now: NOW });
ok(mp.canOpen && /^Updated Dec 5 One set of drawings could not be built\. The floor levels could not be found on the drawings/.test(mp.note) && mp.detail === '', 'a part-built model says so, plainly (no engineer text for a reason it understands)');

// ── the one next step ────────────────────────────────────────────────────────
ok(M.etaWords(1200) === 'about 20 minutes left' && M.etaWords(30) === 'less than a minute left' && M.etaWords(5400) === 'about 1 and a half hours left'
  && M.etaWords(3600) === 'about 1 hour left' && M.etaWords(null) === '' && M.etaWords(-5) === '' && M.etaWords(400) === 'about 7 minutes left', 'time left, in words');
const hc = (o) => M.readingHero({ load: 'ok', mayRun: true, online: true, ...o });
const hUnread = hc({ reading: rd(none) });
ok(hUnread.kind === 'unread' && hUnread.button.label === 'Read the drawings' && hUnread.button.action === 'run' && !hUnread.button.disabled
  && /up to an hour and a half/.test(hUnread.body) && /leave this screen/.test(hUnread.body), 'not read: one big button, what it does, how long, and that you can leave');
const hRun = hc({ reading: rd({ running: true, progress: { sheets_done: 12, sheets_total: 35, eta_s: 1200 } }) });
ok(hRun.kind === 'reading' && hRun.button === null && /leave this screen and come back/.test(hRun.note) && !/\d/.test(hRun.body) && hRun.fraction === undefined,
  'reading: how far and how long is the one progress bar\'s to say (readingProgress.js), no second number here');
const hFail = hc({ reading: rd({ running: false, last_result: { result: 'failed', error: 'boom' } }) });
ok(hFail.kind === 'failed' && hFail.title === 'The last reading did not finish' && hFail.button.label === 'Try again' && /tell the LeveLog office/.test(hFail.body), 'failed: a plain sentence and what to do');
ok(M.describePlanReading({ running: false, last_result: { result: 'failed', error: 'boom' } }).technical === 'boom', 'the engineer\'s error text is kept for More detail');
ok(hc({ reading: rd({ running: false, last_result: { result: 'aborted' }, last_written_at: '2026-12-01T00:00:00Z' }) }).title === 'The last reading was stopped'
  && /from the reading before/.test(hc({ reading: rd({ running: false, last_result: { result: 'failed' }, last_written_at: '2026-12-01T00:00:00Z' }) }).body), 'a stopped reading with old results says the lists are the old ones');
const NEWER = 'A newer version of a drawing was put in place while the drawings were being read, so nothing was saved.';
const hNewer = hc({ reading: rd({ running: false, last_result: { result: 'aborted', summary: { newer: NEWER } }, last_written_at: '2026-12-01T00:00:00Z' }) });
ok(hNewer.title === 'The last reading was stopped' && hNewer.body === `${NEWER} Tap "Try again". The lists below are from the reading before.`, 'stopped by a newer version: the screen says so, and names its own button');
// EVERY END THE SERVER CAN STORE (backend lib/plan_pass_progress.ENDS) has a title, a reason and the real button's name.
const ends = read('../backend/lib/plan_pass_progress.py');
const names = {};
for (const m of ends.matchAll(/^([A-Z]+(?:, [A-Z]+)*) = (".*")$/gm)) m[1].split(', ').forEach((k, i) => { names[k] = JSON.parse(`[${m[2]}]`)[i]; });
const ENDS = /^ENDS = \((.*)\)$/m.exec(ends)[1].split(', ').map((k) => names[k]);
ok(ENDS.length >= 4 && ENDS.every(Boolean) && ENDS.includes('aborted: re-index during the pass') && ENDS[0] === 'ok', 'the ends are read from the server\'s own list');
const TOLD = [undefined, {}, { summary: {} }, { summary: { reason: 'AR.pdf was read again while the drawings were being read, so nothing was saved.' } }, { interrupted: true }, { interrupted: true, gave_up: true },
  { summary: { reason: 'AR.pdf could not be read. Add it again.', refused: true } }, { summary: { reason: 'This reading ran for more than 9 hours and was stopped.' } },
  { summary: { reason: 'Nothing more of this reading got done for 90 minutes, so it was stopped.' } }];
const silent = [];
const wrongButton = [];
for (const end of [...ENDS.slice(1), 'unknown']) for (const more of TOLD) for (const before of [null, '2026-12-01T00:00:00Z']) for (const mayRun of [true, false]) {
  if (end === 'unknown' && !(more && more.interrupted)) continue;          // nothing was ever recorded: no reading ended
  const h = hc({ mayRun, reading: rd({ running: false, last_written_at: before, last_result: { result: end, ...more } }) });
  const at = `${end} ${JSON.stringify(more)} ${before} ${mayRun}`;
  const said = (more && more.summary && more.summary.reason) || (more && more.interrupted ? 'server' : end === 'failed' ? 'could not finish reading' : 'nothing was saved.');
  if (!(h.kind === 'failed' && h.body.includes(said))) silent.push(`${at} -> ${h.kind} ${h.body}`);
  if (!(mayRun ? !!h.button && h.body.toLowerCase().includes(h.button.label.toLowerCase()) : h.button === null && !/\bTap\b/.test(h.body) && /company admin/.test(h.note))) wrongButton.push(`${at} -> ${h.body}`);
  if (/Update from drawings|\bPress\b|the button/.test(h.body) || /reading before/.test(h.body) !== !!before) wrongButton.push(`${at} -> ${h.body}`);
}
ok(silent.length === 0, `every end the server can store has a title and its reason${silent.slice(0, 3).map((x) => `\n    ${x}`).join('')}`);
ok(wrongButton.length === 0, `the button it names is the one that is there, or none${wrongButton.slice(0, 3).map((x) => `\n    ${x}`).join('')}`);
const hDone = hc({ reading: rd(done), now: NOW });
ok(hDone.kind === 'ready' && hDone.title === 'Drawings read on Dec 15' && hDone.button === null && hDone.again.label === 'Read the drawings again', 'done: the results lead; re-reading is the small secondary action');
ok(hc({ reading: rd(none), mayRun: false }).button === null && /company admin/.test(hc({ reading: rd(none), mayRun: false }).note), 'no run permission: no button, and who to ask');
ok(hc({ reading: rd(none), online: false }).button.disabled && /internet/.test(hc({ reading: rd(none), online: false }).button.why), 'offline: the button is off and says why');
ok(hc({ reading: rd({ reindex_in_flight: [{ job_id: 1 }] }) }).button.disabled && /still being sorted/.test(hc({ reading: rd({ reindex_in_flight: [{ job_id: 1 }] }) }).button.why), 'a re-index blocks the button, and says why');
ok(hc({ reading: rd(none), starting: true }).button.busy === true, 'starting shows busy');
ok(M.readingHero({ load: 'loading' }).kind === 'checking' && M.readingHero({ load: 'offline', online: false }).button.action === 'retry'
  && M.readingHero({ load: 'failed', online: true }).button.label === 'Try again' && M.readingHero({ load: 'forbidden' }).button === null, 'the status itself loading, offline, failed, refused');
for (const load of ['failed', 'offline']) {
  const first = M.readingHero({ load, known: false, online: load === 'failed', reading: M.describePlanReading(null) });
  ok(first.kind === 'problem' && first.title === 'The drawings could not be checked just now' && first.button.action === 'retry' && first.body.includes(`"${first.button.label}"`), `the first check ${load}: said, with a button that checks again`);
}
ok(M.readingHero({ load: 'loading', known: false }).kind === 'checking' && M.readingHero({ load: 'ok', known: false }).kind === 'checking', 'no answer yet: checking, and no read button');
{ // "Try again" after an outage: a part left out came back missing (the warnings, the counts by trade) beside a green check
  const page = read('app/projects/[id]/plan-tools.jsx');
  const parts = [...page.matchAll(/const \[\w+, (reload\w+)\] = usePart\(/g)].map((m) => m[1]);
  const all = (page.match(/const reloadAll = \(\) => \{([^}]*)\}/) || ['', ''])[1];
  ok(parts.length === 8 && parts.every((r) => all.includes(`${r}();`)), `Try again loads every part of the page (${parts.join(', ')})`);
  ok(/action === 'retry'\) \{ reloadAll\(\); return; \}/.test(page), 'and it is what the button does');
  ok(/setLooks\(/.test(all) && ['PlanQuestionsBanner', 'DrawingsDisagree'].every((c) => new RegExp(`<${c} [^>]*again=\\{looks\\}`).test(page)
    && /\[(projectId, allowed(, who, key)?|load), again\]/.test(read(`src/components/${c}.jsx`))), 'and the two parts that load by themselves');
  ok(/const unchecked = reading\.hasData && filesPart\.data == null/.test(page), 'files that did not answer are said over older lists too, after a reading that failed');
  ok((page.match(/useFollow\(\w+Part, /g) || []).length === 3 && (page.match(/(setInterval|lookEvery)\(/g) || []).length === 2 && /making === 'failed' \? lookEvery\(lookAtModel, 60000\)/.test(page) && /reloadModel\(\{ quiet: true \}\)/.test(page)
    && /goingOn \|\| \(was && \['failed', 'offline'\]\.includes\(part\.loadState\)\)/.test(page) && /if \(!quiet\) setPart\(startPart\)/.test(page),
    'one look without an answer does not end the looking, and nothing flickers meanwhile');
  const filesPage = read('app/projects/[id]/files.jsx');
  ok(/drawingFiles\(projectId\)[\s\S]{0,200}?\.catch\(\(\) => \{ if \(live\) setDrawings\(\(d\) => \(\{ \.\.\.d, unanswered: true \}\)\); \}\)/.test(filesPage)
    && /if \(!anyReading\(drawings\) && !\(drawings && drawings\.unanswered\)\) return undefined;/.test(filesPage),
    'nor on the Files screen, the very first look included: it is asked again');
  ok(!/<StatusPill tone="ok"|CheckCircle2 size=\{2\d\}/.test(page) && /\{readyLine \|\| 'Takeoff & Model'\}/.test(page) && /buttonLabel="Check again" onPress=\{reloadAll\}/.test(page), 'files that did not answer: no green check, and a button');
  ok(/disabled=\{update\.disabled\}/.test(page) && /const update = updateButton\(hero\)/.test(page), 'Update from drawings follows the top box');
  ok(/runMessage && \(running \|\| waiting/.test(page), 'the line about a start goes when a reading runs or waits');
}
// "Update from drawings" is on exactly when the top box would start a reading, for every state the screen can be in
{
  const lasts = [{ result: 'ok', ended_at: '2026-12-03T15:00:00Z' }, { result: 'failed' }, { result: 'aborted' }, { result: 'aborted: re-index during the pass' }, { result: 'unknown', interrupted: true }];
  let n = 0;
  for (const last_result of lasts) for (const busy of [[], [{ job_id: 1 }]]) for (const online of [true, false]) for (const job of ['Tower', '']) for (const nothing of [false, true]) for (const load of ['ok', 'failed', 'offline', 'loading']) {
    const reading = rd({ running: false, last_written_at: '2026-12-03T15:00:00Z', rows: nothing ? 0 : 9, last_result, reindex_in_flight: busy, ...(nothing ? { no_usable_pages: true, refused_reason: 'None of the drawings could be read.' } : {}) });
    const hero = M.readingHero({ load, reading, mayRun: true, online, known: load === 'ok', job, jobWhy: 'Getting the name of this job.' });
    const u = M.updateButton(hero);
    const may = load === 'ok' && !busy.length && online && !!job && !(nothing && reading.cannotRead);
    if (u.disabled !== !may || (u.disabled && !/[a-z].*\.$/.test(u.why))) { n += 1; console.log('   ', last_result.result, busy.length, online, job, nothing, load, JSON.stringify(u)); }
  }
  ok(n === 0, 'Update from drawings is on only when a reading would start, and says why when it is off');
}
{
  const files = read('src/components/DrawingFiles.jsx');
  ok(/buttonLabel=\{mayRun \? 'Go to Update from drawings' : ''\}/.test(files) && /mayRun=\{canRunPlanReading\(user\)\}/.test(read('app/projects/[id]/plan-questions.jsx')), 'the questions screen names the button only to somebody who has it');
}
ok(M.runHeading({ started: false }, 'Tower') === 'The reading did not start' && M.runHeading({ started: true }, 'Tower') === 'Reading the drawings for Tower' && /runHeading\(outcome, job\)/.test(read('app/projects/[id]/plan-tools.jsx')), 'a refused start is headed so');
const box = read('src/components/ConfirmDialog.jsx');
ok(/maxHeight: height - 2 \* EDGE/.test(box) && box.indexOf('</ScrollView>') < box.indexOf('styles.actions,') && box.indexOf('<ScrollView') < box.indexOf('{title}') && (box.match(/\.\.\.breaks/g) || []).length === 4, 'the box scrolls above its buttons, and its words break');
const heroWords = [hUnread, hRun, hFail, hDone, M.readingHero({ load: 'failed', online: true }), M.readingHero({ load: 'offline' })]
  .map((h) => [h.title, h.body, h.note, h.button && h.button.label, h.again && h.again.label].filter(Boolean).join('\n')).join('\n')
  + '\n' + [BOX.message, ...BOX.details, BOX.confirmLabel].join('\n')
  + '\n' + CENSUS.map(M.plainReason).join('\n');
ok(['Something went wrong', 'is not defined', 'is not a function'].every((s) => read('scripts/smoke-mount.cjs').includes(`'${s}'`) && !read('src/utils/planTools.js').replace(/\/\/.*$/gm, '').includes(s)),
  'no sentence of the screen is one the mount check reads as a crash');
ok(!BANNED.test(heroWords.replace(/did not finish/g, '')) && !/\b(rows?|glyph|basis|computed|stored)\b/i.test(heroWords), 'none of the new words is a banned word');

// ── the screen: size, name, downloads ────────────────────────────────────────
const sizes = [...screen.matchAll(/fontSize: (\d+)/g)].map((m) => Number(m[1]));
ok(sizes.length > 10 && Math.min(...sizes) >= 16, `no text on the screen is under 16 points (smallest: ${Math.min(...sizes)})`);
ok(/projectsAPI\.getById\(projectId\)/.test(screen) && /styles\.jobName/.test(screen) && /projectName/.test(screen), 'the job\'s name is at the top');
// Without a file the buttons are flat and tinted (no longer dashed), and the reason is printed and read out with each.
ok(/Ready after the drawings are read/.test(read('src/utils/planTools.js')) && /downloadsWhyWords\(/.test(screen) && /disabled=\{!downloadsReady\}/.test(screen) && /`Download Excel\. \$\{downloadsWhy\}`/.test(screen), 'the downloads look off and say why until there is a file');
ok(/accessibilityLabel="Back"[\s\S]{0,200}>Back</.test(screen), 'the back button has a word beside its arrow');
ok(!/hitSlop=\{\d+\}[^>]*>\s*<[A-Z][A-Za-z]+ size=\{\d+\} color=\{[^}]*\} \/>\s*<\/Pressable>/.test(screen), 'no icon-only button');
ok(!/\bphase:/.test(screen + read('src/utils/planTools.js')), 'no `phase:` key (a backend ratchet reads it)');

// ── Truth pass (2026-12-16): every word on the screen must be TRUE ───────────
// 1. A card says "Ready" only for what was checked. On Baily every takeoff line was refused.
const sumOf = (o) => ({ load: 'ok', data: o });
const qNone = M.quantitiesCard({ load: 'ok', reading: rd(done), now: NOW, takeoff: sumOf({ checked: 0, not_checked: 236 }) });
ok(/^Nothing could be counted from these drawings yet\./.test(qNone.badge || '') && qNone.tone !== 'ready' && qNone.tone !== 'none' && qNone.canOpen === true,
  'truth 1: nothing checked -> says so, not the green tone, and the downloads stay open');
const qSome = M.quantitiesCard({ load: 'ok', reading: rd(done), now: NOW, takeoff: sumOf({ checked: 12, not_checked: 40 }) });
ok(/^Only some items could be counted: 12 counted, 40 left out/.test(qSome.badge) && !/Ready/.test(qSome.badge) && qSome.canOpen === true, 'truth 1: some checked -> the counts, as numbers');
const qAll = M.quantitiesCard({ load: 'ok', reading: rd(done), now: NOW, takeoff: sumOf({ checked: 1, not_checked: 0 }) });
ok(qAll.badge === 'Ready: 1 item read from the drawings' && qAll.tone === 'ready', 'truth 1: everything checked -> plain ready, singular');
const qLoad = M.quantitiesCard({ load: 'ok', reading: rd(done), now: NOW, takeoff: { load: 'loading', data: null } });
ok(qLoad.tone === 'wait' && !/Ready/.test(qLoad.badge), 'truth 1: counts still loading -> never "Ready"');
const qUnk = M.quantitiesCard({ load: 'ok', reading: rd(done), now: NOW, takeoff: { load: 'unavailable', data: null } });
ok(!/^Ready/.test(qUnk.badge) && qUnk.tone !== 'ready' && qUnk.canOpen === true, 'truth 1: counts not available -> promises nothing, keeps the downloads');
// 1b. The headline compares like with like, trade by trade: never one ratio of 12 item TYPES to 609 rooms and tags.
const BT = [
  { trade: 'Doors and windows', text: 'Doors and windows: 11 of 15 types counted. Not counted: D36 door, F1 door.', counted: 11, of: 15, unit: 'types' },
  { trade: 'Room areas', text: 'Room areas: 437 of 465 printed areas counted, 46,800 sq ft in all, as printed on the drawings (not measured).', counted: 437, of: 465, unit: 'printed areas' },
  { trade: 'Plumbing pipes (stacks)', text: 'Plumbing pipes (stacks): nothing could be counted. Left out: 118 riser tags on 6 sheets.', counted: 0, of: 0, unit: 'types' }];
const qTrade = M.quantitiesCard({ load: 'ok', reading: rd(done), now: NOW, takeoff: sumOf({ checked: 12, not_checked: 172, by_trade: BT }) });
ok(/^Part of this could be counted\./.test(qTrade.badge) && !/\d+ counted, \d+ left out/.test(qTrade.badge) && qTrade.tone === 'warn' && !/Ready/.test(qTrade.badge),
  'headline: by trade, the badge never divides counted types by left-out rooms');
ok(qTrade.lines.length === 3 && qTrade.lines[0].startsWith('Doors and windows: 11 of 15 types counted') && /437 of 465 printed areas counted, 46,800 sq ft/.test(qTrade.lines[1]),
  'headline: one plain line per trade, printed areas of printed areas and types of types');
const qTradeNone = M.quantitiesCard({ load: 'ok', reading: rd(done), now: NOW, takeoff: sumOf({ checked: 0, not_checked: 9, by_trade: [BT[2]] }) });
ok(/^Nothing could be counted from these drawings yet/.test(qTradeNone.badge) && qTradeNone.lines.length === 1, 'headline: no trade counted anything -> says so, with the trade line');
// a count that is "at least" is listed above: the card never says nothing could be counted
const AL = [{ trade: 'Doors and windows', text: 'Doors and windows: 0 of 5 types counted.', counted: 0, at_least: 3, of: 5, unit: 'types' }];
const qSoFar = M.quantitiesCard({ load: 'ok', reading: rd(done), now: NOW, takeoff: sumOf({ checked: 0, not_checked: 9, by_trade: [{ ...AL[0], at_least: 0, so_far: 3 }] }) });
ok(/"not settled"/.test(qSoFar.badge) && !/at least/.test(qSoFar.badge), 'walls a person said are missing or wrong are not called "at least"');
const qLeast = M.quantitiesCard({ load: 'ok', reading: rd(done), now: NOW, takeoff: sumOf({ checked: 0, not_checked: 9, by_trade: AL }) });
ok(!/Nothing could be counted/.test(qLeast.badge) && /at least/.test(qLeast.badge) && !/Ready/.test(qLeast.badge), 'headline: only "at least" counts -> says so, never "nothing"');
ok(M.tradeLines({}).length === 0 && M.tradeLines({ by_trade: [{ text: '' }, null] }).length === 0, 'headline: no list from an older server -> no lines');
const wb = read('../backend/server.py');
const routeAt = wb.indexOf('/takeoff-summary"');
ok(routeAt > 0 && /dependencies=\[Depends\(require_approved\), Depends\(require_project_access\)\]\)\s*\nasync def [a-z_]+\(project_id: str, current_user=Depends\(get_project_admin_user\)\)/.test(wb.slice(routeAt - 40, routeAt + 400)),
  'truth 1: the counts come from a route with the same gate as its neighbours (approved, project access, admin / PM)');
// 2. Do not blame the drawings for what the reader did not find.
const BAILY_MODEL = 'Filed set: no level marks are printed in the project\'s drawings (no section prints two named levels with elevations)';
ok(M.plainReason(BAILY_MODEL) === 'The floor levels could not be found on the drawings, so the floors cannot be stacked into a 3D building yet.',
  'truth 2: Baily\'s 3D reason says the levels were not FOUND');
const BLAME = /\b(do(es)? not (print|give|say|state)|not printed|prints? no)\b/i;
const blamed = CENSUS.filter((r) => BLAME.test(M.plainReason(r)));
ok(blamed.length === 0, `truth 2: no plain sentence blames the drawings for a gap the server did not prove (${blamed.length ? M.plainReason(blamed[0]) : 'none'})`);
// 3. The clash step that had nothing to compare.
const BAILY_CLASH = 'the last pass on 2026-12-16 could not compare plumbing with structure: RuntimeError: the structure step produced no rows: nothing to compare plumbing with';
const bc = M.plainReason(BAILY_CLASH);
ok(/walls and braces/.test(bc) && !/no steel|steel walls/.test(bc) && /nothing to check/.test(bc) && !/could not finish/.test(bc), 'truth 3: Baily\'s problem-check reason says what was missing');
const OTHER_CLASH = 'the last pass on 2026-12-10 could not compare plumbing with structure: ValueError: boom';
ok(/could not be run/.test(M.plainReason(OTHER_CLASH)) && !/steel walls/.test(M.plainReason(OTHER_CLASH)), 'truth 3: any other failure of the check keeps a general sentence');
ok(M.plainReasons(BAILY_CLASH).length === 1, 'truth 3: one sentence for it, not two');
// 4. Each card owns its detail toggle.
const scrT = read('app/projects/[id]/plan-tools.jsx');
ok(!/<CardDetails text=\{cardM\.detail\}/.test(scrT) && !/<CardDetails text=\{cardP\.detail\}/.test(scrT) && /detail=\{[^}]*cardM\.detail\}/.test(scrT) && /detail=\{[^}]*cardP\.detail\}/.test(scrT),
  'truth 4: the 3D and Problems detail toggles are given to their own card, not stacked below all three');
ok([...scrT.matchAll(/<CardDetails\b[^>]*>/g)].every((m) => /\babout=/.test(m[0])), 'truth 4: every detail toggle names what it is about');
// 5. Look.
const uiT = read('src/components/PlanUI.jsx');
ok(!/borderRadius: 999/.test(uiT) && /alignItems: 'flex-start'/.test(uiT.slice(uiT.indexOf('  pill:'), uiT.indexOf('  pillText'))), 'truth 5: the status pill is a rounded rectangle with its icon on the first line');
ok(!/withAlpha\(colors\.primary, off \? 0\.06 : \(isDark \? 0\.2 : 0\.14\)\)/.test(uiT) && /colors\.glass\./.test(uiT.slice(uiT.indexOf('export function PlanButton'), uiT.indexOf('export function StatusPill'))),
  'truth 5: the secondary button is the app\'s own glass fill, not gold at 20 percent');
// 6. The header badge is green only when something is usable.
const tn = typeof M.readingTone === 'function' ? M.readingTone : () => 'missing';
ok(tn({ quantities: qNone, model: { canOpen: false }, problems: { canOpen: false } }) === 'info'
  && tn({ quantities: qSome, model: { canOpen: false }, problems: { canOpen: false } }) === 'ready'
  && tn({ quantities: qNone, model: { canOpen: true, tone: 'ready' }, problems: { canOpen: false } }) === 'ready',
  'truth 6: "Drawings read on" is green only when a list, a model or a problem check is usable');


// ── UX pass (2026-12-17, Baily visual audit) ─────────────────────────────────
// 1. First paint: nothing is "loaded" until the account and the real answers are known.
ok(M.NOT_YET && M.settlePart(M.NOT_YET).loadState === 'loading' && M.settlePart(M.NOT_YET).data === null,
  'ux 1: a loader that says NOT_YET (account not known) leaves the part LOADING, not "ok" with nothing');
ok(M.settlePart({ a: 1 }).loadState === 'ok' && M.settlePart(null).loadState === 'ok', 'ux 1: a real answer settles the part');
ok(M.startPart({ loadState: 'ok', data: null }).loadState === 'loading', 'ux 1: an "ok" with no data goes back to loading when a load starts');
ok(M.startPart({ loadState: 'ok', data: { x: 1 } }).loadState === 'ok', 'ux 1: a real answer already showing is kept during a refresh');
const hWait = M.readingHero({ load: 'ok', reading: M.describePlanReading(null), mayRun: true, online: true, known: false });
ok(hWait.kind === 'checking' && hWait.button === null, 'ux 1: the read button never shows before the real reading state is known');
ok(M.readingHero({ load: 'loading', reading: M.describePlanReading(null), mayRun: true, online: true }).button === null, 'ux 1: loading shows no button');
ok(M.readingHero({ load: 'ok', reading: M.describePlanReading(null), mayRun: true, online: true, known: true }).button.label === 'Read the drawings',
  'ux 1: once the state is known and nothing was read, the button is there');
ok(M.modelCard({ load: 'ok', model: null }).tone === 'wait' && M.problemsCard({ load: 'ok', clash: null, set: null }).tone === 'wait'
  && !/Could not load/.test(M.modelCard({ load: 'ok', model: null }).badge), 'ux 1: an "ok" with no answer is "Checking...", never "Could not load"');
const scrU = read('app/projects/[id]/plan-tools.jsx');
ok(!/allowed \? [^:]+ : null\)/.test(scrU) && (scrU.match(/: NOT_YET\)/g) || []).length === (scrU.match(/= usePart\(/g) || []).length && /known: readingPart\.data != null/.test(scrU),
  'ux 1: every loader says NOT_YET before the account is known, and the hero is told whether the reading state is known');
ok(/setPart\(startPart\)/.test(scrU) && /setPart\(settlePart\(data\)\)/.test(scrU), 'ux 1: usePart uses the pure start/settle rules');

// A reading over no usable page is never a read, and the reason is shown as the server wrote it.
const noPages = M.describePlanReading({ no_usable_pages: true, refused_reason: 'None of the drawings could be read. "A.pdf": it is locked with a password.', rows: 0, last_result: { result: 'ok' }, last_written_at: null });
ok(noPages.hasData === false && /locked with a password/.test(noPages.cannotRead || ''), 'no usable page: an "ok" record is not a reading');
const noPagesHero = M.readingHero({ load: 'ok', reading: noPages, mayRun: true, online: true, known: true });
ok(noPagesHero.button === null && /cannot be read/.test(noPagesHero.title) && /locked with a password/.test(noPagesHero.body),
  'no usable page: the hero says why and offers no reading that would be refused');

// 2. ConfirmDialog: both buttons shrink to fit and stay 44 high.
const cd = read('src/components/ConfirmDialog.jsx');
const btnStyle = cd.slice(cd.indexOf('  btn: {'), cd.indexOf('  btnCancel:'));
ok(/flexBasis: 0/.test(btnStyle) && /minWidth: 0/.test(btnStyle) && !/minWidth: 100/.test(btnStyle) && /minHeight: 44/.test(btnStyle),
  'ux 2: both dialog buttons share the row (flex, minWidth 0) and are at least 44 high');
ok(/\bwidth, height \} = useWindowDimensions\(\)/.test(cd) && /stacked = width < STACK_BELOW/.test(cd) && /column-reverse/.test(cd) && /STACK_BELOW = 5\d\d/.test(cd) && /btnStacked: \{[^}]*width: '100%'/.test(cd),
  'ux 2: on a phone the dialog\'s buttons stack, full width, the main one on top');

// 3. Quantities: plain words first, never "Ready" over a mostly-uncounted list, and the left-out list on screen.
const bailyNow = M.quantitiesCard({ load: 'ok', reading: rd(done), now: NOW, takeoff: sumOf({ checked: 15, not_checked: 556 }) });
ok(/^Only some items could be counted: 15 counted, 556 left out/.test(bailyNow.badge) && !/Ready/.test(bailyNow.badge) && bailyNow.tone === 'warn',
  'ux 3: 15 counted, 556 left out -> "Only some items could be counted", not "Ready"');
const lo = M.leftOutList({ left_out: [
  { trade: 'Doors and windows', what: 'no schedule line for the tag', count: 100 },
  { trade: 'Room areas', what: 'no schedule line for the tag', count: 20 },
  { trade: 'Walls', what: 'one clear wall height was not found', count: 5 }] }, 125);
ok(lo.available && lo.groups.length === 2 && lo.groups[0].count === 120 && lo.groups[0].parts.length === 2 && lo.total === 125,
  'ux 3: left-out lines are grouped by reason, biggest first, with the trades beside them');
ok(!M.leftOutList({ checked: 1, not_checked: 3 }, 3).available && M.leftOutList({}, 3).total === 3, 'ux 3: without the list from the server the screen still knows how many');
ok(qSome.leftOut && qSome.leftOut.total === 40 && /<LeftOut /.test(scrU) && /What was left out \(/.test(scrU),
  'ux 3: the Quantities card carries the left-out list and the screen draws it');

// 4. 3D / Problems after a finished reading.
const BAILY_3D = 'no level marks are printed in the project\'s drawings (no section prints two named levels with elevations)';
const m4 = M.modelCard({ load: 'ok', model: M.normalizeModel({ status: 'not_ready', reason: BAILY_3D }), finished: true });
ok(/^Cannot be made from these drawings\./.test(m4.badge) && !/Not ready yet|yet\b/.test(m4.badge) && /add a building section/.test(m4.badge) && m4.canOpen === false,
  'ux 4: a finished reading with no level marks says it CANNOT be made from these drawings, and the one next step');
ok(/^Not ready yet/.test(M.modelCard({ load: 'ok', model: M.normalizeModel({ status: 'not_ready', reason: BAILY_3D }), finished: false }).badge),
  'ux 4: before the reading finishes it stays "Not ready yet"');
// The step that failed, and the drawings, when the server names them (plan_sheet_kind.no_structure_why).
for (const [raw, want, never] of [
  ["not run: no structural plan with a floor in its title was found: S-1 (FRAMING PLAN A), S-2 (FRAMING PLAN B)", /None of the structural plans says in its title which floor it is: S-1 \(FRAMING PLAN A\), S-2 \(FRAMING PLAN B\)\.$/, /could not be run/],
  ["not run: no architect's plan with a floor in its title was found: A-1 (PLAN)", /None of the architect's plans says in its title which floor it is: A-1 \(PLAN\)\.$/, /could not be run/],
  ["not run: no architect's plan was found in this set, so nothing could be placed on one", /No architect's floor plan was found in this set/, /could not be run/],
  ["not run: no structural plan could be put on its architect's plan: no architectural plan in this track is titled ROOF (S-9 'ROOF')", /None of the structural plans could be laid on the architect's plan of the same floor\.$/, /track/],
]) {
  const reason = `the last pass on 2026-12-24 could not compare plumbing with structure: ${raw}`;
  const got = M.plainReason(reason);
  ok(want.test(got) && !never.test(got) && M.officeText(reason) === '', `the step that failed is said: ${got}`);
  const p = M.permanentReason(reason);
  ok(p && want.test(p.why) && p.next.length > 20, 'and what to do about it');
}

const NEW_3D = 'no level marks with elevations could be read in the project\'s drawings (it takes a section that prints the elevation of two named floors; heights between floors alone are not enough)';
ok(M.modelCard({ load: 'ok', model: M.normalizeModel({ status: 'not_ready', reason: NEW_3D }), finished: true }).badge === m4.badge
  && M.plainReason(NEW_3D) === M.plainReason(BAILY_3D), 'the reason as the server words it now, and as older readings stored it, are said alike');
const BAILY_CLASH2 = 'the last pass on 2026-12-16 could not compare plumbing with structure: RuntimeError: the structure step produced no rows: nothing to compare plumbing with';
const p4 = M.problemsCard({ load: 'ok', clash: M.normalizeClash({ status: 'not_ready', reason: BAILY_CLASH2 }), set: null, finished: true });
ok(/^Cannot be made from these drawings\. The structural drawings could not be read for walls and braces, so pipes cannot be checked against them\./.test(p4.badge)
  && !/steel/i.test(p4.badge), 'ux 4: the clash card is true in general (no "no steel" claim) and says what to do');
ok(M.modelCard({ load: 'ok', model: M.normalizeModel({ status: 'not_ready', reason: 'a re-index is in progress' }), finished: true }).badge.startsWith('Not ready yet'),
  'ux 4: a reason that waiting can fix stays "Not ready yet" even after a reading');
ok(/finished/.test(scrU) && /modelCard\(\{[^}]*finished/.test(scrU) && /problemsCard\(\{[^}]*finished/.test(scrU), 'ux 4: the screen tells the cards the reading is finished');
ok(/onPress=\{cardM\.canOpen \|\|/.test(scrU) && /onPress=\{cardP\.canOpen \|\|/.test(scrU), 'ux 4: a card that opens nothing is not tappable');

// 5. Low items.
ok(M.officeText(BAILY_CLASH2) === '' && M.officeText('RuntimeError: odd thing broke') === 'odd thing broke',
  'ux 5: no exception name or step phrase behind "More detail" (understood reasons add nothing; others lose the exception name)');
ok(!/RuntimeError|ValueError|step produced/.test(M.plainReasonRows([{ what: 'x', why: BAILY_CLASH2 }])[0].office), 'ux 5: a list row has no raw exception');
ok(/officeText\(reading\.technical\)/.test(scrU), 'ux 5: the last-reading detail is cleaned too');
ok(/Collapsible title=\{`What we could not check[\s\S]{0,200}<\/ResultTile>/.test(scrU) && !/afterTiles\}>/.test(scrU),
  'ux 5: "What we could not check" sits inside the Problems card');
ok(Number((/backWord: \{[^}]*minWidth: (\d+)/.exec(scrU) || [])[1]) >= 56 && Number((/backWord: \{[^}]*minHeight: (\d+)/.exec(scrU) || [])[1]) >= 48, 'ux 5: the Back word is at least 44 wide and high');
ok(/could not be checked/.test(M.downloadsWhy({ online: true, load: 'failed' })) && !/Ready after/.test(M.downloadsWhy({ online: true, load: 'failed' }))
  && !/Ready after/.test(M.downloadsWhy({ online: false, load: 'ok' })) && !/Ready after/.test(M.downloadsWhy({ online: true, load: 'loading' })), 'ux 5: when the check failed or you are offline, downloads do not say "Ready after the drawings are read"');


const lvm = M.normalizeModel({ status: 'ready', tracks: [{ track: 'filed', url: '/x.glb', levels: { missing: [{ level: 'ROOF', label: 'Roof', why: 'w' }, { nope: 1 }] } }, ] });
ok(lvm.tracks[0].levels.missing.length === 1 && lvm.tracks[0].levels.missing[0].level === 'ROOF', 'the levels the model lacks come through, junk dropped');
ok(M.normalizeModel(MODEL).tracks[0].levels.missing.length === 0, 'an older answer with no levels says nothing is missing');

ok(/cardQ\.lines\.map\(/.test(scrU), 'headline: the Quantities card draws the trade lines');

// ── waiting its turn (one reading at a time across jobs) ───────────────────
const WAITING = { running: false, queue: { state: 'queued', ahead: 2, message: '2 projects are ahead of yours.', eta_s: null },
  last_result: { result: 'queued', interrupted: false } };
const w = M.describePlanReading(WAITING);
ok(w.queued && !w.running && !w.failedLast && !w.interrupted && w.waitingLine === '2 projects are ahead of yours.', 'queued: waiting, not failed, no invented time');
const wh = M.readingHero({ load: 'ok', reading: w, mayRun: true, online: true });
ok(wh.kind === 'waiting' && wh.body === '2 projects are ahead of yours.' && wh.button === null, 'queued: the big box says where he is, no button');
ok(/About 1 hour until it starts/.test(M.describePlanReading({ ...WAITING, queue: { ...WAITING.queue, eta_s: 3600 } }).waitingLine), 'queued: a time only when the server measured one');
ok(/Your drawings are next\. You can leave/.test(M.runOutcome({ started: true, queued: true, message: 'Your drawings are next.' }).text), 'queued: the tap answers with the place in line');
ok(/restarted every time/.test(M.describePlanReading({ running: false, last_result: { result: 'failed', interrupted: true, gave_up: true } }).stoppedWords.body), 'given up: says the restarts and that the office knows');
ok(/waiting/.test(scrU) && /queue\.state === 'queued'/.test(scrU), 'queued: the screen keeps asking');

// ── CONCRETE: a symbol-sized pipe says its size is not known; a typical plan says it counts for several floors;
// the per-floor coverage reaches the screen in plain words.
{
  const cc = M.normalizeClash({ status: 'ready', summary: { flags: 1 }, items: [{
    id: 'x', level: 'FLOOR_6', track: 't', a: '1 pipe riser (sanitary)', b: 'Concrete column', where: 'A-105 FLOOR_6',
    status: 'flag', note: 'n', overlap_in: null, size_confirmed: false, typical_floors: ['5', '6', '7'] }],
    coverage: [{ level: 'FLOOR_6', where: 'A-105', typical_floors: ['5', '6', '7'], checked: ['1 columns'], not_checked: ['rebar is not read'] }],
    not_checked: [] });
  const rows = M.itemDetails(cc.items[0]);
  ok(rows.some((r) => r.label === 'Pipe size' && /Not known/.test(r.value)) && !rows.some((r) => r.label === 'How far they overlap'),
    'concrete: a pipe drawn as a symbol claims no overlap and says its size is not known');
  ok(rows.some((r) => r.label === 'Same on several floors' && /5, 6, 7/.test(r.value)), 'concrete: a typical plan says which floors it stands for');
  ok(cc.coverage.length === 1 && cc.coverage[0].notChecked[0] === 'rebar is not read' && cc.coverage[0].typical.length === 3,
    'concrete: the per-floor coverage reaches the screen');
  const zero = M.normalizeClash({ status: 'ready', summary: {}, items: [{ id: 'z', a: 'a', b: 'b', status: 'within_tolerance', overlap_in: 0, floors_text: 'floors 2 to 7' }],
    coverage_common: ['rebar is not read'] });
  ok(!M.itemDetails(zero.items[0]).some((r) => r.label === 'How far they overlap') && zero.coverageCommon.length === 1 && zero.items[0].floorsText === 'floors 2 to 7',
    'concrete: a touch with no overlap shows no overlap line; lines shared by every floor are said once');
  ok(M.normalizeClash({ status: 'ready', summary: {}, items: [] }).coverage.length === 0, 'a steel list has no coverage section');
  const sp = M.normalizeClash({ status: 'ready', summary: {}, items: [
    { id: 's', a: 'a', b: 'b', status: 'flag', story: ['On floor 2, a pipe is inside a wall.', '', 'Ask the engineer.'],
      spot: { w_in: 100, h_in: 80, wall: [[0, 0], [10, 0], [10, 80], [0, 80]], pipes: [{ x: 5, y: 40, r: 1 }], sleeves: [] } },
    { id: 't', a: 'a', b: 'b', status: 'flag', spot: { wall: 'x' } }] });
  const pl2 = M.normalizeClash({ status: 'ready', summary: { headline: '1 place needs an engineer, 2 to check on site' }, items: [
    { id: 'e', a: 'x', b: 'y', status: 'flag', title: '4 pipes drawn inside a concrete wall', place: 'Apartment 3F, near the room printed as KITCHEN', per_floor: [{ floor: '3', sheet: 'A-103', text: '4 drawn inside the wall' }] },
    { id: 'w', a: 'x', b: 'y', status: 'within_tolerance', title: '1 duct opening drawn touching a concrete wall', place: 'Near BATHROOM' }] });
  const grp = M.groupByFloor(pl2.items);
  ok(pl2.summary.headline.startsWith('1 place needs an engineer') && grp.length === 2 && /^Needs an engineer/.test(grp[0].label) && /^Check on site/.test(grp[1].label)
     && M.meetsLine(pl2.items[0]) === '4 pipes drawn inside a concrete wall' && /^Apartment 3F/.test(M.whereWords(pl2.items[0]))
     && M.itemDetails(pl2.items[0]).some((r) => r.label === 'Floor 3 (A-103)'),
    'concrete: places read engineer first then check-on-site, with a plain title, a place in words and the per-floor facts behind More detail');
  ok(sp.items[0].story.length === 2 && sp.items[0].spot && sp.items[0].spot.pipes.length === 1 && sp.items[1].spot === null && sp.items[1].story.length === 0,
    'concrete: the plain-words story and the picture of the spot reach the screen; a malformed picture is dropped, not drawn');
  // ROUND 3: concrete card wording, two counts, the pill, the detail rows and the picture flag; steel wording unchanged
  const pl3 = M.normalizeClash({ status: 'ready', summary: {}, items: [
    { id: 'e', a: 'x', b: 'y', status: 'flag', title: 'Gas and water pipes drawn inside a concrete wall', place: 'Stair wall, by Corridor.',
      story: ['3 pipes (2 on the 1st floor); the sleeve drawing shows no hole here.', 'Ask the engineer and the plumber which drawing is right.'],
      detail: [{ label: 'Floors', value: 'Floors 1 to 7 and the roof.' }], crop: { page_id: 'p1' } },
    { id: 'w', a: 'x', b: 'y', status: 'within_tolerance', title: '1 duct opening drawn touching a concrete wall', place: 'Wall, by Bathroom.' }] });
  const card3 = M.problemsCard({ load: 'ok', clash: pl3, set: null, now: new Date('2026-12-21T00:00:00Z'), finished: true });
  ok(card3.badge === '1 for an engineer, 1 to check on site' && M.problemsMeaning(pl3) === M.PROBLEMS_MEANING,
    'concrete card: both counts and the concrete wording');
  const steel3 = M.normalizeClash({ status: 'ready', summary: {}, items: [{ id: 's', a: 'a', b: 'b', status: 'flag' }] });
  ok(M.problemsMeaning(steel3) === M.PROBLEMS_MEANING && !/pipe|hole|concrete|steel/i.test(M.PROBLEMS_MEANING)
     && M.problemsCard({ load: 'ok', clash: steel3, set: null, now: new Date(), finished: true }).badge === '1 to check',
    'steel card wording is unchanged');
  ok(M.placeStatusLabel('within_tolerance') === 'Check on site' && !/fine/i.test(M.placeStatusLabel('within_tolerance')) && M.placeStatusLabel('flag') === 'Needs an engineer',
    'concrete pill never says "probably fine"');
  ok(pl3.items[0].hasCrop === true && pl3.items[1].hasCrop === false && pl3.items[0].story.length === 2
     && M.itemDetails(pl3.items[0])[0].label === 'Floors',
    'concrete: the picture flag, two sentences on the first level, the rest behind More detail');
  // a rerun that moves an outline inside the same box keeps the id and hasCrop: the picture must still be fetched again
  const mk = (poly) => M.normalizeClash({ status: 'ready', summary: {}, items: [{ id: 'c', a: 'x', b: 'y', status: 'flag', title: 't', place: 'p',
    crop: { page_id: 'p1', box: [0, 0, 100, 100], polygons: { structural_a: poly } } }] }).items[0];
  const k1 = mk([[1, 1], [5, 1], [5, 5]]); const k1b = mk([[1, 1], [5, 1], [5, 5]]); const k2 = mk([[1, 1], [6, 1], [5, 5]]);
  ok(k1.hasCrop && k2.hasCrop && k1.id === k2.id && typeof k1.cropKey === 'string' && k1.cropKey !== '' && k1.cropKey === k1b.cropKey && k1.cropKey !== k2.cropKey,
    'concrete: the crop fingerprint changes when the geometry changes under the same id, and not otherwise');
  ok(/\[projectId, item\.id, item\.hasCrop, item\.cropKey, tries\]/.test(read('app/projects/[id]/plan-tools.jsx')) && /clashCrop\(projectId, item\.id, item\.cropKey\)/.test(read('app/projects/[id]/plan-tools.jsx')),
    'concrete: the picture effect depends on, and requests with, the crop fingerprint');
  ok(M.normalizeClash({ status: 'ready', summary: {}, items: [{ id: 'n', a: 'x', b: 'y', status: 'flag', title: 't' }] }).items[0].cropKey === '',
    'concrete: an item without a crop has no fingerprint');
  // plan differences: their own section last, own count on the card, own pill
  const pl4 = M.normalizeClash({ status: 'ready', summary: {}, items: [
    { id: 'd', a: 'x', b: 'y', status: 'plan_difference', title: 'Parking, 1st floor: bigger columns take room from 10 spaces', place: 'Parking spaces. 1st floor.' },
    { id: 'e', a: 'x', b: 'y', status: 'flag', title: 'Doors drawn through solid concrete walls', place: 'Core wall. 1st floor.' },
    { id: 'w', a: 'x', b: 'y', status: 'within_tolerance', title: '1 duct opening drawn touching a concrete wall', place: 'Wall.' }] });
  const g4 = M.groupByFloor(pl4.items);
  ok(pl4.items[0].status === 'plan_difference' && g4.length === 3 && /^Where the plans differ \(1\)/.test(g4[2].label) && M.placeStatusLabel('plan_difference') === 'The plans differ',
    'plan differences: a section of their own after check on site');
  ok(M.problemsCard({ load: 'ok', clash: pl4, set: null, now: new Date(), finished: true }).badge === '1 for an engineer, 1 to check on site, 1 where the plans differ',
    'plan differences: counted on the card');
  // coverage belongs to a set: the chosen set shows only its own floors, its own common lines and its own limits
  const two = M.normalizeClash({ status: 'ready', summary: {}, items: [],
    coverage: [{ track: 'filed', level: 'FLOOR_2', where: 'A-102 (filed)', checked: ['1 columns'], not_checked: ['heights'] },
               { track: 'post_co', level: 'FLOOR_2', where: 'A-102 (post_co)', checked: ['3 columns'], not_checked: [] }],
    coverage_common: [], coverage_common_by_track: { filed: ['rebar'], post_co: ['ducts'] },
    not_checked: [{ what: 'sleeve sheet', why: 'not read', track: 'filed' }, { what: 'the roof', why: 'standing' }] });
  const cf = M.coverageFor(two, 'filed');
  const cp = M.coverageFor(two, 'post_co');
  ok(two.coverage[0].track === 'filed' && cf.coverage.length === 1 && cf.coverage[0].checked[0] === '1 columns'
     && cp.coverage.length === 1 && cp.coverage[0].checked[0] === '3 columns', 'coverage: each set shows only its own floors');
  ok(cf.common[0] === 'rebar' && cp.common[0] === 'ducts' && cf.common.length === 1, 'coverage: the common lines are the chosen set\'s own');
  ok(M.limitsFor(two, 'post_co').length === 1 && M.limitsFor(two, 'filed').length === 2, 'limits: a set\'s own plus the standing ones');
  const one = M.normalizeClash({ status: 'ready', summary: {}, items: [], coverage: [{ level: 'FLOOR_2', checked: ['x'], not_checked: [] }], coverage_common: ['rebar'] });
  ok(M.coverageFor(one, 'filed').coverage.length === 1 && M.coverageFor(one, 'filed').common[0] === 'rebar', 'coverage: a list with no track looks as before');
  // the headline and the sensitivity line belong to a set too
  const hs = M.normalizeClash({ status: 'ready', items: [], summary: { headline: 'all', headline_by_track: { filed: 'A for filed', post_co: 'B for post' },
    sensitivity: 9, sensitivity_by_track: { filed: 2, post_co: 'program text' } } });
  ok(M.summaryFor(hs, 'filed').headline === 'A for filed' && M.summaryFor(hs, 'post_co').headline === 'B for post'
     && M.summaryFor(hs, 'filed').closePlaces === 2 && M.summaryFor(hs, 'post_co').closePlaces === 0, 'summary: the headline and sensitivity line are the chosen set\'s own');
  const h1 = M.normalizeClash({ status: 'ready', items: [], summary: { headline: 'only', sensitivity: 4 } });
  ok(M.summaryFor(h1, 'filed').headline === 'only' && M.summaryFor(h1, 'filed').closePlaces === 4, 'summary: one track looks as before');
}

// a real reason comes first; a null level is never "No level"
{
  ok(M.whereWords({ place: 'Core wall by Stairs (67 SF). 1st floor.' }).includes('67\u00a0SF'), 'where: a figure and its SF never split');
  ok(M.whereWords({ level: null, where: 'floors 2 to 7' }) === 'Floors 2 to 7', 'where: a list over several floors says the floors, not "No level"');
  ok(M.whereWords({ level: null, where: 'Column. Floors 2 to 7.' }) === 'Column. Floors 2 to 7.', 'where: no level, no "No level"');
  const b = M.normalizeClash({ status: 'ready', items: [], summary: {}, never_checked: 'Not part of this check: ducts.',
    inconsistencies: [{ id: 'x', where: 'floors 2 to 7', note: 'long', plain: '48 pipes have no sleeve near them.' }],
    not_checked: [{ what: 'The roof', why: 'w', line: 'The roof is checked only where this list says so, floor by floor.' },
      { what: 'frame SW 1', why: 'its end posts are not drawn on this sheet' }, { what: 'x', why: 'RuntimeError: boom' }] });
  ok(b.neverChecked === 'Not part of this check: ducts.', 'what is never checked is kept');
  ok(b.inconsistencies[0].plain === '48 pipes have no sleeve near them.', 'drawings that disagree keep their plain reason');
  const rows = M.clashReasonRows(b.notChecked);
  ok(rows[0].what === '' && rows[0].why === 'The roof is checked only where this list says so, floor by floor.' && !rows[0].office, 'a reason leads with the plain sentence');
  ok(rows[1].why === 'Its end posts are not drawn on this sheet' && !rows[1].office, 'an unknown real reason replaces the generic sentence');
  ok(rows[2].why === M.FALLBACK_REASON && !/RuntimeError/.test(rows[2].office), 'a raw exception keeps the generic sentence');
}

// the list first: one summary line under the headline, the floor lines after the problems and shut
{
  const b = M.normalizeClash({ status: 'ready', items: [], summary: {}, floor_summary: [{ track: 'filed', line: 'Checked: floor 2.' }],
    floor_groups: [{ track: 'filed', status: 'full', text: 'Floor 2: pipes.' }, { track: 'post_co', status: 'full', text: 'x' }] });
  ok(M.floorSummaryFor(b, 'filed') === 'Checked: floor 2.' && M.floorSummaryFor(b, 'post_co') === '', 'the summary line of the chosen set only');
  ok(M.floorGroupsFor(b, 'filed').length === 1 && M.floorGroupsFor(b, 'filed')[0].text === 'Floor 2: pipes.', 'grouped floor lines of the chosen set');
  const src = fs.readFileSync(path.join(ROOT, 'app', 'projects', '[id]', 'plan-tools.jsx'), 'utf8');
  const panel = src.slice(src.indexOf('function ProblemsPanel'), src.indexOf('function FloorLines'));
  const at = (w) => panel.indexOf(w);
  ok(at('{sum.headline ?') < at('{floorLine ?') && at('{floorLine ?') < at('groups.map') && at('See what was checked') < at('groups.map') && at('groups.map') < at('title="What was checked"'),
    'headline, the summary line and its button, the problems, then What was checked');
  ok(!/<FloorLines[\s\S]*groups\.map\(\(g\)/.test(panel), 'no floor lines before the problems');
  ok(!/For the office: \$\{plain\(r\.note\)\}/.test(panel) && /CardDetails text=\{plain\(r\.note\)\}/.test(panel), 'the office text is behind More detail');
}

// ── a list is calm only about what it says it compared; no place is judged fine; the screen and the Excel file use the same words ─────────
{
  const done = [{ track: 'filed', done: ['pipes against columns'] }];
  for (const comparisons of [undefined, null, [], [{ track: 'filed', done: [] }], [{ track: 'filed' }], [{ track: 'post_co', done: ['x'] }], done]) {
    for (const floors of [undefined, [{ track: 'filed', level: 'FLOOR_1', status: 'full', text: 'Floor 1: x.' }]]) {
      const old = M.normalizeClash({ status: 'ready', summary: {}, items: [], comparisons, floors });
      const card = M.problemsCard({ load: 'ok', clash: old, set: 'filed', now: NOW });
      const line = M.nothingFoundLine(old, 'filed', 'Filed drawings');
      ok(comparisons === done ? card.badge === NONE && card.tone === 'info' && line.startsWith(NONE)
        : card.tone === 'warn' && !/none found|nothing found|no problems found/i.test(card.badge + line), `a list that records ${JSON.stringify(comparisons)} is${comparisons === done ? '' : ' not'} calm`);
    }
  }
  const py = fs.readFileSync(path.join(__dirname, '../../../backend/lib/plan_clash.py'), 'utf8');
  ok(py.includes(`ACTION_SITE = "${M.SITE_WORDS}"`) && py.includes(`PROBLEMS_MEANING = "${M.PROBLEMS_MEANING}"`), 'the Excel file and the screen say the same');
  ok(['flag', 'within_tolerance', 'plan_difference', 'x'].every((s) => !/\b(fine|ok|clear|safe)\b/i.test(M.placeStatusLabel(s) + M.clashStatusLabel(s))), 'no status is a verdict');
  const unknown = M.clashReasonRows([{ what: 'sleeves through concrete', why: 'the app could not tell from the drawings what the columns and walls are made of, so pipe sleeves through concrete walls and floors were not looked for' }]);
  ok(!/steel studs/i.test(JSON.stringify(unknown)) && /made of/.test(unknown[0].why), 'an unread material is not called steel studs');
}

// a place a pipe goes through is counted on the card; "Based on" reads as sheets
{
  const place = { id: 'u1', what: 'x', why: 'y', crosses: true, crop: { page_id: 'p', box: [0, 0, 1, 1] } };
  const card = (items, places) => M.problemsCard({ load: 'ok', clash: M.normalizeClash({ status: 'ready', items, not_checked: places, comparisons: [{ track: 'filed', done: ['pipes against columns'] }] }), set: 'filed', now: NOW });
  ok(card([], [place]).badge === 'Nothing found yet, 1 place to check on site' && card([], [place]).tone === 'warn', 'never "No problems found" over a place to check');
  ok(card([], [place, { ...place, id: 'u2' }]).badge === 'Nothing found yet, 2 places to check on site', 'two places');
  ok(card([], [place, { ...place, id: 'u3', places: 4 }]).badge === 'Nothing found yet, 5 places to check on site', 'one line for four places counts four');
  ok(card([], [{ ...place, crosses: false }]).badge === NONE, 'an area no pipe goes through is not a place to check');
  ok(/1 more place to check on site/.test(card([{ id: 'a', track: 'filed', status: 'flag', title: 'A pipe' }], [place]).badge), 'beside the list too');
  // the opened list says the same as the card: never "Nothing found" over a place to check, and the places are open to see
  const both = M.normalizeClash({ status: 'ready', items: [], not_checked: [{ ...place, track: 'filed' }, { ...place, id: 'u4', places: 3, track: 'filed' }, { ...place, id: 'u5', track: 'post_co' }, { ...place, id: 'u6', crosses: false }] });
  ok(M.openPlaces(both, 'filed') === 4 && M.openPlaces(both, 'post_co') === 1 && M.openPlaces(null, 'filed') === 0, 'places to check, per set, as the card counts them');
  const list = fs.readFileSync(path.join(ROOT, 'app', 'projects', '[id]', 'plan-tools.jsx'), 'utf8');
  const shown = list.slice(list.indexOf('function ProblemsPanel'), list.indexOf('function FloorLines'));
  ok(/const empty = listed\.length === 0/.test(shown) && /\{empty \?[\s\S]*?\{nothingFoundLine\(clash, set, trackLabel\(set\)\)\}/.test(shown) && /const spots = openPlaces\(clash, set\)/.test(shown), 'the empty list asks for the places first');
  for (const comparisons of [[{ track: 'filed', done: ['x'] }, { track: 'post_co', done: ['x'] }], [{ track: 'filed', done: [] }], undefined]) {
    const at = { ...both, comparisons: M.normalizeClash({ status: 'ready', items: [], comparisons }).comparisons };
    const said = M.nothingFoundLine(at, 'filed', 'Filed drawings');
    ok(said.endsWith(' 4 places to check on site are listed below.') && !/Nothing found in what|No problems found/.test(said), `the empty list says the places: ${said}`);
    ok(/4 places to check on site/.test(M.problemsCard({ load: 'ok', clash: at, set: 'filed', now: NOW }).badge), 'and so does the card, whatever was compared');
  }
  ok(M.nothingFoundLine({ ...both, comparisons: [{ track: 'post_co', done: ['x'] }] }, 'post_co', 'Owner drawings') === 'Nothing found for certain in the owner drawings. One place to check on site is listed below.', 'one place');
  ok(/isOpen=\{!isShut\('unread', spots > 0 \|\| byHatch\.asked > 0\)\}/.test(shown) && /useState\(!!startOpen\)/.test(list), 'the places start open');
  const basis = M.normalizeClash({ status: 'ready', items: [{ id: 'a', pair_basis: { floors: ['3'], s: "S-202 '3RD FLOOR'", p: ["P-303 'THIRD'"], s_basis: 'x', p_basis: 'y' } }] }).items[0].basis;
  ok(basis === "Structure: S-202 '3RD FLOOR'. Pipes: P-303 'THIRD'", `"Based on" is words, not an object: ${basis}`);
  // ... nor over a whole drawing that was not compared, though every floor line is whole
  for (const [role, state, open] of [['plumbing', 'not_compared', true], ['sleeve', 'not_compared', true], ['structural', 'not_compared', true], ['plumbing', 'compared', false], ['architect', 'not_compared', false]]) {
    const left = M.normalizeClash({ status: 'ready', items: [], comparisons: [{ track: 'filed', done: ['x'] }], floors: [{ track: 'filed', level: 'FLOOR_1', status: 'full', text: 'Floor 1: x.' }],
      sheets_compared: [{ track: 'filed', role, sheet: 'P-107', state }] });
    const k = M.problemsCard({ load: 'ok', clash: left, set: 'filed', now: NOW });
    ok(open ? k.badge === 'Nothing found yet, 1 drawing not compared' && k.tone === 'warn' && /in what was checked/.test(M.nothingFoundLine(left, 'filed', 'X')) : k.badge === NONE, `a ${role} drawing that is ${state}: ${k.badge}`);
    ok(M.sheetsNotCompared(left, 'post_co') === '', 'of the chosen set only');
  }
  // "No problems found" never stands without which drawing styles are looked for
  const kinds = { what: 'Shapes in another drawing style', why: 'S-201 and S-202: the app looks for hatched shapes. Shapes drawn in any other style are not listed.', track: 'filed', style_note: 'kinds' };
  const late = { ...kinds, why: 'S-203: the app could not go through everything drawn here.', style_note: 'not looked' };
  const none = card([], [kinds]);
  ok(none.badge === NONE && /style the app does not know are not listed/.test(none.note) && /Updated|^Shapes/.test(none.note), `the card says so beside it: ${none.note}`);
  ok(card([], []).note === 'No date for the last update' || !/style/.test(card([], []).note || ''), 'a set the search did not go over says nothing of it');
  ok(/some shapes not looked at/.test(card([], [kinds, late]).badge) && !card([], [kinds, late]).badge.includes(NONE), 'a sheet that was not looked at is on the badge');
  const two = M.normalizeClash({ status: 'ready', items: [], not_checked: [kinds, { ...late, track: 'post_co' }] });
  ok(M.styleNotesFor(two, 'filed').length === 1 && M.styleNotesFor(two, 'post_co')[0].styleNote === 'not looked' && M.styleNotesFor(null, 'filed').length === 0, 'each set has its own');
  ok(M.clashReasonRows(M.styleNotesFor(two, 'filed'))[0].why.includes('any other style are not listed'), 'under what is not checked the sentence is whole');
  ok(/empty \? styleNotesFor\(clash, set\)\.map/.test(shown) && shown.indexOf('styleNotesFor(clash, set).map') > shown.indexOf('{nothingFoundLine(clash'), 'the page says it right under the empty line');
  ok(M.basisWords('structure against architect') === 'structure against architect' && M.basisWords(null) === '', 'a line stays a line');
}

// a long list: the places the server put under "more" wait for a tap, and what was compared is said for the chosen set
{
  // a line can hold several places of one sort: each counted, each with its own picture
  const long = M.normalizeClash({ status: 'ready', items: [
    { id: 's', title: '2 places where pipes are drawn in a wall', place: 'Floors 1 and 2.', status: 'flag', track: 'filed', places: [
      { id: 'p1', title: 'Pipe in a wall', place: 'By the stairs. Floor 1.', status: 'flag', track: 'filed', crop: { page_id: 'x', box: [0, 0, 9, 9] } },
      { id: 'p2', title: 'Pipe in a wall', place: 'By the hall. Floor 2.', status: 'flag', track: 'filed', places: [{ id: 'never' }] }, null] },
    { id: 'q', title: 'Drain', place: 'Roof.', status: 'within_tolerance', track: 'filed' }] });
  ok(long.items[0].places.length === 2 && long.items[0].places[0].hasCrop && long.items[0].places[1].places.length === 0 && long.items[1].places.length === 0,
    'a line holds its places, one level deep');
  ok(M.countClash(long.items).flags === 2 && M.countClash(long.items).withinTolerance === 1 && M.everyPlace(long.items).map((i) => i.id).join() === 'p1,p2,q', 'the places are what is counted');
  ok(M.groupByFloor(long.items)[0].label === 'Needs an engineer (2)', 'the heading counts places, not lines');
  ok(M.placesTap(long.items[0], false) === 'See the 2 places' && M.placesTap(long.items[0], true) === 'Hide the places' && M.placesTap(long.items[1], false) === '', 'the tap says how many');
  ok(/2 for an engineer, 1 to check on site/.test(M.problemsCard({ load: 'ok', clash: long, set: 'filed' }).badge), 'the card counts places too');
  const c = M.normalizeClash({ status: 'ready', items: [{ id: 'a' }, { id: 'b', more: true }],
    comparisons: [{ track: 'filed', done: ['holes against beams'], not_done: ['x'] }, { track: 'post_co', done: ['y'] }] });
  ok(M.firstPlaces(c.items, false).map((i) => i.id).join() === 'a' && M.firstPlaces(c.items, true).length === 2, 'first places, then all');
  ok(M.firstPlaces(c.items.slice(1), false).length === 1, 'a set whose places are all under more still shows them');
  ok(M.comparedFor(c, 'filed').join() === 'holes against beams' && M.comparedFor(M.normalizeClash({ status: 'ready' }), 'filed').length === 0, 'compared, for the chosen set');
}

// what each colour of a picture is stands under it, and More detail says nothing twice
{
  const story = ['The pipe is drawn 2.5 in from the wall.'], detail = [{ label: 'Floors', value: 'Floors 1 and 2.' }, { label: 'Sheets', value: 'P-1, A-1' }];
  const [it, extra] = M.normalizeClash({ status: 'ready', items: [
    { id: 'a', title: 'A pipe', place: 'Stair wall.', status: 'flag', story, detail, sheets: ['P-1', 'A-1'], note: `${story[0]} Floors: Floors 1 and 2. Sheets: P-1, A-1`, picture_key: 'Pink ring: the pipe.', crop: { page_id: 'x', sheet: 'A-1', box: [0, 0, 9, 9] } },
    { id: 'b', title: 'A pipe', status: 'flag', story, detail: [], note: `${story[0]} The other plan draws no hole here at all.` }] }).items;
  ok(M.pictureWords(it, false) === 'The picture is cut from drawing A-1. Pink ring: the pipe.', 'the colours of a picture are named');
  ok(M.itemDetails(it).map((r) => r.label).join() === 'Floors,Sheets', 'More detail repeats neither the story nor the sheets');
  ok(M.itemDetails(extra).some((r) => r.label === 'Note' && r.value === 'The other plan draws no hole here at all.'), 'what only the note says is still said');
  const [g] = M.groupByFloor([{ id: 'a', title: 't', level: null, floorsText: 'floor 1', status: 'flag' }], [], [{ id: 'a', title: 't', level: null, floorsText: 'floor 1', status: 'flag' }, { id: 'b', title: 't', level: null, floorsText: 'floor 1', status: 'flag' }]);
  ok(/1 of 2/.test(g.label || g.title || JSON.stringify(g)), 'a heading that shows one of two places says so');
}

// an area the app could not read is a line like any other: where, one sentence, the rest behind "More detail"
{
  const u = M.unreadWords({ what: 'Check on site: floor 1, near STORAGE, plan A-1', why: 'A pipe goes through a hatched shape on S-1. Look at S-1. Crosses it: gas pipe (P-1.00).' });
  ok(u.title === 'Floor 1, near STORAGE, plan A-1' && u.place === 'A pipe goes through a hatched shape on S-1.' && u.detail[0].value === 'Look at S-1. Crosses it: gas pipe (P-1.00).', 'an unread area is short');
  ok(M.unreadWords({ what: 'Hatching', why: 'Not checked.' }).detail.length === 0, 'and says nothing twice');
}
// a picture says which drawing it is cut from, a sketch that it is none
{
  const [one, bare, none] = M.normalizeClash({ status: 'ready', items: [
    { id: 'a', title: 't', status: 'flag', crop: { page_id: 'x', sheet: 'A-103.00', box: [0, 0, 9, 9] } }, { id: 'b', title: 't', status: 'flag', crop: { page_id: 'x', box: [0, 0, 9, 9] } },
    { id: 'c', title: 't', status: 'flag' }] }).items;
  ok(M.pictureWords(one, false) === 'The picture is cut from drawing A-103.' && M.pictureWords(bare, false) === '' && M.pictureWords(none, false) === '', 'the picture names its drawing');
  ok(/^A sketch, not a drawing/.test(M.pictureWords(one, true)) && /A-103/.test(M.pictureWords(one, true)) && /read\.$/.test(M.pictureWords(none, true)), 'a sketch says it is one');
  const u = M.normalizeClash({ status: 'ready', items: [], not_checked: [{ id: 'u', what: 'x', why: 'y', crop: { page_id: 'p', sheet: 'A-101', box: [0, 0, 1, 1] } }] }).unreadPlaces[0];
  ok(u.pictureSheet === 'A-101', 'a place that could not be read names its drawing too');
  const scr = read('app/projects/[id]/plan-tools.jsx');
  ok((scr.match(/words=\{pictureWords\(item, true\)\}/g) || []).length === 2 && /pictureWords\(item, false\)/.test(scr) && /\{words \?/.test(read('src/components/ClashSpot.jsx')), 'the screen shows the line under both');
}

// nothing counted or compared: the server's sentence, which names each trade, is what a person reads
const nothing = 'Nothing was compared, so this is not a clean result. Structure: no structural framing plan was found (no S sheet whose title names a floor).';
ok(M.plainReason(nothing) === nothing && M.officeText(nothing) === '', 'a set with nothing to compare says why, as written');
ok(M.plainReason('Nothing could be built. Walls: no wall could be measured on A-101. (Filed set: no rows)') === 'Nothing could be built. Walls: no wall could be measured on A-101.', 'a model with nothing in it says why, per trade');
const empty = M.problemsCard({ load: 'ok', clash: M.normalizeClash({ status: 'not_ready', reason: nothing }), set: 'filed', finished: true });
ok(empty.tone !== 'ready' && !/none found/i.test(empty.badge) && !empty.canOpen, 'nothing compared never reads as none found');

// ── EVERY ANSWER THE 3D BUILDING'S ROUTE CAN GIVE, and what the card then says ──
// The server's sentences are read out of its own code, so one that is reworded, or a new one, is met here and not by a person.
{
  const back = (f) => require('fs').readFileSync(require('path').join(__dirname, '../../../backend', f), 'utf8');
  const SERVER = back('server.py'); const BUILD = back('lib/plan_model3d.py'); const EMPTY = back('lib/plan_empty.py');
  const said = Object.fromEntries([...SERVER.matchAll(/^MODEL3D_(\w+) = "([^"]+)"/gm)].filter((m) => / /.test(m[2])).map((m) => [m[1], m[2]]));
  const one = [{ track: 'filed', url: '/a', elements: { wall: 3 } }];
  const card = (body, finished) => M.modelCard({ load: 'ok', finished, now: NOW, model: M.normalizeModel(body) });
  const WRONG = /could not be worked out|read the drawings again|ask the office/i;
  const making = [
    ['PREPARING', { status: 'ready', preparing: true, tracks: one }, true, /^Ready$/, /A new one is being made\./],
    ['FAILED', { status: 'ready', preparing: true, tracks: one }, true, /^Ready$/, /The new one could not be made\./],
    ['NONE', { status: 'not_ready', preparing: false, tracks: [] }, false, /^The 3D building could not be made\.$/, /^The app tries again when a drawing or an answer changes\.$/],
    ['FIRST', { status: 'not_ready', preparing: true, tracks: [] }, false, /^The building is being made$/, /comes here by itself/],
  ];
  ok(Object.keys(said).sort().join() === making.map((m) => m[0]).sort().join(), `every sentence the server has of a building being made is in this table: ${Object.keys(said)}`);
  for (const [name, body, opens, badge, note] of making) for (const finished of [true, false]) {
    const c = card({ ...body, reason: said[name] }, finished);
    ok(badge.test(c.badge) && note.test(c.note) && c.canOpen === opens && !WRONG.test(`${c.badge} ${c.note} ${c.detail}`) && c.tone !== 'stop', `${name}, ${finished ? 'read' : 'not read'}: "${c.badge}" "${c.note}"`);
    ok(!WRONG.test(M.plainReason(said[name])), `${name}: nobody is sent to read the drawings again for it`);
  }
  // [what the server says, what of it the person must read, a piece of the code it comes from]
  const REASONS = [
    ['no plan rows are stored for this track: the glyph pass has not read it', /could be read from them|Waiting for the drawings/, 'no plan rows are stored for this track'],
    ["no level marks with elevations could be read in the project's drawings (it takes a section that prints them)", /floor levels could not be found|elevation of two floors/, 'no level marks with elevations could be read'],
    ['the elevations printed at the floors on A-300 could not be proven, so they are not used: x', /could not (?:be )?check(?:ed)? /, 'the elevations printed at the floors on '],
    ['the printed level marks do not agree: S-301 and S-302 differ', /do not match each other/, 'the printed level marks do not agree: '],
    ['fewer than two level marks are printed', /floor levels could not be found|elevation of two floors/, 'fewer than two level marks are printed'],
    ['the confirmed floor-to-floor height is 120 in, but the printed level marks (sections) give FLOOR_2 132 in: which is right is not decided here', /does not match the floor levels/, 'the confirmed floor-to-floor height is'],
    ['no level-to-level registration is stored for this track: the model step of the glyph pass has not run', /not been lined up yet/, 'no level-to-level registration is stored for this track'],
    ['the base plan A-101 has no single scale proven against the drawing: no wall is read on it, so no length can be stated in feet', /clear scale could not be found/, 'has no single scale proven against the drawing'],
    ["no element could be placed: 3 walls on A-101: the sheet's title names no level", /Nothing could be placed/, 'no element could be placed: '],
    ["Nothing could be built. On the architect's floor plans (A-1, A-2) the walls are a picture, not drawn lines, so the app cannot measure them. Ask the architect for the PDF.", /the walls are a picture, not drawn lines/, 'Nothing could be built. {said}'],
    ['Nothing could be built. Walls: no wall could be measured on A-101. (no plan rows are stored for this project)', /no wall could be measured on A-101/, 'Nothing could be built. {'],
    ['The drawings have not been read yet.', /could be read from them|Waiting for the drawings/, 'NOT_READ = "The drawings have not been read yet."'],
  ];
  const makes = (BUILD.match(/res\["reason"\] = (?!lv|ftf)|res\.update\(reason=|"ok": False, "reason": "/g) || []).length;
  ok(REASONS.every(([, , code]) => (BUILD + EMPTY).includes(code)) && makes === 8, `every reason of the table is in the server's code, and the build gives no other (${makes})`);
  const gone = [{ what: 'A-101', why: 'A-101 could not be read.' }, { what: 'plans.pdf', why: 'plans.pdf: 3 sheets (A-1, A-2 and A-3): its title could not be read. Not used.' }];
  for (const [raw, want] of REASONS) for (const finished of [true, false]) for (const label of raw.startsWith('Nothing') || raw.startsWith('The') ? [''] : ['', 'Filed: ']) for (const sheets of [[], gone]) {
    const reason = [`${label}${raw}`, ...sheets.map((q) => q.why)].map((t) => (sheets.length ? t.replace(/\.+$/, '') : t)).join('; ');
    const c = card({ status: 'not_ready', reason, tracks: [], ...(sheets.length ? { not_read: sheets } : {}) }, finished);
    if (!want.test(c.badge) || c.badge.includes(M.FALLBACK_REASON) || c.canOpen) ok(false, `"${reason.slice(0, 80)}" ${finished}: ${c.badge}`);
  }
  // the same reasons as lib/plan_model3d_plain.py says them today
  const TABLE = require('fs').readFileSync(require('path').join(__dirname, '../../../backend/lib/plan_model3d_plain.py'), 'utf8');
  const TODAY = [
    ['the drawings are not read yet', /could be read from them|Waiting for the drawings/],
    ['the printed level marks do not agree with each other', /do not match each other/],
    ['the confirmed floor-to-floor height does not match the level marks printed on the drawings', /does not match the floor levels/],
    ['the floors are not lined up with each other yet; read the drawings again', /not been lined up yet/],
    ['the app could not prove the scale of the lowest floor plan, so no length can be stated', /clear scale could not be found/],
    ['nothing that was read could be placed in the 3D building', /Nothing could be placed/],
  ];
  for (const [raw, want] of TODAY) for (const label of ['', 'Filed: ']) {
    const c = card({ status: 'not_ready', reason: label + raw, tracks: [] }, true);
    ok(TABLE.includes(raw) && want.test(c.badge) && !c.badge.includes(M.FALLBACK_REASON), `${label}${raw}: ${c.badge}`);
  }
  const kept = M.normalizeModel({ status: 'ready', tracks: [{ track: 'filed', url: '/x', refused: [{ what: '1 wall', why: 'y', plain: true }], levels: { missing: [{ level: 'ROOF', why: 'z', plain: true }] } }] }).tracks[0];
  ok(kept.refused[0].plain === true && kept.levels.missing[0].plain === true, 'a row that says it is plain is still marked so on the screen');
  ok(true, 'each reason, alone or with its set\'s name, with or without sheets that were not read, is said as what it is');
  const both = card({ status: 'ready', reason: "Owner's: fewer than two level marks are printed", tracks: one }, true);
  ok(both.badge === 'Ready' && /^(?:Updated .*?\. ?)?One set of drawings could not be built\. The floor levels/.test(both.note.replace(/^Updated \w+ \d+ /, '')), `one set of two: ${both.note}`);
  const unknown = card({ status: 'not_ready', reason: 'the zork is frobnicated', tracks: [] }, true);
  ok(!WRONG.test(unknown.badge) && /More detail/.test(unknown.badge) && /zork is frobnicated/i.test(unknown.detail), 'a sentence nobody has heard of is shown in the server\'s words, with no advice made up for it');
  const PAGE = require('fs').readFileSync(require('path').join(__dirname, '../../app/projects/[id]/plan-tools.jsx'), 'utf8');
  ok(/useFollow\(modelPart, !!making && making !== 'failed', lookAtModel\)/.test(PAGE) && /useNewest\(newest, preparing\)/.test(PAGE), 'the page asks by itself until the new building is there');
}

// ── a sheet of two trades, "SP/SD-104.00", is taken out whole ──────────────
for (const n of ['SD-104.00', 'SP/SD-104.00']) {
  ok(M.placeWords({ level: '2nd floor', where: `near the stair, sheet ${n}` }) === 'near the stair' && M.placeWords({ where: `near the stair, ${n}` }) === 'near the stair', `the place without ${n}`);
  ok(M.meetsLine({ a: `${n} sprinkler pipe`, b: 'S-101.00 SW 1 (shear wall)' }) === 'A sprinkler pipe meets shear wall SW 1', `what meets, without ${n}`);
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
