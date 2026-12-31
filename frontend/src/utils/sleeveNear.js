// What a hole that a person is placing stands in or near, said while he moves it (src/components/SleeveRisers.jsx): the elevator shafts, stairs and openings of
// the floor, its outer edge, the columns, walls and beams, and the holes that are drawn. `near` of the plan comes from backend/lib/plan_sleeve_shafts.map_of with
// the words and the limits; here is only the measuring, the same as the server's own (lib/plan_sleeve_engineer.py), which writes the engineer's list after it is saved.
import { feetWords, inWindow } from './sleeveRisers';

// ── distances, in points of the plan ─────────────────────────────────────────
function toSegment(p, a, b) {
  const dx = b[0] - a[0]; const dy = b[1] - a[1];
  const n = dx * dx + dy * dy;
  const t = n ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n)) : 0;
  return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
}
const sides = (ring) => ring.map((a, i) => [a, ring[(i + 1) % ring.length]]);
/** { d: how far a place is from an outline, inside } */
export function toRing(p, ring) {
  let d = Infinity; let inside = false;
  sides(ring).forEach(([a, b]) => {
    d = Math.min(d, toSegment(p, a, b));
    if ((a[1] > p[1]) !== (b[1] > p[1]) && p[0] < ((b[0] - a[0]) * (p[1] - a[1])) / (b[1] - a[1]) + a[0]) inside = !inside;
  });
  return { d, inside };
}
const cross = (a, b, c) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
const meet = (a, b, c, d) => cross(a, b, c) * cross(a, b, d) < 0 && cross(c, d, a) * cross(c, d, b) < 0;
/** The clear distance between two outlines; how deep one stands in the other, below zero, when they touch. */
export function between(one, two) {
  const a = one.map((p) => toRing(p, two)); const b = two.map((p) => toRing(p, one));
  const deep = [...a, ...b].filter((x) => x.inside).map((x) => x.d);
  if (deep.length) return -Math.max(...deep, 1e-6);
  if (sides(one).some(([p, q]) => sides(two).some(([r, s]) => meet(p, q, r, s)))) return -1e-6;
  return Math.min(...a.map((x) => x.d), ...b.map((x) => x.d));
}

/** The hole that is being placed, with its size by the project's rule: { at, r (inches), known, ring when it is a row of pipes }. */
export function holeOf(s, map) {
  const h = map.near.hole;
  const d = (s.size && h.by_size[String(s.size)]) || s.size || h.none;
  const n = s.size ? s.count : 1;
  const out = { at: s.at, r: d / 2, known: !!s.size };
  if (n > 1) {
    const rad = (d / 2) * map.ppi; const half = ((n - 1) / 2) * (d + h.gap) * map.ppi;
    const [w, v] = s.way === 'up' ? [rad, half + rad] : [half + rad, rad];
    out.ring = [[s.at[0] - w, s.at[1] - v], [s.at[0] + w, s.at[1] - v], [s.at[0] + w, s.at[1] + v], [s.at[0] - w, s.at[1] + v]];
  }
  return out;
}
/** { gap, inside, d } in inches between a hole and an outline. */
function toOutline(h, ring, ppi) {
  const { d, inside } = toRing(h.at, ring);
  return { gap: h.ring ? between(h.ring, ring) / ppi : (inside ? -d : d) / ppi - h.r, inside, d: d / ppi };
}
function apart(h, m, ppi) {
  if (m.ring) return toOutline(h, m.ring, ppi).gap;
  if (h.ring) return toOutline({ at: m.at, r: m.r }, h.ring, ppi).gap;
  return Math.hypot(h.at[0] - m.at[0], h.at[1] - m.at[1]) / ppi - h.r - m.r;
}

const SURE = 'Is that right?';
const FAR = 'nearer than the drawings can be read';
/** What is asked and what is said of a place: { asks: [{ key, text, from }], notes: [text] }. `mine`: the riser that is being moved. */
export function nearby(s, map, mine) {
  const near = map.near; const out = { asks: [], notes: [] };
  if (!near || !s.at) return out;
  const h = holeOf(s, map); const ppi = map.ppi;
  const areas = [];
  near.areas.forEach((a) => {
    if (a.fine_for.includes(s.trade)) return;
    const { gap, inside, d } = toOutline(h, a.ring, ppi);
    const tol = Math.max(near.tol, a.tol);
    if (gap > tol) return;
    const how = inside && d > tol ? 0 : gap < -tol && (h.known || h.ring) ? 1 : 2;
    areas.push({ a, how, gap, drawn: a.drawn ? 0 : 1 });
  });
  if (areas.length) {                                  // a flight and the stair about it are one thing to ask
    const t = areas.sort((x, y) => x.how - y.how || x.a.rank - y.a.rank || x.drawn - y.drawn || x.gap - y.gap)[0];
    out.asks.push({ key: `${t.a.kind}:${t.a.from}:${t.how}`, from: t.a.from, text: `${[`This is inside ${t.a.what}.`, `This cuts into ${t.a.what}.`, `This is at the edge of ${t.a.what}, ${FAR}.`][t.how]} ${SURE}` });
  }
  const rings = near.edge || (near.around ? [near.around] : null);
  if (rings) {
    const off = (p) => Math.min(...rings.map((r) => { const { d, inside } = toRing(p, r); return inside ? -d : d; })) / ppi;
    const mid = off(h.at); const far = h.ring ? Math.max(...h.ring.map(off)) : mid + h.r;
    if (mid > near.tol) {
      out.asks.push(near.edge ? { key: 'edge:in', from: 'There may be no slab there.', text: `This is ${feetWords(mid)} outside the outer walls. ${SURE}` }
        : { key: 'around:in', from: 'Where the slab ends could not be read.', text: `This is ${feetWords(mid)} outside the line round the columns and walls. ${SURE}` });
    } else if (near.edge && far > -near.tol) {
      const cuts = far > near.tol && h.known;
      out.asks.push({ key: `edge:${cuts ? 'cuts' : 'at'}`, from: '', text: `This ${cuts ? 'cuts into the outer edge of the floor' : `is at the outer edge of the floor, ${FAR}`}. ${SURE}` });
    }
  }
  const at = []; const beside = [];
  near.members.forEach((m) => {
    const { gap, inside, d } = toOutline(h, m.ring, ppi);
    const tol = Math.max(near.tol, m.tol);
    if (gap <= tol) at.push({ m, gap, sure: (gap < -tol && (h.known || !!h.ring)) || (inside && d > tol) });
    else if (m.near && gap <= near.limits.column) beside.push({ m, gap });
  });
  at.sort((a, b) => b.sure - a.sure || a.gap - b.gap);
  if (at.length) out.asks.push({ key: `${at[0].m.what}:${at[0].sure ? 'in' : 'at'}`, from: '', text: `This is ${at[0].sure ? 'in' : 'at the edge of'} ${at[0].m.what}${at[0].sure ? '' : `, ${FAR}`}. ${SURE}` });
  beside.sort((a, b) => a.gap - b.gap).slice(0, 2).forEach(({ m, gap }) => {
    out.notes.push(`${feetWords(gap)} from ${m.what}. A hole within ${feetWords(near.limits.column)} of a concrete column weakens the slab: the engineer decides.`);
  });
  near.marks.filter((m) => !mine || m.id !== mine).map((m) => ({ m, gap: apart(h, m, ppi) })).filter((x) => x.gap <= near.limits.between).sort((a, b) => a.gap - b.gap)
    .forEach(({ m, gap }) => out.notes.push(gap < 0 ? `It overlaps ${m.name}.` : `${feetWords(gap)} from ${m.name}. At least 1 inch must be left between two holes.`));
  return out;
}

// ── the marks on the picture ─────────────────────────────────────────────────
export const LETTER = 16;                                // how high a number is
const DOT = 8;                                           // no mark is smaller across than twice this: a thumb and an eye find it
const AROUND = [[1, 0], [-1, 0], [0, -1], [0, 1], [0.7, -0.7], [-0.7, -0.7], [0.7, 0.7], [-0.7, 0.7]];
const REACH = [0, 14, 30, 48, 70];
const hits = (a, b) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
/** The marks of the holes that show in the window, and their numbers with none on another number or on a mark: [{ no, x, y, r, w, h, ring, colour, label: { x, y, w, h, far } | null }].
 *  `keep`: places that stay free (the riser that is put in). A number that has no room has no label, and the screen says how many. */
export function marksIn(map, win, wide, high, { numbers = true, mine = null, keep = [] } = {}) {
  if (!map.near) return [];
  const pt = win.k / map.pt_per_dot;                     // window points to one point of the plan
  const all = map.near.marks.filter((m) => !mine || m.id !== mine).map((m) => {
    const [x, y] = inWindow(map, win, m.at);
    const real = m.ring ? 0 : m.r * map.ppi * pt;
    const r = Math.max(numbers ? DOT : 4, real);
    const ring = numbers && m.ring ? m.ring.map((p) => inWindow(map, win, p)) : null;                                    // a duct or a row of pipes: its own outline
    const [w, h] = [0, 1].map((i) => Math.max(r, ...(ring || []).map((p) => Math.abs(p[i] - [x, y][i]))));
    return { no: m.no, x, y, r, w, h, ring, colour: m.colour, label: null };
  }).filter((m) => m.x > -m.w && m.y > -m.h && m.x < wide + m.w && m.y < high + m.h);
  if (!numbers) return all;
  const dots = [...all.map((m) => [m.x - m.w, m.y - m.h, m.x + m.w, m.y + m.h]), ...keep];
  const done = [];
  const free = (b) => b[0] >= 1 && b[1] >= 1 && b[2] <= wide - 1 && b[3] <= high - 1 && !dots.some((d) => hits(b, d)) && !done.some((d) => hits(b, d));
  REACH.forEach((far) => all.forEach((m) => {            // the nearest places are given out first, so that few numbers need a line
    if (m.label) return;
    const w = m.no.length * LETTER * 0.62 + 6; const h = LETTER + 4;
    for (let i = 0; i < AROUND.length; i++) {
      const [ux, uy] = AROUND[i];
      const x = m.x + ux * (m.w + 2 + far + w / 2); const y = m.y + uy * (m.h + 2 + far + h / 2);
      const b = [x - w / 2, y - h / 2, x + w / 2, y + h / 2];
      if (free(b)) { done.push(b); m.label = { x: b[0], y: b[1], w, h, far: far > 0 }; return; }
    }
  }));
  return all;
}
/** The colours that stand on the picture, each with its word. */
export function legendOf(map) {
  const out = new Map();
  ((map.near && map.near.marks) || []).forEach((m) => { if (!out.has(m.trade)) out.set(m.trade, m.colour); });
  return [...out].map(([word, colour]) => ({ word, colour }));
}
