/**
 * THE GUIDED TOUR OF THE 3D BUILDING, AS PURE FUNCTIONS. No 3D library, no React, no clock.
 *
 * The tour is a list of STEPS built from what the model really holds (floors bottom to top, the
 * parts counted on each floor, the stairs the drawings prove). The viewer plays the list; the suite
 * runs it directly.
 *
 *   floor   one floor on its own, framed, with a caption that names what is drawn on it, held a few seconds
 *   lift    an eased lift up to the next floor (no proven stair there)
 *   glide   the camera goes to a proven stair and says where it leads
 *   hold    the stair stays in view long enough to read
 *   rise    the camera climbs up the shaft and lands on the next floor
 *   whole   the whole building again: "That's the whole building: N floors"
 *
 * A STAIR STEP EXISTS ONLY WHEN THE MODEL CARRIES A STAIR SHAFT between the two floors (the server
 * draws one only when the drawings prove the stair on both floors at one place). No stair in the
 * model, no stair step: the tour lifts, and never says a stair is there.
 */
import { MOVE_MS } from './modelViewerMotion';
import { stairsTag } from './modelViewerLabels';
import { andWords, floorName, kindWords } from './modelViewerWords';

export const HOLD_MS = 3000;          // a floor stays on screen this long once it has arrived (3 to 4 s)
export const LIFT_MS = 1000;          // an eased lift to the next floor
export const GLIDE_MS = 700;          // the camera goes to the stair
export const STAIR_HOLD_MS = 1500;    // the stair caption is read
export const RISE_MS = 1300;          // the climb up the shaft to the next floor
export const WHOLE_MS = 2500;         // the closing view of the whole building
export const READ_MS = 2500;          // with motion reduced, a stair is shown this long before the cut to the next floor

// A floor's sentence names at most this many kinds of part, and says "and more" when there are others.
export const CAPTION_MAX_KINDS = 5;

/**
 * What a floor holds, said in words: "walls, doors, windows and stairs" ('' when nothing on it has a name). `kinds` is the kinds really
 * drawn there. NO NUMBERS: "3 doors" is what could be read, and a contractor would take it for the floor's count.
 */
export function partsLine(kinds) {
  const said = kindWords(kinds instanceof Map ? kinds.keys() : kinds);
  return said.length > CAPTION_MAX_KINDS ? `${said.slice(0, CAPTION_MAX_KINDS - 1).join(', ')} and more` : andWords(said);
}

/** "1st floor: walls, posts and stairs". */
export function floorCaption(level, kinds) {
  const parts = partsLine(kinds);
  return parts ? `${floorName(level)}: ${parts}` : floorName(level);
}

/** "the 2nd floor", "the roof", "the mezzanine". */
export function thePhrase(level) {
  const n = floorName(level);
  return `the ${n === 'Roof' ? 'roof' : n.charAt(0).toLowerCase() + n.slice(1)}`;
}

/**
 * "Stair 1 – goes up to the 2nd floor. Outline and 13 tread lines read on A-102; same stair on A-103."
 * `st` (optional) is the stair's entry in the model: when the drawing's own outline was read it says what was read
 * (the server's words); a stair that is only named says so, as before.
 */
export function stairCaption(no, toLevel, st) {
  const lead = `Stair ${no} – goes up to ${thePhrase(toLevel)}.`;
  if (st && st.outline && st.readText) {
    const t = String(st.readText).trim().replace(/\.$/, '');
    return `${lead} ${t.charAt(0).toUpperCase()}${t.slice(1)}.`;
  }
  return `${lead} Where the drawings name it; its size isn't read yet.`;
}

/**
 * What tapping a stair says: the whole run it makes, floor to floor, and how many drawings show it.
 * "Stair 1: from the 1st floor to the roof. Shown on 6 drawings." A stair named but not outlined says so.
 */
export function stairRunLine(no, fromLevel, toLevel, sheets, outline = true, open = false) {
  const n = Math.max(0, Number(sheets) || 0);
  // `open`: the floor above has no plan in the model. How far it is drawn is not how far it goes, nor are its drawings all of them.
  const on = open ? ` The drawings may take ${typeof no === 'string' && /^Stairs/.test(no) ? 'them' : 'it'} higher.` : n > 0 ? ` ${outline ? 'Shown' : 'Named'} on ${n} ${n === 1 ? 'drawing' : 'drawings'}.` : '';
  const span = fromLevel != null && toLevel != null ? `${open ? 'drawn here ' : ''}from ${thePhrase(fromLevel)} to ${thePhrase(toLevel)}` : 'between floors';
  return `${typeof no === 'string' ? no : `Stair ${no}`}: ${span}.${on}${outline ? '' : ' Its size was not read.'}`;
}

/**
 * What a tap on a stair, or on the tag of stairs that share a shaft, says. `stairs` the extras of their parts. Stairs that make the same
 * run are said together, and what they share (one drawing used for several floors) once, at the end.
 */
export function stairsSay(stairs) {
  const by = new Map();
  for (const x of stairs || []) {
    if (!x || x.stair_no == null) continue;
    const key = [x.run_from, x.run_to, (x.run_sheets || []).length, x.outline_read !== false, x.run_open === true].join('|');
    if (!by.has(key)) by.set(key, { x, nos: [] });
    by.get(key).nos.push(Number(x.stair_no));
  }
  const runs = [...by.values()].map(({ x, nos }) => stairRunLine(stairsTag(nos), x.run_from, x.run_to, (x.run_sheets || []).length, x.outline_read !== false, x.run_open === true));
  const notes = [...new Set((stairs || []).map((x) => String((x && x.typical_note) || '').trim().replace(/\.$/, '')).filter(Boolean))];
  return [...runs, ...notes.map((t) => `${t.charAt(0).toUpperCase()}${t.slice(1)}.`)].join(' ');
}

/**
 * The stairs that come UP to a floor where none is drawn: the top floor with a plan. A stair is drawn on the floor it starts from, so
 * there the picture shows none, and the words must say why. `stairs` [{ no, level, to }]; returns a Map level -> [numbers].
 */
export function arrivingStairs(stairs) {
  const list = (stairs || []).filter((s) => s && s.no != null && s.to != null);
  const starts = new Set(list.map((s) => s.level));
  const by = new Map();
  for (const s of list) if (!starts.has(s.to)) by.set(s.to, new Set([...(by.get(s.to) || []), Number(s.no)]));
  return new Map([...by].map(([l, set]) => [l, [...set].sort((a, b) => a - b)]));
}

export function liftCaption(toLevel) {
  return `Going up to ${thePhrase(toLevel)}`;
}

export function wholeCaption(n, missingList = '', notDrawn = '') {
  // A building the drawings print more levels for than were read is NOT "the whole building"; nor is one whose walls are not drawn.
  const left = notDrawn ? ` ${notDrawn}` : '';
  if (missingList) return `That's what could be read: ${n} ${n === 1 ? 'floor' : 'floors'}. Not in this model: ${missingList}.${left}`;
  if (notDrawn) return `That's what could be read: ${n} ${n === 1 ? 'floor' : 'floors'}.${left}`;
  return `That's the whole building: ${n} ${n === 1 ? 'floor' : 'floors'}`;
}

/**
 * The proven stair between two floors, or null. `stairs` are the model's stair shafts
 * [{ no, level, to }] (the floor each one starts on and the floor it reaches). When several shafts join
 * the same two floors the lowest-numbered is the one shown.
 */
export function stairBetween(stairs, level, to) {
  const hits = (stairs || []).filter((s) => s && s.level === level && s.to === to && s.no != null);
  if (!hits.length) return null;
  return hits.slice().sort((a, b) => a.no - b.no)[0];
}

/**
 * The steps of the tour. `floors` bottom to top (the viewer's own order); `counts` Map level -> Map kind -> n;
 * `stairs` the shafts; `reduced` true when the person asked for less motion (every move becomes a cut, the
 * captions stay long enough to read). `missingList` is the plain list of levels the drawings print but the
 * model lacks ("5th floor, 6th floor and roof"): the closing caption then does not claim the whole building.
 *
 * Every step: { type, ms, move, caption, level, to?, stair? }
 *   ms    how long the step lasts before the next begins
 *   move  how long of that the camera or floors spend moving (0 for a cut)
 */
export function buildTour(floors, counts, stairs, reduced = false, missingList = '', notDrawn = '') {
  const list = floors || [];
  const out = [];
  if (!list.length) return out;
  const mv = (ms) => (reduced ? 0 : ms);
  const cnt = (l) => (counts instanceof Map ? counts.get(l) : (counts || {})[l]) || new Map();
  list.forEach((level, i) => {
    out.push({ type: 'floor', level, caption: floorCaption(level, cnt(level)), move: mv(MOVE_MS), ms: mv(MOVE_MS) + HOLD_MS });
    const to = list[i + 1];
    if (to == null) return;
    const st = stairBetween(stairs, level, to);
    if (st) {
      const cap = stairCaption(st.no, to, st);
      out.push({ type: 'glide', level, to, stair: st.no, caption: cap, move: mv(GLIDE_MS), ms: mv(GLIDE_MS) + (reduced ? READ_MS : STAIR_HOLD_MS) });
      out.push({ type: 'rise', level, to, stair: st.no, caption: cap, move: mv(RISE_MS), ms: mv(RISE_MS) });
    } else {
      out.push({ type: 'lift', level, to, caption: liftCaption(to), move: mv(LIFT_MS), ms: mv(LIFT_MS) });
    }
  });
  out.push({ type: 'whole', level: null, caption: wholeCaption(list.length, missingList, notDrawn), move: mv(MOVE_MS), ms: mv(MOVE_MS) + WHOLE_MS });
  // The first floor arrives with a move; every later floor has already been reached by the lift or the rise,
  // so it only has to be held.
  out.forEach((s, i) => {
    if (s.type === 'floor' && i > 0) { s.ms = HOLD_MS; s.move = 0; }
  });
  return out;
}

/** When each step starts, and the whole length: [{ ...step, at }], total. */
export function timeline(steps) {
  let at = 0;
  const list = (steps || []).map((s) => { const r = { ...s, at }; at += s.ms; return r; });
  return { steps: list, total: at };
}

/**
 * How far the tour's clock goes on from one look at the watch to the next. A phone that was locked, a call, another tab: the page stood
 * still, nobody was watching, and the tour goes on from the floor it was on.
 */
export const TICK_MAX_MS = 500;
export function tickMs(now, last) {
  return Math.min(TICK_MAX_MS, Math.max(0, now - last));
}

/** Which step the clock is in at `elapsed` ms (the last step once it is over), and how far into it. */
export function stepAt(tl, elapsed) {
  const list = (tl && tl.steps) || [];
  if (!list.length) return { index: -1, into: 0, done: true };
  const t = Math.max(0, elapsed);
  if (t >= tl.total) return { index: list.length - 1, into: list[list.length - 1].ms, done: true };
  let i = 0;
  while (i + 1 < list.length && list[i + 1].at <= t) i++;
  return { index: i, into: t - list[i].at, done: false };
}

/**
 * "Next floor": where the clock jumps to. The start of the next floor step after `index`, or the closing view when
 * no floor is left. Returns the time and the step; null when the tour is already at its closing view.
 */
export function nextFloorStart(tl, index) {
  const list = (tl && tl.steps) || [];
  for (let i = Math.max(index, -1) + 1; i < list.length; i++) {
    if (list[i].type === 'floor' || list[i].type === 'whole') return { at: list[i].at, index: i, step: list[i] };
  }
  return null;
}

/** The floor shown at a step, for the "floor 3 of 6" line: 1-based index among the floors, or 0. */
export function floorNumber(steps, index) {
  let n = 0;
  for (let i = 0; i <= index && i < steps.length; i++) if (steps[i].type === 'floor') n++;
  return n;
}

/** How long, said the way a person would: "about 30 seconds", "about 3 minutes". */
export function lengthWords(totalMs) {
  const s = Math.max(5, Math.round(totalMs / 5000) * 5);
  if (s < 90) return `about ${s} seconds`;
  return `about ${Math.max(2, Math.round(s / 60))} minutes`;
}

/**
 * THE CAMERA MUST NOT DRIFT. Between two floors the camera goes straight from one floor's framing to the next. A framing is
 * { target: {x,y,z}, dist } (what the camera looks at, how far back it is). `samples` are the framings seen on the way.
 * Returns the problems (empty when none): every sample's target within `tol` x the framing distance of the straight line
 * between the two floors' targets (the building stays centred), and its distance within +-tol of the two floors' distances
 * (the building stays the same size).
 */
export function pathProblems(samples, a, b, tol = 0.15) {
  const out = [];
  const ab = { x: b.target.x - a.target.x, y: b.target.y - a.target.y, z: b.target.z - a.target.z };
  const len2 = ab.x * ab.x + ab.y * ab.y + ab.z * ab.z;
  const lo = Math.min(a.dist, b.dist) * (1 - tol);
  const hi = Math.max(a.dist, b.dist) * (1 + tol);
  const ref = Math.max(a.dist, b.dist);
  (samples || []).forEach((s, i) => {
    const w = { x: s.target.x - a.target.x, y: s.target.y - a.target.y, z: s.target.z - a.target.z };
    const k = len2 > 0 ? Math.min(1, Math.max(0, (w.x * ab.x + w.y * ab.y + w.z * ab.z) / len2)) : 0;
    const dx = w.x - ab.x * k; const dy = w.y - ab.y * k; const dz = w.z - ab.z * k;
    const off = Math.sqrt(dx * dx + dy * dy + dz * dz);
    if (off > tol * ref) out.push(`sample ${i}: the target is ${(off / ref * 100).toFixed(0)}% of the distance off the straight line between the floors`);
    if (s.dist < lo || s.dist > hi) out.push(`sample ${i}: the distance is ${s.dist.toFixed(1)}, outside ${lo.toFixed(1)} to ${hi.toFixed(1)}`);
  });
  return out;
}

/** The framing a camera shows: target and the distance back from it. `cam` = [px,py,pz,tx,ty,tz]. */
export function framingOf(cam) {
  const [px, py, pz, tx, ty, tz] = cam;
  return { target: { x: tx, y: ty, z: tz }, dist: Math.sqrt((px - tx) ** 2 + (py - ty) ** 2 + (pz - tz) ** 2) };
}
