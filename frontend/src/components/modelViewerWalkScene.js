/**
 * THE WALK, DRAWN. The 3D library is handed in (it is loaded on demand), and so is the drawing surface: the walk borrows the one the building
 * stands on and gives it back, so a phone never holds two.
 *
 * WHAT IT COSTS. Only the floor the person is on and two on either side of it are there (one looks up a stair further than one floor), one mesh for each kind of thing. One small paint program does the
 * light: it is worked out once for every quarter foot of a floor (how near the walls are, how much day comes in) and kept as a picture, so
 * no lamp and no shadow is worked out while walking. Floors are worked out in pieces of a few thousandths of a second (utils/slices.js), before the
 * walk begins and in the breaks between two pictures, and nothing is drawn while a person stands still.
 */
import { drain, inSlices } from '../utils/slices';
import { EYE_FT, SLAB_FT, floorAt, freeNear, startSteps, worldSteps } from './modelViewerWalkWorld';
import { lightSteps, readySteps, shapeSteps } from './modelViewerWalkShapes';
import { makeWalker } from './modelViewerWalker';

const FOV = 70; const FOV_TALL = 90;       // up and down on a tall narrow phone, or its sides would be a slit
const FLY_MS = 1700;

/** The colours inside, by theme. `day` how much of the light comes from outside, `far` what things fade into with distance. */
export const WALK_LOOK = {
  light: {
    wall: '#FCF8F0', strong: '#E3DACC', column: '#B4C0CA', door: '#C99663', glass: '#BBD6E4', floor: '#BDB4A6', ceiling: '#FFFFFB', edge: '#D5CEC2', tread: '#C9C0B2', riser: '#A39989', side: '#DCD4C7',
    skyHigh: '#8FBBE0', skyLow: '#E6EEF2', ground: '#B9B7A6', day: '#FFF6E6', dim: '#DEDCDC', far: '#E9E5DC', mark: '#1F6FEB',
  },
  dark: {
    wall: '#A7B3BD', strong: '#929EA9', column: '#B7C7D4', door: '#CF9A63', glass: '#6F96AE', floor: '#68727C', ceiling: '#8C9BA8', edge: '#6E7D8A', tread: '#93A0AB', riser: '#6A7682', side: '#7F8D99',
    skyHigh: '#0B1622', skyLow: '#26405A', ground: '#141E28', day: '#FFF1DC', dim: '#BCC7D3', far: '#43525F', mark: '#6FB1FF',
  },
};

const VERT = `varying vec3 vP; varying vec3 vN; void main(){ vP = position; vN = normal; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }`;
const FRAG = `precision highp float;
varying vec3 vP; varying vec3 vN;
uniform vec3 uColor, uDay, uDim, uFar, uEye; uniform sampler2D uLight; uniform vec4 uRect; uniform float uBase, uCeil, uGrain, uClear;
float h2(vec2 p){ p = fract(p*vec2(0.1031,0.1030)); p += dot(p, p.yx+33.33); return fract((p.x+p.y)*p.x); }
float ns(vec2 p){ vec2 i=floor(p), f=fract(p); f=f*f*(3.0-2.0*f); return mix(mix(h2(i),h2(i+vec2(1,0)),f.x), mix(h2(i+vec2(0,1)),h2(i+vec2(1,1)),f.x), f.y); }
void main(){
  float d = distance(vP, uEye);
  if (uClear > 0.0 && h2(floor(gl_FragCoord.xy)) > smoothstep(1.7, uClear, d)) discard;      // a door leaf right before the eyes is looked through
  vec3 n = normalize(vN);
  vec4 l = texture2D(uLight, (vP.xz + n.xz*1.25 - uRect.xy)/uRect.zw);
  float flatness = abs(n.y);
  float near = mix(max(l.r - 0.24, 0.0)*1.3, l.r*0.85, step(0.7, flatness));
  float lit = 1.0 - 0.42*min(near, 0.8);
  float up = vP.y - uBase, down = uCeil - vP.y;
  if (flatness < 0.7) { lit *= 1.0 - 0.16*exp(-max(up,0.0)*2.2) - 0.15*exp(-max(down,0.0)*2.0); lit *= 0.9 + 0.07*abs(n.z) - 0.05*abs(n.x) + 0.035*n.z - 0.03*n.x;
    float px = fwidth(vP.y); lit *= 1.0 - 0.34*(1.0 - smoothstep(0.07, 0.07 + max(px*1.5, 0.01), up))*step(-0.02, up) - 0.2*(1.0 - smoothstep(0.03, 0.03 + max(px*1.5, 0.01), down))*step(-0.02, down); }
  vec3 light = mix(uDim, uDay, clamp(0.3 + l.g*0.9, 0.0, 1.0));
  vec3 c = uColor*light*lit;
  if (uGrain > 0.0) { float g = ns(vP.xz*0.35)*0.3 + ns(vP.xz*3.1)*0.3 + ns(vP.xz*13.0)*0.4*exp(-d/16.0); c *= 1.0 + uGrain*(g - 0.5); }
  c = mix(c, uFar, 0.55*(1.0 - exp(-max(d - 8.0, 0.0)/70.0)));
  gl_FragColor = vec4(c + (h2(gl_FragCoord.xy) - 0.5)/200.0, 1.0);
}`;
/** What hangs overhead: every pipe, duct and beam of a floor in one draw, each corner with the number of its colour. A banded line has two colours in turn. */
const TINTS = 32;
const VERT_OVER = `attribute float aTint; varying float vT; varying vec3 vP; varying vec3 vN; void main(){ vP = position; vN = normal; vT = aTint; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }`;
const FRAG_OVER = `precision highp float;
varying vec3 vP; varying vec3 vN; varying float vT; uniform vec3 uTintA[${TINTS}], uTintB[${TINTS}]; uniform vec3 uFar, uEye;
void main(){
  int k = int(vT + 0.5); vec3 a = vec3(0.5), b = vec3(0.5);
  for (int i = 0; i < ${TINTS}; i++) if (i == k) { a = uTintA[i]; b = uTintB[i]; }
  float d = distance(vP, uEye); vec3 n = normalize(vN);
  vec3 c = mix(a, b, step(0.5, fract((vP.x + vP.y + vP.z) / 1.5)));
  // seen from below: the underside is lit well, or every line would be a black bar on a white ceiling
  c *= 0.9 + 0.1*n.y*n.y + 0.09*n.z - 0.07*n.x;
  c = mix(c, uFar, 0.55*(1.0 - exp(-max(d - 8.0, 0.0)/70.0)));
  gl_FragColor = vec4(c, 1.0);
}`;
const SKY = `precision highp float; varying vec3 vP; varying vec3 vN; uniform vec3 uHigh, uLow, uGround;
void main(){ float h = normalize(vP).y; vec3 c = h > 0.0 ? mix(uLow, uHigh, pow(min(h*1.6,1.0), 0.7)) : mix(uLow, uGround, min(-h*7.0, 1.0)); gl_FragColor = vec4(c, 1.0); }`;

/** Numbers of a colour as the screen has them (the paint program writes them out as they are). */
const rgb = (hex) => { const n = parseInt(hex.slice(1), 16); return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255]; };

/** Cuts a shape with holes into triangles: rows of three corner numbers. */
const cutter = (THREE) => (outer, holes) => {
  const pts = (r) => { const o = []; for (let k = 0; k < r.length; k += 2) o.push(new THREE.Vector2(r[k], r[k + 1])); return o; };
  return THREE.ShapeUtils.triangulateShape(pts(outer), holes.map(pts));
};
/** Which floor the walk begins on: the one on show, or the first one a person can stand on. */
const orderFrom = (world, level) => [...new Set([level, ...world.storeys.map((_, i) => i)])].filter((i) => i != null && i >= 0);

/** All that is worked out before the first picture of a walk, in pieces: the world, or null when nobody can stand anywhere in it. */
export function* walkSteps(THREE, { parts, levels, names, from, tints = [] }) {
  const world = yield* worldSteps(parts, levels, names);
  world.tints = tints;
  if (!world.grid) return null;
  for (const i of orderFrom(world, from.level)) if (yield* startSteps(world, i)) { yield* readySteps(world, i, cutter(THREE)); return world; }
  return null;
}

/**
 * makeWalk({ THREE, renderer, stage, world, dark, calm, from, on, stats }) -> the walk, or null when nobody can stand anywhere.
 *   stage  the element the picture lies in      from   { pos, look, fov, level } where the camera is now and which floor to start on
 *   on     { frame(me), change(me) }: every picture drawn, and every change of floor, room, or of what is offered
 *   hands  { fwd, side, turn } what the thumb and the keys ask for; the owner of the page changes it
 */
export function makeWalk({ THREE, renderer, stage, world, dark = false, calm = false, from, on, stats = null }) {
  const me = makeWalker(world, { calm });
  const begun = orderFrom(world, from.level).find((i) => me.start(i));
  if (begun == null) return null;

  const g = world.grid; const NF = world.storeys.length;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(FOV, 1, 0.12, 900);
  camera.rotation.order = 'YXZ';
  const uAll = { uDay: { value: new THREE.Vector3() }, uDim: { value: new THREE.Vector3() }, uFar: { value: new THREE.Vector3() }, uEye: { value: camera.position }, uRect: { value: new THREE.Vector4(g.x0 - g.c / 2, g.z0 - g.c / 2, g.w * g.c, g.h * g.c) } };
  const tone = {};                                   // one colour a kind of thing, shared by every floor
  for (const k of Object.keys(WALK_LOOK.light)) tone[k] = { value: new THREE.Vector3() };
  const setTheme = (isDark) => { const q = WALK_LOOK[isDark ? 'dark' : 'light']; for (const k of Object.keys(tone)) tone[k].value.set(...rgb(q[k])); uAll.uDay.value.set(...rgb(q.day)); uAll.uDim.value.set(...rgb(q.dim)); uAll.uFar.value.set(...rgb(q.far)); };
  const pair = () => Array.from({ length: TINTS }, () => new THREE.Vector3(0.5, 0.5, 0.5));
  const tintA = pair(); const tintB = pair();
  const setTints = (isDark) => (world.tints || []).slice(0, TINTS).forEach((t, k) => { const q = isDark ? t.dark : t.light; tintA[k].set(...rgb(q[0])); tintB[k].set(...rgb(q[1])); });
  setTheme(dark); setTints(dark);

  const skyMat = new THREE.ShaderMaterial({ vertexShader: VERT, fragmentShader: SKY, uniforms: { uHigh: tone.skyHigh, uLow: tone.skyLow, uGround: tone.ground }, side: THREE.BackSide, depthWrite: false, depthTest: false });
  const skyGeo = new THREE.SphereGeometry(500, 24, 24);
  const sky = new THREE.Mesh(skyGeo, skyMat); sky.renderOrder = -10; sky.frustumCulled = false; scene.add(sky);
  // Where a tap on the floor leads: a ring on it, until the person is there.
  const markGeo = new THREE.RingGeometry(0.42, 0.62, 40); markGeo.rotateX(-Math.PI / 2);
  const markMat = new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.9, depthWrite: false });
  const mark = new THREE.Mesh(markGeo, markMat); mark.visible = false; mark.renderOrder = 5; scene.add(mark);
  const paintMark = () => { const v = tone.mark.value; markMat.color.setRGB(v.x, v.y, v.z); };
  paintMark();

  const cut = cutter(THREE);

  // ── a floor, made once and thrown away when it is far off ───────────────────────────────────────────────────────
  const made = world.storeys.map(() => null); const lights = world.storeys.map(() => null);
  const lightOf = (i) => {
    if (lights[i]) return lights[i];
    const t = new THREE.DataTexture(drain(lightSteps(world, i)), g.w, g.h, THREE.RGBAFormat);
    t.minFilter = THREE.LinearFilter; t.magFilter = THREE.LinearFilter; t.needsUpdate = true;
    lights[i] = t; world.jobs.delete(`light ${i}`);
    return t;
  };
  const makeFloor = (i) => {
    if (made[i]) return made[i];
    const shapes = drain(shapeSteps(world, i, cut)); world.jobs.delete(`shapes ${i}`); const st = world.storeys[i];
    const own = { group: new THREE.Group(), geos: [], mats: [], walls: null };
    const add = (o, colour, light, opt = {}) => {
      if (!o || !o.pos.length) return;
      const q = new THREE.BufferGeometry();
      q.setAttribute('position', new THREE.Float32BufferAttribute(o.pos, 3)); q.setAttribute('normal', new THREE.Float32BufferAttribute(o.nrm, 3));
      const m = new THREE.ShaderMaterial({ vertexShader: VERT, fragmentShader: FRAG, side: opt.both ? THREE.DoubleSide : THREE.FrontSide,
        uniforms: { ...uAll, uColor: tone[colour], uLight: { value: lightOf(light) }, uBase: { value: world.storeys[light].base }, uCeil: { value: world.storeys[light].top - SLAB_FT }, uGrain: { value: opt.grain || 0 }, uClear: { value: opt.clear || 0 } } });
      if (opt.front) { m.polygonOffset = true; m.polygonOffsetFactor = -opt.front; m.polygonOffsetUnits = -opt.front * 2; }
      const mesh = new THREE.Mesh(q, m); mesh.matrixAutoUpdate = false;
      own.group.add(mesh); own.geos.push(q); own.mats.push(m);
    };
    const p = shapes.parts; const under = Math.max(0, i - 1);
    add(p.wall, 'wall', i); add(p.strong, 'strong', i, { front: 1 }); add(p.column, 'column', i, { front: 2 });
    add(p.glass, 'glass', i, { front: 1 }); add(p.door, 'door', i, { front: 1, clear: 3.2 });
    add(shapes.slab.top, 'floor', i, { grain: 0.13 }); add(shapes.slab.under, 'ceiling', under, { grain: 0.02 }); add(shapes.slab.edge, 'edge', under);
    if (shapes.lid) { add(shapes.lid.under, 'ceiling', i, { grain: 0.02 }); add(shapes.lid.edge, 'edge', i); add(shapes.lid.top, 'edge', i); }
    for (const s of shapes.stairs) { add(s.tread, 'tread', i, { grain: 0.08 }); add(s.riser, 'riser', i); add(s.side, 'side', i); }
    if (shapes.over && shapes.over.pos.length) {
      const q = new THREE.BufferGeometry(); const o = shapes.over;
      q.setAttribute('position', new THREE.Float32BufferAttribute(o.pos, 3)); q.setAttribute('normal', new THREE.Float32BufferAttribute(o.nrm, 3));
      q.setAttribute('aTint', new THREE.Uint8BufferAttribute(o.tint, 1));
      const m = new THREE.ShaderMaterial({ vertexShader: VERT_OVER, fragmentShader: FRAG_OVER, uniforms: { uFar: uAll.uFar, uEye: uAll.uEye, uTintA: { value: tintA }, uTintB: { value: tintB } } });
      const mesh = new THREE.Mesh(q, m); mesh.matrixAutoUpdate = false;
      own.group.add(mesh); own.geos.push(q); own.mats.push(m);
    }
    own.top = st.top;
    scene.add(own.group);
    made[i] = own;
    return own;
  };
  const drop = (i) => {
    const o = made[i];
    if (!o) return;
    scene.remove(o.group); for (const q of o.geos) q.dispose(); for (const m of o.mats) m.dispose();
    made[i] = null;
  };
  let nextT = 0;
  const wants = () => [me.i, me.i + 1, me.i - 1, me.i + 2, me.i - 2].filter((i) => i >= 0 && i < NF);
  /** What is near is there; what is far is let go. The floor a person stands on is made now, its neighbours a piece at a time between two pictures. */
  const tend = () => {
    makeFloor(me.i);
    for (let i = 0; i < NF; i++) if (Math.abs(i - me.i) > 3) { drop(i); if (lights[i]) { lights[i].dispose(); lights[i] = null; } }
    if (!nextT && wants().some((i) => !made[i])) nextT = setTimeout(more, 30);
  };
  let rest = () => {};
  const more = () => {
    nextT = 0;
    if (over) return;
    if (fly) { nextT = setTimeout(more, 60); return; }
    const i = wants().find((q) => !made[q]);
    if (i == null) return;
    nextT = -1;                    // at it
    rest = inSlices(readySteps(world, i, cut, (q) => lights[q] != null), () => {
      nextT = 0;
      if (Math.abs(i - me.i) <= 3) { makeFloor(i); wake(); }
      if (wants().some((q) => !made[q])) nextT = setTimeout(more, 60);
    }, { ms: 5, later: (f) => setTimeout(f, 12) });
  };

  // ── the picture ────────────────────────────────────────────────────────────────────────────────────────────────────────
  let over = false; let id = 0; let last = 0; let dots = Math.min(window.devicePixelRatio || 1, 2); const dotsWas = renderer.getPixelRatio();
  let slowN = 0; let slowSum = 0; let W = 0; let H = 0;
  const size = () => {
    const w = Math.max(1, stage.clientWidth); const h = Math.max(1, stage.clientHeight);
    if (w === W && h === H) return;
    W = w; H = h; camera.aspect = w / h;
    renderer.setPixelRatio(dots); renderer.setSize(w, h, false);
    if (id) { cancelAnimationFrame(id); id = 0; }
    frame(performance.now());
  };
  const openTo = () => (camera.aspect < 0.8 ? FOV_TALL : FOV);
  const hands = { fwd: 0, side: 0, turn: 0, held: false };
  let eyeY = me.y + EYE_FT; let seen = ''; let nameAt = -1e9; let name = ''; let nameX = 1e9; let nameZ = 1e9;
  let fly = null; const v0 = new THREE.Vector3(); const v1 = new THREE.Vector3(); const v2 = new THREE.Vector3(); const v3 = new THREE.Vector3();
  if (!calm && from.pos) {
    v0.copy(from.pos); v2.copy(from.look);
    fly = { t: 0, fov: from.fov || 30 };
  }
  const change = () => {
    const near = me.mode === 'floor' ? me.stairsHere() : [];
    const key = [me.i, me.mode, name, me.said, near.map((q) => `${q.no}${q.up}`).join(), Boolean(fly)].join('|');
    if (key === seen) return;
    seen = key;
    on.change({ i: me.i, level: world.storeys[me.i].level, mode: me.mode, name, offer: Boolean(me.offer), note: me.note, stairs: near, flying: Boolean(fly) });
  };

  const wake = () => { if (!id && !over && !document.hidden) id = requestAnimationFrame(frame); };
  function frame(now) {
    id = 0;
    if (over) return;
    const dt = last ? Math.min(0.1, (now - last) / 1000) : 1 / 60;
    const t0 = stats ? performance.now() : 0;
    let again = false;
    if (fly) {
      fly.t += Math.min(dt, 0.05) / (FLY_MS / 1000);
      if (fly.t >= 1) { fly = null; last = 0; }
      again = true;
    } else { me.step(dt, hands); again = me.busy() || hands.held; }
    tend();
    const tall = me.y + EYE_FT;
    eyeY = Math.abs(tall - eyeY) > 4 || calm ? tall : eyeY + (tall - eyeY) * (1 - Math.exp(-dt / 0.06));
    if (Math.abs(tall - eyeY) > 0.004) again = true; else eyeY = tall;
    camera.position.set(me.x, eyeY, me.z); camera.rotation.set(me.pitch, me.yaw, 0);
    let fov = openTo();
    if (fly) {
      const e = fly.t * fly.t * fly.t * (fly.t * (fly.t * 6 - 15) + 10);
      v1.copy(camera.position); v3.set(-Math.sin(me.yaw) * 14, 0, -Math.cos(me.yaw) * 14).add(v1);      // what is seen ahead after landing
      // down through the open top of the floor, the place to land always in the picture; level at the end
      camera.position.lerpVectors(v0, v1, e); v3.lerpVectors(v2, v3, e * e * (3 - 2 * e)); camera.lookAt(v3);
      fov = fly.fov + (fov - fly.fov) * e;
    }
    if (camera.fov !== fov) camera.fov = fov;
    camera.updateProjectionMatrix();
    for (let i = 0; i < NF; i++) if (made[i]) made[i].group.visible = fly ? i <= me.i : Math.abs(i - me.i) < 3;
    sky.position.copy(camera.position);
    if (mark.visible && !me.isAuto()) mark.visible = false;
    if (now - nameAt > 220 && (Math.abs(me.x - nameX) + Math.abs(me.z - nameZ) > 0.5 || me.mode !== 'floor')) { nameAt = now; nameX = me.x; nameZ = me.z; name = me.name(); }
    renderer.render(scene, camera);
    if (stats) stats.push({ dt: last ? now - last : 0, js: performance.now() - t0, t: now, walk: true });
    // A phone that cannot keep up gets a picture with fewer dots, not a slower walk.
    if (last && again && dt < 0.09) { slowN++; slowSum += dt; if (slowN >= 45) { if (slowSum / slowN > 0.0235 && dots > 0.8) { dots = Math.max(0.75, dots * 0.75); renderer.setPixelRatio(dots); renderer.setSize(W, H, false); renderer.render(scene, camera); } slowN = 0; slowSum = 0; } }
    last = again ? now : 0;
    change();
    on.frame(me);
    if (again) wake();
  }
  const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(size) : null;
  if (ro) ro.observe(stage);
  const seenAgain = () => { last = 0; if (!document.hidden) wake(); };
  document.addEventListener('visibilitychange', seenAgain);
  tend();
  size();
  wake();

  const ray = new THREE.Vector3();
  const api = {
    me, world, hands, wake, camera,
    /** A finger or a mouse moved the look by so many dots of the picture. */
    look: (dx, dy) => { if (fly) return; const k = ((camera.fov * Math.PI) / 180 / H) * 1.25; me.look(-dx * k, -dy * k); wake(); },
    /** A tap at (x, y) in dots of the picture: walk there, or take the stair that was tapped. Says what became of it. */
    tap: (x, y) => {
      if (fly) return 'none';
      ray.set((x / W) * 2 - 1, 1 - (y / H) * 2, 0.5).unproject(camera).sub(camera.position).normalize();
      const p = me.point(ray.x, ray.y, ray.z);
      let how = 'none';
      if (p && p.stair) how = me.climb(p.stair, p.up) ? 'stair' : 'none';
      else if (p && p.floor) {
        how = me.goTo(p.floor.x, p.floor.z);
        if (how === 'ok' || how === 'short') { mark.position.set(p.floor.x, world.storeys[me.i].base + 0.03, p.floor.z); mark.visible = true; }
      }
      wake();
      return how;
    },
    climb: (q) => { if (q.place) me.byName(q.place, q.up); else me.climb(q.s, q.up); wake(); },
    through: () => { me.through(); wake(); },
    toFloor: (i) => { const ok = me.cutTo(i); wake(); return ok; },
    /** A place picked on the plan: a moment of dark, then the person stands there. */
    toPlace: (x, z) => { const ok = me.cutTo(me.i, { x, z }); mark.visible = false; wake(); return ok; },
    /** The stair that is the shortest way off on this floor, { s | place, up }, going up when it can; null when none was read here. */
    nearestStair: () => {
      const all = [...floorAt(world, me.i).mouths.map((m) => ({ s: m.stair, up: m.end === 0, x: m.gate.x, z: m.gate.z, face: Math.atan2(-m.ix, -m.iz) })), ...world.places.filter((q) => q.lo === me.i || q.hi === me.i).map((q) => ({ place: q, up: q.lo === me.i, x: q.x, z: q.z }))];
      return all.sort((a, b) => (a.up === b.up ? Math.hypot(a.x - me.x, a.z - me.z) - Math.hypot(b.x - me.x, b.z - me.z) : a.up ? -1 : 1))[0] || null;
    },
    /** Walk up to a stair and stop before it: the person says there whether to climb it. */
    climbNear: (q) => { const how = me.goTo(q.x, q.z, null, q.face); if (how === 'short') me.cutTo(me.i, freeNear(world, floorAt(world, me.i), q.x, q.z, 200)); wake(); return how; },
    stop: () => { me.stop(); mark.visible = false; },
    setTheme: (d) => { setTheme(d); setTints(d); paintMark(); wake(); },
    dispose: () => {
      over = true;
      if (id) cancelAnimationFrame(id);
      clearTimeout(nextT); rest(); if (ro) ro.disconnect();
      document.removeEventListener('visibilitychange', seenAgain);
      for (let i = 0; i < NF; i++) { drop(i); if (lights[i]) lights[i].dispose(); }
      skyGeo.dispose(); skyMat.dispose(); markGeo.dispose(); markMat.dispose();
      renderer.setPixelRatio(dotsWas);
    },
  };
  return api;
}
