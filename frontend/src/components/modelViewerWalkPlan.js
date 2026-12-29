/**
 * THE SMALL PLAN IN THE CORNER OF THE WALK. Pure numbers, and a picture made of them on a canvas that is handed in: where the floor is, its
 * walls, its stairs, and how a place in feet becomes a place on the little plan and back.
 */
import { rowOf, colOf } from './modelViewerWalkGrid';
import { floorAt } from './modelViewerWalkWorld';

/** The ground a floor covers, in feet, with a little air round it. */
export function boundsOn(world, i, air = 2) {
  const f = floorAt(world, i); const g = world.grid;
  let c0 = g.w; let c1 = 0; let r0 = g.h; let r1 = 0;
  for (let r = 0; r < g.h; r++) for (let c = 0; c < g.w; c++) if (f.field[r * g.w + c] > 0) { if (c < c0) c0 = c; if (c > c1) c1 = c; if (r < r0) r0 = r; if (r > r1) r1 = r; }
  if (c1 < c0) { c0 = 0; c1 = g.w - 1; r0 = 0; r1 = g.h - 1; }
  return { x0: g.x0 + c0 * g.c - air, x1: g.x0 + c1 * g.c + air, z0: g.z0 + r0 * g.c - air, z1: g.z0 + r1 * g.c + air };
}

/** How a floor lies in a frame of w by h dots: { k, ox, oy }; dots = feet * k + o. */
export function fitPlan(b, w, h) {
  const k = Math.min(w / (b.x1 - b.x0), h / (b.z1 - b.z0));
  return { k, ox: w / 2 - ((b.x0 + b.x1) / 2) * k, oy: h / 2 - ((b.z0 + b.z1) / 2) * k };
}
export const toDots = (p, x, z) => ({ x: x * p.k + p.ox, y: z * p.k + p.oy });
export const toFeet = (p, x, y) => ({ x: (x - p.ox) / p.k, z: (y - p.oy) / p.k });

/** The names that fit on the big plan without lying on each other: [{ text, x, y }] in dots. */
export function namesOn(names, p, w, h, wide = (t) => t.length * 9) {
  const put = [];
  for (const n of [...names].sort((a, b) => a.text.length - b.text.length)) {
    const q = toDots(p, n.x, n.z); const half = wide(n.text) / 2 + 3;
    if (q.x - half < 0 || q.x + half > w || q.y < 12 || q.y > h - 12) continue;
    if (put.some((o) => Math.abs(o.x - q.x) < o.half + half && Math.abs(o.y - q.y) < 20)) continue;
    put.push({ text: n.text, x: q.x, y: q.y, half });
  }
  return put;
}

/** Draws a floor: its ground, its walls, its stairs. `ink` { ground, wall, stair }. One dot of the picture is one square of the grid. */
export function planImage(world, i, canvas, ink) {
  const f = floorAt(world, i); const g = world.grid;
  canvas.width = g.w; canvas.height = g.h;
  const c = canvas.getContext('2d'); const img = c.createImageData(g.w, g.h); const d = img.data;
  const rgb = (hex) => { const n = parseInt(hex.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
  const G = rgb(ink.ground); const W = rgb(ink.wall); const S = rgb(ink.stair);
  const stair = new Uint8Array(g.w * g.h);
  for (const m of f.mouths) for (const h of m.stair.holes) for (let r = rowOf(g, h.z0); r <= rowOf(g, h.z1); r++) for (let x = colOf(g, h.x0); x <= colOf(g, h.x1); x++) stair[r * g.w + x] = 1;
  for (let k = 0; k < stair.length; k++) {
    // walls a little stronger than they are, or they would be gone at this size
    const q = f.wallFar[k] < g.c * 1.2 && f.field[k] > -1 ? W : stair[k] ? S : f.field[k] > 0 ? G : null;
    if (!q) continue;
    d[k * 4] = q[0]; d[k * 4 + 1] = q[1]; d[k * 4 + 2] = q[2]; d[k * 4 + 3] = 255;
  }
  c.putImageData(img, 0, 0);
  return canvas;
}

/** Puts that picture into a frame. */
export function drawPlan(ctx, image, world, p, w, h) {
  const g = world.grid;
  ctx.clearRect(0, 0, w, h);
  ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = 'high';
  const a = toDots(p, g.x0 - g.c / 2, g.z0 - g.c / 2);
  ctx.drawImage(image, a.x, a.y, g.w * g.c * p.k, g.h * g.c * p.k);
}
