import React, {
  forwardRef, useCallback, useEffect, useImperativeHandle, useRef, useState,
} from 'react';
import { View, Text, Pressable, ActivityIndicator, StyleSheet } from 'react-native';
import { Plus, Minus, Maximize2 } from 'lucide-react-native';
import { useTheme } from '../context/ThemeContext';
import { planToolsAPI } from '../utils/api';
import { sortLevels } from '../utils/planTools';
import { spacing, borderRadius } from '../styles/theme';

/**
 * THE 3D MODEL, ON THE WEB. Orbit (drag), zoom (wheel, pinch or the buttons),
 * a level filter, and a tap on an element to read what it says about itself.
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
 * Props
 *   url        the track's model file address (relative, from plan-model3d)
 *   level      the level to show, or null for all
 *   height     the viewer's height in points (default 420)
 *   onLoaded   ({ levels, meshes }) once the model is on screen
 *   onPick     (info | null) a tap on an element: { kind, sheet, level, status, ... }
 *   onFail     (error) the file could not be fetched or read
 *
 * Ref: resetView(), zoom(factor)
 */

const TAP_SLOP_PX = 6;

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

const ModelViewer = forwardRef(function ModelViewer({ url, level, height = 420, onLoaded, onPick, onFail }, ref) {
  const { colors, isDark } = useTheme();
  const hostRef = useRef(null);
  const ctlRef = useRef(null);
  const cbRef = useRef({});
  cbRef.current = { onLoaded, onPick, onFail };
  // The level is read when the model finishes loading, so a filter chosen
  // while it downloads is applied the moment it is on screen.
  const wantedLevelRef = useRef(level);
  wantedLevelRef.current = level;
  const themeRef = useRef({});
  themeRef.current = { bg: colors.background.start, hi: colors.primary };
  const [phase, setPhase] = useState('loading');     // loading | ready | error
  const [pct, setPct] = useState(null);
  const [errorText, setErrorText] = useState('');

  useImperativeHandle(ref, () => ({
    resetView: () => ctlRef.current && ctlRef.current.fit(),
    zoom: (f) => ctlRef.current && ctlRef.current.zoom(f),
  }), []);

  useEffect(() => {
    let disposed = false;
    let ctl = null;
    setPhase('loading');
    setPct(null);

    const fail = (text, err) => {
      if (disposed) return;
      setErrorText(text);
      setPhase('error');
      if (cbRef.current.onFail) cbRef.current.onFail(err || new Error(text));
    };

    (async () => {
      if (!webglOk()) {
        fail('This browser cannot draw 3D. Open the model in a current Chrome, Edge, Safari or Firefox.');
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
        fail('The 3D viewer could not be loaded. Check the connection and try again.', e);
        return;
      }
      if (disposed) return;
      try {
        bytes = await planToolsAPI.modelFile(url, (ev) => {
          if (!disposed && ev && ev.total) setPct(Math.round((100 * ev.loaded) / ev.total));
        });
      } catch (e) {
        if (disposed) return;
        const status = e && e.response && e.response.status;
        fail(status === 404 ? 'The model file is not available yet.' : 'The model file could not be downloaded.', e);
        return;
      }
      if (disposed) return;
      let gltf;
      try {
        gltf = await new Promise((resolve, reject) => {
          new GLTFLoader().parse(bytes, '', resolve, reject);
        });
      } catch (e) {
        fail('The model file could not be read.', e);
        return;
      }
      if (disposed || !hostRef.current) return;

      // ── the scene ──────────────────────────────────────────────────────
      const host = hostRef.current;
      const renderer = new THREE.WebGLRenderer({ antialias: true });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      const dom = renderer.domElement;
      dom.style.display = 'block';
      dom.style.width = '100%';
      dom.style.height = '100%';
      dom.setAttribute('data-testid', 'model-canvas');
      host.appendChild(dom);

      const scene = new THREE.Scene();
      scene.background = new THREE.Color(themeRef.current.bg);
      scene.add(new THREE.HemisphereLight(0xffffff, 0x8899aa, 1.1));
      const sun = new THREE.DirectionalLight(0xffffff, 1.4);
      sun.position.set(1, 2, 1.5);
      scene.add(sun);
      const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 1000);
      const controls = new OrbitControls(camera, dom);
      controls.enableDamping = false;
      scene.add(gltf.scene);

      const meshes = [];
      gltf.scene.traverse((o) => {
        if (!o.isMesh) return;
        const x = extrasOf(o);
        o.userData.__lvl = x.level == null ? null : String(x.level);
        meshes.push(o);
      });
      const levels = sortLevels(new Set(meshes.map((m) => m.userData.__lvl).filter((l) => l != null)));

      let visible = meshes.slice();
      let wanted = null;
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

      const fit = () => {
        const box = new THREE.Box3();
        for (const m of visible) box.expandByObject(m);
        if (box.isEmpty()) { requestRender(); return; }
        const c = box.getCenter(new THREE.Vector3());
        const s = box.getSize(new THREE.Vector3());
        const r = Math.max(s.x, s.y, s.z, 1e-3) / 2;
        const dist = (r / Math.tan((camera.fov * Math.PI) / 360)) * 1.35;
        camera.near = Math.max(dist / 1000, 1e-3);
        camera.far = dist * 20 + r * 4;
        camera.updateProjectionMatrix();
        camera.position.copy(c).add(new THREE.Vector3(0.9, 0.7, 1).normalize().multiplyScalar(dist));
        controls.target.copy(c);
        controls.update();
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
        if (!hit) { requestRender(); if (cbRef.current.onPick) cbRef.current.onPick(null); return; }
        picked = { mesh: hit.object, material: hit.object.material };
        hit.object.material = hiMat;
        hit.object.renderOrder = 999;
        requestRender();
        if (cbRef.current.onPick) cbRef.current.onPick({ ...extrasOf(hit.object) });
      };
      dom.addEventListener('pointerdown', onDown);
      dom.addEventListener('pointerup', onUp);

      ctl = {
        fit,
        zoom: (f) => {
          const off = camera.position.clone().sub(controls.target).multiplyScalar(f);
          camera.position.copy(controls.target).add(off);
          controls.update();
          requestRender();
        },
        setLevel: (lv) => {
          wanted = lv || null;
          visible = [];
          for (const m of meshes) {
            const on = wanted == null || m.userData.__lvl === wanted;
            m.visible = on;
            if (on) visible.push(m);
          }
          if (picked && !picked.mesh.visible) { unpick(); if (cbRef.current.onPick) cbRef.current.onPick(null); }
          fit();
        },
        setTheme: (bg, hi) => {
          scene.background = new THREE.Color(bg);
          hiMat.color = new THREE.Color(hi);
          requestRender();
        },
        dispose: () => {
          if (frame) cancelAnimationFrame(frame);
          frame = 0;
          if (ro) ro.disconnect();
          dom.removeEventListener('pointerdown', onDown);
          dom.removeEventListener('pointerup', onUp);
          controls.dispose();
          unpick();
          const seen = new Set();
          for (const m of meshes) {
            if (m.geometry) m.geometry.dispose();
            const mats = Array.isArray(m.material) ? m.material : [m.material];
            for (const mt of mats) if (mt && !seen.has(mt)) { seen.add(mt); mt.dispose(); }
          }
          hiMat.dispose();
          renderer.dispose();
          if (dom.parentNode) dom.parentNode.removeChild(dom);
        },
      };
      ctlRef.current = ctl;
      if (wantedLevelRef.current) ctl.setLevel(wantedLevelRef.current); else fit();
      setPhase('ready');
      if (cbRef.current.onLoaded) cbRef.current.onLoaded({ levels, meshes: meshes.length });
    })();

    return () => {
      disposed = true;
      if (ctl) ctl.dispose();
      ctlRef.current = null;
    };
  }, [url]);

  useEffect(() => {
    if (ctlRef.current) ctlRef.current.setLevel(level);
  }, [level]);
  useEffect(() => {
    if (ctlRef.current) ctlRef.current.setTheme(colors.background.start, colors.primary);
  }, [isDark, colors.background.start, colors.primary]);

  const zoomIn = useCallback(() => ctlRef.current && ctlRef.current.zoom(0.75), []);
  const zoomOut = useCallback(() => ctlRef.current && ctlRef.current.zoom(1.33), []);
  const reset = useCallback(() => ctlRef.current && ctlRef.current.fit(), []);

  const btn = [styles.btn, { backgroundColor: colors.glass.background, borderColor: colors.glass.border }];
  return (
    <View style={[styles.wrap, { height, backgroundColor: colors.background.start, borderColor: colors.glass.border }]}>
      {React.createElement('div', {
        ref: hostRef,
        style: { position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, touchAction: 'none' },
      })}
      {phase === 'loading' && (
        <View style={styles.center} pointerEvents="none">
          <ActivityIndicator color={colors.primary} />
          <Text style={[styles.msg, { color: colors.text.secondary }]}>
            {pct == null ? 'Loading the 3D viewer and model...' : `Loading the model... ${pct}%`}
          </Text>
        </View>
      )}
      {phase === 'error' && (
        <View style={styles.center}>
          <Text style={[styles.msg, { color: colors.text.primary }]}>{errorText}</Text>
        </View>
      )}
      {phase === 'ready' && (
        <View style={styles.tools}>
          <Pressable style={btn} onPress={zoomIn} accessibilityRole="button" accessibilityLabel="Zoom in">
            <Plus size={20} color={colors.text.primary} />
          </Pressable>
          <Pressable style={btn} onPress={zoomOut} accessibilityRole="button" accessibilityLabel="Zoom out">
            <Minus size={20} color={colors.text.primary} />
          </Pressable>
          <Pressable style={btn} onPress={reset} accessibilityRole="button" accessibilityLabel="Reset the view">
            <Maximize2 size={18} color={colors.text.primary} />
          </Pressable>
        </View>
      )}
    </View>
  );
});

export default ModelViewer;

const styles = StyleSheet.create({
  wrap: {
    width: '100%', height: 420, borderRadius: borderRadius.lg, borderWidth: 1, overflow: 'hidden',
    position: 'relative',
  },
  center: {
    position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, alignItems: 'center',
    justifyContent: 'center', padding: spacing.lg, gap: spacing.sm,
  },
  msg: { fontSize: 14, lineHeight: 20, textAlign: 'center' },
  tools: { position: 'absolute', right: spacing.sm, top: spacing.sm, gap: spacing.xs },
  btn: {
    width: 44, height: 44, borderRadius: 22, borderWidth: 1, alignItems: 'center',
    justifyContent: 'center',
  },
});
