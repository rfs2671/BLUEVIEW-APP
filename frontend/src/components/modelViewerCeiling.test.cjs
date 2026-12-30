// Run: node src/components/modelViewerCeiling.test.cjs
// Where the ceiling comes down: the list of places where a duct and a drain cross, its words and its order; and what is not drawn, in few words
// with the rest behind "More".
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('../utils/esmHarness.cjs');
const P = loadEsm('src/utils/planTools.js');
const W = loadEsm('src/components/modelViewerWords.js');
const G = loadEsm('src/components/modelViewerGuide.js');
const N = loadEsm('src/components/modelViewerWalkWorld.js');
const V = loadEsm('src/components/modelViewerMotion.js');
let C = {}; try { C = loadEsm('src/components/modelViewerCeiling.js'); } catch (_e) { /* the old code has none */ }
const read = (p) => fs.readFileSync(path.join(__dirname, p), 'utf8');
let pass = 0; let fail = 0;
const ok = (c, m) => { let r = false; try { r = typeof c === 'function' ? c() : c; } catch (_e) { r = false; } if (r) { pass += 1; console.log('  PASS ', m); } else { fail += 1; console.log('  FAIL ', m); } };

const place = (level, drop, because, sheets, more) => ({ level, at: [1, -2], drop_in: drop, because, sheets, clear_height_in: null, ids: ['a@1', 'b@1'], said: 'x', ...more });
const raw = [
  place('FLOOR_3', 11, ['duct, size not printed', 'duct, size not printed'], ['M-103.00']),
  place('FLOOR_2', 17, ['sanitary drain, size not printed', 'duct 8x6'], ['P-203.00', 'M-102.00']),
  place('FLOOR_2', 22, ['duct, size not printed', 'sanitary drain, size not printed'], ['M-102.00', 'P-203.00']),
  place('FLOOR_2', 8, ['beam 16 in deep', 'duct, size not printed', 'storm drain 4"'], ['M-102.00', 'P-203.00']),
  place('FLOOR_5', 14, ['duct 5"Ø', 'duct 5"Ø'], ['M-304.00'], { clear_height_in: 102 }),
  place('FLOOR_5', 14, ['duct 5"Ø', 'duct 5"Ø'], ['M-304.00'], { clear_height_in: 102 }),
];
const kinds = (kind, ks, what, why, levels) => ({ kind, kinds: ks, what, why, levels });
const gone = [
  kinds('pipe run', ['pipe run', 'sprinkler run', 'duct run'], 'Sideways pipes, sprinkler lines and ducts on the 1st floor and the cellar', 'no height was read', ['CELLAR', 'FLOOR_1']),
  kinds('duct run', ['duct run'], 'Some ducts on floors 3 to 10', 'these lines could not be told apart from others: 19 on M-103.00 and 15 on M-104.00', ['FLOOR_3', 'FLOOR_4']),
  kinds('electric run', ['electric run'], 'Electric lines and electric pipes that go up', 'no electrical drawing was read for these plans', []),
];
const track = P.normalizeModel({ status: 'ready', tracks: [{ track: 'filed', url: '/u', not_drawn: gone, ceiling: [...raw, { level: 'FLOOR_2', at: [1], drop_in: 5 }, { level: 'FLOOR_2', at: [1, 2], drop_in: 0 }, null] }] }).tracks[0];

// ── the list ──
ok(() => track.ceiling.length === 6 && track.ceiling[0].dropIn === 11 && track.ceiling[4].clearIn === 102, 'the places come through, one without a place or a drop does not');
ok(() => P.normalizeModel({ status: 'ready', tracks: [{ track: 'filed', url: '/u' }] }).tracks[0].ceiling.length === 0 && C.ceilingList(undefined).length === 0, 'an older answer has none');
ok(() => C.ceilingButton(12) === 'Ceiling: 12 places to coordinate' && C.ceilingButton(1) === 'Ceiling: 1 place to coordinate', 'the button says how many');
ok(() => { const l = C.ceilingList(track.ceiling); return l.map((f) => f.floor).join() === '2nd floor,5th floor,3rd floor' && l[0].rows.map((r) => r.place.dropIn).join() === '22,17,8'; }, 'by floor, the floor with the worst place first, and the worst place first on it');
const line = (i) => C.ceilingLine(track.ceiling[i]);
ok(() => line(2) === 'A duct (M-102) and a sanitary drain (P-203) cross. The ceiling comes down about 22 in. here. Their sizes were not read.', 'one plain line, with the drawings, and that no size was read');
ok(() => line(1) === 'A duct 8x6 (M-102) and a sanitary drain (P-203) cross. The ceiling comes down about 17 in. here. The size of the sanitary drain was not read.', 'each line keeps its own drawing when the duct is said first');
ok(() => line(0) === 'Two ducts (M-103) cross. The ceiling comes down about 11 in. here. The sizes of the ducts were not read.', 'two ducts of one drawing');
ok(() => line(3) === 'A duct (M-102) and a storm drain 4" (P-203) cross under a beam 16 in. deep. The ceiling comes down about 8 in. here. The size of the duct was not read.', 'a beam over them is said');
ok(() => /^Two ducts 5"Ø \(M-304\) cross\. The ceiling comes down about 14 in\. here\. That leaves about 8 ft 6 in\. of height\.$/.test(line(4)), 'what is left under it, where that is known');
ok(() => { const r = C.ceilingList(track.ceiling)[1].rows; return r[0].text !== r[1].text && /1 of 2/.test(r[0].text) && r[0].key !== r[1].key && r[0].said !== r[1].said; }, 'two places in the same words are told apart');
ok(() => track.ceiling.every((p) => !/printed|clash|undefined|null|\.\./i.test(C.ceilingLine(p)) && /about \d+ in\./.test(C.ceilingLine(p))), 'no line says what the drawings do not print, and every figure is "about"');
ok(() => C.ceilingLine({ dropIn: 9, because: ['duct', 'drain 3"', 'duct 6x6'], sheets: ['M-1.00', 'P-1.00'] }) === 'A duct, a duct 6x6 and a drain 3" cross. Drawings M-1 and P-1. The ceiling comes down about 9 in. here.' && /^Two lines cross\. The ceiling/.test(C.ceilingLine({ dropIn: 9 })), 'drawings that cannot be put to their lines are named after them; no words, no guess');
ok(() => C.CEILING_NOTE === 'If everything hangs as high as it can. Heights are assumed. For the engineer to coordinate.', 'the sentence over the list');
ok(() => C.ceilingList(track.ceiling)[0].rows[0].said.startsWith('The ceiling comes down about 22 in. here. A duct (M-102)'), 'on the picture what matters comes first');

// ── on the screen ──
const web = read('ModelViewer.web.jsx'); const scene = read('modelViewerScene.js');
ok(/ready && \(placeCount \|\| openFloors\.length\) \?/.test(web) && /ceiling=\{track\.ceiling\}/.test(read('../../app/projects/[id]/plan-tools.jsx')), 'the button is there only when there are places, or floors nobody worked out');
ok(() => { const s = V.viewReducer({ floor: 'A', split: true, above: true, kind: 'door' }, { type: 'place', level: 'B' }); return s.floor === 'B' && !s.split && !s.above && s.kind === null; }, 'a tap shows that floor from the side, with nothing else lit');
ok(/placed\.wide \/ Math\.max/.test(scene) && /to\.dim = pale/.test(scene) && /const letGo = \(\) => \{ unpick\(\); dropPlace\(\);/.test(scene), 'the picture goes near it, the rest is pale, and it is let go of with any other tap');

// ── what is not drawn ──
ok(() => track.notDrawn[0].kinds.length === 3 && track.notDrawn[1].levels.join() === 'FLOOR_3,FLOOR_4' && track.notDrawn[2].kinds.length === 1, 'which kinds a row is about comes through');
ok(() => { const s = C.notDrawnShort(track.notDrawn, null); return s.short === 'Some pipes, sprinkler lines and ducts are not drawn.' && s.more.length === 2 && s.always.length === 1; }, 'few words first, electric always in full');
ok(() => C.notDrawnShort(track.notDrawn, 'FLOOR_3').short === 'Some ducts are not drawn on this floor.' && C.notDrawnShort(track.notDrawn, 'FLOOR_9').short === 'Some pipes, sprinkler lines and ducts are not drawn on other floors.', 'on a floor, what is said of that floor');
ok(() => { const s = C.notDrawnShort([{ kind: 'wall', what: 'Walls', why: 'no layers' }], null); return s.short === '' && s.always.length === 1; }, 'walls that are not drawn are never folded away');
ok(W.notDrawnLines(track.notDrawn).join('|') === gone.map((n) => `${n.what} are not drawn: ${n.why}.`).join('|'), `a joined row stands as the server wrote it: ${W.notDrawnLines(track.notDrawn)[1]}`);
ok(G.notAll(['wall', 'door', 'window'], [gone[0]]) === 'Sideways pipes, sprinkler lines and ducts on the 1st floor and the cellar are not drawn.', 'and is never taken apart at a comma');
ok(/'electric run'/.test(read('modelViewerWalkWorld.js')) && !!N, 'nothing electric stands in the way of a walk');

// ── one place on several floors ──
const many = P.normalizeModel({ status: 'ready', tracks: [{ track: 'filed', url: '/u', ceiling: [
  place('FLOOR_5', 14, ['duct 5"Ø', 'duct 5"Ø'], ['M-304.00'], { levels: ['FLOOR_5', 'FLOOR_6', 'FLOOR_7'], ids: ['a@FLOOR_5', 'b@FLOOR_5', 'a@FLOOR_6', 'b@FLOOR_6'] }),
  place('FLOOR_5', 14, ['duct 5"Ø', 'duct 5"Ø'], ['M-304.00'], { at: [9, 9], levels: ['FLOOR_5', 'FLOOR_6', 'FLOOR_7'] }), place('FLOOR_5', 9, ['duct', 'duct'], ['M-304.00'])] }] }).tracks[0].ceiling;
ok(() => { const l = C.ceilingList(many); return l.length === 2 && l[0].floor === '5th, 6th and 7th floor' && l[0].rows.length === 2 && l[0].rows[0].levels.length === 3 && l[1].floor === '5th floor' && /1 of 2 like this on these floors/.test(l[0].rows[0].text); }, 'a place that is the same on three floors is said once, with the three');
ok(() => C.floorsName(['FLOOR_5', 'FLOOR_6', 'FLOOR_7', 'FLOOR_8']) === 'Floors 5 to 8' && C.floorsName(['FLOOR_2', 'FLOOR_5', 'FLOOR_6', 'FLOOR_7']) === '2nd, 5th, 6th and 7th floor' && C.floorsName(['CELLAR', 'FLOOR_1']) === 'Cellar and 1st floor' && C.floorsName(['FLOOR_3']) === '3rd floor', 'the floors by name');
ok(() => C.placeOnFloor(many[0], 'FLOOR_6').ids.join() === 'a@FLOOR_6,b@FLOOR_6' && C.placeOnFloor(many[1], 'FLOOR_6').level === 'FLOOR_6' && C.placeOnFloor(many[1], 'FLOOR_6').ids.length === 2, 'on each floor its own lines');
ok(/goToPlace\(placeRow, l\)/.test(web) && /Same place:/.test(web), 'and the other floors are offered where the place is shown');

// ── what this app does not know: the server's own words ──
const odd = P.normalizeModel({ status: 'ready', tracks: [{ track: 'filed', url: '/u', ceiling: [
  { level: 'FLOOR_2', at: [1, 2], drop_in: 12, because: ['duct 8x6 passes through beam B-1', 'beam 16 in deep'], sheets: ['M-1.00'], ids: ['a@FLOOR_2'], said: 'The duct passes through beam B-1, for a person to coordinate' },
  { level: 'FLOOR_2', levels: ['FLOOR_2'], at: null, kind: 'passes through', said: 'A drain passes through a header, for a person to coordinate.' },
  place('FLOOR_2', 22, ['duct 6x6', 'sanitary drain 1-1/2"'], ['M-102.00', 'P-203.00']), { level: 'FLOOR_2', at: [1, 2] }, { said: 'no floor' }],
  no_room_to_fall: [{ id: 'p1@FLOOR_4', kind: 'pipe run', system: 'sanitary', level: 'FLOOR_4', sheet: 'P-203.00', feet: 40, why: 'too long to fall 1/4 in per foot in this height' }, { id: 'p1@FLOOR_5', system: 'sanitary', level: 'FLOOR_5', sheet: 'P-203.00' }, null],
  drops: [{ level: 'FLOOR_2', in: 27, said: 'The lowest line is about 27 in under the slab.' }, { level: 'FLOOR_3' }] }] }).tracks[0];
ok(() => { const r = C.ceilingList(odd.ceiling)[0].rows; return r.length === 3 && /^A duct 6x6 \(M-102\) and a sanitary drain 1-1\/2" \(P-203\) cross/.test(r[0].text) && r[1].text === 'The duct passes through beam B-1, for a person to coordinate.' && r[1].said === r[1].text && r[2].text === 'A drain passes through a header, for a person to coordinate.' && r[2].place.dropIn === null; }, 'a new kind of place stands in the server\'s own sentence, with or without a figure or a spot');
const through = (level) => ({ level, at: [12, -34], ids: [`p/0@${level}`, `p/5@${level}`], said: 'A cold water pipe is drawn through a sanitary drain here: no way round was found, and a person has to coordinate them.' });
ok(() => { const t = P.normalizeModel({ status: 'ready', tracks: [{ track: 'filed', url: '/u', ceiling: [place('FLOOR_2', 22, ['duct 6x6', 'duct 6x6'], ['M-1.00'])], passes_through: [through('FLOOR_2'), through('FLOOR_5'), through('FLOOR_6'), { level: 'FLOOR_2' }, null] }] }).tracks[0];
  const l = C.ceilingList(t.ceiling); const all = l.flatMap((f) => f.rows); return all.length === 2 && all[1].text === through('x').said && all[1].said === all[1].text && all[1].levels.length === 3 && all[1].place.at[0] === 12 && C.placeOnFloor(all[1].place, 'FLOOR_5').ids.join() === 'p/0@FLOOR_5,p/5@FLOOR_5'; }, 'a line that still passes through another is a place to coordinate, in the server\'s words, said once for the floors of one plan');
const trackOf = (more) => P.normalizeModel({ status: 'ready', tracks: [{ track: 'filed', url: '/u', ...more }] }).tracks[0];
const SAID = 'Where the lines cross was not worked out on this floor: too many of them.';
for (const [how, more] of [['a list of its own', { crossings_not_worked_out: [{ level: 'FLOOR_3', said: SAID }, { level: 'FLOOR_4', said: SAID }] }], ['the ceiling list', { ceiling: [{ level: 'FLOOR_3', said: SAID }, { level: 'FLOOR_4', at: null, ids: [], said: SAID }] }], ['the list of crossings', { passes_through: [{ level: 'FLOOR_3', levels: ['FLOOR_3', 'FLOOR_4'], said: SAID }] }]]) {
  ok(() => { const t = trackOf(more); return t.ceiling.length === 0 && t.notLooked.map((f) => f.level).join() === 'FLOOR_3,FLOOR_4' && t.notLooked[0].said === SAID && C.notLookedLines(t.notLooked).join() === `3rd and 4th floor: ${SAID}`; }, `a floor nobody worked out comes in ${how}: it is no place, and it is said in the server's words`);
}
ok(() => { const t = trackOf({ not_crossed: [{ level: 'FLOOR_1', said: 'Crossings with the lines of M-9 were not worked out on the 1st floor: the place of that sheet is not confirmed.' }, { level: 'FLOOR_5', said: 'Crossings were not worked out on the 5th floor: too many lines.' }], alone: [{ level: 'FLOOR_7', label: '7th floor', sheet: 'M-9', why: 'Nothing proves where this plan lies over the others. It stands beside the building.' }, { level: 'FLOOR_8' }] });
  return C.notLookedLines(t.notLooked).join('|') === t.notLooked.map((f) => f.said).join('|') && t.notLooked.length === 2 && t.alone.length === 1 && /^Nothing proves/.test(t.alone[0].why); }, 'the server\'s whole sentences stand as they are, with no floor named twice');
ok(/rectOf\(slot\)/.test(read('modelViewerScene.js')) && !/makeBoard\(slot, rect,|growBoard\(i, rect\)/.test(read('modelViewerScene.js')) && /floorBox\[i\]\.isEmpty\(\) \|\| besideIt\[i\]\) continue; u\.union/.test(read('modelViewerScene.js')) && /alone=\{track\.alone\}/.test(read('../../app/projects/[id]/plan-tools.jsx')), 'a floor that stands beside the building has a board of its own size and leaves the shape of the others alone, and the screen says why');
ok(() => trackOf({ uncrossed_floors: ['FLOOR_3'] }).notLooked[0].said.length > 20 && trackOf({}).notLooked.length === 0, 'a floor that is only named gets a sentence; no such floor, nothing said');
ok(() => C.ceilingButton(0, 1) === 'Ceiling: 1 floor not worked out' && C.ceilingButton(17, 2) === 'Ceiling: 17 places to coordinate, 2 floors not worked out' && C.ceilingButton(1) === 'Ceiling: 1 place to coordinate', 'and "0 places" is never said of it');
ok(() => { const v = require('fs').readFileSync(require('path').join(__dirname, 'ModelViewer.web.jsx'), 'utf8'); return /ready && \(placeCount \|\| openFloors\.length\)/.test(v) && /openHere && !ceilOpen/.test(v); }, 'the list is there for such a floor even with no place in it, and the floor itself says so when it is on show');
ok(() => { const l = C.ceilingList([], odd.noFall); return l.length === 1 && l[0].floor === '4th and 5th floor' && l[0].rows[0].text === 'A sanitary drain (P-203) is too long to keep its fall under this slab.' && l[0].rows[0].place.ids.length === 2; }, 'a drain with no room for its fall is in the list, said once');
ok(() => C.ceilingLine({ dropIn: 5, because: ['duct 24" x 12"', 'storm drain 10"'], sheets: [], said: 'x' }).startsWith('A duct 24" x 12" and a storm drain 10" cross') && C.ceilingLine({ dropIn: 5, because: ['duct exhaust thing', 'drain'], said: 'Own words' }) === 'Own words.', 'only words this list knows are put into its sentence');
ok(() => odd.drops.length === 1 && /lowest\.said/.test(web) && /drops=\{track\.drops\}/.test(read('../../app/projects/[id]/plan-tools.jsx')) && /noFall=\{track\.noFall\}/.test(read('../../app/projects/[id]/plan-tools.jsx')), 'how low the lowest line of a floor hangs, in the server\'s words');

// ── lines that are drawn, at a place nobody confirmed; and a slab with a part missing ──
const more = P.normalizeModel({ status: 'ready', tracks: [{ track: 'filed', url: '/u', not_drawn: [
  kinds('sprinkler run', ['sprinkler run'], 'Sprinkler lines at a confirmed place on the 2nd floor', 'SD-004.00 may be drawn over an earlier plan, and its place is not confirmed. The lines are shown where this sheet draws them', ['FLOOR_2']),
  { kind: 'floor slab', what: 'A part of the floor slab on the 1st floor', why: 'the walls close round a part only', levels: ['FLOOR_1'] },
  { kind: 'electric riser', what: 'The part of electric riser E-1 that comes up through the slab on the 2nd floor', why: 'the height of the floor under it was not read', levels: [] }] }] }).tracks[0].notDrawn;
ok(() => { const s = C.notDrawnShort(more, 'FLOOR_2'); return !/Some sprinkler/.test(s.short) && W.notDrawnLines(s.always)[0] === 'Sprinkler lines on the 2nd floor are drawn, but their place is not confirmed: SD-004 may be drawn over an earlier plan.'; }, 'lines that are drawn are never said to be missing');
ok(() => { const f = (l) => C.notDrawnShort(more, l); return f('FLOOR_1').always.some((n) => n.kind === 'floor slab') && f(null).always.length === 3 && !f('FLOOR_3').always.some((n) => n.kind === 'floor slab') && f('FLOOR_3').more.length === 2 && f('FLOOR_3').short === 'Some parts of a floor slab are not drawn on other floors.'; }, 'a slab with a part missing is said in full on its floor, and behind More on the others');
ok(() => W.notDrawnLines([more[2]])[0] === 'The part of electric riser E-1 that comes up through the slab on the 2nd floor is not drawn: the height of the floor under it was not read.', 'a placed riser that could not be drawn, in the server\'s words');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
