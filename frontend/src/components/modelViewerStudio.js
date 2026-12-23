/**
 * THE STUDIO: how the 3D building is lit, printed and photographed. The 3D library is handed in (it is loaded on demand by the
 * viewer), so this file adds nothing to the app's own bundle.
 *
 * The picture is an architect's card model on a table:
 *   the board    each floor stands on a thin card board. Where the floor's own plan drawing is PROVEN to line up with the model
 *                (the server's word: lib/plan_floor_picture.py), the drawing is printed on the board, faint and clean.
 *   the walls    warm card with dark cut tops. They can be cut low, the way a cut-away model is, so every room can be looked into.
 *   the light    one lamp from the upper left with real shadows, and soft contact shadows where a part meets the board.
 *
 * WHAT IT COSTS. Shadows are drawn when something moved, never while the picture is only being turned: turning costs the
 * same few draw calls a floor as before. The contact shadows are made once a floor, the first time it is looked at. The plan
 * picture is one byte a dot on the graphics card.
 */

export const BOARD_T = 0.55;          // the board under a floor, in feet: a presentation board, not the building's slab
export const BOARD_MARGIN = 1.6;      // the board reaches this far past the parts, in feet
const SHADOW_DOTS = 2048;
const CONTACT_DOTS = 512;

/** The room the model stands in, by theme. `page` is CSS (it costs the graphics card nothing). */
export const STUDIO = {
  light: {
    page: 'radial-gradient(115% 95% at 50% 40%, #EEEAE1 0%, #E2DCD0 50%, #CBC4B5 100%)', solid: '#E2DCD0',
    board: '#FFFEFA', ink: '#2E3B48', inkSide: 0.66, inkTop: 0.88, sky: 0xffffff, ground: 0xc4beb4, hemi: 1.55, sun: 1.75, sunColor: 0xfff9ef, shadow: 0.3, contact: 0.5,
    tag: '#FFFFFF', tagInk: '#1B2630', tagLine: 'rgba(36, 55, 70, 0.42)', hi: '#1F6FEB',
  },
  dark: {
    page: 'radial-gradient(120% 95% at 50% 40%, #34485A 0%, #213240 46%, #131E27 100%)', solid: '#213240',
    board: '#EDEAE3', ink: '#2B3742', inkSide: 0.62, inkTop: 0.86, sky: 0xf4f1ea, ground: 0x6f7780, hemi: 1.45, sun: 1.95, sunColor: 0xfff5e6, shadow: 0.5, contact: 0.5,
    tag: '#131E27', tagInk: '#ECEDE9', tagLine: 'rgba(236, 237, 233, 0.5)', hi: '#2F81F7',
  },
};

export function makeStudio(THREE, renderer, scene, slots) {
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.shadowMap.autoUpdate = false;

  const hemi = new THREE.HemisphereLight(0xffffff, 0xffffff, 1);
  const sun = new THREE.DirectionalLight(0xffffff, 1);
  sun.castShadow = true;
  sun.shadow.mapSize.set(SHADOW_DOTS, SHADOW_DOTS);
  sun.shadow.normalBias = 0.12;
  sun.shadow.bias = -0.0006;
  sun.shadow.radius = 5;
  scene.add(hemi, sun, sun.target);
  const SUN = new THREE.Vector3(-0.62, 1.2, 0.74).normalize();

  // One set of numbers a floor, shared by everything painted on it: how high its walls are cut, and where its floor line is.
  const uni = [];
  for (let i = 0; i < slots; i++) uni.push({ uCut: { value: 1e6 }, uBase: { value: 0 } });
  const uTheme = { ink: { value: new THREE.Color() }, inkOn: { value: 0.6 }, contact: { value: 0.4 } };

  const cutVertex = (sh, slot) => {
    sh.uniforms.uCut = uni[slot].uCut;
    sh.uniforms.uBase = uni[slot].uBase;
    sh.vertexShader = sh.vertexShader
      .replace('#include <common>', '#include <common>\nuniform float uCut;\nuniform float uBase;\nvarying float vHigh;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\ntransformed.y = min(transformed.y, uCut);\nvHigh = transformed.y - uBase;');
  };
  /** Cut low with its floor, and (unless `flat`) a little darker where it meets the board. */
  const dress = (mt, slot, flat = false) => {
    mt.onBeforeCompile = (sh) => {
      cutVertex(sh, slot);
      if (flat) return;
      sh.fragmentShader = sh.fragmentShader
        .replace('#include <common>', '#include <common>\nvarying float vHigh;')
        .replace('#include <color_fragment>', '#include <color_fragment>\ndiffuseColor.rgb *= 1.0 - 0.3 * exp(-max(vHigh, 0.0) * 0.75);');
    };
    mt.customProgramCacheKey = () => (flat ? 'mv-flat' : 'mv-card');
    return mt;
  };
  const depth = [];
  const depthFor = (slot) => {
    if (!depth[slot]) {
      const d = new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking });
      d.onBeforeCompile = (sh) => cutVertex(sh, slot);
      d.customProgramCacheKey = () => 'mv-depth';
      depth[slot] = d;
    }
    return depth[slot];
  };

  // ── the table: only a shadow is drawn on it, so the page's own background shows through ──────────────────────────────
  const plane = new THREE.PlaneGeometry(1, 1);
  const tableMat = new THREE.ShadowMaterial({ transparent: true, opacity: 0.3, depthWrite: false });
  const table = new THREE.Mesh(plane, tableMat);
  table.rotation.x = -Math.PI / 2;
  table.receiveShadow = true;
  table.renderOrder = -3;
  scene.add(table);
  // the soft dark halo where the board rests on the table
  const haloMat = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false,
    uniforms: { uHalf: { value: new THREE.Vector2(1, 1) }, uSoft: { value: 10 }, uDark: { value: 0.3 } },
    vertexShader: 'varying vec2 vP; void main(){ vP = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
    fragmentShader: 'varying vec2 vP; uniform vec2 uHalf; uniform float uSoft; uniform float uDark;'
      + 'void main(){ vec2 p = vP * 2.0 * (uHalf + 3.0 * uSoft); vec2 d = abs(p) - uHalf; float o = length(max(d, 0.0)) + min(max(d.x, d.y), 0.0);'
      + ' gl_FragColor = vec4(0.05, 0.04, 0.03, uDark * exp(-pow(max(o, 0.0) / uSoft, 1.15) * 1.6)); }',
  });
  const halo = new THREE.Mesh(plane, haloMat);
  halo.rotation.x = -Math.PI / 2;
  halo.renderOrder = -4;
  scene.add(halo);

  // ── the boards ───────────────────────────────────────────────────────────────────────────────────────────────────────
  const white = new THREE.DataTexture(new Uint8Array([0, 0, 0, 255]), 1, 1);
  white.needsUpdate = true;
  const boards = [];
  /** The board under a floor: `r` = { x0, z0, x1, z1 } in feet, its top at `y`. */
  const makeBoard = (slot, r, y) => {
    const w = r.x1 - r.x0; const d = r.z1 - r.z0;
    const u = { uInk: { value: white }, uInkOn: { value: 0 }, uPlan: { value: new THREE.Vector4(r.x0, r.z0, w, d) }, uSoftMap: { value: white }, uSoftOn: { value: 0 }, uRect: { value: new THREE.Vector4(r.x0, r.z0, w, d) } };
    const top = new THREE.MeshLambertMaterial({ color: 0xffffff });
    top.onBeforeCompile = (sh) => {
      Object.assign(sh.uniforms, u, { uInkColor: uTheme.ink, uInkStrength: uTheme.inkOn, uContact: uTheme.contact });
      sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec2 vFt;')
        .replace('#include <begin_vertex>', '#include <begin_vertex>\nvFt = (modelMatrix * vec4(position, 1.0)).xz;');
      sh.fragmentShader = sh.fragmentShader
        .replace('#include <common>', '#include <common>\nvarying vec2 vFt; uniform sampler2D uInk; uniform float uInkOn; uniform vec4 uPlan; uniform sampler2D uSoftMap; uniform float uSoftOn; uniform vec4 uRect; uniform vec3 uInkColor; uniform float uInkStrength; uniform float uContact;')
        .replace('#include <color_fragment>', '#include <color_fragment>\n'
          + 'vec2 pq = (vFt - uPlan.xy) / uPlan.zw; vec2 inb = step(vec2(0.0), pq) * step(pq, vec2(1.0));\n'
          + 'float ink = (1.0 - texture2D(uInk, pq).r); ink = pow(ink, 0.62) * uInkOn * inb.x * inb.y;\n'
          + 'vec2 rq = (vFt - uRect.xy) / uRect.zw; vec4 soft = texture2D(uSoftMap, rq) * uSoftOn;\n'
          + 'diffuseColor.rgb = mix(diffuseColor.rgb, uInkColor, ink * uInkStrength);\n'
          + 'diffuseColor.rgb *= 1.0 - uContact * clamp(soft.r * 0.75 + soft.g * 0.85, 0.0, 1.0);');
    };
    top.customProgramCacheKey = () => 'mv-board';
    const side = new THREE.MeshLambertMaterial({ color: 0xffffff });
    const g = new THREE.BoxGeometry(w, BOARD_T, d);
    const mesh = new THREE.Mesh(g, [side, side, top, side, side, side]);
    mesh.position.set((r.x0 + r.x1) / 2, y - BOARD_T / 2, (r.z0 + r.z1) / 2);
    mesh.receiveShadow = true;
    mesh.castShadow = true;
    mesh.renderOrder = -2;
    mesh.userData.__board = true;
    const b = { mesh, top, side, u, r, y, soft: null };
    boards[slot] = b;
    return b;
  };

  // ── the contact shadows: the floor's parts seen from above, blurred, once ─────────────────────────────────────────────
  let bake = null;
  const makeSoft = (slot, group) => {
    const b = boards[slot];
    if (!b || b.soft) return false;
    const w = b.r.x1 - b.r.x0; const d = b.r.z1 - b.r.z0;
    const k = CONTACT_DOTS / Math.max(w, d);
    const W = Math.max(8, Math.round(w * k)); const H = Math.max(8, Math.round(d * k));
    if (!bake) {
      const cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 10);
      const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.ShaderMaterial({
        depthTest: false, depthWrite: false,
        uniforms: { t: { value: null }, s: { value: new THREE.Vector2() }, keep: { value: 0 } },
        vertexShader: 'varying vec2 v; void main(){ v = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }',
        // r is blurred tight, g wide; both start as the same silhouette
        fragmentShader: 'varying vec2 v; uniform sampler2D t; uniform vec2 s; void main(){ float a = 0.0; float b = 0.0; float n = 0.0;'
          + ' for (int i = -10; i <= 10; i++) { float f = float(i) / 10.0; float w = exp(-f * f * 3.5); a += texture2D(t, v + s * f * 0.28).r * w; b += texture2D(t, v + s * f).g * w; n += w; }'
          + ' gl_FragColor = vec4(a / n, b / n, 0.0, 1.0); }',
      }));
      const qs = new THREE.Scene(); qs.add(quad);
      bake = { cam, quad, qs, black: new THREE.MeshBasicMaterial({ color: 0xffffff, side: THREE.DoubleSide }), over: new THREE.Scene() };
    }
    const opt = { depthBuffer: false, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter };
    const A = new THREE.WebGLRenderTarget(W, H, opt); const B = new THREE.WebGLRenderTarget(W, H, opt);
    const { cam } = bake;
    cam.left = -w / 2; cam.right = w / 2; cam.top = d / 2; cam.bottom = -d / 2; cam.near = 0; cam.far = 400;
    cam.position.set((b.r.x0 + b.r.x1) / 2, group.position.y + b.y + 200, (b.r.z0 + b.r.z1) / 2);
    cam.up.set(0, 0, -1); cam.lookAt(cam.position.x, group.position.y + b.y, cam.position.z);
    cam.updateProjectionMatrix();
    const hidden = [];
    group.traverse((o) => { if (o.isMesh && (o.userData.__board || o.userData.__flat || o.userData.__soft === false) && o.visible) { o.visible = false; hidden.push(o); } });
    const vis = group.visible; const par = group.parent;
    group.visible = true;
    const was = { t: renderer.getRenderTarget(), a: renderer.getClearAlpha(), c: renderer.getClearColor(new THREE.Color()), auto: renderer.shadowMap.needsUpdate };
    renderer.shadowMap.needsUpdate = false;
    renderer.setClearColor(0x000000, 1);
    bake.over.overrideMaterial = bake.black;
    bake.over.add(group);
    renderer.setRenderTarget(A); renderer.clear(); renderer.render(bake.over, cam);
    par.add(group);
    const q = bake.quad.material.uniforms;
    // the picture has v up, the floor's z runs down: handled by the texture's own coordinates below
    for (let pass = 0; pass < 2; pass++) {
      const wide = pass === 0 ? 5.5 : 2.6;                          // feet
      q.t.value = A.texture; q.s.value.set(wide / w, 0); renderer.setRenderTarget(B); renderer.render(bake.qs, cam);
      q.t.value = B.texture; q.s.value.set(0, wide / d); renderer.setRenderTarget(A); renderer.render(bake.qs, cam);
    }
    renderer.setRenderTarget(was.t); renderer.setClearColor(was.c, was.a); renderer.shadowMap.needsUpdate = was.auto;
    group.visible = vis;
    for (const o of hidden) o.visible = true;
    B.dispose();
    b.soft = A;
    // z grows down the picture and v grows up it: the rectangle is given upside down
    b.u.uRect.value.set(b.r.x0, b.r.z1, w, -d);
    b.u.uSoftMap.value = A.texture; b.u.uSoftOn.value = 1;
    return true;
  };

  // ── the plan drawing printed on a board ──────────────────────────────────────────────────────────────────────────────
  /** `bitmap` an ImageBitmap (top row = the sheet's top); `r` = the part of the floor it covers, in feet. */
  const planTexture = (bitmap) => {
    const t = new THREE.Texture(bitmap);
    t.format = THREE.RedFormat; t.type = THREE.UnsignedByteType; t.colorSpace = THREE.NoColorSpace;
    t.flipY = false; t.unpackAlignment = 1; t.generateMipmaps = true;
    t.minFilter = THREE.LinearMipmapLinearFilter; t.magFilter = THREE.LinearFilter;
    t.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
    t.needsUpdate = true;
    renderer.initTexture(t);                                        // onto the graphics card now, not in the middle of a turn
    return t;
  };
  const setPlan = (slot, tex, r) => {
    const b = boards[slot];
    if (!b) return;
    b.u.uInk.value = tex; b.u.uPlan.value.set(r.x0, r.z0, r.x1 - r.x0, r.z1 - r.z0); b.u.uInkOn.value = 1;
  };

  // ── where the lamp and the table stand ───────────────────────────────────────────────────────────────────────────────
  const c = new THREE.Vector3(); const s = new THREE.Vector3();
  /** `box` everything on show (at its place). The lamp's square is drawn tight round it, so the shadows stay crisp. */
  const aim = (box, tableY) => {
    box.getCenter(c); box.getSize(s);
    const r = s.length() / 2 + 1;
    sun.target.position.copy(c);
    sun.position.copy(c).addScaledVector(SUN, r * 2 + 40);
    const k = sun.shadow.camera;
    k.left = -r; k.right = r; k.top = r; k.bottom = -r; k.near = 1; k.far = r * 4 + 80;
    k.updateProjectionMatrix();
    sun.target.updateMatrixWorld();
    const big = Math.max(s.x, s.z);
    table.scale.set(big * 4, big * 4, 1);
    table.position.set(c.x, tableY, c.z);
    const soft = big * 0.055;
    haloMat.uniforms.uSoft.value = soft; haloMat.uniforms.uHalf.value.set(s.x / 2, s.z / 2);
    halo.scale.set(s.x + 6 * soft, s.z + 6 * soft, 1);
    halo.position.set(c.x, tableY - 0.02, c.z);
    renderer.shadowMap.needsUpdate = true;
  };

  const look = { t: STUDIO.light, strength: 1 };
  const setTheme = (t) => {
    look.t = t;
    hemi.color.set(t.sky); hemi.groundColor.set(t.ground); hemi.intensity = t.hemi;
    sun.color.set(t.sunColor); sun.intensity = t.sun;
    tableMat.opacity = t.shadow; haloMat.uniforms.uDark.value = t.shadow * 0.9;
    uTheme.ink.value.set(t.ink); uTheme.contact.value = t.contact;
    for (const b of boards) if (b) { b.top.color.set(t.board); b.side.color.set(t.board); }
    renderer.shadowMap.needsUpdate = true;
  };

  return {
    uni, dress, depthFor, makeBoard, boards, makeSoft, planTexture, setPlan, aim, setTheme, sun, table, halo,
    inkStrength: (v) => { uTheme.inkOn.value = v; },
    shadows: () => { renderer.shadowMap.needsUpdate = true; },
    dispose: () => {
      plane.dispose(); tableMat.dispose(); haloMat.dispose(); white.dispose();
      for (const d of depth) if (d) d.dispose();
      for (const b of boards) if (b) { b.mesh.geometry.dispose(); b.top.dispose(); b.side.dispose(); if (b.soft) b.soft.dispose(); }
      if (bake) { bake.quad.geometry.dispose(); bake.quad.material.dispose(); bake.black.dispose(); }
      if (sun.shadow.map) sun.shadow.map.dispose();
    },
  };
}
