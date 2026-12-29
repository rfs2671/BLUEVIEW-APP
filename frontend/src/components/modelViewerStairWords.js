/**
 * WHAT IS SAID OF A FLOOR'S STAIRS, AS PURE FUNCTIONS. No 3D library, no React.
 *
 *   thePhrase                  "the 2nd floor", "the roof"
 *   stairRunLine, stairsSay    what a tap on a stair says: its whole run, and how many drawings show it
 *   arrivingStairs             the stairs that only come up to a floor
 */
import { stairsTag } from './modelViewerLabels';
import { floorName } from './modelViewerWords';

/** "the 2nd floor", "the roof", "the mezzanine". */
export function thePhrase(level) {
  const n = floorName(level);
  return `the ${n === 'Roof' ? 'roof' : n.charAt(0).toLowerCase() + n.slice(1)}`;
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
