/**
 * WHERE THE CEILING COMES DOWN. Where a duct and a drain, or two ducts, cross, one goes under the other and the ceiling goes under both. The
 * server names those places (cleaned by planTools); here they become a list a person can read: by floor, worst first, one plain line each.
 *
 * NOTHING HERE IS A MEASURED HEIGHT, and it must not read like one: the sentence over the list says so, "about" stands before every figure, and a
 * size that was not read is said in the line itself. Pure functions, no React.
 */
import { LOOSE, andWords, floorName } from './modelViewerWords';
import { lengthWords } from '../utils/planTools';

export const CEILING_NOTE = 'If everything hangs as high as it can. Heights are assumed. For the engineer to coordinate.';
/** `open` how many floors nobody worked out: they are named beside the places, and "0 places" is never said of them. */
export const ceilingButton = (n, open = 0) => `Ceiling: ${[n ? `${n} ${n === 1 ? 'place' : 'places'} to coordinate` : '', open ? `${open} ${open === 1 ? 'floor' : 'floors'} not worked out` : ''].filter(Boolean).join(', ')}`;
/** A sentence that does not name its floor gets the floor's name before it. */
export const saidOn = (levels, said) => (levels.some((l) => said.toLowerCase().includes(floorName(l).toLowerCase())) ? dot(said) : `${floorsName(levels)}: ${dot(said)}`);
/** Those floors, one line for each sentence: "3rd and 4th floor: ..." */
export function notLookedLines(rows) {
  const by = new Map();
  for (const r of Array.isArray(rows) ? rows : []) by.set(r.said, [...(by.get(r.said) || []), r.level]);
  return [...by].map(([said, levels]) => saidOn(levels, said));
}

const cap1 = (t) => t.charAt(0).toUpperCase() + t.slice(1);
const shortSheet = (s) => String(s).trim().replace(/\.00$/, '');
const UNREAD = /,?\s*size not (?:printed|read|known)$/i;

/** "duct 8x6" -> { word: 'duct', size: '8x6' }; "sanitary drain, size not printed" -> { word: 'sanitary drain', size: '' }; "beam 16 in deep" -> beam. */
function partOf(said) {
  const t = String(said || '').trim();
  const beam = /^beam\b\s*(.*)$/i.exec(t);
  if (beam) return { beam: true, word: 'beam', size: beam[1].replace(/\bin\b(?!\.)/, 'in.') };
  if (UNREAD.test(t)) return { word: t.replace(UNREAD, ''), size: '' };
  const m = /^([a-z][a-z ]*?[a-z])\s+([^a-z\s].*)$/i.exec(t);
  return m ? { word: m[1], size: m[2] } : { word: t, size: null };
}

// "duct 8x6", "sanitary drain, size not printed", "beam 16 in deep": the words this list knows how to put in a sentence
const KNOWN = /^(?:beam(?: [\d./ -]+in deep)?|(?:duct|(?:[a-z]+ ){0,3}drain)(?:,? size not (?:printed|read|known)| \d(?:[^a-z]|x(?= ?\d))*(?:in\b[^a-z]*)?)?)$/i;
const known = (p) => p.dropIn > 0 && (p.because || []).every((t) => KNOWN.test(String(t).trim())) && ((p.because || []).length > 1 || !p.said);
const dot = (t) => (/[.!?]$/.test(t) ? t : `${t}.`);
/** One place in words, without its floor. A kind of place this app does not know stands in the server's own words. "A duct (M-102) and a sanitary drain (P-203) cross. The ceiling comes down about 22 in. here. ..." */
export function ceilingLine(p) {
  if (p.said && !known(p)) return dot(p.said);
  const all = (p.because || []).map(partOf).filter((q) => q.word);
  const beams = all.filter((q) => q.beam);
  const sheets = [...new Set((p.sheets || []).map(shortSheet))];
  let lines = all.filter((q) => !q.beam);
  // the drawings are named in the order of the lines; where the two lists do not match, they are named after them
  const paired = sheets.length === 1 || sheets.length === lines.length;
  lines = lines.map((q, i) => ({ ...q, sheet: paired ? sheets[sheets.length === 1 ? 0 : i] : '' }));
  lines.sort((a, b) => (/duct/.test(b.word) ? 1 : 0) - (/duct/.test(a.word) ? 1 : 0));
  const said = [];
  const [a, b] = lines;
  const twins = lines.length === 2 && a.word === b.word && a.sheet === b.sheet;
  const under = beams.length ? ` under a beam${beams[0].size ? ` ${beams[0].size}` : ''}` : '';
  if (twins) said.push(`Two ${a.word}s${a.size && a.size === b.size ? ` ${a.size}` : ''}${a.sheet ? ` (${a.sheet})` : ''} cross${under}`);
  else if (lines.length > 1) said.push(`${cap1(andWords(lines.map((q) => `${/^[aeiou]/i.test(q.word) ? 'an' : 'a'} ${q.word}${q.size ? ` ${q.size}` : ''}${q.sheet ? ` (${q.sheet})` : ''}`)))} cross${under}`);
  else said.push(lines.length && under ? `A ${a.word}${a.size ? ` ${a.size}` : ''}${a.sheet ? ` (${a.sheet})` : ''} goes${under}` : 'Two lines cross');
  if (!/\.$/.test(said[0])) said[0] += '.';
  if (!paired && sheets.length) said.push(`Drawings ${andWords(sheets)}.`);
  said.push(`The ceiling comes down about ${p.dropIn} in. here.`);
  if (p.clearIn) said.push(`That leaves about ${lengthWords(p.clearIn)}. of height.`.replace(/ft\. of/, 'ft of'));
  const unread = lines.filter((q) => q.size === '');
  if (unread.length === 1) said.push(twins ? `The size of one ${a.word} was not read.` : `The size of the ${unread[0].word} was not read.`);
  else if (unread.length) said.push(twins ? `The sizes of the ${a.word}s were not read.` : 'Their sizes were not read.');
  return said.join(' ');
}

/** "5th, 6th and 7th floor"; four or more that follow each other: "Floors 5 to 10". */
export function floorsName(levels) {
  const names = (levels || []).map(floorName); const nos = names.map((t) => (/^(\d+)\w+ floor$/.exec(t) || [])[1]);
  if (names.length < 2 || !nos.every(Boolean)) return andWords(names);
  if (nos.length > 3 && nos.every((n, i) => !i || Number(n) === Number(nos[i - 1]) + 1)) return `Floors ${nos[0]} to ${nos[nos.length - 1]}`;
  return `${andWords(names.map((t) => t.replace(/ floor$/, '')))} floor`;
}
/** The drains that are too long to keep their fall under the slab, as places of the same list: one drain of a plan that serves several floors is said once. */
export function fallPlaces(rows) {
  const by = new Map();
  for (const r of Array.isArray(rows) ? rows : []) {
    const key = `${r.id.replace(/@[^@]*$/, '') || by.size}|${r.system}|${r.sheet}`;
    if (!by.has(key)) by.set(key, { r, levels: [], ids: [] });
    const g = by.get(key); if (!g.levels.includes(r.level)) g.levels.push(r.level); if (r.id) g.ids.push(r.id);
  }
  return [...by.values()].map(({ r, levels, ids }) => {
    const what = /\bdrain$/i.test(r.system) ? r.system : `${r.system} drain`.trim();
    return { level: levels[0], levels, at: null, dropIn: null, clearIn: null, because: [], sheets: [r.sheet], ids,
      said: `${/^[aeiou]/i.test(what) ? 'An' : 'A'} ${what}${r.sheet ? ` (${shortSheet(r.sheet)})` : ''} is too long to keep its fall under this slab.` };
  });
}
/** A line that passes through another on a plan that serves several floors comes once for each of them: it is one place. */
function oncePerPlan(places) {
  const by = new Map(); const out = [];
  for (const p of Array.isArray(places) ? places : []) {
    const key = p.dropIn || !(p.ids || []).length ? null : `${p.said}|${p.at}|${p.ids.map((id) => id.replace(/@[^@]*$/, '')).join()}`;
    const g = key && by.get(key);
    if (!g) { const q = { ...p }; out.push(q); if (key) by.set(key, q); continue; }
    g.levels = [...new Set([...(g.levels || [g.level]), ...(p.levels || [p.level])])]; g.ids = [...new Set([...g.ids, ...p.ids])];
  }
  return out;
}
/** That place on one of its floors: the lines of that floor alone. */
export function placeOnFloor(p, level) {
  const own = (p.ids || []).filter((id) => id.endsWith(`@${level}`));
  return { ...p, level, ids: own.length ? own : p.ids || [] };
}

/** The list: [{ level, floor, rows: [{ key, text, said, place, levels }] }]. `level` the key of the group. The floor with the worst place first, and on a floor the worst place first. */
export function ceilingList(places, noFall) {
  const by = new Map();
  [...oncePerPlan(places), ...fallPlaces(noFall)].map((p, i) => ({ p, i })).sort((a, b) => (b.p.dropIn || 0) - (a.p.dropIn || 0) || a.i - b.i).forEach(({ p, i }) => {
    // the same place on several floors is one row, under the names of them all
    const levels = p.levels && p.levels.length ? p.levels : [p.level]; const on = levels.join('|');
    if (!by.has(on)) by.set(on, []);
    by.get(on).push({ key: `${on}|${i}`, text: ceilingLine(p), place: p, levels });
  });
  return [...by].map(([level, rows]) => {
    // two places in the same words are told apart by their number
    const same = (r) => rows.filter((q) => q.text === r.text);
    const told = rows.map((r) => (same(r).length > 1 ? { ...r, text: `${r.text} (${same(r).indexOf(r) + 1} of ${same(r).length} like this on ${r.levels.length > 1 ? 'these floors' : 'this floor'}.)` } : r));
    const floor = floorsName(rows[0].levels);
    // on the picture, beside the floor's own name, what matters most comes first
    return { level, floor, rows: told.map((r) => { const down = `The ceiling comes down about ${r.place.dropIn} in. here.`; return { ...r, said: r.text.includes(down) ? `${down} ${r.text.replace(`${down} `, '').replace(down, '').trim()}` : r.text }; }) };
  });
}

const norm = (k) => String(k || '').replace(/_/g, ' ').toLowerCase();
const SHORT = { 'pipe run': 'pipes', 'plumbing stack': 'pipes', 'sprinkler run': 'sprinkler lines', 'sprinkler riser': 'sprinkler lines', 'duct run': 'ducts', 'duct riser': 'ducts' };

/**
 * What the building leaves out, first in few words and then in full. `rows` the server's own entries. An entry that names its `kinds` is one the
 * server has joined already; those get one short line: "Some pipes, sprinkler lines and ducts are not drawn.", on a floor only what is said of that floor.
 * Everything else (walls that are not drawn, electric: a whole trade) is always said in full, in the server's words: `always`. What is said of other
 * floors only waits behind "More". A row about lines that ARE drawn, at a place nobody confirmed, is not one of what is missing: said on its floor.
 */
export function notDrawnShort(rows, level = null) {
  const list = (Array.isArray(rows) ? rows : []).filter((n) => n && n.what && n.why);
  const elsewhere = (n) => level != null && (n.levels || []).length > 0 && !n.levels.includes(level);
  const folds = (n) => Array.isArray(n.kinds) && n.kinds.length > 0 && n.kinds.every((k) => SHORT[k]) && !LOOSE.test(n.what);
  const words = (from) => [...new Set(Object.values(SHORT))].filter((w) => from.some((n) => n.kinds.some((k) => SHORT[k] === w)));
  const more = list.filter(folds); const others = list.filter((n) => !folds(n) && elsewhere(n));
  const here = level == null ? [] : more.filter((n) => (n.levels || []).includes(level));
  const some = words(here.length ? here : more);
  const slab = !here.length && others.some((n) => norm(n.kind) === 'floor slab'); if (slab) some.push('parts of a floor slab');
  return {
    short: !some.length ? '' : here.length ? `Some ${andWords(some)} are not drawn on this floor.` : `Some ${andWords(some)} are not drawn${level == null ? '' : ' on other floors'}.`,
    more: list.filter((n) => folds(n) || others.includes(n)), always: list.filter((n) => !folds(n) && !others.includes(n)),
  };
}
