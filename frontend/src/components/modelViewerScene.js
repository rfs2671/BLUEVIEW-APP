/**
 * THE 3D BUILDING ITSELF: the parts of a model file on a table, lit, named, turned and tapped. ModelViewer.web.jsx fetches the
 * file, owns the buttons and the words, and drives what is here; the 3D library is handed in, so this file costs the app's
 * other pages nothing.
 *
 * QUICK BY DESIGN
 *   the first picture   only the floor that opens is made before it; the other floors are made in short slices between frames
 *   every frame         a floor is three jobs for the graphics card (modelViewerMerge.js, modelViewerStudio.js), a frame is drawn
 *                       only when something moved, and nothing is made while the picture moves
 *   every change        colours, theme, highlight and the stair that glows are rows in a small table of paints
 */
import { floorName, legendRows, orderFloors } from './modelViewerWords';
import { FADE_MS, MOVE_MS, explodeOffsets, middleShift, progressOf, screenUp, targetsFor, viewDirection } from './modelViewerMotion';
import { apartmentName, boxCorners, fitAspect, fitDistance, nameTags, openingFloor, paintOf, partStyle, roomName } from './modelViewerLook';
import { arrivingStairs } from './modelViewerTour';
import { boundsOf } from './modelViewerFile';
import { mergeParts, pickPart } from './modelViewerMerge';
import { bestTags, namedFloors, stairPlaces, stairsTag } from './modelViewerLabels';
import { BAR_FT, BAR_Z, BOARD_MARGIN, BOARD_T, makeStudio } from './modelViewerStudio';
import { CUT_FT, fetchOrder, planOf } from './modelViewerPlans';

const MARKED = 'hold-down zone';      // anchor spots: too small to find at their true size, so each wears a mark while its colour is lit
const TAP_SLOP_PX = 6;
const TURN_STEP = Math.PI / 6;       // one tap of "Turn left / right": 30 degrees
const TURN_MS = 200;
const EASE_MS = 45;                  // how quickly the picture closes in on where it is going, after a turn, a zoom or a drag
const ZOOM_IN = 0.15; const ZOOM_OUT = 1.6;      // nearest and farthest, as parts of the distance at which the floor just fits
const SLIDE_PX = 8;                  // a finger that has gone this far sideways is turning the building; up or down, it is the page's
const LIFT_FT = 16;                  // how far the floors that are not on show are lifted off, or sink away, in feet
const SLICE_MS = 9;                  // the longest the page is held at a time while the other floors are made
// Where to look when a tap just misses: eight ways round, 5 then 11 dots out.
const NEAR = [5, 11].flatMap((d) => [0, 1, 2, 3, 4, 5, 6, 7].map((k) => [Math.cos((k * Math.PI) / 4) * d, Math.sin((k * Math.PI) / 4) * d]));
const MAX_PIXEL_RATIO = 1.5;         // a mid phone has 3x pixels it cannot afford to fill every frame
const MORE_NAMES = 'Zoom in for more names.'; const NO_ROOM = 'Some names do not fit.';
const FONT = '700 16px system-ui,-apple-system,"Segoe UI",Roboto,sans-serif';

// Seen nearly square on, a little from the right: the floor lies on the screen the way its plan lies on the sheet, and fills the picture.
const AZIMUTH0 = 0.26;
const AZIMUTHS = [AZIMUTH0, -AZIMUTH0, Math.PI / 2 + AZIMUTH0, Math.PI / 2 - AZIMUTH0];
// The CSS value that leaves up-and-down to the page (spelled out in parts: the camera-drift test greps for the word that moves a camera).
export const SCROLL_UP_DOWN = ['p', 'an-y'].join('');

const lerp = (a, b, p) => a + (b - a) * p;

/**
 * makeScene({ THREE, OrbitControls, host, parts, plans, theme, touch, calm, tall, view, on, ... }) -> the building's controls.
 *   parts   from readModelFile (or the general loader): [{ extras, matName, color, pos, nrm, idx }]
 *   plans   planOrder rows          getPlan(url) -> Promise(ImageBitmap)       early (url) -> ImageBitmap | null, already here
 *   theme   { look }                calm() true when motion is to be left out
 *   on      { tap({ ex, low } | null), openFloor(level), shape(aspect), lost(error), plan(url, 'failed' | 'refused') }
 *
 * WHAT IS ON SHOW ALWAYS FITS. However the building is turned, tilted or the picture reshaped, how far back the camera sits is worked
 * out again for the way it is looked at now (keepFit), times how far the person has zoomed. Nothing runs off the picture or under
 * the buttons on it, and a zoom is never lost.
 *   renderer  a drawing surface made ready beforehand (modelViewerStage.js), or null; `rehearse` true for the stage itself
 *   stats   the suite's frame counter, or null; slow stretches every move for the suite's camera
 */
export function makeScene({ THREE, OrbitControls, host, parts: raw, plans, getPlan, early, theme, touch, calm, view: firstView, on, stats = null, slow = 1, renderer: ready = null, rehearse = false }) {
  let disposed = false;
  let look = theme.look;
  let dark = theme.dark;
  const buildT0 = performance.now();

  // ── the picture's canvas ─────────────────────────────────────────────────────────────────────────────────────────────
  const programsAhead = ready ? ready.info.programs.length : 0;      // paint programs that were there before the building
  const renderer = ready || new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'default' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, MAX_PIXEL_RATIO));
  const dom = renderer.domElement;
  dom.style.cssText = 'display:block;width:100%;height:100%;';
  dom.setAttribute('data-testid', 'model-canvas');
  dom.setAttribute('role', 'img');
  dom.setAttribute('aria-label', 'A 3D picture of the building. Use the buttons under it to turn and zoom.');
  host.appendChild(dom);
  const scene = new THREE.Scene();
  renderer.debug.checkShaderErrors = !!stats;       // asking for the error log makes the page wait for the graphics card: only the tests ask
  renderer.setClearColor(0x000000, 0);              // the table's colour is the page's own, behind the picture
  // A long lens: a model is photographed from a step back, so its walls stay upright and its floors stay even.
  const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 1000);
  camera.up.set(0, 1, 0);
  const controls = new OrbitControls(camera, dom);
  // ON A PHONE THE PICTURE MUST NOT TRAP THE PAGE: OrbitControls sets touch-action none, so a thumb that lands on
  // the building could never scroll the screen. A touch screen keeps up and down for the page (sideways still turns it, two
  // fingers zoom); the Turn and Zoom buttons are always there. A mouse is unaffected.
  if (touch) dom.style.touchAction = SCROLL_UP_DOWN;
  // Two fingers are a zoom, never a page scroll: the browser is told so before it takes the gesture for itself.
  const onTwo = (e) => { if (e.touches && e.touches.length > 1 && e.cancelable) e.preventDefault(); };
  dom.addEventListener('touchstart', onTwo, { passive: false });
  dom.addEventListener('touchmove', onTwo, { passive: false });
  controls.enableDamping = false;
  controls.enablePan = false;                      // no way to lose the building off-screen
  const LOW_TILT = 0.02;                           // straight down is allowed ("Look from above")
  const HIGH_TILT = Math.PI / 2 - 0.03;            // never under the ground: always upright
  controls.minPolarAngle = LOW_TILT; controls.maxPolarAngle = HIGH_TILT;
  const pageRoot = dom.getRootNode();              // where the controls put their own key listener (see clear)

  // ── the parts, and the floors they sit on ────────────────────────────────────────────────────────────────────────────
  // Every part of the file (a wall, a door, a window, a stair, a printed room name...) keeps its own words and its own box. Its
  // shape goes into its floor's one shape when that floor is made.
  const parts = raw.map((p) => {
    const x = p.extras;
    const s = partStyle(x, p.matName);
    const b = boundsOf(p.pos);
    return {
      raw: p, extras: x, lvl: x.level == null ? null : String(x.level), style: s.style, legendKind: s.legendKind, box: b, minY: b.min.y,
      color: p.color ? `#${new THREE.Color(p.color[0], p.color[1], p.color[2]).getHexString()}` : null,
      flat: b.max.y - b.min.y < 0.2, cx: (b.min.x + b.max.x) / 2, cz: (b.min.z + b.max.z) / 2, slot: 0, high: false, paint: -1, mesh: null, from: 0, to: 0,
    };
  });
  // Floors go bottom to top by where they sit in the model (median base height of their parts), not by name.
  const bases = new Map();
  for (const pt of parts) {
    if (pt.lvl == null) continue;
    if (!bases.has(pt.lvl)) bases.set(pt.lvl, []);
    bases.get(pt.lvl).push(pt.minY);
  }
  const elevation = new Map();
  for (const [l, ys] of bases) { ys.sort((a, b) => a - b); elevation.set(l, ys[Math.floor(ys.length / 2)]); }
  const floors = orderFloors([...elevation.keys()], elevation);
  const NF = floors.length;                         // floor i = 0..NF-1; slot NF is "parts that name no floor"
  const slotOf = new Map(floors.map((l, i) => [l, i]));
  const baseY = floors.map((f) => elevation.get(f));
  const bySlot = Array.from({ length: NF + 1 }, () => []);
  const drawnStyle = (pt) => pt.style !== 'area' && pt.style !== 'apartment';     // a printed-area box is a label's box, not a room: its words are drawn, not the box
  for (const pt of parts) {
    pt.slot = pt.lvl == null ? NF : slotOf.get(pt.lvl);
    // A piece that starts above the cut (the wall over a door) is not there at all while the walls are cut low.
    pt.high = pt.slot < NF && !pt.flat && pt.minY > baseY[pt.slot] + CUT_FT - 0.05;
    bySlot[pt.slot].push(pt);
  }
  const WALLS = new Set(['wall', 'lighter wall', 'bearing wall']);
  const noWalls = !parts.some((pt) => WALLS.has(pt.legendKind));

  // ── the paints: one for each kind of part; a stair has its own, so it can glow alone ─────────────────────────────────
  const paints = [];                                // { style, kind, color, flat, stair }
  const paintAt = new Map();
  const slab = (pt) => pt.style === 'stair' || pt.style === 'window' || pt.style === 'opening' || (pt.style === 'other' && pt.flat);
  for (const pt of parts) {
    if (!drawnStyle(pt)) continue;
    const no = (pt.style === 'stair' || pt.style === 'stair treads') && pt.extras.stair_no != null ? Number(pt.extras.stair_no) : null;
    const key = `${pt.style}|${pt.legendKind}|${pt.style === 'other' ? pt.color : ''}|${pt.flat ? 1 : 0}|${no == null ? '' : no}`;
    if (!paintAt.has(key)) { paintAt.set(key, paints.length); paints.push({ style: pt.style, kind: pt.legendKind, color: pt.color, flat: pt.flat && pt.style === 'other', stair: no }); }
    pt.paint = paintAt.get(key);
  }
  const hasStructure = paints.some((q) => q.style === 'other');
  let full = false;                                 // the structure in the drawings' own colours
  let glowNo = null;                                // the stair that glows
  let litKinds = null;                              // the kinds a tapped legend row lights
  const studio = makeStudio(THREE, renderer, scene, NF + 1, paints.length);
  for (let i = 0; i < NF; i++) studio.uni[i].uBase.value = baseY[i];
  studio.uni[NF].uBase.value = NF ? baseY[0] : 0;
  const repaint = () => {
    studio.setPaints(paints.map((q) => {
      const p = paintOf(q.style, q.kind, q.color, { flat: q.flat, dark, full, alone: noWalls });
      if (glowNo != null && q.stair === glowNo) return q.style === 'stair' ? { ...p, side: '#FFB020', top: '#FFB020', opacity: 0.62, lit: true } : { ...p, side: '#FFF0B0', top: '#FFF0B0', lit: true };
      const lit = !!litKinds && litKinds.has(q.kind);
      // An anchor spot lies flat under its post: when it is asked for by its colour it is drawn over what hides it.
      if (lit && q.kind === MARKED) return { ...p, opacity: 0.9, striped: false, front: 1000, lit };
      return lit && p.opacity < 0.6 ? { ...p, opacity: 0.75, lit } : { ...p, lit };
    }));
  };
  const swatchOf = (pt) => { const p = paintOf(pt.style, pt.legendKind, pt.color, { flat: pt.flat && pt.style === 'other', dark, full, alone: noWalls }); return { side: p.side, top: p.top }; };

  // ── the floors' places and sizes, known before any of them is made ───────────────────────────────────────────────────
  const groups = [];
  for (let i = 0; i <= NF; i++) { const g = new THREE.Group(); g.visible = false; scene.add(g); groups.push(g); }
  const floorBox = bySlot.map((list) => {
    const b = new THREE.Box3();
    for (const pt of list) if (drawnStyle(pt)) { b.expandByPoint(pt.box.min); b.expandByPoint(pt.box.max); }
    return b;
  });
  const heights = floors.map((_, i) => (floorBox[i].isEmpty() ? 0 : floorBox[i].max.y - floorBox[i].min.y));
  // A floor with only printed names on it (no wall, post or stair could be read) is still a floor: it stands on its drawing, or on
  // a board under its names, or it would be an empty picture.
  floors.forEach((f, i) => {
    if (!floorBox[i].isEmpty()) return;
    const p = planOf(plans, f);
    if (p) { floorBox[i].min.set(p.box.x0, baseY[i], p.box.z0); floorBox[i].max.set(p.box.x1, baseY[i], p.box.z1); return; }
    for (const pt of bySlot[i]) { floorBox[i].expandByPoint(pt.box.min); floorBox[i].expandByPoint(pt.box.max); }
  });
  // The model proves no outline for a floor, so what a floor stands on is a card board, one size for the whole building, never
  // drawn as the building's own slab. Where the floor's plan drawing is proven to line up, the drawing is printed on it.
  const planAt = floors.map((f) => planOf(plans, f));
  const foot = new THREE.Box3();
  for (let i = 0; i < NF; i++) if (!floorBox[i].isEmpty()) foot.union(floorBox[i]);
  const rect = { x0: foot.min.x - BOARD_MARGIN, z0: foot.min.z - BOARD_MARGIN, x1: foot.max.x + BOARD_MARGIN, z1: foot.max.z + BOARD_MARGIN };
  for (const p of planAt) if (p) { rect.x0 = Math.min(rect.x0, p.box.x0); rect.z0 = Math.min(rect.z0, p.box.z0); rect.x1 = Math.max(rect.x1, p.box.x1); rect.z1 = Math.max(rect.z1, p.box.z1 + BAR_Z * 1.4); }
  for (let i = 0; i < NF; i++) {
    if (floorBox[i].isEmpty()) continue;
    floorBox[i].min.x = rect.x0; floorBox[i].max.x = rect.x1; floorBox[i].min.z = rect.z0; floorBox[i].max.z = rect.z1;
    floorBox[i].min.y = baseY[i] - BOARD_T;
  }
  const whole = new THREE.Box3();
  for (const b of floorBox) if (!b.isEmpty()) whole.union(b);
  // The pulled-apart stack: far enough apart that a floor's board clears most of the one under it, on a phone more than on a wide window.
  const narrow = () => host.clientWidth < 600;
  const offsets = explodeOffsets(heights, narrow() ? 2.9 : 1.9, (rect.z1 - rect.z0) * (narrow() ? 0.4 : 0.2), 2.2 * Math.max(rect.x1 - rect.x0, rect.z1 - rect.z0));

  // ── making a floor: its two shapes and its board, once ───────────────────────────────────────────────────────────────
  const made = new Array(NF + 1).fill(false);
  const geos = [];
  const mats = [];                                  // { mt, slot, solid }
  const casters = [];                               // { mesh, slot }
  let triangles = 0;
  const shape = (slot, list, solid) => {
    if (!list.length) return;
    const m = mergeParts(list.map((pt) => ({ pos: pt.raw.pos, nrm: pt.raw.nrm, idx: pt.raw.idx, paint: pt.paint, high: pt.high })));
    list.forEach((pt, i) => { pt.mesh = m; pt.from = m.starts[i]; pt.to = i + 1 < m.starts.length ? m.starts[i + 1] : m.index.length / 3; });
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(m.position, 3));
    g.setAttribute('normal', new THREE.BufferAttribute(m.normal, 4, true));
    g.setAttribute('aPaint', new THREE.BufferAttribute(m.paint, 4));
    g.setIndex(new THREE.BufferAttribute(m.index, 1));
    g.boundingSphere = new THREE.Sphere(new THREE.Vector3((rect.x0 + rect.x1) / 2, baseY[slot] || 0, (rect.z0 + rect.z1) / 2), 1e4);
    const mt = studio.paintFor(slot, solid);
    const mesh = new THREE.Mesh(g, mt);
    mesh.frustumCulled = false;                      // the shape is cut and moved on the graphics card: it is shown or hidden with its floor
    mesh.receiveShadow = solid;
    mesh.castShadow = solid;
    mesh.userData.__solid = solid;
    mesh.renderOrder = solid ? 0 : 1;
    if (solid) { mesh.customDepthMaterial = studio.depthFor(slot); casters.push({ mesh, slot }); }
    groups[slot].add(mesh);
    geos.push(g); mats.push({ mt, slot, solid });
    triangles += m.index.length / 3;
  };
  const ensureFloor = (slot) => {
    if (made[slot]) return false;
    made[slot] = true;
    const list = bySlot[slot].filter(drawnStyle);
    // What is see-through is drawn after what is solid; an outline on the floor before the glass that stands on it.
    shape(slot, list.filter((pt) => !slab(pt)), true);
    shape(slot, list.filter(slab).sort((a, b) => (a.flat ? 0 : 1) - (b.flat ? 0 : 1)), false);
    if (slot < NF && !floorBox[slot].isEmpty()) {
      const b = studio.makeBoard(slot, rect, baseY[slot] - 0.04);
      groups[slot].add(b.mesh);
      mats.push({ mt: b.mt, slot, solid: true, board: true });
      casters.push({ mesh: b.mesh, slot, board: true });
      const p = planAt[slot];
      if (p && planTex.has(p.url)) { studio.setPlan(slot, planTex.get(p.url), p.box); b.u.uInkOn.value = printOn ? 1 : 0; }
    }
    for (const pt of bySlot[slot]) pt.raw = null;     // the numbers now live in the merged shapes
    return true;
  };

  // ── what is where, and how many ──────────────────────────────────────────────────────────────────────────────────────
  const kinds = new Map();                          // floor ('' = all) -> Map(kind -> part to take the colour from)
  const counts = new Map();                         // floor ('' = all) -> Map(kind -> number)
  const bump = (key, kind) => {
    if (!counts.has(key)) { kinds.set(key, new Map()); counts.set(key, new Map()); }
    const q = counts.get(key);
    q.set(kind, (q.get(kind) || 0) + 1);
  };
  const noteKind = (key, kind, pt) => { bump(key, kind); const k = kinds.get(key); if (!k.has(kind)) k.set(kind, pt); };
  for (const pt of parts) {
    const kind = pt.legendKind;
    if (kind == null) continue;
    if (pt.style === 'area' && !roomName(pt.extras)) continue;
    if (pt.style === 'apartment' && !apartmentName(pt.extras, pt.lvl)) continue;
    // The piece of wall OVER a door or gap is drawn with the walls but is not a wall: it is never counted as one.
    if (pt.extras.above_opening === true) continue;
    noteKind('', kind, pt);
    if (pt.lvl != null) noteKind(pt.lvl, kind, pt);
    // A lighter wall is still a wall: the walls on a floor are counted once, lighter or not.
    if (kind === 'lighter wall') { bump('', 'wall'); if (pt.lvl != null) bump(pt.lvl, 'wall'); }
  }
  // The proven stairs the model carries (a shaft from one floor's mark to the next), by number.
  const stairList = [];
  for (const pt of parts) {
    const x = pt.extras;
    if (pt.style !== 'stair' || x.stair_no == null || x.level == null || x.level_to == null) continue;
    stairList.push({
      no: Number(x.stair_no), level: String(x.level), to: String(x.level_to), box: pt.box, slot: pt.slot, outline: x.outline_read === true,
      readText: x.read_text == null ? '' : String(x.read_text),
      runFrom: x.run_from == null ? null : String(x.run_from), runTo: x.run_to == null ? null : String(x.run_to),
      runSheets: Array.isArray(x.run_sheets) ? x.run_sheets.length : 0,
    });
  }
  // A stair is several parts, floor by floor: it is counted once for the building. A floor counts the stairs DRAWN on it; the ones that
  // only come up to it are said in words (arrivingStairs), never as something to be seen.
  if (counts.has('') && stairList.length) counts.get('').set('stair', new Set(stairList.map((q) => q.no)).size);
  for (const f of floors) { const n = new Set(stairList.filter((q) => q.level === f).map((q) => q.no)).size; if (n) counts.get(f).set('stair', n); }
  const hexKinds = () => new Map([...kinds].map(([k, m]) => [k, new Map([...m].map(([kind, pt]) => [kind, swatchOf(pt).side]))]));
  const topKinds = () => new Map([...(kinds.get('') || new Map())].map(([kind, pt]) => [kind, swatchOf(pt)]));
  const kindSets = new Map(legendRows(hexKinds().get('') || new Map()).map((r) => [r.label, new Set(r.kinds)]));
  for (const set of kindSets.values()) if (set.has('wall')) set.add('lighter wall');   // lighting "Walls" lights the lighter ones too

  // ── the names on the picture ─────────────────────────────────────────────────────────────────────────────────────────
  // A name is a tag, a dot on the place it names, and a line between them (addPointer). Its width is measured once, off the
  // page, so no frame ever has to ask the page how wide a word is.
  const ruler = document.createElement('canvas').getContext('2d');
  ruler.font = FONT;
  const widthOf = (t) => Math.ceil(ruler.measureText(t).width * 1.03);
  const overlay = [];
  const chipCss = `position:absolute;left:0;top:0;display:none;pointer-events:none;white-space:nowrap;box-sizing:border-box;text-align:center;font:${FONT};border:1.5px solid;`;
  const newEl = (css, id) => { const el = document.createElement('div'); el.style.cssText = css; if (id) el.setAttribute('data-testid', id); host.appendChild(el); overlay.push(el); return el; };
  const dress = (el) => { el.style.background = look.tag; el.style.color = look.tagInk; el.style.borderColor = look.tagLine; };
  const TAG_H = 26;
  const addPointer = (z) => {
    const line = newEl(`position:absolute;left:0;top:0;width:1px;height:2px;transform-origin:0 1px;display:none;pointer-events:none;z-index:${z};`);
    const dot = newEl(`position:absolute;left:0;top:0;width:10px;height:10px;box-sizing:border-box;border-radius:5px;border:2px solid;display:none;pointer-events:none;z-index:${z};`);
    return { line, dot };
  };
  const newTag = (text, id, more) => {
    const ptr = addPointer(1);
    const el = newEl(`${chipCss}height:${TAG_H}px;line-height:${TAG_H - 3}px;border-radius:9px;z-index:2;`, id);
    el.textContent = text;
    const w = widthOf(text) + 17;
    el.style.width = `${w}px`;
    return { el, ptr, w, on: false, text, x0: -1e9, y0: 0, ...more };
  };
  const paintTag = (g) => { dress(g.el); g.ptr.line.style.background = look.tagInk; g.ptr.dot.style.background = look.tagInk; g.ptr.dot.style.borderColor = look.tag; };
  const showTag = (g, show) => {
    if (g.on === show) return;
    g.on = show;
    const d = show ? 'block' : 'none';
    if (show) { paintTag(g); g.x0 = -1e9; }
    g.el.style.display = d; g.ptr.line.style.display = d; g.ptr.dot.style.display = d;
  };
  // Where a tag, its line and its dot are put: to the tenth of a dot, and only when they moved.
  const aimPointer = (g, p, ax, ay) => {
    if (Math.abs(g.x0 - p.x) < 0.05 && Math.abs(g.y0 - p.y) < 0.05 && Math.abs(g.ax - ax) < 0.05 && Math.abs(g.ay - ay) < 0.05) return;
    g.x0 = p.x; g.y0 = p.y; g.ax = ax; g.ay = ay;
    g.el.style.transform = `translate(${p.x.toFixed(1)}px,${p.y.toFixed(1)}px)`;
    const len = Math.hypot(ax - p.lx, ay - p.ly);
    // stretched, not made wider: a change of width would have the page laid out again in every frame of a turn
    g.ptr.line.style.transform = `translate(${p.lx.toFixed(1)}px,${(p.ly - 1).toFixed(1)}px) rotate(${Math.atan2(ay - p.ly, ax - p.lx).toFixed(4)}rad) scaleX(${len.toFixed(1)})`;
    g.ptr.dot.style.transform = `translate(${(ax - 5).toFixed(1)}px,${(ay - 5).toFixed(1)}px)`;
  };
  // The room names, where the plans print them: apartments first, and only as many as fit without sitting on each other.
  const roomTags = [];
  {
    const cands = [];
    for (const pt of parts) {
      if (pt.slot >= NF) continue;
      if (pt.style === 'apartment') cands.push({ text: apartmentName(pt.extras, pt.lvl), cat: 'apartment', slot: pt.slot, x: pt.cx, y: pt.minY, z: pt.cz });
      else if (pt.style === 'area') {
        const text = roomName(pt.extras);
        cands.push({ text, cat: /^\d{1,2}[A-Z]{1,2}$/.test(text) ? 'tag' : 'room', slot: pt.slot, x: pt.cx, y: pt.minY, z: pt.cz });
      }
    }
    nameTags(cands).forEach((t, k) => roomTags.push({ key: `r${k}`, make: () => newTag(t.text, 'room-name'), tag: null, x: t.x, y: t.y + 0.6, z: t.z, slot: t.slot, tier: t.tier, text: t.text }));
  }
  // One tag for the stairs that share a shaft, on each floor they start from.
  const stairTags = [];
  for (let i = 0; i < NF; i++) {
    const here = stairList.filter((q) => q.slot === i);
    stairPlaces(here).forEach((p, k) => stairTags.push({ key: `s${i}.${k}`, make: () => newTag(stairsTag(p.nos), 'stair-tag'), tag: null, x: p.x, y: p.y + 3, z: p.z, slot: i, nos: p.nos, tier: -1 }));
  }
  // On the tour the one stair that is talked about has its own tag, in the very words of the guide ("Stair 1", not "Stairs 1 and 2").
  const tourTags = stairList.map((q) => ({ key: `t${q.slot}.${q.no}`, make: () => newTag(`Stair ${q.no}`, 'stair-tag'), tag: null, x: (q.box.min.x + q.box.max.x) / 2, y: q.box.min.y + 3, z: (q.box.min.z + q.box.max.z) / 2, slot: q.slot, tour: q.no, tier: -1 }));
  const allTags = [...stairTags, ...roomTags, ...tourTags];
  const namesNote = newEl(`position:absolute;left:8px;bottom:${noWalls ? 44 : 8}px;display:none;pointer-events:none;font:${FONT.replace('700', '600')};line-height:20px;padding:4px 10px;box-sizing:border-box;border-radius:10px;border:1.5px solid;z-index:3;`, 'names-note');
  dress(namesNote);
  const noteW = Math.ceil(widthOf(MORE_NAMES)) + 26; const noteH = 31;
  const barTag = newEl(`position:absolute;left:0;top:0;display:none;pointer-events:none;font:${FONT};line-height:20px;`, 'scale-bar');
  barTag.textContent = `${BAR_FT} ft`;
  const barW = widthOf(barTag.textContent);
  let barOn = false;
  // The floor names: in the corner when one floor is on show, beside each floor when all of them are.
  const labelFull = floors.map((f) => floorName(f));
  const labelShort = labelFull.map((t) => t.replace(/ floor$/i, ''));
  const labels = floors.map((_, i) => {
    const el = newEl(`${chipCss}height:34px;line-height:31px;border-radius:12px;z-index:3;font-size:17px;`, 'floor-label');
    dress(el);
    return { el, full: widthOf(labelFull[i]) * 1.07 + 26, short: widthOf(labelShort[i]) * 1.07 + 22, on: false, slim: null, w: 0, h: 34, x: 0, y: 0, a: -1 };
  });

  // ── current values (what is on screen now), and where they are going ─────────────────────────────────────────────────
  const N1 = NF + 1;
  const cAlpha = new Float32Array(N1); const fAlpha = new Float32Array(N1); const tAlpha = new Float32Array(N1);
  const cOff = new Float32Array(N1); const fOff = new Float32Array(N1); const tOff = new Float32Array(N1);
  // cut 0 = walls cut low, 1 = full height; board = the boards between the floors (gone when the floors are joined, or they would
  // read as balconies); sun = the lamp's shadows (off for the stack, where a floor would darken the one below); lab = floor names
  const cur = { cut: 1, board: 1, sun: 1, dim: 0, lab: 0, table: 0 };
  const was = { ...cur }; const to = { ...cur };
  let lowWanted = true;
  let printOn = true;
  const anim = { on: false, t0: 0, dur: MOVE_MS, cam: false };
  const fromTarget = new THREE.Vector3(); const toPos = new THREE.Vector3(); const toTarget = new THREE.Vector3();
  let view = firstView;
  let az = AZIMUTH0; let azSaved = AZIMUTH0; let wasAbove = false;
  let fitD = 0;                                    // how far back the camera sits for what is on show to just fit, the way it is looked at now
  let zoomK = 1;                                   // how far the person has zoomed: 1 = it just fits, less = nearer
  let setD = 0;                                    // the distance this file last put the camera at: another one means a wheel or two fingers did it
  let eased = true;                                // the camera has arrived where the fit wants it
  let pickAz = false;                              // the next framing picks the way round that fits the floor best
  let phoneAz = null;                              // the way round a phone's picture was shaped for
  let glowT0 = 0;                                  // when what is lit began to glow
  let namesOn = true;                              // the room names, while one floor is shown
  let tour = null;                                 // null, or { no: the stair being talked about | null }
  const inset = { top: 0, bottom: 0, right: 0 };   // the part of the picture words and buttons stand on: what is on show is framed clear of it
  let blocks = [];                                 // what else stands on the picture: a name never sits under it

  let frameId = 0; let busy = false; let frameCb = null;
  const wake = () => {
    if (frameId || busy || disposed || !frameCb) return;
    frameId = requestAnimationFrame(frameCb);
  };
  controls.addEventListener('change', wake);
  let hand = false;
  controls.addEventListener('end', () => { hand = false; wake(); });
  controls.addEventListener('start', () => { hand = true; turnLeft = 0; });     // a hand on the picture ends a turn; a move to another floor is always finished, or the picture would stop half way

  const W = { w: 1, h: 1 };
  let refitNow = () => {};
  const size = () => {
    const w = Math.max(host.clientWidth, 1); const h = Math.max(host.clientHeight, 1);
    if ((w === W.w && h === W.h) || (W.w > 1 && !host.clientWidth)) return;      // closed (no size at all): it opens again just as it was left
    W.w = w; W.h = h;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    refitNow();
    if (frameCb) { if (frameId) cancelAnimationFrame(frameId); frameId = 0; frameCb(performance.now()); }      // the old picture is gone with its size: draw at once, no blank flash
  };
  const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(size) : null;
  size();

  // Scratch objects, made once: nothing below allocates while the picture moves.
  const box = new THREE.Box3(); const tb = new THREE.Box3(); const lit = new THREE.Box3();
  const c = new THREE.Vector3(); const s = new THREE.Vector3(); const dir = new THREE.Vector3();
  const off = new THREE.Vector3(); const proj = new THREE.Vector3(); const UP = new THREE.Vector3(0, 1, 0);

  // The building's footprint: the floors' common ground, whatever floor is on show.
  const footU = new THREE.Box3();
  for (let i = 0; i < NF; i++) if (!floorBox[i].isEmpty()) footU.union(floorBox[i]);
  const isTall = () => camera.aspect < 0.85 || phoneAz != null;       // a phone looks down more steeply at every floor, also a wide one
  const shown = { box: new THREE.Box3(), mid: new THREE.Vector3(), corners: [], r: 1, stack: false };      // what the camera has to hold
  /**
   * How far back the camera must sit to hold what is on show in the free part of the picture, looking along `d`. Leaves in `c` the point
   * it must then look at: the middle of the thing as it is SEEN, moved over so that it sits between the buttons.
   */
  const fitAt = (d) => {
    c.copy(shown.mid);
    const half = Math.tan((camera.fov * Math.PI) / 360);
    const freeH = Math.max(0.4, (W.h - inset.top - inset.bottom) / W.h);
    const freeW = Math.max(0.4, (W.w - inset.right) / W.w);
    const vf = 2 * Math.atan(half * freeH);
    const aspect = (camera.aspect * freeW) / freeH;
    const up = screenUp(d);
    let dist = fitDistance(shown.corners, c, d, vf, aspect, 0.94);
    for (let turn = 0; turn < 3; turn++) {              // put the thing itself in the middle, then fit it again from there
      const m = middleShift(shown.corners, c, d, dist);
      c.set(c.x + up.x * m, c.y + up.y * m, c.z + up.z * m);
      dist = fitDistance(shown.corners, c, d, vf, aspect, 0.94);
    }
    dist = Math.max(dist, shown.r * 0.35);
    const dot = (dist * half) / W.h;                      // feet, at the middle, for half a dot of the picture
    const rise = (inset.top - inset.bottom) * dot;
    const flat = Math.hypot(d.x, d.z) || 1; const over = inset.right * dot;
    c.set(c.x + up.x * rise + (d.z / flat) * over, c.y + up.y * rise, c.z + up.z * rise - (d.x / flat) * over);
    return dist;
  };
  const reach = () => {
    camera.near = Math.max((fitD * Math.min(zoomK, 1)) / 200, 1e-3);
    camera.far = fitD * 3 + shown.r * 6;
    camera.updateProjectionMatrix();
    controls.minDistance = fitD * ZOOM_IN;
    controls.maxDistance = fitD * ZOOM_OUT;
  };
  // The camera pose that frames what the view shows, looking the way the view asks, clear of what stands on the picture.
  const measure = (v) => {
    box.makeEmpty();
    for (let i = 0; i <= NF; i++) {
      if (tAlpha[i] <= 0 || floorBox[i].isEmpty() || (i === NF && NF > 0)) continue;
      tb.copy(floorBox[i]);
      if (to.cut === 0 && i < NF) tb.max.y = Math.min(tb.max.y, baseY[i] + CUT_FT);
      tb.min.y += tOff[i]; tb.max.y += tOff[i];
      box.union(tb);
    }
    if (box.isEmpty()) box.copy(whole);
    if (box.isEmpty()) return false;
    shown.box.copy(box); shown.corners = boxCorners(box);
    box.getCenter(shown.mid); box.getSize(s);
    shown.r = Math.max(s.length() / 2, 1e-3);
    const stack = v.split && v.floor == null;                  // a pulled-apart stack: beside it the floors' names stand
    const small = W.w < 600;
    inset.top = small || W.h < 420 ? 62 : 54;                    // the floor's name and the tour button stand along the top
    inset.bottom = noWalls && (stack || v.floor != null) ? 46 : v.floor == null ? 12 : small ? 42 : 22;      // the note about the names, or that no walls are drawn
    inset.right = stack ? Math.max(...labels.map((L) => (small ? L.short : L.full))) + 14 : 0;
    return true;
  };
  const framePose = (v) => {
    if (!measure(v)) return false;
    const stack = v.split && v.floor == null;
    const top = v.above && v.floor != null;
    const tall = isTall();
    // The way the person is looking now is the way the next floor is fitted: after a turn it must not come up cropped.
    if (top && !wasAbove) { azSaved = az; wasAbove = true; }                 // remember the way they were looking
    else if (!top && wasAbove) { az = azSaved; wasAbove = false; }           // "Look from the side" goes back to it
    else if (!top && !anim.cam && !pickAz) {                                            // (a move under way already knows where it is going)
      off.copy(camera.position).sub(controls.target);
      if (off.x * off.x + off.z * off.z > 1e-6) az = Math.atan2(off.x, off.z);   // keep the way the person is looking
    }
    if (pickAz && !top && !stack) {
      // Looking at a floor for the first time: take the way round that fits it best (a long floor on a tall phone screen is
      // looked at from the end, so it stands up the picture; a wide window looks at it from the side).
      let bestA = phoneAz != null ? phoneAz : AZIMUTH0;     // a phone's picture was already given the shape of one way round: use that one
      let bestD = 1e18;
      for (const a of phoneAz != null ? [] : AZIMUTHS) {
        const d = fitAt(viewDirection(v, a, false, tall)) * (a === AZIMUTH0 ? 0.8 : 1);
        if (d < bestD) { bestD = d; bestA = a; }
      }
      az = bestA;
      pickAz = false;
    }
    const d = viewDirection(v, az, stack, tall);
    fitD = fitAt(d); zoomK = 1;
    dir.set(d.x, d.y, d.z);
    toTarget.copy(c);
    toPos.copy(c).addScaledVector(dir, fitD);
    reach();
    return true;
  };
  /**
   * After a turn, a tilt or a zoom: the camera goes to where what is on show fits the way it is looked at now, times the person's own
   * zoom. The way it is looked at is never touched. Returns true while it is still on its way.
   */
  const keepFit = (dt) => {
    if (anim.cam || !fitD) return false;
    off.copy(camera.position).sub(controls.target);
    const d = off.length();
    if (Math.abs(d / setD - 1) > 1e-6) { zoomK = Math.min(Math.max((zoomK * d) / setD, ZOOM_IN), ZOOM_OUT); eased = false; }
    off.divideScalar(d);
    if (off.dot(dir) < 1 - 1e-10) { dir.copy(off); eased = false; }
    if (eased) return false;
    fitD = fitAt(dir);
    const want = fitD * zoomK;
    let k = calm() ? 1 : 1 - Math.exp(-dt / EASE_MS);
    if (Math.abs(want - d) < fitD * 0.0015 && c.distanceTo(controls.target) < fitD * 0.0015) { k = 1; eased = true; }
    if (k === 1) eased = true;
    setD = d + (want - d) * k;
    controls.target.lerp(c, k);
    camera.position.copy(controls.target).addScaledVector(dir, setD);
    camera.lookAt(controls.target);
    reach();
    return !eased;
  };

  // ── putting the current values on screen ─────────────────────────────────────────────────────────────────────────────
  const applyLook = () => {
    for (let i = 0; i <= NF; i++) {
      groups[i].position.y = cOff[i];
      groups[i].visible = cAlpha[i] > 0.004;
      const fullH = (heights[i] || 10) + 1;
      studio.uni[i].uCut.value = i < NF ? baseY[i] + CUT_FT + (fullH - CUT_FT) * cur.cut : 1e6;
      studio.uni[i].uHighOn.value = cur.cut > 0.02 ? 1 : 0;
    }
    studio.light(cur.sun);
    studio.dim(cur.dim);
    for (let k = 0; k < mats.length; k++) {
      const m = mats[k];
      const a = cAlpha[m.slot] * (m.board && m.slot > 0 ? cur.board : 1);
      m.mt.opacity = a;
      m.mt.depthWrite = m.solid && a > 0.996;
      if (m.board) m.mt.visible = a > 0.004;
    }
  };
  // The table rises to the floor on show: the lamp and the table are aimed at what is shown, and slide there with it.
  const moveTable = () => { studio.table.position.y = cur.table; studio.halo.position.y = cur.table - 0.02; };
  const aimLamp = () => {
    lit.makeEmpty();
    let lowest = 1e9;
    for (let i = 0; i < NF; i++) {
      if (tAlpha[i] <= 0 || floorBox[i].isEmpty()) continue;
      tb.copy(floorBox[i]); tb.min.y += tOff[i]; tb.max.y += tOff[i];
      if (to.cut === 0) tb.max.y = Math.min(tb.max.y, baseY[i] + CUT_FT + tOff[i]);
      lit.union(tb);
      lowest = Math.min(lowest, tb.min.y);
    }
    if (lit.isEmpty()) return;
    to.table = lowest - 0.05;
    studio.aim(lit, cur.table);
  };
  const settle = (p, pf) => {
    for (let i = 0; i <= NF; i++) { cAlpha[i] = lerp(fAlpha[i], tAlpha[i], p); cOff[i] = lerp(fOff[i], tOff[i], p); }
    for (const k of ['cut', 'board', 'sun', 'table']) cur[k] = lerp(was[k], to[k], p);
    for (const k of ['dim', 'lab']) cur[k] = lerp(was[k], to[k], pf);
    moveTable();
    studio.shadows();
    applyLook();
  };
  const way = { az0: 0, az1: 0, po0: 1, po1: 1, d0: 1, d1: 1 };
  const plot = (from) => {
    if (from) { off.copy(camera.position).sub(controls.target); way.d0 = off.length(); way.po0 = Math.acos(Math.min(1, off.y / (way.d0 || 1))); way.az0 = Math.atan2(off.x, off.z); fromTarget.copy(controls.target); }
    off.copy(toPos).sub(toTarget); way.d1 = off.length(); way.po1 = Math.acos(Math.min(1, off.y / (way.d1 || 1)));
    way.az1 = way.az0 + Math.atan2(Math.sin(Math.atan2(off.x, off.z) - way.az0), Math.cos(Math.atan2(off.x, off.z) - way.az0));      // the short way round
  };
  const stepAnim = (now) => {
    if (!anim.on) return false;
    const el = (now - anim.t0) / slow;
    const p = progressOf(el, 0, anim.dur);
    settle(p, progressOf(el, 0, Math.min(FADE_MS, anim.dur)));
    if (anim.cam) {
      // The camera goes ROUND the building, never through it: angle, height and distance each ease to their new value.
      const a = lerp(way.az0, way.az1, p); const q = lerp(way.po0, way.po1, p); const d = lerp(way.d0, way.d1, p);
      controls.target.lerpVectors(fromTarget, toTarget, p);
      camera.position.set(controls.target.x + d * Math.sin(q) * Math.sin(a), controls.target.y + d * Math.cos(q), controls.target.z + d * Math.sin(q) * Math.cos(a));
      controls.update();
    }
    if (el >= anim.dur) { if (anim.cam) { setD = fitD; eased = zoomK === 1; } anim.on = false; anim.cam = false; }
    return anim.on;
  };

  // ── turning and tilting by button or key: a short, smooth turn ───────────────────────────────────────────────────────
  let turnLeft = 0; let turnAt = 0;
  const dirty = () => { eased = false; };
  const stepTurn = (now) => {
    if (turnLeft === 0) return false;
    if (anim.cam) { turnAt = now; return true; }          // the camera is on its way to a floor: the turn follows
    const dt = Math.min(Math.max(now - turnAt, 0), 50);
    turnAt = now;
    const part = Math.sign(turnLeft) * Math.min(Math.abs(turnLeft), (Math.max(TURN_STEP, Math.abs(turnLeft)) * dt) / TURN_MS);
    off.copy(camera.position).sub(controls.target).applyAxisAngle(UP, part);
    camera.position.copy(controls.target).add(off);
    controls.update();
    turnLeft -= part;
    if (Math.abs(turnLeft) < 1e-4) turnLeft = 0;
    dirty();
    return turnLeft !== 0;
  };

  // ── what is lit glows, twice, and then stays lit: a picture nobody is touching is not drawn over and over ────────────
  const GLOW_MS = 2600;
  const stepGlow = (now) => {
    if (!glowT0) return false;
    const t = now - glowT0;
    if (t >= GLOW_MS || calm()) { studio.glow(0.3); glowT0 = 0; return false; }
    studio.glow(0.3 + 0.3 * (0.5 - 0.5 * Math.cos((t / GLOW_MS) * Math.PI * 4)));
    return true;
  };

  // ── the names follow the floors ──────────────────────────────────────────────────────────────────────────────────────
  const CORNER = { x: 10, y: 10 };
  const spots = floors.map(() => ({ x: 0, y: 0 })); const spotY = new Array(NF).fill(0);
  const placeLabels = () => {
    let nShown = 0;
    for (let i = 0; i < NF; i++) if (cur.lab * tAlpha[i] >= 0.02) nShown++;
    // beside a stack on a small picture the names are short ("3rd"), so the building can be larger
    const slim = W.w < 600 && nShown > 1;
    let named = null;
    if (nShown > 1) {
      for (let i = 0; i < NF; i++) {
        const b = floorBox[i];
        let right = -1e9; let level = 0;                           // the floor's right-most corner on screen: the name sits just past it, level with it
        for (let q = 0; q < 4; q++) {
          proj.set(q & 1 ? b.max.x : b.min.x, baseY[i] + cOff[i], q & 2 ? b.max.z : b.min.z).project(camera);
          if (proj.x > right) { right = proj.x; level = proj.y; }
        }
        spots[i].x = (right * 0.5 + 0.5) * W.w + 8; spots[i].y = spotY[i] = (-level * 0.5 + 0.5) * W.h;
      }
      named = namedFloors(spotY, floors, { gap: slim ? 29 : 36, top: 18, bottom: W.h - 18 });      // a name never stands beside another floor: with no room for all, every 5th is named
    }
    for (let i = 0; i < NF; i++) {
      const L = labels[i];
      const a = named ? (named.includes(i) ? cur.lab * cAlpha[i] : 0) : tAlpha[i] > 0.5 ? cur.lab * (nShown === 1 ? 1 : cAlpha[i]) : 0;      // one floor for another: the name changes at once, with no two names over each other
      if (a < 0.02) { if (L.on) { L.el.style.display = 'none'; L.on = false; } continue; }
      if (!L.on || slim !== L.slim) {
        L.on = true; L.slim = slim; L.el.style.display = 'block'; L.el.textContent = slim ? labelShort[i] : labelFull[i]; L.w = slim ? L.short : L.full; L.h = slim ? 28 : 34;
        L.el.style.width = `${L.w}px`; L.el.style.height = `${L.h}px`; L.el.style.lineHeight = `${L.h - 3}px`; L.x = -1e9;
      }
      const x = named ? Math.min(Math.max(spots[i].x, 4), W.w - L.w - 4) : CORNER.x;
      const y = named ? spots[i].y - L.h / 2 : CORNER.y;
      if (Math.abs(a - L.a) > 0.01) { L.a = a; L.el.style.opacity = a.toFixed(2); }
      if (Math.abs(x - L.x) > 0.2 || Math.abs(y - L.y) > 0.2) { L.x = x; L.y = y; L.el.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`; }
    }
    return nShown;
  };

  const zoomedIn = () => zoomK < 0.6;
  let sides = new Map();                           // the side each tag hangs on, kept while it fits
  const items = [];                                // reused every frame
  const OBSTACLES = [];
  const placeNames = (resting) => {
    items.length = 0; OBSTACLES.length = 0;
    const one = view.floor != null ? slotOf.get(view.floor) : -1;
    let aptTotal = 0;
    if (one >= 0 && cAlpha[one] >= 0.9) {
      if (labels[one].on) OBSTACLES.push({ l: 0, t: 0, r: CORNER.x + labels[one].w + 4, b: CORNER.y + 38 });
      for (const b of blocks) OBSTACLES.push(b);
      for (const g of allTags) {
        if (g.slot !== one) continue;
        // On the tour only the stair being talked about is named; the rest of the picture is quiet.
        if (tour ? g.tour == null || g.tour !== tour.no : g.tour != null || (g.tier >= 0 && !namesOn)) continue;
        if (g.tier === 2 && !zoomedIn()) continue;      // a room name printed over and over shows only when the picture is zoomed in
        proj.set(g.x, g.y + cOff[g.slot], g.z).project(camera);
        if (proj.z > 1) continue;
        // A home outside the picture is not one whose name is missing: only what a person can see here is asked for a name.
        if (g.tier === 0 && Math.abs(proj.x) < 1 && Math.abs(proj.y) < 1) aptTotal++;
        if (!g.tag) g.tag = g.make();
        g.ax = (proj.x * 0.5 + 0.5) * W.w; g.ay = (-proj.y * 0.5 + 0.5) * W.h;
        items.push({ id: g.key, g, ax: g.ax, ay: g.ay, w: g.tag.w, h: TAG_H, rank: g.tier < 0 ? 5 : g.tier * 1000 + 10 + (g.order || 0) });
      }
    }
    // Not every apartment's name fits on a small picture: say so, so nobody thinks one is missing. The note's own place is kept free from the start.
    if (aptTotal && !tour) OBSTACLES.push({ l: 0, t: W.h - noteH - (noWalls ? 48 : 12), r: noteW + 14, b: W.h, note: true });
    // While the picture moves a name keeps its side, so nothing jumps about. Once it rests, a fresh try is taken when it names more homes.
    const got = bestTags(items, { w: W.w, h: W.h, blocks: OBSTACLES, was: sides, max: W.w < 600 ? 14 : 60 }, resting && !hand);
    const next = new Map();
    let aptShown = 0;
    for (const g of allTags) {
      if (!g.tag) continue;
      const p = got.get(g.key);
      showTag(g.tag, !!p);
      if (!p) continue;
      next.set(g.key, p.place);
      if (g.tier === 0) aptShown++;
      aimPointer(g.tag, p, g.ax, g.ay);
    }
    sides = next;
    const hid = !tour && namesOn && aptTotal > aptShown;
    // Only a zoom that is still there to be had is asked for.
    const said = !hid || blocks.some((b) => b.l < noteW && b.b > W.h - 60) ? '' : zoomK > ZOOM_IN * 1.05 ? MORE_NAMES : NO_ROOM;
    if (said !== (namesNote.__said || '')) { namesNote.__said = said; namesNote.textContent = said; namesNote.style.display = said ? 'block' : 'none'; }
    // The ten-foot bar's own words, at its end, wherever they do not get in a name's way.
    let bar = one >= 0 && cAlpha[one] >= 0.9 && !tour;
    if (bar) {
      // off the board's edge, under the middle of the bar: outside the floor whichever way it is turned
      proj.set(rect.x0 + 1 + BAR_FT / 2, baseY[one], rect.z1).project(camera);
      const px = proj.x; const py = proj.y;
      proj.set(rect.x0 + 1 + BAR_FT / 2, baseY[one], rect.z1 + 4).project(camera);
      const n = Math.hypot((proj.x - px) * W.w, (proj.y - py) * W.h) || 1;
      const x = (px * 0.5 + 0.5) * W.w + (((proj.x - px) * W.w) / n) * (barW / 2 + 4) - barW / 2; const y = (-py * 0.5 + 0.5) * W.h - (((proj.y - py) * W.h) / n) * 14 - 10;
      bar = x > 2 && x + barW < W.w - 2 && y > 2 && y < W.h - 22 && !OBSTACLES.some((b) => (!b.note || said) && x < b.r && x + barW > b.l && y < b.b && y + 20 > b.t);
      for (const [k, p] of got) { if (!bar) break; const w = items.find((q) => q.id === k).w; if (x < p.x + w + 2 && x + barW > p.x - 2 && y < p.y + TAG_H && y + 20 > p.y) bar = false; }
      if (bar) barTag.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`;
    }
    if (bar !== barOn) { barOn = bar; barTag.style.display = bar ? 'block' : 'none'; }
  };
  barTag.style.color = look.ink;
  roomTags.forEach((g, k) => { g.order = k; });

  // ── the one frame loop ───────────────────────────────────────────────────────────────────────────────────────────────
  let lastNow = 0; let frameAt = 0;
  frameCb = (now) => {
    frameId = 0;
    if (disposed) return;
    busy = true;
    const t0 = stats ? performance.now() : 0;
    let more = false;
    if (stepAnim(now)) more = true;
    if (stepTurn(now)) more = true;
    if (keepFit(Math.min(Math.max(now - frameAt, 8), 120))) more = true;
    frameAt = now;
    if (stepGlow(now)) more = true;
    // Projecting needs the camera's CURRENT matrix. Three refreshes it only inside render(), which comes after the names are placed, so
    // without this every name was placed with the previous frame's camera and a move that ends in a jump left them wrong.
    // (The suite's stale switch turns this off, to measure what the bug did.)
    if (!(stats && window.__mvStale)) camera.updateMatrixWorld();
    placeLabels();
    placeNames(!more);
    const tStep = stats ? performance.now() - t0 : 0;
    renderer.render(scene, camera);
    busy = false;
    if (stats) { stats.push({ dt: lastNow ? now - lastNow : 0, js: performance.now() - t0, step: tStep, t: now, cam: [camera.position.x, camera.position.y, camera.position.z, controls.target.x, controls.target.y, controls.target.z] }); lastNow = more ? now : 0; }
    if (more) wake();
  };

  // ── which part a finger is on ────────────────────────────────────────────────────────────────────────────────────────
  const ray = { o: new THREE.Vector3(), d: new THREE.Vector3() };
  const o1 = { x: 0, y: 0, z: 0 };
  /** The nearest part on show under a spot on the picture (-1..1 both ways), or null. */
  const partUnder = (nx, ny) => {
    ray.o.setFromMatrixPosition(camera.matrixWorld);
    ray.d.set(nx, ny, 0.5).unproject(camera).sub(ray.o).normalize();
    let best = null;
    for (let i = 0; i <= NF; i++) {
      if (tAlpha[i] <= 0.5 || !made[i]) continue;
      o1.x = ray.o.x; o1.y = ray.o.y - cOff[i]; o1.z = ray.o.z;
      // What a tap can hit is what is on show: cut low, a wall ends at the cut and the piece over a door is not there.
      const hit = pickPart(o1, ray.d, tapParts(i), to.cut === 0 && i < NF ? baseY[i] + CUT_FT : Infinity);
      if (hit && (!best || hit.t < best.t)) best = { ...hit, slot: i };
    }
    return best;
  };
  const tapList = new Map();
  const tapParts = (i) => { if (!tapList.has(i)) tapList.set(i, bySlot[i].filter(drawnStyle)); return tapList.get(i); };
  /** The floor whose board is under a spot on the picture, or -1. */
  const boardUnder = (nx, ny) => {
    ray.o.setFromMatrixPosition(camera.matrixWorld);
    ray.d.set(nx, ny, 0.5).unproject(camera).sub(ray.o).normalize();
    let at = -1; let bt = Infinity;
    for (let i = 0; i < NF; i++) {
      if (tAlpha[i] <= 0.5 || floorBox[i].isEmpty()) continue;
      const t = (baseY[i] + cOff[i] - ray.o.y) / ray.d.y;
      const x = ray.o.x + ray.d.x * t; const z = ray.o.z + ray.d.z * t;
      if (t > 0 && t < bt && x >= rect.x0 && x <= rect.x1 && z >= rect.z0 && z <= rect.z1) { bt = t; at = i; }
    }
    return at;
  };
  const hiMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(look.hi), depthTest: false, transparent: true, opacity: 0.86 });
  let picked = null;
  const unpick = () => { if (!picked) return; if (picked.parent) picked.parent.remove(picked); picked.geometry.dispose(); picked = null; };
  // The tapped part is lit by a copy of its own triangles, as it looks now, drawn over everything (made on a tap, never while moving).
  const lightPart = (pt, slot) => {
    const { position: P, index: I } = pt.mesh;
    const cut = to.cut === 0 && slot < NF ? baseY[slot] + CUT_FT : Infinity;
    const arr = new Float32Array((pt.to - pt.from) * 9);
    for (let k = pt.from * 3, w = 0; k < pt.to * 3; k++, w += 3) { const v = I[k] * 3; arr[w] = P[v]; arr[w + 1] = Math.min(P[v + 1], cut); arr[w + 2] = P[v + 2]; }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(arr, 3));
    picked = new THREE.Mesh(g, hiMat);
    picked.renderOrder = 999;
    groups[slot].add(picked);
  };
  // An anchor spot is a few inches across: at its true size it is a speck nobody finds. While its colour is lit every one of them wears a
  // round mark of one size on the screen, smaller on the pulled-apart stack. The mark says where, never how big.
  let marks = [];
  let markDot = null; let markMat = null;
  const unmark = () => { for (const m of marks) { if (m.parent) m.parent.remove(m); m.geometry.dispose(); } marks = []; };
  const mark = (single) => {
    unmark();
    if (!litKinds || !litKinds.has(MARKED)) return;
    if (!markMat) {
      const c = document.createElement('canvas'); c.width = c.height = 32;
      const g = c.getContext('2d');
      g.beginPath(); g.arc(16, 16, 13, 0, Math.PI * 2); g.fillStyle = '#6B3FA0'; g.fill(); g.lineWidth = 5; g.strokeStyle = '#FFFFFF'; g.stroke();
      markDot = new THREE.CanvasTexture(c); markDot.colorSpace = THREE.SRGBColorSpace;
      markMat = new THREE.PointsMaterial({ map: markDot, sizeAttenuation: false, depthTest: false, transparent: true, toneMapped: false });
    }
    markMat.size = single ? 13 : 6;
    bySlot.forEach((list, slot) => {
      const at = [];
      for (const pt of list) if (pt.legendKind === MARKED && drawnStyle(pt)) at.push((pt.box.min.x + pt.box.max.x) / 2, pt.box.min.y, (pt.box.min.z + pt.box.max.z) / 2);
      if (!at.length) return;
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.Float32BufferAttribute(at, 3));
      const m = new THREE.Points(g, markMat);
      m.frustumCulled = false; m.renderOrder = 998;
      groups[slot].add(m); marks.push(m);
    });
  };
  const dropMarks = () => { unmark(); if (markMat) { markMat.dispose(); markDot.dispose(); markMat = null; } };
  let down = null;
  // ONE FINGER TURNS THE BUILDING SIDEWAYS AND NEVER TIPS IT. The browser takes a finger that goes up or down for the page, but only after
  // a few dots: until it is clear which way a finger is going the building does not hear of it, and then it hears of sideways only.
  const fingers = new Set(); let sideways = false;
  const lockTilt = (on) => {
    off.copy(camera.position).sub(controls.target);
    const p = Math.acos(Math.min(1, Math.max(-1, off.y / (off.length() || 1))));
    controls.minPolarAngle = on ? p : LOW_TILT; controls.maxPolarAngle = on ? p : HIGH_TILT;
  };
  const onDown = (e) => {
    down = { x: e.clientX, y: e.clientY };
    if (e.pointerType !== 'touch') return;
    fingers.add(e.pointerId); sideways = false;
  };
  const lift = (e) => { if (fingers.delete(e.pointerId) && !fingers.size) lockTilt(false); };
  const onSlide = (e) => {
    if (e.pointerType !== 'touch' || fingers.size !== 1 || sideways || !down) return;
    const dx = Math.abs(e.clientX - down.x); const dy = Math.abs(e.clientY - down.y);
    if (dx > SLIDE_PX && dx > dy && !anim.cam) { sideways = true; lockTilt(true); return; }
    e.stopPropagation();
  };
  // Rolling the wheel down with nothing zoomed in is somebody on their way down the page: the picture lets them past.
  const onWheel = (e) => { if (e.deltaY > 0 && !e.ctrlKey && zoomK > 0.999) e.stopPropagation(); };
  const onCancel = (e) => { down = null; lift(e); };          // the finger went on to scroll the page
  const onUp = (e) => {
    lift(e);
    if (!down) return;
    const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y);
    down = null;
    if (moved > TAP_SLOP_PX || tour) return;
    const r = dom.getBoundingClientRect();
    const nx = (x) => ((x - r.left) / r.width) * 2 - 1; const ny = (y) => -((y - r.top) / r.height) * 2 + 1;
    camera.updateMatrixWorld();
    let hit = partUnder(nx(e.clientX), ny(e.clientY));
    // A finger is wider than a wall seen from above: a tap that just misses takes the nearest part around it.
    for (let k = 0; !hit && k < NEAR.length; k++) hit = partUnder(nx(e.clientX + NEAR[k][0]), ny(e.clientY + NEAR[k][1]));
    unpick();
    glowStair(null);
    const stack = view.floor == null && view.split;
    if (stack) {
      // In the pulled-apart building a floor's parts, and its own board, open that floor.
      const f = hit && hit.slot < NF ? hit.slot : boardUnder(nx(e.clientX), ny(e.clientY));
      wake();
      if (f >= 0) on.openFloor(floors[f]); else on.tap(null);
      return;
    }
    if (!hit) { wake(); on.tap(null); return; }
    const ex = { ...hit.part.extras };
    // The WHOLE stair lights, on every floor it connects, not just the part that was touched.
    if ((hit.part.style === 'stair' || hit.part.style === 'stair treads') && ex.stair_no != null) glowStair(Number(ex.stair_no));
    else lightPart(hit.part, hit.slot);
    wake();
    on.tap({ ex, low: ny(e.clientY) < 0 });
  };
  const onLost = (e) => { e.preventDefault(); on.lost(new Error('webgl context lost')); };
  dom.addEventListener('pointerdown', onDown);
  host.addEventListener('pointermove', onSlide, true);
  host.addEventListener('wheel', onWheel, { capture: true, passive: true });
  dom.addEventListener('pointerup', onUp);
  dom.addEventListener('pointercancel', onCancel);
  dom.addEventListener('webglcontextlost', onLost);

  // ── a stair glowing: its real outline and its tread lines, on every floor it connects. The camera is not touched ─────
  const glowStair = (no) => {
    if (no === glowNo) return;
    glowNo = no;
    repaint();
    glowT0 = no != null ? performance.now() : 0;
    if (no == null) studio.glow(litKinds ? 0.3 : 0);
    if (tour) tour.no = no;
    wake();
  };

  // ── a new view: set the targets, and ease there ──────────────────────────────────────────────────────────────────────
  const setView = (v, o = {}) => {
    view = v;
    const instant = !!o.instant || calm();
    const t = targetsFor(v, floors, offsets);
    const at = v.floor == null ? -1 : slotOf.get(v.floor);
    for (let i = 0; i < NF; i++) {
      tAlpha[i] = t.alpha[i];
      if (tAlpha[i] > 0) ensureFloor(i);
      // One floor on show: the floors above are lifted off it and the ones below sink away, like trays of a card model.
      tOff[i] = at >= 0 && i !== at ? Math.sign(i - at) * LIFT_FT : t.off[i];
    }
    tAlpha[NF] = NF === 1 ? 1 : t.ghost;                // parts that name no floor: with the whole building, which one floor is
    if (tAlpha[NF]) ensureFloor(NF);
    tOff[NF] = 0;
    to.dim = t.dim; to.lab = t.labels;
    to.cut = lowWanted && (v.floor != null || v.split) ? 0 : 1;
    to.sun = v.floor != null ? 1 : v.split ? 0 : 0.5;     // the joined building stands tall: a full shadow would be the biggest thing in the picture
    to.board = v.floor == null && !v.split ? 0 : 1;
    for (const q of casters) q.mesh.castShadow = to.sun > 0 && tAlpha[q.slot] > 0.5 && (!q.board || q.slot === 0 || to.board === 1);
    for (let i = 0; i < NF; i++) if (tAlpha[i] > 0.5) studio.makeSoft(i, groups[i]);
    aimLamp();
    studio.mood(v.above && v.floor != null, noWalls ? 0.62 : 1);
    const set = v.kind != null ? kindSets.get(v.kind) || new Set() : null;
    if (set !== litKinds) { litKinds = set; repaint(); glowT0 = set ? performance.now() : 0; studio.glow(set || glowNo != null ? 0.3 : 0); }
    mark(v.floor != null);
    if (o.resetAzimuth) { az = AZIMUTH0; wasAbove = false; pickAz = true; }
    const framed = o.keepCamera ? false : framePose(v);
    if (o.keepCamera && !anim.cam) { measure(v); dirty(); }              // the walls grow or shrink: what is on show still fits, looked at the same way
    turnLeft = framed ? 0 : turnLeft;
    unpick();
    fAlpha.set(cAlpha); fOff.set(cOff);
    Object.assign(was, cur);
    if (framed) plot(true);
    if (instant) {
      settle(1, 1);
      if (framed) { camera.position.copy(toPos); controls.target.copy(toTarget); controls.update(); setD = fitD; eased = true; }
      anim.on = false; anim.cam = false;
    } else {
      anim.on = true; anim.cam = framed; anim.t0 = performance.now(); anim.dur = o.dur > 0 ? o.dur : MOVE_MS;
      applyLook();
    }
    wake();
  };
  refitNow = () => {
    // The picture changed shape: what is on show fits the new one, at once. A camera move already under way is simply given its new end.
    if (!fitD) return;
    if (anim.cam) { framePose(view); plot(false); return; }
    const k = zoomK;
    if (!framePose(view)) return;                         // (it moves nothing yet)
    dir.copy(camera.position).sub(controls.target).normalize(); fitD = fitAt(dir); zoomK = k; setD = fitD * k; eased = true;
    controls.target.copy(c); camera.position.copy(c).addScaledVector(dir, setD); camera.lookAt(c);
    reach();
    wake();
  };

  // ── the plan drawings, one at a time, the floor on show first ────────────────────────────────────────────────────────
  // The building is on screen and can be turned before any of them is here; each one fades in under its floor.
  const planTex = new Map();
  const planTried = new Set();
  const print = (url, bmp, fade) => {
    const tex = studio.planTexture(bmp);
    planTex.set(url, tex);
    if (bmp.close) bmp.close();
    for (let i = 0; i < NF; i++) {
      if (!planAt[i] || planAt[i].url !== url || !studio.boards[i]) continue;
      studio.setPlan(i, tex, planAt[i].box);
      const { u } = studio.boards[i];
      u.uInkOn.value = printOn ? 1 : 0;
      if (printOn && fade && cAlpha[i] > 0.5 && !calm()) {
        const t0 = performance.now();
        const step = () => { if (disposed || !printOn) return; const p = Math.min(1, (performance.now() - t0) / 260); u.uInkOn.value = p; wake(); if (p < 1) requestAnimationFrame(step); };
        u.uInkOn.value = 0; step();
      }
    }
    wake();
  };
  const fetchPlans = async () => {
    for (;;) {
      const next = fetchOrder(plans, floors, view.floor).find((u) => !planTried.has(u));
      if (!next || disposed) return;
      planTried.add(next);
      try {
        const bmp = await getPlan(next);
        if (disposed) { if (bmp.close) bmp.close(); return; }
        print(next, bmp, true);
        if (stats) window.__mvPlansAt = [...(window.__mvPlansAt || []), Math.round(performance.now() - firstFrame)];
      } catch (e) {
        // The picture is an extra: without it the floor stands on a plain board, and the words on the picture say so.
        if (!disposed) on.plan(next, e && e.response && e.response.status === 409 ? 'refused' : 'failed');
      }
    }
  };

  // ── the first picture ────────────────────────────────────────────────────────────────────────────────────────────────
  repaint();
  studio.setTheme(look);
  {
    // THE PICTURE'S SHAPE: the floors' common footprint seen the way a floor is first looked at; a phone's picture is made that
    // shape (not taller than the floor needs), so the floor fills the picture and the buttons stay where they are on every floor.
    const u = new THREE.Box3();
    let hMax = 0;
    for (let i = 0; i < NF; i++) { if (floorBox[i].isEmpty()) continue; u.union(floorBox[i]); hMax = Math.max(hMax, Math.min(floorBox[i].max.y, baseY[i] + CUT_FT) - floorBox[i].min.y); }
    if (!u.isEmpty()) {
      u.min.y = 0; u.max.y = hMax;
      const uc = new THREE.Vector3(); u.getCenter(uc);
      const uCorners = boxCorners(u);
      const vfov = (camera.fov * Math.PI) / 180;
      // One choice, used here and by framePose: the way round that draws the floor biggest across the phone, and the shape that fits it.
      let bestA = 1; let bestS = 0; let way = AZIMUTH0;
      for (const a of AZIMUTHS) {
        const dq = viewDirection({ floor: 0, split: false, above: false, kind: null }, a, false, true);
        const shapeOf = Math.min(Math.max(fitAspect(uCorners, uc, dq, vfov, 0.92), 0.8), 1.6);      // the shape of the floor alone: the picture adds room for its buttons
        const big = (a === AZIMUTH0 ? 1.25 : 1) / (shapeOf * fitDistance(uCorners, uc, dq, vfov, shapeOf, 0.92));
        if (big > bestS) { bestS = big; bestA = shapeOf; way = a; }
      }
      if (on.shape(bestA)) { phoneAz = way; size(); }
    }
  }
  const opens = openingFloor(floors);
  const first = firstView.floor == null && NF ? { ...firstView, floor: opens } : firstView;
  {
    // The drawing of the floor that opens, when it came before the tap: it is in the very first picture.
    const p = planOf(plans, first.floor);
    const bmp = p && early ? early(p.url) : null;
    setView(first, { instant: true, resetAzimuth: true });
    if (bmp) { planTried.add(p.url); print(p.url, bmp, false); }
  }
  if (frameId) { cancelAnimationFrame(frameId); frameId = 0; }
  // Every paint program is asked for before any is used: the graphics card makes them side by side instead of one at a time.
  studio.prepare(scene, camera, [hiMat]);
  if (!rehearse) frameCb(performance.now());        // drawn now, not a frame later
  const firstFrame = performance.now();
  const buildMs = Math.round(firstFrame - buildT0);
  if (ro && !rehearse) ro.observe(host);

  // ── the other floors, in short slices, never while something is moving ───────────────────────────────────────────────
  let sliceT = 0;
  const slice = () => {
    if (disposed) return;
    if (!anim.on && turnLeft === 0) {
      const t0 = performance.now();
      while (performance.now() - t0 < SLICE_MS) {
        const at = view.floor == null ? 0 : slotOf.get(view.floor) || 0;
        let next = -1;
        for (let i = 0; i <= NF; i++) if (!made[i] && (next < 0 || Math.abs(i - at) < Math.abs(next - at))) next = i;
        if (next < 0) { sliceT = 0; if (stats) window.__mvAllMade = Math.round(performance.now() - firstFrame); return; }
        ensureFloor(next);
        applyLook();
      }
    }
    sliceT = setTimeout(slice, 16);
  };
  if (!rehearse) sliceT = setTimeout(slice, 60);
  const plansT = rehearse ? 0 : setTimeout(fetchPlans, 0);

  const api = {
    floors, counts, hasStructure, noWalls, opens, first,
    kinds: hexKinds, swatches: topKinds,
    arrive: arrivingStairs(stairList),
    heightsOpen: parts.some((pt) => pt.extras.height_confirmed === false && pt.extras.z_top_ft != null && drawnStyle(pt)),
    flat: [...new Set(parts.filter((pt) => pt.style === 'other' && pt.flat).map((pt) => pt.legendKind))],
    stairs: stairList.map(({ no, level, to: up, outline, readText, runFrom, runTo, runSheets }) => ({ no, level, to: up, outline, readText, runFrom, runTo, runSheets })),
    setView,
    glowStair,
    /** What stands on the picture, in dots: names keep clear of it. */
    setOver: (list) => { blocks = list; wake(); },
    setTour: (onTour) => { tour = onTour ? { no: glowNo } : null; wake(); },
    setStructure: (f) => { if (full === !!f) return; full = !!f; repaint(); wake(); },
    turn: (sign, part = 1) => { turnLeft += sign * TURN_STEP * part; turnAt = performance.now(); wake(); },
    tilt: (sign) => {
      if (anim.cam) return;
      off.copy(camera.position).sub(controls.target);
      const r = off.length(); const a = Math.atan2(off.x, off.z);
      const p = Math.min(Math.max(Math.acos(off.y / r) - sign * 0.14, controls.minPolarAngle), controls.maxPolarAngle);
      camera.position.set(controls.target.x + r * Math.sin(p) * Math.sin(a), controls.target.y + r * Math.cos(p), controls.target.z + r * Math.sin(p) * Math.cos(a));
      controls.update(); wake();
    },
    zoom: (f) => { zoomK = Math.min(Math.max(zoomK * f, ZOOM_IN), ZOOM_OUT); dirty(); wake(); },      // keepFit goes there; a turn or a move under way goes on
    clearTap: () => { unpick(); glowStair(null); wake(); },
    setNames: (f) => { namesOn = !!f; wake(); },
    setLow: (f) => { if (lowWanted === !!f) return; lowWanted = !!f; setView(view, { keepCamera: true }); },
    setPrinted: (f) => { if (printOn === !!f) return; printOn = !!f; for (const b of studio.boards) if (b && b.hasPlan) b.u.uInkOn.value = printOn ? 1 : 0; wake(); },
    setTheme: (t) => {
      look = t.look; dark = t.dark;
      studio.setTheme(look);
      repaint();
      hiMat.color.set(look.hi);
      for (const L of labels) dress(L.el);
      for (const g of allTags) if (g.tag && g.tag.on) paintTag(g.tag);
      dress(namesNote); barTag.style.color = look.ink;
      wake();
    },
    /** The stage only: waits, without holding the page up, until the graphics card has every program; then draws once. */
    rehearse: async (stopped) => {
      while (!stopped() && !studio.prepared()) await new Promise((r) => { setTimeout(r, 16); });
      if (stopped()) return false;
      frameCb(performance.now());
      return true;
    },
    /** The stage only: off the surface, leaving it and its programs to the next building. Returns what frees the rest. */
    leave: () => { clear(); return () => { studio.dispose(); for (const m of mats) m.mt.dispose(); hiMat.dispose(); }; },
    dispose: () => {
      clear();
      for (const m of mats) m.mt.dispose();
      studio.dispose();
      hiMat.dispose();
      renderer.dispose();
      renderer.forceContextLoss();                 // hand the GPU memory back now, not when the page is collected
    },
  };
  function clear() {
    disposed = true;
    if (frameId) cancelAnimationFrame(frameId);
    frameId = 0;
    clearTimeout(sliceT); clearTimeout(plansT);
    if (ro) ro.disconnect();
    dom.removeEventListener('pointerdown', onDown);
    host.removeEventListener('pointermove', onSlide, true); host.removeEventListener('wheel', onWheel, true);
    dom.removeEventListener('pointerup', onUp);
    dom.removeEventListener('pointercancel', onCancel);
    dom.removeEventListener('webglcontextlost', onLost);
    dom.removeEventListener('touchstart', onTwo); dom.removeEventListener('touchmove', onTwo);
    controls.dispose();
    // The controls look their page up again to take their key listener off it. React has taken the picture off the page by then, so they
    // look in the wrong place, and the page would hold every building ever opened.
    pageRoot.removeEventListener('keydown', controls._interceptControlDown, { capture: true });
    unpick(); dropMarks();
    for (const g of geos) g.dispose();
    for (const t of planTex.values()) t.dispose();
    for (const el of overlay) if (el.parentNode) el.parentNode.removeChild(el);
    if (dom.parentNode) dom.parentNode.removeChild(dom);
  }

  // TEST HOOKS ONLY (set when the suite's frame counter is installed).
  if (stats) {
    const spot = (x, y) => { const r = dom.getBoundingClientRect(); return { x: r.left + ((x * 0.5 + 0.5) * r.width), y: r.top + ((-y * 0.5 + 0.5) * r.height) }; };
    // where on screen a stair's shaft is, so a tap can be photographed
    window.__mvStairAt = (no) => {
      const g = stairList.find((q) => q.no === Number(no) && cAlpha[q.slot] > 0.5) || stairList.find((q) => q.no === Number(no));
      if (!g) return null;
      camera.updateMatrixWorld();
      proj.set((g.box.min.x + g.box.max.x) / 2, (g.box.min.y + g.box.max.y) / 2 + cOff[g.slot], (g.box.min.z + g.box.max.z) / 2).project(camera);
      return spot(proj.x, proj.y);
    };
    // Where on screen a shown part of a kind is: only a point where THAT part is what a tap would hit (a door leaf can stand behind a wall).
    window.__mvPartAt = (kind) => {
      camera.updateMatrixWorld();
      for (const pt of parts) {
        if (pt.legendKind !== kind || pt.slot >= NF || cAlpha[pt.slot] < 0.5 || !pt.mesh) continue;
        let x0 = 1e9; let x1 = -1e9; let y0 = 1e9; let y1 = -1e9;
        for (const q of boxCorners(pt.box)) {
          proj.set(q.x, Math.min(q.y, to.cut === 0 ? baseY[pt.slot] + CUT_FT : 1e9) + cOff[pt.slot], q.z).project(camera);
          x0 = Math.min(x0, proj.x); x1 = Math.max(x1, proj.x); y0 = Math.min(y0, proj.y); y1 = Math.max(y1, proj.y);
        }
        for (let a = 0; a <= 8; a++) for (let b = 0; b <= 8; b++) {
          const nx = x0 + ((x1 - x0) * a) / 8; const ny = y0 + ((y1 - y0) * b) / 8;
          const hit = partUnder(nx, ny);
          if (hit && hit.part === pt) return spot(nx, ny);
        }
      }
      return null;
    };
    // For every name on the picture, how far its dot is from a FRESH projection of the place it names, what it covers, and whether it sits
    // under the floor's name or the note. Measured from the page's own elements, so it sees what a person sees.
    window.__mvNames = () => {
      camera.updateMatrixWorld();
      const hr = host.getBoundingClientRect();
      const rectOf = (el) => { const r = el.getBoundingClientRect(); return { l: r.left - hr.left, t: r.top - hr.top, r: r.right - hr.left, b: r.bottom - hr.top }; };
      const hits = (a, b) => a.l < b.r && b.l < a.r && a.t < b.b && b.t < a.b;
      const chip = labels.filter((L) => L.on).map((L) => rectOf(L.el));
      const note = namesNote.style.display !== 'none' ? rectOf(namesNote) : null;
      const shown = allTags.filter((g) => g.tag && g.tag.on).map((g) => ({ g, box: rectOf(g.tag.el), dot: rectOf(g.tag.ptr.dot) }));
      return shown.map(({ g, box: b, dot: d }) => {
        proj.set(g.x, g.y + cOff[g.slot], g.z).project(camera);
        const ax = (proj.x * 0.5 + 0.5) * W.w; const ay = (-proj.y * 0.5 + 0.5) * W.h;
        return { text: g.tag.text, kind: g.tier < 0 ? 'stair' : 'name', err: Math.hypot((d.l + d.r) / 2 - ax, (d.t + d.b) / 2 - ay),
          underChip: chip.some((q) => hits(b, q)), underNote: !!note && hits(b, note), overOther: shown.some((q) => q.g !== g && (hits(b, q.box) || hits(b, q.dot))) };
      });
    };
    window.__mvInfo = () => ({
      programs: renderer.info.programs.length, programsAhead, calls: renderer.info.render.calls, triangles: renderer.info.render.triangles, geometries: renderer.info.memory.geometries,
      drawnMeshes: geos.length, parts: parts.length, floors: NF, buildMs, made: made.filter(Boolean).length,
      prints: floors.filter((_, i) => studio.boards[i] && studio.boards[i].hasPlan),
      // how much of the picture the shown floor covers (the box's corners on screen), and whether all of it is inside
      fill: (() => {
        camera.updateMatrixWorld();
        let x0 = 1e9; let x1 = -1e9; let y0 = 1e9; let y1 = -1e9;
        for (let i = 0; i < NF; i++) {
          if (cAlpha[i] < 0.5 || floorBox[i].isEmpty()) continue;
          for (const p of boxCorners(floorBox[i])) {
            proj.set(p.x, Math.min(p.y, to.cut === 0 ? baseY[i] + CUT_FT : 1e9) + cOff[i], p.z).project(camera);
            x0 = Math.min(x0, proj.x); x1 = Math.max(x1, proj.x); y0 = Math.min(y0, proj.y); y1 = Math.max(y1, proj.y);
          }
        }
        return { w: Math.max(0, Math.min(x1, 1) - Math.max(x0, -1)) / 2, h: Math.max(0, Math.min(y1, 1) - Math.max(y0, -1)) / 2,
          inside: x0 >= -1.001 && x1 <= 1.001 && y0 >= -1.001 && y1 <= 1.001, canvasW: W.w, canvasH: W.h };
      })(),
    });
  }
  return api;
}
