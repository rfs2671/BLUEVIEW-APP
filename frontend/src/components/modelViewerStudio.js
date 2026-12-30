/**
 * THE STUDIO: how the 3D building is lit, printed and photographed. The 3D library is handed in (it is loaded on demand by the
 * viewer), so this file adds nothing to the app's own bundle.
 *
 * The picture is an architect's card model on a table by day, and the same model on a night drawing (light ink on dark paper):
 *   the board    each floor stands on a thin card board. Where the floor's own plan drawing is PROVEN to line up with the model
 *                (the server's word: lib/plan_floor_picture.py), the drawing is printed on the board, faint and clean.
 *   the walls    card with inked cut tops. They can be cut low, the way a cut-away model is, so every room can be looked into.
 *   the light    one lamp from the upper left with real shadows, and soft contact shadows where a part meets the board. Both
 *                are kept faint from straight above, where a shadow would read as something drawn.
 *
 * WHAT IT COSTS. A floor is three jobs for the graphics card: what is solid, what is see-through, and its board. Every colour is
 * a row in one small table of paints, so a change of theme, of colour or of what is lit changes the table and nothing else.
 * Shadows are drawn when something moved, never while the picture is only being turned. The contact shadows are made once a
 * floor, the first time it is looked at. The plan picture is one byte a dot on the graphics card.
 */

export const BOARD_T = 0.55;          // the board under a floor, in feet: a presentation board, not the building's slab
export const BOARD_MARGIN = 2.4;      // the board reaches this far past the parts, in feet
export const BAR_FT = 10;             // the scale bar on the board's front edge
export const BAR_Z = 0.9;             // how far in from that edge it lies
const SHADOW_DOTS = 2048;
const CONTACT_DOTS = 512;

/** The room the model stands in, by theme. `page` is CSS (it costs the graphics card nothing). `side`/`top`: seen from the side, from above. */
export const STUDIO = {
  light: {
    page: 'radial-gradient(115% 95% at 50% 40%, #F1EEE7 0%, #E4DFD5 52%, #CFC9BC 100%)', solid: '#E4DFD5',
    board: '#FFFEFA', ink: '#2E3B48', sky: 0xffffff, ground: 0xe4dfd6, hemi: 1.6, sun: 1.7, sunColor: 0xfff9ef, table: 0.26,
    side: { ink: 0.62, shade: 0.55, contact: 0.36 }, top: { ink: 0.8, shade: 0.24, contact: 0.18 },
    tag: '#FFFFFF', tagInk: '#1B2630', tagLine: '#51616E', hi: '#1F6FEB', hiInk: '#FFFFFF',
  },
  dark: {
    page: 'radial-gradient(120% 95% at 50% 40%, #1D3040 0%, #15232F 50%, #0E1820 100%)', solid: '#15232F',
    board: '#21394D', ink: '#B4D0E6', sky: 0xf2f6fa, ground: 0x8090a0, hemi: 1.7, sun: 1.6, sunColor: 0xffffff, table: 0.45,
    side: { ink: 0.5, shade: 0.6, contact: 0.42 }, top: { ink: 0.66, shade: 0.28, contact: 0.2 },
    tag: '#0E1820', tagInk: '#F0F5F9', tagLine: '#9DB6C8', hi: '#6FB1FF', hiInk: '#0E1820',
  },
};

export function makeStudio(THREE, renderer, scene, slots, paintCount) {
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

  // One set of numbers a floor, shared by everything painted on it: how high its walls are cut, where its floor line is, and
  // whether the pieces above the cut are there at all.
  const uni = [];
  for (let i = 0; i < slots; i++) uni.push({ uCut: { value: 1e6 }, uCutS: { value: 1e6 }, uBase: { value: 0 }, uHighOn: { value: 1 } });
  const uDot = { value: new THREE.Vector2() };                       // how thick the thinnest line is drawn: half its width, in feet, for one foot of distance: a line that lies, and one that goes up
  const uTheme = { ink: { value: new THREE.Color() }, inkOn: { value: 0.6 }, contact: { value: 0.4 }, dim: { value: 0 }, glow: { value: 0 }, lie: { value: 0 }, pale: { value: new THREE.Color() } };

  // ── the table of paints: one row for each kind of part, whatever floor it is on ───────────────────────────────────────
  // The table's length is part of the paint program, so it is the same for every building: a program made ahead fits (modelViewerStage.js).
  const PN = Math.max(48, Math.ceil(paintCount / 16) * 16);
  const rows = (n) => Array.from({ length: n }, () => new THREE.Vector4());
  const uSide = { value: rows(PN) }; const uTop = { value: rows(PN) }; const uWear = { value: rows(PN) };
  const mix = new THREE.Color();
  /** `list` one { side, top, opacity, front, striped, lit, ends } a paint number. `ends` 0 cut with the room walls, 1 cut with the structure, 2 drawn as it is, 3 not there. */
  const setPaints = (list) => {
    list.forEach((q, i) => {
      mix.set(q.side); uSide.value[i].set(mix.r, mix.g, mix.b, q.opacity);
      mix.set(q.top); uTop.value[i].set(mix.r, mix.g, mix.b, q.topOpacity == null ? q.opacity : q.topOpacity);
      uWear.value[i].set(q.lit ? 1 : 0, q.front || 0, q.striped ? 1 : 0, q.ends || 0);
    });
  };

  const cutVertex = (sh, slot, shadow = false) => {
    Object.assign(sh.uniforms, uni[slot], { uWear, uDot });
    sh.vertexShader = sh.vertexShader
      .replace('#include <common>', '#include <common>\nattribute vec4 aPaint; uniform float uCut; uniform float uCutS; uniform float uBase; uniform float uHighOn; uniform vec4 uWear[PN]; uniform vec2 uDot;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nint pn = int(aPaint.x + 0.5); float ends = uWear[pn].w;\n'
        + 'if (ends < 0.5) transformed.y = min(transformed.y, uCut); else if (ends < 1.5) transformed.y = min(transformed.y, uCutS);\n'
        + `if (${shadow ? 'aPaint.z > 0.5 || ' : ''}ends > 2.5 || (aPaint.y > 0.5 && ends < 1.5 && uHighOn < 0.5)) transformed = vec3(0.0, uBase, 0.0);\n`
        + (shadow ? '' : 'else if (aPaint.w > 0.5) transformed += normal * max(0.0, -(modelViewMatrix * vec4(transformed, 1.0)).z * (aPaint.z > 1.5 ? uDot.y : uDot.x) * (0.8 + min(aPaint.w, 24.0) * 0.03) - aPaint.w / 96.0);'));
  };
  /** The paint everything on a floor wears. Which row of the table is a number each dot of the shape carries. */
  const paintFor = (slot, solid) => {
    const mt = new THREE.MeshLambertMaterial({ color: 0xffffff, transparent: true, depthWrite: solid, side: solid ? THREE.FrontSide : THREE.DoubleSide });
    mt.defines = { PN };
    mt.onBeforeCompile = (sh) => {
      cutVertex(sh, slot);
      Object.assign(sh.uniforms, { uSide, uTop, uDim: uTheme.dim, uGlow: uTheme.glow, uPale: uTheme.pale, uLie: uTheme.lie });
      sh.vertexShader = sh.vertexShader
        .replace('#include <common>', '#include <common>\nuniform vec4 uSide[PN]; uniform vec4 uTop[PN]; varying vec4 vPaint; varying vec4 vBand; varying vec2 vWear; varying vec3 vAt;')
        .replace('#include <project_vertex>', 'vPaint = vec4(normal.y > 0.5 && uWear[pn].z < 0.5 ? uTop[pn].rgb : uSide[pn].rgb, abs(normal.y) > 0.5 ? uTop[pn].a : uSide[pn].a);\nvBand = vec4(uTop[pn].rgb, aPaint.z);\nvWear = uWear[pn].xz;\nvAt = vec3(transformed.x, transformed.y - uBase, transformed.z);\n'
          + '#include <project_vertex>\ngl_Position.z -= uWear[pn].y * 0.00002 * gl_Position.w;');
      sh.fragmentShader = sh.fragmentShader
        .replace('#include <common>', '#include <common>\nuniform float uDim; uniform float uGlow; uniform float uLie; uniform vec3 uPale; varying vec4 vPaint; varying vec4 vBand; varying vec2 vWear; varying vec3 vAt;')
        .replace('#include <color_fragment>', '#include <color_fragment>\ndiffuseColor *= vPaint;\n'
          + (solid ? 'if (vBand.w > 0.5 && vBand.w < 1.5) diffuseColor.rgb = mix(diffuseColor.rgb, uPale, uLie * (1.0 - vWear.x));\n'
            + 'if (vBand.w < 0.5) diffuseColor.rgb *= 1.0 - 0.28 * exp(-max(vAt.y, 0.0) * 0.75);\n'
            // a banded line: its two colours in turn along it, evened out where the picture is too small to show them
            + 'if (vWear.y > 0.5) { float q = (vAt.x + vAt.z * 0.77 + vAt.y * 0.9) * 0.55; float w = max(fwidth(q), 1e-4); float s = abs(fract(q) - 0.5) * 2.0; diffuseColor.rgb = mix(diffuseColor.rgb, vBand.rgb, mix(smoothstep(0.62 - w, 0.62 + w, s), 0.3, clamp(w * 1.4 - 0.5, 0.0, 1.0))); }\n'
            : 'if (vWear.y > 0.5) { float q = (vAt.x + vAt.z) * 0.7; float w = max(fwidth(q), 1e-4); float s = abs(fract(q) - 0.5) * 2.0; diffuseColor.a *= mix(0.42, 1.0, mix(smoothstep(0.5 - w, 0.5 + w, s), 0.5, clamp(w * 1.4 - 0.4, 0.0, 1.0))); }\n')
          + 'float away = uDim * (1.0 - vWear.x);\ndiffuseColor.rgb = mix(diffuseColor.rgb, uPale, away * 0.84);\n' + (solid ? '' : 'diffuseColor.a *= 1.0 - 0.8 * away;\n'))
        .replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\ntotalEmissiveRadiance += vPaint.rgb * vWear.x * uGlow;');
    };
    mt.customProgramCacheKey = () => (solid ? 'mv-solid' : 'mv-clear');
    return mt;
  };
  const depth = [];
  const depthFor = (slot) => {
    if (!depth[slot]) {
      const d = new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking });
      d.defines = { ...(d.defines || {}), PN };
      d.onBeforeCompile = (sh) => cutVertex(sh, slot, true);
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
    const u = { uInk: { value: white }, uInkOn: { value: 0 }, uPlan: { value: new THREE.Vector4(r.x0, r.z0, w, d) }, uSoftMap: { value: white }, uSoftOn: { value: 0 }, uRect: { value: new THREE.Vector4(r.x0, r.z0, w, d) }, uBar: { value: new THREE.Vector4(r.x0 + 1, r.z1 - BAR_Z, BAR_FT, 0.24) } };
    const mt = new THREE.MeshLambertMaterial({ color: 0xffffff, transparent: true });
    mt.onBeforeCompile = (sh) => {
      Object.assign(sh.uniforms, u, { uInkColor: uTheme.ink, uInkStrength: uTheme.inkOn, uContact: uTheme.contact });
      sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec2 vFt; varying float vUp;')
        .replace('#include <begin_vertex>', '#include <begin_vertex>\nvFt = (modelMatrix * vec4(position, 1.0)).xz; vUp = step(0.5, normal.y);');
      sh.fragmentShader = sh.fragmentShader
        .replace('#include <common>', '#include <common>\nvarying vec2 vFt; varying float vUp; uniform sampler2D uInk; uniform float uInkOn; uniform vec4 uPlan; uniform sampler2D uSoftMap; uniform float uSoftOn; uniform vec4 uRect; uniform vec4 uBar; uniform vec3 uInkColor; uniform float uInkStrength; uniform float uContact;')
        .replace('#include <color_fragment>', '#include <color_fragment>\n'
          + 'if (vUp > 0.5) {\n'
          + 'vec2 pq = (vFt - uPlan.xy) / uPlan.zw; vec2 inb = step(vec2(0.0), pq) * step(pq, vec2(1.0));\n'
          + 'float ink = (1.0 - texture2D(uInk, pq).r); ink = pow(ink, 0.62) * uInkOn * inb.x * inb.y;\n'
          + 'vec2 rq = (vFt - uRect.xy) / uRect.zw; vec4 soft = texture2D(uSoftMap, rq) * uSoftOn;\n'
          + 'diffuseColor.rgb = mix(diffuseColor.rgb, uInkColor, ink * uInkStrength);\n'
          + 'diffuseColor.rgb *= 1.0 - uContact * clamp(soft.r * 0.75 + soft.g * 0.85, 0.0, 1.0);\n'
          // the ten-foot bar along the front edge: a line with a tick at each end
          + 'vec2 q = vFt - uBar.xy; float on = step(0.0, q.x) * step(q.x, uBar.z); float line = on * step(abs(q.y), uBar.w * 0.5);\n'
          + 'float tick = step(abs(q.y), uBar.w * 2.2) * max(on * step(q.x, uBar.w), on * step(uBar.z - uBar.w, q.x));\n'
          + 'diffuseColor.rgb = mix(diffuseColor.rgb, uInkColor, max(line, tick) * 0.9);\n}');
    };
    mt.customProgramCacheKey = () => 'mv-board';
    const g = new THREE.BoxGeometry(w, BOARD_T, d);
    g.clearGroups();                                               // one paint for the whole board, so it is one job and not six
    const mesh = new THREE.Mesh(g, mt);
    mesh.position.set((r.x0 + r.x1) / 2, y - BOARD_T / 2, (r.z0 + r.z1) / 2);
    mesh.receiveShadow = true;
    mesh.castShadow = true;
    mesh.renderOrder = -2;
    mesh.userData.__board = true;
    mt.color.set(look.t.board);
    const b = { mesh, mt, u, r, y, soft: null };
    boards[slot] = b;
    return b;
  };

  // ── the contact shadows: the floor's parts seen from above, blurred, once ─────────────────────────────────────────────
  let bake = null;
  const bakeTools = () => {
    if (bake) return bake;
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
    bake = { cam, quad, qs, black: new THREE.ShaderMaterial({ side: THREE.DoubleSide,      // what stands on the floor; the piece over a door does not
      vertexShader: 'attribute vec4 aPaint; void main(){ gl_Position = aPaint.y > 0.5 || aPaint.z > 0.5 ? vec4(2.0, 2.0, 2.0, 1.0) : projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: 'void main(){ gl_FragColor = vec4(1.0); }' }), over: new THREE.Scene() };
    return bake;
  };
  const makeSoft = (slot, group) => {
    const b = boards[slot];
    if (!b || b.soft) return false;
    const w = b.r.x1 - b.r.x0; const d = b.r.z1 - b.r.z0;
    const k = CONTACT_DOTS / Math.max(w, d);
    const W = Math.max(8, Math.round(w * k)); const H = Math.max(8, Math.round(d * k));
    bakeTools();
    const opt = { depthBuffer: false, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter };
    const A = new THREE.WebGLRenderTarget(W, H, opt); const B = new THREE.WebGLRenderTarget(W, H, opt);
    const { cam } = bake;
    cam.left = -w / 2; cam.right = w / 2; cam.top = d / 2; cam.bottom = -d / 2; cam.near = 0; cam.far = 400;
    cam.position.set((b.r.x0 + b.r.x1) / 2, group.position.y + b.y + 200, (b.r.z0 + b.r.z1) / 2);
    cam.up.set(0, 0, -1); cam.lookAt(cam.position.x, group.position.y + b.y, cam.position.z);
    cam.updateProjectionMatrix();
    const hidden = [];
    group.traverse((o) => { if (o.isMesh && !o.userData.__solid && o.visible) { o.visible = false; hidden.push(o); } });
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

  // ── every paint program, asked for at once ───────────────────────────────────────────────────────────────────────────
  const spare = [];
  /** Asks for every program a picture needs without waiting for any: what is in `scene`, and what makes the shadows. */
  const prepare = (scene, camera, more = []) => {
    renderer.compile(scene, camera);
    const x = new THREE.Scene(); for (const m of more) x.add(new THREE.Mesh(plane, m));
    if (more.length) renderer.compile(x, camera, scene);
    const { quad, black, cam } = bakeTools();
    const rt = new THREE.WebGLRenderTarget(4, 4); const s = new THREE.Scene();
    s.add(new THREE.Mesh(plane, black), new THREE.Mesh(plane, quad.material), new THREE.Mesh(plane, depthFor(0)));
    const was = renderer.getRenderTarget();
    renderer.setRenderTarget(rt); renderer.compile(s, cam);
    // What draws the shadows, just as the first picture will ask for it: the far sides, with the sun of the scene. Made then, it held that picture up.
    const plain = new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking }); const own = depthFor(0); const side = own.side;
    plain.side = THREE.BackSide; own.side = THREE.BackSide;
    const sh = new THREE.Scene(); sh.add(new THREE.Mesh(plane, plain), new THREE.Mesh(plane, own));
    renderer.compile(sh, camera, scene); own.side = side;
    renderer.setRenderTarget(was);
    spare.push(rt);
  };
  const prepared = () => renderer.info.programs.every((p) => p.isReady());

  // ── the plan drawing printed on a board ──────────────────────────────────────────────────────────────────────────────
  /** `bitmap` an ImageBitmap (top row = the sheet's top); `r` = the part of the floor it covers, in feet. */
  /** The ground the boards cover grew (`r`): this board gets its new size. Its soft shadows are made again when it is next shown. */
  const growBoard = (slot, r) => {
    const b = boards[slot];
    if (!b) return;
    const w = r.x1 - r.x0; const d = r.z1 - r.z0;
    b.mesh.geometry.dispose();
    b.mesh.geometry = new THREE.BoxGeometry(w, BOARD_T, d);
    b.mesh.geometry.clearGroups();
    b.mesh.position.set((r.x0 + r.x1) / 2, b.y - BOARD_T / 2, (r.z0 + r.z1) / 2);
    b.r = r;
    b.u.uBar.value.set(r.x0 + 1, r.z1 - BAR_Z, BAR_FT, 0.24);
    if (b.soft) { b.soft.dispose(); b.soft = null; b.u.uSoftOn.value = 0; }
  };
  const dropShadow = () => { if (sun.shadow.map) { sun.shadow.map.dispose(); sun.shadow.map = null; } };
  /** The drawing on the graphics card, one byte a dot. `px` the piece of the picture that is wanted: it goes there straight from the picture, with no copy between. */
  const planTexture = (bitmap, px) => {
    const [x0, y0, x1, y1] = px || [0, 0, bitmap.width, bitmap.height];
    const t = new THREE.DataTexture(null, x1 - x0, y1 - y0, THREE.RedFormat, THREE.UnsignedByteType);
    t.source.dataReady = false;                                     // its room is made first, and filled from the picture below
    t.colorSpace = THREE.NoColorSpace;
    t.flipY = false; t.unpackAlignment = 1; t.generateMipmaps = true;
    t.minFilter = THREE.LinearMipmapLinearFilter; t.magFilter = THREE.LinearFilter;
    t.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
    t.needsUpdate = true;
    renderer.initTexture(t);
    // onto the graphics card now, not in the middle of a turn
    renderer.copyTextureToTexture(new THREE.Texture(bitmap), t, new THREE.Box2(new THREE.Vector2(x0, y0), new THREE.Vector2(x1, y1)));
    return t;
  };
  const setPlan = (slot, tex, r) => {
    const b = boards[slot];
    if (!b) return;
    b.u.uInk.value = tex; b.u.uPlan.value.set(r.x0, r.z0, r.x1 - r.x0, r.z1 - r.z0); b.u.uInkOn.value = 1; b.hasPlan = true;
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

  const look = { t: STUDIO.light, above: false, faint: 1 };
  /** How the light falls and how strong the drawing is: from the side, or from straight above. `faint` < 1 quiets the drawing. */
  const mood = (above, faint = look.faint) => {
    look.above = !!above; look.faint = faint;
    const k = above ? look.t.top : look.t.side;
    uTheme.inkOn.value = k.ink * faint; uTheme.contact.value = k.contact; look.shade = k.shade;
  };
  const setTheme = (t) => {
    look.t = t;
    hemi.color.set(t.sky); hemi.groundColor.set(t.ground); hemi.intensity = t.hemi;
    sun.color.set(t.sunColor); sun.intensity = t.sun;
    tableMat.opacity = t.table; haloMat.uniforms.uDark.value = t.table * 0.9;
    uTheme.ink.value.set(t.ink); uTheme.pale.value.set(t.board);
    for (const b of boards) if (b) b.mt.color.set(t.board);
    mood(look.above);
    renderer.shadowMap.needsUpdate = true;
  };

  return {
    uni, uDot, paintFor, setPaints, depthFor, makeBoard, growBoard, boards, makeSoft, prepare, prepared, planTexture, setPlan, aim, setTheme, mood, table, halo,
    /** 0..1 of the lamp's shadow, 0..1 of everything but the lit parts gone pale, and how much the lit ones glow. */
    light: (k) => { sun.shadow.intensity = k * look.shade; },
    dim: (k) => { uTheme.dim.value = k; },
    /** The thinnest a line is drawn: half its width in feet, for one foot of distance from the eye; `up` one that goes up through the floors. */
    thinnest: (k, up = k) => { uDot.value.set(k, up); },
    glow: (k) => { uTheme.glow.value = k; },
    /** How pale the lines that lie are, so the ones that go up through the building are what is seen. */
    lie: (k) => { uTheme.lie.value = k; },
    shadows: () => { renderer.shadowMap.needsUpdate = true; },
    /** The lamp's shadow picture alone goes back: it is the biggest single thing on the graphics card (32 MB), and the next building makes its own. */
    dropShadow,
    dispose: () => {
      plane.dispose(); tableMat.dispose(); haloMat.dispose(); white.dispose();
      for (const d of depth) if (d) d.dispose();
      for (const b of boards) if (b) { b.mesh.geometry.dispose(); b.mt.dispose(); if (b.soft) b.soft.dispose(); }
      if (bake) { bake.quad.geometry.dispose(); bake.quad.material.dispose(); bake.black.dispose(); }
      for (const t of spare) t.dispose();
      dropShadow();
    },
  };
}
