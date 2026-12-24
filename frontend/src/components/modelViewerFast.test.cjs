// Run: node src/components/modelViewerFast.test.cjs
// The parts of the 3D building that make it quick and readable, run for real: one shape a floor, which part a finger is on, where
// the names go, what is fetched before the tap, and which drawing is said to lie under a floor.
const { loadEsm } = require('../utils/esmHarness.cjs');
const M = loadEsm('src/components/modelViewerMerge.js');
const T = loadEsm('src/components/modelViewerLabels.js');
const P = loadEsm('src/components/modelViewerPlans.js');
const L = loadEsm('src/components/modelViewerLook.js');
const G = loadEsm('src/components/modelViewerGuide.js');
const TT = loadEsm('src/components/modelViewerTour.js');

let pass = 0, fail = 0;
function ok(cond, label) { if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); } }
const near = (a, b, e = 1e-3) => Math.abs(a - b) <= e;

// a box part, as the model file writes one
function boxPart(x0, y0, z0, x1, y1, z1, more = {}) {
  const pos = []; const nrm = []; const idx = [];
  const quad = (a, b, c, d, n) => { const k = pos.length / 3; for (const p of [a, b, c, d]) { pos.push(...p); nrm.push(...n); } idx.push(k, k + 1, k + 2, k, k + 2, k + 3); };
  quad([x1, y0, z0], [x1, y0, z1], [x1, y1, z1], [x1, y1, z0], [1, 0, 0]);
  quad([x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0], [-1, 0, 0]);
  quad([x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1], [0, 1, 0]);
  quad([x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1], [0, 0, 1]);
  quad([x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0], [0, 0, -1]);
  return { pos: new Float32Array(pos), nrm: new Float32Array(nrm), idx: new Uint16Array(idx), paint: 0, high: false, box: { min: { x: x0, y: y0, z: z0 }, max: { x: x1, y: y1, z: z1 } }, ...more };
}
const parts = [boxPart(0, 0, 0, 1, 10, 20, { paint: 2, id: 'a' }), boxPart(5, 0, 0, 6, 10, 20, { paint: 7, id: 'b' }), boxPart(1, 7, 4, 5, 10, 5, { paint: 2, high: true, id: 'over the door' })];

// ── the paints: what a part looks like, by day and by night ──────────────────
const lum = (h) => { const [r, g, b] = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
const contrast = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
const S = loadEsm('src/components/modelViewerStudio.js').STUDIO;
for (const [theme, dark] of [['light', false], ['dark', true]]) {
  const board = S[theme].board;
  ok(['wall', 'column', 'door'].every((k) => contrast(L.paintOf(k, k, null, { dark }).top, board) >= (k === 'door' ? 1.9 : 3)), `${theme}: the cut top of a wall, a column and a door stand out from the board`);
  ok(contrast(L.paintOf('other', 'post', '#123456', { dark }).top, board) >= 4.5 && contrast(L.paintOf('other', 'shear wall', '#123456', { dark }).top, board) >= 3, `${theme}: so do a post and a strong wall`);
  ok(contrast(S[theme].tagInk, S[theme].tag) >= 7 && contrast(S[theme].tagLine, S[theme].tag) >= 4, `${theme}: words and lines on the picture are easy to read`);
}
ok(L.paintOf('other', 'shear wall', '#ff0000').top !== L.paintOf('wall', 'wall', null).top, 'a strong wall is not drawn as a room wall');
const beam = L.paintOf('other', 'beam', '#3344aa', { flat: true });
ok(beam.striped && beam.opacity >= 0.4 && beam.opacity < 1 && !L.paintOf('other', 'post', '#3344aa', {}).striped, 'a beam that is only an outline is a striped tint that can be seen, never a solid thing; a post is solid');
ok(L.paintOf('other', 'beam', '#3344aa', { flat: true, full: true }).side === '#3344aa' && L.paintOf('other', 'post', '#3344aa', { full: true }).side === '#3344aa', 'asked for, the structure wears the drawings\' own colours');
ok(L.paintOf('column', 'column', null, { alone: true }).top === L.paintOf('other', 'post', null).top && L.paintOf('column', 'column', null).top !== L.paintOf('column', 'column', null, { alone: true }).top, 'with no walls in the model the columns are drawn strong: they are what there is to see');
ok(L.paintOf('other', 'something new', null).side && L.paintOf('other', 'something new', null, { flat: true }).opacity > 0.2, 'a kind nobody has heard of still gets a colour');
ok(L.shade('#808080', 0.5) === '#404040' && L.shade('#ffffff', 2) === '#ffffff', 'a shade of a colour');

// ── the short words ──────────────────────────────────────────────────────────
const sw = new Map([['wall', { side: '#1', top: '#2' }], ['post', { side: '#3', top: '#4' }], ['structural post', { side: '#5', top: '#6' }], ['window', { side: '#7', top: '#7' }]]);
const cnt = new Map([['wall', 14], ['lighter wall', 3], ['post', 2], ['structural post', 4], ['door', 5], ['area label', 9]]);
ok(G.keyRows(cnt, sw).rows.map((q) => q.text).join('|') === 'Walls|Posts' && G.keyRows(cnt, sw).more === 0, 'the key names what is there, posts once, with no figures, and has no row for what has no colour');
{
  const many = ['wall', 'door', 'window', 'column', 'post', 'stair', 'shear wall', 'bearing wall', 'beam', 'hold-down zone', 'gizmo'];
  const all = new Map(many.map((k) => [k, { side: '#1', top: '#2' }]));
  const got = G.keyRows(many, all, 6);
  ok(got.rows.length === 6 && got.more === 5 && G.keyRows(many.slice(0, 7), all, 6).rows.length === 7 && G.keyRows(many.slice(0, 7), all, 6).more === 0, 'kinds that do not fit are counted out loud, never dropped');
  ok(G.keyRows(['wall', 'hold-down zone'], all, 6).rows.map((q) => q.text).join() === 'Walls' && G.keyRows(['wall', 'hold-down zone'], all, 6).more === 1, 'anchor spots lie under the posts: they are in the list below, not in the picture\'s key');
  ok(G.keyRows([], all).rows.length === 0, 'nothing there, no key');
}
{
  // Two stairs side by side: the first one's name, hung in its first place, would cover the second one's spot, and that one had no name.
  const two = [{ id: 'a', ax: 200, ay: 200, w: 122, h: 26, rank: 5 }, { id: 'b', ax: 152, ay: 172, w: 60, h: 26, rank: 5 }];
  const room = { w: 780, h: 570 };
  ok(T.placeTags(two, room).size === 1 && T.bestTags(two, room, true).size === 2, 'at rest every stair and home that can have a name has one, whichever is put down first');
  ok(T.bestTags(two, room, false).size === 1, 'while the picture moves nothing is tried twice');
}
{
  // The library's file hangs. "Try again" must ask under a new address: the browser gives a second request for the same one the same dead line.
  const mk = (src) => ({ src, dataset: {}, told: [], dispatchEvent(e) { this.told.push(e.type); }, remove() { this.gone = true; } });
  const page = [mk('/entry.js')];
  global.document = { head: { querySelectorAll: () => page.slice(), appendChild: (s) => page.push(s) }, createElement: () => mk('') };
  const W = loadEsm('src/components/modelViewerWarm.web.js', { stubs: { '../utils/api': { planToolsAPI: {} }, './modelViewerThree': { THREE: {} }, './modelViewerStage': { makeStage: () => null } } });
  W.loadThree();
  const hung = mk('/lib.js?x=1'); page.push(hung);
  W.loadThreeAgain();
  const next = page[2];
  ok(page.length === 3 && /^\/lib\.js\?again=\d+$/.test(next.src) && !hung.told.length && !page[0].told.length, 'Try again asks for the hung library under an address of its own, and leaves the page\'s other scripts alone');
  next.onload();
  ok(hung.told.join() === 'load' && next.gone, 'when that one is in, the page\'s loader is told its file has come');
  delete global.document;
}
ok(G.shortGaps(['wall', 'door'], []) === 'No windows are drawn here. Some doors may be missing.' && G.shortGaps(['wall'], []) === 'No doors or windows are drawn here.' && G.shortGaps(['wall', 'door', 'window'], []) === 'Some doors and windows may be missing or wrong.', 'under every floor with walls: what is not drawn, and that what is drawn may not be all');
ok(G.shortGaps(['column', 'stair'], []) === 'No room walls, doors or windows are drawn here.' && G.shortGaps(['column', 'shear wall'], [], 'at all') === 'No room walls, doors or windows are drawn.', 'a floor with no room walls names them, and the doors and windows that went with them');
ok(G.shortGaps(['wall', 'door'], [{ what: 'Windows', why: 'x' }]) === 'No windows are drawn here. Some doors may be missing.' && !/indow/.test(G.gapsLine(['wall', 'door'], [{ what: 'Windows', why: 'x' }])), 'the short line always says what is not there; the reason the server gave is not said twice in the long one');
ok(/room walls, doors or windows/.test(G.gapsLine(['column', 'shear wall'], [])) && G.gapsLine(['column'], [{ what: 'Room walls', why: 'x' }, { what: 'Doors and windows', why: 'x' }]) === '', 'with no word from the server the long line names them as well');
ok(G.notAll(['column', 'shear wall'], []) === 'Room walls, doors and windows are not drawn.' && G.notAll(['wall', 'door'], []) === 'Windows are not drawn.' && G.notAll(['wall', 'door', 'window'], []) === '', 'what the closing words of the tour must own up to');
ok(G.noWallsTag(['shear wall', 'column']) === 'Room walls not drawn' && G.noWallsTag(['column']) === 'Walls not drawn', 'the tag on the picture never says "no walls" over a picture with red walls in it');
ok(G.shortGaps(['area label'], [], 'here', { plan: true }) === 'Only the floor plan is shown here. No parts of this floor could be read.', 'a floor with nothing but names says why it is flat');
ok(/does not mean the building has none/.test(G.gapsLine(['wall'], [])) && /Count them on the drawings, not here/.test(G.gapsLine(['wall', 'door', 'window'], [])) && /plain wall or a gap/.test(G.gapsLine(['wall', 'door'], [])), 'in full: why, where to count, and what stands in a missing one\'s place');
ok(G.arriveLine([1, 2]) === 'Stairs 1 and 2 come up to this floor. No stair is drawn going on from here.' && /^Stair 3 comes/.test(G.arriveLine([3])) && G.arriveLine([]) === '', 'a floor the stairs only come up to says so');
{
  const K = new Map([['A', ['wall', 'plumbing stack']], ['B', ['wall']], ['C', ['wall', 'plumbing stack']], ['D', ['wall']]]);
  ok(/^No pipes are drawn on the B/i.test(G.skippedLine(K, ['A', 'B', 'C', 'D'], 'B')) && G.skippedLine(K, ['A', 'B', 'C', 'D'], 'D') === '' && G.skippedLine(K, ['A', 'B', 'C', 'D'], 'A') === '', 'pipes below and above but not here: said; at the top or the bottom of the building nothing is claimed');
}
ok(G.cutLine(['column', 'stair']) === 'Columns are cut low so you can see inside.' && G.cutLine(['wall', 'shear wall', 'post']) === 'Walls and posts are cut low so you can see inside.' && G.cutLine(['stair', 'door']) === '', 'only what is there is said to be cut low');
ok(/glass shows where a window is, not how tall/.test(G.heightLine(true, true)) && G.heightLine(false, true) === '', 'heights that no drawing confirms are said to be so');
ok(G.flatLine(['beam']) === 'Beams are shown as stripes on the floor, because the drawings do not say how high.' && /^Beams, headers and floor framing are/.test(G.flatLine(['joist bay', 'header', 'beam'])) && G.flatLine([]) === '' && G.flatLine(['hold-down zone']) === '', 'what is only an outline on the floor is said to be so');
ok(G.shortFloor('FLOOR_1') === '1st' && G.shortFloor('ROOF') === 'Roof' && G.shortFloor('FLOOR_12') === '12th', 'a floor on a small button');
const C = new Map([['FLOOR_1', new Map([['column', 37], ['shear wall', 10], ['stair', 2]])]]);
const steps = TT.buildTour(['FLOOR_1', 'FLOOR_2', 'FLOOR_3'], C, [{ no: 1, level: 'FLOOR_1', to: 'FLOOR_2', outline: true, readText: 'outline and 13 treads read on A-101; same stair on A-102' }]);
const about = { kinds: new Map([...C].map(([l, m]) => [l, [...m.keys()]])), arrive: new Map([['FLOOR_3', [1]]]), notDrawn: [], all: ['column', 'shear wall', 'stair'] };
const said = steps.map((q, i) => G.guideLine(q, i, about));
ok(said[0].title === '1st floor' && said[0].say === 'We start here. You can see columns, stairs and shear walls.', `the guide starts with one sentence of what is there ("${said[0].say}")`);
const up = said[steps.findIndex((q) => q.type === 'glide')];
ok(up.title === 'Stair 1' && up.say === 'This stair goes up to the 2nd floor.' && up.more === 'Read from drawings A-101 and A-102.', 'a stair: where it goes, and the drawings as small print');
ok(said[steps.findIndex((q) => q.type === 'floor' && q.level === 'FLOOR_2')].say === 'Nothing on this floor could be read yet.' && said[steps.findIndex((q) => q.type === 'lift')].say === 'Next, the 3rd floor.', 'an empty floor says so; a floor with no stair up is just next');
ok(said[said.length - 1].say === "That's the whole building: 3 floors." && said.every((q) => q.title && q.say && !/undefined|null/.test(q.say + q.more)), 'the closing words are the tour\'s own');

// ── the names beside a stack ─────────────────────────────────────────────────
{
  let bad = '';
  for (let n = 1; n <= 60; n++) for (const room of [260, 420, 700]) for (const gap of [32, 36]) {
    const fl = Array.from({ length: n }, (_, i) => `FLOOR_${i + 1}`);
    const ys = fl.map((_, i) => 40 + room - (i * room) / Math.max(n - 1, 1));
    const got = T.namedFloors(ys, fl, { gap, top: 18, bottom: room + 62 });
    if (!got.includes(n - 1)) bad = bad || `${n} floors: the top one has no name`;
    if (n > 1 && !got.includes(0)) bad = bad || `${n} floors: the bottom one has no name`;
    for (let k = 1; k < got.length; k++) if (Math.abs(ys[got[k]] - ys[got[k - 1]]) < gap) bad = bad || `${n} floors: two names over each other`;
    if ((n - 1) * gap <= room && got.length !== n) bad = bad || `${n} floors fit and are not all named`;
  }
  ok(!bad, `1 to 60 floors in three sizes: names never meet, top and bottom are always named (${bad || 'none'})`);
  const fl = Array.from({ length: 30 }, (_, i) => `FLOOR_${i + 1}`); const ys = fl.map((_, i) => 600 - i * 18);
  ok(T.namedFloors(ys, fl, { gap: 36 }).slice(1, -1).every((i) => (i + 1) % 2 === 0 || (i + 1) % 5 === 0) && T.namedFloors(ys, fl, { gap: 60 }).slice(1, -1).every((i) => (i + 1) % 5 === 0), 'with no room for all, every 2nd or every 5th floor is named');
  // Seven floors, one pair a little too close: every one of them keeps its name, each nearest to its own floor.
  for (const [what, got7, gap] of [['a laptop', [479, 443, 407, 371, 330, 289, 244], 36], ['a laptop, closer', [470, 440, 411, 383, 356, 330, 305], 29], ['a small phone', [390, 366, 339, 311, 281, 250, 217], 27]]) {
    const f7 = got7.map((_, i) => `FLOOR_${i + 1}`);
    const r = T.floorNames(got7, f7, { gap, top: 18, bottom: 600 });
    const at = [...r.at]; const near7 = at.every(([i, y]) => got7.every((o, k) => k === i || Math.abs(y - o) > Math.abs(y - got7[i])));
    ok(r.at.size === 7 && r.left === 0 && near7 && at.every(([, y], k) => !k || at[k - 1][1] - y >= gap - 0.01), `seven floors on ${what}: all named (${at.map(([, y]) => Math.round(y)).join()})`);
  }
  const f8 = Array.from({ length: 8 }, (_, i) => `FLOOR_${i + 1}`);
  const tight = T.floorNames(f8.map((_, i) => 200 - i * 14), f8, { gap: 27, top: 0, bottom: 300 });
  ok(tight.left === 0 && tight.at.size === 8 && tight.lead && [...tight.at].every(([, y], k, a) => !k || a[k - 1][1] - y >= 26.99), 'where they cannot stand level with their floors every one is named still, with a line to it');
  const over8 = T.floorNames(f8.map((_, i) => 150 - i * 14), f8, { gap: 27, top: 0, bottom: 160 });
  ok(over8.left === 8 - over8.at.size && over8.left > 0 && !over8.lead && [...over8.at].every(([, y], k, a) => !k || a[k - 1][1] - y >= 27) && [...over8.at.keys()].every((i, k, a) => !k || i - a[k - 1] <= 3), 'where they cannot all fit no wide gap is left, and how many are left out is known');
  ok(T.floorNames(ys, fl, { gap: 36, top: 0, bottom: 700 }).at.size < 30 && T.floorNames(ys, fl, { gap: 36, top: 0, bottom: 700 }).left > 0, 'a tower names every few floors and says so');
  ok(T.namedFloors([600, 300, -20], ['FLOOR_1', 'FLOOR_2', 'FLOOR_3'], { gap: 36, top: 18, bottom: 700 }).join() === '0,1', 'a floor outside the picture is not named inside it');
}

// ── one shape a floor ───────────────────────────────────────────────────────
const m = M.mergeParts(parts);
ok(m.position.length === 60 * 3 && m.index.length === 90, 'three parts of 20 dots and 10 triangles become one shape with all of them');
ok(m.starts.join() === '0,10,20', 'where each part begins is kept, so a part\'s own triangles can be found again');
ok(m.paint[0] === 2 && m.paint[20 * 4] === 7 && m.paint[40 * 4 + 1] === 1 && m.paint[1] === 0, 'every dot carries its paint, and whether it is above the cut');
ok(m.normal[0] === 127 && m.normal[1] === 0, 'which way a face looks is kept in one byte a direction');
ok([...m.index].every((i, k) => { const q = Math.floor(k / 30); return i >= q * 20 && i < (q + 1) * 20; }), 'no triangle reaches into another part');
const many = M.mergeParts(Array.from({ length: 3400 }, () => parts[0]));
ok(many.index instanceof Uint32Array && Math.max(...many.index.slice(-30)) === 3400 * 20 - 1, 'a floor with more dots than two bytes can count is still right');

// ── which part a finger is on ───────────────────────────────────────────────
const hit = parts.map((p, i) => ({ ...p, mesh: m, from: m.starts[i], to: (m.starts[i + 1] ?? m.index.length / 3) }));
const at = (o, d, cut) => { const r = M.pickPart(o, d, hit, cut); return r ? r.part.id : null; };
const down = { x: 0, y: -1, z: 0 };
ok(at({ x: 0.5, y: 50, z: 10 }, down) === 'a' && at({ x: 5.5, y: 50, z: 10 }, down) === 'b', 'looking straight down on a wall finds that wall');
ok(at({ x: 3, y: 50, z: 10 }, down) === null, 'the open floor between them is nothing');
ok(at({ x: 3, y: 50, z: 4.5 }, down) === 'over the door' && at({ x: 3, y: 50, z: 4.5 }, down, 4.5) === null, 'the piece over a door is there at full height and gone when the walls are cut low');
const side = { x: 1, y: 0, z: 0 };
ok(at({ x: -9, y: 8, z: 10 }, side) === 'a' && at({ x: -9, y: 8, z: 10 }, side, 4.5) === null, 'what is cut away cannot be tapped');
ok(at({ x: -9, y: 2, z: 10 }, side, 4.5) === 'a', 'of two walls in a row the nearer one is found');
ok(near(M.pickPart({ x: 0.5, y: 50, z: 10 }, down, hit, 4.5).t, 45.5), 'and it is found at the height it is cut to');

// ── where the names go ──────────────────────────────────────────────────────
let seed = 7; const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
const over = (a, b) => a.l < b.r && b.l < a.r && a.t < b.b && b.t < a.b;
let bad = ''; let shown = 0;
for (let round = 0; round < 400; round++) {
  const W = 300 + rnd() * 900; const H = 260 + rnd() * 500;
  const blocks = [{ l: 0, t: 0, r: 130, b: 44 }];
  const items = Array.from({ length: 2 + Math.floor(rnd() * 26) }, (_, i) => ({ id: i, ax: rnd() * W, ay: rnd() * H, w: 34 + rnd() * 90, h: 26, rank: i }));
  const got = T.placeTags(items, { w: W, h: H, blocks });
  const kept = items.filter((q) => got.has(q.id)).map((q) => { const g = got.get(q.id); return { q, l: g.x, t: g.y, r: g.x + q.w, b: g.y + q.h }; });
  shown += kept.length;
  for (const a of kept) {
    if (a.l < 0 || a.t < 0 || a.r > W || a.b > H) bad = bad || 'a tag runs off the picture';
    if (over(a, blocks[0])) bad = bad || "a tag sits under the floor's name";
    for (const b of kept) {
      if (a !== b && over(a, b)) bad = bad || 'two tags overlap';
      if (a.l < b.q.ax + 4 && a.r > b.q.ax - 4 && a.t < b.q.ay + 4 && a.b > b.q.ay - 4) bad = bad || 'a tag covers a dot';
    }
  }
}
ok(!bad && shown > 2500, `400 pictures of up to 27 names each: no tag on a tag, on a dot, on the floor's name, or off the picture (${bad || `${shown} shown`})`);
const pair = [{ id: 'low', ax: 104, ay: 100, w: 60, h: 26, rank: 9 }, { id: 'top', ax: 100, ay: 100, w: 60, h: 26, rank: 1 }];
ok(T.placeTags(pair, { w: 400, h: 300 }).has('top') && !T.placeTags(pair, { w: 400, h: 300 }).has('low'), 'of two places in one spot the one that matters more keeps its name');
{
  // turned a hair at a time, a tag must not hop from side to side
  let was = new Map(); let hops = 0;
  for (let i = 0; i < 200; i++) {
    const items = [0, 1, 2, 3, 4].map((k) => ({ id: k, ax: 200 + Math.cos(i / 120 + k * 1.25) * 130, ay: 150 + Math.sin(i / 120 + k * 1.25) * 70, w: 70, h: 26, rank: k }));
    const got = T.placeTags(items, { w: 400, h: 300, was });
    const now = new Map([...got].map(([k, g]) => [k, g.place]));
    for (const [k, v] of now) if (was.has(k) && was.get(k) !== v) hops++;
    was = now;
  }
  ok(hops <= 6, `turned slowly a tag stays on its side (${hops} changes in 200 small turns of five tags)`);
}
ok(T.stairsTag([2, 1]) === 'Stairs 1 and 2' && T.stairsTag([1]) === 'Stair 1' && T.stairsTag([3, 1, 2]) === 'Stairs 1, 2 and 3', 'the tag of a shaft names every stair in it');
const st = (no, x, z) => ({ no, box: { min: { x, y: 0, z }, max: { x: x + 8, y: 10, z: z + 18 } } });
const places = T.stairPlaces([st(1, 0, 0), st(2, 3, 2), st(3, 60, 0)]);
ok(places.length === 2 && places[0].nos.join() === '1,2' && places[1].nos.join() === '3', 'two stairs in one shaft are one place, a stair across the building is another');

// A name keeps its side while the picture moves; at rest a home is never left out only because a name stayed where it was.
{
  const box = { w: 200, h: 120 };
  const two = [{ id: 's', ax: 100, ay: 60, w: 90, h: 26, rank: 5 }, { id: '1A', ax: 100, ay: 84, w: 40, h: 26, rank: 10 }];
  const below = [...Array(12).keys()].find((n) => { const g = T.placeTags([two[0]], { ...box, was: new Map([['s', n]]) }).get('s'); return g && g.place === n && g.y > 60 && !T.placeTags(two, { ...box, was: new Map([['s', n]]) }).has('1A'); });
  const was = new Map([['s', below]]);
  ok(below != null && !T.bestTags(two, { ...box, was }, false).has('1A') && T.bestTags(two, { ...box, was }, true).has('1A'), 'at rest the names are placed anew when that names one more home');
  const fine = T.placeTags(two, box); const keep = new Map([...fine].map(([k, v]) => [k, v.place]));
  ok([...T.bestTags(two, { ...box, was: keep }, true)].every(([k, v]) => v.place === fine.get(k).place), 'nothing left out, nothing moves');
}

// ── which drawing lies under the floor ──────────────────────────────────────
const box_ft = { x0: 0, z0: -9, x1: 9, z1: 0 };
const rows = [{ level: 'ROOF', url: 'r', sheet: 'A-9', box_ft }, { level: 'FLOOR_2', url: 'b', sheet: 'A-2', box_ft }, { level: 'FLOOR_1', url: 'a', sheet: 'A-1', box_ft }];
ok(P.openingPlan(rows) === 'a' && P.openingPlan([]) === null && P.openingPlan(null) === null, 'the drawing fetched before the tap is the one the building opens on');
const pl = P.planOrder(rows);
ok(P.planTag(pl, 'FLOOR_1') === 'Drawing A-1' && P.planTag(pl, 'FLOOR_3') === 'No floor plan shown' && P.planTag([], 'FLOOR_1') === '', 'the tag on the picture names the drawing, or says none is shown');
ok(P.planTag(pl, 'FLOOR_1', [], ['a']) === 'No floor plan shown' && /could not line its drawing up/.test(P.planLine(pl, 'FLOOR_1', [], ['a'])), 'a drawing the server looked at and refused is said to be not lined up, not "did not download"');
ok(!/[Oo]pen the building again/.test(P.planLine(pl, 'FLOOR_1', ['a'])) && /trying again/.test(P.planLine(pl, 'FLOOR_1', ['a'])), 'and that it is asked for again, with nothing for the person to do');
ok(/did not download/.test(P.planLine(pl, 'FLOOR_1', ['a'])) && /did not download/.test(P.planTag(pl, 'FLOOR_1', ['a'])), 'one that did not come says so');

// ── fetched before the tap ──────────────────────────────────────────────────
(async () => {
  const asked = []; const told = [];
  const stageOf = (name) => { told.push(`make ${name}`); return { name, gone: false, lost() { return this.gone; }, drop() { told.push(`drop ${name}`); } }; };
  const api = { planToolsAPI: { modelFile: (u, tell) => { asked.push(u); tell({ loaded: 5, total: 10 }); return Promise.resolve(`file ${u}`); }, floorPicture: (u) => { asked.push(u); return Promise.resolve(`pic ${u}`); } } };
  const W = loadEsm('src/components/modelViewerWarm.web.js', { stubs: { '../utils/api': api, './modelViewerThree': { THREE: {} }, './modelViewerStage': { makeStage: () => stageOf('own') } } });
  ok(W.mayFetchAhead(null) && W.mayFetchAhead({ effectiveType: '4g' }) && !W.mayFetchAhead({ saveData: true }) && !W.mayFetchAhead({ effectiveType: '2g' }) && !W.mayFetchAhead({ effectiveType: 'slow-2g' }), 'nothing is fetched ahead on a phone told to save data or on a very slow line');
  await W.warmBuilding({ url: 'm', plans: rows });
  await W.warmBuilding({ url: 'm', plans: rows });
  ok(asked.join() === 'm,a', `the model and the opening floor's drawing come down once each (${asked.join()})`);
  const seen = [];
  const early = W.takeEarly('m', (e) => seen.push(e.loaded));
  ok(await early === 'file m' && seen.join() === '5' && W.takeEarly('m') === null, 'the tap takes what came early, with its progress so far, and only once');
  ok(await W.takeEarly('a') === 'pic a' && W.takeEarly('never asked') === null, 'the drawing too; what was not fetched is not there');
  // The drawing surface: made ready once, given to one opening, and never left lying about.
  const make = (n) => W.setStage({}, () => stageOf(n));
  make('a'); make('b');
  const st1 = W.takeStage();
  ok(told.join() === 'make a' && st1.name === 'a' && W.takeStage() === null, 'the drawing surface is made ready once, and the tap takes it once');
  make('late');
  ok(told.length === 1 && W.takeStage() === null, 'the building is open already: no second surface is made');
  await W.warmBuilding({ url: 'm2', plans: [] }); make('c');
  W.dropStage(); W.dropStage();
  ok(told.join() === 'make a,make c,drop c' && W.takeStage() === null, 'the page is left without opening it: the surface goes back, once');
  await W.warmBuilding({ url: 'm3', plans: [] }); told.length = 0;
  W.setStage({}, () => { throw new Error('no 3D here'); });
  ok(W.takeStage() === null, 'a browser with no 3D: nothing is held, and nothing breaks before anybody asked for it');
  await W.warmBuilding({ url: 'm4', plans: [] });
  const bad = stageOf('d'); W.setStage({}, () => bad); bad.gone = true;
  ok(W.takeStage() === null && told.join() === 'make d,drop d', 'a surface the phone took back while waiting is not used');
  asked.length = 0;
  ok(W.takeEarly('quick') === null && (await W.warmBuilding({ url: 'quick', plans: rows })) === null && !asked.length, 'a tap quicker than the quiet fetch: nothing comes down twice');
  W.dropStage(); await W.warmBuilding({ url: 'quick', plans: [] });
  ok(asked.join() === 'quick', 'the next visit to the page is made ready again');
  asked.length = 2;
  await W.warmBuilding({});
  ok(asked.length === 2, 'no building, nothing fetched');
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
