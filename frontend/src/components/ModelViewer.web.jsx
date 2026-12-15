import React, {
  forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState,
} from 'react';
import { View, Text, Pressable, StyleSheet } from 'react-native';
import { useTheme } from '../context/ThemeContext';
import { planToolsAPI } from '../utils/api';
import { plainPart } from '../utils/planTools';
import { spacing, borderRadius } from '../styles/theme';
import {
  floorName, legendRows, orderFloors, notShownLine, notShownRows, tappedLine,
} from './modelViewerWords';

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
 *   onLevelChange NEW: (level | null) when the person taps a floor button here
 *
 * Ref: resetView() ("Start over"), zoom(factor)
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

// A tidy grid of buttons: the last row never stretches one lonely button across the screen.
function ButtonGrid({ min, children }) {
  return React.createElement('div', {
    style: { display: 'grid', gridTemplateColumns: `repeat(auto-fill, minmax(${min}px, 1fr))`, gap: 8 },
  }, children);
}

function Btn({ title, onPress, colors, selected, hint }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={hint || title}
      accessibilityState={{ selected: !!selected }}
      style={[styles.btn,
        { borderColor: selected ? colors.primary : colors.glass.border,
          backgroundColor: selected ? colors.chip : colors.glass.background }]}
    >
      <Text style={[styles.btnText, { color: colors.text.primary }]}>{title}</Text>
    </Pressable>
  );
}

const ModelViewer = forwardRef(function ModelViewer(
  { url, level = null, height = 420, onLoaded, onPick, onFail, refused, onLevelChange }, ref,
) {
  const { colors, isDark } = useTheme();
  const hostRef = useRef(null);
  const ctlRef = useRef(null);
  const cbRef = useRef({});
  cbRef.current = { onLoaded, onPick, onFail, onLevelChange };
  const [lvl, setLvl] = useState(level);             // the floor shown; null = all floors
  // The level is read when the model finishes loading, so a floor chosen
  // while it downloads is applied the moment it is on screen.
  const wantedLevelRef = useRef(lvl);
  wantedLevelRef.current = lvl;
  const themeRef = useRef({});
  themeRef.current = { bg: colors.background.start, hi: colors.primary, dark: !!isDark };
  const [phase, setPhase] = useState('loading');     // loading | ready | error
  const [pct, setPct] = useState(0);
  const [errorText, setErrorText] = useState('');
  const [canRetry, setCanRetry] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const [info, setInfo] = useState({ floors: [], kinds: new Map() });
  const [tapped, setTapped] = useState(null);
  const [more, setMore] = useState(false);

  // The screen may still drive the floor from outside: follow it.
  useEffect(() => { setLvl(level == null ? null : level); }, [level]);

  const pickFloor = useCallback((l) => {
    setLvl(l);
    if (cbRef.current.onLevelChange) cbRef.current.onLevelChange(l);
  }, []);

  const startOver = useCallback(() => {
    setLvl(null);
    setTapped(null);
    if (cbRef.current.onLevelChange) cbRef.current.onLevelChange(null);
    if (ctlRef.current) { ctlRef.current.setLevel(null); }
  }, []);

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
      controls.enableDamping = false;
      controls.enablePan = false;                      // no way to lose the building off-screen
      controls.maxPolarAngle = Math.PI / 2 - 0.03;     // never under the ground: always upright
      controls.minPolarAngle = 0.08;
      scene.add(gltf.scene);

      const meshes = [];
      gltf.scene.traverse((o) => {
        if (!o.isMesh) return;
        const x = extrasOf(o);
        o.userData.__lvl = x.level == null ? null : String(x.level);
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
      // Which kinds of part sit on which floor, with the colour they are drawn in.
      const kinds = new Map();                          // floor ('' = all) -> Map(kind -> '#rrggbb')
      const noteKind = (key, kind, hex) => {
        if (!kinds.has(key)) kinds.set(key, new Map());
        const k = kinds.get(key);
        if (!k.has(kind) || kind === 'wall') k.set(kind, hex);
      };
      for (const m of meshes) {
        const kind = extrasOf(m).kind;
        const mat = Array.isArray(m.material) ? m.material[0] : m.material;
        if (kind == null || !mat || !mat.color) continue;
        const hex = `#${mat.color.getHexString()}`;
        noteKind('', kind, hex);
        if (m.userData.__lvl != null) noteKind(m.userData.__lvl, kind, hex);
      }

      // The whole building's box, once: it sizes the ground under it.
      const whole = new THREE.Box3();
      for (const m of meshes) whole.expandByObject(m);
      const ground = new THREE.Mesh(
        new THREE.PlaneGeometry(1, 1),
        new THREE.MeshBasicMaterial({ color: 0xffffff }),
      );
      ground.rotation.x = -Math.PI / 2;
      if (!whole.isEmpty()) {
        const gs = Math.max(whole.max.x - whole.min.x, whole.max.z - whole.min.z, 1) * 1.3;                              // a base under the building, not an endless floor
        ground.scale.set(gs, gs, 1);
        ground.position.set((whole.min.x + whole.max.x) / 2, whole.min.y - 0.05, (whole.min.z + whole.max.z) / 2);
        scene.add(ground);
      }
      const tint = (bg, dark) => ground.material.color.set(bg).lerp(new THREE.Color(dark ? 0xffffff : 0x000000), dark ? 0.02 : 0.035);
      tint(themeRef.current.bg, themeRef.current.dark);

      // In the all-floors view the plain walls are drawn see-through, so the person sees the
      // floors, posts and pipes inside instead of a grey box. One floor is drawn solid, as before.
      const wallMats = new Set();
      for (const m of meshes) {
        const mat = m.material;
        if (mat && mat.color && (extrasOf(m).kind === 'wall' || /^wall/.test(mat.name || ''))) wallMats.add(mat);
      }
      const ghostWalls = (on) => {
        for (const mt of wallMats) {
          mt.transparent = on;
          mt.opacity = on ? 0.22 : 1;
          mt.depthWrite = !on;
          mt.needsUpdate = true;
        }
      };

      let visible = meshes.slice();
      let frame = 0;
      const requestRender = () => {
        if (frame || disposed) return;
        frame = requestAnimationFrame(() => {
          frame = 0;
          if (!disposed) renderer.render(scene, camera);
        });
      };
      controls.addEventListener('change', requestRender);

      const size = () => {
        const w = Math.max(host.clientWidth, 1);
        const h = Math.max(host.clientHeight, 1);
        renderer.setSize(w, h, false);
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
        requestRender();
      };
      const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(size) : null;
      if (ro) ro.observe(host);
      size();

      // Scratch objects, made once: nothing below allocates while the person is turning the building.
      const box = new THREE.Box3();
      const c = new THREE.Vector3();
      const s = new THREE.Vector3();
      const dir = new THREE.Vector3();
      const off = new THREE.Vector3();
      const UP = new THREE.Vector3(0, 1, 0);
      const WHOLE_DIR = new THREE.Vector3(0.8, 1.0, 0.9).normalize();
      const FLOOR_DIR = new THREE.Vector3(0.7, 1.0, 0.9).normalize();   // a single floor is flat: look down on it more

      const fit = (isFloor) => {
        box.makeEmpty();
        for (const m of visible) box.expandByObject(m);
        if (box.isEmpty()) { requestRender(); return; }
        box.getCenter(c);
        box.getSize(s);
        const r = Math.max(s.length() / 2, 1e-3);          // a sphere round the whole box: no turn can clip it
        const v = (camera.fov * Math.PI) / 180;
        const hf = 2 * Math.atan(Math.tan(v / 2) * camera.aspect);
        const dist = (r / Math.sin(Math.min(v, hf) / 2)) * 1.2;                 // about 10% clear space round the building, on a narrow phone too
        camera.near = Math.max(dist / 500, 1e-3);
        camera.far = dist * 6 + r * 4;
        camera.updateProjectionMatrix();
        controls.minDistance = dist * 0.15;
        controls.maxDistance = dist * 2.5;
        dir.copy(isFloor ? FLOOR_DIR : WHOLE_DIR);
        camera.position.copy(c).addScaledVector(dir, dist);
        controls.target.copy(c);
        controls.update();
        requestRender();
      };

      // ── turning by button: a short, smooth turn, no allocation per frame ───
      let turnLeft = 0;
      let turnAt = 0;
      let turnFrame = 0;
      const turnTick = (now) => {
        turnFrame = 0;
        if (disposed || turnLeft === 0) return;
        const dt = Math.min(now - turnAt, 50);
        turnAt = now;
        const part = Math.abs(turnLeft) <= 1e-4 ? turnLeft : Math.sign(turnLeft) * Math.min(Math.abs(turnLeft), (TURN_STEP * dt) / TURN_MS);
        off.copy(camera.position).sub(controls.target).applyAxisAngle(UP, part);
        camera.position.copy(controls.target).add(off);
        controls.update();
        turnLeft -= part;
        if (Math.abs(turnLeft) < 1e-4) turnLeft = 0; else turnFrame = requestAnimationFrame(turnTick);
        requestRender();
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
        const hit = ray.intersectObjects(visible, false)[0];
        unpick();
        if (!hit) { requestRender(); setTapped(null); if (cbRef.current.onPick) cbRef.current.onPick(null); return; }
        picked = { mesh: hit.object, material: hit.object.material };
        hit.object.material = hiMat;
        hit.object.renderOrder = 999;
        requestRender();
        const ex = { ...extrasOf(hit.object) };
        const part = plainPart(ex);
        setTapped(tappedLine(part.name, ex.level));
        if (cbRef.current.onPick) cbRef.current.onPick(ex);
      };
      dom.addEventListener('pointerdown', onDown);
      dom.addEventListener('pointerup', onUp);
      const onLost = (e) => {
        e.preventDefault();
        fail('The 3D picture stopped. Tap Try again.', new Error('webgl context lost'));
      };
      dom.addEventListener('webglcontextlost', onLost);

      ctl = {
        fit: () => fit(false),
        turn: (sign) => {
          turnLeft += sign * TURN_STEP;
          turnAt = performance.now();
          if (!turnFrame) turnFrame = requestAnimationFrame(turnTick);
        },
        zoom: (f) => {
          off.copy(camera.position).sub(controls.target).multiplyScalar(f);
          const d = Math.min(Math.max(off.length(), controls.minDistance), controls.maxDistance);
          off.setLength(d);
          camera.position.copy(controls.target).add(off);
          controls.update();
          requestRender();
        },
        setLevel: (lv) => {
          const wanted = lv || null;
          visible = [];
          for (const m of meshes) {
            const on = wanted == null || m.userData.__lvl === wanted;
            m.visible = on;
            if (on) visible.push(m);
          }
          if (picked && !picked.mesh.visible) { unpick(); setTapped(null); if (cbRef.current.onPick) cbRef.current.onPick(null); }
          ghostWalls(wanted == null);
          fit(wanted != null);
        },
        setTheme: (bg, hi, dark) => {
          scene.background.set(bg);
          tint(bg, dark);
          hiMat.color.set(hi);
          requestRender();
        },
        dispose: () => {
          if (frame) cancelAnimationFrame(frame);
          if (turnFrame) cancelAnimationFrame(turnFrame);
          frame = 0;
          turnFrame = 0;
          if (ro) ro.disconnect();
          dom.removeEventListener('pointerdown', onDown);
          dom.removeEventListener('pointerup', onUp);
          dom.removeEventListener('webglcontextlost', onLost);
          controls.dispose();
          unpick();
          const seen = new Set();
          for (const m of meshes) {
            if (m.geometry) m.geometry.dispose();
            const mats = Array.isArray(m.material) ? m.material : [m.material];
            for (const mt of mats) if (mt && !seen.has(mt)) { seen.add(mt); mt.dispose(); }
          }
          hiMat.dispose();
          ground.geometry.dispose();
          ground.material.dispose();
          renderer.dispose();
          renderer.forceContextLoss();                 // hand the GPU memory back now, not when the page is collected
          if (dom.parentNode) dom.parentNode.removeChild(dom);
        },
      };
      ctlRef.current = ctl;
      ctl.setLevel(wantedLevelRef.current);
      setInfo({ floors, kinds });
      setPhase('ready');
      if (cbRef.current.onLoaded) cbRef.current.onLoaded({ levels: floors, meshes: meshes.length });
    })();

    return () => {
      disposed = true;
      if (ctl) ctl.dispose();
      ctlRef.current = null;
    };
  }, [url, attempt]);

  useEffect(() => {
    if (ctlRef.current) ctlRef.current.setLevel(lvl);
  }, [lvl]);
  useEffect(() => {
    if (ctlRef.current) ctlRef.current.setTheme(colors.background.start, colors.primary, !!isDark);
  }, [isDark, colors.background.start, colors.primary]);

  const ready = phase === 'ready';
  const legend = useMemo(
    () => legendRows(info.kinds.get(lvl == null ? '' : lvl) || info.kinds.get('') || new Map()),
    [info, lvl],
  );
  const notShown = notShownLine(refused);
  const notShownList = notShownRows(refused);
  const hasFloors = info.floors.length > 1;

  return (
    <View style={styles.root}>
      {ready && hasFloors ? (
        <View>
          <Text style={[styles.label, { color: colors.text.primary }]}>Which floor do you want to see?</Text>
          <ButtonGrid min={96}>
            <Btn title="All floors" selected={lvl == null} colors={colors} onPress={() => pickFloor(null)} />
            {info.floors.map((f) => (
              <Btn key={f} title={floorName(f)} selected={lvl === f} colors={colors} onPress={() => pickFloor(f)} />
            ))}
          </ButtonGrid>
        </View>
      ) : null}

      <View style={[styles.wrap, { height, backgroundColor: colors.background.start, borderColor: colors.glass.border }]}>
        {React.createElement('div', {
          ref: hostRef,
          style: { position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, touchAction: 'none' },
        })}
        {phase === 'loading' && (
          <View style={styles.center} pointerEvents="none">
            <Text style={[styles.msg, { color: colors.text.primary }]}>{`Loading the building… ${pct}%`}</Text>
            <View style={[styles.barTrack, { backgroundColor: colors.glass.border }]}
                  accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: pct }}>
              <View style={[styles.barFill, { width: `${pct}%`, backgroundColor: colors.primary }]} />
            </View>
            <Text style={[styles.small, { color: colors.text.secondary }]}>This can take a few seconds.</Text>
          </View>
        )}
        {phase === 'error' && (
          <View style={styles.center}>
            <Text style={[styles.msg, { color: colors.text.primary }]}>{errorText}</Text>
            {canRetry ? <Btn title="Try again" colors={colors} onPress={() => setAttempt((a) => a + 1)} /> : null}
          </View>
        )}
      </View>

      {ready ? (
        <View style={styles.gap}>
          {tapped ? (
            <View style={[styles.tapCard, { borderColor: colors.primary }]} accessibilityLiveRegion="polite">
              <Text style={[styles.tapText, { color: colors.text.primary }]}>{tapped}</Text>
            </View>
          ) : (
            <Text style={[styles.small, { color: colors.text.secondary }]}>
              You can also drag the picture to turn it, and pinch or scroll to zoom. Tap any part to see what it is.
            </Text>
          )}

          <ButtonGrid min={130}>
            <Btn title="Turn left" colors={colors} onPress={() => ctlRef.current && ctlRef.current.turn(1)} />
            <Btn title="Turn right" colors={colors} onPress={() => ctlRef.current && ctlRef.current.turn(-1)} />
            <Btn title="Zoom in" colors={colors} onPress={() => ctlRef.current && ctlRef.current.zoom(0.75)} />
            <Btn title="Zoom out" colors={colors} onPress={() => ctlRef.current && ctlRef.current.zoom(1.33)} />
            <Btn title="Start over" colors={colors} onPress={startOver} />
          </ButtonGrid>

          {legend.length ? (
            <View accessibilityLabel="What the colours mean">
              <Text style={[styles.label, { color: colors.text.primary }]}>What the colours mean</Text>
              {legend.map((row) => (
                <View key={row.label} style={styles.legendRow}>
                  <View style={[styles.swatch, { backgroundColor: row.color, borderColor: colors.text.secondary }]} />
                  <Text style={[styles.legendText, { color: colors.text.primary }]}>{row.label}</Text>
                </View>
              ))}
            </View>
          ) : null}

          {notShown ? (
            <View>
              <Text style={[styles.small, { color: colors.text.secondary }]}>{notShown}</Text>
              <Pressable onPress={() => setMore((m) => !m)} accessibilityRole="button" accessibilityState={{ expanded: more }}
                         style={styles.moreBtn}>
                <Text style={[styles.moreText, { color: colors.primary }]}>{more ? 'Hide detail' : 'More detail'}</Text>
              </Pressable>
              {more ? notShownList.map((r, i) => (
                <Text key={`${r.text}-${i}`} style={[styles.small, { color: colors.text.secondary }]}>
                  {`${r.text}: ${r.why}.`}
                </Text>
              )) : null}
            </View>
          ) : null}
        </View>
      ) : null}
    </View>
  );
});

export default ModelViewer;

const styles = StyleSheet.create({
  root: { width: '100%', gap: spacing.sm },
  gap: { gap: spacing.md },
  wrap: {
    width: '100%', borderRadius: borderRadius.lg, borderWidth: 1, overflow: 'hidden',
    position: 'relative',
  },
  center: {
    position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, alignItems: 'center',
    justifyContent: 'center', padding: spacing.lg, gap: spacing.sm,
  },
  msg: { fontSize: 18, lineHeight: 26, textAlign: 'center', fontWeight: '600' },
  small: { fontSize: 16, lineHeight: 23 },
  label: { fontSize: 17, fontWeight: '700', marginBottom: spacing.xs },
  barTrack: { width: '80%', maxWidth: 360, height: 12, borderRadius: 6, overflow: 'hidden' },
  barFill: { height: 12, borderRadius: 6 },
  rowWrap: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  btn: {
    minHeight: 52, paddingHorizontal: spacing.sm, borderRadius: 14, borderWidth: 2,
    alignItems: 'center', justifyContent: 'center',
  },
  btnText: { fontSize: 16, fontWeight: '700', textAlign: 'center' },
  tapCard: { borderWidth: 2, borderRadius: 14, padding: spacing.md, minHeight: 52, justifyContent: 'center' },
  tapText: { fontSize: 18, fontWeight: '700' },
  legendRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, minHeight: 36 },
  swatch: { width: 24, height: 24, borderRadius: 6, borderWidth: 1 },
  legendText: { fontSize: 16, lineHeight: 22, flex: 1 },
  moreBtn: { minHeight: 48, justifyContent: 'center', alignSelf: 'flex-start' },
  moreText: { fontSize: 16, fontWeight: '700', textDecorationLine: 'underline' },
});
