/**
 * ONE FLOOR, ONE SHAPE. The model file holds a part for every wall, door and window: thousands. Drawn one by one they would be
 * thousands of jobs for the graphics card, sixty times a second. Here the parts of a floor are written into one long shape, each
 * dot of it carrying the number of the paint it wears, so a floor costs the graphics card two jobs whatever is on it, and a
 * change of colour, theme or highlight changes a small table of paints and never the shape.
 *
 * Pure: numbers in, numbers out. No 3D library.
 */

/**
 * mergeParts([{ pos, nrm, idx, paint, high }]) -> { position, normal, paint, index, starts }
 *   normal  one signed byte a direction (127 = 1)       paint   four bytes a dot: paint number, 1 when `high`, 1 when it `hangs` (it throws no
 *           shadow on the floor), 2 when it also `rises` through the floors, and how thick a thin line is (`thin`, eighths of an inch from its middle; 0 = it is never drawn thicker)
 *   starts  the first triangle of each part, in order
 */
export function mergeParts(list) {
  let nv = 0; let ni = 0;
  for (const p of list) { nv += p.pos.length / 3; ni += p.idx.length; }
  const position = new Float32Array(nv * 3);
  const normal = new Int8Array(nv * 4);
  const paint = new Uint8Array(nv * 4);
  const index = nv > 65535 ? new Uint32Array(ni) : new Uint16Array(ni);
  const starts = new Array(list.length);
  let v = 0; let k = 0;
  for (let q = 0; q < list.length; q++) {
    const p = list[q];
    const n = p.pos.length / 3;
    position.set(p.pos, v * 3);
    for (let i = 0; i < n; i++) {
      const o = (v + i) * 4;
      normal[o] = Math.round(p.nrm[i * 3] * 127); normal[o + 1] = Math.round(p.nrm[i * 3 + 1] * 127); normal[o + 2] = Math.round(p.nrm[i * 3 + 2] * 127);
      paint[o] = p.paint; paint[o + 1] = p.high ? 1 : 0; paint[o + 2] = p.hangs ? (p.rises ? 2 : 1) : 0; paint[o + 3] = p.thin || 0;
    }
    starts[q] = k / 3;
    for (let i = 0; i < p.idx.length; i++) index[k++] = p.idx[i] + v;
    v += n;
  }
  return { position, normal, paint, index, starts };
}

/**
 * A LINE THAT CAN BE SEEN. A two-inch pipe is less than a dot wide on a picture of a whole floor, so thin lines are drawn at least so many dots thick:
 * every point of them is pushed out along its own direction (modelViewerStudio.js). For that the directions of one place must agree, or the
 * line would come apart at its edges: here the faces that meet in a point get one direction. `thin` is the line's own half thickness in feet.
 */
let table = new Int32Array(0); let same = new Int32Array(0); let spot = new Int32Array(0); let sum = new Float64Array(0);      // used again for the next line
export function roundLine(pos, nrm) {
  const n = pos.length / 3; const out = new Float32Array(nrm.length);
  let size = 16; while (size < n * 2) size *= 2;
  if (table.length < size) { table = new Int32Array(size); same = new Int32Array(size); spot = new Int32Array(size * 3); sum = new Float64Array(size * 3); }
  table.fill(0, 0, size);
  for (let i = 0; i < n; i++) {
    const x = Math.round(pos[i * 3] * 500); const y = Math.round(pos[i * 3 + 1] * 500); const z = Math.round(pos[i * 3 + 2] * 500);
    let h = (Math.imul(x, 73856093) ^ Math.imul(y, 19349663) ^ Math.imul(z, 83492791)); h = (h ^ (h >>> 15)) & (size - 1);
    let s = table[h] - 1;                                     // the first point of that place, if one was there before
    while (s >= 0 && (spot[s * 3] !== x || spot[s * 3 + 1] !== y || spot[s * 3 + 2] !== z)) { h = (h + 1) & (size - 1); s = table[h] - 1; }
    if (s < 0) { s = i; table[h] = i + 1; spot[i * 3] = x; spot[i * 3 + 1] = y; spot[i * 3 + 2] = z; sum[i * 3] = 0; sum[i * 3 + 1] = 0; sum[i * 3 + 2] = 0; }
    same[i] = s; sum[s * 3] += nrm[i * 3]; sum[s * 3 + 1] += nrm[i * 3 + 1]; sum[s * 3 + 2] += nrm[i * 3 + 2];
  }
  for (let i = 0; i < n; i++) {
    const s = same[i] * 3; const len = Math.hypot(sum[s], sum[s + 1], sum[s + 2]);
    for (let k = 0; k < 3; k++) out[i * 3 + k] = len > 1e-6 ? sum[s + k] / len : nrm[i * 3 + k];
  }
  return out;
}

/**
 * WHICH PART A FINGER IS ON. `o` where the eye is, `d` which way it looks (unit), in the floor's own feet; `parts` the parts that
 * can be hit [{ box: {min,max}, high, mesh, from, to }] with their triangles `from`..`to` in `mesh` { position, index }; `cut` the
 * height everything is cut at (Infinity = full height), or says it for a part (cut(part); -Infinity = it is not on show). What is cut away cannot be hit. Boxes are asked first and triangles only
 * of the boxes the look goes through, so a tap costs next to nothing. Returns { part, t } (t = feet from the eye) or null.
 */
export function pickPart(o, d, parts, limit = Infinity) {
  let best = null; let bestT = Infinity;
  const inv = { x: 1 / d.x, y: 1 / d.y, z: 1 / d.z };
  for (const p of parts) {
    const cut = typeof limit === 'function' ? limit(p) : limit;
    if (cut < p.box.min.y - 1 || (p.high && cut < p.box.max.y)) continue;
    const top = Math.min(p.box.max.y, cut);
    const E = 1e-4;
    let t0 = 0; let t1 = bestT;
    const slab = (lo, hi, from, k) => {
      if (!Number.isFinite(k)) return from >= lo - E && from <= hi + E;
      let a = (lo - E - from) * k; let b = (hi + E - from) * k;
      if (a > b) { const q = a; a = b; b = q; }
      if (a > t0) t0 = a;
      if (b < t1) t1 = b;
      return t0 <= t1;
    };
    if (!slab(p.box.min.x, p.box.max.x, o.x, inv.x) || !slab(p.box.min.y, top, o.y, inv.y) || !slab(p.box.min.z, p.box.max.z, o.z, inv.z)) continue;
    const P = p.mesh.position; const I = p.mesh.index;
    for (let k = p.from * 3; k < p.to * 3; k += 3) {
      const a = I[k] * 3; const b = I[k + 1] * 3; const c = I[k + 2] * 3;
      const ax = P[a]; const ay = Math.min(P[a + 1], cut); const az = P[a + 2];
      const e1x = P[b] - ax; const e1y = Math.min(P[b + 1], cut) - ay; const e1z = P[b + 2] - az;
      const e2x = P[c] - ax; const e2y = Math.min(P[c + 1], cut) - ay; const e2z = P[c + 2] - az;
      const px = d.y * e2z - d.z * e2y; const py = d.z * e2x - d.x * e2z; const pz = d.x * e2y - d.y * e2x;
      const det = e1x * px + e1y * py + e1z * pz;
      if (Math.abs(det) < 1e-9) continue;
      const f = 1 / det;
      const sx = o.x - ax; const sy = o.y - ay; const sz = o.z - az;
      const u = f * (sx * px + sy * py + sz * pz);
      if (u < -1e-6 || u > 1 + 1e-6) continue;
      const qx = sy * e1z - sz * e1y; const qy = sz * e1x - sx * e1z; const qz = sx * e1y - sy * e1x;
      const w = f * (d.x * qx + d.y * qy + d.z * qz);
      if (w < -1e-6 || u + w > 1 + 1e-6) continue;
      const t = f * (e2x * qx + e2y * qy + e2z * qz);
      if (t > 1e-6 && t < bestT) { bestT = t; best = p; }
    }
  }
  return best ? { part: best, t: bestT } : null;
}
