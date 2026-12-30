/**
 * THE TRADES IN THE 3D BUILDING, AS PURE FUNCTIONS: which button a part belongs to, what runs in a pipe or a duct, the colour it wears by
 * day and by night, and the words for it. No 3D library, no React.
 *
 * COLOUR IS NEVER ALONE. Two systems that a colour-blind person could take for each other differ in lightness or in pattern too: what is the
 * second line of a pair (the hot water that comes back, a standpipe, a vent, electric beside storm) is banded. Where a system was not read it has a colour of
 * its own (not a column's grey) and is said to be so: it is never guessed.
 */

/** The buttons, in the order they stand. What a floor stands on and is hung from is Structure; what makes rooms is Rooms. */
export const TRADES = [
  { key: 'rooms', label: 'Rooms', side: '#9A8A66', dark: '#A9B8C4' },
  { key: 'structure', label: 'Structure', side: '#4F7390', dark: '#5C97C4' },
  { key: 'pipes', label: 'Pipes', side: '#1B66D6', dark: '#5AA2FF' },
  { key: 'sprinkler', label: 'Sprinkler', side: '#F0520F', dark: '#FF7A3D' },
  { key: 'ducts', label: 'Ducts', side: '#5F87AE', dark: '#93B9DC' },
  { key: 'electric', label: 'Electric', side: '#C2188F', dark: '#FF7AD9' },
];

const KIND_TRADE = {
  wall: 'rooms', 'lighter wall': 'rooms', window: 'rooms', door: 'rooms', opening: 'rooms', stair: 'rooms', 'stair treads': 'rooms',
  column: 'structure', 'shear wall': 'structure', 'bearing wall': 'structure', 'braced frame': 'structure', 'structural post': 'structure', post: 'structure',
  beam: 'structure', header: 'structure', 'joist bay': 'structure', 'hold-down zone': 'structure', 'floor slab': 'structure',
  'plumbing stack': 'pipes', 'pipe run': 'pipes', 'sprinkler run': 'sprinkler', 'sprinkler riser': 'sprinkler', 'duct run': 'ducts', 'duct riser': 'ducts', 'conduit run': 'electric', 'electric riser': 'electric',
};
const norm = (x) => String(x == null ? '' : x).replace(/_/g, ' ').trim().toLowerCase();

/** The trade of a kind of part, or null for a kind nobody has heard of: that one is always shown. */
export const tradeOf = (kind) => KIND_TRADE[norm(kind)] || null;
/** The trades that run through a building: what the walls must not hide. */
export const RUNS = new Set(['pipes', 'sprinkler', 'ducts', 'electric']);
/** A phone's picture of one floor with more than one of them on: there the lines are a little thinner, and columns and walls stand low, or nobody finds a pipe. */
export const crowded = (wide, floor, on, all) => floor != null && wide < 600 && [...RUNS].filter((k) => on.has(k) && all.includes(k)).length > 1;

/** Which of its floor's three heights a part ends at: cut with the room walls, cut with the structure, or drawn as it is (all that hangs from the ceiling). */
export const hangs = (kind, flat = false) => { const k = norm(kind); return RUNS.has(tradeOf(k)) || k === 'other riser' || (!flat && (k === 'beam' || k === 'header' || k === 'joist bay')) || k === 'floor slab'; };
/** Kinds that say nothing about where the floor under them is. */
export const offFloor = (kind) => { const k = norm(kind); return hangs(k); };

/**
 * The systems: [by day, by night], the second colour of a banded one, and the words. `side` 3 to 1 or better on the paper board but for the ones the
 * trade draws light (gas, vent).
 */
const SYSTEMS = [
  ['cold water', 'pipes', 'Cold water', ['#1B66D6', '#5AA2FF']],
  ['hot water', 'pipes', 'Hot water', ['#C4123A', '#FF5C7A']],
  ['hot water return', 'pipes', 'Hot water return', ['#D97408', '#FFB15C'], ['#FFE2BD', '#7A3E05']],
  ['sanitary', 'pipes', 'Sanitary (waste)', ['#5A3512', '#9E7860']],
  ['sanitary and vent', 'pipes', 'Sanitary and vent', ['#5A3512', '#9E7860'], ['#B4C7A6', '#E4F0D8']],
  ['vent', 'pipes', 'Vent', ['#7F9A72', '#CFE3BF'], ['#DCE8D2', '#7E9670']],
  ['storm', 'pipes', 'Storm (rain water)', ['#00939E', '#19A9B8']],
  ['drain', 'pipes', 'Drain', ['#5B5F12', '#C3C95A']],
  ['gas', 'pipes', 'Gas', ['#D9A400', '#FFD84A']],
  ['sprinkler', 'sprinkler', 'Sprinkler', ['#F0520F', '#FF7A3D']],
  ['standpipe', 'sprinkler', 'Standpipe', ['#F0520F', '#FF7A3D'], ['#6B1C00', '#5E1A00']],
  ['electric', 'electric', 'Electric', ['#C2188F', '#FF7AD9'], ['#FFD9F1', '#7A0E58']],
  ['supply air', 'ducts', 'Supply air', ['#5F87AE', '#93B9DC']],
  ['return air', 'ducts', 'Return air', ['#8B6BB1', '#C3A6E6'], ['#E3D6F2', '#5B3F7C']],
  ['exhaust air', 'ducts', 'Exhaust air', ['#A9762F', '#EDC084']],
  ['outside air', 'ducts', 'Outside air', ['#3F9C5A', '#A6EDB9']],
];
const NOT_READ = {
  pipes: ['Pipes, system not read', ['#74406F', '#EBCBE5']], sprinkler: ['Sprinkler, system not read', ['#F0520F', '#FF7A3D']], ducts: ['Ducts, system not read', ['#33475A', '#F1F5F8']],
  electric: ['Electric', ['#C2188F', '#FF7AD9']],
};

/** What runs in a part: { key, trade, label, side, top, banded } for a pipe, a duct or a sprinkler line, by day or by night; null for anything else. */
export function systemOf(kind, system, dark = false) {
  const trade = tradeOf(kind);
  if (!RUNS.has(trade)) return null;
  const n = dark ? 1 : 0; const s = norm(system);
  const row = SYSTEMS.find((q) => q[0] === s && q[1] === trade) || SYSTEMS.find((q) => q[0] === s);
  if (row) return { key: `${trade}|${row[0]}`, trade, label: row[2], side: row[3][n], top: (row[4] || row[3])[n], banded: !!row[4] };
  const [label, c] = NOT_READ[trade];
  // a system this list does not know keeps the drawing's own word, in the colour of what was not read
  return { key: `${trade}|${s}`, trade, label: s ? `${s.charAt(0).toUpperCase()}${s.slice(1)}` : label, side: c[n], top: c[n], banded: false };
}
const rank = (key) => { const i = SYSTEMS.findIndex((q) => `${q[1]}|${q[0]}` === key); return i < 0 ? 99 : i; };

/** The small colour list of a floor: the systems on it, in the trade's order, only of the trades that are on. `keys` "pipes|cold water"... */
export function systemRows(keys, on, dark = false) {
  return [...new Set(keys || [])].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b)).map((key) => {
    const [trade, system] = key.split('|');
    const kind = { pipes: 'pipe run', sprinkler: 'sprinkler run', ducts: 'duct run', electric: 'conduit run' }[trade];
    return { ...systemOf(kind, system, dark), key };
  }).filter((r) => !on || on.has(r.trade));
}

/** The next set of trades on show. `all` the ones the building has. The last one is never put out: an empty picture tells nobody anything. */
export function tradeStep(on, all, action) {
  if (action.type === 'all') return new Set(all);
  if (action.type === 'only') return new Set([action.key]);
  const next = new Set(on);
  if (next.has(action.key)) next.delete(action.key); else next.add(action.key);
  return next.size ? next : new Set(on);
}

const LINE = { pipes: 'pipes', sprinkler: 'sprinkler pipes', ducts: 'ducts', electric: 'electric pipes', structure: 'structure', rooms: 'rooms' };
/** A trade the building has and this floor has not: "No ducts are drawn on this floor." */
export function tradesMissing(all, here, on) {
  const gone = (all || []).filter((k) => RUNS.has(k) && !here.has(k) && (!on || on.has(k))).map((k) => LINE[k]);
  if (!gone.length) return '';
  return `No ${gone.length < 2 ? gone[0] : `${gone.slice(0, -1).join(', ')} or ${gone[gone.length - 1]}`} are drawn on this floor.`;
}

/** Said on a floor where a trade has only its lines that go up: without the words the sideways ones look as if there were none. Of electric the server says what there is. */
export function onlyUp(kindsHere, on) {
  const has = (k) => kindsHere.includes(k);
  const some = [['pipes', 'plumbing stack', 'pipe run'], ['sprinkler', 'sprinkler riser', 'sprinkler run'], ['ducts', 'duct riser', 'duct run']]
    .filter(([k, up, run]) => has(up) && !has(run) && (!on || on.has(k))).map(([k]) => LINE[k]);
  if (!some.length) return '';
  return `Only the ${some.length < 2 ? some[0] : `${some.slice(0, -1).join(', ')} and ${some[some.length - 1]}`} that go up through the floors are drawn here, not the ones that run sideways.`;
}

const COMMON = { 'pipe run': 'pipe', 'plumbing stack': 'pipe', 'sprinkler run': 'sprinkler pipe', 'sprinkler riser': 'sprinkler pipe', 'duct run': 'duct', 'duct riser': 'duct', 'conduit run': 'electric pipe', 'electric riser': 'electric pipe', 'floor slab': 'floor slab', beam: 'beam', header: 'header' };
const cap1 = (t) => t.charAt(0).toUpperCase() + t.slice(1);
const end = (t) => { const s = String(t == null ? '' : t).trim(); return !s ? '' : /[.!?]$/.test(s) ? s : `${s}.`; };
/** How a drain falls: "Falls 1/4 in per foot toward the riser." From inches a foot: { in_per_ft: 0.25 }, a number, or words ("1/4 in per ft"); '' when it is not said or level. */
export function fallWords(slope) {
  const pitch = slope && typeof slope === 'object' ? slope.in_per_ft : slope;
  if (pitch == null || pitch === '') return '';
  const said = /^\s*(\d+\/\d+|\d*\.?\d+)/.exec(String(pitch));
  if (!said || !(parseFloat(said[1]) > 0)) return '';
  let inches = said[1];
  if (!inches.includes('/')) {
    let n = Math.round(parseFloat(inches) * 16); let d = 16;
    if (!n) return '';
    while (n % 2 === 0 && d > 1) { n /= 2; d /= 2; }
    inches = d === 1 ? String(n) : n > d ? `${Math.floor(n / d)} ${n % d}/${d}` : `${n}/${d}`;
  }
  return `Falls ${inches} in per foot toward the riser.`;
}
/** Whether the height of a part is proven: the file says so. With no word from it, it is not. */
export const heightProven = (x) => !!x && (x.height_confirmed === true || (x.height_confirmed !== false && !!x.height_status && !/not confirmed|assumed/i.test(String(x.height_status))));
const ASSUMED = 'Its height is assumed: as high as it can go under the slab.';
/** What the file says of a height, as it stands when it is proven. Where it is not, a guess is called one, and nothing is said of what the drawings do not print. */
function heightSaid(x) {
  const own = end(x.height_said);
  if (!own || heightProven(x)) return own;
  const rest = own.replace(/([.!?])\s+/g, '$1\n').split('\n');
  if (/ run$/.test(norm(x.kind))) return [ASSUMED, ...rest.filter((t) => !/^Drawn (?:as high|near|under)|print its height/i.test(t))].join(' ');
  return rest.map((t) => t.replace(/^The drawings don't print where it starts and ends\.$/i, 'Where it starts and ends was not read.').replace(/^(Where .*) is not printed\b/, '$1 was not read')).join(' ');
}
/** Whether a part speaks for itself: a line or a slab of the new model, or a beam drawn at its real depth. */
export const speaks = (x) => !!x && (!!x.placed_by || ['pipe run', 'sprinkler run', 'sprinkler riser', 'duct run', 'duct riser', 'conduit run', 'electric riser', 'floor slab'].includes(norm(x.kind)) || (norm(x.kind) in COMMON && (x.height_said != null || x.system != null || !!x.system_note)));

const inch = (t) => { const m = /^(\d+)(?:-(\d+)\/(\d+))?$|^(\d+)\/(\d+)$/.exec(t); return !m ? NaN : m[4] ? m[4] / m[5] : Number(m[1]) + (m[2] ? m[2] / m[3] : 0); };
/** What the file says of a size that is not printed on the line. A pipe with many risers names each of them: more than two are said as from the smallest to the largest. */
function sizeNote(said) {
  const m = /^(No size is printed for this pipe\.) (.+ in at risers? .+)$/.exec(String(said).trim());
  const sizes = m ? [...m[2].matchAll(/([\d/-]+) in at risers? /g)].map((q) => q[1]).sort((a, b) => inch(a) - inch(b)) : [];
  const named = m ? m[2].split(/, | and |; /).length : 0;
  if (named < 3 || !sizes.every((t) => inch(t) > 0)) return end(said);
  const [a, z] = [sizes[0], sizes[sizes.length - 1]];
  return `${m[1]} The ${named} risers on it are ${a === z ? `${a} in` : `${a} in to ${z} in`}.`;
}

/**
 * What a tap on a pipe, a duct, a sprinkler line, a beam or a slab says, before the drawing it is from:
 *   "Hot water pipe, 3rd floor. Size 2", as the drawings print it. Its height is assumed: as high as it can go under the slab."
 * What was not read is said to be not read: whether the drawings print it is not known.
 * `where` ", 3rd floor". Nothing is said that the file does not carry.
 */
export function lineSentence(x, where = '') {
  // what a person placed is on no drawing: the file says who placed it, and what he said of its size
  if (x.placed_by) return `${cap1(String(x.label || 'Riser'))}${where}. ${end(x.height_said)}`;
  const kind = norm(x.kind); const thing = COMMON[kind]; const s = norm(x.system);
  const up = kind === 'plumbing stack' || / riser$/.test(kind);
  const row = SYSTEMS.find((q) => q[0] === s);
  // "Sprinkler pipe" is said once, "Standpipe" is a whole word, "Supply air duct" is two
  const name = s === 'standpipe' ? 'standpipe' : s === 'sprinkler' || s === 'electric' || !s ? thing : `${row ? s : s} ${/sprinkler/.test(thing) ? 'pipe' : thing}`;
  const size = String(x.size == null ? '' : x.size).trim();
  const line = RUNS.has(tradeOf(kind));
  const tag = line && x.tag ? ` ${String(x.tag).trim()}` : '';
  const said = kind === 'floor slab' && x.height_said ? '' : x.size_note ? sizeNote(x.size_note) : size && x.size_said !== false ? `Size ${size}, as the drawings print it.`
    : `No size was read for it here.${line ? ' It is drawn as a plain line.' : ''}`;
  const unread = !s && line && !['sprinkler', 'electric'].includes(tradeOf(kind)) ? ` ${end(x.system_note) || 'What runs in it was not read.'}` : '';
  const height = [heightSaid(x) || (up ? 'It goes up through the floor.' : ''), /\bfalls\b/i.test(String(x.height_said || '')) ? '' : fallWords(x.pitch)].filter(Boolean).join(' ');
  // a sheet that no second look confirms: said with every line of it
  const place = x.place_note ? ` ${end(x.place_note)}` : '';
  return `${cap1(name)}${tag}${up ? ' going up' : ''}${where}.${place}${unread}${said ? ` ${said}` : ''}${height ? ` ${height}` : ''}`;
}
