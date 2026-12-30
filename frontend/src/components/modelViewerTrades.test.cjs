// Run: node src/components/modelViewerTrades.test.cjs
// Rooms, Structure, Pipes, Sprinkler, Ducts in the 3D building: which button a part belongs to, the colours of what runs in the lines (by day, by
// night, and for eyes that do not tell red from green), what the buttons do, what a tap says, what is said of a floor that has none, one draw for
// all the lines of a floor, and a walk that no pipe, duct or beam ever stands in the way of.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('../utils/esmHarness.cjs');
const T = loadEsm('src/components/modelViewerTrades.js');
const L = loadEsm('src/components/modelViewerLook.js');
const W = loadEsm('src/components/modelViewerWords.js');
const G = loadEsm('src/components/modelViewerGuide.js');
const M = loadEsm('src/components/modelViewerMerge.js');
const N = loadEsm('src/components/modelViewerWalkWorld.js');
const H = loadEsm('src/components/modelViewerWalkShapes.js');
const read = (p) => fs.readFileSync(path.join(__dirname, p), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|\s)\/\/.*$/gm, '');
let pass = 0; let fail = 0;
const ok = (c, m) => { if (c) { pass += 1; console.log('  PASS ', m); } else { fail += 1; console.log('  FAIL ', m); } };

// ── the buttons ──
const RUN = ['conduit run', 'electric riser', 'pipe run', 'sprinkler run', 'sprinkler riser', 'duct run', 'duct riser', 'plumbing stack'];
ok(T.TRADES.map((t) => t.label).join() === 'Rooms,Structure,Pipes,Sprinkler,Ducts,Electric', 'six buttons, in words anybody knows');
ok(['wall', 'door', 'stair'].every((k) => T.tradeOf(k) === 'rooms') && ['beam', 'column', 'shear wall', 'floor slab', 'joist bay'].every((k) => T.tradeOf(k) === 'structure')
  && RUN.map(T.tradeOf).join() === 'electric,electric,pipes,sprinkler,sprinkler,ducts,ducts,pipes' && T.tradeOf('something new') === null, 'every kind of part belongs to its button; one nobody has heard of to none, so it is always shown');
const all = ['rooms', 'structure', 'pipes'];
const off = T.tradeStep(new Set(all), all, { type: 'step', key: 'rooms' });
ok([...off].join() === 'structure,pipes' && T.tradeStep(off, all, { type: 'step', key: 'rooms' }).size === 3, 'a tap puts a trade out, the next one brings it back');
ok([...T.tradeStep(new Set(all), all, { type: 'only', key: 'pipes' })].join() === 'pipes' && T.tradeStep(new Set(['pipes']), all, { type: 'all' }).size === 3, '"Only" leaves one trade, "Show all" brings all of them back');
ok([...T.tradeStep(new Set(['pipes']), all, { type: 'step', key: 'pipes' })].join() === 'pipes', 'the last trade on show is never put out: the picture is never empty');

// ── the colours ──
const PIPES = ['cold water', 'hot water', 'hot water return', 'sanitary', 'vent', 'storm', 'gas', null]; const AIR = ['supply air', 'return air', 'exhaust air', 'outside air', null];
const rgb = (hex) => [1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16) / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
const lum = ([r, g, b]) => 0.2126 * r + 0.7152 * g + 0.0722 * b;
const contrast = (a, b) => { const [x, y] = [lum(rgb(a)), lum(rgb(b))].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
const lab = ([r, g, b]) => {
  const f = (t) => (t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116);
  const x = f((0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.9505); const y = f(0.2126 * r + 0.7152 * g + 0.0722 * b); const z = f((0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.089);
  return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
};
// how a colour looks to eyes that lack the red or the green cones (Vienot, Brettel and Mollon 1999, on linear light)
const EYES = { every: (c) => c, 'no red': ([r, g, b]) => { const v = 0.11238 * r + 0.88762 * g; return [v, v, 0.00401 * r - 0.00401 * g + b]; }, 'no green': ([r, g, b]) => { const v = 0.29275 * r + 0.70725 * g; return [v, v, -0.02234 * r + 0.02234 * g + b]; } };
const apart = (a, b, eye) => { const p = lab(EYES[eye](rgb(a)).map((v) => Math.max(0, v))); const q = lab(EYES[eye](rgb(b)).map((v) => Math.max(0, v))); return Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]); };
for (const dark of [false, true]) {
  const board = dark ? '#21394D' : '#FFFEFA'; const when = dark ? 'by night' : 'by day';
  const pipes = PIPES.map((s) => T.systemOf('pipe run', s, dark)); const air = AIR.map((s) => T.systemOf('duct run', s, dark));
  const faint = [...pipes, ...air, T.systemOf('sprinkler run', 'sprinkler', dark)].filter((q) => contrast(q.side, board) < (/Gas|Vent/.test(q.label) ? 2 : 3));
  ok(!faint.length, `${when}: every line stands out from the floor (${faint.map((q) => `${q.label} ${contrast(q.side, board).toFixed(1)}`).join(', ') || 'none too faint'})`);
  for (const [name, list] of [['pipes', pipes], ['ducts', air]]) for (const eye of Object.keys(EYES)) {
    const close = [];
    // two systems must differ in colour, or one of them is banded and the other not
    list.forEach((a, i) => list.slice(i + 1).forEach((b) => { const d = apart(a.side, b.side, eye); if (d < 12 && a.banded === b.banded) close.push(`${a.label} / ${b.label} ${d.toFixed(0)}`); }));
    ok(!close.length, `${when}, ${eye === 'every' ? 'all eyes' : `eyes with ${eye}`}: no two ${name} look the same (${close.join(', ') || 'none'})`);
  }
  ok(['every', 'no red', 'no green'].every((eye) => apart(T.systemOf('sprinkler run', 'sprinkler', dark).side, T.systemOf('pipe run', 'hot water', dark).side, eye) > 12), `${when}: sprinkler is not taken for hot water`);
  const el = T.systemOf('conduit run', 'electric', dark).side;
  const near = ['cold water', 'hot water', 'gas', 'storm', null].map((q) => T.systemOf('pipe run', q, dark)).concat(T.systemOf('sprinkler run', 'sprinkler', dark)).filter((q) => !q.banded === !T.systemOf('conduit run', 'electric', dark).banded && ['every', 'no red', 'no green'].some((eye) => apart(el, q.side, eye) < 12));
  ok(contrast(el, board) >= 3 && !near.length, `${when}: electric is its own colour, or banded where a plain line is near it, for all eyes (${near.map((q) => q.label).join() || 'nothing near it'})`);
  // a beam hangs beside the storm pipe: its sides, its top, and a waste pipe beside an exhaust duct, for all eyes
  const beam = L.paintOf('other', 'beam', null, { dark }); const storm = T.systemOf('pipe run', 'storm', dark).side;
  const thin = L.paintOf('other', 'beam', null, { dark, flat: true, full: true }).side;
  ok(['storm', 'cold water', 'sanitary'].every((q) => ['every', 'no red', 'no green'].every((eye) => apart(T.systemOf('pipe run', q, dark).side, thin, eye) > 12)), `${when}: nor is a beam drawn flat taken for a pipe`);
  const least = (a, b) => Math.min(...['every', 'no red', 'no green'].map((eye) => apart(a, b, eye)));
  ok(least(storm, beam.side) > 18 && least(storm, beam.top) > 18, `${when}: a storm pipe is not taken for a beam, by any eyes (${least(storm, beam.side).toFixed(0)}, ${least(storm, beam.top).toFixed(0)})`);
  ok(least(T.systemOf('pipe run', 'sanitary', dark).side, T.systemOf('duct run', 'exhaust air', dark).side) > 24, `${when}: a waste pipe is not taken for an exhaust duct (${least(T.systemOf('pipe run', 'sanitary', dark).side, T.systemOf('duct run', 'exhaust air', dark).side).toFixed(0)})`);
  const grey = L.paintOf('other', 'post', null, { dark }).side;
  ok(apart(T.systemOf('plumbing stack', null, dark).side, grey, 'every') > 15, `${when}: a pipe whose system was not read is not the grey of a column`);
}
ok(T.systemOf('pipe run', null).label === 'Pipes, system not read' && T.systemOf('wall', null) === null && T.systemOf('pipe run', 'hot_water').label === 'Hot water', 'what was not read is said to be so, never guessed');
const rows = T.systemRows(['pipes|', 'ducts|supply air', 'pipes|hot water', 'pipes|cold water'], new Set(['pipes']));
ok(rows.map((r) => r.label).join() === 'Cold water,Hot water,Pipes, system not read' && T.systemRows(null, null).length === 0, 'the colour list has only what is on this floor, of the trades that are on, in the trade\'s order');

// ── the words ──
const pipe = { kind: 'pipe run', system: 'hot water', size: '2"', size_said: true, level: 'FLOOR_3', sheet: 'A-103.00', read_sheet: 'P-103.00', height_status: 'as high as it can go - height not confirmed', height_said: "Drawn as high as it can go under the slab. The drawings don't print its height." };
const say = (x) => W.tapSentence(x, '', (n) => `${n} in`);
ok(say(pipe) === 'Hot water pipe, 3rd floor. Size 2", as the drawings print it. Its height is assumed: as high as it can go under the slab. Read from drawing P-103.00 and placed on the floor plan, drawing A-103.00.', `a tapped pipe: ${say(pipe)}`);
ok(/^Pipe, 3rd floor\. What runs in it was not read\. No size was read for it here\. It is drawn as a plain line\./.test(say({ ...pipe, system: null, size: null, size_said: false })), 'nothing read: said, and that the line is a plain one');
ok(/Size/.test(say(pipe)) && !/Size 2/.test(say({ ...pipe, size_said: false })), 'a size that is not printed for this very run is never given as its size');
ok(/^Pipe going up, 3rd floor\. One of a row of pipes: cold water and vent\. /.test(say({ kind: 'plumbing stack', system: null, system_note: 'One of a row of pipes: cold water and vent.', size: null, height_said: 'x', level: 'FLOOR_3' })), 'the drawing\'s own word on a row of pipes is passed on');
ok(/^Supply air duct, 3rd floor\. Size 12x8/.test(say({ ...pipe, kind: 'duct run', system: 'supply air', size: '12x8' })) && /^Sprinkler pipe, /.test(say({ ...pipe, kind: 'sprinkler run', system: 'sprinkler' })) && /^Standpipe going up/.test(say({ ...pipe, kind: 'sprinkler riser', system: 'standpipe' })), 'a duct, a sprinkler pipe and a standpipe by their names');
ok(/^Floor slab, 3rd floor\. Drawn thin: nobody/.test(say({ kind: 'floor slab', level: 'FLOOR_3', size: null, height_said: 'Drawn thin: nobody has confirmed how thick this slab is.' })), 'a slab says what is known of its thickness');
const beam = { kind: 'beam', level: 'FLOOR_3', tag: 'B2', z_bottom_ft: 1, z_top_ft: 2, height_confirmed: false, height_status: '24 in deep as the beam schedule prints it, hung from the line of the floor it carries - height not confirmed' };
ok(/^Beam B2, 3rd floor\. 24 inches deep, as the beam list prints it\. It hangs under the floor it holds up\./.test(say(beam)) && /No size was read for it here/.test(say({ ...beam, height_status: 'x' })), 'a beam gives the depth the beam list prints, or says none is');
ok(say({ kind: 'plumbing stack', level: 'FLOOR_3', z_top_ft: 9, height_confirmed: false }) === 'Pipe going up through floors, 3rd floor. Its height is not confirmed.' || !/size/i.test(say({ kind: 'plumbing stack', level: 'FLOOR_3', z_top_ft: 9 })), 'a pipe of an older file says no more than that file knows');
const drain = { ...pipe, system: 'sanitary' };
ok(/under the slab\. Falls 1\/4 in per foot toward the riser\. /.test(say({ ...drain, pitch: 0.25 })) && !/Falls/.test(say(drain)), 'a drain says how it falls when the file gives its slope, and nothing when it does not');
ok(['1/4 in per ft', 0.25, '0.25', { in_per_ft: 0.25, from: 'x' }].every((q) => T.fallWords(q) === 'Falls 1/4 in per foot toward the riser.') && T.fallWords(0.125) === 'Falls 1/8 in per foot toward the riser.' && [0, null, '', 'level'].every((q) => T.fallWords(q) === ''), 'a slope as a number or in words reads the same; level is not a slope');
ok(/^Electric pipe, 3rd floor\./.test(say({ ...pipe, kind: 'conduit run', system: 'electric' })) && /^Electric pipe going up/.test(say({ ...pipe, kind: 'electric riser', system: 'electric' })), 'an electric pipe by its name');
ok(W.notDrawnLines([{ kind: 'conduit run', what: 'Electric lines and electric pipes that go up', why: 'no electrical drawing in this set', levels: [] }])[0] === 'Electric lines and electric pipes that go up are not drawn: no electrical drawing in this set.', 'why no electric is drawn is told in the server\'s own words');
const falling = say({ ...drain, height_said: `${drain.height_said} It falls 1/4 in per foot toward its riser.`, pitch: { in_per_ft: 0.25 } });
ok(/Its height is assumed: as high as it can go under the slab\. It falls 1\/4 in per foot toward its riser\. Read/.test(falling) && !/don't print/.test(falling), 'what the file says of the fall stays, once');
ok(/Drawn at 9 ft, as the drawing prints it\./.test(say({ ...pipe, height_status: 'printed on the drawing', height_said: 'Drawn at 9 ft, as the drawing prints it.' })) && !/assumed/.test(say({ ...pipe, height_status: 'printed on the drawing', height_said: 'Drawn at 9 ft, as the drawing prints it.' })), 'a height that is proven is never called assumed');
ok(/Where it starts and ends was not read\./.test(say({ kind: 'plumbing stack', system: 'vent', level: 'FLOOR_3', height_status: 'x - height not confirmed', height_said: "Drawn from this floor to the next one. The drawings don't print where it starts and ends." })), 'nor does a pipe that goes up blame the drawings');
ok(/^Pipe P-11 going up, 1st floor\. One of a row of pipes: cold water and vent\. The sheet does not say which circle is which\./.test(say({ kind: 'plumbing stack', system: null, tag: 'P-11', level: 'FLOOR_1', z_top_ft: 9, size_said: false, system_note: 'One of a row of pipes: cold water and vent. The sheet does not say which circle is which.' })), 'a pipe whose system is not settled says why, with its tag');
ok(/^Floor slab, 2nd floor\. 8 in thick, as a person confirmed\./.test(say({ kind: 'floor slab', level: 'FLOOR_2', size: '8"', size_said: true, height_said: '8 in thick, as a person confirmed.' })), 'a slab says its thickness once, and who settled it');
ok(T.tradesMissing(['rooms', 'pipes', 'ducts'], new Set(['rooms', 'pipes']), new Set(['pipes', 'ducts'])) === 'No ducts are drawn on this floor.' && T.tradesMissing(['pipes', 'ducts'], new Set(['pipes']), new Set(['pipes'])) === '', 'a floor with none of a trade says so, and only of a trade that is on');
const page = require('fs').readFileSync(require('path').join(__dirname, 'ModelViewer.web.jsx'), 'utf8');
ok((page.match(/floorPicker\}\s*\{(?:beside \? null : )?ceilingView\}\s*\{(?:beside \? null : )?noneView\}/g) || []).length === 2 && !/noneHere \?/.test(page.split('const tradeView')[1].split('const noneView')[0]), 'the words about a floor stand under the floor buttons, never over them (they would move as one is pressed)');
ok(T.onlyUp(['plumbing stack', 'duct riser']) === 'Only the pipes and ducts that go up through the floors are drawn here, not the ones that run sideways.' && T.onlyUp(['plumbing stack', 'pipe run']) === '' && !/ducts/.test(T.onlyUp(['plumbing stack', 'duct riser'], new Set(['pipes']))), 'a floor with only the lines that go up says so, for the trades that are on');
ok(G.overheadLine(['ducts']) === 'Ducts are drawn as high as they can go under the slab: their height is assumed.' && G.overheadLine([]) === '', 'the height nobody printed is owned up to under the picture');
const why = (s) => `no pipe that runs sideways could be read on ${s}; the rest is drawn`;
const nd = W.notDrawnLines([{ kind: 'pipe run', what: 'Sideways pipes on the 2nd floor', why: why('P-302.00') }, { kind: 'pipe run', what: 'Sideways pipes on floors 5 to 6', why: why('P-305.00') }, { kind: 'pipe run', what: 'Sideways pipes in the cellar', why: 'no height was read' }]);
ok(nd.length === 2 && nd[0] === `Sideways pipes are not drawn on the 2nd floor and floors 5 to 6: ${why('P-302.00 and P-305.00')}.` && nd[1] === 'Sideways pipes are not drawn in the cellar: no height was read.', `one reason on many floors is one line: ${nd[0]}`);

// ── one draw for all the lines of a floor, and a finger that finds only what is on show ──
const cube = (x0, x1, y0, y1, z0, z1) => {
  const p = [[x0, z0], [x1, z0], [x1, z1], [x0, z1]]; const pos = []; for (const y of [y0, y1]) for (const [x, z] of p) pos.push(x, y, z);
  return { pos, idx: [0, 1, 2, 0, 2, 3, 4, 6, 5, 4, 7, 6, 0, 4, 5, 0, 5, 1, 1, 5, 6, 1, 6, 2, 2, 6, 7, 2, 7, 3, 3, 7, 4, 3, 4, 0] };
};
const boxOf = (m) => { const v = [0, 1, 2].map((k) => m.pos.filter((_, i) => i % 3 === k)); const o = (f) => ({ x: f(...v[0]), y: f(...v[1]), z: f(...v[2]) }); return { min: o(Math.min), max: o(Math.max) }; };
const wall = cube(0, 1, 0, 9, 0, 10); const duct = cube(0, 10, 8, 8.8, 4, 5);
const flatN = (m) => Float32Array.from(m.pos.map((_, i) => (i % 3 === 1 ? 1 : 0)));
const m = M.mergeParts([{ pos: wall.pos, nrm: flatN(wall), idx: wall.idx, paint: 1 }, { pos: duct.pos, nrm: flatN(duct), idx: duct.idx, paint: 2, hangs: true, thin: 8 }]);
ok(m.starts.join() === '0,12' && m.paint[2] === 0 && m.paint[8 * 4 + 2] === 1 && m.paint[8 * 4 + 3] === 8, 'walls and lines are one shape; every dot of a line knows that it hangs and how thin it is');
const parts = [{ name: 'wall', box: boxOf(wall), mesh: m, from: 0, to: 12, ends: 2.6 }, { name: 'duct', box: boxOf(duct), mesh: m, from: 12, to: 24, ends: Infinity }];
const down = { x: 0, y: -1, z: 0 }; const hit = (at, end) => { const q = M.pickPart(at, down, parts, end); return q && q.part.name; };
ok(hit({ x: 0.5, y: 50, z: 4.5 }, (p) => p.ends) === 'duct' && hit({ x: 0.5, y: 50, z: 1 }, (p) => p.ends) === 'wall', 'with the walls low the duct over them is found, and the wall beside it');
ok(hit({ x: 0.5, y: 50, z: 4.5 }, (p) => (p.name === 'duct' ? -Infinity : p.ends)) === 'wall' && hit({ x: 5, y: 50, z: 4.5 }, (p) => (p.name === 'duct' ? -Infinity : p.ends)) === null, 'a trade that is out cannot be tapped');

// ── the walk: what hangs is seen and never in the way ──
const part = (style, legendKind, lvl, g, more = {}) => ({ style, legendKind, lvl, box: boxOf(g), pos: Float32Array.from(g.pos), idx: Uint32Array.from(g.idx), extras: {}, ...more });
const house = ['FLOOR_1', 'FLOOR_2'].flatMap((lvl, i) => { const y = i * 10; return [cube(0, 40, y, y + 10, 0, 0.5), cube(0, 40, y, y + 10, 29.5, 30), cube(0, 0.5, y, y + 10, 0, 30), cube(39.5, 40, y, y + 10, 0, 30)].map((g) => part('wall', 'wall', lvl, g)); });
const levels = [{ level: 'FLOOR_1', base: 0 }, { level: 'FLOOR_2', base: 10 }];
const lines = RUN.map((k, i) => part('other', k, 'FLOOR_1', / run$/.test(k) ? cube(1, 60, 9, 9.8, 4 + i * 3, 5 + i * 3) : cube(8 + i * 4, 9 + i * 4, 0, 10, 20, 21), { tint: i }));
lines.push(part('other', 'beam', 'FLOOR_2', cube(1, 39, 8.2, 9.8, 15, 16), { tint: 8 }));
const bareHouse = N.makeWorld(house, levels); const full = N.makeWorld([...house, ...lines], levels);
const solid = (w) => N.floorAt(w, 0).solid;
ok(full.over[0].length === 8 && full.over[1].length === 1 && full.own[0].length === 4 && JSON.stringify(full.grid) === JSON.stringify(bareHouse.grid), 'the lines and beams of a floor are kept apart, and one that sticks out of the building does not make it bigger');
ok(solid(full).length === solid(bareHouse).length && solid(full).every((v, k) => v === solid(bareHouse)[k]), 'not one dot of the ground is taken by a pipe, a duct or a beam');
ok([...RUN, 'floor slab', 'beam'].every((k) => N.walkKind(part('other', k, 'FLOOR_1', cube(0, 1, 0, 9, 0, 1))) === null), 'nor would it be if it came without its colour');
const o = H.overShapes(full, 0); const tops = (t) => Math.max(...o.tint.map((v, i) => (v === t ? o.pos[i * 3 + 1] : -Infinity)));
ok(o.tint.length * 3 === o.pos.length && tops(0) < 10 - N.SLAB_FT && Math.abs(tops(7) - 10) < 1e-6, 'all of a floor is one list; what runs under the ceiling is let down to be seen, what goes up through it is not');
const u = H.overShapes(full, 1);
ok(Math.abs(Math.max(...u.pos.filter((_, i) => i % 3 === 1)) - 9.8) < 1e-6, 'a beam stays under the floor that it holds up');
// where it begins: under the lines, looking along them, and only for lines that are on show
{
const flat = (x0, x1, z0, z1) => [cube(x0, x1, 0, 10, z0, z1)].map((g) => part('wall', 'wall', 'FLOOR_1', g));
const hall = [...house, ...flat(0, 40, 22, 22.5)];                       // a long hall, 7 ft wide, beside a room four times as big
const pipes = [0, 1, 2].map((n) => part('other', 'pipe run', 'FLOOR_1', cube(2, 38, 9, 9.2, 24.5 + n, 24.7 + n), { tint: 1 }));
const door = (z) => [...house, ...flat(0, 18, 22, 22.5), ...flat(22, 40, 22, 22.5), ...z];
const at = N.startOn(N.makeWorld(door(pipes), levels), 0); const usual = N.startOn(N.makeWorld(door([]), levels), 0);
ok(at.z > 22.5 && Math.abs(Math.sin(at.yaw)) > 0.95 && usual.z < 22, `a walk begins where the most pipes are overhead, looking along them (${at.x.toFixed(1)}, ${at.z.toFixed(1)}, ${at.yaw.toFixed(2)}; without them ${usual.x.toFixed(1)}, ${usual.z.toFixed(1)})`);
const w1 = N.makeWorld(door(pipes), levels); ok(N.clear(w1, N.floorAt(w1, 0), at.x, at.z), 'and there is room to stand there');
const post = part('other', 'plumbing stack', 'FLOOR_1', cube(at.x - Math.sin(at.yaw) * 3 - 0.2, at.x - Math.sin(at.yaw) * 3 + 0.2, 0, 10, at.z - 0.2, at.z + 0.2), { tint: 2 });
const past = N.startOn(N.makeWorld(door([...pipes, post]), levels), 0); const px = (post.box.min.x + post.box.max.x) / 2 - past.x; const pz = (post.box.min.z + post.box.max.z) / 2 - past.z;
ok(past.z > 22.5 && (Math.hypot(px, pz) > 7 || (px * -Math.sin(past.yaw) + pz * -Math.cos(past.yaw)) / Math.hypot(px, pz) < 0.8), 'and never with a pipe that goes up right before the eyes');
const off = N.startOn(N.makeWorld(door(pipes.map((p) => ({ ...p, tint: null }))), levels), 0);
ok(JSON.stringify(off) === JSON.stringify(usual), 'with the pipes put out the walk begins where it always did');
const shutIn = N.startOn(N.makeWorld([...hall, ...pipes], levels), 0);
ok(shutIn.z < 22 && Math.hypot(shutIn.x - usual.x, shutIn.z - usual.z) < 41, 'pipes behind a wall nobody can walk through or see past do not move it there');
}

// ── what a person placed ──
const byHand = { kind: 'electric riser', system: 'electric', label: 'electric riser E-1', tag: 'E-1', level: 'FLOOR_3', sheet: 'A-3', size: '4 in', size_said: false, placed_by: 'A. Person',
  height_said: 'Placed by A. Person, not taken from a drawing. Size 4 in, as given by that person. It goes up through the slab over this floor. Where on this floor it begins is not known, so only its top is drawn.' };
const tapped = W.tapSentence(byHand, 'Part', (n) => `${n}`);
ok(/^Electric riser E-1, 3rd floor\. Placed by A\. Person, not taken from a drawing\. Size 4 in, as given by that person\. It goes up/.test(tapped), 'a riser that a person placed says who placed it');
ok(!/A-3|print|No size/.test(tapped), 'and names no drawing, and no size that the drawings would print');
ok(T.speaks({ kind: 'other riser', placed_by: 'x' }) && T.hangs('other riser') && T.tradeOf('other riser') === null && T.tradeOf('electric riser') === 'electric', 'one of no trade is always shown, and speaks');

// ── a size from its risers, a width as drawn, a sheet that may be of an earlier plan ──
const noted = (more) => W.tapSentence({ kind: 'duct run', system: 'exhaust air', level: 'FLOOR_3', sheet: 'M-3', size_said: false, ...more }, 'Part', (n) => `${n}`);
ok(/No size printed; drawn as wide as on the sheet\./.test(noted({ size_note: 'No size printed; drawn as wide as on the sheet.' })) && !/No size was read|plain line/.test(noted({ size_note: 'No size printed; drawn as wide as on the sheet.' })), 'a duct drawn as wide as on its sheet says so once');
ok(/Size 4 in, from its risers S-14 and S-16\./.test(noted({ size: '4"', size_said: true, size_note: 'Size 4 in, from its risers S-14 and S-16.' })) && !/as the drawings print it/.test(noted({ size: '4"', size_said: true, size_note: 'Size 4 in, from its risers S-14 and S-16.' })), 'a size from the risers is not said to be printed on the pipe');
ok(/3rd floor\. This sheet may be drawn over an earlier plan; its place is not confirmed\./.test(noted({ place_note: 'This sheet may be drawn over an earlier plan; its place is not confirmed.' })), 'a line whose place is not confirmed says it first');

// ── many risers on one pipe; a riser that a person placed; a crowded phone ──
const risers = noted({ kind: 'pipe run', system: 'cold water', size_note: 'No size is printed for this pipe. 2 in at riser CW-1; 3 in at riser CW-1-16; 1-1/4 in at risers CW-10, CW-11 and CW-13; 3/4 in at riser CW-2.' });
ok(/No size is printed for this pipe\. The 6 risers on it are 3\/4 in to 3 in\./.test(risers), `a pipe with many risers says from which size to which: ${risers}`);
ok(/2 in at riser CW-1\./.test(noted({ kind: 'pipe run', size_note: 'No size is printed for this pipe. 2 in at riser CW-1.' })), 'with one or two each is named');
ok(T.onlyUp(['electric riser'], new Set(['electric'])) === '' && T.onlyUp(['duct riser'], new Set(['ducts'])) !== '', 'what there is of electric only the server says');
ok(T.crowded && T.crowded(390, 'FLOOR_3', new Set(['pipes', 'ducts']), ['pipes', 'ducts']) && !T.crowded(390, 'FLOOR_3', new Set(['pipes', 'structure']), ['pipes', 'ducts', 'structure']) && !T.crowded(730, 'FLOOR_3', new Set(['pipes', 'ducts']), ['pipes', 'ducts']) && !T.crowded(390, null, new Set(['pipes', 'ducts']), ['pipes', 'ducts']), 'a phone\'s floor with several trades is crowded; one trade, a laptop or the whole building is not');
ok(/isCrowded\(v\) \? \[0\.9/.test(read('modelViewerScene.js')) && /crowded\(stageW \|\| winW, lvl, show, info\.trades\)/.test(read('ModelViewer.web.jsx')), 'there the lines are thinner and what is cut low is said');
ok(/refitNow = \(\) => \{\s+if \(heightsOf\(view\)\) \{ cur\.low = to\.low;/.test(read('modelViewerScene.js')), 'and a phone turned on its side gets the full height back');
ok(/pt\.extras\.placed_by && pt\.extras\.tag/.test(read('modelViewerScene.js')), 'a riser that a person placed carries its name on the picture');

// ── the screen ──
const WEB = read('ModelViewer.web.jsx'); const SCENE = read('modelViewerScene.js');
ok(!/Electric is not|noElectric/.test(WEB), 'the screen adds no words of its own on electric');
ok(/<TradeButtons trades=\{info\.trades\}/.test(WEB) && /setTrades\(\[\.\.\.on\]\)/.test(WEB) && /systemRows\(info\.systemsAt/.test(WEB) && /tint: tintOf\(pt\)/.test(SCENE), 'the buttons, the colour list and the walk are on the screen');
ok(/const ends = pt\.hangs \? 2 : pt\.trade === 'rooms' \? 0 : 1;/.test(SCENE), 'only what makes rooms goes flat with the Rooms button: the upright pipes of an older file stay');
console.log(`\n${pass} passed, ${fail} failed`);
if (fail) process.exit(1);
