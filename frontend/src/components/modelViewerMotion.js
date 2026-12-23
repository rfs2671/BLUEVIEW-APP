/**
 * THE MOTION OF THE 3D VIEWER, AS PURE FUNCTIONS. No 3D library, no React, no
 * clock: the viewer feeds in numbers and gets numbers back, and the suite runs
 * them directly.
 *
 *   view         what the person asked to see: { floor, split, above, kind }
 *   viewReducer  the state machine: one action in, the next view out
 *   targetsFor   where every floor should end up for a view
 *   explodeOffsets  how far each floor slides up when the floors are split apart
 *   easeInOut / progressOf  the one easing used for every move
 */

export const MOVE_MS = 420;          // a floor picked by a button: quick enough that nobody waits for it, slow enough to follow
export const FADE_MS = 260;          // a legend highlight
export const INTRO_STAGGER_MS = 260; // one floor lands every 260 ms, bottom first
export const INTRO_FLOOR_MS = 600;
export const INTRO_HOLD_MS = 350;

// Two floors of a stack are never closer than this: the walls are cut 4.5 ft high there, and must not reach the board above.
export const LEAST_GAP_FT = 6.5;

export function easeInOut(t) {
  const x = t < 0 ? 0 : t > 1 ? 1 : t;
  return x * x * (3 - 2 * x);
}

/** 0..1 eased progress `elapsed` ms into a move that waits `delay` ms and lasts `dur` ms. */
export function progressOf(elapsed, delay, dur) {
  if (!(dur > 0)) return 1;
  return easeInOut((elapsed - delay) / dur);
}

/** Total time of a move whose last floor starts `maxDelay` late. */
export function totalMs(maxDelay, dur) {
  return Math.max(0, maxDelay) + dur;
}

export function initialView() {
  return { floor: null, split: false, above: false, kind: null };
}

/**
 * The state machine.
 *   floor    { type:'floor', level }  a floor, or null for all floors
 *   split    pull the floors apart (shows all of them)
 *   join     put them back together
 *   above    look straight down (only on one floor)
 *   side     look from the side again
 *   kind     { type:'kind', kind }  highlight one kind; the same kind again clears it
 *   reset    Start over ({ type:'reset', floor } also lands on a floor: the building opens one floor at a time)
 */
export function viewReducer(state, action) {
  const s = state || initialView();
  switch (action && action.type) {
    case 'floor': {
      const level = action.level == null ? null : action.level;
      if (level === s.floor) return s;
      // A floor is looked at on its own: the stack it was picked from is over, so its names and its ten-foot bar are there.
      return { ...s, floor: level, split: level == null ? s.split : false, above: level == null ? false : s.above };
    }
    case 'split':
      return s.split && s.floor == null ? s : { ...s, split: true, floor: null, above: false };
    case 'join':
      return s.split ? { ...s, split: false } : s;
    case 'above':
      return s.floor == null || s.above ? s : { ...s, above: true };
    case 'side':
      return s.above ? { ...s, above: false } : s;
    case 'kind': {
      const k = action.kind == null ? null : action.kind;
      return { ...s, kind: s.kind === k ? null : k };
    }
    case 'reset':
      return { ...initialView(), floor: action.floor == null ? null : action.floor };
    default:
      return s;
  }
}

/**
 * How far each floor slides up when split. `heights` are the floors' heights,
 * bottom to top. One gap for every floor, more than a floor's height, so
 * the stack reads as separate floors and still as one building. `least` a wide floor needs more (its board would cover the one below);
 * `most` the whole stack is not to be taller than this, or thirty floors are a thread in the middle of the picture (0 = no limit).
 */
export function explodeOffsets(heights, factor = 1.3, least = 0, most = 0) {
  const hs = (heights || []).filter((h) => Number.isFinite(h) && h > 0).sort((a, b) => a - b);
  const med = hs.length ? hs[Math.floor(hs.length / 2)] : 10;
  const n = (heights || []).length;
  const wanted = Math.max(med * factor, least, 4);
  const gap = most > 0 && n > 1 ? Math.min(wanted, Math.max(most / (n - 1), LEAST_GAP_FT)) : wanted;
  return (heights || []).map((_, i) => i * gap);
}

/** The gap itself (the step of explodeOffsets), for dropping floors in. */
export function gapOf(offsets) {
  return offsets && offsets.length > 1 ? offsets[1] - offsets[0] : 8;
}

/**
 * Where each floor ends up for `view`.
 *   alpha[i] 1 shown, 0 gone      off[i] feet up
 *   ghost    1 = plain walls see-through (the all-floors view)
 *   dim      1 = everything but the highlighted kind faded
 *   labels   1 = floor names shown
 */
export function targetsFor(view, levels, offsets) {
  const v = view || initialView();
  const list = levels || [];
  return {
    alpha: list.map((l) => (v.floor == null || v.floor === l ? 1 : 0)),
    off: list.map((_, i) => (v.split ? (offsets[i] || 0) : 0)),
    ghost: v.floor == null && !v.split ? 1 : 0,
    dim: v.kind != null ? 1 : 0,
    labels: v.split || v.floor != null ? 1 : 0,
    above: !!v.above && v.floor != null,
  };
}

/** The intro: floor i lands `INTRO_STAGGER_MS` after floor i-1. */
export function introDelays(n) {
  return Array.from({ length: n }, (_, i) => i * INTRO_STAGGER_MS);
}

/** When the intro is over: the last floor has landed, the names have been held, then faded. */
export function introTotalMs(n) {
  return (Math.max(n, 1) - 1) * INTRO_STAGGER_MS + INTRO_FLOOR_MS + INTRO_HOLD_MS + FADE_MS;
}

/** The two toggle labels, in words. */
export function splitLabel(view) {
  return view && view.split ? 'Put floors back together' : 'Split floors apart';
}
export function aboveLabel(view) {
  return view && view.above ? 'Look from the side' : 'Look from above';
}

/**
 * Which way the camera sits from what it looks at, as a unit vector (x, y, z), for a view.
 * `az` is the yaw: 0 puts the camera due south (+Z) of the target.
 * Looking from above, yaw is 0 and the camera is almost straight overhead, so the picture is
 * the paper floor plan: the model's X (east) runs left to right and -Z (north, the sheet's up)
 * is up the screen. The model's frame is "X east, Y up, Z south" (plan_model3d), with the
 * sheet's up as north.
 */
export function viewDirection(view, az, stack, tall = false) {
  const v = view || initialView();
  // A tall picture (a phone held upright) looks down more steeply, so a floor takes up its height as well as its width.
  const k = v.above && v.floor != null ? 0.025 : stack ? (tall ? 2.1 : 1.8) : v.floor != null ? (tall ? 0.55 : 0.8) : 1.2;
  const a = v.above && v.floor != null ? 0 : az;
  const x = k * Math.sin(a);
  const z = k * Math.cos(a);
  const n = Math.sqrt(x * x + 1 + z * z);
  return { x: x / n, y: 1 / n, z: z / n };
}

/** The direction that is "up the screen" for a camera on `dir` looking at its target (world up is +Y). */
export function screenUp(dir) {
  const d = dir.x * 0 + dir.y * 1 + dir.z * 0;       // dir . up; the camera looks along -dir
  const ux = 0 - dir.x * d;
  const uy = 1 - dir.y * d;
  const uz = 0 - dir.z * d;
  const n = Math.sqrt(ux * ux + uy * uy + uz * uz) || 1;
  return { x: ux / n, y: uy / n, z: uz / n };
}

/**
 * How far up the screen (in feet, along screenUp) the picture's middle is from the target, for points seen from `dist` away along
 * `dir`. A thing seen at a slant is nearer at its bottom and so looks lower and bigger there: aiming at the middle of its box
 * leaves an empty band above it. Moving the target by this much puts the thing itself in the middle.
 */
export function middleShift(points, target, dir, dist) {
  const u = screenUp(dir);
  let lo = Infinity;
  let hi = -Infinity;
  for (const p of points || []) {
    const x = p.x - target.x; const y = p.y - target.y; const z = p.z - target.z;
    const depth = dist - (x * dir.x + y * dir.y + z * dir.z);
    if (!(depth > 0)) continue;
    const t = (x * u.x + y * u.y + z * u.z) / depth;
    if (t < lo) lo = t;
    if (t > hi) hi = t;
  }
  return hi >= lo ? ((lo + hi) / 2) * dist : 0;
}
