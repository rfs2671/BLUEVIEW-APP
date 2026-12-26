/**
 * THE MODEL FILE, READ DIRECTLY. No 3D library, no React.
 *
 * The file is written by our own server (backend/lib/plan_model3d.py): one node per part with its place and its size, a shape
 * that repeats written once, no turning, no compression, two shared blocks of numbers. The general loader builds an object, a material and a shape for every one of a building's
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

const HERE = [0, 0, 0]; const AS_IS = [1, 1, 1];
const THREE_NUMBERS = (v) => Array.isArray(v) && v.length === 3 && v.every((n) => Number.isFinite(n));

/** The numbers of a shape, put where the part stands. Always a new list: the same numbers may be another part's shape too. */
function put(from, at, by) {
  const out = new Float32Array(from.length);
  for (let i = 0; i < from.length; i += 3) {
    out[i] = from[i] * by[0] + at[0]; out[i + 1] = from[i + 1] * by[1] + at[1]; out[i + 2] = from[i + 2] * by[2] + at[2];
  }
  return out;
}

/** The facing directions of a shape that is drawn `by` times as big: divided by it, and one long again. */
function facing(from, by) {
  const out = new Float32Array(from.length);
  for (let i = 0; i < from.length; i += 3) {
    const x = from[i] / by[0]; const y = from[i + 1] / by[1]; const z = from[i + 2] / by[2];
    const n = Math.sqrt(x * x + y * y + z * z) || 1;
    out[i] = x / n; out[i + 1] = y / n; out[i + 2] = z / n;
  }
  return out;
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
    const walk = (i, extras, at0, by0) => {
      const nd = nodes[i];
      if (odd || !nd || seen.has(i) || nd.matrix || nd.rotation || nd.skin != null || nd.extensions) { odd = true; return; }
      seen.add(i);
      let at = at0; let by = by0;
      if (nd.translation || nd.scale) {
        const t = nd.translation || [0, 0, 0]; const s = nd.scale || [1, 1, 1];
        if (!THREE_NUMBERS(t) || !THREE_NUMBERS(s) || !s.every((n) => n > 0)) { odd = true; return; }      // inside out, or flat to nothing
        at = t.map((n, k) => at0[k] + by0[k] * n); by = s.map((n, k) => by0[k] * n);
      }
      const x = names(nd.extras) ? nd.extras : extras;
      if (nd.mesh != null) {
        const pr = js.meshes[nd.mesh].primitives;
        const p = pr[0];
        if (pr.length !== 1 || (p.mode != null && p.mode !== 4) || p.indices == null || p.extensions || p.targets) { odd = true; return; }
        const pos = take(p.attributes.POSITION, 'VEC3', F);
        const nrm = p.attributes.NORMAL == null ? null : take(p.attributes.NORMAL, 'VEC3', F);
        const idx = take(p.indices, 'SCALAR', I);
        if (!pos || !nrm || !idx || !pos.length) { odd = true; return; }
        const moved = at !== HERE || by !== AS_IS;
        const m = p.material == null ? null : js.materials[p.material];
        const c = m && m.pbrMetallicRoughness && m.pbrMetallicRoughness.baseColorFactor;
        parts.push({ extras: { ...(x || {}) }, matName: (m && m.name) || '', color: c ? [c[0], c[1], c[2]] : null, pos: moved ? put(pos, at, by) : pos, nrm: moved ? facing(nrm, by) : nrm, idx });
      }
      for (const k of nd.children || []) walk(k, x, at, by);
    };
    for (const r of js.scenes[js.scene || 0].nodes) walk(r, null, HERE, AS_IS);
    return odd || !parts.length ? null : { parts };
  } catch (_e) {
    return null;
  }
}

/**
 * A file our own reader does not know is opened by the general loader and handed on as the same plain list of parts.
 * A shape is copied before it is moved: the loader hands the same numbers to every part that shares them.
 */
export async function readWithLoader({ GLTFLoader }, bytes) {
  const gltf = await new Promise((resolve, reject) => { new GLTFLoader().parse(bytes, '', resolve, reject); });
  const parts = [];
  gltf.scene.updateMatrixWorld(true);
  gltf.scene.traverse((o) => {
    if (!o.isMesh) return;
    const lit = !!o.geometry.attributes.normal;             // no facing directions in the file: each face gets its own
    const g = lit || !o.geometry.index ? o.geometry.clone() : o.geometry.toNonIndexed();
    g.applyMatrix4(o.matrixWorld);
    if (!lit) g.computeVertexNormals();
    const n = g.attributes.position.count;
    const mm = Array.isArray(o.material) ? o.material[0] : o.material;
    let x = {};
    for (let q = o; q; q = q.parent) if (names(q.userData)) { x = q.userData; break; }
    parts.push({
      extras: { ...x }, matName: (mm && mm.name) || '', color: mm && mm.color ? [mm.color.r, mm.color.g, mm.color.b] : null,
      pos: new Float32Array(g.attributes.position.array), nrm: new Float32Array(g.attributes.normal.array),
      idx: g.index ? g.index.array : Uint32Array.from({ length: n }, (_, i) => i),
    });
    if (mm && mm.dispose) mm.dispose();
  });
  return { parts };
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
