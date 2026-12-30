// "Add an electric riser" on the sleeve drawing (src/components/SleeveRisers.jsx): where a tap is on the plan, how far that is from the grid lines, and the
// words. Backend: lib/plan_sleeve_added.py. The places are points of the architect's plan (72 to the inch of paper, y down); `ppi` of them are one real inch.

const FRACTION = { 0.25: '1/4', 0.5: '1/2', 0.75: '3/4' };
/** 4'-6 1/2" of real inches, to the quarter inch. */
export function feetWords(inches) {
  const q = Math.round(Math.abs(Number(inches) || 0) * 4) / 4;
  const feet = Math.floor(q / 12);
  const rest = q - feet * 12;
  const whole = Math.floor(rest);
  const part = FRACTION[rest - whole] || '';
  return `${feet}'-${whole || !part ? whole : ''}${whole && part ? ' ' : ''}${part}"`;
}
/** What a person types in one box: 6, 6.5, 6 1/2, 1/2. null when it is no number. */
export function numberOf(typed) {
  const t = String(typed == null ? '' : typed).trim().replace(/['"]/g, '');
  const m = t.match(/^(?:(\d+(?:\.\d+)?)|(?:(\d+)[ -]+)?(\d+)\/(\d+))$/);
  if (!m) return null;
  if (m[1] !== undefined) return Number(m[1]);
  return Number(m[4]) ? Number(m[2] || 0) + Number(m[3]) / Number(m[4]) : null;
}
/** Feet and inches typed in two boxes -> inches; an empty box is 0, both empty or a word is null. */
export function inchesOf(feet, inches) {
  const empty = (v) => !String(v == null ? '' : v).trim();
  if (empty(feet) && empty(inches)) return null;
  const a = empty(feet) ? 0 : numberOf(feet);
  const b = empty(inches) ? 0 : numberOf(inches);
  return a == null || b == null ? null : a * 12 + b;
}
/** Inches -> what the two boxes show. */
export function boxesOf(inches) {
  const q = Math.round(Math.abs(Number(inches) || 0) * 4) / 4;
  const feet = Math.floor(q / 12);
  const rest = q - feet * 12; const whole = Math.floor(rest); const part = FRACTION[rest - whole] || '';
  return { feet: String(feet), inches: [whole || !part ? String(whole) : '', part].filter(Boolean).join(' ') };
}

// ── how far from the lines ───────────────────────────────────────────────────
const lineLength = (l) => Math.hypot(l.p2[0] - l.p1[0], l.p2[1] - l.p1[1]);
const crossDeg = (a, b) => { const d = Math.abs(((a - b) % 180) + 180) % 180; return Math.min(d, 180 - d); };
function crossing(a, b) {
  const [x0, y0] = a.p1; const [x1, y1] = a.p2; const [u0, v0] = b.p1; const [u1, v1] = b.p2;
  const d = (x1 - x0) * (v1 - v0) - (y1 - y0) * (u1 - u0);
  if (Math.abs(d) < 1e-9) return null;
  const s = ((u0 - x0) * (v1 - v0) - (v0 - y0) * (u1 - u0)) / d;
  const t = ((u0 - x0) * (y1 - y0) - (v0 - y0) * (x1 - x0)) / d;
  return { at: [x0 + (x1 - x0) * s, y0 + (y1 - y0) * s], s, t };
}
/** The two distances of a place: { x: { grid, side, inches, foot }, y } or null when the plan has no line to measure from there. */
export function distances(at, map) {
  const r = (map && map.rulers) || {};
  if (!at) return null;
  if (r.kind === 'zero') {
    const [zx, zy] = r.at_pt;
    const across = (at[0] - zx) / map.ppi; const down = (at[1] - zy) / map.ppi;
    return { x: { grid: 'X', side: across >= 0 ? 'right' : 'left', inches: Math.abs(across), foot: [zx, at[1]] }, y: { grid: 'Y', side: down <= 0 ? 'above' : 'below', inches: Math.abs(down), foot: [at[0], zy] } };
  }
  if (r.kind !== 'lines') return null;
  const near = {};
  r.lines.forEach((l) => {
    const n = lineLength(l);
    if (!n) return;
    const ux = (l.p2[0] - l.p1[0]) / n; const uy = (l.p2[1] - l.p1[1]) / n;
    const s = (at[0] - l.p1[0]) * ux + (at[1] - l.p1[1]) * uy;
    if (s < -r.past_pt || s > n + r.past_pt) return;
    const off = Math.abs((at[0] - l.p1[0]) * uy - (at[1] - l.p1[1]) * ux);
    if (!near[l.family] || off < near[l.family].off) near[l.family] = { off, l, foot: [l.p1[0] + ux * s, l.p1[1] + uy * s] };
  });
  const all = Object.values(near);
  let best = null;
  all.forEach((a, i) => all.slice(i + 1).forEach((b) => {
    if (crossDeg(a.l.angle, b.l.angle) < 30) return;
    const far = Math.max(a.off, b.off);
    if (!best || far < best.far || (far === best.far && a.off + b.off < best.sum)) best = { far, sum: a.off + b.off, a, b };
  }));
  if (!best) return null;
  const [up, flat] = crossDeg(best.a.l.angle, 90) <= crossDeg(best.b.l.angle, 90) ? [best.a, best.b] : [best.b, best.a];
  return { x: { grid: up.l.name, side: at[0] >= up.foot[0] ? 'right' : 'left', inches: up.off / map.ppi, foot: up.foot },
    y: { grid: flat.l.name, side: at[1] >= flat.foot[1] ? 'below' : 'above', inches: flat.off / map.ppi, foot: flat.foot } };
}
/** The place that is so far from the same two lines: `d` as `distances` gave it, with other inches. null when there is none. */
export function placeAt(d, map) {
  const r = map.rulers;
  if (r.kind === 'zero') {
    return [r.at_pt[0] + (d.x.side === 'right' ? 1 : -1) * d.x.inches * map.ppi, r.at_pt[1] + (d.y.side === 'below' ? 1 : -1) * d.y.inches * map.ppi];
  }
  const aside = (one, sign) => {
    const l = r.lines.find((q) => q.name === one.grid);
    if (!l) return null;
    const n = lineLength(l);
    let nx = (l.p2[1] - l.p1[1]) / n; let ny = -(l.p2[0] - l.p1[0]) / n;
    if (nx * sign[0] + ny * sign[1] < 0) { nx = -nx; ny = -ny; }
    const k = one.inches * map.ppi;
    return { p1: [l.p1[0] + nx * k, l.p1[1] + ny * k], p2: [l.p2[0] + nx * k, l.p2[1] + ny * k] };
  };
  const a = aside(d.x, [d.x.side === 'right' ? 1 : -1, 0]);
  const b = aside(d.y, [0, d.y.side === 'below' ? 1 : -1]);
  const c = a && b && crossing(a, b);
  return c ? c.at : null;
}
/** "right of grid line 4", or the engineer's own X and Y where the plan is measured from one zero point. */
export function fromWords(one, map) {
  if (map.rulers.kind === 'zero') {
    return `${one.grid}: ${one.side} of the zero point`.replace('above of', 'up from').replace('below of', 'down from');
  }
  return `${{ right: 'to the right of', left: 'to the left of', above: 'above', below: 'below' }[one.side]} grid line ${one.grid}`;
}

// ── the picture ──────────────────────────────────────────────────────────────
export const ZOOMS = [1, 5, 12];
/** Where the picture lies in its window: `zoom` times as large as when all of it shows, `mid` (a place of the plan) in the middle, never past its edge. */
export function windowOf(map, zoom, mid, wide, high) {
  const fit = Math.min(wide / map.width, high / map.height);
  const k = fit * zoom;
  const w = map.width * k; const h = map.height * k;
  const clamp = (v, size, room) => (size <= room ? (room - size) / 2 : Math.min(0, Math.max(room - size, v)));
  const dot = mid ? [(mid[0] - map.corner_pt[0]) / map.pt_per_dot, (mid[1] - map.corner_pt[1]) / map.pt_per_dot] : [map.width / 2, map.height / 2];
  return { k, w, h, left: clamp(wide / 2 - dot[0] * k, w, wide), top: clamp(high / 2 - dot[1] * k, h, high) };
}
/** A tap in the window -> the place on the plan, or null beside the plan. */
export function placeOfTap(map, win, x, y) {
  const at = [map.corner_pt[0] + ((x - win.left) / win.k) * map.pt_per_dot, map.corner_pt[1] + ((y - win.top) / win.k) * map.pt_per_dot];
  return onPlan(at, map) ? at : null;
}
/** A place on the plan -> where it is in the window. */
export function inWindow(map, win, at) {
  return [win.left + ((at[0] - map.corner_pt[0]) / map.pt_per_dot) * win.k, win.top + ((at[1] - map.corner_pt[1]) / map.pt_per_dot) * win.k];
}
export const onPlan = (at, map) => !!at && at[0] >= 0 && at[1] >= 0 && at[0] <= map.page_pt[0] && at[1] <= map.page_pt[1];
/** Moved by real inches: right and down are more. It stays on the plan. */
export function nudged(at, map, right, down) {
  const to = [at[0] + right * map.ppi, at[1] + down * map.ppi];
  return onPlan(to, map) ? to : at;
}

// ── the words ────────────────────────────────────────────────────────────────
export const SIZES = [1, 1.5, 2, 2.5, 3, 4, 5, 6];
export const MOST = 12;
export function sizeWords(v) {
  if (!v) return 'Size to confirm';
  const whole = Math.floor(v); const part = FRACTION[v - whole] || '';
  return `${whole || ''}${whole && part ? ' ' : ''}${part} ${v <= 1 ? 'inch' : 'inches'}`;
}
const TRADES = { electric: 'Electric', fire_alarm: 'Fire alarm', low_voltage: 'Low voltage', refrigerant: 'Refrigerant pipe', other: 'Something else' };
export const tradeOptions = () => Object.keys(TRADES).map((key) => ({ key, label: TRADES[key] }));
/** What stands on the screen about electric, on every floor: the title, never missing where the server speaks of it. */
export function electricTitle(e) {
  if (!e) return '';
  if (e.placed) return `${e.placed} electric ${e.placed === 1 ? 'riser' : 'risers'} put in by a person, not from a drawing`;
  return 'Electric risers are not in this drawing';
}
/** One added riser in the list. */
export function riserLine(r) {
  const pipes = r.size_in ? `${r.count === 1 ? 'one pipe' : `${r.count} pipes`} of ${sizeWords(r.size_in)}` : `${r.count > 1 ? `${r.count} pipes, ` : ''}size to confirm`;
  return `${[pipes, r.hole === 'to confirm' ? 'hole to confirm' : /^\d+ holes/.test(r.hole) ? r.hole : `hole ${r.hole}`, r.x, r.y].filter(Boolean).join(', ')}. Through ${r.floors_text}. Put in by ${r.by || 'a person'}.`;
}
/** The places the architect names for electric that a riser can start at: those nobody said No to, a Yes first. */
export function startPlaces(e) {
  return ((e && e.rooms) || []).filter((r) => r.answer !== 'no' && r.at_pt).sort((a, b) => (b.answer === 'yes') - (a.answer === 'yes'));
}
/** What is still missing before it can be saved, in words; '' when nothing is. */
export function missingWords({ at, trade, what }) {
  if (!at) return 'Tap its place on the plan first.';
  return trade === 'other' && !String(what || '').trim() ? 'Write what goes through the hole.' : '';
}
/** What is sent. `floors`: the keys from low to high as the list has them. */
export function riserBody(s, map, floor) {
  const all = !s.many;
  return { trade: s.trade, what: s.trade === 'other' ? String(s.what || '').trim() : null, size_in: s.size || null, count: s.count, way: s.way, at: s.moved ? s.at.map((v) => Math.round(v * 100) / 100) : null, shown: map.shown,
    first: all ? floor : s.first, last: all ? floor : s.last, only_here: !!s.onlyHere, ...(s.seen ? { seen: s.seen } : {}) };
}
/** A name of its own for a new riser, made here: the same tap sent twice is one riser. */
export function newId(now, random) {
  return `r-${Number(now).toString(36)}-${Math.floor(random * 1e12).toString(36)}`;
}
