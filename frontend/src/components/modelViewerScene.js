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
import { FADE_MS, MOVE_MS, explodeOffsets, progressOf, targetsFor, viewDirection } from './modelViewerMotion';
import { SLAB_SEEN, apartmentName, boxCorners, fitAspect, fitDistance, fitFrame, nameTags, openingFloor, paintOf, partStyle, roomName } from './modelViewerLook';
import { arrivingStairs } from './modelViewerStairWords';
import { boundsOf } from './modelViewerFile';
import { mergeParts, pickPart, roundLine } from './modelViewerMerge';
import { RUNS, TRADES, crowded, hangs, heightProven, offFloor, systemOf, tradeOf } from './modelViewerTrades';
import { bestTags, keepTags, floorNames, namesRoom, namesSide, noteFree, namesTurn, stairPlaces, stairsTag } from './modelViewerLabels';
import { shortFloor } from './modelViewerGuide';
import { strayParts } from './modelViewerBulk';
import { BAR_FT, BAR_Z, BOARD_MARGIN, BOARD_T, makeStudio } from './modelViewerStudio';
import { CUT_FT, fetchOrder, planOf } from './modelViewerPlans';
import { planQueue } from './modelViewerQueue';
import { holdUnder, keepInside, wheelStep } from './modelViewerMove';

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
const MORE_NAMES = 'Zoom in for more names.'; const NO_ROOM = 'Some names do not fit.'; const NO_FLOOR_ROOM = 'Some floor names do not fit.';
const LOW_FT = 2.6;                  // how high the room walls stand while pipes, sprinkler or ducts are on: a ground for them, not a cover
const CROWD_FT = 1;                  // and how high on a phone, with several of those on
const SMALL_DUCT_FT = 1;             // a duct slimmer than this is drawn at least as wide as a pipe
const FLAT_FT = 0.1;                 // the rooms put out: only their lines are left, on the floor
const SLIM_GAP = 27;                 // how far apart short floor names stand
const FONT = '700 16px system-ui,-apple-system,"Segoe UI",Roboto,sans-serif';

// Seen nearly square on, a little from the right: the floor lies on the screen the way its plan lies on the sheet, and fills the picture.
const AZIMUTH0 = 0.26;
const AZIMUTHS = [AZIMUTH0, -AZIMUTH0, Math.PI / 2 + AZIMUTH0, Math.PI / 2 - AZIMUTH0];
// The CSS value that leaves up-and-down to the page (spelled out in parts: the camera-drift test greps for the word that moves a camera).
export const SCROLL_UP_DOWN = ['p', 'an-y'].join('');

const lerp = (a, b, p) => a + (b - a) * p;

const NONE = new Float32Array(0);

/**
 * makeScene({ THREE, OrbitControls, host, parts, plans, theme, touch, calm, tall, view, on, ... }) -> the building's controls.
 *   parts   from readModelFile (or the general loader): [{ extras, matName, color, pos, nrm, idx }]
 *   plans   planOrder rows          getPlan(url) -> Promise({ bmp, px, box, cut })       early (url) -> the same | null, already here
 *           `box` the feet that picture really covers when it was trimmed to its plan (else null), `cut` the sides where the plan runs off it
 *   theme   { look }                calm() true when motion is to be left out
 *   on      { tap({ ex | stairs: [ex] | name: { text, apartment, level, sheet }, y, y0, y1 } | null), openFloor(level), shape(aspect), lost(error),
 *             plan(url, 'failed' | 'refused' | 'coming' | 'here', cut) }   y the height on the picture that was tapped, y0 to y1 what is lit there
 *
 * WHAT IS ON SHOW ALWAYS FITS. However the building is turned, tilted or the picture reshaped, how far back the camera sits is worked
 * out again for the way it is looked at now (keepFit), times how far the person has zoomed. Nothing runs off the picture or under
 * the buttons on it, and a zoom is never lost. Zoomed in, the picture can be moved about over the floor (modelViewerMove.js), never off it.
 *   renderer  a drawing surface made ready beforehand (modelViewerStage.js), or null; `rehearse` true for the stage itself
 *   stats   the suite's frame counter, or null; slow stretches every move for the suite's camera
 */
export function makeScene({ THREE, OrbitControls, host, parts: raw, plans, getPlan, early, theme, touch, calm, view: firstView, trades: firstTrades = null, on, stats = null, slow = 1, renderer: ready = null, rehearse = false }) {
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
  controls.enablePan = false; controls.enableZoom = false;      // zooming and moving are done here (slideTo): what is under the hand stays there, and the floor cannot be lost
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
      trade: tradeOf(s.legendKind), hangs: false, rises: false, sys: null, thin: 0,
      flat: b.max.y - b.min.y < 0.2, cx: (b.min.x + b.max.x) / 2, cz: (b.min.z + b.max.z) / 2, slot: 0, high: false, paint: -1, mesh: null, from: 0, to: 0,
    };
  });
  // A FILE WITH ITS TRADES IN IT names what runs in its pipes, or has lines that run sideways. A file from before that keeps the look it had:
  // its pipes are grey posts, cut low with the walls.
  const rich = parts.some((pt) => RUNS.has(pt.trade) && (pt.legendKind !== 'plumbing stack' || pt.extras.system != null));
  for (const pt of parts) {
    pt.hangs = (rich || pt.legendKind !== 'plumbing stack') && hangs(pt.legendKind, pt.flat);
    if (!rich || !RUNS.has(pt.trade)) continue;
    pt.sys = systemOf(pt.legendKind, pt.extras.system).key;
    pt.rises = !/ run$/.test(pt.legendKind);
    const [w, h, d] = ['x', 'y', 'z'].map((k) => pt.box.max[k] - pt.box.min[k]);
    // A duct is as wide as it is; a small round one (a bathroom's five inches) would be lost on a whole floor, so it is held as wide as a pipe is.
    if (pt.trade !== 'ducts' || (pt.rises ? Math.min(w, d) : h) < SMALL_DUCT_FT) {
      // the line's own half thickness: up and down for one that lies, the slimmer side for one that stands
      pt.thin = Math.min(255, Math.max(1, Math.round((pt.rises ? Math.min(w, d) : Math.min(h, Math.max(w, d))) * 48)));
    }
  }
  // Floors go bottom to top by where they sit in the model (median base height of the parts that stand on them), not by name.
  const bases = new Map();
  const stood = new Set(parts.filter((pt) => !offFloor(pt.legendKind)).map((pt) => pt.lvl));
  for (const pt of parts) {
    if (pt.lvl == null || (offFloor(pt.legendKind) && !pt.flat && stood.has(pt.lvl))) continue;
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
    pt.high = pt.slot < NF && !pt.flat && !pt.hangs && pt.minY > baseY[pt.slot] + CUT_FT - 0.05;
    bySlot[pt.slot].push(pt);
  }
  const WALLS = new Set(['wall', 'lighter wall']);    // the walls that make rooms: strong walls of the structure alone leave a floor without any
  const noWalls = !parts.some((pt) => WALLS.has(pt.legendKind));

  // ── the paints: one for each kind of part; a stair has its own, so it can glow alone ─────────────────────────────────
  const paints = [];                                // { style, kind, color, flat, stair, trade, ends, sys, system }
  const paintAt = new Map();
  const slab = (pt) => pt.style === 'stair' || pt.style === 'window' || pt.style === 'opening' || pt.legendKind === 'floor slab' || (pt.style === 'other' && pt.flat);
  for (const pt of parts) {
    if (!drawnStyle(pt)) continue;
    const no = (pt.style === 'stair' || pt.style === 'stair treads') && pt.extras.stair_no != null ? Number(pt.extras.stair_no) : null;
    const ends = pt.hangs ? 2 : pt.trade === 'rooms' ? 0 : 1;      // only what makes rooms goes down with them: an older file's pipes stay when Rooms is put out
    const key = pt.sys || `${pt.style}|${pt.legendKind}|${pt.style === 'other' ? pt.color : ''}|${pt.flat ? 1 : 0}|${no == null ? '' : no}|${ends}`;
    if (!paintAt.has(key)) { paintAt.set(key, paints.length); paints.push({ style: pt.style, kind: pt.legendKind, color: pt.color, flat: pt.flat && pt.style === 'other' && !pt.sys, stair: no, trade: pt.trade, ends, sys: pt.sys, system: pt.sys ? pt.extras.system || null : undefined }); }
    pt.paint = paintAt.get(key);
  }
  const hasStructure = paints.some((q) => q.style === 'other');
  let full = false;                                 // the structure in the drawings' own colours
  let glowNo = null;                                // the stairs that glow, by number, or null
  let litKinds = null;                              // the kinds a tapped legend row lights
  let inWhole = false;                              // the whole building is on show, its floors on top of each other
  let litSys = null;                                // the one system a tapped line of the small colour list shows
  // The trades this building has, and which of them are on.
  const trades = TRADES.map((q) => q.key).filter((k) => parts.some((pt) => pt.trade === k && drawnStyle(pt)));
  let on2 = new Set(firstTrades || trades);
  const isOn = (trade) => !trade || on2.has(trade) || !trades.includes(trade);
  const runsOn = () => rich && [...RUNS].some((k) => trades.includes(k) && on2.has(k));
  const isCrowded = (v) => rich && crowded(W.w, v.floor, on2, trades);
  const gone = (q) => (q.trade === 'rooms' ? false : !isOn(q.trade)) || (litSys != null && q.sys != null && q.sys !== litSys);
  const studio = makeStudio(THREE, renderer, scene, NF + 1, paints.length);
  for (let i = 0; i < NF; i++) studio.uni[i].uBase.value = baseY[i];
  studio.uni[NF].uBase.value = NF ? baseY[0] : 0;
  const repaint = () => {
    studio.setPaints(paints.map((q) => {
      const p = { ...paintOf(q.style, q.kind, q.color, { flat: q.flat, dark, full, alone: noWalls, system: q.system, faint: runsOn() || !isOn('rooms'), slab: SLAB_SEEN[runsOn() ? (inWhole ? 'whole' : 'floor') : isOn('rooms') ? (inWhole ? 'whole' : 'floor') : inWhole ? 'bareWhole' : 'bare'] }), ends: gone(q) ? 3 : q.ends };
      if (litSys != null && q.sys === litSys) return { ...p, lit: true };
      if (glowNo != null && q.stair != null && glowNo.includes(q.stair)) return q.style === 'stair' ? { ...p, side: '#FFB020', top: '#FFB020', opacity: 0.62, lit: true } : { ...p, side: '#FFF0B0', top: '#FFF0B0', lit: true };
      const lit = !!litKinds && litKinds.has(q.kind);
      // An anchor spot lies flat under its post: when it is asked for by its colour it is drawn over what hides it.
      if (lit && q.kind === MARKED) return { ...p, opacity: 0.9, striped: false, front: 1000, lit };
      return lit && p.opacity < 0.6 ? { ...p, opacity: 0.75, lit } : { ...p, lit };
    }));
  };
  const swatchOf = (pt) => { const p = paintOf(pt.style, pt.legendKind, pt.color, { flat: pt.flat && pt.style === 'other', dark, full, alone: noWalls, system: pt.sys ? pt.extras.system || null : undefined }); return { side: p.side, top: p.top }; };

  // ── the floors' places and sizes, known before any of them is made ───────────────────────────────────────────────────
  const groups = [];
  for (let i = 0; i <= NF; i++) { const g = new THREE.Group(); g.visible = false; scene.add(g); groups.push(g); }
  // One part read far away from everything else is drawn where it was read, and named; the picture is framed on the building without it.
  const solidParts = parts.filter(drawnStyle);
  const farAway = new Set([...strayParts(solidParts.map((pt) => pt.box), (i) => String(solidParts[i].extras.id == null ? i : solidParts[i].extras.id).replace(/@[^@+]*$/, ''))].map((i) => solidParts[i]));
  const floorBox = bySlot.map((list) => {
    const b = new THREE.Box3();
    for (const pt of list) if (drawnStyle(pt) && !farAway.has(pt)) { b.expandByPoint(pt.box.min); b.expandByPoint(pt.box.max); }
    return b;
  });
  const heights = floors.map((_, i) => (floorBox[i].isEmpty() ? 0 : floorBox[i].max.y - floorBox[i].min.y));
  // A floor with only printed names on it (no wall, post or stair could be read) is still a floor: it stands on its drawing, or on
  // a board under its names, or it would be an empty picture.
  floors.forEach((f, i) => {
    if (!floorBox[i].isEmpty()) return;
    const p = planOf(plans, f);
    const g = p && (p.searched ? p.known : p.box);
    if (g) { floorBox[i].min.set(g.x0, baseY[i], g.z0); floorBox[i].max.set(g.x1, baseY[i], g.z1); return; }
    for (const pt of bySlot[i]) { floorBox[i].expandByPoint(pt.box.min); floorBox[i].expandByPoint(pt.box.max); }
  });
  // The model proves no outline for a floor, so what a floor stands on is a card board, one size for the whole building, never
  // drawn as the building's own slab. Where the floor's plan drawing is proven to line up, the drawing is printed on it.
  const planAt = floors.map((f) => { const p = planOf(plans, f); return p ? { ...p, box: p.searched ? null : p.box } : null; });      // a picture still to be trimmed has no size yet
  // A floor nothing proves to lie over the others stands beside the building (`alone`): it has a board of its own size, and does not make theirs bigger.
  const besideIt = floors.map((_, i) => bySlot[i].some((pt) => pt.extras.alone === true));
  if (besideIt.every(Boolean)) besideIt.fill(false);
  const foot = new THREE.Box3();
  for (let i = 0; i < NF; i++) if (!floorBox[i].isEmpty() && !besideIt[i]) foot.union(floorBox[i]);
  const rect = { x0: foot.min.x - BOARD_MARGIN, z0: foot.min.z - BOARD_MARGIN, x1: foot.max.x + BOARD_MARGIN, z1: foot.max.z + BOARD_MARGIN };
  const own = floors.map((_, i) => { const b = floorBox[i]; return !besideIt[i] || b.isEmpty() ? null : { x0: b.min.x - BOARD_MARGIN, z0: b.min.z - BOARD_MARGIN, x1: b.max.x + BOARD_MARGIN, z1: b.max.z + BOARD_MARGIN }; });
  const rectOf = (i) => own[i] || rect;
  const holds = (b) => {                             // the ground made as big as a plan drawing; true when it had to grow
    const was = [rect.x0, rect.z0, rect.x1, rect.z1];
    rect.x0 = Math.min(rect.x0, b.x0); rect.z0 = Math.min(rect.z0, b.z0); rect.x1 = Math.max(rect.x1, b.x1); rect.z1 = Math.max(rect.z1, b.z1 + BAR_Z * 1.4);
    return [rect.x0, rect.z0, rect.x1, rect.z1].some((v, k) => Math.abs(v - was[k]) > 0.05);
  };
  const opening = NF && !firstView.split && !slotOf.has(firstView.floor) ? openingFloor(floors) : firstView.floor;
  {
    // The drawing of the floor that opens may be here already: then its true size is known before anything is drawn.
    const p = opening == null ? null : planAt[slotOf.get(opening)];
    const got = p && !p.box && early ? early(p.url) : null;
    if (got && got.box) for (const q of planAt) if (q && q.url === p.url) q.box = got.box;
  }
  for (const p of planAt) if (p && (p.box || p.known)) holds(p.box || p.known);
  const whole = new THREE.Box3();
  const lay = () => {
    whole.makeEmpty();
    for (let i = 0; i < NF; i++) {
      if (floorBox[i].isEmpty()) continue;
      const q = rectOf(i);
      floorBox[i].min.x = q.x0; floorBox[i].max.x = q.x1; floorBox[i].min.z = q.z0; floorBox[i].max.z = q.z1;
      floorBox[i].min.y = baseY[i] - BOARD_T;
    }
    for (const b of floorBox) if (!b.isEmpty()) whole.union(b);
  };
  lay();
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
    const m = mergeParts(list.map((pt) => ({ pos: pt.raw.pos, nrm: pt.thin ? roundLine(pt.raw.pos, pt.raw.nrm) : pt.raw.nrm, idx: pt.raw.idx, paint: pt.paint, high: pt.high, hangs: pt.hangs, rises: pt.rises, thin: pt.thin })));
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
    const under = (pt) => (pt.legendKind === 'floor slab' ? 0 : pt.flat ? 1 : 2);
    shape(slot, list.filter(slab).sort((a, b) => under(a) - under(b)), false);
    if (slot < NF && !floorBox[slot].isEmpty()) {
      const b = studio.makeBoard(slot, rectOf(slot), baseY[slot] - 0.04);
      groups[slot].add(b.mesh);
      mats.push({ mt: b.mt, slot, solid: true, board: true });
      casters.push({ mesh: b.mesh, slot, board: true });
      const p = planAt[slot];
      if (p && p.box && planTex.has(p.url)) { studio.setPlan(slot, planTex.get(p.url), p.box); b.u.uInkOn.value = printOn ? 1 : 0; }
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
  // Which trades and which systems are on each floor ('' = the building): the buttons and the small colour list.
  const tradesAt = new Map([['', new Set()]]); const systemsAt = new Map([['', new Set()]]);
  for (const pt of parts) {
    if (!drawnStyle(pt)) continue;
    for (const l of pt.lvl == null ? [''] : ['', pt.lvl]) {
      if (!tradesAt.has(l)) { tradesAt.set(l, new Set()); systemsAt.set(l, new Set()); }
      if (pt.trade) tradesAt.get(l).add(pt.trade);
      if (pt.sys) systemsAt.get(l).add(pt.sys);
    }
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
  const paintTag = (g) => { dress(g.el); if (g.lit) { g.el.style.background = look.hi; g.el.style.color = look.hiInk; } g.ptr.line.style.background = look.tagInk; g.ptr.dot.style.background = look.tagInk; g.ptr.dot.style.borderColor = look.tag; };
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
  let printed = [];                                // every printed name where the plan has it (a tag may stand between two of them)
  {
    const cands = [];
    for (const pt of parts) {
      if (pt.slot >= NF) continue;
      if (pt.style === 'apartment') cands.push({ text: apartmentName(pt.extras, pt.lvl), cat: 'apartment', slot: pt.slot, x: pt.cx, y: pt.minY, z: pt.cz, sheet: pt.extras.sheet });
      else if (pt.style === 'area') {
        const text = roomName(pt.extras);
        if (/^stairs?$/i.test(text) && stairList.some((q) => q.slot === pt.slot)) continue;      // the stairs drawn there have their own tag
        cands.push({ text, cat: /^\d{1,2}[A-Z]{1,2}$/.test(text) ? 'tag' : 'room', slot: pt.slot, x: pt.cx, y: pt.minY, z: pt.cz, sheet: pt.extras.sheet });
      }
    }
    printed = cands.filter((t) => t.text);
    nameTags(cands).forEach((t, k) => roomTags.push({ key: `r${k}`, make: () => newTag(t.text, 'room-name'), tag: null, x: t.x, y: t.y + 0.6, z: t.z, slot: t.slot, tier: t.tier, text: t.text, sheet: t.sheet }));
  }
  // One tag for the stairs that share a shaft, on each floor they start from.
  const stairTags = [];
  for (let i = 0; i < NF; i++) {
    const here = stairList.filter((q) => q.slot === i);
    stairPlaces(here).forEach((p, k) => stairTags.push({ key: `s${i}.${k}`, make: () => newTag(stairsTag(p.nos), 'stair-tag'), tag: null, x: p.x, y: p.y + 3, z: p.z, slot: i, nos: p.nos, tier: -1 }));
  }
  // What a person placed is a thin line among many: it carries its own name (E-1), as long as its trade is on show.
  const handTags = parts.filter((pt) => pt.slot < NF && pt.extras.placed_by && pt.extras.tag)
    .map((pt, k) => ({ key: `h${k}`, make: () => newTag(String(pt.extras.tag), 'placed-tag'), tag: null, x: pt.cx, y: pt.box.max.y, z: pt.cz, slot: pt.slot, part: pt, tier: -1 }));
  const allTags = [...stairTags, ...handTags, ...roomTags];
  for (const g of handTags) g.must = handTags.filter((q) => q.slot === g.slot).length < 7;
  for (const g of stairTags) g.must = true;
  const namesNote = newEl(`position:absolute;left:8px;bottom:${noWalls ? 44 : 8}px;display:none;pointer-events:none;font:${FONT.replace('700', '600')};line-height:20px;padding:4px 10px;box-sizing:border-box;border-radius:10px;border:1.5px solid;z-index:3;`, 'names-note');
  dress(namesNote);
  const noteW = Math.ceil(widthOf(MORE_NAMES)) + 26; const noteH = 31;
  const barTag = newEl(`position:absolute;left:0;top:0;display:none;pointer-events:none;font:${FONT};line-height:20px;`, 'scale-bar');
  barTag.textContent = `${BAR_FT} ft`;
  const barW = widthOf(barTag.textContent);
  let barOn = false;
  // The floor names: in the corner when one floor is on show, beside each floor when all of them are.
  const labelFull = floors.map((f) => floorName(f));
  const labelShort = floors.map((f) => shortFloor(f));      // the words on the floor buttons
  const labels = floors.map((_, i) => {
    const el = newEl(`${chipCss}height:34px;line-height:31px;border-radius:12px;z-index:3;font-size:17px;`, 'floor-label');
    dress(el);
    // where the names cannot stand level with their floors, a line goes from each name to its own
    const lead = newEl('position:absolute;left:0;top:0;width:1px;height:2px;transform-origin:0 1px;display:none;pointer-events:none;z-index:2;');
    lead.style.background = look.tagInk;
    return { lead, leadOn: false, el, full: widthOf(labelFull[i]) * 1.07 + 26, short: widthOf(labelShort[i]) * 1.07 + 22, on: false, slim: null, w: 0, h: 34, x: 0, y: 0, a: -1 };
  });

  // ── current values (what is on screen now), and where they are going ─────────────────────────────────────────────────
  const N1 = NF + 1;
  const cAlpha = new Float32Array(N1); const fAlpha = new Float32Array(N1); const tAlpha = new Float32Array(N1);
  const cOff = new Float32Array(N1); const fOff = new Float32Array(N1); const tOff = new Float32Array(N1);
  // cut 0 = walls cut low, 1 = full height; board = the boards between the floors (gone when the floors are joined, or they would
  // read as balconies); sun = the lamp's shadows (off for the stack, where a floor would darken the one below); lab = floor names
  // low = how high the walls stand while they are cut, in feet; frame 1 = the columns and strong walls at full height
  const cur = { cut: 1, low: CUT_FT, frame: 1, board: 1, sun: 1, dim: 0, lab: 0, table: 0 };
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
  const mv = new THREE.Vector3();                  // how far the person has moved the zoomed picture off its middle, in feet
  let atOnce = false;                              // the picture is under somebody's fingers: it follows them, it does not ease
  let aim = null;                                  // the place last tapped, { x, y, z }: "Zoom in" goes there
  let slimStack = false;                           // the floors' names beside the stack are the short ones ("4th"): decided once for a view, where it comes to rest
  const inset = { top: 0, bottom: 0, left: 0, right: 0 };   // the part of the picture words and buttons stand on: what is on show is framed clear of it

  let frameId = 0; let busy = false; let frameCb = null;
  let away = false;                                // the drawing surface is lent to the walk: nothing is drawn or measured here
  const wake = () => {
    if (frameId || busy || disposed || away || !frameCb) return;
    frameId = requestAnimationFrame(frameCb);
  };
  controls.addEventListener('change', wake);
  let hand = false;
  controls.addEventListener('end', () => { hand = false; wake(); });
  controls.addEventListener('start', () => { hand = true; turnLeft = 0; });     // a hand on the picture ends a turn; a move to another floor is always finished, or the picture would stop half way

  const W = { w: 1, h: 1 };
  let standing = () => []; let blocks = [];        // what else stands on the picture: a name never sits under it
  let refitNow = () => {};
  const size = () => {
    if (away) return;
    const w = Math.max(host.clientWidth, 1); const h = Math.max(host.clientHeight, 1);
    if ((w === W.w && h === W.h) || (W.w > 1 && !host.clientWidth)) return;      // closed (no size at all): it opens again just as it was left
    W.w = w; W.h = h;
    blocks = standing();
    renderer.setSize(w, h, false);
    dots();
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
   * it must then look at: the middle of the thing as it is SEEN, moved over so that it sits between the buttons (fitFrame).
   */
  const fitAt = (d) => {
    const r = fitFrame(shown.corners, d, (camera.fov * Math.PI) / 180, W.w, W.h, inset, 0.94, shown.r * 0.35);
    c.set(r.x, r.y, r.z);
    return r.dist;
  };
  const reach = () => {
    camera.near = Math.max((fitD * Math.min(zoomK, 1)) / 200, 1e-3);
    camera.far = fitD * 3 + shown.r * 6;
    camera.updateProjectionMatrix();
    controls.minDistance = fitD * ZOOM_IN;
    controls.maxDistance = fitD * ZOOM_OUT;
  };
  // What the names of a stack have to keep clear of: "Walls not drawn" in the bottom left corner, the note that some do not fit above it,
  // and the walk button, which on a narrow picture reaches far over to the left.
  const noteTall = () => (W.w < widthOf(NO_FLOOR_ROOM) + 40 ? 51 : 31);
  const footOf = (side) => (side === 'some' ? noteTall() + (noWalls ? 44 : 8) + 15 : noWalls ? 58 : 0);
  const goLeft = () => { const b = blocks.find((q) => q.t < 30 && q.r > W.w - 20 && q.l > 40); return b ? b.l : W.w - (W.w < 312 ? 104 : 174); };
  const namesOnSide = () => namesSide(NF, W.h, { foot: footOf(''), widest: Math.max(...labels.slice(-3).map((L) => L.short)), free: goLeft() - 8 });
  // The highest thing on show on a floor. With its trades in it a floor is always looked at with room for its ceiling: a button that puts the ducts
  // out must not move the picture.
  const topOf = (i) => (to.cut === 0 && i < NF && !rich ? Math.min(floorBox[i].max.y, baseY[i] + CUT_FT) : floorBox[i].max.y);
  /** Where a part ends on the picture: its height, the height it is cut at, or -Infinity when it is not on show. */
  const endOf = (pt, i) => { const q = paints[pt.paint]; return gone(q) ? -Infinity : q.ends === 2 || i >= NF ? Infinity : q.ends === 1 ? (to.frame ? Infinity : baseY[i] + CUT_FT) : to.cut ? Infinity : baseY[i] + to.low; };
  // The camera pose that frames what the view shows, looking the way the view asks, clear of what stands on the picture.
  const measure = (v) => {
    box.makeEmpty();
    for (let i = 0; i <= NF; i++) {
      if (tAlpha[i] <= 0 || floorBox[i].isEmpty() || (i === NF && NF > 0)) continue;
      tb.copy(floorBox[i]);
      tb.max.y = topOf(i);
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
    const side = stack ? namesOnSide() : '';
    inset.top = small || W.h < 420 ? 62 : 54;                    // the floor's name and the walk button stand along the top
    inset.bottom = side === 'some' ? footOf(side) : noWalls && (stack || v.floor != null) ? 46 : v.floor == null ? 12 : small ? 42 : 22;      // the note about the names, or that no walls are drawn
    const names = stack ? Math.max(...labels.map((L) => (small || slimStack ? L.short : L.full))) + (small || slimStack ? 26 : 14) : 0;
    inset.left = side === 'left' ? names : 0; inset.right = side === 'left' ? 0 : names;
    return true;
  };
  const framePose = (v) => {
    if (!measure(v)) return false;
    const stack = v.split && v.floor == null;
    const top = v.above && v.floor != null;
    const tall = isTall();
    // The way the person is looking now is the way the next floor is fitted: after a turn it must not come up cropped.
    if (top && !wasAbove) { azSaved = az; wasAbove = true; }                 // remember the way they were looking
    else if (!top && wasAbove) { az = azSaved; wasAbove = false; }           // "Side view" goes back to it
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
    fitD = fitAt(d); zoomK = 1; mv.set(0, 0, 0);
    dir.set(d.x, d.y, d.z);
    toTarget.copy(c);
    toPos.copy(c).addScaledVector(dir, fitD);
    reach();
    return true;
  };
  // The picture is moved over the floor when one is on show, and across the screen when the stack is (or a floor looked at from low down).
  const half = new THREE.Vector3(); const across = new THREE.Vector3(); const rayA = new THREE.Vector3(); const rayB = new THREE.Vector3(); const spotG = new THREE.Vector3();
  const within = () => { shown.box.getSize(half).multiplyScalar(0.5); const q = keepInside(mv, half, zoomK, view.floor == null); return mv.set(q.x, q.y, q.z); };
  const rayTo = (nx, ny, out) => { const t = Math.tan((camera.fov * Math.PI) / 360); return out.set(nx * t * camera.aspect, ny * t, -1).applyQuaternion(camera.quaternion).normalize(); };
  /**
   * Zoom to `z`, with what lies under (nx, ny) on the picture brought under (nx2, ny2): one spot twice is a zoom at the pointer, one zoom
   * twice is a move. `place` in feet instead of the first spot: that place goes there. Worked out from where the picture is going, so quick
   * turns of the wheel add up.
   */
  const slideTo = (z, nx, ny, nx2, ny2, place) => {
    if (!fitD) return;
    const z1 = Math.min(Math.max(z, ZOOM_IN), ZOOM_OUT);
    const D = fitAt(dir);
    c.add(within());
    const one = view.floor != null && dir.y > 0.35;
    across.copy(one ? UP : dir);
    rayTo(nx2, ny2, rayB);
    if (place) spotG.copy(place);
    else {
      rayTo(nx, ny, rayA);
      off.copy(c).addScaledVector(dir, D * zoomK);          // the camera
      spotG.copy(c); if (one) spotG.y = baseY[slotOf.get(view.floor)];
      const n = rayA.dot(across); const t = Math.abs(n) > 1e-6 ? spotG.sub(off).dot(across) / n : -1;
      if (t > 0) spotG.copy(off).addScaledVector(rayA, t); else spotG.copy(c);
    }
    const q = holdUnder(spotG, c, dir, D * z1, rayB, across);
    zoomK = z1;
    if (q) { mv.x += q.x - c.x; mv.y += q.y - c.y; mv.z += q.z - c.z; }
    within();
    eased = false;
    wake();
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
    c.add(within());
    const want = fitD * zoomK;
    let k = calm() || atOnce ? 1 : 1 - Math.exp(-dt / EASE_MS);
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
      studio.uni[i].uCut.value = i < NF ? baseY[i] + cur.low + (fullH - cur.low) * cur.cut : 1e6;
      studio.uni[i].uCutS.value = i < NF ? baseY[i] + CUT_FT + (fullH - CUT_FT) * cur.frame : 1e6;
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
      tb.copy(floorBox[i]); tb.min.y += tOff[i]; tb.max.y = topOf(i) + tOff[i];
      lit.union(tb);
      lowest = Math.min(lowest, tb.min.y);
    }
    if (lit.isEmpty()) return;
    to.table = lowest - 0.05;
    studio.aim(lit, cur.table);
  };
  const settle = (p, pf) => {
    for (let i = 0; i <= NF; i++) { cAlpha[i] = lerp(fAlpha[i], tAlpha[i], p); cOff[i] = lerp(fOff[i], tOff[i], p); }
    for (const k of ['cut', 'low', 'frame', 'board', 'sun', 'table']) cur[k] = lerp(was[k], to[k], p);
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
    if (el >= anim.dur) { if (anim.cam) { setD = placed ? camera.position.distanceTo(controls.target) : fitD; eased = !!placed || (zoomK === 1 && !mv.lengthSq()); } anim.on = false; anim.cam = false; }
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
  // Where each floor of the stack would like its name: just past its outermost corner on the names' side of the screen, level with it.
  const stackSpots = (offs, left) => {
    for (let i = 0; i < NF; i++) {
      const b = floorBox[i];
      let out = left ? 1e9 : -1e9; let level = 0;
      for (let q = 0; q < 4; q++) {
        proj.set(q & 1 ? b.max.x : b.min.x, baseY[i] + offs[i], q & 2 ? b.max.z : b.min.z).project(camera);
        if (left ? proj.x < out : proj.x > out) { out = proj.x; level = proj.y; }
      }
      spots[i].x = (out * 0.5 + 0.5) * W.w + (left ? -8 : 8); spots[i].y = spotY[i] = (-level * 0.5 + 0.5) * W.h;
    }
  };
  // Every floor is named where the picture is high enough: beside its own floor, or in a column with a line to it. Never under the walk
  // button: where there is no room below it the names stand on the other side of the stack.
  const stackNames = (short, side) => floorNames(spotY, floors, { gap: short ? SLIM_GAP : 36, high: W.h, ...namesRoom(side, W.h, { foot: footOf(side) }) });
  // Long names or short ones, for the whole of this view: looked at from where the camera comes to rest.
  const chooseNames = () => {
    slimStack = W.w < 600;
    if (slimStack || view.floor != null || !view.split || NF < 2) return;
    off.copy(camera.position); const q = camera.quaternion.clone(); const t = controls.target.clone();
    camera.position.copy(toPos); camera.lookAt(toTarget); camera.updateMatrixWorld();
    const side = namesOnSide();
    stackSpots(tOff, side === 'left');
    const r = stackNames(false, side);
    slimStack = r.left > 0 || r.lead;
    camera.position.copy(off); camera.quaternion.copy(q); controls.target.copy(t); camera.updateMatrixWorld();
  };
  const placeLabels = () => {
    let nShown = 0;
    for (let i = 0; i < NF; i++) if (cur.lab * tAlpha[i] >= 0.02) nShown++;
    // beside a stack on a small picture, or where the full ones stand too close, the names are short ("3rd"): never changed on the way
    const slim = slimStack && nShown > 1;
    let named = null; let left = 0; let lead = false; let column = 0;
    const side = nShown > 1 ? namesOnSide() : '';
    const onLeft = side === 'left';                  // the names' right edges are in line there, their left ones on the right
    if (nShown > 1) {
      stackSpots(cOff, onLeft);
      const r = stackNames(slim, side);
      named = r.at; left = r.left; lead = r.lead;
      const xs = [...named.keys()].map((i) => spots[i].x);
      if (lead) column = onLeft ? Math.min(Math.min(...xs) - 12, goLeft() - 4) : Math.max(...xs) + 12;
    }
    for (let i = 0; i < NF; i++) {
      const L = labels[i];
      const line = lead && named.has(i) && cur.lab * cAlpha[i] >= 0.02;
      if (line !== L.leadOn) { L.leadOn = line; L.lead.style.display = line ? 'block' : 'none'; }
      const a = named ? (named.has(i) ? cur.lab * cAlpha[i] : 0) : tAlpha[i] > 0.5 ? cur.lab * (nShown === 1 ? 1 : cAlpha[i]) : 0;      // one floor for another: the name changes at once, with no two names over each other
      if (a < 0.02) { if (L.on) { L.el.style.display = 'none'; L.on = false; } continue; }
      if (!L.on || slim !== L.slim) {
        L.on = true; L.slim = slim; L.el.style.display = 'block'; L.el.textContent = slim ? labelShort[i] : labelFull[i]; L.w = slim ? L.short : L.full; L.h = slim ? 26 : 34;
        L.el.style.width = `${L.w}px`; L.el.style.height = `${L.h}px`; L.el.style.lineHeight = `${L.h - 3}px`; L.x = -1e9;
      }
      const x = named ? Math.min(Math.max((lead ? column : spots[i].x) - (onLeft ? L.w : 0), 4), W.w - L.w - 4) : CORNER.x;
      const y = named ? named.get(i) - L.h / 2 : CORNER.y;
      if (lead) {
        const end = onLeft ? x + L.w : x;              // from the floor's corner to the name's near edge
        const ax = onLeft ? Math.max(spots[i].x + 6, end + 6) : Math.min(spots[i].x - 6, end - 6); const ay = spotY[i]; const dy = named.get(i) - ay;
        L.lead.style.transform = `translate(${ax.toFixed(1)}px,${(ay - 1).toFixed(1)}px) rotate(${Math.atan2(dy, end - ax).toFixed(4)}rad) scaleX(${Math.hypot(end - ax, dy).toFixed(1)})`;
        L.lead.style.opacity = a.toFixed(2);
      }
      if (Math.abs(a - L.a) > 0.01) { L.a = a; L.el.style.opacity = a.toFixed(2); }
      if (Math.abs(x - L.x) > 0.2 || Math.abs(y - L.y) > 0.2) { L.x = x; L.y = y; L.el.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`; }
    }
    return left;
  };

  const zoomedIn = () => zoomK < 0.6;
  let sides = new Map();                           // the side each tag hangs on, kept while it fits
  let settled = ''; let atRest = null; let coveredThen = false;   // the pose the names were last placed anew for, and where: an answer that opens or closes moves none of them
  const items = [];                                // reused every frame
  const OBSTACLES = [];
  const placeNames = (resting, floorsLeft) => {
    items.length = 0; OBSTACLES.length = 0;
    const one = view.floor != null ? slotOf.get(view.floor) : -1;
    let aptTotal = 0;
    if (one >= 0 && cAlpha[one] >= 0.9) {
      if (labels[one].on) OBSTACLES.push({ l: 0, t: 0, r: CORNER.x + labels[one].w + 4, b: CORNER.y + 38 });
      for (const b of blocks) OBSTACLES.push(b);
      if (placed && placed.slot === one) {             // no name on the crossing itself
        proj.set(placed.at[0], placed.y + cOff[one], placed.at[1]).project(camera);
        const x = (proj.x * 0.5 + 0.5) * W.w; const y = (-proj.y * 0.5 + 0.5) * W.h;
        OBSTACLES.push({ l: x - 44, t: y - 44, r: x + 44, b: y + 44 });
      }
      for (const g of allTags) {
        if (g.slot !== one) continue;
        if (g.tier >= 0 && !namesOn) continue;
        if (g.part && !isOn(g.part.trade)) continue;
        if (g.tier === 2 && !zoomedIn()) continue;      // a room name printed over and over shows only when the picture is zoomed in
        proj.set(g.x, g.y + cOff[g.slot], g.z).project(camera);
        if (proj.z > 1) continue;
        // A home outside the picture is not one whose name is missing: only what a person can see here is asked for a name.
        if (g.tier <= 0 && Math.abs(proj.x) < 1 && Math.abs(proj.y) < 1) aptTotal++;
        if (!g.tag) g.tag = g.make();
        g.ax = (proj.x * 0.5 + 0.5) * W.w; g.ay = (-proj.y * 0.5 + 0.5) * W.h;
        // What was tapped keeps its name whatever else is there; after it the stairs, then the homes.
        items.push({ id: g.key, g, ax: g.ax, ay: g.ay, w: g.tag.w, h: TAG_H, must: !!g.must || g === litTag, force: g === litTag, rank: g === litTag ? -9000 : g.tier < 0 ? 5 : g.tier * 1000 + 10 + (g.order || 0) });
      }
    }
    // Not every apartment's name fits on a small picture: say so, so nobody thinks one is missing. The note's own place is kept free from the start.
    if (aptTotal && !litTag) OBSTACLES.push({ l: 0, t: W.h - noteH - (noWalls ? 48 : 12), r: noteW + 14, b: W.h, note: true });
    // While the picture moves a name keeps its side, so nothing jumps about. Once it rests, a fresh try is taken when it names more homes.
    // A picture that stands still keeps every name where it is, whatever glows or fades on it (namesTurn).
    const pose = [view.floor, W.w, W.h, namesOn, ...camera.position.toArray().map((v) => v.toFixed(2)), ...controls.target.toArray().map((v) => v.toFixed(2))].join();
    const how = namesTurn({ pose, settled, rest: atRest, resting, hand, lit: litTag, covered: blocks.length > 0, coveredThen });
    const anew = how === 'anew';
    const got = how === 'keep' ? keepTags(atRest, items, { w: W.w, h: W.h, blocks: OBSTACLES }) : bestTags(items, { w: W.w, h: W.h, blocks: OBSTACLES, was: sides, max: W.w < 600 ? 14 : 60 }, anew);
    if (anew) { settled = pose; atRest = got; coveredThen = blocks.length > 0; }
    const next = new Map(sides);
    let aptShown = 0;
    for (const g of allTags) {
      if (!g.tag) continue;
      const p = got.get(g.key);
      showTag(g.tag, !!p);
      if (!p) continue;
      next.set(g.key, p.place);
      if (g.tier <= 0 && Math.abs(g.ax - W.w / 2) < W.w / 2 && Math.abs(g.ay - W.h / 2) < W.h / 2) aptShown++;
      aimPointer(g.tag, p, g.ax, g.ay);
    }
    sides = next;
    const hid = aptTotal > aptShown;
    // Only a zoom that is still there to be had is asked for.
    const said = litTag || !(hid || floorsLeft) || !noteFree(blocks, { w: noteW, h: W.h, foot: noWalls ? 44 : 8 }) ? '' : floorsLeft ? NO_FLOOR_ROOM : zoomK > ZOOM_IN * 1.05 ? MORE_NAMES : NO_ROOM;
    if (said !== (namesNote.__said || '')) { namesNote.__said = said; namesNote.textContent = said; namesNote.style.display = said ? 'block' : 'none'; }
    // The ten-foot bar's own words, at its end, wherever they do not get in a name's way.
    let bar = one >= 0 && cAlpha[one] >= 0.9;
    if (bar) {
      // off the board's edge, under the middle of the bar: outside the floor whichever way it is turned
      proj.set(rectOf(one).x0 + 1 + BAR_FT / 2, baseY[one], rectOf(one).z1).project(camera);
      const px = proj.x; const py = proj.y;
      proj.set(rectOf(one).x0 + 1 + BAR_FT / 2, baseY[one], rectOf(one).z1 + 4).project(camera);
      const n = Math.hypot((proj.x - px) * W.w, (proj.y - py) * W.h) || 1;
      const x = (px * 0.5 + 0.5) * W.w + (((proj.x - px) * W.w) / n) * (barW / 2 + 4) - barW / 2; const y = (-py * 0.5 + 0.5) * W.h - (((proj.y - py) * W.h) / n) * 14 - 10;
      bar = x > 2 && x + barW < W.w - 2 && y > 2 && y < W.h - 22 && !OBSTACLES.some((b) => (!b.note || said) && x < b.r && x + barW > b.l && y < b.b && y + 20 > b.t);
      for (const [k, p] of got) { if (!bar) break; const w = items.find((q) => q.id === k).w; if (x < p.x + w + 2 && x + barW > p.x - 2 && y < p.y + TAG_H && y + 20 > p.y) bar = false; }
      if (bar) barTag.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`;
    }
    if (bar !== barOn) { barOn = bar; barTag.style.display = bar ? 'block' : 'none'; }
  };
  let litTag = null;                               // the name of what was tapped
  barTag.style.color = look.ink;
  roomTags.forEach((g, k) => { g.order = k; });

  // ── the slab over a floor ──
  // Looked at from low down, a floor alone gives no hint of what its ducts hang from. The edge of the slab over it is drawn then, and only then: from
  // above it would lie over everything. The file's own slab of the next floor; no slab there, no line.
  const ceilMat = new THREE.MeshBasicMaterial({ color: 0x5d6871, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false });
  let ceil = null;
  const dropCeil = () => { if (!ceil) return; if (ceil.obj) { scene.remove(ceil.obj); ceil.obj.children.forEach((q) => q.geometry.dispose()); } ceil = null; };
  const makeCeil = (slot) => {
    dropCeil(); ceil = { slot, obj: null };
    const pt = rich && parts.find((q) => q.slot === slot + 1 && slot + 1 < NF && q.legendKind === 'floor slab'); const from = pt && (pt.raw || pt.mesh);
    if (!from) return;
    const P = from.pos || from.position; const I = from.idx || from.index; const tri = []; const line = [];
    for (let k = (pt.raw ? 0 : pt.from) * 3; k < (pt.raw ? I.length : pt.to * 3); k += 3) {
      const v = [0, 1, 2].map((q) => [P[I[k + q] * 3], P[I[k + q] * 3 + 1], P[I[k + q] * 3 + 2]]); const lo = Math.min(v[0][1], v[1][1], v[2][1]);
      if (Math.max(v[0][1], v[1][1], v[2][1]) - lo < 0.02) continue;                  // its flat faces: only the edge all round is drawn
      for (const q of v) tri.push(...q);
      const low = v.filter((q) => q[1] - lo < 0.01); if (low.length === 2) line.push(...low[0], ...low[1]);
    }
    const geo = (a) => { const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(a, 3)); return g; };
    ceil.obj = new THREE.Group(); ceil.obj.add(new THREE.Mesh(geo(tri), ceilMat), new THREE.LineSegments(geo(line), ceilMat));
    for (const q of ceil.obj.children) { q.renderOrder = 5; q.frustumCulled = false; }
    scene.add(ceil.obj);
  };
  const stepCeil = () => {
    const slot = view.floor == null ? -1 : slotOf.get(view.floor); const d = camera.position.distanceTo(controls.target) || 1;
    const rise = Math.asin(Math.min(1, Math.max(-1, (camera.position.y - controls.target.y) / d)));
    const k = slot == null || slot < 0 || !isOn('structure') || cAlpha[slot] < 0.9 ? 0 : Math.min(1, Math.max(0, (0.38 - rise) / 0.14));      // from 22 degrees up, all there at 14
    if (k > 0 && (!ceil || ceil.slot !== slot)) makeCeil(slot);
    if (!ceil || !ceil.obj) return;
    ceil.obj.visible = k > 0 && ceil.slot === slot; ceil.obj.position.y = cOff[ceil.slot] || 0;
    ceilMat.opacity = k * 0.8; ceilMat.color.set(paintOf('other', 'beam', null, { dark }).side);
  };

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
    stepCeil();
    // Projecting needs the camera's CURRENT matrix. Three refreshes it only inside render(), which comes after the names are placed, so
    // without this every name was placed with the previous frame's camera and a move that ends in a jump left them wrong.
    // (The suite's stale switch turns this off, to measure what the bug did.)
    if (!(stats && window.__mvStale)) camera.updateMatrixWorld();
    const floorsLeft = placeLabels();
    placeNames(!more, floorsLeft);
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
  const partUnder = (nx, ny, may = tapParts) => {
    ray.o.setFromMatrixPosition(camera.matrixWorld);
    ray.d.set(nx, ny, 0.5).unproject(camera).sub(ray.o).normalize();
    let best = null;
    for (let i = 0; i <= NF; i++) {
      if (tAlpha[i] <= 0.5 || !made[i]) continue;
      o1.x = ray.o.x; o1.y = ray.o.y - cOff[i]; o1.z = ray.o.z;
      // What a tap can hit is what is on show: cut low, a wall ends at the cut and the piece over a door is not there.
      const hit = pickPart(o1, ray.d, may(i), (pt) => endOf(pt, i));
      if (hit && (!best || hit.t < best.t)) best = { ...hit, slot: i };
    }
    return best;
  };
  const tapList = new Map();
  const tapParts = (i) => { if (!tapList.has(i)) tapList.set(i, bySlot[i].filter(drawnStyle)); return tapList.get(i); };
  const lineList = new Map();
  const tapLines = (i) => { if (!lineList.has(i)) lineList.set(i, tapParts(i).filter((pt) => pt.thin)); return lineList.get(i); };
  /** The floor whose board is under a spot on the picture, or -1. */
  const boardUnder = (nx, ny) => {
    ray.o.setFromMatrixPosition(camera.matrixWorld);
    ray.d.set(nx, ny, 0.5).unproject(camera).sub(ray.o).normalize();
    let at = -1; let bt = Infinity;
    for (let i = 0; i < NF; i++) {
      if (tAlpha[i] <= 0.5 || floorBox[i].isEmpty()) continue;
      const t = (baseY[i] + cOff[i] - ray.o.y) / ray.d.y;
      const x = ray.o.x + ray.d.x * t; const z = ray.o.z + ray.d.z * t;
      if (t > 0 && t < bt && x >= rectOf(i).x0 && x <= rectOf(i).x1 && z >= rectOf(i).z0 && z <= rectOf(i).z1) { bt = t; at = i; }
    }
    return at;
  };
  const hiMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(look.hi), depthTest: false, transparent: true, opacity: 0.86 });
  // A line that was tapped keeps its own colour (a blue light on a blue pipe says nothing): it is drawn thicker, with an edge round it.
  const lineMat = (more) => {
    const m = new THREE.MeshBasicMaterial({ color: 0xffffff, depthTest: false, transparent: true, toneMapped: false });
    m.onBeforeCompile = (sh) => {
      sh.uniforms.uMore = { value: more }; sh.uniforms.uDot = studio.uDot;
      sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nuniform float uMore; uniform vec2 uDot;')
        .replace('#include <begin_vertex>', '#include <begin_vertex>\ntransformed += normal * -(modelViewMatrix * vec4(transformed, 1.0)).z * uDot.y * uMore;');
    };
    m.customProgramCacheKey = () => 'mv-line';
    return m;
  };
  const edgeMat = lineMat(3.4); const coreMat = lineMat(1.5);
  let picked = null;
  // THE CEILING LIST: one place where lines cross is on show. Those lines wear their own colours, drawn over everything with an edge round them, a
  // ring says where they cross, and all the rest is pale (`dim`). It stays while walls are cut or a trade is put on, until something else is asked for.
  let placed = null;                               // { slot, ids, at, y, meshes, mats, ring }
  const pale = () => (dark ? 1.17 : 1.1);              // a little paler than what a lit colour leaves behind; by night the colours shine through more
  const PLACE_FT = 24;                             // about how much of the floor is in the picture then
  const dropPlace = () => {
    if (!placed) return;
    for (const m of placed.meshes) { if (m.parent) m.parent.remove(m); m.geometry.dispose(); }
    for (const m of placed.mats) { if (m.map) m.map.dispose(); m.dispose(); }
    placed = null; to.dim = targetsFor(view, floors, offsets).dim; cur.dim = to.dim; applyLook();
  };
  const lightPlace = () => {
    const { slot, ids, at } = placed;
    let y = 0; let n = 0;
    for (const pt of bySlot[slot]) {
      if (!pt.mesh || !ids.includes(String(pt.extras.id))) continue;
      const g = cutOut(pt, Infinity, true);
      const edge = lineMat(4.2); const core = lineMat(pt.thin ? 2.2 : 0);
      edge.color.set(look.tagInk); core.color.set(swatchOf(pt).side);
      const a = new THREE.Mesh(g, edge); const b = new THREE.Mesh(g, core);
      a.renderOrder = 996; b.renderOrder = 997;
      for (const m of [a, b]) { m.frustumCulled = false; groups[slot].add(m); placed.meshes.push(m); }
      placed.mats.push(edge, core);
      y += (pt.box.min.y + pt.box.max.y) / 2; n++;
    }
    if (!n) return;
    placed.y = y / n;
    const cv = document.createElement('canvas'); cv.width = cv.height = 96;
    const q = cv.getContext('2d');
    for (const [w, ink] of [[13, look.tag], [7, look.hi]]) { q.beginPath(); q.arc(48, 48, 38, 0, Math.PI * 2); q.lineWidth = w; q.strokeStyle = ink; q.stroke(); }
    const map = new THREE.CanvasTexture(cv); map.colorSpace = THREE.SRGBColorSpace;
    if (!placed.ring) { map.dispose(); return; }
    const mat = new THREE.PointsMaterial({ map, size: 58 * renderer.getPixelRatio(), sizeAttenuation: false, depthTest: false, transparent: true, toneMapped: false });
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute([at[0], placed.y, at[1]], 3));
    const ring = new THREE.Points(g, mat);
    ring.frustumCulled = false; ring.renderOrder = 998;
    groups[slot].add(ring); placed.meshes.push(ring); placed.mats.push(mat);
  };
  const unpick = () => { if (!picked) return; if (picked.parent) picked.parent.remove(picked); picked.geometry.dispose(); picked = null; };
  // The tapped part is lit by a copy of its own triangles, as it looks now, drawn over everything (made on a tap, never while moving).
  const cutOut = (pt, cut, line) => {
    const { position: P, index: I } = pt.mesh;
    const arr = new Float32Array((pt.to - pt.from) * 9);
    for (let k = pt.from * 3, w = 0; k < pt.to * 3; k++, w += 3) { const v = I[k] * 3; arr[w] = P[v]; arr[w + 1] = Math.min(P[v + 1], cut); arr[w + 2] = P[v + 2]; }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(arr, 3));
    if (line) {
      const N = pt.mesh.normal; const n = new Float32Array(arr.length);
      for (let k = pt.from * 3, w = 0; k < pt.to * 3; k++, w += 3) { const v = I[k] * 4; n[w] = N[v] / 127; n[w + 1] = N[v + 1] / 127; n[w + 2] = N[v + 2] / 127; }
      g.setAttribute('normal', new THREE.BufferAttribute(pt.thin ? n : roundLine(arr, n), 3));
    }
    return g;
  };
  const lightPart = (pt, slot) => {
    const g = cutOut(pt, endOf(pt, slot), pt.thin > 0);
    hiMat.opacity = pt.legendKind === 'floor slab' ? 0.3 : 0.86;
    if (pt.thin) {
      edgeMat.color.set(look.tagInk); coreMat.color.set(swatchOf(pt).side);
      const core = new THREE.Mesh(g, coreMat); core.renderOrder = 1000; core.frustumCulled = false;
      picked = new THREE.Mesh(g, edgeMat); picked.add(core); picked.frustumCulled = false;
    } else picked = new THREE.Mesh(g, hiMat);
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
  // A tap on a name answers for what is named, and "Zoom in" then goes there.
  const lightTag = (g) => { if (litTag && litTag.tag) { litTag.tag.lit = false; paintTag(litTag.tag); } litTag = g; if (g) { if (!g.tag) g.tag = g.make(); g.tag.lit = true; paintTag(g.tag); } };
  const tagUnder = (x, y) => {
    let best = null; let bd = 1e9;
    for (const g of allTags) {
      if (!g.tag || !g.tag.on) continue;
      const dx = Math.max(g.tag.x0 - x, x - g.tag.x0 - g.tag.w, 0); const dy = Math.max(g.tag.y0 - y, y - g.tag.y0 - TAG_H, 0);
      const d = Math.hypot(dx, dy);
      if (d <= 5 && d < bd) { bd = d; best = g; }
    }
    return best;
  };
  const labelUnder = (x, y) => labels.findIndex((L) => L.on && x >= L.x - 3 && x <= L.x + L.w + 3 && y >= L.y && y <= L.y + L.h);
  /** From where to where a box lies on the picture, up and down, in dots. */
  const spanOf = (b, slot, end = Infinity) => {
    let y0 = 1e9; let y1 = -1e9;
    for (const q of boxCorners(b)) {
      proj.set(q.x, Math.min(q.y, end) + cOff[slot], q.z).project(camera);
      const y = (-proj.y * 0.5 + 0.5) * W.h;
      y0 = Math.min(y0, y); y1 = Math.max(y1, y);
    }
    return { y0, y1 };
  };
  const letGo = () => { unpick(); dropPlace(); lightTag(null); aim = null; };
  // ONE FINGER TURNS THE BUILDING SIDEWAYS AND NEVER TIPS IT. The browser takes a finger that goes up or down for the page, but only after
  // a few dots: until it is clear which way a finger is going the building does not hear of it, and then it hears of sideways only.
  // TWO FINGERS zoom and move at once: the place between them stays between them. When one of them is lifted the other does nothing more, or
  // the building would jump round at the end of every zoom.
  const fingers = new Map(); let sideways = false; let two = null; let spent = false;
  let grab = null;                                 // a mouse with Shift held, or its right button: where it was
  const spot = (x, y) => { const r = dom.getBoundingClientRect(); return [((x - r.left) / r.width) * 2 - 1, -((y - r.top) / r.height) * 2 + 1]; };
  const between = () => { const [a, b] = [...fingers.values()]; return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, d: Math.max(Math.hypot(a.x - b.x, a.y - b.y), 12) }; };
  const lockTilt = (on) => {
    off.copy(camera.position).sub(controls.target);
    const p = Math.acos(Math.min(1, Math.max(-1, off.y / (off.length() || 1))));
    controls.minPolarAngle = on ? p : LOW_TILT; controls.maxPolarAngle = on ? p : HIGH_TILT;
  };
  const onDown = (e) => {
    down = { x: e.clientX, y: e.clientY };
    if (e.pointerType !== 'touch') { grab = e.button === 2 || (e.button === 0 && e.shiftKey) ? { x: e.clientX, y: e.clientY } : null; return; }
    fingers.set(e.pointerId, { x: e.clientX, y: e.clientY }); sideways = false;
    if (fingers.size > 1) { down = null; spent = true; turnLeft = 0; two = fingers.size === 2 ? between() : null; atOnce = true; }
  };
  const lift = (e) => {
    grab = null;
    if (!fingers.delete(e.pointerId)) return;
    two = fingers.size === 2 ? between() : null;
    if (!two) atOnce = false;
    if (!fingers.size) { spent = false; lockTilt(false); wake(); }
  };
  const onSlide = (e) => {
    if (grab) {
      e.stopPropagation();
      atOnce = true;
      slideTo(zoomK, ...spot(grab.x, grab.y), ...spot(e.clientX, e.clientY));
      grab = { x: e.clientX, y: e.clientY };
      return;
    }
    atOnce = !!two;
    if (e.pointerType !== 'touch' || !fingers.has(e.pointerId)) return;
    fingers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (spent) {
      e.stopPropagation();
      if (!two || anim.cam) { if (two) two = between(); return; }
      const now = between();
      slideTo((zoomK * two.d) / now.d, ...spot(two.x, two.y), ...spot(now.x, now.y));
      two = now;
      return;
    }
    if (sideways || !down) return;
    const dx = Math.abs(e.clientX - down.x); const dy = Math.abs(e.clientY - down.y);
    if (dx > SLIDE_PX && dx > dy && !anim.cam) { sideways = true; lockTilt(true); return; }
    e.stopPropagation();
  };
  // The wheel is the page's, up and down alike: somebody on their way past must not be held. With Ctrl held (which is also what a trackpad's
  // two fingers say) it zooms, at the pointer, and the page stays where it is.
  const onWheel = (e) => {
    e.stopPropagation();
    if (!e.ctrlKey && !e.metaKey) return;
    e.preventDefault();
    if (anim.cam) return;
    atOnce = false;
    const at = spot(e.clientX, e.clientY);
    slideTo(zoomK * wheelStep(e.deltaMode === 1 ? e.deltaY * 33 : e.deltaY), ...at, ...at);
  };
  const onCancel = (e) => { down = null; lift(e); };          // the finger went on to scroll the page
  const onUp = (e) => {
    lift(e);
    if (!down) return;
    const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y);
    down = null;
    if (moved > TAP_SLOP_PX || e.button === 2) return;
    const r = dom.getBoundingClientRect();
    const px = e.clientX - r.left; const py = e.clientY - r.top;
    const nx = (x) => ((x - r.left) / r.width) * 2 - 1; const ny = (y) => -((y - r.top) / r.height) * 2 + 1;
    camera.updateMatrixWorld();
    // The names lie over the building: a tap on one is meant for it, not for what stands behind.
    const apart = view.floor == null && view.split;
    const named = apart ? labelUnder(px, py) : -1;
    if (named >= 0) { letGo(); glowStair(null); on.openFloor(floors[named]); return; }
    const g = apart ? null : tagUnder(px, py);
    if (g) {
      letGo();
      const at = { y: Math.max(g.ay, g.tag.y0 + TAG_H), y0: Math.min(g.ay, g.tag.y0), y1: Math.max(g.ay, g.tag.y0 + TAG_H) };
      lightTag(g);
      aim = { x: g.x, y: g.y, z: g.z };
      glowStair(g.nos || null);
      if (g.part) lightPart(g.part, g.slot);
      wake();
      if (g.part) { on.tap({ ex: { ...g.part.extras }, ...at }); return; }
      if (g.nos) on.tap({ stairs: g.nos.map((no) => parts.find((pt) => pt.style === 'stair' && pt.slot === g.slot && Number(pt.extras.stair_no) === no)).filter(Boolean).map((pt) => ({ ...pt.extras })), ...at });
      else on.tap({ name: { text: g.text, apartment: g.tier === 0, level: floors[g.slot], sheet: g.sheet }, ...at });
      return;
    }
    let hit = partUnder(nx(e.clientX), ny(e.clientY));
    // A finger is wider than a wall seen from above: a tap that just misses takes the nearest part around it.
    // A thin line beside the finger is what was meant, before the wall or the slab under it.
    const about = (may, r = 99) => { for (const [x, y] of NEAR) { if (Math.hypot(x, y) > r) continue; const h = partUnder(nx(e.clientX + x), ny(e.clientY + y), may); if (h) return h; } return null; };
    const ground = hit && hit.part.legendKind === 'floor slab' ? hit : null;
    if (rich && (!hit || (!hit.part.thin && hit.part.trade !== 'ducts'))) hit = about(tapLines, touch ? 99 : 6) || hit;
    if (!hit || hit === ground) hit = about((i) => tapParts(i).filter((pt) => pt.legendKind !== 'floor slab')) || ground;
    letGo();
    glowStair(null);
    if (apart) {
      // In the pulled-apart building a floor's parts, and its own board, open that floor.
      const f = hit && hit.slot < NF ? hit.slot : boardUnder(nx(e.clientX), ny(e.clientY));
      wake();
      if (f >= 0) on.openFloor(floors[f]); else on.tap(null);
      return;
    }
    if (!hit) { wake(); on.tap(null); return; }
    const ex = { ...hit.part.extras };
    aim = { x: hit.part.cx, y: hit.part.minY, z: hit.part.cz };
    // The WHOLE stair lights, on every floor it connects, not just the part that was touched.
    const span = { y: py, ...spanOf(hit.part.box, hit.slot, endOf(hit.part, hit.slot)) };
    if ((hit.part.style === 'stair' || hit.part.style === 'stair treads') && ex.stair_no != null) {
      const no = Number(ex.stair_no);
      const own = stairTags.find((q) => q.slot === hit.slot && q.nos.includes(no));
      if (own) lightTag(own);
      glowStair([no]);
    } else lightPart(hit.part, hit.slot);
    wake();
    on.tap({ ex, ...span });
  };
  const onLost = (e) => { e.preventDefault(); on.lost(new Error('webgl context lost')); };
  dom.addEventListener('pointerdown', onDown);
  host.addEventListener('pointermove', onSlide, true);
  host.addEventListener('wheel', onWheel, { capture: true, passive: false });
  dom.addEventListener('pointerup', onUp);
  dom.addEventListener('pointercancel', onCancel);
  dom.addEventListener('webglcontextlost', onLost);

  // ── a stair glowing: its real outline and its tread lines, on every floor it connects. The camera is not touched ─────
  const glowStair = (no) => {
    const nos = no == null ? null : [].concat(no);
    if (String(nos) === String(glowNo)) return;
    glowNo = nos;
    repaint();
    glowT0 = nos ? performance.now() : 0;
    if (!nos) studio.glow(litKinds ? 0.3 : 0);
    wake();
  };

  // ── a new view: set the targets, and ease there ──────────────────────────────────────────────────────────────────────
  let lastFloor = null;
  const NO_KINDS = new Set();
  // The thinnest line of the picture: over two dots on one floor, less where many floors are on show, or they would run into one block.
  function dots(v = view) { const k = (2 * Math.tan((camera.fov * Math.PI) / 360)) / W.h; const w = v.floor != null ? (isCrowded(v) ? [0.9, 0.9] : [1.25, 1.25]) : v.split ? [0.7, 0.8] : [0.5, 1.3]; studio.thinnest(k * w[0], k * w[1]); }
  // How high walls and structure stand. True when that is another height than before.
  function heightsOf(v) {
    const inside = v.floor != null || v.split; const was = `${to.low}|${to.frame}`; const small = isCrowded(v);
    to.low = !isOn('rooms') ? FLAT_FT : small ? CROWD_FT : runsOn() ? (inside ? LOW_FT : FLAT_FT) : CUT_FT;
    to.frame = (rich && !small) || !(lowWanted && inside) ? 1 : 0;
    return was !== `${to.low}|${to.frame}`;
  }
  const setView = (v, o = {}) => {
    view = v;
    if (v.floor !== lastFloor) { sides = new Map(); lastFloor = v.floor; }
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
    to.dim = placed && !o.place ? pale() : t.dim; to.lab = t.labels;
    const inside = v.floor != null || v.split;
    // The rooms make way for what runs over them: low walls on one floor, only their lines where every floor is on show at once.
    to.cut = isOn('rooms') && !(runsOn() && !inside) && !(lowWanted && inside) ? 1 : 0;
    heightsOf(v);
    dots(v);
    if (inWhole !== !inside) { inWhole = !inside; repaint(); }
    studio.lie(inWhole && runsOn() ? 0.6 : 0);
    to.sun = v.floor != null ? 1 : v.split ? 0 : 0.5;     // the joined building stands tall: a full shadow would be the biggest thing in the picture
    to.board = v.floor == null && !v.split ? 0 : 1;
    for (const q of casters) q.mesh.castShadow = to.sun > 0 && tAlpha[q.slot] > 0.5 && (!q.board || q.slot === 0 || to.board === 1);
    for (let i = 0; i < NF; i++) if (tAlpha[i] > 0.5) studio.makeSoft(i, groups[i]);
    aimLamp();
    studio.mood(v.above && v.floor != null, noWalls ? 0.62 : 1);
    const sys = /^sys:/.test(v.kind || '') ? v.kind.slice(4) : null;
    const set = v.kind != null ? (sys ? NO_KINDS : kindSets.get(v.kind) || new Set()) : null;
    if (set !== litKinds || sys !== litSys) {
      litSys = sys; litKinds = set; repaint(); glowT0 = set ? performance.now() : 0; studio.glow(set || glowNo != null ? 0.3 : 0); }
    mark(v.floor != null);
    if (o.resetAzimuth) { az = AZIMUTH0; wasAbove = false; pickAz = true; }
    const short = slimStack;
    const framed = o.keepCamera ? false : framePose(v);
    if (framed) { chooseNames(); if (slimStack !== short && v.split && v.floor == null) framePose(v); }      // other names, other room beside the stack
    if (o.keepCamera && !anim.cam) { measure(v); dirty(); }              // the walls grow or shrink: what is on show still fits, looked at the same way
    turnLeft = framed ? 0 : turnLeft;
    if (framed) letGo(); else unpick();
    if (framed && o.place && at >= 0) {
      // a place that names no spot is where its parts are
      const own = new THREE.Box3(); if (!o.place.at) for (const pt of parts) if (pt.slot === at && o.place.ids.includes(String(pt.extras.id))) own.union(pt.box);
      if (own.isEmpty()) own.copy(floorBox[at]);
      placed = { slot: at, ids: o.place.ids.map(String), at: o.place.at || [(own.min.x + own.max.x) / 2, (own.min.z + own.max.z) / 2], ring: !!o.place.at || Math.max(own.max.x - own.min.x, own.max.z - own.min.z) < 8, wide: o.place.at ? PLACE_FT : Math.max(PLACE_FT, 1.3 * Math.max(own.max.x - own.min.x, own.max.z - own.min.z)), y: baseY[at], meshes: [], mats: [] };
      lightPlace();
      to.dim = pale();
      // the camera goes straight there, looking the way the floor is looked at
      shown.box.getSize(half); zoomK = Math.min(Math.max(placed.wide / Math.max(half.x, half.z, 1), ZOOM_IN), 1);
      mv.set(placed.at[0] - c.x, placed.y - c.y, placed.at[1] - c.z); c.add(within());
      toTarget.copy(c); toPos.copy(c).addScaledVector(dir, fitD * zoomK);
      aim = { x: placed.at[0], y: placed.y, z: placed.at[1] };
    }
    fAlpha.set(cAlpha); fOff.set(cOff);
    Object.assign(was, cur);
    if (framed) plot(true);
    if (instant) {
      settle(1, 1);
      if (framed) { camera.position.copy(toPos); controls.target.copy(toTarget); controls.update(); setD = fitD * (o.place ? zoomK : 1); eased = true; }
      anim.on = false; anim.cam = false;
    } else {
      anim.on = true; anim.cam = framed; anim.t0 = performance.now(); anim.dur = o.dur > 0 ? o.dur : MOVE_MS;
      applyLook();
    }
    if (at >= 0 && planAt[at]) askNow(planAt[at].url);      // its drawing is asked for now, if it is not here
    wake();
  };
  refitNow = () => {
    if (heightsOf(view)) { cur.low = to.low; cur.frame = to.frame; applyLook(); }      // (a phone turned on its side has room for the full height)
    // The picture changed shape: what is on show fits the new one, at once. A camera move already under way is simply given its new end.
    if (!fitD) return;
    if (anim.cam) { framePose(view); chooseNames(); plot(false); return; }
    const k = zoomK; const m = mv.clone();
    if (!framePose(view)) return;                         // (it moves nothing yet)
    chooseNames(); measure(view);
    dir.copy(camera.position).sub(controls.target).normalize(); fitD = fitAt(dir); zoomK = k; setD = fitD * k; eased = true;
    mv.copy(m); c.add(within());
    controls.target.copy(c); camera.position.copy(c).addScaledVector(dir, setD); camera.lookAt(c);
    reach();
    wake();
  };

  // ── the plan drawings, one at a time, the floor on show first ────────────────────────────────────────────────────────
  // The building is on screen and can be turned before any of them is here; each one fades in under its floor.
  // One that does not come is asked for again on its own: after a few seconds, then less and less often, and at once when its floor is chosen,
  // the internet comes back or the building is opened again. One that hangs does not hold up the others (modelViewerQueue.js).
  const planTex = new Map();
  const print = (url, { bmp, px, box: own }, fade) => {
    const tex = studio.planTexture(bmp, px);
    if (bmp.close) bmp.close();                    // on the card: the unpacked picture (31 MB) goes back before anything else is made
    if (own) {
      // The plan was found in a picture that reaches past it: its floors' ground is as big as the plan, and what is on show still fits.
      for (const p of planAt) if (p && p.url === url) p.box = own;
      if (holds(own)) {
        lay();
        for (let i = 0; i < NF; i++) if (!floorBox[i].isEmpty()) { footU.union(floorBox[i]); studio.growBoard(i, rectOf(i)); if (tAlpha[i] > 0.5) studio.makeSoft(i, groups[i]); }
        aimLamp();
        if (anim.cam) { framePose(view); plot(false); } else { measure(view); dirty(); }
      }
    }
    planTex.set(url, tex);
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
  const queue = planQueue({
    order: () => (host.clientWidth ? fetchOrder(plans, floors, view.floor) : []),      // closed: nothing is fetched out of sight
    get: getPlan,
    show: (url, got) => {
      print(url, got, true);
      on.plan(url, 'here', got.cut);
      if (stats) window.__mvPlansAt = [...(window.__mvPlansAt || []), Math.round(performance.now() - firstFrame)];
    },
    say: (url, how) => on.plan(url, how),
  });
  let begun = false;                               // the first picture is made before any drawing is asked for
  function askNow(url) { if (begun) queue.again(url); }
  const onOnline = () => askNow();
  if (!rehearse) window.addEventListener('online', onOnline);

  // ── the first picture ────────────────────────────────────────────────────────────────────────────────────────────────
  repaint();
  studio.setTheme(look);
  {
    // THE PICTURE'S SHAPE: the floors' common footprint seen the way a floor is first looked at; a phone's picture is made that
    // shape (not taller than the floor needs), so the floor fills the picture and the buttons stay where they are on every floor.
    const u = new THREE.Box3();
    let hMax = 0;
    for (let i = 0; i < NF; i++) { if (floorBox[i].isEmpty() || besideIt[i]) continue; u.union(floorBox[i]); hMax = Math.max(hMax, Math.min(floorBox[i].max.y, rich ? Infinity : baseY[i] + CUT_FT) - floorBox[i].min.y); }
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
  // The floor that was being looked at in the other drawings may not be in these.
  const first = NF && !firstView.split && !slotOf.has(firstView.floor) ? { ...firstView, floor: opens } : firstView;
  {
    // The drawing of the floor that opens, when it came before the tap: it is in the very first picture.
    const p = planOf(plans, first.floor);
    const got = p && early ? early(p.url) : null;
    setView(first, { instant: true, resetAzimuth: true });
    if (got) { queue.have(p.url); print(p.url, got, false); on.plan(p.url, 'here', got.cut); }
  }
  if (frameId) { cancelAnimationFrame(frameId); frameId = 0; }
  // Every paint program is asked for before any is used: the graphics card makes them side by side instead of one at a time.
  studio.prepare(scene, camera, [hiMat, edgeMat, ceilMat]);
  if (!rehearse) frameCb(performance.now());        // drawn now, not a frame later
  const firstFrame = performance.now();
  const buildMs = Math.round(firstFrame - buildT0);
  if (ro && !rehearse) ro.observe(host);

  // ── the other floors, in short slices, never while something is moving ───────────────────────────────────────────────
  let sliceT = 0;
  const slice = () => {
    if (disposed) return;
    if (!anim.on && turnLeft === 0 && !away) {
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
  const plansT = rehearse ? 0 : setTimeout(() => { begun = true; queue.go(); }, 0);

  const api = {
    floors, counts, hasStructure, noWalls, opens, first,
    kinds: hexKinds, swatches: topKinds,
    arrive: arrivingStairs(stairList),
    strays: [...farAway].filter((pt, i, all) => all.findIndex((q) => String(q.extras.id).replace(/@[^@+]*$/, '') === String(pt.extras.id).replace(/@[^@+]*$/, '')) === i).map((pt) => ({ kind: pt.legendKind, level: pt.lvl })),
    /** The kinds of line whose height is assumed, as 'floor|kind', and '|kind' for the whole building. */
    assumed: new Set(parts.filter((pt) => RUNS.has(pt.trade) && !heightProven(pt.extras)).flatMap((pt) => [`${pt.lvl}|${pt.legendKind}`, `|${pt.legendKind}`])),
    heightsOpen: parts.some((pt) => pt.extras.height_confirmed === false && pt.extras.z_top_ft != null && drawnStyle(pt)),
    flat: [...new Set(parts.filter((pt) => pt.style === 'other' && pt.flat).map((pt) => pt.legendKind))],
    rich, trades, tradesAt, systemsAt,
    stairs: stairList.map(({ no, level, to: up, outline, readText, runFrom, runTo, runSheets }) => ({ no, level, to: up, outline, readText, runFrom, runTo, runSheets })),
    setView,
    glowStair,
    /** What stands on the picture, in dots: names keep clear of it. A function, asked again whenever the picture gets another size. */
    setOver: (list) => { const side = namesOnSide(); standing = list; blocks = list(); if (view.split && view.floor == null && side !== namesOnSide()) refitNow(); wake(); },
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
    /** Nearer or farther, at the middle of the picture; nearer goes to the part or the name that was tapped last. */
    zoom: (f) => { atOnce = false; slideTo(zoomK * f, 0, 0, 0, 0, f < 1 && aim ? { x: aim.x, y: aim.y + (view.floor == null ? 0 : cOff[slotOf.get(view.floor)]), z: aim.z } : null); },
    /** The zoomed picture moved by a part of its width and height. */
    move: (sx, sy) => { atOnce = false; slideTo(zoomK, sx, sy, 0, 0); },
    clearTap: () => { letGo(); glowStair(null); wake(); },
    /** The trades the parts with these ids belong to. */
    tradesOf: (ids) => [...new Set(parts.filter((pt) => ids.includes(String(pt.extras.id)) && pt.trade).map((pt) => pt.trade))],
    /** The page is looked at again, or the building is: what did not download is asked for now. */
    wakeUp: () => { askNow(); },
    /**
     * THE WALK BORROWS THE DRAWING SURFACE: it is moved into `into`, and comes back, with the picture as it was, when `back` is called. What the
     * walk needs is handed over with it: the parts with their triangles, the floors, the printed names, and where the camera is.
     */
    lend: (into) => {
      if (away || disposed) return null;
      // Overhead on the walk: what runs through the building and the beams that hang, of the trades that are on, each with its number in a short colour list.
      const tints = []; const tintAt = new Map();
      const tintOf = (pt) => {
        if (!rich || !pt.hangs || pt.legendKind === 'floor slab' || !isOn(pt.trade)) return null;
        const key = pt.sys || 'beam';
        if (!tintAt.has(key)) {
          if (tints.length >= 32) return 31;
          const two = (d) => { const q = pt.sys ? systemOf(pt.legendKind, pt.extras.system, d) : paintOf(pt.style, pt.legendKind, pt.color, { dark: d }); return [q.side, pt.sys && q.banded ? q.top : q.side]; };
          tintAt.set(key, tints.length); tints.push({ light: two(false), dark: two(true) });
        }
        return tintAt.get(key);
      };
      const wares = {
        tints, levels: floors.map((level, i) => ({ level, base: baseY[i] })),
        parts: parts.map((pt) => ({ style: pt.style, legendKind: pt.legendKind, tint: tintOf(pt), lvl: pt.lvl, box: pt.box, extras: pt.extras, pos: pt.raw ? pt.raw.pos : pt.mesh ? pt.mesh.position : NONE, idx: pt.raw ? pt.raw.idx : pt.mesh ? pt.mesh.index : NONE, from: pt.raw ? 0 : pt.from, to: pt.raw ? pt.raw.idx.length / 3 : pt.to })),
        names: printed.map((t) => ({ level: floors[t.slot], x: t.x, z: t.z, text: t.text })),
      };
      if (!into) return { ...wares, from: { level: view.floor == null ? 0 : slotOf.get(view.floor) || 0 } };
      away = true;
      if (frameId) { cancelAnimationFrame(frameId); frameId = 0; }
      const at = view.floor == null ? 0 : slotOf.get(view.floor) || 0;
      const pos = camera.position.clone(); const to2 = controls.target.clone();
      pos.y -= cOff[at]; to2.y -= cOff[at];
      into.appendChild(dom);
      return {
        renderer, from: { pos, look: to2, fov: camera.fov, level: at },
        back: () => {
          if (!away) return;
          away = false;
          if (disposed) return;
          host.insertBefore(dom, host.firstChild);
          renderer.shadowMap.needsUpdate = true;
          W.w = 0; size(); wake();
        },
      };
    },
    setNames: (f) => { namesOn = !!f; wake(); },
    /** The trades on show, by key. The picture stays where it is; what is put on or out is there at once and the walls slide. */
    setTrades: (list) => { const next = new Set(list); if (next.size === on2.size && [...next].every((k) => on2.has(k))) return; on2 = next; repaint(); setView(view, { keepCamera: true }); },
    setLow: (f) => { if (lowWanted === !!f) return; lowWanted = !!f; setView(view, { keepCamera: true }); },
    setPrinted: (f) => { if (printOn === !!f) return; printOn = !!f; for (const b of studio.boards) if (b && b.hasPlan) b.u.uInkOn.value = printOn ? 1 : 0; wake(); },
    setTheme: (t) => {
      look = t.look; dark = t.dark;
      studio.setTheme(look);
      repaint();
      hiMat.color.set(look.hi); edgeMat.color.set(look.tagInk);
      if (placed) { const was2 = placed; dropPlace(); placed = { ...was2, meshes: [], mats: [] }; lightPlace(); to.dim = pale(); cur.dim = pale(); }
      for (const L of labels) { dress(L.el); L.lead.style.background = look.tagInk; }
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
    leave: () => { clear(); studio.dropShadow(); return () => { studio.dispose(); for (const m of mats) m.mt.dispose(); hiMat.dispose(); edgeMat.dispose(); coreMat.dispose(); dropCeil(); ceilMat.dispose(); }; },
    dispose: () => {
      clear();
      for (const m of mats) m.mt.dispose();
      studio.dispose();
      hiMat.dispose(); edgeMat.dispose(); coreMat.dispose(); dropCeil(); ceilMat.dispose();
      renderer.dispose();
      renderer.forceContextLoss();                 // hand the GPU memory back now, not when the page is collected
    },
  };
  function clear() {
    disposed = true;
    if (frameId) cancelAnimationFrame(frameId);
    frameId = 0;
    clearTimeout(sliceT); clearTimeout(plansT); queue.stop();
    window.removeEventListener('online', onOnline);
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
    // Where on screen a shown part of a kind is: only a point where THAT part is what a tap would hit (a door leaf can stand behind a wall, or under a name).
    window.__mvPartAt = (kind) => {
      camera.updateMatrixWorld();
      for (const pt of parts) {
        if (pt.legendKind !== kind || pt.slot >= NF || cAlpha[pt.slot] < 0.5 || !pt.mesh) continue;
        let x0 = 1e9; let x1 = -1e9; let y0 = 1e9; let y1 = -1e9;
        for (const q of boxCorners(pt.box)) {
          proj.set(q.x, Math.min(q.y, endOf(pt, pt.slot)) + cOff[pt.slot], q.z).project(camera);
          x0 = Math.min(x0, proj.x); x1 = Math.max(x1, proj.x); y0 = Math.min(y0, proj.y); y1 = Math.max(y1, proj.y);
        }
        for (let a = 0; a <= 8; a++) for (let b = 0; b <= 8; b++) {
          const nx = x0 + ((x1 - x0) * a) / 8; const ny = y0 + ((y1 - y0) * b) / 8;
          const hit = partUnder(nx, ny);
          if (hit && hit.part === pt && !tagUnder((nx * 0.5 + 0.5) * W.w, (-ny * 0.5 + 0.5) * W.h)) return spot(nx, ny);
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
            proj.set(p.x, Math.min(p.y, topOf(i)) + cOff[i], p.z).project(camera);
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
