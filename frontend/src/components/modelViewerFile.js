/**
 * THE MODEL FILE, READ DIRECTLY. No 3D library, no React.
 *
 * The file is written by our own server (backend/lib/plan_model3d.py): one node per part, no transforms, no compression, two
 * shared blocks of numbers. The general loader builds an object, a material and a shape for every one of a building's
 * thousands of parts, only for the viewer to merge them again. This reads the same bytes straight into lists: a big building
 * opens in a fraction of the time, and the general loader is not even downloaded.
 *
 * ANYTHING UNEXPECTED RETURNS null and the viewer falls back to the general loader: a file is never half read.
 */

const IDENTITY = ['level', 'class', 'kind', 'sheet', 'id'];       // the nearest node that carries any of these says what a part is
const names = (x) => !!x && typeof x === 'object' && IDENTITY.some((k) => x[k] != null);

function jsonAndBin(buffer) {
  const v = new DataView(buffer);
  if (v.byteLength < 20 || v.getUint32(0, true) !== 0x46546C67 || v.getUint32(4, true) !== 2) return null;
  const n = v.getUint32(12, true);
  if (v.getUint32(16, true) !== 0x4E4F534A || 20 + n > v.byteLength) return null;
  const js = JSON.parse(new TextDecoder('utf-8').decode(new Uint8Array(buffer, 20, n)));
  const at = 20 + n;
  if (at + 8 > v.byteLength || v.getUint32(at + 4, true) !== 0x004E4942) return null;
  return { js, bin: at + 8, end: at + 8 + v.getUint32(at, true) };
}

/**
 * readModelFile(ArrayBuffer) -> { parts } | null.
 * A part: { extras, matName, color: [r,g,b] (linear) | null, pos, nrm: Float32Array, idx: Uint16Array | Uint32Array }.
 */
export function readModelFile(buffer) {
  try {
    const f = jsonAndBin(buffer);
    if (!f) return null;
    const { js, bin, end } = f;
    if ((js.extensionsRequired || []).length || (js.buffers || []).length !== 1 || (js.buffers[0] || {}).uri) return null;
    const nodes = js.nodes || [];
    const take = (i, type, types) => {
      const a = js.accessors[i];
      const w = a && js.bufferViews[a.bufferView];
      if (!w || a.sparse || a.normalized || a.type !== type || w.byteStride || !types[a.componentType]) return null;
      const C = types[a.componentType];
      const off = bin + (w.byteOffset || 0) + (a.byteOffset || 0);
      const len = a.count * (type === 'VEC3' ? 3 : 1);
      if (off + len * C.BYTES_PER_ELEMENT > end) return null;
      return off % C.BYTES_PER_ELEMENT ? new C(buffer.slice(off, off + len * C.BYTES_PER_ELEMENT)) : new C(buffer, off, len);
    };
    const F = { 5126: Float32Array };
    const I = { 5123: Uint16Array, 5125: Uint32Array };
    const parts = [];
    let odd = false;
    const seen = new Set();
    const walk = (i, extras) => {
      const nd = nodes[i];
      if (odd || !nd || seen.has(i) || nd.matrix || nd.translation || nd.rotation || nd.scale || nd.skin != null || nd.extensions) { odd = true; return; }
      seen.add(i);
      const x = names(nd.extras) ? nd.extras : extras;
      if (nd.mesh != null) {
        const pr = js.meshes[nd.mesh].primitives;
        const p = pr[0];
        if (pr.length !== 1 || (p.mode != null && p.mode !== 4) || p.indices == null || p.extensions || p.targets) { odd = true; return; }
        const pos = take(p.attributes.POSITION, 'VEC3', F);
        const nrm = p.attributes.NORMAL == null ? null : take(p.attributes.NORMAL, 'VEC3', F);
        const idx = take(p.indices, 'SCALAR', I);
        if (!pos || !nrm || !idx || !pos.length) { odd = true; return; }
        const m = p.material == null ? null : js.materials[p.material];
        const c = m && m.pbrMetallicRoughness && m.pbrMetallicRoughness.baseColorFactor;
        parts.push({ extras: { ...(x || {}) }, matName: (m && m.name) || '', color: c ? [c[0], c[1], c[2]] : null, pos, nrm, idx });
      }
      for (const k of nd.children || []) walk(k, x);
    };
    for (const r of js.scenes[js.scene || 0].nodes) walk(r, null);
    return odd || !parts.length ? null : { parts };
  } catch (_e) {
    return null;
  }
}

/** The box round a part's points: { min: {x,y,z}, max: {x,y,z} }. */
export function boundsOf(pos) {
  let ax = Infinity; let ay = Infinity; let az = Infinity; let bx = -Infinity; let by = -Infinity; let bz = -Infinity;
  for (let i = 0; i < pos.length; i += 3) {
    const x = pos[i]; const y = pos[i + 1]; const z = pos[i + 2];
    if (x < ax) ax = x; if (x > bx) bx = x;
    if (y < ay) ay = y; if (y > by) by = y;
    if (z < az) az = z; if (z > bz) bz = z;
  }
  return { min: { x: ax, y: ay, z: az }, max: { x: bx, y: by, z: bz } };
}
