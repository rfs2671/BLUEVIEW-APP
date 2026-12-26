// Run: node src/components/modelViewerTruth.test.cjs
// What the 3D building SAYS is true, short and plain, and what was tapped is never hidden by its own answer.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('../utils/esmHarness.cjs');
const has = (f) => fs.existsSync(path.join(__dirname, f));
const W = loadEsm('src/components/modelViewerWords.js');
const G = loadEsm('src/components/modelViewerGuide.js');
const T = loadEsm('src/components/modelViewerTour.js');
const L = loadEsm('src/components/modelViewerLabels.js');
const P = loadEsm('src/components/modelViewerPlans.js');
const M = loadEsm('src/utils/planTools.js');
const A = has('modelViewerAnswer.js') ? loadEsm('src/components/modelViewerAnswer.js') : {};
let pass = 0; let fail = 0;
function ok(cond, label) { if (cond) { pass += 1; console.log(`  PASS  ${label}`); } else { fail += 1; console.log(`  FAIL  ${label}`); } }
function group(name, fn) { try { fn(); } catch (e) { ok(false, `${name}: ${e.message}`); } }
const inches = (n) => M.lengthWords(n);

group('door sizes', () => {
  const door = (x) => W.tapSentence({ kind: 'door', level: 'FLOOR_2', sheet: 'A-102.00', height_confirmed: false, swing: 'drawn', ...x }, 'Door', inches);
  ok(/^Door, 2nd floor\. Its size was not read\./.test(door({ gap_in: 40, width_in: 40 })) && !/3 ft|40|wide/.test(door({ gap_in: 40, width_in: 40 })), 'a width measured off the lines is never said');
  ok(/^Door, 3 ft wide and 7 ft high, 2nd floor\. This size is printed beside it, on drawing A-102\.00\./.test(door({ size_w_in: 36, size_h_in: 84, size_from: 'beside', size_sheet: 'A-102.00', gap_in: 34.2 })), `the printed size, and where it is printed: ${door({ size_w_in: 36, size_h_in: 84, size_from: 'beside', size_sheet: 'A-102.00' })}`);
  ok(/This size is in the door schedule, type D30, on drawing A-9\./.test(door({ size_w_in: 30, size_h_in: 80, size_from: 'schedule', size_sheet: 'A-9', door_type: 'D30' })), 'a size from the schedule names the type and the drawing');
  const two = door({ size_w_in: 36, size_h_in: 84, size_from: 'beside', size_sheet: 'A-102.00', size_other_w_in: 30, size_other_h_in: 84, size_other_sheet: 'A-9', door_type: 'D30' });
  ok(/The door schedule says 2 ft 6 in wide and 7 ft high\. The two do not agree, so ask before you order\./.test(two), `two printed sizes that differ are both said: ${two}`);
  ok(/^Door type B, 2nd floor\. Its size was not read\./.test(door({ door_type: 'B' })), 'a type that was read is said, a size that was not is not');
  ok((door({ door_type: 'B' }).match(/not read|not confirmed/g) || []).length === 1, 'and it is said once that something is not known');
  const win = W.tapSentence({ kind: 'window', level: 'FLOOR_2', width_in: 59.6 }, 'Window', inches);
  ok(/Its size was not read/.test(win) && !/wide/.test(win), 'the same for a window');
  ok(!/wide/.test(W.tapSentence({ kind: 'opening', width_in: 48, level: 'FLOOR_2' }, 'Opening', inches)), 'and for an opening');
});

group('floor names', () => {
  ok(['SUB_CELLAR', 'SUB_BASEMENT', 'CELLAR', 'BASEMENT', 'GROUND', 'FLOOR_1', 'MEZZANINE'].map((l) => W.floorName(l)).join('|') === 'Sub-cellar|Sub-basement|Cellar|Basement|Ground floor|1st floor|Mezzanine', 'every floor has its own name');
  ok(W.orderFloors(['BASEMENT', 'FLOOR_1', 'SUB_CELLAR', 'GROUND', 'CELLAR']).join() === 'SUB_CELLAR,CELLAR,BASEMENT,GROUND,FLOOR_1', 'and its own place');
  W.learnFloors([{ level: 'PODIUM', label: 'Podium Deck' }, { level: 'FLOOR_1', label: '1st Floor' }]);
  ok(W.floorName('PODIUM') === 'Podium deck' && W.floorName('FLOOR_1') === '1st floor', 'the server\'s own list of floors names them');
  ok(P.openingPlan([{ level: 'CELLAR', url: 'c', box_ft: { x0: 0, z0: 0, x1: 9, z1: 9 } }, { level: 'SUB_CELLAR', url: 's', box_ft: { x0: 0, z0: 0, x1: 9, z1: 9 } }]) === 's', 'the drawing fetched first is the lowest floor\'s');
  ok(/^Not in this model: roof\. The drawings show this floor\./.test(W.missingLevelsLine([{ level: 'ROOF' }])) && /show these floors\./.test(W.missingLevelsLine([{ level: 'ROOF' }, { level: 'BULKHEAD' }])), 'one missing floor is one floor');
});

group('what is told', () => {
  ok(W.legendNote('Walls', 404, 'FLOOR_3') === 'The walls on the 3rd floor are lit up.' && !/\d+ drawn/.test(W.legendNote('Shear walls (extra-strong walls)', 12, 'FLOOR_3')), 'pieces of wall are never told as a number of walls');
  ok(W.legendNote('Doors', 3, 'FLOOR_1').startsWith('Doors: 3 drawn on the 1st floor.') && !/94/.test(W.legendNote('Columns (concrete)', 94, null)), 'things are counted on one floor; the same column on seven floors is not seven');
  const doors = (n, l, m) => W.legendNote('Doors', n, l, m);
  ok(doors(3, 'FLOOR_1', { marked: 17, drawn: 3 }) === 'Doors: 3 drawn on the 1st floor. Most doors are not drawn.', `asked about the doors, the answer is the same as under the picture: ${doors(3, 'FLOOR_1', { marked: 17, drawn: 3 })}`);
  ok(doors(20, null, { marked: 90, drawn: 20 }) === 'Doors: 20 drawn in the whole building. Most doors are not drawn.', 'for the whole building too');
  ok(doors(15, 'FLOOR_1', { marked: 17, drawn: 15 }) === 'Doors: 15 drawn on the 1st floor. The drawings may show more.' && doors(3, 'FLOOR_1') === 'Doors: 3 drawn on the 1st floor. The drawings may show more.', 'not said where most of them are drawn, or nothing is known');
  ok(doors(0, 'FLOOR_2', { marked: 17, drawn: 0 }) === 'Doors: none drawn on the 2nd floor. The drawings show some.', `none drawn where the drawings mark some: ${doors(0, 'FLOOR_2', { marked: 17, drawn: 0 })}`);
  ok(W.legendNote('Windows', 3, 'FLOOR_1', { marked: 17, drawn: 3 }) === 'Windows: 3 drawn on the 1st floor. The drawings may show more or fewer.', 'the door marks say nothing of windows');
  const names = W.legendRows(new Map([['bearing wall', '#1'], ['shear wall', '#2']])).map((r) => r.label);
  ok(names[1].startsWith('Load-bearing walls') && W.kindWords(['bearing wall'])[0] === 'load-bearing walls', 'one part has one name');
  ok(G.shortGaps(['wall', 'door', 'window'], [], 'here', { marks: { marked: 20, drawn: 2 } }).startsWith('Most doors are not drawn.') && G.shortGaps(['wall', 'door'], [], 'here', { marks: { marked: 20, drawn: 18 } }).includes('Some doors may be missing.'), 'most doors missing is said as that');
  ok(!/Only the drawing is here/.test(G.shortGaps(['area label'], [], 'here', { plan: false })) && /^Only the floor plan is shown here\./.test(G.shortGaps(['area label'], [], 'here', { plan: true })), 'a drawing is only spoken of when one is shown');
  const K = new Map([['A', ['plumbing stack']], ['B', ['wall']], ['C', ['wall']], ['D', ['plumbing stack']]]);
  ok(/^No pipes are drawn on the B and C/i.test(G.skippedLine(K, ['A', 'B', 'C', 'D'], null)), `with every floor on show the floors without pipes are named: ${G.skippedLine(K, ['A', 'B', 'C', 'D'], null)}`);
  ok(/One wall on the 1st floor stands far away from the building/.test(G.strayLine([{ kind: 'wall', level: 'FLOOR_1' }])) && G.strayLine([]) === '', 'a stray part is named');
});

group('what is not shown', () => {
  // a wall drawn as the strong wall, or once instead of twice, IS on the picture
  const on = [{ what: '71 wall on A-1, A-2', why: "the same wall is on the engineer's drawing as a strong wall: it is drawn once, as the strong wall" }, { what: '13 wall on A-1', why: 'wholly covered by other walls read at the same place: not drawn twice' }];
  ok(W.notShownLine(on) === '' && W.notShownRows(on).length === 0, `what is drawn is not said to be missing: ${W.notShownLine(on)}`);
  const some = [...on, { what: '32 wall on A-6', why: 'the sheet does not register to the base plan: x' }, { what: '279 column on A-1', why: 'no model of this kind of element exists' }];
  ok(W.notShownLine(some) === 'Some parts are not shown yet (279 columns, some walls).', `pieces of wall are not a number of walls: ${W.notShownLine(some)}`);
  const rows = W.notShownRows(some);
  ok(rows.length === 2 && rows[0].text === 'Some walls (drawing A-6)' && rows[1].text === '279 columns (drawing A-1)', `nor in More detail: ${rows.map((r) => r.text).join('; ')}`);
  ok(W.notShownLine([{ what: '10 shear wall on A-6', why: 'x' }, { what: '4 bearing wall on A-6', why: 'x' }]) === 'Some parts are not shown yet (some shear walls, some load-bearing walls).', 'the strong walls too');
});

group('every floor of the stack is named, none under the tour button', () => {
  // the tour button stands over the right half of the picture's top; names beside the stack on that side start under it (76)
  const side = (n, h, o) => L.namesSide(n, h, o);
  ok(side(7, 400) === 'right' && side(2, 228) === 'right', 'where the names fit under the button they stand on the right');
  ok([208, 212, 228, 248].every((h) => side(7, h) === 'left') && side(8, 248) === 'left', 'where they do not, they stand on the other side, which has the whole height');
  ok(side(8, 208) === 'some' && side(30, 400) === 'some', 'a stack too high for either has some without a name, and says so');
  ok(side(7, 228, { widest: 90, free: 84 }) === 'some' && side(7, 228, { widest: 90, free: 90 }) === 'left' && side(4, 228, { widest: 90, free: 20 }) === 'right', 'nor do they stand there where the button reaches over them');
  ok(side(7, 212, { foot: 44 }) === 'some' && side(7, 230, { foot: 44 }) === 'left', 'the tag in the corner is kept clear of');
  let bad = 0;
  for (let n = 2; n <= 24; n += 1) for (let h = 150; h <= 520; h += 1) {
    const s = side(n, h); if (s === 'some') continue;
    const ys = Array.from({ length: n }, (_, i) => h - 14 - (i * (h - 80)) / Math.max(1, n - 1));
    const r = L.floorNames(ys, ys.map((_, i) => `FLOOR_${i + 1}`), { gap: 27, high: h, ...L.namesRoom(s, h) });
    const at = [...r.at.values()].sort((a, b) => a - b);
    if (r.left || at.length !== n || at.some((y, i) => i && y - at[i - 1] < 26.9) || at[0] < 14 || at[n - 1] > h - 14 || (s === 'right' && at[0] < 76)) bad += 1;
  }
  ok(bad === 0, `2 to 24 floors, 150 to 520 dots high: every name is there, apart, on the picture and clear of the button (${bad} bad)`);
});

group('a phone on its side', () => {
  const S = loadEsm('src/components/modelViewerSight.js');
  ok([[568, 320], [580, 360], [620, 320], [533, 320], [480, 320], [640, 300], [844, 390]].every(([w, h]) => S.besideOf(w, h)), 'the buttons go beside the picture, so the building is not a speck');
  ok([[390, 844], [360, 640], [430, 400], [600, 700], [768, 1024]].every(([w, h]) => !S.besideOf(w, h)) && S.besideOf(1000, 1200), 'a phone held up keeps them under it; a wide window has them beside it');
  let bad = 0;
  for (let w = 480; w < 1000; w += 1) { const c = S.sideWidth(w); if (c < 200 || c > 322 || w - c - 92 < 180) bad += 1; }
  ok(bad === 0, `both columns have room at every width (${bad} bad)`);
  // The browser tells of a new size, never of a new place: a window that narrows moves the tour button and leaves its size alone.
  const go = { offsetLeft: 200, offsetTop: 10, offsetWidth: 90, offsetHeight: 48 };
  const at = S.standingAt([go])[0]; go.offsetLeft = 90;
  ok(at.l === 196 && at.r === 294 && at.t === 6 && at.b === 62 && S.standingAt([go])[0].l === 86, 'what stands on the picture is taken where it stands now');
  const scene = fs.readFileSync(path.join(__dirname, 'modelViewerScene.js'), 'utf8');
  ok(/setOver:[^\n]*side !== namesOnSide\(\)\) refitNow\(\)/.test(scene), 'names that change sides because the button got shorter move the building too');
  const free = L.noteFree; const walls = { l: 6, r: 140, t: 156, b: 194 };
  ok(free([walls], { w: 230, h: 200, foot: 44 }) && !free([walls], { w: 230, h: 200, foot: 8 }) && !free([{ l: 6, r: 220, t: 120, b: 194 }], { w: 230, h: 200, foot: 44 }) && free([], { w: 230, h: 200, foot: 8 }), '"Some floor names do not fit" stands above "Walls not drawn", not instead of nothing');
  ok(/W\.w = w; W\.h = h;\s+blocks = standing\(\);/.test(scene), 'and taken again whenever the picture gets another size');
});

group('stairs', () => {
  const s = (no, x) => ({ kind: 'stair', stair_no: no, run_from: 'FLOOR_1', run_to: 'FLOOR_7', run_sheets: ['a', 'b', 'c', 'd', 'e'], outline_read: true, typical_note: 'floors 5, 6 and 7 share one drawing', ...x });
  const said = T.stairsSay([s(1), s(2)]);
  ok(said === 'Stairs 1 and 2: from the 1st floor to the 7th floor. Shown on 5 drawings. Floors 5, 6 and 7 share one drawing.', `two stairs that run together are said once: ${said}`);
  ok(/^Stair 1: .*Stair 2: /.test(T.stairsSay([s(1), s(2, { run_to: 'FLOOR_3' })])), 'two that do not, each');
  ok(/Its size was not read/.test(T.stairsSay([s(1, { outline_read: false })])), 'a stair that is only named says so');
});

group('the answer on the picture', () => {
  const long = 'Stair 1: from the 1st floor to the 7th floor. Shown on 5 drawings. Floors 5, 6 and 7 share one drawing. Another sentence stands here.';
  for (const [w, h] of [[300, 320], [340, 422], [430, 268], [306, 400]]) {
    const r = A.answerRoom(w, h);
    const q = A.splitAnswer(long, r);
    const lines = Math.ceil(q.say.length / (r.perLine * 0.8));
    ok(A.cardHeight(Math.min(lines, r.lines)) <= h / 3 + 0.5, `${w}x${h}: the answer is a third of the picture at most (${A.cardHeight(Math.min(lines, r.lines))})`);
    ok(q.say && q.more && `${q.say} ${q.more}` === long, `${w}x${h}: nothing is lost, the rest is behind More`);
    for (let y = 0; y <= h; y += 10) {
      const top = A.cardAtTop(y, h);
      const c = top ? { t: 64, b: 64 + h / 3 } : { t: h - 10 - h / 3, b: h - 10 };
      if (y > c.t - 6 && y < c.b + 6) { ok(false, `${w}x${h}: a tap at ${y} is under its own answer`); break; }
    }
  }
  ok(A.splitAnswer('Short.', { lines: 3, perLine: 30 }).more === '', 'a short answer has no More');
});

group('in sight', () => {
  const S = loadEsm('src/components/modelViewerSight.js');
  // a page that scrolls: the viewer's top at `at`, a picture `pic` high that sticks, the floor buttons under it or beside it
  const page = (at, pic, chips, bar, low, beside) => {
    const seenTop = beside ? at : Math.max(bar, Math.min(at, at + 2000));
    const floorsTop = beside ? at : at + pic + 8;
    return { top: bar, bottom: low, from: at, seenTop, stage: seenTop + pic, floorsTop, floors: floorsTop + chips };
  };
  let bad = '';
  for (const [low, pic, chips, beside] of [[844, 400, 160, false], [390, 268, 160, true], [360, 260, 160, true], [585, 400, 220, true], [900, 570, 110, true]]) for (let at = -1500; at <= 1500; at += 37) {
    const d = S.moveFor(page(at, pic, chips, 56, low, beside));
    const p = page(at - d, pic, chips, 56, low, beside);
    if (p.seenTop < 55 || p.stage > low + 1 || p.floorsTop < 55 || p.floors > low + 1) bad = bad || `${low} high, from ${at}: ${JSON.stringify(p)}`;
    if (S.moveFor(p)) bad = bad || `${low} high, from ${at}: it moves twice`;
  }
  ok(!bad, `wherever the page was, one move brings the picture and the floor buttons on the screen (${bad || 'none missed'})`);
  ok(S.sizeChanged({ w: 390, h: 844 }, { w: 844, h: 390 }) && S.sizeChanged({ w: 1030, h: 800 }, { w: 1020, h: 800 }) && !S.sizeChanged({ w: 390, h: 844 }, { w: 390, h: 760 }) && !S.sizeChanged({ w: 390, h: 844 }, { w: 390, h: 480 }, true), 'a turned phone moves the page, an address bar or a keyboard does not');
  ok(S.inSight(page(60, 400, 100, 56, 844, true)) && !S.inSight(page(-500, 400, 100, 56, 844, true)), 'half a picture on the screen is being looked at');
});

group('names', () => {
  const box = { w: 360, h: 400 };
  const items = [{ id: 'apt1', ax: 180, ay: 200, w: 60, h: 26, rank: 10 }, { id: 'apt2', ax: 186, ay: 206, w: 60, h: 26, rank: 11 }, { id: 'stair', ax: 183, ay: 203, w: 70, h: 26, rank: 5 }];
  ok(L.bestTags(items, box, true).has('stair'), 'a stair is never given up for a home');
  {
    // eight homes in two rows; an answer opens over the lower one, then closes
    const eight = [...Array(8)].map((_, k) => ({ id: 'h' + k, ax: 60 + (k % 4) * 80, ay: k < 4 ? 80 : 215, w: 40, h: 26, rank: 10 + k }));
    const lit = { id: 'st', ax: 180, ay: 150, w: 60, h: 26, rank: 5, must: true };
    const all = [...eight, lit]; const o = { w: 340, h: 300 };
    const rest = L.bestTags(all, o, true);
    const card = [{ l: 0, t: 220, r: 340, b: 300 }];
    const open = L.keepTags ? L.keepTags(rest, all, { ...o, blocks: card }) : new Map();
    ok(open.size >= 5 && open.size <= rest.size && [...open].every(([k, p]) => p.x === rest.get(k).x && p.y === rest.get(k).y && p.y + 26 <= 220), 'an answer that opens moves no name: it only covers some');
    const named = L.keepTags ? L.keepTags(rest, all.map((q) => (q.id === 'h6' ? { ...q, force: true, ay: 200 } : q)), { ...o, blocks: card }) : new Map();
    // what is lit glows for a while: every frame of it is drawn with the picture standing still, and no name may move in any of them
    const how = L.namesTurn || (() => 'none');
    const still = { pose: 'p', settled: 'p', rest: true, hand: false, lit: true, covered: true, coveredThen: false };
    ok(how({ ...still, resting: false }) === 'keep' && how({ ...still, resting: true }) === 'keep', 'the names stay while what was tapped glows');
    ok(how({ ...still, hand: true, resting: false }) === 'keep', 'and while a finger only rests on the picture');
    ok(how({ ...still, pose: 'q', resting: false, lit: false }) === 'follow' && how({ ...still, pose: 'q', resting: true, lit: false }) === 'anew', 'a turned picture takes its names along, and settles them once it rests');
    ok(how({ ...still, pose: 'q', resting: true, lit: true }) === 'follow', 'with something lit nothing is settled anew');
    ok(how({ ...still, resting: true, lit: false, covered: false, coveredThen: true }) === 'anew', 'names first placed round an answer are placed again when it closes');
    ok(named.has('h6') && named.get('h6').y + 26 <= 220 && [...named].every(([k, p]) => k === 'h6' || (p.x === rest.get(k).x && p.y === rest.get(k).y)), 'what was tapped is named where the answer is not, and no other name moves for it');
  }
  const f7 = Array.from({ length: 7 }, (_, i) => `FLOOR_${i + 1}`);
  const r = L.floorNames(f7.map((_, i) => 190 - i * 18), f7, { gap: 27, top: 18, bottom: 250 });
  ok(r.at.size === 7 && r.left === 0 && r.lead === true, 'floors that lie close together are all named, with a line from each name');
  const ys = [...r.at.keys()].sort((a, b) => a - b).map((k) => r.at.get(k));
  ok(ys.every((y, i) => y >= 18 && y <= 250 && (!i || ys[i - 1] - y >= 26.9)), 'and no two names touch');
  {
    // a phone held sideways: the top floors stand higher on the picture than the names may start
    let bad = '';
    for (let h = 300; h <= 420; h += 5) for (let step = 12; step <= 40; step += 1) for (const top of [76, 18]) {
      const at = f7.map((_, i) => h - 30 - i * step);
      const seen = at.filter((y) => y >= 0 && y <= h).length;
      const q = L.floorNames(at, f7, { gap: 27, top, bottom: h - 18, high: h });
      if (q.at.size + q.left !== seen) bad = bad || `${h} high, ${step} apart, names from ${top}: ${seen} floors on the picture, ${q.at.size} named, ${q.left} said to be missing`;
      if ((seen - 1) * 27 <= h - 18 - top && q.left) bad = bad || `${h} high, ${step} apart: room for all, ${q.left} left out`;
      const l = [...q.at].sort((a, b) => a[0] - b[0]).map((e) => e[1]);
      if (l.some((y, i) => y < top - 0.1 || y > h - 17.9 || (i && l[i - 1] - y < 26.9))) bad = bad || `${h} high, ${step} apart: names at ${l.map(Math.round).join()}`;
    }
    ok(!bad, `every floor on the picture has its name, or is said not to (${bad || 'none missed'})`);
  }
  ok(!L.floorNames(f7.map((_, i) => 600 - i * 60), f7, { gap: 27, top: 18, bottom: 700 }).lead, 'where there is room no line is needed');
});

group('the plan picture', () => {
  const pl = [{ level: 'FLOOR_1', url: 'a', sheet: 'A-1', box: { x0: 0, z0: 0, x1: 10, z1: 10 } }];
  ok(P.planTag(pl, 'FLOOR_1', [], [], []) === 'Floor plan is coming' && /^The floor plan is on its way\./.test(P.planLine(pl, 'FLOOR_1', [], [], [])), 'on its way is said while it is');
  ok(P.planTag(pl, 'FLOOR_1', [], [], ['a']) === 'Drawing A-1', 'and that it is here once it is');
  ok(P.planOrder([{ level: 'F', url: 'u', searched: true, box_ft: { x0: 0, z0: 0, x1: 9, z1: 9 } }])[0].searched === true, 'a picture that has to be trimmed says so');
  // 100 x 80 dots over 50 x 40 ft: ink from dot 20 to 99 across, 10 to 60 down
  const w = 100; const h = 80; const g = new Uint8Array(w * h).fill(255);
  for (let y = 10; y <= 60; y += 1) for (let x = 20; x < 100; x += 1) if (y === 10 || y === 60 || x === 20) g[y * w + x] = 0;
  const q = P.inkBox(g, w, h, { x0: 0, z0: 0, x1: 50, z1: 40 }, 1);
  ok(Math.abs(q.box.x0 - 9) < 0.01 && q.box.x1 === 50 && Math.abs(q.box.z0 - 4) < 0.01 && Math.abs(q.box.z1 - 31.5) < 0.01, `the board is the plan's own size: ${JSON.stringify(q)}`);
  ok(q.cut.join() === 'right' && /goes on past the right side/.test(P.planCutLine(q.cut)) && P.planCutLine([]) === '', 'a plan that runs off its picture says on which side');
  // what was read reaches from 12 to 47 ft across and 3 to 32 down: the board has that size from the start and only grows where the plan goes on
  const kn = { x0: 12, z0: 3, x1: 47, z1: 32 };
  const u = P.inkBox(g, w, h, { x0: 0, z0: 0, x1: 50, z1: 40 }, 1, kn);
  ok(Math.abs(u.box.x0 - 9) < 0.01 && u.box.x1 === 50 && Math.abs(u.box.z0 - 3) < 0.01 && Math.abs(u.box.z1 - 32) < 0.01, `where the plan ends inside what was read the board stands still: ${JSON.stringify(u.box)}`);
  ok(P.planOrder([{ level: 'F', url: 'u', searched: true, known_ft: kn, box_ft: { x0: 0, z0: 0, x1: 50, z1: 40 } }])[0].known.x1 === 47, 'the server says which part is known');
  ok(P.inkBox(new Uint8Array(100).fill(255), 10, 10, { x0: 0, z0: 0, x1: 5, z1: 5 }, 1) === null, 'an empty picture has no size of its own');
});

group('one stray part', () => {
  const B = loadEsm('src/components/modelViewerBulk.js');
  const house = Array.from({ length: 20 }, (_, i) => ({ min: { x: i * 2, z: 0 }, max: { x: i * 2 + 3, z: 30 } }));
  const far = { min: { x: 400, z: 300 }, max: { x: 405, z: 301 } };
  ok([...B.strayParts([...house, far])].join() === '20' && B.strayParts(house).size === 0, 'a part far from all the rest is told apart');
  const second = Array.from({ length: 6 }, (_, i) => ({ min: { x: 120 + i * 3, z: 0 }, max: { x: 122 + i * 3, z: 20 } }));
  ok(B.strayParts([...house, ...second]).size === 0, 'a second building is no stray');
  ok(B.strayParts([...house, far, far, far], (i) => (i < 20 ? i : 'far')).size === 3, 'one drawn part shown on three floors is one part');
  // whatever the building's size, one stray never takes more than nothing from the picture
  for (const s of [0.3, 1, 4]) for (const d of [60, 200, 2000]) {
    const set = B.strayParts([...house.map((b) => ({ min: { x: b.min.x * s, z: 0 }, max: { x: b.max.x * s, z: 30 * s } })), { min: { x: 41 * s + d, z: 5 }, max: { x: 42 * s + d, z: 6 } }]);
    ok(set.size === (d > 25 && d > (41 * s) / 3 ? 1 : 0), `size ${s}, ${d} ft away`);
  }
});

group('a very long word', () => {
  const S = loadEsm('src/utils/softWords.js');
  const parts = (t) => t.split(/[\s\u00ad-]+/);
  for (const t of ['Pneumonoultramicroscopicsilicovol', 'A'.repeat(80), '12 Extraordinarilylongstreetnameburg Avenue']) {
    const q = S.softWords(t);
    ok(q.replace(/\u00ad/g, '') === t && parts(q).every((x) => x.length <= S.LONGEST), `${t.slice(0, 20)}: may be parted, nothing is lost`);
    ok(parts(q).every((x) => x.length >= 4 || t.includes(` ${x}`) || t.startsWith(`${x} `)), 'never down to a few letters');
  }
  ok(S.softWords('Boulevard Apartments, Building 4') === 'Boulevard Apartments, Building 4' && S.softWords(null) === '', 'an ordinary name is left as it is');
});

group('wired', () => {
  const read = (p) => fs.readFileSync(path.join(__dirname, '..', '..', p), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|\s)\/\/.*$/gm, '');
  const page = read('app/projects/[id]/plan-tools.jsx'); const web = read('src/components/ModelViewer.web.jsx'); const scene = read('src/components/modelViewerScene.js');
  ok(/doorMarks=\{track\.doorMarks\}/.test(page) && /learnFloors\(levels && levels\.shown\)/.test(web), 'the viewer is told how many doors are marked and what the floors are called');
  ok((page.match(/\{panel3d\}/g) || []).length === 1 && !/isDesktop \? <>\{panel3d\}/.test(page) && !/!isDesktop \? panel3d/.test(page) && (page.match(/isDesktop && styles\.last/g) || []).length === (page.match(/<OpenPanel /g) || []).length && (page.match(/styles\.last/g) || []).length === (page.match(/<OpenPanel /g) || []).length, 'the opened building has one place on the page, and only on a wide window does it go under all the cards');
  ok(/backOr\(router, /.test(page), 'Back works on a page that was opened from a link');
  // a column of words in a row never shrinks under its longest word: every flexible text style on these screens says so
  for (const f of ['app/projects/[id]/plan-tools.jsx', 'src/components/ModelViewer.web.jsx', 'src/components/PlanUI.jsx', 'src/components/PlanQuestionsBanner.jsx', 'src/components/DrawingsDisagree.jsx', 'src/components/ReadingProgress.jsx']) {
    const bare = read(f).split('\n').filter((l) => /^\s+\w+: \{.*(flex: 1\b|flexShrink: 1\b)/.test(l) && (/fontSize/.test(l) || /^\s+grow:/.test(l)) && !/LONGEST_WORD|wordColumn/.test(l));
    ok(!bare.length, `${f}: no flexible column of words without its longest word's room (${bare.map((l) => l.trim().slice(0, 40)).join('; ') || 'none'})`);
  }
  ok(/!tourRef\.current\) ctlRef\.current\.clearTap\(\)/.test(web), 'what was lit on one floor is put out on the next');
  ok(/resumeRef\.current = tourLeft\(\)/.test(web) && /startTour\(from\)/.test(web), 'a tour whose picture was lost goes on when the picture is back');
  ok(/!farAway\.has\(pt\)/.test(scene), 'the picture is framed without the stray part');
});

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
