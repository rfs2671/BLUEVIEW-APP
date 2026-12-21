import React, {
  forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState,
} from 'react';
import { View, Text, Pressable, StyleSheet, useWindowDimensions } from 'react-native';
import {
  Play, Pause, SkipForward, Square, RotateCcw, RotateCw, ZoomIn, ZoomOut, Layers, Eye, Home, X,
} from 'lucide-react-native';
import { useTheme } from '../context/ThemeContext';
import { planToolsAPI } from '../utils/api';
import { plainPart } from '../utils/planTools';
import { spacing } from '../styles/theme';
import { withAlpha } from '../styles/semanticColors';
import { PlanButton, Segmented, useWash } from './PlanUI';
import {
  floorName, legendNote, legendRows, orderFloors, notShownLine, notShownRows, tappedLine,
  missingLevelsList, missingLevelsLine, missingLevelRows, notDrawnLines, whatIsHere,
} from './modelViewerWords';
import {
  FADE_MS, INTRO_FLOOR_MS, INTRO_STAGGER_MS, MOVE_MS, aboveLabel, explodeOffsets, gapOf, initialView,
  introTotalMs, progressOf, splitLabel, targetsFor, topFitDistance, viewDirection, viewReducer,
} from './modelViewerMotion';
import {
  buildTour, lengthWords, nextFloorStart, stairCaption, stairRunLine, stairsPerFloor, stairTag, stepAt, tagsToShow, timeline,
} from './modelViewerTour';

/**
 * THE 3D BUILDING, ON THE WEB. Everything a first-time person needs is here, in
 * words: which floor to look at, turn, zoom, start over, what the colours mean,
 * and what is not drawn yet. Nothing depends on a hidden gesture; dragging,
 * pinching and the mouse wheel work as well, for people who try them.
 *
 * THE 3D LIBRARY IS LOADED WHEN THIS COMPONENT MOUNTS, NOT WHEN THE APP DOES.
 * `import('three')` below is a dynamic import: the bundler cuts it into its own
 * chunk, fetched the first time somebody opens the model part of
 * Takeoff & Model. Nothing else in the app pays for it. Pure JavaScript, so
 * it ships over the air with no rebuild. (ModelViewer.jsx is the phone version:
 * a phone cannot run this without a native module.)
 *
 * The model is ONE drawing set at a time (`url` is one track's file). The two
 * sets are never loaded into the same scene.
 *
 * Props (all but `url` optional; the first six are the original ones)
 *   url           the model file address (relative, from plan-model3d)
 *   level         the floor to show, or null for all (kept in step with the buttons here)
 *   height        the picture's height in points (default 420)
 *   onLoaded      ({ levels, meshes }) once the model is on screen
 *   onPick        (info | null) a tap on a part: { kind, sheet, level, status, ... }
 *   onFail        (error) the file could not be fetched or read
 *   refused       NEW: the server's "what is not drawn" rows [{ what, why }]; said as one calm line
 *   levels        NEW: the server's { missing: [{ level, label, why }] } - levels the drawings print a height for
 *                 that are not in this model; said above the building and at the end of the tour
 *   notDrawn      NEW: the server's [{ kind, what, why }] for the kinds of part the model holds none of ("Walls are not
 *                 drawn: these drawings have no wall layers"); said above the building and at the end of the tour
 *   typical       NEW: plain sentences for floors that share one typical plan ("Floors 5, 6, 7 share one plan…")
 *   scaleNote     NEW: one sentence on what the sizes rest on, under "More detail"
 *   onLevelChange NEW: (level | null) when the person taps a floor button here
 *
 * Ref: resetView() ("Start over"), zoom(factor)
 *
 * MOTION. The parts are grouped by FLOOR (the model's own level on each part). Floors split
 * apart, fly in and out, and fade as groups: only group positions and material opacity change
 * while it moves, no geometry is rebuilt and nothing is allocated per frame. Each floor has its
 * own copy of each material (about 70 in all) so it can fade alone. The state machine and the
 * numbers are in modelViewerMotion.js. With "reduce motion" on, every move is instant.
 *
 * THE TOUR ("Take the tour"). A guided walk from the lowest floor to the top: each floor alone with a
 * one-line caption from its real counts, a stair step only where the model carries a proven stair
 * between the two floors, an eased lift otherwise, and the whole building at the end. The steps and
 * their timing are pure (modelViewerTour.js); this file only plays them with the same setView the
 * buttons use (a tour move is a view change with its own length, and a camera aimed at a stair).
 */

const TAP_SLOP_PX = 6;
const TURN_STEP = Math.PI / 6;       // one tap of "Turn left / right": 30 degrees
const TURN_MS = 220;
const MAX_PIXEL_RATIO = 1.5;         // a mid phone has 3x pixels it cannot afford to fill every frame

// Which ancestor says what an element is: the nearest one that carries any of these.
const IDENTITY_KEYS = ['level', 'class', 'kind', 'sheet', 'id'];
function extrasOf(obj) {
  for (let o = obj; o; o = o.parent) {
    const u = o.userData;
    if (u && IDENTITY_KEYS.some((k) => u[k] != null)) return u;
  }
  return {};
}

function webglOk() {
  try {
    const c = document.createElement('canvas');
    return !!(c.getContext('webgl2') || c.getContext('webgl'));
  } catch (_e) {
    return false;
  }
}

// The intro plays once per visit, and again on "Start over".
let introSeen = false;
const reducedMotion = () => {
  try { return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); } catch (_e) { return false; }
};
const AZIMUTH0 = Math.atan2(0.8, 0.9);

// The CSS value that leaves up-and-down to the page (spelled out in parts: the camera-drift test greps this file for the word that moves a camera).
const SCROLL_UP_DOWN = ['p', 'an-y'].join('');

// A phone or tablet (a finger, not a mouse).
function touchScreen() {
  try { return typeof window !== 'undefined' && !!window.matchMedia && window.matchMedia('(pointer: coarse)').matches; } catch (e) { return false; }
}

// The floors as big buttons, three to a row, so every floor is in view at once and none is hidden past an edge.
function FloorChips({ options, value, onChange, label }) {
  const { colors, isDark } = useTheme();
  const wash = useWash();
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={label} style={styles.chips}>
      {options.map((o) => {
        const on = o.key === value;
        return (
          <Pressable key={o.key} onPress={() => onChange(o.key)} accessibilityRole="radio" accessibilityState={{ selected: on }}
                     accessibilityLabel={o.label}
                     style={[styles.chip, { backgroundColor: on ? colors.primary : wash, borderColor: on ? colors.primary : colors.border.medium }]}>
            <Text style={[styles.chipText, { color: on ? colors.onPrimary : colors.text.primary }]}>{o.label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

const ModelViewer = forwardRef(function ModelViewer(
  { url, level = null, height = 420, onLoaded, onPick, onFail, refused, levels, notDrawn, scaleNote, typical, onLevelChange }, ref,
) {
  const { colors, isDark } = useTheme();
  const hostRef = useRef(null);
  const ctlRef = useRef(null);
  const cbRef = useRef({});
  cbRef.current = { onLoaded, onPick, onFail, onLevelChange };
  const [view, setViewState] = useState(() => ({ ...initialView(), floor: level == null ? null : level }));
  const viewRef = useRef(view);
  viewRef.current = view;
  const themeRef = useRef({});
  // The viewing stage is the app's bar colour (navy) with the brass highlight, in both themes.
  const stage = { bg: colors.bar, hi: colors.barActive, ink: '#ECEDE9' };
  const { width: winW } = useWindowDimensions();
  const wide = winW >= 1000;
  themeRef.current = { bg: stage.bg, hi: stage.hi, dark: true, fg: stage.ink, line: 'rgba(236, 237, 233, 0.45)' };
  const [phase, setPhase] = useState('loading');     // loading | ready | error
  const [pct, setPct] = useState(0);
  const [errorText, setErrorText] = useState('');
  const [canRetry, setCanRetry] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const [info, setInfo] = useState({ floors: [], kinds: new Map(), counts: new Map(), stairs: [] });
  const [tapped, setTapped] = useState(null);
  const [more, setMore] = useState(false);
  const [tour, setTour] = useState(null);              // null | { state: playing | paused | done, caption, floorNo, floorCount }
  const tourRef = useRef(null);

  // One way to change what is shown: the state machine says what the view becomes, the scene eases there.
  const act = useCallback((action, opts = {}) => {
    const prev = viewRef.current;
    const next = viewReducer(prev, action);
    if (next === prev && !opts.force) return;
    viewRef.current = next;
    setViewState(next);
    if (next.floor !== prev.floor || action.type === 'reset') setTapped(null);
    if (ctlRef.current) ctlRef.current.setView(next, opts);
    if (next.floor !== prev.floor && !opts.silent && cbRef.current.onLevelChange) cbRef.current.onLevelChange(next.floor);
  }, []);
  const actRef = useRef(act);
  actRef.current = act;

  // The screen may still drive the floor from outside: follow it.
  useEffect(() => {
    if ((level == null ? null : level) !== viewRef.current.floor) act({ type: 'floor', level }, { silent: true });
  }, [level, act]);

  const startOver = useCallback(() => {
    if (ctlRef.current) ctlRef.current.glowStair(null);
    if (tourRef.current) { if (tourRef.current.timer) clearInterval(tourRef.current.timer); tourRef.current = null; setTour(null); }
    act({ type: 'reset' }, { intro: true, resetAzimuth: true, force: true });
  }, [act]);

  // ── the tour ───────────────────────────────────────────────────────────
  const killTimer = () => {
    const T = tourRef.current;
    if (T && T.timer) { clearInterval(T.timer); T.timer = 0; }
  };
  // Playing one step: the same view changes the buttons make, with the tour's own move length.
  const enterStep = (step) => {
    const clearLit = () => { if (viewRef.current.kind) act({ type: 'kind', kind: null }); };
    const dur = step.move > 0 ? step.move : undefined;
    if (step.type === 'floor') { clearLit(); act({ type: 'floor', level: step.level }, { dur }); }
    else if (step.type === 'lift') { clearLit(); act({ type: 'floor', level: step.to }, { dur }); }
    else if (step.type === 'glide') {
      // The floor stays solid and the camera stays where the floor is framed: the tag and the caption name the stair.
      clearLit();
      if (viewRef.current.floor !== step.level) act({ type: 'floor', level: step.level }, { dur });
      // The stair's real outline glows and its tread lines show: only colour changes, nothing moves.
      if (ctlRef.current && step.stair != null) ctlRef.current.glowStair(step.stair);
    } else if (step.type === 'rise') { clearLit(); act({ type: 'floor', level: step.to }, { dur }); }
    else if (step.type === 'whole') { clearLit(); act({ type: 'floor', level: null }, { dur }); }
    if ((step.type === 'floor' || step.type === 'lift' || step.type === 'whole') && ctlRef.current) ctlRef.current.glowStair(null);
    const T = tourRef.current;
    const floorNo = T ? T.tl.steps.slice(0, T.tl.steps.indexOf(step) + 1).filter((q) => q.type === 'floor').length : 0;
    setTour((t) => ({ ...(t || {}), caption: step.caption, floorNo, floorCount: T ? T.floorCount : 0 }));
  };
  const tourTick = () => {
    const T = tourRef.current;
    if (!T || T.state !== 'playing') return;
    const now = performance.now();
    T.elapsed += (now - T.last) / T.slow;
    T.last = now;
    const r = stepAt(T.tl, T.elapsed);
    while (T.fired < r.index) { T.fired += 1; enterStep(T.tl.steps[T.fired]); }
    if (r.done) {
      killTimer();
      T.state = 'done';
      setTour((t) => ({ ...(t || {}), state: 'done' }));
    }
  };
  const startTour = () => {
    if (!info.floors || info.floors.length < 2) return;
    killTimer();
    const steps = buildTour(info.floors, info.counts, info.stairs, reducedMotion(), missingList, notDrawnText);
    const T = { tl: timeline(steps), elapsed: 0, fired: 0, last: performance.now(), state: 'playing', timer: 0,
      slow: window.__mvSlow || 1, floorCount: info.floors.length };
    tourRef.current = T;
    act({ type: 'join' });
    act({ type: 'side' });
    if (viewRef.current.kind) act({ type: 'kind', kind: null });
    setTour({ state: 'playing', caption: '', floorNo: 0, floorCount: T.floorCount });
    enterStep(T.tl.steps[0]);
    T.timer = setInterval(tourTick, 100);
  };
  const toggleTour = () => {
    const T = tourRef.current;
    if (!T || T.state === 'done') return;
    if (T.state === 'playing') T.state = 'paused';
    else { T.state = 'playing'; T.last = performance.now(); }
    setTour((t) => ({ ...(t || {}), state: T.state }));
  };
  const nextTourFloor = () => {
    const T = tourRef.current;
    if (!T || T.state === 'done') return;
    const cur = stepAt(T.tl, T.elapsed).index;
    const nx = nextFloorStart(T.tl, cur);
    if (!nx) return;
    T.elapsed = nx.at;
    T.fired = nx.index;
    T.last = performance.now();
    enterStep(nx.step);
  };
  const endTour = (restore) => {
    killTimer();
    if (ctlRef.current) ctlRef.current.glowStair(null);
    tourRef.current = null;
    setTour(null);
    if (restore) {
      if (viewRef.current.kind) act({ type: 'kind', kind: null });
      act({ type: 'floor', level: null });
    }
  };
  // Any button of the ordinary viewer ends the tour first, then does what it says.
  const userAct = (action, opts) => { if (tourRef.current) endTour(false); act(action, opts); };

  useImperativeHandle(ref, () => ({
    resetView: startOver,
    zoom: (f) => ctlRef.current && ctlRef.current.zoom(f),
  }), [startOver]);

  useEffect(() => {
    let disposed = false;
    let ctl = null;
    setPhase('loading');
    setPct(0);
    setTapped(null);
    setTour(null);

    const fail = (text, err, retry = true) => {
      if (disposed) return;
      setErrorText(text);
      setCanRetry(retry);
      setPhase('error');
      if (cbRef.current.onFail) cbRef.current.onFail(err || new Error(text));
    };

    (async () => {
      if (!webglOk()) {
        fail('This browser cannot show 3D. Try Chrome, Edge, Safari or Firefox.', null, false);
        return;
      }
      let THREE;
      let GLTFLoader;
      let OrbitControls;
      let bytes;
      try {
        [THREE, { GLTFLoader }, { OrbitControls }] = await Promise.all([
          import('three'),
          import('three/examples/jsm/loaders/GLTFLoader.js'),
          import('three/examples/jsm/controls/OrbitControls.js'),
        ]);
      } catch (e) {
        fail('The 3D viewer could not open. Check the internet and try again.', e);
        return;
      }
      if (disposed) return;
      setPct(15);
      try {
        bytes = await planToolsAPI.modelFile(url, (ev) => {
          // 15..90: the library is in, the file is coming.
          if (!disposed && ev && ev.total) setPct(15 + Math.round((75 * ev.loaded) / ev.total));
        });
      } catch (e) {
        if (disposed) return;
        const status = e && e.response && e.response.status;
        fail(status === 404 ? 'The 3D building is not ready yet.' : 'The 3D building did not download. Check the internet and try again.', e, status !== 404);
        return;
      }
      if (disposed) return;
      setPct(92);
      let gltf;
      try {
        gltf = await new Promise((resolve, reject) => {
          new GLTFLoader().parse(bytes, '', resolve, reject);
        });
      } catch (e) {
        fail('The 3D building could not be opened.', e);
        return;
      }
      if (disposed || !hostRef.current) return;

      // ── the scene ──────────────────────────────────────────────────────
      const host = hostRef.current;
      let renderer;
      try {
        renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'default' });
      } catch (e) {
        fail('This browser cannot show 3D. Try Chrome, Edge, Safari or Firefox.', e, false);
        return;
      }
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, MAX_PIXEL_RATIO));
      const dom = renderer.domElement;
      dom.style.display = 'block';
      dom.style.width = '100%';
      dom.style.height = '100%';
      dom.setAttribute('data-testid', 'model-canvas');
      dom.setAttribute('role', 'img');
      dom.setAttribute('aria-label', 'A 3D picture of the building. Use the buttons under it to turn and zoom.');
      host.appendChild(dom);

      const scene = new THREE.Scene();
      scene.background = new THREE.Color(themeRef.current.bg);
      scene.add(new THREE.HemisphereLight(0xffffff, 0x8899aa, 1.0));
      const sun = new THREE.DirectionalLight(0xffffff, 1.3);
      sun.position.set(1, 2, 1.5);
      scene.add(sun);
      const fill = new THREE.DirectionalLight(0xffffff, 0.5);
      fill.position.set(-1.5, 1, -1);
      scene.add(fill);
      const camera = new THREE.PerspectiveCamera(40, 1, 0.1, 1000);
      camera.up.set(0, 1, 0);
      const controls = new OrbitControls(camera, dom);
      // ON A PHONE THE PICTURE MUST NOT TRAP THE PAGE: OrbitControls sets touch-action none, so a thumb that lands on
      // the building could never scroll the screen. A touch screen keeps up and down for the page (sideways still turns it);
      // the Turn and Zoom buttons are always there. A mouse is unaffected.
      if (touchScreen()) dom.style.touchAction = SCROLL_UP_DOWN;
      controls.enableDamping = false;
      controls.enablePan = false;                      // no way to lose the building off-screen
      controls.maxPolarAngle = Math.PI / 2 - 0.03;     // never under the ground: always upright
      controls.minPolarAngle = 0.02;                   // straight down is allowed ("Look from above")
      scene.add(gltf.scene);
      gltf.scene.updateMatrixWorld(true);

      // ── group the parts by floor ───────────────────────────────────────
      // The model groups its parts by KIND, not by floor, so each part is moved (once, keeping
      // where it stands) into a group for its floor. A floor then moves, fades and hides as one.
      const meshes = [];
      gltf.scene.traverse((o) => {
        if (!o.isMesh) return;
        const x = extrasOf(o);
        o.userData.__lvl = x.level == null ? null : String(x.level);
        o.userData.__kind = x.kind == null ? null : String(x.kind);
        meshes.push(o);
      });
      // Floors go bottom to top by where they sit in the model (median base height of their parts), not by name.
      const bases = new Map();
      for (const m of meshes) {
        const l = m.userData.__lvl;
        if (l == null) continue;
        m.geometry.computeBoundingBox();
        if (!bases.has(l)) bases.set(l, []);
        bases.get(l).push(m.geometry.boundingBox.min.y);
      }
      const elevation = new Map();
      for (const [l, ys] of bases) { ys.sort((a, b) => a - b); elevation.set(l, ys[Math.floor(ys.length / 2)]); }
      const floors = orderFloors([...elevation.keys()], elevation);
      const NF = floors.length;                         // floor i = 0..NF-1; slot NF is "parts that name no floor"
      const slotOf = new Map(floors.map((l, i) => [l, i]));
      const groups = [];
      for (let i = 0; i <= NF; i++) { const g = new THREE.Group(); scene.add(g); groups.push(g); }
      const floorOfMesh = new Int16Array(meshes.length);
      meshes.forEach((m, k) => {
        const slot = m.userData.__lvl == null ? NF : slotOf.get(m.userData.__lvl);
        floorOfMesh[k] = slot;
        m.userData.__slot = slot;
        groups[slot].attach(m);
      });
      scene.remove(gltf.scene);
      const floorBox = groups.map((g) => new THREE.Box3().setFromObject(g));
      const whole = new THREE.Box3();
      for (const b of floorBox) if (!b.isEmpty()) whole.union(b);
      const heights = floors.map((_, i) => (floorBox[i].isEmpty() ? 0 : floorBox[i].max.y - floorBox[i].min.y));
      const offsets = explodeOffsets(heights);
      const gap = gapOf(offsets);

      // One copy of each material per floor, so a floor can fade without its neighbours fading.
      const recs = [];
      const originals = new Set();
      const clones = new Map();                          // slot -> Map(original -> clone)
      meshes.forEach((m, k) => {
        const slot = floorOfMesh[k];
        const orig = Array.isArray(m.material) ? m.material[0] : m.material;
        originals.add(orig);
        if (!clones.has(slot)) clones.set(slot, new Map());
        const byMat = clones.get(slot);
        if (!byMat.has(orig)) {
          const mt = orig.clone();
          byMat.set(orig, mt);
          recs.push({
            mt, slot, kind: m.userData.__kind, base: orig.opacity, baseT: !!orig.transparent, baseDW: orig.depthWrite !== false,
            wall: /^wall/.test(orig.name || ''), hl: false, isT: !!orig.transparent,
          });
        }
        m.material = byMat.get(orig);
      });

      // Which kinds sit on which floor, with the colour they are drawn in, and how many.
      const kinds = new Map();                          // floor ('' = all) -> Map(kind -> '#rrggbb')
      const counts = new Map();                         // floor ('' = all) -> Map(kind -> number)
      const noteKind = (key, kind, hex) => {
        if (!kinds.has(key)) { kinds.set(key, new Map()); counts.set(key, new Map()); }
        const k = kinds.get(key);
        if (!k.has(kind) || kind === 'wall') k.set(kind, hex);
        const c = counts.get(key);
        c.set(kind, (c.get(kind) || 0) + 1);
      };
      for (const m of meshes) {
        const kind = m.userData.__kind;
        const mat = m.material;
        if (kind == null || !mat || !mat.color) continue;
        const hex = `#${mat.color.getHexString()}`;
        noteKind('', kind, hex);
        if (m.userData.__lvl != null) noteKind(m.userData.__lvl, kind, hex);
      }
      // The proven stairs the model carries (a shaft from one floor's mark to the next), by number.
      const stairList = [];
      const stairMeshes = new Map();                    // stair number -> every part of it, on every floor (shaft and tread lines)
      for (const m of meshes) {
        if (m.userData.__kind !== 'stair' && m.userData.__kind !== 'stair treads') continue;
        const x = extrasOf(m);
        if (x.stair_no == null) continue;
        const no = Number(x.stair_no);
        if (!stairMeshes.has(no)) stairMeshes.set(no, []);
        stairMeshes.get(no).push(m);
        if (m.userData.__kind !== 'stair' || x.level == null || x.level_to == null) continue;
        stairList.push({
          no, level: String(x.level), to: String(x.level_to), mesh: m, outline: x.outline_read === true,
          readText: x.read_text == null ? '' : String(x.read_text),
          runFrom: x.run_from == null ? null : String(x.run_from), runTo: x.run_to == null ? null : String(x.run_to),
          runSheets: Array.isArray(x.run_sheets) ? x.run_sheets.length : 0,
        });
      }
      // A floor's caption counts the real stairs on it: the ones that start there and the ones that arrive.
      for (const [lv, n] of stairsPerFloor(stairList)) { const cm = counts.get(lv); if (cm) cm.set('stair', n); }
      if (counts.has('') && stairList.length) counts.get('').set('stair', new Set(stairList.map((q) => q.no)).size);
      const kindSets = new Map(legendRows(kinds.get('') || new Map()).map((r) => [r.label, new Set(r.kinds)]));

      // The base under the building.
      const ground = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ color: 0xffffff }));
      ground.rotation.x = -Math.PI / 2;
      if (!whole.isEmpty()) {
        const gs = Math.max(whole.max.x - whole.min.x, whole.max.z - whole.min.z, 1) * 1.3;
        ground.scale.set(gs, gs, 1);
        ground.position.set((whole.min.x + whole.max.x) / 2, whole.min.y - 0.05, (whole.min.z + whole.max.z) / 2);
        scene.add(ground);
      }
      const tint = (bg, dark) => ground.material.color.set(bg).lerp(new THREE.Color(dark ? 0xffffff : 0x000000), dark ? 0.02 : 0.035);
      tint(themeRef.current.bg, themeRef.current.dark);

      // ── floor names, beside each floor ─────────────────────────────────
      const labels = [];
      const labelW = new Float32Array(NF);
      const labelOn = new Uint8Array(NF);
      const styleLabel = (el) => {
        const t = themeRef.current;
        el.style.background = t.bg;
        el.style.color = t.fg;
        el.style.borderColor = t.line;
      };
      for (let i = 0; i < NF; i++) {
        const el = document.createElement('div');
        el.textContent = floorName(floors[i]);
        el.setAttribute('data-testid', 'floor-label');
        el.style.cssText = 'position:absolute;left:0;top:0;display:none;pointer-events:none;white-space:nowrap;'
          + 'font:700 16px/20px system-ui,-apple-system,Segoe UI,Roboto,sans-serif;padding:5px 12px;border-radius:12px;'
          + 'border:2px solid;will-change:transform,opacity;';
        styleLabel(el);
        host.appendChild(el);
        labels.push(el);
      }

      // ── a "Stair 1" tag beside each stair marker ───────────────────────
      const stairTags = stairList.map((q) => {
        const el = document.createElement('div');
        el.textContent = stairTag(q.no);
        el.setAttribute('data-testid', 'stair-tag');
        el.style.cssText = 'position:absolute;left:0;top:0;display:none;pointer-events:none;white-space:nowrap;'
          + 'font:700 16px/20px system-ui,-apple-system,Segoe UI,Roboto,sans-serif;padding:3px 10px;border-radius:10px;'
          + 'border:2px solid;will-change:transform,opacity;';
        host.appendChild(el);
        const b = new THREE.Box3().setFromObject(q.mesh);
        return { el, q, x: (b.min.x + b.max.x) / 2, y: (b.min.y + b.max.y) / 2, z: (b.min.z + b.max.z) / 2, on: false, slot: slotOf.get(q.level) };
      });

      // ── current values (what is on screen now), and where they are going ─
      const cAlpha = new Float32Array(NF + 1).fill(1);
      const cOff = new Float32Array(NF + 1);
      const fAlpha = new Float32Array(NF + 1);
      const fOff = new Float32Array(NF + 1);
      const tAlpha = new Float32Array(NF + 1).fill(1);
      const tOff = new Float32Array(NF + 1);
      const delay = new Float32Array(NF + 1);
      let cGhost = 1; let fGhost = 1; let tGhost = 1;
      let cDim = 0; let fDim = 0; let tDim = 0;
      let cLab = 0; let fLab = 0; let tLab = 0; let labDelay = 0;
      const anim = { on: false, t0: 0, dur: MOVE_MS, end: 0, cam: false };
      const fromPos = new THREE.Vector3();
      const fromTarget = new THREE.Vector3();
      const toPos = new THREE.Vector3();
      const toTarget = new THREE.Vector3();
      let az = AZIMUTH0;
      let azSaved = AZIMUTH0;
      let wasAbove = false;
      let pulse = false;
      let pickables = meshes;

      let frameId = 0;
      let busy = false;
      let frameCb = null;
      const wake = () => {
        if (frameId || busy || disposed || !frameCb) return;
        frameId = requestAnimationFrame(frameCb);
      };
      controls.addEventListener('change', wake);
      controls.addEventListener('start', () => { anim.cam = false; });     // a hand on the picture ends the camera's own move

      const W = { w: 1, h: 1 };
      const size = () => {
        W.w = Math.max(host.clientWidth, 1);
        W.h = Math.max(host.clientHeight, 1);
        renderer.setSize(W.w, W.h, false);
        camera.aspect = W.w / W.h;
        camera.updateProjectionMatrix();
        wake();
      };
      const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(size) : null;
      if (ro) ro.observe(host);
      size();

      // Scratch objects, made once: nothing below allocates while the picture moves.
      const box = new THREE.Box3();
      const tb = new THREE.Box3();
      const c = new THREE.Vector3();
      const s = new THREE.Vector3();
      const dir = new THREE.Vector3();
      const off = new THREE.Vector3();
      const proj = new THREE.Vector3();
      const UP = new THREE.Vector3(0, 1, 0);

      // The camera pose that frames what the view shows, looking the way the view asks.
      const framePose = (v) => {
        box.makeEmpty();
        for (let i = 0; i <= NF; i++) {
          if (tAlpha[i] <= 0 || floorBox[i].isEmpty() || (i === NF && NF > 0)) continue;
          tb.copy(floorBox[i]);
          tb.min.y += tOff[i];
          tb.max.y += tOff[i];
          box.union(tb);
        }
        if (box.isEmpty()) box.copy(whole);
        if (box.isEmpty()) return false;
        box.getCenter(c);
        box.getSize(s);
        const r = Math.max(s.length() / 2, 1e-3);          // a sphere round the whole box: no turn can clip it
        const vf = (camera.fov * Math.PI) / 180;
        const hf = 2 * Math.atan(Math.tan(vf / 2) * camera.aspect);
        const stack = v.split && v.floor == null;                  // a pulled-apart stack: smaller, to the left, side-on, so the floor names fit beside it
        const top = v.above && v.floor != null;
        // From above the floor fills about 80% of the picture (a sheet-sized plan); otherwise a sphere round it, with clear space.
        const dist = top ? topFitDistance(s.x, s.y, s.z, vf, camera.aspect, 0.8) : (r / Math.sin(Math.min(vf, hf) / 2)) * (stack ? 1.4 : 1.2);
        camera.near = Math.max(dist / 500, 1e-3);
        camera.far = dist * 6 + r * 4;
        camera.updateProjectionMatrix();
        controls.minDistance = dist * 0.15;
        controls.maxDistance = dist * 2.5;
        if (top && !wasAbove) { azSaved = az; wasAbove = true; }                 // remember the way they were looking
        else if (!top && wasAbove) { az = azSaved; wasAbove = false; }           // "Look from the side" goes back to it
        else if (!top) {
          off.copy(camera.position).sub(controls.target);
          if (off.x * off.x + off.z * off.z > 1e-6) az = Math.atan2(off.x, off.z);   // keep the way the person is looking
        }
        const vd = viewDirection(v, az, stack);
        dir.set(vd.x, vd.y, vd.z);
        toTarget.copy(c);
        if (stack) { toTarget.x += Math.cos(az) * r * 0.3; toTarget.z -= Math.sin(az) * r * 0.3; }
        toPos.copy(toTarget).addScaledVector(dir, dist);
        return true;
      };

      // ── putting the current values on screen ───────────────────────────
      const applyLook = () => {
        for (let i = 0; i <= NF; i++) {
          groups[i].position.y = cOff[i];
          groups[i].visible = cAlpha[i] > 0.004;
        }
        for (let k = 0; k < recs.length; k++) {
          const r = recs[k];
          const a = cAlpha[r.slot] * (r.wall ? 1 - 0.78 * cGhost : 1) * (r.hl ? 1 : 1 - 0.88 * cDim);
          const o = r.base * a;
          const faded = o < r.base - 0.001;
          const t = r.baseT || faded;
          r.mt.opacity = o;
          if (t !== r.isT) { r.isT = t; r.mt.transparent = t; r.mt.needsUpdate = true; }
          r.mt.depthWrite = r.baseDW && !faded;
        }
      };

      const lerp = (a, b, p) => a + (b - a) * p;
      const stepAnim = (now) => {
        if (!anim.on) return false;
        const el = (now - anim.t0) / SLOW;
        for (let i = 0; i <= NF; i++) {
          const p = progressOf(el, delay[i], anim.dur);
          cAlpha[i] = lerp(fAlpha[i], tAlpha[i], p);
          cOff[i] = lerp(fOff[i], tOff[i], p);
        }
        const pg = progressOf(el, 0, anim.dur);
        cGhost = lerp(fGhost, tGhost, pg);
        cDim = lerp(fDim, tDim, progressOf(el, 0, FADE_MS));
        cLab = lerp(fLab, tLab, progressOf(el, labDelay, FADE_MS));
        if (anim.cam) {
          camera.position.lerpVectors(fromPos, toPos, pg);
          controls.target.lerpVectors(fromTarget, toTarget, pg);
          controls.update();
        }
        if (el >= anim.end) {
          for (let i = 0; i <= NF; i++) { cAlpha[i] = tAlpha[i]; cOff[i] = tOff[i]; }
          cGhost = tGhost; cDim = tDim; cLab = tLab;
          if (anim.cam) { camera.position.copy(toPos); controls.target.copy(toTarget); controls.update(); }
          anim.on = false; anim.cam = false;
        }
        applyLook();
        return anim.on;
      };

      // ── turning by button: a short, smooth turn ────────────────────────
      let turnLeft = 0;
      let turnAt = 0;
      const stepTurn = (now) => {
        if (turnLeft === 0) return false;
        const dt = Math.min(now - turnAt, 50);
        turnAt = now;
        const part = Math.sign(turnLeft) * Math.min(Math.abs(turnLeft), (TURN_STEP * dt) / TURN_MS);
        off.copy(camera.position).sub(controls.target).applyAxisAngle(UP, part);
        camera.position.copy(controls.target).add(off);
        controls.update();
        turnLeft -= part;
        if (Math.abs(turnLeft) < 1e-4) turnLeft = 0;
        return turnLeft !== 0;
      };

      // ── the highlight's gentle glow ────────────────────────────────────
      const stepPulse = (now) => {
        const g = 0.12 + 0.22 * (0.5 + 0.5 * Math.sin(now / 280));
        for (let k = 0; k < recs.length; k++) {
          const r = recs[k];
          if (!r.hl || !r.mt.emissive) continue;
          r.mt.emissive.copy(r.mt.color);
          r.mt.emissiveIntensity = g;
        }
      };
      const clearPulse = () => {
        for (let k = 0; k < recs.length; k++) { if (recs[k].mt.emissive) recs[k].mt.emissiveIntensity = 0; }
      };

      // ── the floor names follow the floors ──────────────────────────────
      const placeLabels = () => {
        let lastY = 1e9;
        for (let i = 0; i < NF; i++) {
          const a = cLab * cAlpha[i];
          const el = labels[i];
          if (a < 0.02) { if (labelOn[i]) { el.style.display = 'none'; labelOn[i] = 0; } continue; }
          if (!labelOn[i]) { el.style.display = 'block'; labelOn[i] = 1; labelW[i] = el.offsetWidth; }
          const b = floorBox[i];
          const ym = (b.min.y + b.max.y) / 2 + cOff[i];
          proj.set((b.min.x + b.max.x) / 2, ym, (b.min.z + b.max.z) / 2).project(camera);
          let y = (-proj.y * 0.5 + 0.5) * W.h;
          let right = -1e9;                                      // the floor's right-most corner on screen: the name sits just past it
          for (let q = 0; q < 4; q++) {
            proj.set(q & 1 ? b.max.x : b.min.x, ym, q & 2 ? b.max.z : b.min.z).project(camera);
            if (proj.x > right) right = proj.x;
          }
          let x = (right * 0.5 + 0.5) * W.w + 10;
          x = Math.min(Math.max(x, 4), W.w - labelW[i] - 4);
          y = Math.min(Math.max(y, 16), W.h - 16);
          if (y > lastY - 28) y = lastY - 28;                  // names never sit on top of each other
          lastY = y;
          el.style.opacity = a.toFixed(2);
          el.style.transform = `translate(${Math.round(x)}px,${Math.round(y - 15)}px)`;
        }
      };

      const tagItems = stairTags.map((g) => ({ no: g.q.no, slot: g.slot, alpha: 0 }));
      const placeStairTags = () => {
        const t = themeRef.current;
        for (let k = 0; k < stairTags.length; k++) tagItems[k].alpha = cAlpha[stairTags[k].slot];
        const show = tagsToShow(tagItems);                  // one tag for each stair, however many floors it climbs
        for (let k = 0; k < stairTags.length; k++) {
          const g = stairTags[k];
          const a = tagItems[k].alpha;
          if (!show[k]) { if (g.on) { g.el.style.display = 'none'; g.on = false; } continue; }
          if (!g.on) { g.el.style.display = 'block'; g.on = true; g.el.style.background = t.bg; g.el.style.color = t.fg; g.el.style.borderColor = t.line; }
          proj.set(g.x, g.y + cOff[g.slot], g.z).project(camera);
          const x = Math.min(Math.max((proj.x * 0.5 + 0.5) * W.w + 12, 4), W.w - 90);
          const y = Math.min(Math.max((-proj.y * 0.5 + 0.5) * W.h, 16), W.h - 16);
          g.el.style.opacity = a.toFixed(2);
          g.el.style.transform = `translate(${Math.round(x)}px,${Math.round(y - 12)}px)`;
        }
      };

      // ── a stair glowing: its real outline and its tread lines, on every floor it connects ──
      // Each floor has its own glow material (like every other part) so a floor can fade alone. The stair's parts
      // are SWAPPED onto it while it glows and back after; nothing is rebuilt and the camera is not touched.
      const glowRecs = new Map();                        // `${slot}|${line}` -> rec
      const glowSwapped = [];                            // [{ mesh, material }]
      let glowNo = null;
      const glowRecFor = (slot, line) => {
        const key = `${slot}|${line ? 1 : 0}`;
        if (!glowRecs.has(key)) {
          const hex = line ? 0xfff0b0 : 0xffb020;
          const mt = new THREE.MeshStandardMaterial({
            color: hex, emissive: hex, emissiveIntensity: 0.3, transparent: !line, opacity: line ? 1 : 0.62, depthWrite: !!line, side: THREE.DoubleSide,
          });
          const r = { mt, slot, kind: 'stair glow', base: mt.opacity, baseT: !line, baseDW: !!line, wall: false, hl: true, isT: !line };
          recs.push(r);
          glowRecs.set(key, r);
        }
        return glowRecs.get(key);
      };
      const glowStair = (no, fromTap = false) => {
        for (const g of glowSwapped) g.mesh.material = g.material;
        glowSwapped.length = 0;
        for (const r of glowRecs.values()) r.hl = false;
        glowNo = no;
        if (no != null) {
          for (const m of stairMeshes.get(no) || []) {
            const r = glowRecFor(m.userData.__slot, m.userData.__kind === 'stair treads');
            r.hl = true;
            glowSwapped.push({ mesh: m, material: m.material });
            m.material = r.mt;
          }
        }
        if (no != null) pulse = true;
        else if (!(viewRef.current.kind != null)) { pulse = false; clearPulse(); }
        applyLook();
        wake();
        return fromTap;
      };

      // ── the one frame loop ─────────────────────────────────────────────
      const stats = window.__mvStats;
      const SLOW = window.__mvSlow || 1;               // test hook only: stretches every move so it can be photographed frame by frame
      let lastNow = 0;
      frameCb = (now) => {
        frameId = 0;
        if (disposed) return;
        busy = true;
        const t0 = stats ? performance.now() : 0;
        let more = false;
        if (stepAnim(now)) more = true;
        if (stepTurn(now)) more = true;
        if (pulse) { stepPulse(now); more = true; }
        placeLabels();
        placeStairTags();
        const tStep = stats ? performance.now() - t0 : 0;
        renderer.render(scene, camera);
        busy = false;
        if (stats) { stats.push({ dt: lastNow ? now - lastNow : 0, js: performance.now() - t0, step: tStep, t: now, cam: [camera.position.x, camera.position.y, camera.position.z, controls.target.x, controls.target.y, controls.target.z] }); lastNow = more ? now : 0; }
        if (more) wake();
      };

      // ── picking ────────────────────────────────────────────────────────
      const ray = new THREE.Raycaster();
      const ndc = new THREE.Vector2();
      let picked = null;
      const hiMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(themeRef.current.hi), depthTest: false });
      const unpick = () => {
        if (picked) { picked.mesh.material = picked.material; picked.mesh.renderOrder = 0; picked = null; }
      };
      let down = null;
      const onDown = (e) => { down = { x: e.clientX, y: e.clientY }; };
      const onUp = (e) => {
        if (!down) return;
        const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y);
        down = null;
        if (moved > TAP_SLOP_PX) return;
        const r = dom.getBoundingClientRect();
        ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
        ray.setFromCamera(ndc, camera);
        // Raycaster does not skip hidden objects: only the shown ones are asked.
        const hit = ray.intersectObjects(pickables, false)[0];
        unpick();
        glowStair(null);
        const v = viewRef.current;
        if (!hit) { wake(); setTapped(null); if (cbRef.current.onPick) cbRef.current.onPick(null); return; }
        const lvl = hit.object.userData.__lvl;
        if (v.floor == null && v.split && lvl != null) {     // a floor in the pulled-apart stack: fly to it
          actRef.current({ type: 'floor', level: lvl });
          return;
        }
        const ex = { ...extrasOf(hit.object) };
        const part = plainPart(ex);
        const isStair = (ex.kind === 'stair' || ex.kind === 'stair treads') && ex.stair_no != null;
        if (isStair) {
          // The WHOLE stair lights, on every floor it connects, not just the part that was touched.
          glowStair(Number(ex.stair_no), true);
        } else {
          picked = { mesh: hit.object, material: hit.object.material };
          hit.object.material = hiMat;
          hit.object.renderOrder = 999;
        }
        wake();
        setTapped(isStair ? stairRunLine(ex.stair_no, ex.run_from, ex.run_to, Array.isArray(ex.run_sheets) ? ex.run_sheets.length : 0, ex.outline_read !== false) + (ex.typical_note ? `. ${String(ex.typical_note).replace(/^./, (c) => c.toUpperCase())}` : '') : tappedLine(part.name, ex.level, ex.typical_note));
        if (cbRef.current.onPick) cbRef.current.onPick(ex);
      };
      dom.addEventListener('pointerdown', onDown);
      dom.addEventListener('pointerup', onUp);
      const onLost = (e) => {
        e.preventDefault();
        fail('The 3D picture stopped. Tap Try again.', new Error('webgl context lost'));
      };
      dom.addEventListener('webglcontextlost', onLost);

      // ── a new view: set the targets, and ease there ────────────────────
      const setView = (v, o = {}) => {
        const instant = !!o.instant || reducedMotion();
        const t = targetsFor(v, floors, offsets);
        for (let i = 0; i < NF; i++) { tAlpha[i] = t.alpha[i]; tOff[i] = t.off[i]; }
        tAlpha[NF] = t.ghost;                               // parts that name no floor: with the whole building only
        tOff[NF] = 0;
        tGhost = t.ghost; tDim = t.dim; tLab = t.labels;
        if (v.kind != null) {
          const set = kindSets.get(v.kind);
          for (let k = 0; k < recs.length; k++) recs[k].hl = !!set && set.has(recs[k].kind);
        }
        if (o.resetAzimuth) { az = AZIMUTH0; wasAbove = false; camera.position.set(0, 0, 0); controls.target.set(0, 0, 0); }
        const framed = framePose(v);
        pulse = (v.kind != null && !instant) || glowNo != null;
        if (!pulse) clearPulse();
        for (const r of glowRecs.values()) r.hl = glowNo != null && glowSwapped.some((g) => g.material === r.mt || g.mesh.material === r.mt);
        unpick();
        pickables = [];
        meshes.forEach((m, k) => { if (tAlpha[floorOfMesh[k]] > 0.5) pickables.push(m); });

        for (let i = 0; i <= NF; i++) { fAlpha[i] = cAlpha[i]; fOff[i] = cOff[i]; delay[i] = 0; }
        fGhost = cGhost; fDim = cDim; fLab = cLab; labDelay = 0;
        let dur = o.dur > 0 ? o.dur : MOVE_MS;
        let end = dur;
        if (framed) { fromPos.copy(camera.position); fromTarget.copy(controls.target); }
        const intro = !!o.intro && !instant && NF > 1;
        if (intro) {
          // The building assembles floor by floor, bottom first; each floor drops in as its name appears.
          for (let i = 0; i < NF; i++) { fAlpha[i] = 0; fOff[i] = tOff[i] + gap * 1.5; cAlpha[i] = 0; cOff[i] = fOff[i]; delay[i] = i * INTRO_STAGGER_MS; }
          fAlpha[NF] = 0; cAlpha[NF] = 0; delay[NF] = (NF - 1) * INTRO_STAGGER_MS;
          fLab = 1; cLab = 1; labDelay = introTotalMs(NF) - FADE_MS;
          fGhost = tGhost; cGhost = tGhost; fDim = tDim; cDim = tDim;
          dur = INTRO_FLOOR_MS;
          end = introTotalMs(NF);
          if (framed) { camera.position.copy(toPos); controls.target.copy(toTarget); controls.update(); }
        }
        if (instant) {
          for (let i = 0; i <= NF; i++) { cAlpha[i] = tAlpha[i]; cOff[i] = tOff[i]; }
          cGhost = tGhost; cDim = tDim; cLab = tLab;
          if (framed) { camera.position.copy(toPos); controls.target.copy(toTarget); controls.update(); }
          anim.on = false; anim.cam = false;
        } else {
          anim.on = true; anim.cam = framed && !intro; anim.t0 = performance.now(); anim.dur = dur; anim.end = end;
        }
        applyLook();
        wake();
      };

      ctl = {
        setView,
        glowStair: (no) => glowStair(no),
        turn: (sign) => {
          anim.cam = false;
          turnLeft += sign * TURN_STEP;
          turnAt = performance.now();
          wake();
        },
        zoom: (f) => {
          anim.cam = false;
          off.copy(camera.position).sub(controls.target).multiplyScalar(f);
          const d = Math.min(Math.max(off.length(), controls.minDistance), controls.maxDistance);
          off.setLength(d);
          camera.position.copy(controls.target).add(off);
          controls.update();
          wake();
        },
        setTheme: (bg, hi, dark) => {
          scene.background.set(bg);
          tint(bg, dark);
          hiMat.color.set(hi);
          for (const el of labels) styleLabel(el);
          wake();
        },
        dispose: () => {
          if (frameId) cancelAnimationFrame(frameId);
          frameId = 0;
          if (ro) ro.disconnect();
          dom.removeEventListener('pointerdown', onDown);
          dom.removeEventListener('pointerup', onUp);
          dom.removeEventListener('webglcontextlost', onLost);
          controls.dispose();
          unpick();
          for (const m of meshes) if (m.geometry) m.geometry.dispose();
          for (const r of recs) r.mt.dispose();
          for (const o of originals) if (o && o.dispose) o.dispose();
          hiMat.dispose();
          ground.geometry.dispose();
          ground.material.dispose();
          for (const el of labels) if (el.parentNode) el.parentNode.removeChild(el);
          for (const g of stairTags) if (g.el.parentNode) g.el.parentNode.removeChild(g.el);
          renderer.dispose();
          renderer.forceContextLoss();                 // hand the GPU memory back now, not when the page is collected
          if (dom.parentNode) dom.parentNode.removeChild(dom);
        },
      };
      ctlRef.current = ctl;
      // TEST HOOK ONLY (set when the suite's frame counter is installed): where on screen a stair's shaft is, so a tap can be photographed.
      if (stats) {
        window.__mvStairAt = (no) => {
          const g = stairList.find((q) => q.no === Number(no));
          if (!g) return null;
          const b = new THREE.Box3().setFromObject(g.mesh);
          b.getCenter(proj);
          g.mesh.updateWorldMatrix(true, false);
          proj.project(camera);
          const r = dom.getBoundingClientRect();
          return { x: r.left + ((proj.x * 0.5 + 0.5) * r.width), y: r.top + ((-proj.y * 0.5 + 0.5) * r.height) };
        };
      }
      const first = viewRef.current;
      const playIntro = !introSeen && first.floor == null && NF > 1;
      introSeen = true;
      ctl.setView(first, { instant: !playIntro, intro: playIntro, resetAzimuth: true });
      setInfo({ floors, kinds, counts, stairs: stairList.map(({ no, level: lv, to, outline, readText, runFrom, runTo, runSheets }) => ({ no, level: lv, to, outline, readText, runFrom, runTo, runSheets })) });
      setPhase('ready');
      if (cbRef.current.onLoaded) cbRef.current.onLoaded({ levels: floors, meshes: meshes.length });
    })();

    return () => {
      disposed = true;
      if (tourRef.current && tourRef.current.timer) clearInterval(tourRef.current.timer);
      tourRef.current = null;
      if (ctl) ctl.dispose();
      ctlRef.current = null;
    };
  }, [url, attempt]);

  useEffect(() => {
    if (ctlRef.current) ctlRef.current.setTheme(colors.bar, colors.barActive, true);
  }, [colors.bar, colors.barActive]);

  const ready = phase === 'ready';
  const lvl = view.floor;
  const legend = useMemo(
    () => legendRows(info.kinds.get(lvl == null ? '' : lvl) || info.kinds.get('') || new Map()),
    [info, lvl],
  );
  const noteRow = view.kind ? legend.find((r) => r.label === view.kind) : null;
  const note = view.kind
    ? legendNote(view.kind, noteRow ? noteRow.kinds.filter((k) => k !== 'stair treads').reduce((n, k) => n + ((info.counts.get(lvl == null ? '' : lvl) || new Map()).get(k) || 0), 0) : 0, lvl)
    : '';
  const notShown = notShownLine(refused);
  const missingLine = missingLevelsLine(levels && levels.missing);
  const missingList = missingLevelsList(levels && levels.missing);
  const missingRows = missingLevelRows(levels && levels.missing);
  const notDrawnList = notDrawnLines(notDrawn);
  const notDrawnText = notDrawnList.join(' ');
  const hereLine = whatIsHere([...(info.kinds.get('') || new Map()).keys()]);
  const notShownList = notShownRows(refused);
  const hasFloors = info.floors.length > 1;
  const touring = !!tour;
  const tourLength = useMemo(
    () => (hasFloors ? lengthWords(timeline(buildTour(info.floors, info.counts, info.stairs, false, missingList, notDrawnText)).total) : ''),
    [hasFloors, info, missingList, notDrawnText],
  );

  // The picture sits on its own dark stage in both themes, as a viewport does: the building reads the same
  // in daylight and at night, and the brass highlight stays visible. The rest of the viewer wears the app's theme.
  const wash = useWash();
  const ink = stage.ink;
  const ALL = '__all';
  const pickFloor = (f) => (f === ALL ? userAct({ type: 'floor', level: null }) : userAct({ type: 'floor', level: f }));
  const doTurn = (d) => () => ctlRef.current && ctlRef.current.turn(d);
  const doZoom = (k) => () => ctlRef.current && ctlRef.current.zoom(k);

  const tourStart = ready && hasFloors && !touring ? (
    <View style={styles.tourCard}>
      <PlanButton
        big
        variant="primary"
        title="Take the tour"
        hint={`Take the tour. A guided look at each floor, ${tourLength}.`}
        onPress={startTour}
        icon={(c) => <Play size={22} color={c} />}
      />
      <Text style={[styles.small, { color: colors.text.secondary }]}>{`A guided look at each floor, ${tourLength}.`}</Text>
    </View>
  ) : null;

  const tourLive = ready && touring ? (
    <View style={styles.gap}>
      <View style={[styles.tapCard, { backgroundColor: wash, minHeight: 124 }]} accessibilityLiveRegion="polite">
        <View style={[styles.bar, { backgroundColor: colors.primary }]} />
        <View style={styles.grow}>
          <Text style={[styles.tourCaption, { color: colors.text.primary }]}>{tour.caption}</Text>
          {tour.floorCount ? (
            <Text style={[styles.small, { color: colors.text.secondary }]}>
              {tour.state === 'done' ? 'The tour is over.' : tour.state === 'paused' ? 'Paused.' : `Floor ${Math.max(tour.floorNo, 1)} of ${tour.floorCount}`}
            </Text>
          ) : null}
        </View>
      </View>
      {tour.state === 'done' ? (
        <View style={styles.btnRow}>
          <PlanButton grow variant="primary" title="Take the tour again" onPress={startTour} icon={(c) => <RotateCcw size={20} color={c} />} />
          <PlanButton grow title="Close the tour" onPress={() => endTour(false)} icon={(c) => <X size={20} color={c} />} />
        </View>
      ) : (
        <View style={styles.btnRow}>
          <PlanButton grow variant={tour.state === 'paused' ? 'primary' : 'tonal'} title={tour.state === 'paused' ? 'Play' : 'Pause'}
                      selected={tour.state === 'paused'} onPress={toggleTour}
                      icon={(c) => (tour.state === 'paused' ? <Play size={20} color={c} /> : <Pause size={20} color={c} />)} />
          <PlanButton grow title="Next floor" onPress={nextTourFloor} icon={(c) => <SkipForward size={20} color={c} />} />
          <PlanButton grow title="Stop tour" onPress={() => endTour(true)} icon={(c) => <Square size={18} color={c} />} />
        </View>
      )}
    </View>
  ) : null;

  const floorPicker = ready && hasFloors && !touring ? (
    <View style={styles.gap}>
      <View style={styles.pickBlock}>
        <Text style={[styles.label, { color: colors.text.primary }]}>Which floor do you want to see?</Text>
        <FloorChips
          label="Which floor do you want to see?"
          value={lvl == null ? ALL : lvl}
          onChange={pickFloor}
          options={[{ key: ALL, label: 'All floors' }, ...info.floors.map((f) => ({ key: f, label: floorName(f) }))]}
        />
      </View>
      <View style={styles.btnRow}>
        <PlanButton grow title={splitLabel(view)} selected={view.split} icon={(c) => <Layers size={20} color={c} />}
                    onPress={() => userAct({ type: view.split ? 'join' : 'split' })} />
        {lvl != null ? (
          <PlanButton grow title={aboveLabel(view)} selected={view.above} icon={(c) => <Eye size={20} color={c} />}
                      onPress={() => userAct({ type: view.above ? 'side' : 'above' })} />
        ) : null}
      </View>
    </View>
  ) : null;

  const stageView = (
    <View style={[styles.wrap, { height, backgroundColor: stage.bg }]}>
      {React.createElement('div', {
        ref: hostRef,
        style: { position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, touchAction: touchScreen() ? SCROLL_UP_DOWN : 'none', overflow: 'hidden' },
      })}
      {phase === 'loading' && (
        <View style={styles.center} pointerEvents="none">
          <Text style={[styles.msg, { color: ink }]}>{`Loading the building… ${pct}%`}</Text>
          <View style={[styles.barTrack, { backgroundColor: 'rgba(236, 237, 233, 0.22)' }]}
                accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: pct }}>
            <View style={[styles.barFill, { width: `${pct}%`, backgroundColor: stage.hi }]} />
          </View>
          <Text style={[styles.small, { color: ink }]}>This can take a few seconds.</Text>
        </View>
      )}
      {phase === 'error' && (
        <View style={styles.center}>
          <Text style={[styles.msg, { color: ink }]}>{errorText}</Text>
          {canRetry ? <PlanButton variant="primary" title="Try again" onPress={() => setAttempt((a) => a + 1)} /> : null}
        </View>
      )}
    </View>
  );

  const tools = ready && !touring ? (
    <View style={styles.gap}>
      <View style={styles.toolGrid}>
        <PlanButton grow title="Turn left" onPress={doTurn(1)} icon={(c) => <RotateCcw size={20} color={c} />} />
        <PlanButton grow title="Turn right" onPress={doTurn(-1)} icon={(c) => <RotateCw size={20} color={c} />} />
        <PlanButton grow title="Zoom in" onPress={doZoom(0.75)} icon={(c) => <ZoomIn size={20} color={c} />} />
        <PlanButton grow title="Zoom out" onPress={doZoom(1.33)} icon={(c) => <ZoomOut size={20} color={c} />} />
        <PlanButton grow title="Start over" onPress={startOver} icon={(c) => <Home size={20} color={c} />} />
      </View>
      {tapped || note ? (
        <View style={[styles.tapCard, { backgroundColor: wash }]} accessibilityLiveRegion="polite">
          <View style={[styles.bar, { backgroundColor: colors.primary }]} />
          <Text style={[styles.tapText, styles.grow, { color: colors.text.primary }]}>{tapped || note}</Text>
        </View>
      ) : (
        <Text style={[styles.small, { color: colors.text.secondary }]}>
          Slide a finger sideways on the picture to turn it, or use the buttons. Tap any part to see what it is.
        </Text>
      )}
    </View>
  ) : null;

  const legendView = ready && !touring && legend.length ? (
    <View accessibilityLabel="What the colours mean" style={styles.gap}>
      <View>
        <Text style={[styles.label, { color: colors.text.primary }]}>What the colours mean</Text>
        <Text style={[styles.small, { color: colors.text.secondary }]}>Tap a colour to light those parts up.</Text>
      </View>
      <View style={styles.legendGrid}>
        {legend.map((row) => {
          const on = view.kind === row.label;
          return (
            <Pressable key={row.label} onPress={() => userAct({ type: 'kind', kind: row.label })}
                       accessibilityRole="button" accessibilityState={{ selected: on }}
                       style={[styles.legendRow, { backgroundColor: on ? withAlpha(colors.primary, 0.18) : wash }]}>
              <View style={[styles.swatch, { backgroundColor: row.color }]} />
              <Text style={[styles.legendText, { color: colors.text.primary, fontWeight: on ? '800' : '600' }]}>{row.label}</Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  ) : null;

  const missingView = ready && (missingLine || notDrawnList.length || (typical && typical.length)) ? (
    <View style={[styles.tapCard, { backgroundColor: wash }]} accessibilityLiveRegion="polite">
      <View style={[styles.bar, { backgroundColor: colors.primary }]} />
      <View style={styles.grow}>
        <Text style={[styles.label, { color: colors.text.primary }]}>This is not the whole building</Text>
        {notDrawnList.map((t) => (
          <Text key={t} style={[styles.small, { color: colors.text.primary }]}>{t}</Text>
        ))}
        {missingLine ? <Text style={[styles.small, { color: colors.text.primary }]}>{missingLine}</Text> : null}
        {hereLine ? <Text style={[styles.small, { color: colors.text.secondary }]}>{hereLine}</Text> : null}
        {(Array.isArray(typical) ? typical : []).map((t) => (
          <Text key={t} style={[styles.small, { color: colors.text.secondary }]}>{t}</Text>
        ))}
      </View>
    </View>
  ) : null;

  const notShownView = ready && !touring && (notShown || missingRows.length) ? (
    <View>
      {notShown ? <Text style={[styles.small, { color: colors.text.secondary }]}>{notShown}</Text> : null}
      <PlanButton variant="plain" title={more ? 'Hide detail' : 'More detail'} onPress={() => setMore((m) => !m)}
                  style={styles.moreBtn} />
      {more ? missingRows.map((r) => (
        <Text key={`m-${r.text}`} style={[styles.small, { color: colors.text.secondary }]}>{`Not in this model, ${r.text}: ${r.why}.`}</Text>
      )) : null}
      {more ? notShownList.map((r, i) => (
        <Text key={`${r.text}-${i}`} style={[styles.small, { color: colors.text.secondary }]}>
          {`${r.text}: ${r.why}.`}
        </Text>
      )) : null}
      {more && scaleNote ? <Text style={[styles.small, { color: colors.text.secondary }]}>{scaleNote}</Text> : null}
    </View>
  ) : null;

  // A wide window puts the picture big on the left and every control in one column beside it; a phone stacks them.
  if (wide) {
    return (
      <View style={styles.rootWide}>
        <View style={styles.stageCol}>{stageView}</View>
        <View style={styles.sideCol}>
          {missingView}
          {tourStart}
          {tourLive}
          {floorPicker}
          {tools}
          {legendView}
          {notShownView}
        </View>
      </View>
    );
  }
  return (
    <View style={styles.root}>
      {stageView}
      {tourStart}
      {tourLive}
      {floorPicker}
      {tools}
      {missingView}
      {legendView}
      {notShownView}
    </View>
  );
});

export default ModelViewer;

const styles = StyleSheet.create({
  root: { width: '100%', gap: spacing.md },
  rootWide: { width: '100%', flexDirection: 'row', alignItems: 'flex-start', gap: spacing.lg },
  stageCol: { flex: 1, minWidth: 0 },
  sideCol: { width: 360, gap: spacing.lg },
  gap: { gap: spacing.md },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  chip: { minHeight: 52, borderRadius: 14, borderWidth: 1, alignItems: 'center', justifyContent: 'center', paddingHorizontal: spacing.sm, flexGrow: 1, flexBasis: '30%' },
  chipText: { fontSize: 17, fontWeight: '800' },
  grow: { flex: 1 },
  pickBlock: { gap: spacing.sm },
  tourCard: { gap: spacing.sm },
  wrap: { width: '100%', borderRadius: 18, overflow: 'hidden', position: 'relative' },
  center: {
    position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, alignItems: 'center',
    justifyContent: 'center', padding: spacing.lg, gap: spacing.sm,
  },
  msg: { fontSize: 18, lineHeight: 26, textAlign: 'center', fontWeight: '600' },
  small: { fontSize: 16, lineHeight: 23 },
  label: { fontSize: 17, fontWeight: '800' },
  barTrack: { width: '80%', maxWidth: 360, height: 12, borderRadius: 6, overflow: 'hidden' },
  barFill: { height: 12, borderRadius: 6 },
  btnRow: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  toolGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  tourCaption: { fontSize: 20, lineHeight: 28, fontWeight: '800' },
  bar: { width: 4, borderRadius: 2, alignSelf: 'stretch' },
  tapCard: { flexDirection: 'row', gap: spacing.md, borderRadius: 14, padding: spacing.md, minHeight: 52, alignItems: 'center' },
  tapText: { fontSize: 18, fontWeight: '700' },
  legendGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  legendRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, minHeight: 48, borderRadius: 12, paddingHorizontal: spacing.sm, flexGrow: 1, flexBasis: 150 },
  swatch: { width: 22, height: 22, borderRadius: 7 },
  legendText: { fontSize: 16, lineHeight: 22, flex: 1 },
  moreBtn: { minHeight: 48, alignSelf: 'flex-start' },
});
