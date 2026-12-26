/**
 * WHERE THE NAMES ON THE PICTURE GO. Pure: places on the screen in, places for the tags out.
 *
 * A name is a tag with a dot on the place it names and a line between them. The rules a person can hold the picture to:
 *   no tag sits on another tag, on another tag's dot or line, or on anything standing on the picture (the floor's name, a card);
 *   when two cannot both be shown, the one that matters less is left out (and the viewer says how many are);
 *   while the building turns, a tag stays on the side it is on for as long as it fits there, so nothing jumps about.
 */

// Where a tag may hang, from its dot: the tag's middle, sideways (in tag widths) and up or down (in dots). Tried in this order.
const PLACES = [[0, -30], [0, 30], [0, -56], [0.62, -34], [-0.62, -34], [0.62, 34], [-0.62, 34], [0, 56], [0.75, 0, 1], [-0.75, 0, 1], [0, -84], [0.7, -66], [-0.7, -66]];
const DOT = 6;

const boxHit = (a, b, g) => a.l < b.r + g && b.l < a.r + g && a.t < b.b + g && b.t < a.b + g;
/** Does the line from (x0,y0) to (x1,y1) go through the box? */
function lineHits(x0, y0, x1, y1, b, g) {
  let t0 = 0; let t1 = 1;
  const dx = x1 - x0; const dy = y1 - y0;
  for (const [p, q] of [[-dx, x0 - (b.l - g)], [dx, b.r + g - x0], [-dy, y0 - (b.t - g)], [dy, b.b + g - y0]]) {
    if (Math.abs(p) < 1e-9) { if (q < 0) return false; continue; }
    const r = q / p;
    if (p < 0) { if (r > t1) return false; if (r > t0) t0 = r; } else { if (r < t0) return false; if (r < t1) t1 = r; }
  }
  return t0 <= t1;
}

/**
 * placeTags([{ id, ax, ay, w, h, rank }], { w, h, blocks: [{l,t,r,b}], was: Map(id -> place), max, gap })
 *   -> Map(id -> { x, y, place, lx, ly })   x, y the tag's top left; lx, ly where its line starts, on the tag's edge
 * Lower rank is placed first. A dot outside the picture or under a block has no tag.
 */
export function placeTags(items, { w, h, blocks = [], was = null, max = 60, gap = 5, edge = 4 } = {}) {
  const out = new Map();
  const kept = [];
  const list = (items || []).slice().sort((a, b) => a.rank - b.rank || (String(a.id) < String(b.id) ? -1 : 1));
  for (const it of list) {
    if (out.size >= max) break;
    if (it.ax < edge || it.ax > w - edge || it.ay < edge || it.ay > h - edge) continue;
    const dot = { l: it.ax - DOT, r: it.ax + DOT, t: it.ay - DOT, b: it.ay + DOT };
    if ((!it.force && blocks.some((b) => boxHit(dot, b, 0))) || kept.some((k) => boxHit(dot, k.box, 1) || boxHit(dot, k.dot, -3))) continue;   // hidden, or on the very spot of a kept one
    const old = was && was.has(it.id) ? was.get(it.id) : -1;
    const order = old >= 0 ? [old, ...PLACES.keys()] : [...PLACES.keys()];
    for (const n of order) {
      const [sx, sy, flat] = PLACES[n] || PLACES[0];
      const cx = Math.min(Math.max(it.ax + (flat ? Math.sign(sx) * (it.w / 2 + 16) : sx * it.w), it.w / 2 + edge), w - it.w / 2 - edge);
      const cy = it.ay + Math.sign(sy) * Math.max(0, Math.abs(sy) - 13 + it.h / 2);
      const box = { l: cx - it.w / 2, r: cx + it.w / 2, t: cy - it.h / 2, b: cy + it.h / 2 };
      if (box.t < edge || box.b > h - edge || boxHit(box, dot, 0)) continue;
      if (blocks.some((b) => boxHit(box, b, gap))) continue;
      const lx = Math.min(Math.max(it.ax, box.l + 6), box.r - 6);
      const ly = it.ay < box.t ? box.t : it.ay > box.b ? box.b : cy;
      const px = ly === cy ? (it.ax < box.l ? box.l : box.r) : lx;
      if (kept.some((k) => boxHit(box, k.box, gap) || boxHit(box, k.dot, 2) || lineHits(k.px, k.py, k.ax, k.ay, box, 1) || lineHits(px, ly, it.ax, it.ay, k.box, 1))) continue;
      kept.push({ box, dot, px, py: ly, ax: it.ax, ay: it.ay });
      out.set(it.id, { x: box.l, y: box.t, place: n, lx: px, ly });
      break;
    }
    if (it.force && !out.has(it.id)) {
      // What was tapped is named even where nothing fits: right over its place, or under it at the top of the picture.
      const x = Math.min(Math.max(it.ax - it.w / 2, edge), w - it.w - edge);
      const up = it.ay - 17 - it.h >= edge;
      const y = up ? it.ay - 17 - it.h : it.ay + 17;
      const lx = Math.min(Math.max(it.ax, x + 6), x + it.w - 6); const ly = up ? y + it.h : y;
      kept.push({ box: { l: x, r: x + it.w, t: y, b: y + it.h }, dot, px: lx, py: ly, ax: it.ax, ay: it.ay });
      out.set(it.id, { x, y, place: 0, lx, ly });
    }
  }
  return out;
}

/**
 * placeTags, and when `fresh` more tries, each taken only when it names more stairs and homes (rank under 1000): one that forgets where the
 * names were, then some that put down first the ones that got no place (another's name was hanging over their spot). A stair (`must`) is
 * worth more than every home together: it is what a person looks for.
 */
export function bestTags(items, opt = {}, fresh = false) {
  const got = placeTags(items, opt);
  if (!fresh) return got;
  const homes = (items || []).filter((q) => q.rank < 1000);
  const worth = (q) => (q.must ? homes.length + 1 : 1);
  const n = (m) => homes.reduce((a, q) => a + (m.has(q.id) ? worth(q) : 0), 0);
  const all = homes.reduce((a, q) => a + worth(q), 0);
  if (n(got) === all) return got;
  let best = got;
  let last = opt.was && opt.was.size ? placeTags(items, { ...opt, was: null }) : got;
  const first = new Set();
  for (let i = 0; i < 4; i++) {
    if (n(last) > n(best)) best = last;
    const more = homes.filter((q) => !last.has(q.id) && !first.has(q.id));
    if (n(best) === all || !more.length) break;
    for (const q of more) first.add(q.id);
    last = placeTags(items.map((q) => (first.has(q.id) ? { ...q, rank: q.rank - (q.must ? 2000 : 1000) } : q)), { ...opt, was: null });
  }
  return best;
}

/**
 * The names as they were placed at `rest`, with an answer now lying over part of the picture: every name stays exactly where it was and those
 * under the answer are not shown. Only what was tapped (`force`) may get another place, and what stands in its way waits.
 */
export function keepTags(rest, items, opt = {}) {
  const blocks = (opt.blocks || []).filter((b) => !b.note);
  const size = new Map((items || []).map((q) => [q.id, q]));
  const boxOf = (id, p) => ({ l: p.x, r: p.x + size.get(id).w, t: p.y, b: p.y + size.get(id).h });
  const clear = (id, p) => { const q = size.get(id); const dot = { l: q.ax - DOT, r: q.ax + DOT, t: q.ay - DOT, b: q.ay + DOT }; return !blocks.some((b) => boxHit(boxOf(id, p), b, 0) || boxHit(dot, b, 0)); };
  const out = new Map([...rest].filter(([id, p]) => size.has(id) && clear(id, p)));
  const lit = (items || []).find((q) => q.force);
  if (!lit || out.has(lit.id)) return out;
  const p = placeTags([lit], { ...opt, blocks }).get(lit.id);
  if (!p) return out;
  const box = boxOf(lit.id, p);
  for (const [id, o] of [...out]) { const q = size.get(id); if (boxHit(boxOf(id, o), box, 2) || boxHit({ l: q.ax - DOT, r: q.ax + DOT, t: q.ay - DOT, b: q.ay + DOT }, box, 1)) out.delete(id); }
  out.set(lit.id, p);
  return out;
}

/**
 * What becomes of the names in this frame: 'keep' them where they were settled, let them 'follow' the picture, each on its own side, or
 * settle them 'anew'. As long as the picture stands as it did when they were settled (`pose` is `settled`) they are kept, also while
 * something on it glows or fades: a frame being drawn is not a picture that moves. Only names settled round an answer (`coveredThen`)
 * are settled again when that answer is gone.
 */
export function namesTurn({ pose, settled, rest, resting, hand, lit, covered, coveredThen }) {
  if (rest && pose === settled && !(coveredThen && !covered)) return 'keep';
  return resting && !hand && !lit ? 'anew' : 'follow';
}

const floorNo = (l) => { const m = /(\d+)/.exec(String(l == null ? '' : l)); return m ? Number(m[1]) : null; };
/**
 * WHICH FLOORS OF THE STACK ARE NAMED. `ys` where each floor's name would stand (its middle, in dots), bottom floor first. A name is
 * only ever put level with its own floor, never pushed up beside another one: when there is no room for all of them, the bottom
 * floor, the top floor and every 2nd, 5th or 10th floor are named. Returns the indexes to name.
 */
export function namedFloors(ys, floors, { gap = 36, top = -Infinity, bottom = Infinity } = {}) {
  const inside = (ys || []).map((y, i) => i).filter((i) => ys[i] >= top && ys[i] <= bottom);
  if (inside.length < 2) return inside;
  const first = inside[0]; const last = inside[inside.length - 1];
  const apart = (i, j) => Math.abs(ys[i] - ys[j]) >= gap;
  if (inside.every((i, k) => !k || apart(i, inside[k - 1]))) return inside;
  if (!apart(first, last)) return [last];
  for (const step of [2, 5, 10, 20, 50]) {
    const mid = inside.filter((i) => i !== first && i !== last && floorNo(floors[i]) != null && floorNo(floors[i]) % step === 0);
    if (mid.every((i, k) => !k || apart(i, mid[k - 1]))) return [first, ...mid.filter((i) => apart(i, first) && apart(i, last)), last];
  }
  return [first, last];
}

/**
 * WHERE EACH FLOOR'S NAME STANDS beside the stack: { at: Map(floor -> its middle), left: how many floors have no name, lead }. Every floor
 * is named when the picture is high enough for all the names. Where one stands more than half way to the next floor, `lead` is true: a
 * line goes from each name to its own floor. Only a tower too high for that has some floors without a name, as namedFloors chooses.
 * `top` and `bottom` are where names may stand, `high` the picture's whole height: a floor seen above or below the names' own room is on
 * the picture all the same, and is named (its line leads to it) or counted as left out.
 */
export function floorNames(ys, floors, { gap = 36, top = -Infinity, bottom = Infinity, high = null } = {}) {
  const inside = (ys || []).map((y, i) => i).filter((i) => (high == null ? ys[i] >= top && ys[i] <= bottom : ys[i] >= 0 && ys[i] <= high));
  const n = inside.length;
  if (n && (n - 1) * gap <= bottom - top) {
    // The nearest places that keep the names apart: neighbours that push each other settle around their common middle.
    const heap = [];
    inside.forEach((i, k) => {
      heap.push({ sum: -ys[i] - k * gap, n: 1 });
      for (let a = heap[heap.length - 2], b = heap[heap.length - 1]; a && a.sum / a.n > b.sum / b.n; a = heap[heap.length - 2], b = heap[heap.length - 1]) { a.sum += b.sum; a.n += b.n; heap.pop(); }
    });
    const at = new Map();
    for (const h of heap) for (let q = 0; q < h.n; q++) { const k = at.size; at.set(inside[k], -(Math.min(Math.max(h.sum / h.n, -bottom), -top - (n - 1) * gap) + k * gap)); }
    const room = (i) => Math.min(...[i - 1, i + 1].filter((j) => j >= 0 && j < ys.length).map((j) => Math.abs(ys[i] - ys[j])));
    return { at, left: 0, lead: !inside.every((i) => Math.abs(at.get(i) - ys[i]) <= room(i) * 0.42) };
  }
  const some = namedFloors(ys, floors, { gap, top, bottom });
  return { at: new Map(some.map((i) => [i, ys[i]])), left: n - some.length, lead: false };
}

/**
 * ON WHICH SIDE OF THE STACK THE FLOOR NAMES STAND. On the right they start under the tour button. Where the picture is too low for all of
 * them there, they stand on the left, which has its whole height; where it is too low for that too, 'some' of them stand on the right and
 * the viewer says that some do not fit. Decided from the picture's height `h` alone, so turning the building moves no name across.
 * `foot` what is kept free at the bottom (a tag or a note stands in the left corner). `widest` the widest of the topmost names, `free` what the
 * button leaves of the picture's width: on a narrow picture it reaches over to the left side, and a name must not run under it.
 */
const NAMES_UNDER = 76; const NAMES_FIRST = 18; const NAMES_END = 15;      // the highest name's middle: under the button, or at the top; and the lowest one's, from the bottom
export function namesSide(n, h, { gap = 27, foot = NAMES_END, widest = 0, free = Infinity } = {}) {
  const need = (n - 1) * gap;
  if (need <= h - NAMES_UNDER - NAMES_END) return 'right';
  return widest <= free && need <= h - NAMES_FIRST - Math.max(foot, NAMES_END) ? 'left' : 'some';
}
/** Is the place free where the picture says that some names do not fit? In the bottom left corner, `foot` dots up, `w` wide. */
export function noteFree(blocks, { w, h, foot }) {
  return !blocks.some((b) => b.l < w && b.b > h - foot - 31 && b.t < h - foot - 2);
}

/** From where to where on that side: { top, bottom }, for floorNames. */
export function namesRoom(side, h, { foot = NAMES_END } = {}) {
  return { top: side === 'left' ? NAMES_FIRST : NAMES_UNDER, bottom: h - (side === 'right' ? NAMES_END : Math.max(foot, NAMES_END)) };
}

/** "Stair 1", "Stairs 1 and 2", "Stairs 1, 2 and 3". */
export function stairsTag(nos) {
  const n = [...new Set(nos)].sort((a, b) => a - b);
  if (n.length < 2) return `Stair ${n[0]}`;
  return `Stairs ${n.slice(0, -1).join(', ')} and ${n[n.length - 1]}`;
}

/**
 * STAIRS THAT SHARE A SHAFT GET ONE TAG. `stairs` [{ no, box: {min,max} }] on one floor; two whose outlines lie over each other
 * by a third or more of the smaller one, or whose middles are within 5 feet, are one place. Returns [{ nos, x, y, z }].
 */
export function stairPlaces(stairs) {
  const groups = [];
  for (const s of stairs || []) {
    const b = s.box;
    const near = groups.find((g) => g.list.some((o) => {
      const w = Math.min(b.max.x, o.box.max.x) - Math.max(b.min.x, o.box.min.x);
      const d = Math.min(b.max.z, o.box.max.z) - Math.max(b.min.z, o.box.min.z);
      const area = (q) => (q.max.x - q.min.x) * (q.max.z - q.min.z);
      if (w > 0 && d > 0 && w * d >= 0.33 * Math.min(area(b), area(o.box))) return true;
      return Math.hypot((b.min.x + b.max.x - o.box.min.x - o.box.max.x) / 2, (b.min.z + b.max.z - o.box.min.z - o.box.max.z) / 2) < 5;
    }));
    if (near) near.list.push(s); else groups.push({ list: [s] });
  }
  return groups.map((g) => {
    const n = g.list.length;
    const mid = (k) => g.list.reduce((a, s) => a + (s.box.min[k] + s.box.max[k]) / 2, 0) / n;
    return { nos: [...new Set(g.list.map((s) => s.no))].sort((a, b) => a - b), x: mid('x'), y: Math.min(...g.list.map((s) => s.box.min.y)), z: mid('z') };
  });
}
