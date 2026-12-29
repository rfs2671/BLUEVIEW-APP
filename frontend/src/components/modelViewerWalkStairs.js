/**
 * A STAIR THAT CAN BE WALKED, FROM WHAT THE PLAN DRAWS OF IT. Pure: no 3D library, no React.
 *
 * The model carries a stair between two floors only when the drawings prove it on both. Of such a stair the file holds the outline
 * of its flights and the tread lines. From those come here:
 *   the flights   one for every outline, or one for every row of tread lines when an outline holds several side by side
 *   the line      the flights joined end to end, with a landing between them, in the only order that joins them closely
 *   the steps     one riser at every tread line that was read; all risers equally high, so that they meet both slabs
 * WHICH WAY IT GOES UP is taken from the UP and DN the two plans print, where they prove it (`way_up` in the file; backend/lib/plan_stair_direction.py;
 * saidOf below). Where they say nothing one way is chosen (`ends` below tells which end of it can be walked up to), the same way on every
 * floor, and the walk says that it was not read. A stair that is only a printed name has no outline: no steps are made for it.
 */

export const RISE_FT = 0.6;          // about how high a riser is where no tread lines were read
export const LAND_FT = 4;            // the deepest landing that is drawn between two flights
const JOIN_FT = 7;                   // flights farther apart than this are not joined

/** The flat shapes of a part seen from above: every patch of touching up-facing triangles, as a box { x0, z0, x1, z1 } and six numbers a triangle. */
export function patchesOf(part) {
  const { pos, idx } = part; const from = (part.from || 0) * 3; const to = part.to == null ? idx.length : part.to * 3;
  const own = new Map(); const list = [];
  for (let k = from; k < to; k += 3) {
    const a = idx[k] * 3; const b = idx[k + 1] * 3; const c = idx[k + 2] * 3;
    const ux = pos[b] - pos[a]; const uy = pos[b + 1] - pos[a + 1]; const uz = pos[b + 2] - pos[a + 2];
    const vx = pos[c] - pos[a]; const vy = pos[c + 1] - pos[a + 1]; const vz = pos[c + 2] - pos[a + 2];
    const nx = uy * vz - uz * vy; const ny = uz * vx - ux * vz; const nz = ux * vy - uy * vx;
    if (ny <= 0 || ny * ny < 0.5 * (nx * nx + ny * ny + nz * nz) || ny < 1e-7) continue;
    let g = own.get(idx[k]) || own.get(idx[k + 1]) || own.get(idx[k + 2]);
    if (!g) { g = { x0: Infinity, z0: Infinity, x1: -Infinity, z1: -Infinity, tris: [] }; list.push(g); }
    for (const v of [a, b, c]) {
      own.set(v / 3, g);
      g.x0 = Math.min(g.x0, pos[v]); g.x1 = Math.max(g.x1, pos[v]); g.z0 = Math.min(g.z0, pos[v + 2]); g.z1 = Math.max(g.z1, pos[v + 2]);
    }
    g.tris.push(pos[a], pos[a + 2], pos[b], pos[b + 2], pos[c], pos[c + 2]);
  }
  // the underside of a part lies in the same place as its top: once is enough
  const same = (a, b) => Math.abs(a.x0 - b.x0) + Math.abs(a.x1 - b.x1) + Math.abs(a.z0 - b.z0) + Math.abs(a.z1 - b.z1) < 0.02 && a.tris.length === b.tris.length;
  return list.filter((g, i) => !list.slice(0, i).some((q) => same(q, g)));
}

const mid = (list) => { const s = [...list].sort((a, b) => a - b); return s.length ? s[Math.floor(s.length / 2)] : 0; };

/** The flights of one outline: { along: 'x' | 'z', a, b (its two ends), lo, hi (its two sides), lines: [where each tread line is] }. */
function flightsOf(rect, lines) {
  const mine = lines.filter((t) => { const x = (t.x0 + t.x1) / 2; const z = (t.z0 + t.z1) / 2; return x > rect.x0 - 0.2 && x < rect.x1 + 0.2 && z > rect.z0 - 0.2 && z < rect.z1 + 0.2; });
  const across = mine.filter((t) => t.x1 - t.x0 >= t.z1 - t.z0).length;      // lines that lie along x are climbed along z
  const wide = rect.x1 - rect.x0; const deep = rect.z1 - rect.z0;
  const along = mine.length ? (across * 2 >= mine.length ? 'z' : 'x') : wide >= deep ? 'x' : 'z';
  const own = mine.filter((t) => (t.x1 - t.x0 >= t.z1 - t.z0) === (along === 'z'))
    .map((t) => (along === 'z' ? { at: (t.z0 + t.z1) / 2, lo: t.x0, hi: t.x1 } : { at: (t.x0 + t.x1) / 2, lo: t.z0, hi: t.z1 }));
  const lo = along === 'z' ? rect.x0 : rect.z0; const hi = along === 'z' ? rect.x1 : rect.z1;
  const a = along === 'z' ? rect.z0 : rect.x0; const b = along === 'z' ? rect.z1 : rect.x1;
  // rows of lines side by side in one outline are flights of their own
  const rows = [];
  for (const t of own.sort((p, q) => (p.lo + p.hi) - (q.lo + q.hi))) {
    const c = (t.lo + t.hi) / 2; const last = rows[rows.length - 1];
    if (last && c < last.hi - 0.15 * (last.hi - last.lo)) { last.lines.push(t.at); last.lo = Math.min(last.lo, t.lo); last.hi = Math.max(last.hi, t.hi); } else rows.push({ lo: t.lo, hi: t.hi, lines: [t.at] });
  }
  const tidy = (list) => { const s = [...list].sort((p, q) => p - q); return s.filter((v, i) => !i || v - s[i - 1] > 0.3); };
  const good = rows.filter((r) => r.lines.length >= 3);
  if (good.length > 1) return good.map((r) => { const l = tidy(r.lines); return { along, a: l[0], b: l[l.length - 1], lo: r.lo, hi: r.hi, lines: l }; });
  return [{ along, a, b, lo, hi, lines: tidy(own.map((t) => t.at)) }];
}

const endOf = (f, e) => { const at = e ? f.b : f.a; const m = (f.lo + f.hi) / 2; return f.along === 'z' ? { x: m, z: at } : { x: at, z: m }; };
const edgeOf = (f, e) => { const at = e ? f.b : f.a; return f.along === 'z' ? { x0: f.lo, x1: f.hi, z0: at, z1: at } : { x0: at, x1: at, z0: f.lo, z1: f.hi }; };
const gap = (p, q) => Math.hypot(Math.max(0, p.x0 - q.x1, q.x0 - p.x1), Math.max(0, p.z0 - q.z1, q.z0 - p.z1));

/**
 * What the plans print of the way up, on these flights: { first, last } each { f, up } or undefined; null when they print nothing here, or two things.
 * `said` [[x, z, dx, dz, end]]: a spot on a flight, the way it climbs, and which flight it is: 0 the one that starts at the lower floor, 1 the one that
 * ends at the upper floor. A stair that turns back can turn at either end: the way alone does not tell where it starts.
 */
export function saidOf(flights, said) {
  const out = {};
  for (const [x, z, dx, dz, end] of said || []) {
    let f = null; let off = 0.5;
    for (const q of flights) {
      const [s, m] = q.along === 'z' ? [z, x] : [x, z];
      const d = Math.max(q.a - s, s - q.b, q.lo - m, m - q.hi, 0);
      if (d < off) { f = q; off = d; }
    }
    const k = f ? (f.along === 'z' ? dz : dx) : 0;
    if (Math.abs(k) < 0.5) return null;
    const which = end ? 'last' : 'first'; const up = k > 0;
    if (out[which] && (out[which].f !== f || out[which].up !== up)) return null;
    out[which] = { f, up };
  }
  return out.first || out.last ? out : null;
}

/** The flights in the order, and each the way round, that joins them most closely: [{ f, up }] (`up` true = from end a to end b), or null. `ask` as saidOf. */
export function joinFlights(flights, ask = null) {
  const fits = (which, f, up) => !ask || !ask[which] || (ask[which].f === f && ask[which].up === up);
  if (flights.length === 1) { const up = [true, false].find((q) => fits('first', flights[0], q) && fits('last', flights[0], q)); return up == null ? null : [{ f: flights[0], up }]; }
  if (flights.length > 5) return null;
  let best = null; let bestCost = Infinity;
  const go = (left, line, cost) => {
    if (cost >= bestCost) return;
    if (!left.length) { best = line; bestCost = cost; return; }
    for (const f of left) for (const up of [true, false]) {
      if ((!line.length && !fits('first', f, up)) || (left.length === 1 && !fits('last', f, up))) continue;
      let more = 0;
      if (line.length) {
        const p = line[line.length - 1];
        const A = endOf(p.f, p.up); const B = endOf(f, !up);
        if (gap(edgeOf(p.f, p.up), edgeOf(f, !up)) > JOIN_FT) continue;
        more = Math.hypot(A.x - B.x, A.z - B.z);
      }
      go(left.filter((q) => q !== f), [...line, { f, up }], cost + more);
    }
  };
  go(flights, [], 0);
  return best;
}

/** The ground of the landing between the end of one flight and the start of the next. */
function landing(p, q) {
  const A = edgeOf(p.f, p.up); const B = edgeOf(q.f, !q.up);
  const r = { x0: Math.min(A.x0, B.x0), x1: Math.max(A.x1, B.x1), z0: Math.min(A.z0, B.z0), z1: Math.max(A.z1, B.z1) };
  if (p.f.along === q.f.along && p.up !== q.up) {     // it turns back on itself: the landing lies past the ends
    const deep = Math.min(LAND_FT, Math.max(2.5, p.f.hi - p.f.lo));
    const out = p.up ? 1 : -1;
    if (p.f.along === 'z') { if (out > 0) r.z1 = Math.max(r.z1, r.z0 + deep); else r.z0 = Math.min(r.z0, r.z1 - deep); } else if (out > 0) r.x1 = Math.max(r.x1, r.x0 + deep); else r.x0 = Math.min(r.x0, r.x1 - deep);
  }
  return r;
}

/**
 * One storey of a stair, made ready to walk. `rects` the outlines, `lines` the tread lines (boxes), y0 and y1 the two slabs, `flip` to go up the
 * other way; `said` what the plans print of the way up (saidOf), and then `flip` counts for nothing. Returns null when the flights do not join (or
 * not so), else
 *   steps     [{ along, up, lo, hi, s0, s1, top, soffit0, soffit1 }]  a step: from s0 to s1 along, its top, and its slanting underside
 *   lands     [{ x0, z0, x1, z1, y }]     holes  every box of ground the stair takes
 *   way       { x, z, y, s: Float32Array }: the line a person walks, from the lower slab to the upper one, s feet along it
 *   ends      [lower, upper]: { x, z, ix, iz (which way the stair lies from there), half (half its width) }
 */
export function makeRun(rects, lines, y0, y1, flip = false, said = null) {
  const flights = rects.flatMap((r) => flightsOf(r, lines));
  if (!flights.length || !(y1 > y0)) return null;
  const ask = said ? saidOf(flights, said) : null;
  if (said && !ask) return null;
  let line = joinFlights(flights, ask);
  if (!line) return null;
  if (flip && !ask) line = line.map((q) => ({ f: q.f, up: !q.up })).reverse();
  const run = flights.reduce((n, f) => n + (f.b - f.a), 0);
  const read = flights.reduce((n, f) => n + f.lines.length, 0);
  const lined = flights.every((f) => f.lines.length >= 2) && (y1 - y0) / read < 1.2;
  const wanted = Math.max(2, Math.round((y1 - y0) / RISE_FT));
  const plan = line.map(({ f, up }) => {
    let at = f.lines;
    if (!lined) { const n = Math.max(1, Math.round((wanted * (f.b - f.a)) / run)); at = Array.from({ length: n }, (_, i) => f.a + ((f.b - f.a) * i) / Math.max(1, n - 1)); }
    return { f, up, at: up ? at : [...at].reverse() };
  });
  const risers = plan.reduce((n, q) => n + q.at.length, 0);
  const rise = (y1 - y0) / risers;
  const steps = []; const lands = []; const holes = []; const pts = [];
  const put = (f, at, y, m) => { const p = f.along === 'z' ? { x: m, z: at, y } : { x: at, z: m, y }; const l = pts[pts.length - 1]; if (!l || Math.hypot(l.x - p.x, l.z - p.z) > 1e-4) pts.push(p); };
  let y = y0;
  plan.forEach(({ f, up, at }, i) => {
    const m = (f.lo + f.hi) / 2; const k = up ? 1 : -1;
    const first = up ? f.a : f.b; const last = up ? f.b : f.a;
    const tread = mid(at.slice(1).map((v, q) => Math.abs(v - at[q]))) || 0.9;
    holes.push(f.along === 'z' ? { x0: f.lo, x1: f.hi, z0: f.a, z1: f.b } : { x0: f.a, x1: f.b, z0: f.lo, z1: f.hi });
    put(f, first, y, m);
    if (Math.abs(at[0] - first) > tread) put(f, at[0] - (k * tread) / 2, y, m);
    at.forEach((v, q) => {
      const end = q + 1 < at.length ? at[q + 1] : last;
      const top = y + (q + 1) * rise;
      steps.push({ along: f.along, up, lo: f.lo, hi: f.hi, s0: v, s1: end, top, rise, first: q === 0 });
      put(f, v, top - rise / 2, m);
      if (q + 1 < at.length && Math.abs(end - v) > tread * 1.6) { put(f, v + (k * tread) / 2, top, m); put(f, end - (k * tread) / 2, top, m); }
    });
    y += at.length * rise;
    put(f, last, y, m);
    if (pts.length && Math.abs(pts[pts.length - 1].y - y) > 1e-6) pts[pts.length - 1].y = y;
    if (i + 1 < plan.length) {
      const r = landing(plan[i], plan[i + 1]);
      if (r.x1 - r.x0 > 0.05 && r.z1 - r.z0 > 0.05) {
        lands.push({ ...r, y, rise }); holes.push(r);
        const cx = (r.x0 + r.x1) / 2; const cz = (r.z0 + r.z1) / 2;
        const nf = plan[i + 1].f;
        if (f.along === nf.along && plan[i].up !== plan[i + 1].up) {      // round the turn: across the landing's middle
          const nm = (nf.lo + nf.hi) / 2;
          if (f.along === 'z') pts.push({ x: m, z: cz, y }, { x: nm, z: cz, y }); else pts.push({ x: cx, z: m, y }, { x: cx, z: nm, y });
        } else pts.push(f.along === 'z' ? { x: m, z: nf.along === 'x' ? (nf.lo + nf.hi) / 2 : cz, y } : { x: nf.along === 'z' ? (nf.lo + nf.hi) / 2 : cx, z: m, y });
      }
    }
  });
  const a = plan[0]; const b = plan[plan.length - 1];
  const way = smoothWay(pts, plan.length > 1);
  const n = way.s.length - 1;
  way.y[0] = y0; way.y[n] = y1;
  const A = endOf(a.f, !a.up); const B = endOf(b.f, b.up);
  const dirA = a.up ? 1 : -1; const dirB = b.up ? -1 : 1;
  return {
    steps, lands, holes, way, risers, rise, lined, flights: plan.length, y0, y1,
    ends: [
      { ...A, ix: a.f.along === 'x' ? dirA : 0, iz: a.f.along === 'z' ? dirA : 0, half: (a.f.hi - a.f.lo) / 2 },
      { ...B, ix: b.f.along === 'x' ? dirB : 0, iz: b.f.along === 'z' ? dirB : 0, half: (b.f.hi - b.f.lo) / 2 },
    ],
  };
}

/** The corners as an even line of points a quarter of a foot apart, rounded where it turns. */
function smoothWay(pts, turns) {
  const len = [0];
  for (let i = 1; i < pts.length; i++) len.push(len[i - 1] + Math.hypot(pts[i].x - pts[i - 1].x, pts[i].z - pts[i - 1].z));
  const all = len[len.length - 1]; const n = Math.max(2, Math.ceil(all / 0.25)) + 1;
  const x = new Float32Array(n); const z = new Float32Array(n); const y = new Float32Array(n); const s = new Float32Array(n);
  let k = 0;
  for (let i = 0; i < n; i++) {
    const at = (all * i) / (n - 1);
    while (k < pts.length - 2 && len[k + 1] < at) k++;
    const q = len[k + 1] > len[k] ? (at - len[k]) / (len[k + 1] - len[k]) : 0;
    x[i] = pts[k].x + (pts[k + 1].x - pts[k].x) * q; z[i] = pts[k].z + (pts[k + 1].z - pts[k].z) * q; y[i] = pts[k].y + (pts[k + 1].y - pts[k].y) * q;
  }
  const soft = (list, by, times) => {
    for (let t = 0; t < times; t++) {
      const was = Float32Array.from(list);
      for (let i = 1; i < n - 1; i++) { let m = 0; let c = 0; const r = Math.min(by, i, n - 1 - i); for (let q = -r; q <= r; q++) { m += was[i + q]; c++; } list[i] = m / c; }
    }
  };
  if (turns) { soft(x, 4, 2); soft(z, 4, 2); }
  soft(y, 3, 2);
  for (let i = 1; i < n; i++) s[i] = s[i - 1] + Math.hypot(x[i] - x[i - 1], z[i] - z[i - 1]);
  return { x, z, y, s };
}

/** Where the walking line is `at` feet along: leaves { x, z, y, tx, tz } (tx, tz which way it goes, up) in `out`. */
export function onWay(way, at, out) {
  const { s, x, z, y } = way; const n = s.length - 1;
  let lo = 0; let hi = n;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (s[m] <= at) lo = m; else hi = m; }
  const d = s[hi] - s[lo] || 1e-6;
  const tx = (x[hi] - x[lo]) / d; const tz = (z[hi] - z[lo]) / d;
  const past = at < 0 ? at : at > s[n] ? at - s[n] : 0;               // before its first and past its last point the line goes straight on, level
  const q = past ? (at < 0 ? 0 : 1) : (at - s[lo]) / d;
  out.x = x[lo] + (x[hi] - x[lo]) * q + tx * past; out.z = z[lo] + (z[hi] - z[lo]) * q + tz * past; out.y = y[lo] + (y[hi] - y[lo]) * q;
  const l = Math.hypot(tx, tz) || 1;
  out.tx = tx / l; out.tz = tz / l;
  return out;
}
