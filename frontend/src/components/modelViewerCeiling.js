/**
 * WHERE THE CEILING COMES DOWN. Where a duct and a drain, or two ducts, cross, one goes under the other and the ceiling goes under both. The
 * server names those places (cleaned by planTools); here they become a list a person can read: by floor, worst first, one plain line each.
 *
 * NOTHING HERE IS A MEASURED HEIGHT, and it must not read like one: the sentence over the list says so, "about" stands before every figure, and a
 * size that was not read is said in the line itself. Pure functions, no React.
 */
import { andWords, floorName } from './modelViewerWords';
import { lengthWords } from '../utils/planTools';

export const CEILING_NOTE = 'If everything hangs as high as it can. Heights are assumed. For the engineer to coordinate.';
export const ceilingButton = (n) => `Ceiling: ${n} ${n === 1 ? 'place' : 'places'} to coordinate`;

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

/** One place in words, without its floor: "A duct (M-102) and a sanitary drain (P-203) cross. The ceiling comes down about 22 in. here. ..." */
export function ceilingLine(p) {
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

/** The list: [{ level, floor, rows: [{ key, no, text, said, place }] }]. The floor with the worst place first, and on a floor the worst place first. */
export function ceilingList(places) {
  const by = new Map();
  (Array.isArray(places) ? places : []).map((p, i) => ({ p, i })).sort((a, b) => b.p.dropIn - a.p.dropIn || a.i - b.i).forEach(({ p, i }) => {
    if (!by.has(p.level)) by.set(p.level, []);
    by.get(p.level).push({ key: `${p.level}|${i}`, text: ceilingLine(p), place: p });
  });
  return [...by].map(([level, rows]) => {
    // two places in the same words are told apart by their number
    const same = (r) => rows.filter((q) => q.text === r.text);
    const told = rows.map((r) => (same(r).length > 1 ? { ...r, text: `${r.text} (${same(r).indexOf(r) + 1} of ${same(r).length} like this on this floor.)` } : r));
    const floor = floorName(level);
    // on the picture, beside the floor's own name, what matters most comes first
    return { level, floor, rows: told.map((r) => { const down = `The ceiling comes down about ${r.place.dropIn} in. here.`; return { ...r, said: `${down} ${r.text.replace(`${down} `, '').replace(down, '').trim()}` }; }) };
  });
}

const SHORT = { 'pipe run': 'pipes', 'plumbing stack': 'pipes', 'sprinkler run': 'sprinkler lines', 'sprinkler riser': 'sprinkler lines', 'duct run': 'ducts', 'duct riser': 'ducts' };

/**
 * What the building leaves out, first in few words and then in full. `rows` the server's own entries. An entry that names its `kinds` is one the
 * server has joined already; those get one short line: "Some pipes, sprinkler lines and ducts are not drawn.", on a floor only what is said of that floor.
 * Everything else (walls that are not drawn, electric: a whole trade) is always said in full, in the server's words: `always`.
 */
export function notDrawnShort(rows, level = null) {
  const list = (Array.isArray(rows) ? rows : []).filter((n) => n && n.what && n.why);
  const folds = (n) => Array.isArray(n.kinds) && n.kinds.length > 0 && n.kinds.every((k) => SHORT[k]);
  const words = (from) => [...new Set(Object.values(SHORT))].filter((w) => from.some((n) => n.kinds.some((k) => SHORT[k] === w)));
  const more = list.filter(folds);
  const here = level == null ? [] : more.filter((n) => (n.levels || []).includes(level));
  const some = words(here.length ? here : more);
  return {
    short: !some.length ? '' : here.length ? `Some ${andWords(some)} are not drawn on this floor.` : `Some ${andWords(some)} are not drawn${level == null ? '' : ' on other floors'}.`,
    more, always: list.filter((n) => !folds(n)),
  };
}
