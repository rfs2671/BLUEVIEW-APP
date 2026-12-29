/**
 * THE PERSON IN THE BUILDING. Pure: it is told how much time went by and what the hands ask for, and says where the eyes are.
 * No 3D library, no React, no clock: the same steps run in a test and on the screen.
 *
 *   on a floor    walks with a soft start and stop, slides along walls, or follows a way that was asked for with a tap
 *   on a stair    goes along the stair's own line, up or down; it cannot be missed and nobody falls off it
 *   gliding       one smooth move with nothing asked of the hands: through a wall somebody asked to go through, up by a stair that is only a name
 *   a cut         the picture goes dark for a moment and the person stands somewhere else (a floor picked from the list)
 */
import { cellAt } from './modelViewerWalkGrid';
import {
  BODY_FT, EYE_FT, clear, floorAt, freeNear, lengthOf, longestView, moveBy, nameHere, onWay, sees, startOn, throughWall, wayAhead, wayOn,
} from './modelViewerWalkWorld';

export const WALK_FT_S = 4.5;
export const FAR_FT_S = 7;            // a long way that was asked for with a tap goes a little quicker
export const STAIR_FT_S = 3.2;
export const PUSH_S = 0.5;            // pushing at a wall this long asks whether there is a way through
export const NEAR_STAIR_FT = 7;
const LONGEST_STEP = 0.15;            // seconds: a picture that came late does not throw anybody across the room
const PITCH = 1.35;
const CUT_S = 0.34;

const turnTo = (from, to) => { let d = (to - from) % (Math.PI * 2); if (d > Math.PI) d -= Math.PI * 2; if (d < -Math.PI) d += Math.PI * 2; return d; };
const ease = (t) => t * t * (3 - 2 * t);
export const yawOf = (dx, dz) => Math.atan2(-dx, -dz);

/** The line of a stair with the few steps before and after it: from where a person stands on the lower floor to where they stand on the upper one. */
export function lineOf(world, s) {
  if (s.line) return s.line;
  const gate = (i, e) => floorAt(world, i).mouths.find((m) => m.stair === s && m.end === e).gate;
  const a = gate(s.lo, 0); const b = gate(s.hi, 1); const w = s.way; const n = w.s.length;
  const x = []; const z = []; const y = [];
  const lead = (p, q, h, first) => { const d = Math.hypot(q.x - p.x, q.z - p.z); const k = Math.max(1, Math.ceil(d / 0.25)); for (let i = first; i < k + first; i++) { x.push(p.x + ((q.x - p.x) * i) / k); z.push(p.z + ((q.z - p.z) * i) / k); y.push(h); } };
  lead(a, { x: w.x[0], z: w.z[0] }, s.y0, 0);
  for (let i = 0; i < n; i++) { x.push(w.x[i]); z.push(w.z[i]); y.push(w.y[i]); }
  lead({ x: w.x[n - 1], z: w.z[n - 1] }, b, s.y1, 1);
  const len = new Float32Array(x.length);
  for (let i = 1; i < x.length; i++) len[i] = len[i - 1] + Math.max(1e-5, Math.hypot(x[i] - x[i - 1], z[i] - z[i - 1]));
  s.line = { x: Float32Array.from(x), z: Float32Array.from(z), y: Float32Array.from(y), s: len };
  return s.line;
}

export function makeWalker(world, { calm = false } = {}) {
  const me = {
    i: 0, x: 0, z: 0, y: 0, yaw: 0, pitch: 0, mode: 'floor', dark: 0, moved: 0,
    offer: null,                      // { x, z } a place on the other side of a wall that is pushed at
    note: null,                       // 'edge' where the floor ends
    said: 0,                          // grows with every change of offer or note
  };
  let vx = 0; let vz = 0;
  let route = null;                   // { pts, k, speed, then, aim, stuck }
  let ride = null;                    // { s, line, at, dir (a stair that is climbed by itself: 1 up, -1 down, 0 by hand), v, off }
  let glide = null; let cut = null;
  let push = 0; let since = 0; let edge = 0;
  let turnLeft = 0;                   // a turn that is still to be made by itself
  let level = false;                  // the look goes back to straight ahead
  const at = { x: 0, z: 0, hit: 0 }; const p = { x: 0, z: 0, y: 0, tx: 0, tz: 0 };
  const floor = () => floorAt(world, me.i);

  const drop = () => { route = null; turnLeft = 0; level = false; };
  const unoffer = () => { if (me.offer || me.note) { me.offer = null; me.note = null; me.said++; } push = 0; since = 0; };
  const put = (i, q) => {
    me.i = i; me.x = q.x; me.z = q.z; me.y = world.storeys[i].base; if (q.yaw != null) { me.yaw = q.yaw; me.pitch = 0; }
    me.mode = 'floor'; ride = null; glide = null; vx = 0; vz = 0; drop(); unoffer();
  };
  /** Stand at the good starting place of a floor. False when there is nowhere to stand on it. */
  me.start = (i) => { const q = startOn(world, i); if (!q) return false; put(i, q); return true; };
  /** The same after a moment of dark: a floor picked from the list, or a far place picked on the plan. */
  me.cutTo = (i, q = null) => {
    const to = q || startOn(world, i);
    if (!to) return false;
    cut = { t: 0, i, q: { yaw: longestView(world, floorAt(world, i), to.x, to.z).yaw, ...to }, done: false };
    drop(); unoffer(); ride = ride && { ...ride, dir: 0 };
    return true;
  };
  me.busy = () => Boolean(cut || glide || route || (ride && ride.dir) || Math.abs(vx) + Math.abs(vz) > 0.01 || Math.abs(turnLeft) > 0.002 || level);
  me.settle = () => { vx = 0; vz = 0; };

  me.look = (dyaw, dpitch) => { me.yaw += dyaw; me.pitch = Math.max(-PITCH, Math.min(PITCH, me.pitch + dpitch)); turnLeft = 0; level = false; if (route) route.aim = false; if (ride) ride.aim = false; };

  /** Walk to a spot of this floor. Returns 'ok', 'short' when a wall is in the way (the walk goes as near as it can), or 'none'. */
  me.goTo = (x, z, then = null, face = null) => {
    if (me.mode !== 'floor' || cut) return 'none';
    const w = wayOn(world, floor(), me.x, me.z, x, z);
    if (!w || w.pts.length < 2) return 'none';
    unoffer();
    const far = lengthOf(w.pts);
    route = { pts: w.pts, k: 1, speed: far > 24 ? FAR_FT_S : WALK_FT_S, then, face, aim: true, stuck: 0, want: w.short ? { x, z } : null };
    if (w.pts.length < 4) { route.k = 0; }
    return w.short ? 'short' : 'ok';
  };

  const board = (s, up, dir) => {
    const line = lineOf(world, s); const l = line.s[line.s.length - 1];
    let from = up ? 0 : l; let best = Infinity;
    for (let d = 0; d < Math.min(6, l / 2); d += 0.2) { onWay(line, up ? d : l - d, p); const q = Math.hypot(p.x - me.x, p.z - me.z); if (q < best - 1e-6) { best = q; from = up ? d : l - d; } }
    onWay(line, from, p);
    ride = { s, line, at: from, dir, v: 0, ox: me.x - p.x, oz: me.z - p.z, aim: true };
    me.mode = 'stair'; route = null; unoffer();
  };
  /** Go up or down a stair by itself, from wherever the person is on its floor. */
  me.climb = (s, up) => {
    if (cut || glide) return false;
    if (me.mode === 'stair') { ride.dir = up ? 1 : -1; ride.aim = true; return true; }
    const gate = floor().mouths.find((m) => m.stair === s && m.end === (up ? 0 : 1));
    if (!gate) return false;
    if (Math.hypot(gate.gate.x - me.x, gate.gate.z - me.z) < 0.6) { board(s, up, up ? 1 : -1); return true; }
    const how = me.goTo(gate.gate.x, gate.gate.z, { s, up });
    if (how === 'short') { route.want = null; route.then = null; me.glideTo(gate.gate.x, gate.gate.z, { s, up }); }       // the stair is shut off from here: straight to it
    return how !== 'none';
  };
  me.glideTo = (x, z, then = null, i = me.i) => {
    const d = Math.hypot(x - me.x, z - me.z); const dy = Math.abs(world.storeys[i].base - me.y);
    glide = { t: 0, dur: calm ? 0.01 : Math.min(2.6, 0.45 + d / 9 + dy / 7), x0: me.x, z0: me.z, y0: me.y, x, z, y1: world.storeys[i].base, i, then };
    me.mode = 'glide'; vx = 0; vz = 0; drop(); unoffer();
    if (d > 0.5 && !dy) turnLeft = turnTo(me.yaw, yawOf(x - me.x, z - me.z));
  };
  /** Through the wall that was pushed at: only where the person asked for it. */
  me.through = () => { const o = me.offer; if (!o || me.mode !== 'floor') return false; me.glideTo(o.x, o.z); return true; };
  /** By a stair that is only a printed name on the plan. */
  me.byName = (place, up) => {
    const i = up ? place.hi : place.lo; const q = freeNear(world, floorAt(world, i), place.x, place.z, 400);
    if (!q || me.mode !== 'floor') return false;
    me.glideTo(q.x, q.z, null, i);
    return true;
  };

  /** What stands close by: the stairs a person can take from here, [{ s | place, up, to }], the nearest first. */
  me.stairsHere = () => {
    if (me.mode !== 'floor') return [];
    const out = [];
    for (const m of floor().mouths) { const d = Math.hypot(m.x - me.x, m.z - me.z); if (d < NEAR_STAIR_FT) out.push({ s: m.stair, up: m.end === 0, to: m.end === 0 ? m.stair.hi : m.stair.lo, d, no: m.stair.no }); }
    for (const q of world.places) { const d = Math.hypot(q.x - me.x, q.z - me.z); if (d < NEAR_STAIR_FT + 2) { if (q.lo === me.i) out.push({ place: q, up: true, to: q.hi, d, no: q.no }); if (q.hi === me.i) out.push({ place: q, up: false, to: q.lo, d, no: q.no }); } }
    return out.sort((a, b) => a.d - b.d);
  };
  me.name = () => (me.mode === 'floor' ? nameHere(world, floor(), me.x, me.z) : '');

  /**
   * What a tap in direction (dx, dy, dz) from the eyes means: { floor: {x,z} } a place to walk to, { stair, up }, or null. A tap on a wall
   * means the floor in front of it.
   */
  me.point = (dx, dy, dz) => {
    const g = world.grid; const f = floor(); const eye = me.y + EYE_FT;
    if (me.mode === 'stair') return { stair: ride.s, up: dx * p.tx + dz * p.tz > 0 };
    if (me.mode !== 'floor') return null;
    const step = 0.15 / Math.max(0.2, Math.hypot(dx, dz));
    let lx = me.x; let lz = me.z;
    for (let t = step; t < 260; t += step) {
      const x = me.x + dx * t; const y = eye + dy * t; const z = me.z + dz * t;
      for (const m of f.mouths) for (const h of m.stair.holes) {
        if (x < h.x0 || x > h.x1 || z < h.z0 || z > h.z1) continue;
        if (m.end === 1 ? y < me.y - 0.05 : y < heightOn(m.stair, x, z)) return { stair: m.stair, up: m.end === 0 };
      }
      const k = cellAt(g, x, z);
      if (y <= f.base) return { floor: { x, z } };
      if (y >= f.top || f.field[k] <= -1 || f.solid[k]) return Math.hypot(lx - me.x, lz - me.z) > 1 ? { floor: { x: lx, z: lz }, wall: true } : { floor: { x, z }, wall: true };
      lx = x; lz = z;
    }
    return null;
  };

  const bump = (dt, wx, wz, asked, got) => {
    if (asked > 0.3 && at.hit === 1 && got < asked * 0.4) push += dt; else if (at.hit !== 1 || asked < 0.3) push = 0;
    if (at.hit === 4 && asked > 0.3 && got < asked * 0.6) { edge += dt; if (edge > 0.35 && me.note !== 'edge') { me.note = 'edge'; me.said++; since = 0; } } else edge = 0;
    if (push > PUSH_S && !me.offer) {
      const l = Math.hypot(wx, wz) || 1;
      const t = throughWall(world, floor(), me.x, me.z, wx / l, wz / l);
      push = 0;
      if (t) { me.offer = { x: t.x, z: t.z, fx: me.x, fz: me.z }; me.said++; since = 0; }
    }
    if (me.offer || me.note) {
      since = asked > 0.3 && at.hit ? 0 : since + dt;
      const off = me.offer ? Math.hypot(me.x - me.offer.fx, me.z - me.offer.fz) : 0;
      if (off > 2.5 || since > (me.offer ? 8 : 2.5)) unoffer();
    }
  };

  /** A step onto a stair, when somebody walks at it: no aim needed. */
  const steppedOn = (wx, wz) => {
    const l = Math.hypot(wx, wz);
    if (l < 0.3) return false;
    const reach = at.hit === 3 ? 3 : BODY_FT + 0.75;          // pressed against a stair already: the one that starts here may lie a tread or two behind the edge of another
    for (const m of floor().mouths) {
      const bx = m.x - me.x; const bz = m.z - me.z;
      const ahead = bx * m.ix + bz * m.iz; const side = Math.abs(bx * m.iz - bz * m.ix);
      if (ahead < -0.2 || ahead > reach || side > m.half) continue;
      if ((wx * m.ix + wz * m.iz) / l < 0.5) continue;
      board(m.stair, m.end === 0, 0);
      return true;
    }
    return false;
  };

  /** Which way to look on a way: at the farthest corner of it that is in sight within some 12 feet, so one looks where the way goes and not at the wall beside it. */
  const aheadOn = (r, dx, dz) => {
    let run = Math.hypot(dx, dz); let ax = dx; let az = dz;
    for (let k = r.k + 1; k * 2 < r.pts.length && run < 12; k++) {
      const x = r.pts[k * 2]; const z = r.pts[k * 2 + 1];
      run += Math.hypot(x - r.pts[k * 2 - 2], z - r.pts[k * 2 - 1]);
      if (Math.hypot(x - me.x, z - me.z) > 1.5 && sees(world, floor(), me.x, me.z, x, z)) { ax = x - me.x; az = z - me.z; }
    }
    return yawOf(ax, az);
  };

  /** One picture's worth of time. `ask` { fwd, side: -1..1, turn: -1..1 }. */
  me.step = (seconds, ask) => {
    const dt = Math.min(LONGEST_STEP, Math.max(0, seconds || 0));
    me.moved = 0;
    if (cut) {
      cut.t += dt;
      me.dark = cut.t < CUT_S / 2 ? cut.t / (CUT_S / 2) : Math.max(0, 1 - (cut.t - CUT_S / 2) / (CUT_S / 2));
      if (!cut.done && cut.t >= CUT_S / 2) { const c = cut; put(c.i, c.q); cut = c; cut.done = true; }
      if (cut.t >= CUT_S) { cut = null; me.dark = 0; }
      return;
    }
    if (ask.turn) { me.yaw -= ask.turn * dt * 1.7; turnLeft = 0; if (route) route.aim = false; if (ride) ride.aim = false; }
    if (turnLeft) { const d = Math.sign(turnLeft) * Math.min(Math.abs(turnLeft), dt * Math.min(2.2, 0.35 + Math.abs(turnLeft) * 3)); me.yaw += d; turnLeft -= d; if (Math.abs(turnLeft) < 0.004) turnLeft = 0; }
    if (level) { me.pitch *= Math.exp(-dt * 3); if (Math.abs(me.pitch) < 0.004) { me.pitch = 0; level = false; } }
    if (glide) {
      glide.t += dt / glide.dur;
      const q = ease(Math.min(1, glide.t));
      me.x = glide.x0 + (glide.x - glide.x0) * q; me.z = glide.z0 + (glide.z - glide.z0) * q; me.y = glide.y0 + (glide.y1 - glide.y0) * q;
      if (q >= 0.5) me.i = glide.i;
      me.moved = 1;
      if (glide.t >= 1) { const g = glide; glide = null; me.mode = 'floor'; me.i = g.i; me.x = g.x; me.z = g.z; me.y = g.y1; if (g.then) board(g.then.s, g.then.up, g.then.up ? 1 : -1); }
      return;
    }
    const sin = Math.sin(me.yaw); const cos = Math.cos(me.yaw);
    const most = Math.max(1, Math.hypot(ask.fwd, ask.side));
    let wx = (-sin * ask.fwd + cos * ask.side) / most; let wz = (-cos * ask.fwd - sin * ask.side) / most;
    const hand = Math.hypot(wx, wz) > 0.05;
    if (me.mode === 'stair') { rideOn(dt, wx, wz, hand); return; }
    let speed = WALK_FT_S; let auto = false;
    if (hand) route = null;
    if (route) {
      auto = true; speed = route.speed;
      const tx = route.pts[route.k * 2]; const tz = route.pts[route.k * 2 + 1];
      const dx = tx - me.x; const dz = tz - me.z; const d = Math.hypot(dx, dz);
      const last = (route.k + 1) * 2 >= route.pts.length;
      if (d < (last ? 0.12 : 0.35) || route.stuck > 0.6) {
        if (last || route.stuck > 0.6) {
          const r = route; route = null;
          if (r.then) { board(r.then.s, r.then.up, r.then.up ? 1 : -1); return; }
          if (r.face != null && r.aim) turnLeft = turnTo(me.yaw, r.face);
          if (r.want) {      // a wall is between here and where the person wanted to be
            const wd = Math.hypot(r.want.x - me.x, r.want.z - me.z);
            const t = wd > 1 && throughWall(world, floor(), me.x, me.z, (r.want.x - me.x) / wd, (r.want.z - me.z) / wd);
            if (t) { me.offer = { x: t.x, z: t.z, fx: me.x, fz: me.z }; me.said++; since = 0; if (r.aim) turnLeft = turnTo(me.yaw, yawOf(r.want.x - me.x, r.want.z - me.z)); }
          }
          wx = 0; wz = 0;
        } else { route.k++; return me.step(dt, ask); }
      } else {
        const soft = last ? Math.min(1, 0.25 + d / 1.6) : 1;
        wx = (dx / d) * soft; wz = (dz / d) * soft;
        if (route.aim && (d > 0.8 || !last)) { const q = turnTo(me.yaw, aheadOn(route, dx, dz)); me.yaw += Math.sign(q) * Math.min(Math.abs(q), dt * Math.min(2.4, Math.abs(q) * 2.6)); me.pitch += (0 - me.pitch) * Math.min(1, dt * 1.6); wx *= Math.max(0.12, Math.cos(Math.min(1.45, Math.abs(q)))); wz *= Math.max(0.12, Math.cos(Math.min(1.45, Math.abs(q)))); }
      }
    }
    const k = 1 - Math.exp(-dt / (hand || auto ? 0.13 : 0.09));
    vx += (wx * speed - vx) * k; vz += (wz * speed - vz) * k;
    if (!hand && !auto && Math.abs(vx) + Math.abs(vz) < 0.04) { vx = 0; vz = 0; }
    if (hand && steppedOn(wx, wz)) return;
    at.x = me.x; at.z = me.z; at.hit = 0;
    if (vx || vz) moveBy(world, floor(), at, vx * dt, vz * dt);
    const got = Math.hypot(at.x - me.x, at.z - me.z); const asked = Math.hypot(vx, vz) * dt;
    me.moved = got;
    if (route) route.stuck = got < asked * 0.2 && asked > 0.004 ? route.stuck + dt : 0;
    if (at.hit && got < asked * 0.98 && dt > 0) { vx = (at.x - me.x) / dt; vz = (at.z - me.z) / dt; }      // what is left is the way along the wall
    me.x = at.x; me.z = at.z; me.y = floor().base;
    bump(dt, wx, wz, hand ? Math.hypot(wx, wz) : 0, hand ? got / Math.max(1e-6, WALK_FT_S * dt) : 1);
  };

  function rideOn(dt, wx, wz, hand) {
    const l = ride.line.s[ride.line.s.length - 1];
    onWay(ride.line, ride.at, p);
    let v = 0;
    if (hand) { ride.dir = 0; const q = wx * p.tx + wz * p.tz; v = Math.abs(q) < 0.15 ? 0 : Math.sign(q) * Math.min(1, Math.abs(q) * 1.25); } else if (ride.dir) {
      v = ride.dir;
      if (ride.aim) {
        onWay(ride.line, Math.min(l, Math.max(0, ride.at + ride.dir * 2.2)), p);
        const q = turnTo(me.yaw, yawOf(p.tx * ride.dir, p.tz * ride.dir));
        me.yaw += Math.sign(q) * Math.min(Math.abs(q), dt * Math.min(2, Math.abs(q) * 2.4));
        me.pitch += ((ride.dir > 0 ? 0.12 : -0.28) - me.pitch) * Math.min(1, dt * 1.5);
        v *= Math.max(0.15, Math.cos(Math.min(1.4, Math.abs(q))));
      }
    }
    ride.v += (v * STAIR_FT_S - ride.v) * (1 - Math.exp(-dt / 0.14));
    if (!v && Math.abs(ride.v) < 0.03) ride.v = 0;
    vx = 0; vz = 0;
    const step = ride.v * dt;
    ride.at += step; me.moved = Math.abs(step);
    const keep = Math.exp(-Math.abs(step) / 0.5);                 // onto the middle of the stair within a step or two
    ride.ox *= keep; ride.oz *= keep;
    if (ride.at <= 0 && ride.v < 0) return leave(ride.s.lo, 0);
    if (ride.at >= l && ride.v > 0) return leave(ride.s.hi, l);
    ride.at = Math.min(l, Math.max(0, ride.at));
    onWay(ride.line, ride.at, p);
    me.x = p.x + ride.ox; me.z = p.z + ride.oz; me.y = p.y;
    me.i = p.y > (ride.s.y0 + ride.s.y1) / 2 ? ride.s.hi : ride.s.lo;
    return undefined;
  }
  function leave(i, end) {
    const auto = ride.dir; const aim = ride.aim; onWay(ride.line, end, p);
    const f = floorAt(world, i);
    me.i = i; me.mode = 'floor'; me.y = f.base; me.x = p.x; me.z = p.z;
    if (!clear(world, f, me.x, me.z)) { const q = freeNear(world, f, me.x, me.z, 400); if (q) { me.x = q.x; me.z = q.z; } }
    const v = ride.v; ride = null;
    vx = auto ? 0 : p.tx * v; vz = auto ? 0 : p.tz * v;
    // Arrived by itself: look round to where the floor goes on.
    if (auto && aim) { turnLeft = turnTo(me.yaw, wayAhead(world, f, me.x, me.z)); }
    if (auto) level = true;
  }
  me.isAuto = () => Boolean(route || (ride && ride.dir));
  me.stop = () => { route = null; turnLeft = 0; level = false; if (ride) ride.dir = 0; };
  me.stairNow = () => (ride ? ride.s : null);
  return me;
}

/** How high a stair is at a spot, near enough to know what a finger points at. */
function heightOn(s, x, z) {
  const w = s.way; let best = Infinity; let y = s.y0;
  for (let i = 0; i < w.s.length; i += 2) { const d = (w.x[i] - x) * (w.x[i] - x) + (w.z[i] - z) * (w.z[i] - z); if (d < best) { best = d; y = w.y[i]; } }
  return y + 0.3;
}
