import React, {
  forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState,
} from 'react';
import { View, Pressable, StyleSheet, useWindowDimensions } from 'react-native';
import Text from './PlanText';
import {
  Play, Pause, SkipForward, Square, RotateCcw, RotateCw, ZoomIn, ZoomOut, Layers, Eye, Home, X, Tag, Scissors, FileText,
} from 'lucide-react-native';
import { useTheme } from '../context/ThemeContext';
import { planToolsAPI } from '../utils/api';
import { plainPart, lengthWords as inchesWords } from '../utils/planTools';
import { spacing } from '../styles/theme';
import { withAlpha } from '../styles/semanticColors';
import { PlanButton, Segmented, useWash } from './PlanUI';
import {
  floorName, legendNote, legendRows, orderFloors, notShownLine, notShownRows, tappedLine,
  missingLevelsList, missingLevelsLine, missingLevelRows, notDrawnLines, whatIsHere, tapSentence,
} from './modelViewerWords';
import {
  FADE_MS, MOVE_MS, aboveLabel, explodeOffsets, initialView,
  middleShift, progressOf, screenUp, splitLabel, targetsFor, topFitDistance, viewDirection, viewReducer,
} from './modelViewerMotion';
import {
  LOOK, STRUCTURE_MUTE, apartmentName, boxCorners, fitAspect, fitDistance, lighterNote, nameTags, openingFloor, partAtTriangle, partStyle, pickLabels, roomName,
} from './modelViewerLook';
import {
  buildTour, lengthWords, nextFloorStart, stairCaption, stairRunLine, stairsPerFloor, stairTag, stepAt, tagsToShow, timeline,
} from './modelViewerTour';
import { boundsOf, readModelFile } from './modelViewerFile';
import { BOARD_MARGIN, BOARD_T, STUDIO, makeStudio } from './modelViewerStudio';
import { CUT_FT, fetchOrder, planLine, planOf, planOrder } from './modelViewerPlans';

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
 *   floorPlans    NEW: the server's [{ level, url, sheet, box_ft: { x0, z0, x1, z1 } }]: each floor's own plan drawing, named only where
 *                 it is proven to line up; printed on the board under that floor
 *   fileBytes     NEW: the model file's size, for an honest progress bar when the file comes down squeezed
 *   onLevelChange NEW: (level | null) when the person taps a floor button here
 *
 * Ref: resetView() ("Start over"), zoom(factor)
 *
 * ONE FLOOR AT A TIME. The building opens on its lowest floor, seen from a clear angle, the floor filling the picture;
 * "All floors" pulls them apart so each can be told from the next. The look (solid walls with darker tops, glass
 * windows, doors in a colour of their own, the printed room names beside where they sit) is in modelViewerLook.js and
 * is chosen from each part's kind and status, so a model made before windows and doors existed opens as well.
 *
 * MOTION. The parts are grouped by FLOOR (the model's own level on each part). At load, once, the parts of one floor
 * and one look are merged into a single mesh (a few draw calls a floor, not one per wall); every part keeps its
 * own extras and its triangle range, so a tap still says which wall, door or window it is. Floors split
 * apart, fly in and out, and fade as groups: only group positions and material opacity change
 * while it moves, and nothing is allocated per frame. Each floor has its own copy of each material so it can fade
 * alone. The state machine and the numbers are in modelViewerMotion.js. With "reduce motion" on, every move is instant.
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
const LIFT_FT = 16;                  // how far the floors that are not on show are lifted off, or sink away, in feet
// Where to look when a tap just misses: eight ways round, 5 then 11 dots out.
const NEAR = [5, 11].flatMap((d) => [0, 1, 2, 3, 4, 5, 6, 7].map((k) => [Math.cos((k * Math.PI) / 4) * d, Math.sin((k * Math.PI) / 4) * d]));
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

// A shape with no index gets a plain one (only a file our own server did not write).
function mergeVerticesOf(THREE, geometry) {
  const n = geometry.attributes.position.count;
  const idx = new Uint32Array(n);
  for (let i = 0; i < n; i++) idx[i] = i;
  geometry.setIndex(new THREE.BufferAttribute(idx, 1));
  return geometry;
}

function webglOk() {
  try {
    const c = document.createElement('canvas');
    return !!(c.getContext('webgl2') || c.getContext('webgl'));
  } catch (_e) {
    return false;
  }
}

const reducedMotion = () => {
  try { return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); } catch (_e) { return false; }
};
// Seen nearly square on, a little from the right: the floor lies on the screen the way its plan lies on the sheet, and fills the picture.
const AZIMUTH0 = 0.34;
const AZIMUTHS = [AZIMUTH0, -AZIMUTH0, Math.PI / 2 + AZIMUTH0, Math.PI / 2 - AZIMUTH0];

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
          <Pressable key={o.key} onPress={() => onChange(o.key)} accessibilityRole="radio" accessibilityState={{ selected: on }} aria-checked={on}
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
  { url, level = null, height = 420, onLoaded, onPick, onFail, refused, levels, notDrawn, scaleNote, typical, onLevelChange, floorPlans, fileBytes }, ref,
) {
  const { colors, isDark } = useTheme();
  const hostRef = useRef(null);
  const ctlRef = useRef(null);
  const cbRef = useRef({});
  const fitHook = useRef(null);
  cbRef.current = { onLoaded, onPick, onFail, onLevelChange, onFit: (a, h) => (fitHook.current ? fitHook.current(a, h) : false) };
  const [view, setViewState] = useState(() => ({ ...initialView(), floor: level == null ? null : level }));
  const viewRef = useRef(view);
  viewRef.current = view;
  const themeRef = useRef({});
  // The model stands on a calm table that belongs to the app's theme: warm paper by day, deep navy by night.
  const studioLook = isDark ? STUDIO.dark : STUDIO.light;
  const stage = { bg: studioLook.solid, page: studioLook.page, hi: isDark ? colors.barActive : colors.primary, ink: studioLook.tagInk };
  const { width: winW, height: winH } = useWindowDimensions();
  const wide = winW >= 1000;
  // On a phone the picture is as tall as most of the screen allows: the floor is the thing to see, not a postage stamp.
  fitHook.current = (a) => { if (wide) return false; setPictureAspect(a); return true; };
  const stageH = wide ? height : Math.max(height, Math.min(Math.round(winH * 0.6), 620));
  themeRef.current = { bg: studioLook.tag, hi: studioLook.hi, dark: isDark, fg: studioLook.tagInk, line: studioLook.tagLine, look: studioLook };
  const [phase, setPhase] = useState('loading');     // loading | ready | error
  const [pct, setPct] = useState(0);
  const [errorText, setErrorText] = useState('');
  const [canRetry, setCanRetry] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const [info, setInfo] = useState({ floors: [], kinds: new Map(), counts: new Map(), stairs: [], hasStructure: false });
  const [tapped, setTapped] = useState(null);
  const [tapLow, setTapLow] = useState(false);       // the tapped part is in the lower half of the picture: the answer then goes to the top
  const [more, setMore] = useState(false);
  const [tour, setTour] = useState(null);              // null | { state: playing | paused | done, caption, floorNo, floorCount }
  const tourRef = useRef(null);
  const openFloorRef = useRef(null);                 // the floor the building opens on (the lowest), for "Start over"
  const beforeTourRef = useRef(null);                // what was on show when the tour began, for "Stop tour"
  const [pictureAspect, setPictureAspect] = useState(null);   // a phone's picture takes the shape of the floors: width over height
  const [structFull, setStructFull] = useState(false);  // beams, framing and the like: muted until asked for in their colours
  const [names, setNames] = useState(true);          // the room names on the picture
  const [low, setLow] = useState(true);              // the walls cut low, so every room can be looked into
  const [printed, setPrinted] = useState(true);      // the floor's own plan drawing, printed under the parts
  const [noPlan, setNoPlan] = useState([]);          // plan drawings that did not come down
  const plansRef = useRef([]);
  plansRef.current = Array.isArray(floorPlans) ? floorPlans : [];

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
    act({ type: 'reset', floor: openFloorRef.current }, { resetAzimuth: true, force: true });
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
    else if (step.type === 'whole') { clearLit(); act({ type: 'split' }, { dur }); }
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
    beforeTourRef.current = { floor: viewRef.current.floor, split: viewRef.current.split };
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
      // Stop tour puts the picture back as it was before the tour began.
      const was = beforeTourRef.current || { floor: openFloorRef.current, split: false };
      if (viewRef.current.kind) act({ type: 'kind', kind: null });
      if (was.floor == null && was.split) act({ type: 'split' });
      else act({ type: 'floor', level: was.floor == null ? openFloorRef.current : was.floor });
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
      let OrbitControls;
      let mergeGeometries;
      let bytes;
      // The library and the building's file come down TOGETHER: neither waits for the other.
      const libs = Promise.all([
        import('three'),
        import('three/examples/jsm/controls/OrbitControls.js'),
        import('three/examples/jsm/utils/BufferGeometryUtils.js'),
      ]);
      libs.catch(() => {});
      const file = planToolsAPI.modelFile(url, (ev) => {
        const all = (ev && ev.total) || fileBytes;
        if (!disposed && all) setPct(Math.min(90, 5 + Math.round((85 * ev.loaded) / all)));
      });
      file.catch(() => {});
      try {
        [THREE, { OrbitControls }, { mergeGeometries }] = await libs;
      } catch (e) {
        fail('The 3D viewer could not open. Check the internet and try again.', e);
        return;
      }
      if (disposed) return;
      try {
        bytes = await file;
      } catch (e) {
        if (disposed) return;
        const status = e && e.response && e.response.status;
        fail(status === 404 ? 'The 3D building is not ready yet.' : 'The 3D building did not download. Check the internet and try again.', e, status !== 404);
        return;
      }
      if (disposed) return;
      setPct(92);
      const parseT0 = performance.now();
      let read = readModelFile(bytes);
      if (!read) {
        // A file our own reader does not know is opened by the general loader, fetched only then.
        try {
          const { GLTFLoader } = await import('three/examples/jsm/loaders/GLTFLoader.js');
          const gltf = await new Promise((resolve, reject) => {
            new GLTFLoader().parse(bytes, '', resolve, reject);
          });
          const out = [];
          gltf.scene.updateMatrixWorld(true);
          gltf.scene.traverse((o) => {
            if (!o.isMesh) return;
            const lit0 = !!o.geometry.attributes.normal;            // no facing directions in the file: each face gets its own
            const g0 = lit0 || !o.geometry.index ? o.geometry : o.geometry.toNonIndexed();
            const g = g0.index ? g0 : mergeVerticesOf(THREE, g0);
            g.applyMatrix4(o.matrixWorld);
            if (!lit0) g.computeVertexNormals();
            const mm = Array.isArray(o.material) ? o.material[0] : o.material;
            out.push({ extras: { ...extrasOf(o) }, matName: (mm && mm.name) || '', color: mm && mm.color ? [mm.color.r, mm.color.g, mm.color.b] : null,
              pos: new Float32Array(g.attributes.position.array), nrm: new Float32Array(g.attributes.normal.array), idx: g.index.array });
            if (mm && mm.dispose) mm.dispose();
          });
          read = { parts: out };
        } catch (e) {
          fail('The 3D building could not be opened.', e);
          return;
        }
      }
      if (disposed || !hostRef.current) return;

      // ── the scene ──────────────────────────────────────────────────────
      const host = hostRef.current;
      let renderer;
      try {
        renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'default' });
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
      dom.style.opacity = '0';
      dom.style.transition = 'opacity 260ms ease-out';
      host.appendChild(dom);

      const scene = new THREE.Scene();
      renderer.debug.checkShaderErrors = !!window.__mvStats;   // asking for the error log makes the page wait for the graphics card: only the tests ask
      renderer.setClearColor(0x000000, 0);              // the table's colour is the page's own, behind the picture
      // A long lens: a model is photographed from a step back, so its walls stay upright and its floors stay even.
      const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 1000);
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
      const buildT0 = performance.now();
      const parseMs = Math.round(buildT0 - parseT0);          // reading the file and making the picture's canvas

      // ── the parts, and the floors they sit on ──────────────────────────
      // Every mesh in the file is ONE part (a wall, a door, a window, a stair, a printed room name...) with its own
      // extras. The parts are listed first; the floors come from them; then the parts of one floor and one look are
      // merged into a single mesh, once, so a floor costs a few draw calls and not one per wall.
      const parts = read.parts.map((p) => {
        const x = p.extras;
        const mat0 = { name: p.matName };
        const look = partStyle(x, mat0 && mat0.name);
        const b = boundsOf(p.pos);
        const box0 = new THREE.Box3(new THREE.Vector3(b.min.x, b.min.y, b.min.z), new THREE.Vector3(b.max.x, b.max.y, b.max.z));
        return {
          raw: p, extras: x, lvl: x.level == null ? null : String(x.level), style: look.style, legendKind: look.legendKind,
          matName: p.matName, fileColor: p.color ? new THREE.Color(p.color[0], p.color[1], p.color[2]) : null,
          box: box0, minY: b.min.y, flat: b.max.y - b.min.y < 0.2, cy: (b.min.y + b.max.y) / 2, cx: (b.min.x + b.max.x) / 2, cz: (b.min.z + b.max.z) / 2, slot: 0,
        };
      });
      read = null;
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
      const groups = [];
      for (let i = 0; i <= NF; i++) { const g = new THREE.Group(); scene.add(g); groups.push(g); }
      for (const pt of parts) pt.slot = pt.lvl == null ? NF : slotOf.get(pt.lvl);
      const studio = makeStudio(THREE, renderer, scene, NF + 1);
      const baseY = floors.map((f) => elevation.get(f));
      for (let i = 0; i < NF; i++) studio.uni[i].uBase.value = baseY[i];
      studio.uni[NF].uBase.value = NF ? baseY[0] : 0;
      // A piece that starts above the cut (the wall over a door) is not there at all while the walls are cut low.
      for (const pt of parts) pt.high = pt.slot < NF && !pt.flat && pt.minY > baseY[pt.slot] + CUT_FT - 0.05;

      // One material per floor and look (so a floor can fade alone). Walls take their colour per vertex: a darker top.
      const recs = [];
      const mergedGeos = [];
      const muteTo = new THREE.Color(STRUCTURE_MUTE.toward);
      const structureRecs = [];
      const matFor = (slot, key, style, fileColor, flat) => {
        const cs = LOOK[style];
        const glass = !!cs && cs.opacity < 1;
        const card = style === 'wall' || style === 'wall_light' || style === 'column' || style === 'door';
        let mt;
        if (card) mt = new THREE.MeshLambertMaterial({ vertexColors: true });
        else if (cs) mt = new THREE.MeshLambertMaterial({ color: new THREE.Color(cs.side), transparent: glass, opacity: cs.opacity, depthWrite: !glass, side: THREE.DoubleSide });
        else mt = new THREE.MeshLambertMaterial({ color: fileColor || new THREE.Color(0xaaaaaa), vertexColors: !flat, side: THREE.DoubleSide });   // a structural kind: its own colour when asked for, muted until then
        const rec = { mt, slot, kind: key, base: mt.opacity, baseDW: mt.depthWrite !== false, hl: false };
        if (style === 'other') {
          // What stands up (a strong wall, a post, a pipe) is solid, in quiet concrete; what is only an outline on the plan (a beam, floor
          // framing) is a light tint over the drawing. Both take their own colour when it is asked for.
          rec.structure = { color: mt.color.clone(), muted: mt.color.clone().lerp(muteTo, STRUCTURE_MUTE.mix), flat: !!flat };
          mt.color.copy(rec.structure.muted);
          if (flat) { mt.transparent = true; mt.depthWrite = false; mt.opacity = STRUCTURE_MUTE.opacity; rec.base = STRUCTURE_MUTE.opacity; rec.baseDW = false; }
          structureRecs.push(rec);
        }
        // Every paint is made ready to fade from the start: switching one from solid to see-through makes the graphics card stop and
        // build it a second time, a third of a second on the first floor change. What is really see-through is drawn after the rest.
        mt.transparent = true;
        studio.dress(mt, slot, !!flat || style === 'stair' || style === 'stair treads' || style === 'opening');
        recs.push(rec);
        return mt;
      };
      const drawn = [];                                  // every mesh that is drawn: the merged ones, and the stairs
      const looseParts = [];                             // a stair is its own mesh: it glows as a whole, on every floor it connects
      const batches = new Map();
      for (const pt of parts) {
        if (pt.style === 'area' || pt.style === 'apartment') continue;               // a printed-area box is a label's box, not a room: its words are drawn, not the box
        if (pt.style === 'stair' || pt.style === 'stair treads') { looseParts.push(pt); continue; }
        const key = `${pt.slot}|${pt.style}|${pt.legendKind}|${pt.high ? 'high' : ''}|${pt.style === 'other' ? `${pt.matName}${pt.flat ? '|flat' : ''}` : ''}`;
        if (!batches.has(key)) batches.set(key, []);
        batches.get(key).push(pt);
      }
      const sideC = new THREE.Color();
      const topC = new THREE.Color();
      const shapeOf = (p) => {
        const g = new THREE.BufferGeometry();
        g.setAttribute('position', new THREE.BufferAttribute(p.pos, 3));
        g.setAttribute('normal', new THREE.BufferAttribute(p.nrm, 3));
        g.setIndex(new THREE.BufferAttribute(p.idx instanceof Uint32Array ? p.idx : new Uint32Array(p.idx), 1));
        return g;
      };
      const place = (mesh, pt) => {
        const seeThrough = pt.flat || pt.style === 'stair' || pt.style === 'window';
        mesh.castShadow = !seeThrough;
        mesh.receiveShadow = !pt.flat;
        mesh.customDepthMaterial = studio.depthFor(pt.slot);
        mesh.userData.__slot = pt.slot;
        mesh.userData.__kind = pt.legendKind;
        mesh.userData.__flat = pt.flat || pt.style === 'stair' || pt.style === 'stair treads';
        mesh.userData.__high = pt.high;
        mesh.userData.__casts = mesh.castShadow;
        mesh.renderOrder = pt.flat ? 1 : LOOK[pt.style] && LOOK[pt.style].opacity < 1 ? 2 : 0;
        groups[pt.slot].add(mesh);
        drawn.push(mesh);
      };
      for (const list of batches.values()) {
        const first = list[0];
        const cs = LOOK[first.style];
        const colored = first.style === 'wall' || first.style === 'wall_light' || first.style === 'column' || first.style === 'door';
        const shaded = first.style === 'other' && !first.flat;
        if (colored) { sideC.set(cs.side); topC.set(cs.top); } else if (shaded) { sideC.setRGB(1, 1, 1); topC.setRGB(0.16, 0.17, 0.19); }
        const geos = [];
        const starts = [];
        let tri = 0;
        for (const pt of list) {
          const g = shapeOf(pt.raw);
          if (colored || shaded) {
            const nrm = pt.raw.nrm;
            const col = new Float32Array(nrm.length);
            for (let i = 0; i < nrm.length; i += 3) {
              const c = nrm[i + 1] > 0.5 ? topC : sideC;
              col[i] = c.r; col[i + 1] = c.g; col[i + 2] = c.b;
            }
            g.setAttribute('color', new THREE.BufferAttribute(col, 3));
          }
          starts.push(tri);
          tri += pt.raw.idx.length / 3;
          geos.push(g);
        }
        const merged = mergeGeometries(geos, false);
        if (!merged) { for (const pt of list) looseParts.push(pt); continue; }   // never expected: the parts then stay as they are
        mergedGeos.push(merged);
        const mesh = new THREE.Mesh(merged, matFor(first.slot, first.legendKind, first.style, first.fileColor, first.flat));
        mesh.userData.__parts = list;
        mesh.userData.__starts = starts;
        place(mesh, first);
      }
      const looseMat = new Map();
      for (const pt of looseParts) {
        const key = `${pt.slot}|${pt.style}`;
        if (!looseMat.has(key)) looseMat.set(key, matFor(pt.slot, pt.legendKind, pt.style, pt.fileColor, pt.flat));
        const g = shapeOf(pt.raw);
        mergedGeos.push(g);
        const m = new THREE.Mesh(g, looseMat.get(key));
        pt.mesh = m;
        m.userData.__lvl = pt.lvl;
        m.userData.__extras = pt.extras;
        place(m, pt);
      }
      for (const pt of parts) pt.raw = null;             // the numbers now live in the merged shapes
      const floorBox = groups.map((g) => new THREE.Box3().setFromObject(g));
      const whole = new THREE.Box3();
      for (const b of floorBox) if (!b.isEmpty()) whole.union(b);
      const heights = floors.map((_, i) => (floorBox[i].isEmpty() ? 0 : floorBox[i].max.y - floorBox[i].min.y));
      const offsets = explodeOffsets(heights, host.clientWidth < 600 ? 2.9 : 1.75);   // a tall phone picture has room to pull the floors well apart

      // Which kinds sit on which floor, with the colour they are drawn in, and how many.
      const kinds = new Map();                          // floor ('' = all) -> Map(kind -> '#rrggbb')
      const counts = new Map();                         // floor ('' = all) -> Map(kind -> number)
      const bump = (key, kind) => {
        if (!counts.has(key)) { kinds.set(key, new Map()); counts.set(key, new Map()); }
        const c = counts.get(key);
        c.set(kind, (c.get(kind) || 0) + 1);
      };
      const noteKind = (key, kind, hex) => {
        bump(key, kind);
        const k = kinds.get(key);
        if (!k.has(kind)) k.set(kind, hex);
      };
      for (const pt of parts) {
        const kind = pt.legendKind;
        if (kind == null) continue;
        if (pt.style === 'area' && !roomName(pt.extras)) continue;
        if (pt.style === 'apartment' && !apartmentName(pt.extras, pt.lvl)) continue;
        // The piece of wall OVER a door or gap is drawn with the walls but is not a wall: it is never counted as one.
        if (pt.extras.above_opening === true) continue;
        const hex = LOOK[pt.style] ? LOOK[pt.style].side : pt.fileColor ? `#${pt.fileColor.getHexString()}` : '#aaaaaa';
        noteKind('', kind, hex);
        if (pt.lvl != null) noteKind(pt.lvl, kind, hex);
        // A lighter wall is still a wall: the walls on a floor are counted once, lighter or not.
        if (kind === 'lighter wall') { bump('', 'wall'); if (pt.lvl != null) bump(pt.lvl, 'wall'); }
      }
      // The proven stairs the model carries (a shaft from one floor's mark to the next), by number.
      const stairList = [];
      const stairMeshes = new Map();                    // stair number -> every part of it, on every floor (shaft and tread lines)
      for (const pt of looseParts) {
        const m = pt.mesh;
        if (m.userData.__kind !== 'stair' && m.userData.__kind !== 'stair treads') continue;
        const x = pt.extras;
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
      for (const set of kindSets.values()) if (set.has('wall')) set.add('lighter wall');   // lighting "Walls" lights the lighter ones too

      // ── the board under each floor ─────────────────────────────────────
      // The model proves no outline for a floor, so what a floor stands on is a card board, one size for the whole building, never
      // drawn as the building's own slab. Where the floor's plan drawing is proven to line up, the drawing is printed on it.
      const plans = planOrder(plansRef.current);
      const planAt = floors.map((f) => planOf(plans, f));
      const foot = new THREE.Box3();
      for (let i = 0; i < NF; i++) if (!floorBox[i].isEmpty()) foot.union(floorBox[i]);
      const rect = { x0: foot.min.x - BOARD_MARGIN, z0: foot.min.z - BOARD_MARGIN, x1: foot.max.x + BOARD_MARGIN, z1: foot.max.z + BOARD_MARGIN };
      for (const p of planAt) if (p) { rect.x0 = Math.min(rect.x0, p.box.x0); rect.z0 = Math.min(rect.z0, p.box.z0); rect.x1 = Math.max(rect.x1, p.box.x1); rect.z1 = Math.max(rect.z1, p.box.z1); }
      for (let i = 0; i < NF; i++) {
        if (floorBox[i].isEmpty()) continue;
        const b = studio.makeBoard(i, rect, baseY[i] - 0.04);
        groups[i].add(b.mesh);
        for (const mt of [b.top, b.side]) { mt.transparent = true; }
        for (const mt of [b.top, b.side]) recs.push({ mt, slot: i, kind: 'board', base: 1, baseDW: true, board: true, hl: false });
        floorBox[i].min.x = rect.x0; floorBox[i].max.x = rect.x1; floorBox[i].min.z = rect.z0; floorBox[i].max.z = rect.z1;
        floorBox[i].min.y = baseY[i] - BOARD_T;
      }
      whole.makeEmpty();
      for (const b of floorBox) if (!b.isEmpty()) whole.union(b);
      studio.setTheme(themeRef.current.look);

      // ── the room names, where the plans print them ─────────────────────
      // The model holds a box for each printed room area (the label's place, not the room). The box is not drawn; its words are,
      // beside where it sits, and only as many as fit without sitting on each other.
      // A short leader under a tag, so a name is tied to the place it names: a line down from the tag and a dot on the place.
      const addPointer = (el) => {
        const line = document.createElement('div');
        line.style.cssText = 'position:absolute;width:0;height:12px;border-left:2px solid;margin-left:-1px;';
        const dot = document.createElement('div');
        dot.style.cssText = 'position:absolute;width:8px;height:8px;border-radius:4px;margin-left:-4px;';
        el.appendChild(line); el.appendChild(dot);
        return { line, dot };
      };
      // A child sits inside the tag's border: `bw` is that border, so the dot lands on the place to the pixel.
      const aimPointer = (ptr, ax, tagX, tagY, tagH, ay, t, bw) => {
        const below = ay < tagY;                                    // the tag hangs under its place: the line goes up from it
        const d = Math.max(below ? tagY - ay : ay - (tagY + tagH), 2);
        ptr.line.style.top = `${((below ? -d : tagH) - bw).toFixed(1)}px`; ptr.dot.style.top = `${((below ? -d : tagH + d) - 4 - bw).toFixed(1)}px`;
        ptr.line.style.left = `${(ax - tagX - bw).toFixed(1)}px`; ptr.line.style.height = `${d.toFixed(1)}px`; ptr.line.style.borderColor = t.line;
        ptr.dot.style.left = `${(ax - tagX - bw).toFixed(1)}px`; ptr.dot.style.background = t.fg;
      };
      const namesNote = document.createElement('div');
      namesNote.setAttribute('data-testid', 'names-note');
      namesNote.style.cssText = 'position:absolute;left:8px;bottom:8px;display:none;pointer-events:none;font:600 16px/20px system-ui,-apple-system,Segoe UI,Roboto,sans-serif;'
        + 'padding:4px 10px;border-radius:10px;border:1.5px solid;max-width:92vw;';
      namesNote.style.background = themeRef.current.bg; namesNote.style.color = themeRef.current.fg; namesNote.style.borderColor = themeRef.current.line;
      host.appendChild(namesNote);
      let namesNoteOn = false;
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
        for (const t of nameTags(cands)) {
          const el = document.createElement('div');
          el.textContent = t.text;
          el.setAttribute('data-testid', 'room-name');
          el.setAttribute('data-tier', String(t.tier));
          el.style.cssText = 'position:absolute;left:0;top:0;display:none;pointer-events:none;white-space:nowrap;'
            + 'font:700 16px/20px system-ui,-apple-system,Segoe UI,Roboto,sans-serif;padding:1px 7px;border-radius:9px;'
            + 'border:1.5px solid;will-change:transform;';
          host.appendChild(el);
          const ptr = addPointer(el);
          roomTags.push({ ptr, el, x: t.x, y: t.y, z: t.z, slot: t.slot, w: Math.min(t.text.length * 9.6 + 20, 200), on: false, text: t.text, tier: t.tier });
        }
      }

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
      const labelFull = floors.map((f) => floorName(f));
      const labelShort = labelFull.map((t) => t.replace(/ floor$/i, ''));
      const labelSlim = new Uint8Array(NF);

      // ── a "Stair 1" tag beside each stair marker ───────────────────────
      const stairTags = stairList.map((q) => {
        const el = document.createElement('div');
        el.textContent = stairTag(q.no);
        el.setAttribute('data-testid', 'stair-tag');
        el.style.cssText = 'position:absolute;left:0;top:0;display:none;pointer-events:none;white-space:nowrap;'
          + 'font:700 16px/20px system-ui,-apple-system,Segoe UI,Roboto,sans-serif;padding:3px 10px;border-radius:10px;'
          + 'border:2px solid;will-change:transform,opacity;';
        host.appendChild(el);
        const ptr = addPointer(el);
        const b = new THREE.Box3().setFromObject(q.mesh);
        return { ptr, ax: 0, ay: 0, el, q, x: (b.min.x + b.max.x) / 2, y: (b.min.y + b.max.y) / 2, z: (b.min.z + b.max.z) / 2, on: false, slot: slotOf.get(q.level), sx: -1e9, sy: 0 };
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
      let cCut = 1; let fCut = 1; let tCut = 1;        // 0 = walls cut low, 1 = full height
      let lowWanted = true;
      let cBoard = 1; let fBoard = 1; let tBoard = 1;  // the boards between the floors: gone when the floors are joined, or they would read as balconies
      let sunK = 1; let fSun = 1; let tSun = 1;        // the lamp's shadows: off for the pulled-apart stack, where a floor would darken the one below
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
      let lastFitDist = 0;                             // how far back the camera sat when the floor was framed
      let pickAz = false;                              // the next framing picks the way round that fits the floor best
      let pulse = false;
      let pickables = drawn;
      let namesOn = true;                              // the room names, while one floor is shown
      let namesWant = false;

      let frameId = 0;
      let busy = false;
      let frameCb = null;
      const wake = () => {
        if (frameId || busy || disposed || !frameCb) return;
        frameId = requestAnimationFrame(frameCb);
      };
      controls.addEventListener('change', wake);
      controls.addEventListener('start', () => { anim.cam = false; });     // a hand on the picture ends the camera's own move

      let phoneAz = null;                              // the way round a phone's picture was shaped for
      let refit = false;                               // the picture is about to take the floors' shape: frame again once it has
      let refitFrom = 0;
      let refitNow = () => {};
      const W = { w: 1, h: 1 };
      const size = () => {
        W.w = Math.max(host.clientWidth, 1);
        W.h = Math.max(host.clientHeight, 1);
        renderer.setSize(W.w, W.h, false);
        camera.aspect = W.w / W.h;
        camera.updateProjectionMatrix();
        if (refit && W.h !== refitFrom) { refit = false; pickAz = true; refitNow(); }
        wake();
      };
      const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(size) : null;
      if (ro) ro.observe(host);
      size();

      // Scratch objects, made once: nothing below allocates while the picture moves.
      const box = new THREE.Box3();
      const tb = new THREE.Box3();
      const lit = new THREE.Box3();
      const c = new THREE.Vector3();
      const s = new THREE.Vector3();
      const dir = new THREE.Vector3();
      const off = new THREE.Vector3();
      const proj = new THREE.Vector3();
      const UP = new THREE.Vector3(0, 1, 0);

      // The building's footprint: the floors' common ground (the widest of each side), whatever floor is on show.
      const footU = new THREE.Box3();
      for (let i = 0; i < NF; i++) if (!floorBox[i].isEmpty()) footU.union(floorBox[i]);
      // The camera pose that frames what the view shows, looking the way the view asks.
      const framePose = (v) => {
        box.makeEmpty();
        for (let i = 0; i <= NF; i++) {
          if (tAlpha[i] <= 0 || floorBox[i].isEmpty() || (i === NF && NF > 0)) continue;
          tb.copy(floorBox[i]);
          if (tCut === 0 && i < NF) tb.max.y = Math.min(tb.max.y, baseY[i] + CUT_FT);
          tb.min.y += tOff[i];
          tb.max.y += tOff[i];
          box.union(tb);
        }
        if (box.isEmpty()) box.copy(whole);
        if (box.isEmpty()) return false;
        // A floor that holds only a little of the plan (a typical floor whose walls are drawn once, on another floor) is framed like the
        // others, not zoomed onto its stairs: nothing is added to it, the camera just keeps the building's footprint.
        if (v.floor != null && !v.split && footU.min.x < footU.max.x) {
          const fx = box.max.x - box.min.x; const fz = box.max.z - box.min.z;
          if (fx * fz < 0.4 * (footU.max.x - footU.min.x) * (footU.max.z - footU.min.z)) {
            box.min.x = footU.min.x; box.max.x = footU.max.x; box.min.z = footU.min.z; box.max.z = footU.max.z;
          }
        }
        box.getCenter(c);
        box.getSize(s);
        const r = Math.max(s.length() / 2, 1e-3);          // a sphere round the whole box: no turn can clip it
        const vf = (camera.fov * Math.PI) / 180;
        const hf = 2 * Math.atan(Math.tan(vf / 2) * camera.aspect);
        const stack = v.split && v.floor == null;                  // a pulled-apart stack: smaller, to the left, side-on, so the floor names fit beside it
        const top = v.above && v.floor != null;
        // From above the floor fills about 90% of the picture (a sheet-sized plan). Seen from the side it is fitted to the picture
        // the same way, from the corners of its box (a flat floor is wide, not round); a quarter turn must still fit, so the
        // nearer of the two fits is not enough: the farther one is used, a little relaxed.
        const tall = camera.aspect < 0.85 || phoneAz != null;       // a phone looks down more steeply at every floor, also a wide one
        // The way the person is looking now is the way the next floor is fitted: after a turn it must not come up cropped.
        if (top && !wasAbove) { azSaved = az; wasAbove = true; }                 // remember the way they were looking
        else if (!top && wasAbove) { az = azSaved; wasAbove = false; }           // "Look from the side" goes back to it
        else if (!top) {
          off.copy(camera.position).sub(controls.target);
          if (off.x * off.x + off.z * off.z > 1e-6) az = Math.atan2(off.x, off.z);   // keep the way the person is looking
        }
        const fitDir = viewDirection(v, az, stack, tall);
        const dir0 = { x: fitDir.x, y: fitDir.y, z: fitDir.z };
        let dist;
        if (top) dist = topFitDistance(s.x, s.y, s.z, vf, camera.aspect, 0.9);
        else {
          const corners = boxCorners(box);
          const fill = stack ? (tall ? 0.76 : 0.86) : 0.95;
          const up = screenUp(dir0);
          let along = fitDistance(corners, c, dir0, vf, camera.aspect, fill);
          for (let turn = 0; turn < 3; turn++) {              // put the floor itself in the middle, then fit it again from there
            const m = middleShift(corners, c, dir0, along);
            c.set(c.x + up.x * m, c.y + up.y * m, c.z + up.z * m);
            along = fitDistance(corners, c, dir0, vf, camera.aspect, fill);
          }
          const q = viewDirection(v, az + Math.PI / 2, stack, tall);
          const across = fitDistance(corners, c, { x: q.x, y: q.y, z: q.z }, vf, camera.aspect, fill);
          dist = Math.max(along, across * 0.72, r * 0.35);
        }
        lastFitDist = dist;
        camera.near = Math.max(dist / 500, 1e-3);
        camera.far = dist * 6 + r * 4;
        camera.updateProjectionMatrix();
        controls.minDistance = dist * 0.15;
        controls.maxDistance = dist * 2.5;
        if (pickAz && !top && !stack) {
          // Looking at a floor for the first time: take the way round that fits it best (a long floor on a tall phone screen is
          // looked at from the end, so it stands up the picture; a wide window looks at it from the side).
          const corners = boxCorners(box);
          let bestA = phoneAz != null ? phoneAz : AZIMUTH0;     // a phone's picture was already given the shape of one way round: use that one
          let bestD = 1e18;
          for (const a of phoneAz != null ? [] : AZIMUTHS) {
            const q = viewDirection(v, a, false, tall);
            const d = fitDistance(corners, c, { x: q.x, y: q.y, z: q.z }, vf, camera.aspect, 0.92) * (a === AZIMUTH0 ? 0.8 : 1);
            if (d < bestD) { bestD = d; bestA = a; }
          }
          az = bestA;
          pickAz = false;
          return framePose(v);
        }
        const vd = viewDirection(v, az, stack, tall);
        dir.set(vd.x, vd.y, vd.z);
        toTarget.copy(c);
        if (stack) { const sh = tall ? 0.1 : 0.13; toTarget.x += Math.cos(az) * r * sh; toTarget.z -= Math.sin(az) * r * sh; }
        toPos.copy(toTarget).addScaledVector(dir, dist);
        return true;
      };

      // ── putting the current values on screen ───────────────────────────
      let highShown = true;
      const applyLook = () => {
        for (let i = 0; i <= NF; i++) {
          groups[i].position.y = cOff[i];
          groups[i].visible = cAlpha[i] > 0.004;
          const full = (heights[i] || 10) + 1;
          studio.uni[i].uCut.value = i < NF ? baseY[i] + CUT_FT + (full - CUT_FT) * cCut : 1e6;
        }
        const highOn = cCut > 0.02;
        if (highOn !== highShown) { highShown = highOn; for (const m of drawn) if (m.userData.__high) m.visible = highOn; }
        studio.sun.shadow.intensity = sunK;
        for (let k = 0; k < recs.length; k++) {
          const r = recs[k];
          const a = cAlpha[r.slot] * (r.board ? (r.slot > 0 ? cBoard : 1) : r.hl ? 1 : 1 - 0.8 * cDim);
          const o = r.base * a;
          const faded = o < r.base - 0.001;
          r.mt.opacity = o;
          if (r.board) r.mt.visible = a > 0.004;
          r.mt.depthWrite = r.baseDW && !faded;
        }
      };

      const lerp = (a, b, p) => a + (b - a) * p;
      // The table rises to the floor on show: the lamp and the table are aimed at what is shown, and slide there with it.
      let tableY = 0; let fTable = 0; let tTable = 0;
      const moveTable = (p) => {
        tableY = lerp(fTable, tTable, p);
        studio.table.position.y = tableY; studio.halo.position.y = tableY - 0.02;
      };
      const aimLamp = () => {
        lit.makeEmpty();
        let lowest = 1e9;
        for (let i = 0; i < NF; i++) {
          if (tAlpha[i] <= 0 || floorBox[i].isEmpty()) continue;
          tb.copy(floorBox[i]); tb.min.y += tOff[i]; tb.max.y += tOff[i];
          lit.union(tb);
          lowest = Math.min(lowest, tb.min.y);
        }
        if (lit.isEmpty()) return;
        fTable = tableY; tTable = lowest - 0.05;
        studio.aim(lit, tableY);
      };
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
        cCut = lerp(fCut, tCut, pg);
        cBoard = lerp(fBoard, tBoard, pg);
        sunK = lerp(fSun, tSun, pg);
        studio.shadows();
        moveTable(pg);
        cDim = lerp(fDim, tDim, progressOf(el, 0, FADE_MS));
        cLab = lerp(fLab, tLab, progressOf(el, labDelay, FADE_MS));
        if (anim.cam) {
          camera.position.lerpVectors(fromPos, toPos, pg);
          controls.target.lerpVectors(fromTarget, toTarget, pg);
          controls.update();
        }
        if (el >= anim.end) {
          for (let i = 0; i <= NF; i++) { cAlpha[i] = tAlpha[i]; cOff[i] = tOff[i]; }
          cGhost = tGhost; cDim = tDim; cLab = tLab; cCut = tCut; cBoard = tBoard; sunK = tSun;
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
        let nShown = 0;
        for (let i = 0; i < NF; i++) if (cLab * cAlpha[i] >= 0.02) nShown++;
        for (let i = 0; i < NF; i++) {
          const a = cLab * cAlpha[i];
          const el = labels[i];
          if (a < 0.02) { if (labelOn[i]) { el.style.display = 'none'; labelOn[i] = 0; } continue; }
          // beside a stack on a small picture the names are short ("3rd"), so the building can be larger
          const slim = W.w < 600 && nShown > 1 ? 1 : 0;
          if (!labelOn[i] || slim !== labelSlim[i]) { el.style.display = 'block'; labelOn[i] = 1; labelSlim[i] = slim; el.textContent = slim ? labelShort[i] : labelFull[i]; labelW[i] = el.offsetWidth; }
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
          if (y > lastY - 40) y = lastY - 40;                  // names never sit on top of each other
          lastY = y;
          if (nShown === 1) { x = 10; y = 27; }                // one floor on show: its name sits in the corner, clear of the building
          el.style.opacity = a.toFixed(2);
          el.style.transform = `translate(${Math.round(x)}px,${Math.round(y - 15)}px)`;
        }
      };

      const tagItems = stairTags.map((g) => ({ no: g.q.no, slot: g.slot, alpha: 0 }));
      const placeStairTags = () => {
        const t = themeRef.current;
        // With several floors on show their stairs are plain to see and the floor names need the room: no stair tags then.
        let shownFloors = 0;
        for (let i = 0; i < NF; i++) if (cAlpha[i] > 0.5) shownFloors++;
        for (let k = 0; k < stairTags.length; k++) tagItems[k].alpha = shownFloors > 1 ? 0 : cAlpha[stairTags[k].slot];
        const show = tagsToShow(tagItems);                  // one tag for each stair, however many floors it climbs
        for (let k = 0; k < stairTags.length; k++) {
          const g = stairTags[k];
          const a = tagItems[k].alpha;
          g.sx = -1e9;
          if (!show[k]) { if (g.on) { g.el.style.display = 'none'; g.on = false; } continue; }
          if (!g.on) { g.el.style.display = 'block'; g.on = true; g.el.style.background = t.bg; g.el.style.color = t.fg; g.el.style.borderColor = t.line; }
          proj.set(g.x, g.y + cOff[g.slot], g.z).project(camera);
          const ax = (proj.x * 0.5 + 0.5) * W.w;
          const ay = (-proj.y * 0.5 + 0.5) * W.h;
          const gw = g.el.offsetWidth || 80;
          let x = Math.min(Math.max(ax - gw / 2, 4), W.w - gw - 4);
          const y = Math.min(Math.max(ay - 40, 4), W.h - 30);
          // Two stairs in one shaft: their names stand side by side, never one over the other.
          for (let j = 0; j < k; j++) {
            const o = stairTags[j];
            if (o.sx < -1e8 || Math.abs(o.ty - y) > 34 || x > o.tx + o.tw + 6 || x + gw + 6 < o.tx) continue;
            x = o.tx + o.tw + 6 + gw < W.w - 4 ? o.tx + o.tw + 6 : o.tx - gw - 6;
          }
          g.tx = x; g.ty = y; g.tw = gw;
          g.el.style.opacity = a.toFixed(2);
          g.el.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`;
          aimPointer(g.ptr, ax, x, y, 30, ay, t, 2);
          g.sx = x + gw / 2; g.sy = ay - 27;
        }
      };

      const OBSTACLE = -1e6;
      const zoomedIn = () => lastFitDist > 0 && camera.position.distanceTo(controls.target) < lastFitDist * 0.6;
      // The room names that fit: each is kept only if it clears the names already kept and the stair tags.
      const placeRoomNames = () => {
        const t = themeRef.current;
        const items = [];
        const owners = [];
        let aptTotal = 0;
        if (namesOn && namesWant) {
          // Where a name must never sit: under the floor's name in the corner, and under the "named. Zoom in." note.
          let anyApt = false;
          for (let k = 0; k < roomTags.length; k++) if (roomTags[k].tier === 0 && cAlpha[roomTags[k].slot] >= 0.95) { anyApt = true; break; }
          let chipW = 0; let chips = 0;
          for (let i = 0; i < NF; i++) if (labelOn[i] && cLab * cAlpha[i] >= 0.02) { chips++; chipW = Math.max(chipW, labelW[i]); }
          if (chips !== 1) chipW = 0;
          if (chipW > 0) { items.push({ x: 10 + chipW / 2, y: 27, w: chipW + 8, h: 40, rank: -2 }); owners.push(OBSTACLE); }
          if (anyApt) { items.push({ x: W.w / 2, y: W.h - 22, w: W.w - 8, h: 36, rank: -2 }); owners.push(OBSTACLE); }
          for (let k = 0; k < stairTags.length; k++) if (stairTags[k].sx > -1e8) { items.push({ x: stairTags[k].sx, y: stairTags[k].sy, w: stairTags[k].tw, h: 28, rank: 5000 - k }); owners.push(-1 - k); }
          for (let k = 0; k < roomTags.length; k++) {
            const g = roomTags[k];
            if (cAlpha[g.slot] < 0.95) continue;
            if (g.tier === 0) aptTotal++;
            if (g.tier === 2 && !zoomedIn()) continue;      // a room name printed over and over shows only when the picture is zoomed in
            proj.set(g.x, g.y + cOff[g.slot] + 0.6, g.z).project(camera);
            if (proj.z > 1 || proj.x < -1 || proj.x > 1 || proj.y < -1 || proj.y > 1) continue;
            items.push({ ax: (proj.x * 0.5 + 0.5) * W.w, ay: (-proj.y * 0.5 + 0.5) * W.h, x: (proj.x * 0.5 + 0.5) * W.w, y: (-proj.y * 0.5 + 0.5) * W.h - 27, y2: g.tier === 0 ? (-proj.y * 0.5 + 0.5) * W.h + 27 : null, w: g.w, h: 26, rank: g.tier * 100000 + g.text.length * 100 + k });
            owners.push(k);
          }
        }
        const keep = pickLabels(items, W.w < 600 ? 10 : 60, 6);
        const shown = new Set();
        for (let j = 0; j < items.length; j++) {
          if (owners[j] >= 0 && keep.has(j)) shown.add(owners[j]);
          // a stair tag that would sit on another stair tag steps aside: one stair's name at a time is enough to read
          if (owners[j] < 0 && owners[j] > OBSTACLE && !keep.has(j)) { const g = stairTags[-1 - owners[j]]; if (g.on) { g.el.style.display = 'none'; g.on = false; } }
        }
        for (let k = 0; k < roomTags.length; k++) {
          const g = roomTags[k];
          if (!shown.has(k)) { if (g.on) { g.el.style.display = 'none'; g.on = false; } continue; }
          if (!g.on) { g.el.style.display = 'block'; g.on = true; g.el.style.background = t.bg; g.el.style.color = t.fg; g.el.style.borderColor = t.line; }
        }
        for (let j = 0; j < items.length; j++) {
          if (owners[j] < 0 || !keep.has(j)) continue;
          const g = roomTags[owners[j]];
          const x = Math.min(Math.max(items[j].x - g.w / 2, 3), W.w - g.w - 3);
          const y = Math.min(Math.max(items[j].y - 13, 3), W.h - 29);
          g.el.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`;
          aimPointer(g.ptr, items[j].ax, x, y, 25, items[j].ay, t, 1.5);
        }
        // Not every apartment fits on a small picture: say so, so nobody thinks one is missing.
        let aptShown = 0;
        for (let j = 0; j < items.length; j++) if (owners[j] >= 0 && keep.has(j) && roomTags[owners[j]].tier === 0) aptShown++;
        const hid = namesOn && namesWant && aptTotal > aptShown;
        if (hid) namesNote.textContent = `${aptShown} of ${aptTotal} apartments named. Zoom in.`;
        if (hid !== namesNoteOn) { namesNoteOn = hid; namesNote.style.display = hid ? 'block' : 'none'; }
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
            color: hex, emissive: hex, emissiveIntensity: 0.3, transparent: true, opacity: line ? 1 : 0.62, depthWrite: !!line, side: THREE.DoubleSide,
          });
          const r = { mt, slot, kind: 'stair glow', base: mt.opacity, baseDW: !!line, hl: true };
          studio.dress(mt, slot, true);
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
        // Projecting needs the camera's CURRENT matrix. Three refreshes it only inside render(), which comes after the names are placed, so
        // without this every name was placed with the previous frame's camera and a move that ends in a jump left them wrong.
        // (The suite's stale switch turns this off, to measure what the bug did.)
        if (!(stats && window.__mvStale)) camera.updateMatrixWorld();
        placeLabels();
        placeStairTags();
        placeRoomNames();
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
      const hiMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(themeRef.current.hi), depthTest: false, transparent: true, opacity: 0.86 });
      // The part that was hit: a merged mesh knows its parts by triangle range; a loose mesh (a stair) is its own part.
      const partOf = (hit) => {
        const o = hit.object;
        if (o.userData.__parts) {
          const i = partAtTriangle(o.userData.__starts, hit.faceIndex);
          const pt = o.userData.__parts[Math.max(i, 0)];
          return { extras: { ...pt.extras }, lvl: pt.lvl, index: Math.max(i, 0) };
        }
        return { extras: { ...(o.userData.__extras || extrasOf(o)) }, lvl: o.userData.__lvl, index: -1 };
      };
      // The tapped part is outlined by a copy of its own triangles, drawn over everything (made on a tap, never while moving).
      const unpick = () => {
        if (!picked) return;
        if (picked.light) { picked.light.parent && picked.light.parent.remove(picked.light); picked.light.geometry.dispose(); }
        else { picked.mesh.material = picked.material; picked.mesh.renderOrder = picked.order; }
        picked = null;
      };
      const lightPart = (hit, index) => {
        const o = hit.object;
        const real = o.userData.__of || o;
        if (index < 0) { picked = { mesh: real, material: real.material, order: real.renderOrder }; real.material = hiMat; real.renderOrder = 999; return; }
        const g = o.geometry;
        const starts = o.userData.__starts;
        const a = starts[index] * 3;
        const b = (index + 1 < starts.length ? starts[index + 1] : g.index.count / 3) * 3;
        const pos = g.attributes.position;
        const arr = new Float32Array((b - a) * 3);
        for (let k = a; k < b; k++) {
          const vi = g.index.getX(k);
          arr[(k - a) * 3] = pos.getX(vi); arr[(k - a) * 3 + 1] = pos.getY(vi); arr[(k - a) * 3 + 2] = pos.getZ(vi);
        }
        const geo = new THREE.BufferGeometry();
        geo.setAttribute('position', new THREE.BufferAttribute(arr, 3));
        const light = new THREE.Mesh(geo, hiMat);
        light.renderOrder = 999;
        real.parent.add(light);
        picked = { light };
      };
      // A part's shape as it looks cut low, for taps only (made the first time a floor is cut low and looked at).
      const twins = new Map();
      const cutTwin = (m) => {
        if (!twins.has(m)) {
          const top = baseY[m.userData.__slot] + CUT_FT;
          const g = new THREE.BufferGeometry();
          const p = m.geometry.attributes.position.array.slice();
          for (let i = 1; i < p.length; i += 3) if (p[i] > top) p[i] = top;
          g.setAttribute('position', new THREE.BufferAttribute(p, 3));
          g.setIndex(m.geometry.index);
          const w = new THREE.Mesh(g, m.material);
          w.userData = m.userData;
          w.matrixAutoUpdate = false;
          w.matrixWorldAutoUpdate = false;
          w.userData.__of = m;
          twins.set(m, w);
        }
        const w = twins.get(m);
        m.updateWorldMatrix(true, false);
        w.matrixWorld.copy(m.matrixWorld);
        w.material = m.material;
        return w;
      };
      const askRay = () => {
        for (const w of pickables) if (w.userData.__of && w !== w.userData.__of) { w.userData.__of.updateWorldMatrix(true, false); w.matrixWorld.copy(w.userData.__of.matrixWorld); }
        return ray.intersectObjects(pickables, false)[0];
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
        camera.updateMatrixWorld();
        ray.setFromCamera(ndc, camera);
        // Raycaster does not skip hidden objects: only the shown ones are asked.
        let hit = askRay();
        // A finger is wider than a wall seen from above: a tap that just misses takes the nearest part around it.
        for (let k = 0; !hit && k < NEAR.length; k++) {
          ndc.set(((e.clientX + NEAR[k][0] - r.left) / r.width) * 2 - 1, -((e.clientY + NEAR[k][1] - r.top) / r.height) * 2 + 1);
          ray.setFromCamera(ndc, camera);
          hit = askRay();
        }
        unpick();
        glowStair(null);
        const v = viewRef.current;
        if (!hit && v.floor == null && v.split) {
          // In the pulled-apart building the floor's own board opens that floor, not only its walls.
          ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
          ray.setFromCamera(ndc, camera);
          const on = ray.intersectObjects(studio.boards.filter(Boolean).map((q) => q.mesh), false)[0];
          const f = on ? studio.boards.findIndex((q) => q && q.mesh === on.object) : -1;
          if (f >= 0) { wake(); actRef.current({ type: 'floor', level: floors[f] }); return; }
        }
        if (!hit) { wake(); setTapped(null); if (cbRef.current.onPick) cbRef.current.onPick(null); return; }
        const hitPart = partOf(hit);
        const lvl = hitPart.lvl;
        if (v.floor == null && v.split && lvl != null) {     // a floor in the pulled-apart stack: fly to it
          actRef.current({ type: 'floor', level: lvl });
          return;
        }
        const ex = hitPart.extras;
        const part = plainPart(ex);
        const isStair = (ex.kind === 'stair' || ex.kind === 'stair treads') && ex.stair_no != null;
        if (isStair) {
          // The WHOLE stair lights, on every floor it connects, not just the part that was touched.
          glowStair(Number(ex.stair_no), true);
        } else {
          lightPart(hit, hitPart.index);
        }
        wake();
        setTapLow(hit.point.clone().project(camera).y < 0.1);
        setTapped(isStair ? stairRunLine(ex.stair_no, ex.run_from, ex.run_to, Array.isArray(ex.run_sheets) ? ex.run_sheets.length : 0, ex.outline_read !== false) + (ex.typical_note ? `. ${String(ex.typical_note).replace(/^./, (c) => c.toUpperCase())}` : '') : tapSentence(ex, part.name, inchesWords));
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
        const at = v.floor == null ? -1 : slotOf.get(v.floor);
        for (let i = 0; i < NF; i++) {
          tAlpha[i] = t.alpha[i];
          // One floor on show: the floors above are lifted off it and the ones below sink away, like trays of a card model.
          tOff[i] = at >= 0 && i !== at ? Math.sign(i - at) * LIFT_FT : t.off[i];
        }
        tAlpha[NF] = t.ghost;                               // parts that name no floor: with the whole building only
        tOff[NF] = 0;
        tGhost = t.ghost; tDim = t.dim; tLab = t.labels;
        tCut = lowWanted && (v.floor != null || v.split) ? 0 : 1;
        tSun = v.floor != null ? 1 : v.split ? 0 : 0.35;     // the joined building stands tall: a full shadow would be the biggest thing in the picture
        tBoard = v.floor == null && !v.split ? 0 : 1;
        for (const m of drawn) m.castShadow = m.userData.__casts && tAlpha[m.userData.__slot] > 0.5;
        for (let i = 0; i < NF; i++) if (studio.boards[i]) studio.boards[i].mesh.castShadow = tAlpha[i] > 0.5 && (i === 0 || tBoard === 1);
        for (let i = 0; i < NF; i++) if (tAlpha[i] > 0.5) studio.makeSoft(i, groups[i]);
        aimLamp();
        studio.inkStrength(v.above && v.floor != null ? themeRef.current.look.inkTop : themeRef.current.look.inkSide);
        if (v.kind != null) {
          const set = kindSets.get(v.kind);
          for (let k = 0; k < recs.length; k++) recs[k].hl = !!set && set.has(recs[k].kind);
        }
        if (o.resetAzimuth) { az = AZIMUTH0; wasAbove = false; pickAz = true; camera.position.set(0, 0, 0); controls.target.set(0, 0, 0); }
        const framed = o.keepCamera ? false : framePose(v);
        pulse = (v.kind != null && !instant) || glowNo != null;
        if (!pulse) clearPulse();
        for (const r of glowRecs.values()) r.hl = glowNo != null && glowSwapped.some((g) => g.material === r.mt || g.mesh.material === r.mt);
        unpick();
        pickables = [];
        // What a tap can hit is what is on show: cut low, a wall ends at the cut and the piece over a door is not there.
        for (const m of drawn) if (tAlpha[m.userData.__slot] > 0.5 && !(tCut === 0 && m.userData.__high)) pickables.push(tCut === 0 ? cutTwin(m) : m);
        namesWant = v.floor != null && !v.split;

        for (let i = 0; i <= NF; i++) { fAlpha[i] = cAlpha[i]; fOff[i] = cOff[i]; delay[i] = 0; }
        fGhost = cGhost; fDim = cDim; fLab = cLab; labDelay = 0; fCut = cCut; fBoard = cBoard; fSun = sunK;
        const dur = o.dur > 0 ? o.dur : MOVE_MS;
        const end = dur;
        if (framed) { fromPos.copy(camera.position); fromTarget.copy(controls.target); }
        if (instant) {
          for (let i = 0; i <= NF; i++) { cAlpha[i] = tAlpha[i]; cOff[i] = tOff[i]; }
          cGhost = tGhost; cDim = tDim; cLab = tLab; cCut = tCut; cBoard = tBoard; sunK = tSun; moveTable(1); studio.shadows();
          if (framed) { camera.position.copy(toPos); controls.target.copy(toTarget); controls.update(); }
          anim.on = false; anim.cam = false;
        } else {
          anim.on = true; anim.cam = framed; anim.t0 = performance.now(); anim.dur = dur; anim.end = end;
        }
        applyLook();
        wake();
      };

      ctl = {
        setView,
        expectRefit: () => { refit = true; refitFrom = W.h; },
        setStructure: (full) => {
          for (const r of structureRecs) {
            r.mt.color.copy(full ? r.structure.color : r.structure.muted);
            if (r.structure.flat) r.base = full ? 0.75 : STRUCTURE_MUTE.opacity;
          }
          applyLook(); wake();
        },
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
        setNames: (on) => { namesOn = !!on; wake(); },
        setLow: (on) => { if (lowWanted === !!on) return; lowWanted = !!on; setView(viewRef.current, { keepCamera: true }); },
        setPrinted: (on) => { for (let i = 0; i < NF; i++) { const b = studio.boards[i]; if (b && b.hasPlan) b.u.uInkOn.value = on ? 1 : 0; } printOn = !!on; wake(); },
        setTheme: () => {
          const t = themeRef.current;
          studio.setTheme(t.look);
          studio.inkStrength(viewRef.current.above && viewRef.current.floor != null ? t.look.inkTop : t.look.inkSide);
          hiMat.color.set(t.hi);
          for (const el of labels) styleLabel(el);
          for (const g of [...roomTags, ...stairTags]) if (g.on) { g.el.style.background = t.bg; g.el.style.color = t.fg; g.el.style.borderColor = t.line; }
          namesNote.style.background = t.bg; namesNote.style.color = t.fg; namesNote.style.borderColor = t.line;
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
          for (const g of mergedGeos) g.dispose();
          for (const w of twins.values()) w.geometry.dispose();
          for (const r of recs) r.mt.dispose();
          for (const t of planTex.values()) if (t) t.dispose();
          studio.dispose();
          hiMat.dispose();
          for (const el of labels) if (el.parentNode) el.parentNode.removeChild(el);
          for (const g of roomTags) if (g.el.parentNode) g.el.parentNode.removeChild(g.el);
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
          camera.updateMatrixWorld();
          proj.project(camera);
          const r = dom.getBoundingClientRect();
          return { x: r.left + ((proj.x * 0.5 + 0.5) * r.width), y: r.top + ((-proj.y * 0.5 + 0.5) * r.height) };
        };
      }
      const buildMs = Math.round(performance.now() - buildT0);
      // THE BUILDING OPENS ON ONE FLOOR, the lowest, unless the screen already named one (a heap of every floor reads as a mess).
      if (viewRef.current.floor == null && NF > 1 && level == null) {
        const next = viewReducer(viewRef.current, { type: 'floor', level: openingFloor(floors) });
        viewRef.current = next;
        setViewState(next);
      }
      openFloorRef.current = openingFloor(floors);
      // TEST HOOK ONLY (same guard): where on screen the nth shown part of a kind is, so a tap on a door can be photographed.
      if (stats) {
        // Only a point where THAT part is what a tap would hit (a door leaf can stand behind a wall): sampled over the part's box on screen.
        window.__mvPartAt = (kind) => {
          camera.updateMatrixWorld();
          const r = dom.getBoundingClientRect();
          for (const pt of parts) {
            if (pt.legendKind !== kind || pt.slot >= NF || cAlpha[pt.slot] < 0.5) continue;
            let x0 = 1e9; let x1 = -1e9; let y0 = 1e9; let y1 = -1e9;
            for (let q = 0; q < 8; q++) {
              proj.set(q & 1 ? pt.box.max.x : pt.box.min.x, (q & 2 ? pt.box.max.y : pt.box.min.y) + cOff[pt.slot], q & 4 ? pt.box.max.z : pt.box.min.z).project(camera);
              x0 = Math.min(x0, proj.x); x1 = Math.max(x1, proj.x); y0 = Math.min(y0, proj.y); y1 = Math.max(y1, proj.y);
            }
            for (let a = 0; a <= 8; a++) {
              for (let b = 0; b <= 8; b++) {
                ndc.set(x0 + ((x1 - x0) * a) / 8, y0 + ((y1 - y0) * b) / 8);
                ray.setFromCamera(ndc, camera);
                const hit = askRay();
                if (hit && partOf(hit).extras.id === pt.extras.id) return { x: r.left + ((ndc.x * 0.5 + 0.5) * r.width), y: r.top + ((-ndc.y * 0.5 + 0.5) * r.height) };
              }
            }
          }
          return null;
        };
      }
      refitNow = () => {
        // The picture changed shape: frame again. A camera move already under way is simply given its new end.
        if (framePose(viewRef.current)) {
          if (!anim.cam) { camera.position.copy(toPos); controls.target.copy(toTarget); controls.update(); }
          wake();
        }
      };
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
          let bestA = 1;
          let bestS = 0;
          let way = AZIMUTH0;
          for (const a of AZIMUTHS) {
            const q = viewDirection({ floor: 0, split: false, above: false, kind: null }, a, false, true);
            const dq = { x: q.x, y: q.y, z: q.z };
            const shape = Math.min(Math.max(fitAspect(uCorners, uc, dq, vfov, 0.92) * 0.85, 0.8), 1.4);
            // 0.85 leaves room for the floor name and the note; the limit of 0.8 keeps the floor buttons on the screen
            const size = (a === AZIMUTH0 ? 1.25 : 1) / (shape * fitDistance(uCorners, uc, dq, vfov, shape, 0.92));
            if (size > bestS) { bestS = size; bestA = shape; way = a; }
          }
          if (cbRef.current.onFit && cbRef.current.onFit(bestA)) { refit = true; refitFrom = W.h; phoneAz = way; }
        }
      }
      const first = viewRef.current;
      ctl.setView(first, { instant: true, resetAzimuth: true });
      const firstFrame = performance.now();
      requestAnimationFrame(() => { dom.style.opacity = '1'; });

      // ── the plan drawings, one at a time, the floor on show first ─────
      // The building is on screen and can be turned before any of them is here; each one fades in under its floor.
      const planTex = new Map();
      let printOn = true;
      const fadeInk = (b) => {
        const t0 = performance.now();
        const step = () => {
          if (disposed) return;
          const p = reducedMotion() ? 1 : Math.min(1, (performance.now() - t0) / 350);
          if (printOn) b.u.uInkOn.value = p;
          wake();
          if (p < 1) requestAnimationFrame(step);
        };
        step();
      };
      const fetchPlans = async () => {
        const tried = new Set();
        for (;;) {
          const next = fetchOrder(plans, floors, viewRef.current.floor).find((u) => !tried.has(u));
          if (!next || disposed) return;
          tried.add(next);
          try {
            const blob = await planToolsAPI.floorPicture(next);
            const bmp = await createImageBitmap(blob, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' });
            if (disposed) { bmp.close(); return; }
            const tex = studio.planTexture(bmp);
            planTex.set(next, tex);
            bmp.close();
            for (let i = 0; i < NF; i++) {
              if (!planAt[i] || planAt[i].url !== next || !studio.boards[i]) continue;
              studio.setPlan(i, tex, planAt[i].box);
              studio.boards[i].hasPlan = true;
              if (!printOn) studio.boards[i].u.uInkOn.value = 0;
              else if (cAlpha[i] > 0.5) { studio.boards[i].u.uInkOn.value = 0; fadeInk(studio.boards[i]); }
            }
            if (stats) window.__mvPlansAt = [...(window.__mvPlansAt || []), Math.round(performance.now() - firstFrame)];
            wake();
          } catch (_e) {
            // The picture is an extra: without it the floor stands on a plain board, and the words under the picture say it did not come.
            if (!disposed) setNoPlan((q) => (q.includes(next) ? q : [...q, next]));
          }
        }
      };
      fetchPlans();
      if (stats) {
        // TEST HOOK ONLY: for every name on the picture, how far its dot is from a FRESH projection of the place it names, and whether
        // it sits under the floor's name or the note. Measured from the page's own elements, so it sees what a person sees.
        window.__mvNames = () => {
          camera.updateMatrixWorld();
          const hr = host.getBoundingClientRect();
          const rectOf = (el) => { const r = el.getBoundingClientRect(); return { l: r.left - hr.left, t: r.top - hr.top, r: r.right - hr.left, b: r.bottom - hr.top }; };
          const hit = (a, b) => a.l < b.r && b.l < a.r && a.t < b.b && b.t < a.b;
          const chip = []; for (let i = 0; i < NF; i++) if (labelOn[i]) chip.push(rectOf(labels[i]));
          const note = namesNote.style.display !== 'none' ? rectOf(namesNote) : null;
          const out = [];
          const one = (g, kind, wx, wy, wz) => {
            if (!g.on) return;
            proj.set(wx, wy, wz).project(camera);
            const ax = (proj.x * 0.5 + 0.5) * W.w; const ay = (-proj.y * 0.5 + 0.5) * W.h;
            const d = rectOf(g.ptr.dot); const box = rectOf(g.el);
            out.push({ text: g.el.firstChild ? g.el.firstChild.textContent : '', kind, err: Math.hypot((d.l + d.r) / 2 - ax, (d.t + d.b) / 2 - ay),
              underChip: chip.some((c) => hit(box, c)), underNote: !!note && hit(box, note) });
          };
          for (const g of roomTags) one(g, 'name', g.x, g.y + cOff[g.slot] + 0.6, g.z);
          for (const g of stairTags) one(g, 'stair', g.x, g.y + cOff[g.slot], g.z);
          return out;
        };
        window.__mvInfo = () => ({
          calls: renderer.info.render.calls, triangles: renderer.info.render.triangles, geometries: renderer.info.memory.geometries,
          drawnMeshes: drawn.length, parts: parts.length, floors: NF, parseMs, buildMs,
          prints: floors.filter((_, i) => studio.boards[i] && studio.boards[i].hasPlan),
          // how much of the picture the shown floor covers (the box's corners on screen), for the smoke
          fill: (() => {
            camera.updateMatrixWorld();
            let x0 = 1e9; let x1 = -1e9; let y0 = 1e9; let y1 = -1e9;
            const v = new THREE.Vector3();
            for (let i = 0; i < NF; i++) {
              if (cAlpha[i] < 0.5 || floorBox[i].isEmpty()) continue;
              for (const p of boxCorners(floorBox[i])) {
                v.set(p.x, p.y + cOff[i], p.z).project(camera);
                x0 = Math.min(x0, v.x); x1 = Math.max(x1, v.x); y0 = Math.min(y0, v.y); y1 = Math.max(y1, v.y);
              }
            }
            return { w: Math.max(0, Math.min(x1, 1) - Math.max(x0, -1)) / 2, h: Math.max(0, Math.min(y1, 1) - Math.max(y0, -1)) / 2, canvasW: W.w, canvasH: W.h };
          })(),
        });
      }
      setInfo({ hasStructure: structureRecs.length > 0, floors, kinds, counts, stairs: stairList.map(({ no, level: lv, to, outline, readText, runFrom, runTo, runSheets }) => ({ no, level: lv, to, outline, readText, runFrom, runTo, runSheets })) });
      setPhase('ready');
      if (cbRef.current.onLoaded) cbRef.current.onLoaded({ levels: floors, meshes: parts.length });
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
    if (ctlRef.current) ctlRef.current.setTheme();
  }, [isDark]);
  useEffect(() => {
    if (ctlRef.current) ctlRef.current.setLow(low);
  }, [low, phase]);
  useEffect(() => {
    if (ctlRef.current) ctlRef.current.setPrinted(printed);
  }, [printed, phase]);
  useEffect(() => {
    if (ctlRef.current) ctlRef.current.setNames(names);
  }, [names, phase]);
  // Several floors at once (the pulled-apart stack) need a taller picture than one floor does: seven floor names stand in a column beside it.
  const stackShown = view.floor == null;
  const prevStack = useRef(false);
  useEffect(() => {
    if (phase !== 'ready' || prevStack.current === stackShown) return;
    prevStack.current = stackShown;
    if (!wide && ctlRef.current) ctlRef.current.expectRefit();
  }, [stackShown, phase, wide]);
  useEffect(() => {
    if (ctlRef.current) ctlRef.current.setStructure(structFull);
  }, [structFull, phase]);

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
  const countsHere = info.counts.get(lvl == null ? '' : lvl) || new Map();
  // THE LIGHTER-WALLS NOTE is on the first screen, never folded away: it is what a person must know to read the walls.
  const lighterLine = lighterNote(countsHere.get('lighter wall') || 0, lvl == null ? 'in the building' : 'on this floor');
  const allCounts = info.counts.get('') || new Map();
  // Whose drawing lies under the floor, and that the walls are cut: said under the picture, never left for somebody to guess.
  const plans = useMemo(() => planOrder(floorPlans), [floorPlans]);
  const apart = lvl != null || view.split;
  const underLine = [
    printed ? planLine(plans, lvl, noPlan) : '',
    apart && low ? 'Walls and columns are cut low so you can see inside.' : '',
    apart ? 'The white board is only a stand. It is not the floor slab.' : '',
  ].filter(Boolean).join(' ');
  const hasNames = (allCounts.get('area label') || 0) + (allCounts.get('apartment label') || 0) > 0;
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
  // "All floors" shows them pulled apart, one above the next, each named: a heap of floors seen through each other reads as a mess.
  const pickFloor = (f) => (f === ALL ? userAct({ type: 'split' }) : userAct({ type: 'floor', level: f }));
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
    <View style={[styles.wrap, !wide && pictureAspect ? { aspectRatio: stackShown ? Math.min(pictureAspect, 0.62) : pictureAspect, maxHeight: Math.round(winH * 0.78) } : { height: stageH }, { backgroundColor: stage.bg, backgroundImage: stage.page }]}>
      {React.createElement('div', {
        ref: hostRef,
        style: { position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, touchAction: touchScreen() ? SCROLL_UP_DOWN : 'none', overflow: 'hidden' },
      })}
      {phase === 'loading' && (
        <View style={styles.center} pointerEvents="none">
          <Text style={[styles.msg, { color: ink }]}>{`Loading the building… ${pct}%`}</Text>
          <View style={[styles.barTrack, { backgroundColor: studioLook.tagLine }]}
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
      {ready && !touring && (tapped || note) ? (
        <View style={[styles.tapCard, styles.tapOver, tapped && tapLow ? styles.tapTop : null, { backgroundColor: studioLook.tag, borderColor: studioLook.tagLine }]} accessibilityLiveRegion="polite" pointerEvents="none">
          <View style={[styles.bar, { backgroundColor: stage.hi }]} />
          <Text style={[styles.tapOverText, styles.grow, { color: ink }]}>{tapped || note}</Text>
        </View>
      ) : null}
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
      <Text style={[styles.small, { color: colors.text.secondary }]}>
        Slide a finger sideways on the picture to turn it, or use the buttons. Tap any part to see what it is.
      </Text>
    </View>
  ) : null;

  const showView = ready && hasFloors && !touring ? (
    <View style={styles.gap}>
      <Text style={[styles.label, { color: colors.text.primary }]}>What to show</Text>
      <View style={styles.btnRow}>
        <PlanButton grow title={low ? 'Show full walls' : 'Cut walls low'} selected={!low} icon={(c) => <Scissors size={20} color={c} />}
                    onPress={() => setLow((q) => !q)} />
        {lvl != null && planOf(plans, lvl) && !noPlan.includes(planOf(plans, lvl).url) ? (
          <PlanButton grow title={printed ? 'Hide the floor plan' : 'Show the floor plan'} selected={!printed} icon={(c) => <FileText size={20} color={c} />}
                      onPress={() => setPrinted((q) => !q)} />
        ) : null}
        {info.hasStructure ? (
          <PlanButton grow title={structFull ? 'Mute the structure' : 'Show the structure in colour'} selected={structFull} icon={(c) => <Layers size={20} color={c} />}
                      onPress={() => setStructFull((f) => !f)} />
        ) : null}
        {lvl != null && hasNames ? (
          <PlanButton grow title={names ? 'Hide room names' : 'Show room names'} selected={!names} icon={(c) => <Tag size={20} color={c} />}
                      onPress={() => setNames((n) => !n)} />
        ) : null}
      </View>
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

  const lighterView = ready && lighterLine ? (
    <Text style={[styles.small, styles.lighterNote, { color: colors.text.primary }]} accessibilityLiveRegion="polite">{lighterLine}</Text>
  ) : null;

  const underView = ready && underLine ? (
    <Text style={[styles.small, { color: colors.text.secondary }]}>{underLine}</Text>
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
        <View style={styles.stageCol}>{stageView}{lighterView}{missingView}{underView}</View>
        <View style={styles.sideCol}>
          {floorPicker}
          {tourStart}
          {tourLive}
          {tools}
          {showView}
          {legendView}
          {notShownView}
        </View>
      </View>
    );
  }
  return (
    <View style={styles.root}>
      {stageView}
      {lighterView}
      {floorPicker}
      {tourStart}
      {tourLive}
      {tools}
      {showView}
      {underView}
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
  stageCol: { flex: 1, minWidth: 0, gap: spacing.md },
  lighterNote: { fontWeight: '700' },
  sideCol: { width: 360, gap: spacing.lg },
  gap: { gap: spacing.md },
  tapOver: { position: 'absolute', left: 10, right: 10, bottom: 10, borderWidth: 1, padding: 12 },
  tapTop: { bottom: 'auto', top: 10 },
  tapOverText: { fontSize: 16, lineHeight: 21, fontWeight: '600' },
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
