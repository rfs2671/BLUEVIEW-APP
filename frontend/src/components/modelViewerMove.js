/**
 * MOVING THE ZOOMED PICTURE. Pure: numbers in, numbers out.
 *
 * Two rules a hand can feel: what is under the fingers stays under them while they close, open and move; and the floor can never be lost,
 * because the middle of the picture never leaves it, and with the whole floor in the picture there is nowhere to go.
 */
const at = (a, b) => a.x * b.x + a.y * b.y + a.z * b.z;
const clamp = (v, m) => Math.min(Math.max(v, -m), m) + 0;

/**
 * How far the picture may be moved off the middle: `mv` in feet, `half` half the size of what is on show, `zoomK` how near the person is
 * (1 = all of it fits). `upToo` for the pulled-apart stack, which is taller than the picture.
 */
export function keepInside(mv, half, zoomK, upToo = false) {
  const k = Math.min(1, Math.max(0, (1 - zoomK) * 1.6));
  return { x: clamp(mv.x, half.x * k), y: upToo ? clamp(mv.y, half.y * k) : 0, z: clamp(mv.z, half.z * k) };
}

/**
 * Where the camera must look so that the place `g` is seen along `ray` (from the camera, one long), from `dist` back along `dir` (one long,
 * from what is looked at to the camera). `t` is where it looks now; it is only moved across the plane whose upright is `n`: the floor, or
 * for the stack the picture's own plane. Null when no such place is there.
 */
export function holdUnder(g, t, dir, dist, ray, n) {
  const down = at(ray, n);
  if (Math.abs(down) < 1e-6) return null;
  const s = ((g.x - t.x) * n.x + (g.y - t.y) * n.y + (g.z - t.z) * n.z - dist * at(dir, n)) / down;
  if (!(s > 0) || !Number.isFinite(s)) return null;
  return { x: g.x - ray.x * s - dir.x * dist, y: g.y - ray.y * s - dir.y * dist, z: g.z - ray.z * s - dir.z * dist };
}

/** One turn of the wheel, or one small slide of a trackpad's two fingers, as the part the distance is multiplied by. */
export function wheelStep(deltaY) {
  return Math.exp(Math.sign(deltaY) * Math.min(Math.abs(deltaY) * 0.01, 0.22));
}
