/**
 * THE WORDS OF THE 3D VIEWER. Pure functions, no 3D library, no React: the
 * viewer (ModelViewer.web.jsx) imports them and the suite runs them directly.
 *
 * The model file names what each part IS in the contractor's drawing words
 * ("shear wall", "structural post", "hold-down zone", "FLOOR_3"). Here those
 * become the words a person who has never opened a drawing would use.
 */
import { SHEET_LEAD } from '../utils/sheetText';
import { LIGHTER_WALLS_LEGEND } from './modelViewerLook';
import { lineSentence, speaks } from './modelViewerTrades';

function ordinal(n) {
  const k = n % 100;
  if (k >= 11 && k <= 13) return `${n}th`;
  return `${n}${({ 1: 'st', 2: 'nd', 3: 'rd' })[n % 10] || 'th'}`;
}

// THE SERVER NAMES THE FLOORS: its list of the levels in the model ({ level, label }), learned when a model is opened. The words below are
// for a level it gave no name.
const LEARNED = new Map();
export function learnFloors(shown) {
  for (const f of Array.isArray(shown) ? shown : []) {
    const label = f && f.level ? String(f.label || '').trim() : '';
    if (label) LEARNED.set(String(f.level), label.charAt(0).toUpperCase() + label.slice(1).toLowerCase());
  }
}

/** "FLOOR_3" -> "3rd floor", "ROOF" -> "Roof", "SUB_CELLAR" -> "Sub-cellar". A cellar, a sub-cellar and a basement are three floors. */
export function floorName(level) {
  if (level == null || String(level).trim() === '') return 'Floor not stated';
  const s = String(level).trim();
  if (LEARNED.has(s)) return LEARNED.get(s);
  const up = s.toUpperCase();
  const num = up.match(/(\d+)/);
  if (/ROOF/.test(up)) return 'Roof';
  if (/BULKHEAD/.test(up)) return 'Bulkhead';
  const under = up.match(/^(SUB[\s_-]*)?(CELLAR|BASEMENT)[\s_-]*(\d*)$/);
  if (under) return `${under[1] ? `Sub-${under[2].toLowerCase()}` : under[2].charAt(0) + under[2].slice(1).toLowerCase()}${under[3] ? ` ${under[3]}` : ''}`;
  if (/^GROUND([\s_-]*(FLOOR|LEVEL))?$/.test(up)) return 'Ground floor';
  if (/MEZZ/.test(up)) return num && Number(num[1]) > 1 ? `Mezzanine ${num[1]}` : 'Mezzanine';
  if (num && /^(FLOOR|LEVEL|LVL|FL|STORY|STOREY)?[\s_-]*\d+$/.test(up)) return `${ordinal(Number(num[1]))} floor`;
  const t = s.replace(/[_-]+/g, ' ').toLowerCase();
  return t.charAt(0).toUpperCase() + t.slice(1);
}

/** The legend row for stairs. */
export const STAIR_LABEL = 'Stairs (as the drawings show them)';

// What each kind of part is called on screen, in the order the legend lists
// them. `key` is the model's own plain name for the kind (lower case).
const LEGEND = [
  { key: 'wall', label: 'Walls' },
  { key: 'lighter wall', label: LIGHTER_WALLS_LEGEND },
  { key: 'window', label: 'Windows' },
  { key: 'door', label: 'Doors' },
  { key: 'column', label: 'Columns (concrete)' },
  { key: 'opening', label: 'Openings in walls (no door drawn)' },
  { key: 'shear wall', label: 'Shear walls (extra-strong walls)' },
  { key: 'braced frame', label: 'Steel braces' },
  { key: 'bearing wall', label: 'Load-bearing walls (they hold up the floors above)' },
  { key: 'structural post', label: 'Posts' },
  { key: 'post', label: 'Posts' },
  { key: 'beam', label: 'Beams' },
  { key: 'header', label: 'Headers (beams over doors and windows)' },
  { key: 'joist bay', label: 'Floor framing' },
  { key: 'floor slab', label: 'Floor slabs' },
  { key: 'hold-down zone', label: 'Anchor spots (where walls are tied down)' },
  { key: 'plumbing stack', label: 'Pipes going up through floors' },
  { key: 'pipe run', label: 'Pipes' },
  { key: 'sprinkler run', label: 'Sprinkler' },
  { key: 'sprinkler riser', label: 'Sprinkler' },
  { key: 'duct run', label: 'Ducts' },
  { key: 'duct riser', label: 'Ducts' },
  { key: 'conduit run', label: 'Electric' },
  { key: 'electric riser', label: 'Electric' },
  { key: 'stair', label: STAIR_LABEL },
  { key: 'stair treads', label: STAIR_LABEL },
];

function legendKey(kind) {
  return String(kind == null ? '' : kind).replace(/_/g, ' ').trim().toLowerCase();
}

/**
 * The legend rows for the kinds that are really in the model.
 * `found` is a Map of kind -> a colour string ('#aabbcc'). Two kinds that
 * share a label ('post' and 'structural post') become one row.
 */
export function legendRows(found) {
  const rows = [];
  const used = new Set();
  const seen = new Set();
  for (const item of LEGEND) {
    for (const [kind, color] of found) {
      if (legendKey(kind) !== item.key || seen.has(kind)) continue;
      seen.add(kind);
      if (used.has(item.label)) { rows.find((r) => r.label === item.label).kinds.push(kind); continue; }
      used.add(item.label);
      rows.push({ label: item.label, color, kinds: [kind] });
    }
  }
  // A kind this list does not know is shown in its own words, never hidden.
  for (const [kind, color] of found) {
    // A printed-area label is not painted (it is a label's box, not a room): its words are on the picture, so no colour row.
    if (seen.has(kind) || !legendKey(kind) || legendKey(kind) === 'area label' || legendKey(kind) === 'apartment label') continue;
    const t = legendKey(kind);
    rows.push({ label: t.charAt(0).toUpperCase() + t.slice(1), color, kinds: [kind] });
  }
  return rows;
}

// What each kind of part is called in a sentence, in the order a person would look for it. Kinds that are one thing in words share a row.
export const KIND_WORDS = [
  [['wall', 'lighter wall'], 'walls'], [['door'], 'doors'], [['window'], 'windows'], [['column'], 'columns'],
  [['structural post', 'post'], 'posts'], [['stair', 'stair treads'], 'stairs'], [['shear wall'], 'shear walls'],
  [['bearing wall'], 'load-bearing walls'], [['braced frame'], 'steel braces'], [['opening'], 'openings'],
  [['plumbing stack', 'pipe run'], 'pipes'], [['sprinkler run', 'sprinkler riser'], 'sprinkler pipes'], [['duct run', 'duct riser'], 'ducts'], [['conduit run', 'electric riser'], 'electric pipes'],
  [['beam'], 'beams'], [['header'], 'headers'], [['joist bay'], 'floor framing'], [['floor slab'], 'floor slabs'],
  [['hold-down zone'], 'anchor spots'],
];

/** ['a','b','c'] -> "a, b and c". */
export function andWords(xs) {
  const l = (xs || []).filter(Boolean);
  return l.length < 2 ? l.join('') : `${l.slice(0, -1).join(', ')} and ${l[l.length - 1]}`;
}

/** The kinds a floor really holds, as words in that order: ["walls", "doors", "stairs"]. Labels are not parts and are left out. */
export function kindWords(kinds) {
  const have = new Set([...(kinds || [])].map((k) => legendKey(k)));
  return KIND_WORDS.filter(([ks]) => ks.some((k) => have.has(k))).map(([, w]) => w);
}

const NOUNS = [
  [/shear walls?/, 'shear wall'], [/braced frames?/, 'steel brace'], [/bearing walls?/, 'load-bearing wall'],
  [/structural posts?|posts?/, 'post'], [/beams?/, 'beam'], [/headers?/, 'header'],
  [/joist bays?/, 'floor-framing area'], [/hold-down zones?/, 'anchor spot'],
  [/plumbing stacks?/, 'pipe'], [/slab openings?/, 'opening in a floor'], [/stairs?/, 'stair'], [/area labels?/, 'room label'], [/apartment labels?/, 'apartment name'], [/stack tags?/, 'pipe tag'],
  [/columns?/, 'column'], [/doors?/, 'door'], [/windows?/, 'window'], [/openings?/, 'opening'],
  [/walls?/, 'wall'],
];

function plural(noun, n) {
  if (n === 1) return noun;
  if (noun === 'opening in a floor') return 'openings in floors';
  if (/(ss|ch|sh|x)$/.test(noun)) return `${noun}es`;
  return `${noun}s`;
}

/** "3 shear wall on S-104" -> { n: 3, noun: "shear wall", m: the parts of the text }, or null. */
function partsOf(what) {
  const m = String(what == null ? '' : what).trim().match(/^(\d+)\s+(.*?)(\s+on\s+.+)?$/i);
  if (!m) return null;
  const rest = m[2].toLowerCase();
  const hit = NOUNS.find(([re]) => new RegExp(`^(?:${re.source})$`).test(rest));
  return { n: Number(m[1]), noun: hit ? hit[1] : rest, m };
}

/** How many: "3 beams". A wall is read in as many pieces as its lines have, so pieces of wall are "some walls", never a number of them. */
const howMany = (n, noun) => (n > 1 && /\bwall$/.test(noun) ? `some ${plural(noun, n)}` : `${n} ${plural(noun, n)}`);

/** "3 beam on S-104" -> "3 beams (drawing S-104)". */
export function partsText(what) {
  const p = partsOf(what);
  if (!p) return String(what == null ? '' : what).trim();
  const { n, noun, m } = p;
  return `${howMany(n, noun).replace(/^s/, 'S')}${m[3] ? m[3].replace(/^\s+on\s+/i, ' (drawing ') + ')' : ''}`;
}

/** The server's reason for leaving a part out, said plainly. */
export function whyText(why, noun = '', plain = false) {
  if (plain && why) return String(why).trim().replace(/\.$/, '');          // a server that says its reasons in plain words itself (`plain` on the row)
  const t = String(why == null ? '' : why).toLowerCase();
  // Walls and columns are drawn, from the architect's floor plans: these ones stand on an engineer's drawing.
  if (/no model of this kind/.test(t) && /^(wall|column)$/.test(noun)) return "they were read from an engineer's drawing, and we draw these only from the floor plans";
  if (/no plan of this level was read/.test(t)) return 'no plan of it could be read in, so nothing of it can be drawn';
  if (/only one floor/.test(t)) return 'the drawings show this stair on only one floor';
  if (/more than one stair/.test(t)) return 'the drawings show more than one stair close together on the next floor';
  if (/overlaps the nearest stair|lies outside the nearest read outline/.test(t)) return 'the stair does not line up with the one on the floor above or below';
  if (/nearest stair on/.test(t)) return 'the stair is not in the same place on the floor above or below';
  if (/two different stairs/.test(t)) return 'the drawings name this stair differently on the floor above or below';
  if (/no drawn flight|nothing proves a stair/.test(t)) return 'the drawing names a stair here but does not draw its steps';
  if (/no tread line can be read|a picture/.test(t)) return 'the drawing is a picture, so its steps cannot be read';
  if (/names disagree/.test(t)) return 'the drawing names this stair two ways';
  if (/as near one stair as another/.test(t)) return 'the drawing does not say which stair this name belongs to';
  if (/no plan in the model/.test(t)) return 'this is the highest floor of the stair that has a plan in the model; the floor above has none, so nothing above it is drawn';
  if (/apartment table|no position in the room/.test(t)) return 'its size is printed in a table, not on the room itself, so it has no place to draw';
  if (/no pipe circle/.test(t)) return 'we could not follow the pipe from its tag to the pipe itself';
  if (/below the slab/.test(t)) return 'they are under the lowest floor, and the drawings give no height there';
  if (/may show another version of this floor/.test(t)) return 'this drawing does not match the architect\'s plan and may show another version of this floor';
  if (/does not register|not placed on the architectural plan|registration not/.test(t)) return 'we could not line this drawing up with the floors under it';
  if (/no model of this kind/.test(t)) return 'we do not draw this kind of part yet';
  if (/names no level/.test(t)) return 'the drawing does not say which floor it is';
  if (/no registered polygon/.test(t)) return 'we could not tell where it sits on the floor plan';
  if (/scale/.test(t)) return 'the drawing does not say its size clearly';
  if (/not convex/.test(t)) return 'the shape is too complicated to draw yet';
  if (/a line, not an outline/.test(t)) return 'the drawing shows only a line';
  if (/no geometry/.test(t)) return 'the drawing has no shape for it';
  if (/no footprint/.test(t)) return 'the drawing does not show where it stands';
  return 'the drawing does not give enough yet';
}

/**
 * The server's rows for what is really not on the picture. A wall that is drawn as the strong wall in its place, or once instead of twice, IS
 * on it (a server from before this was told apart still sends such rows).
 */
const leftOut = (refused) => (Array.isArray(refused) ? refused : [])
  .filter((r) => r && (r.what || r.why) && !/drawn once|not drawn twice/i.test(String(r.why || '')));

/** One calm line: "Some parts are not shown yet (3 beams, 2 posts)." or '' when nothing is left out. */
export function notShownLine(refused) {
  const rows = leftOut(refused);
  if (!rows.length) return '';
  // One figure for each kind, whatever drawings it is on; the parts of the building first, the most of them first, and the printed
  // names last: what a person would miss is what is said.
  const by = new Map();
  for (const r of rows) {
    const m = partsOf(r.what);
    const noun = m ? m.noun : String(r.what == null ? '' : r.what).trim();
    if (!by.has(noun)) by.set(noun, { noun, n: 0, bare: !m });
    by.get(noun).n += m ? m.n : 0;
  }
  const names = [...by.values()].sort((a, b) => /label|tag$/.test(a.noun) - /label|tag$/.test(b.noun) || b.n - a.n)
    .map((q) => (q.bare ? q.noun : howMany(q.n, q.noun))).filter(Boolean);
  const shown = names.slice(0, 3).join(', ');
  return `Some parts are not shown yet${shown ? ` (${shown}${names.length > 3 ? ', and more' : ''})` : ''}.`;
}

/**
 * The levels the drawings print a height for that are NOT in the model, in plain words, bottom to top.
 * `missing` is the server's [{ level, label, why }]. "5th floor, 6th floor, 7th floor and roof".
 */
export function missingLevelsList(missing) {
  const names = (Array.isArray(missing) ? missing : []).filter((m) => m && m.level).map((m) => floorName(m.level).toLowerCase());
  if (!names.length) return '';
  return names.length === 1 ? names[0] : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`;
}

const missingLevelsCount = (missing) => (Array.isArray(missing) ? missing : []).filter((m) => m && m.level).length;

/** The one sentence above the building: it says the building shown is not the whole building. */
export function missingLevelsLine(missing) {
  const list = missingLevelsList(missing);
  return list ? `Not in this model: ${list}. The drawings show ${missingLevelsCount(missing) === 1 ? 'this floor' : 'these floors'}. "More detail" below says why.` : '';
}

/** The rows under "More detail" for the missing levels: [{ text, why }]. */
export function missingLevelRows(missing) {
  return (Array.isArray(missing) ? missing : []).filter((m) => m && m.level)
    .map((m) => ({ text: floorName(m.level), why: whyText(m.why, '', m.plain === true) }));
}

/**
 * What the model leaves out ON PURPOSE, said plainly: the server's [{ kind, what, why }] for the kinds of part it holds
 * none of. "Walls are not drawn: these drawings have no wall layers, so no wall is read from them."
 * What is left out floor by floor, of one trade and for one reason, is one line that names the floors and the drawings.
 */
const SHEET = new RegExp(`\\b${SHEET_LEAD}[A-Z]{1,3}-\\d{1,4}(?:\\.\\d{1,2})?\\b`, 'g');
const PLACE = / ((?:on|in|under) (?:the|floors?) .+)$/;
/** "on the 2nd floor, the 3rd floor and the roof": the same small word is said once. */
const places = (list) => andWords([...new Set(list)].map((p, i, a) => (i && p.split(' ')[0] === a[i - 1].split(' ')[0] ? p.replace(/^\w+ /, '') : p)));
/** The server's row about lines that are drawn on the sheet of an earlier plan: "Sprinkler lines at a confirmed place on the 2nd floor". */
export const LOOSE = / at a confirmed place(?= |$)/;
export function notDrawnLines(notDrawn) {
  const rows = [];
  for (const n of (Array.isArray(notDrawn) ? notDrawn : []).filter((q) => q && q.what && q.why)) {
    const said = String(n.what).trim(); const why = String(n.why).trim().replace(/\.$/, '');
    if (LOOSE.test(said)) {
      const own = why.replace(/,? and (?:its|their) place is not confirmed\.[^]*$/, '');
      rows.push({ all: `${said.replace(LOOSE, '')} are drawn, but their place is not confirmed: ${own.replace(/(\d)\.00\b/g, '$1')}.` }); continue;
    }
    // an entry that names its `kinds` was joined by the server: its floors and drawings stand as they are
    if (Array.isArray(n.kinds) && n.kinds.length) { rows.push({ what: said, why, joined: true }); continue; }
    const at = / run$/.test(String(n.kind || '')) ? PLACE.exec(said) : null;
    if (!at) { rows.push({ what: said, why, at: [], sheets: [] }); continue; }
    const what = said.slice(0, at.index); const sheets = why.match(SHEET) || []; const like = `${what}|${why.replace(SHEET, '#')}`;
    const same = sheets.length === 1 && rows.find((r) => r.like === like);
    if (same) { same.at.push(at[1]); same.sheets.push(...sheets); } else rows.push({ what, why, at: [at[1]], like, sheets });
  }
  return rows.map((r) => {
    if (r.all) return r.all;
    if (/^electric$/i.test(r.what)) return `Electric: ${r.why}.`;
    const head = r.what.replace(/ that .*$/, '');
    if (r.joined) return `${r.what} are not drawn: ${r.why}.`;
    const why = r.at.length > 1 ? r.why.replace(SHEET, andWords([...new Set(r.sheets)])) : r.why;
    return `${r.what} ${/s$/i.test(head) || / and /.test(head) ? 'are' : 'is'} not drawn${r.at.length ? ` ${places(r.at)}` : ''}: ${why}.`;
  });
}

/** What IS drawn, from the kinds a floor (or the building) holds, each named only when it is there: "the stairs and the room names". */
export function whatIsHere(kinds) {
  const have = new Set([...(kinds || [])].map((k) => legendKey(k)));
  const parts = kindWords(kinds);
  if (have.has('apartment label')) parts.push('the apartment names the plans print');
  else if (have.has('area label')) parts.push('the room names the plans print');
  return parts.length ? `What you can see: ${andWords(parts)}.` : '';
}

/** The rows under "More detail": [{ text, why }]. */
export function notShownRows(refused) {
  // The same thing left out of the same drawing for the same reason is one line, however many ways the server found to say why.
  const by = new Map();
  for (const r of leftOut(refused)) {
    const p = partsOf(r.what);
    const why = whyText(r.why, p ? p.noun : '', r.plain === true);
    const on = p && p.m[3] ? p.m[3] : '';
    const key = [p ? p.noun : r.what, on, why].join('|');
    if (!by.has(key)) by.set(key, { n: 0, what: r.what, noun: p && p.noun, on, why });
    by.get(key).n += p ? p.n : 0;
  }
  return [...by.values()].map((q) => ({ text: partsText(q.noun ? `${q.n} ${q.noun}${q.on}` : q.what), why: q.why }));
}

/** The 3D words for the view-the-parts tap: "Beam, 2nd floor". */
export function tappedLine(name, where, note) {
  const w = where ? String(where) : '';
  const line = w ? `${name}, ${floorName(w)}` : String(name || '');
  return note ? `${line}. ${String(note).replace(/^./, (c) => c.toUpperCase())}.` : line;
}

// Building order when the model carries no heights: sub-cellar, cellar, basement, ground, 1st..Nth, mezzanine above the
// highest numbered floor, roof, bulkhead.
export function buildingRank(level) {
  const up = String(level == null ? '' : level).toUpperCase();
  const num = up.match(/(\d+)/);
  const n = num ? Number(num[1]) : 0;
  if (/BELOW|FOUNDATION|FOOTING/.test(up)) return -6000;
  if (/CELLAR|BASEMENT/.test(up)) return -1000 * (1 + (/CELLAR/.test(up) ? 1 : 0) + (/SUB/.test(up) ? 2 : 0)) - n;
  if (/^GROUND/.test(up)) return 0.5;
  if (/BULKHEAD/.test(up)) return 3000;
  if (/ROOF/.test(up)) return 2000;
  if (/MEZZ/.test(up)) return 1000 + n;
  return n;
}

/**
 * Floors bottom to top. `elevation` (Map level -> height in feet, from the model) wins when every
 * floor has one and the heights tell floors apart; otherwise the building-order rank is used.
 */
export function orderFloors(levels, elevation) {
  const list = [...levels];
  const rank = (a, b) => buildingRank(a) - buildingRank(b) || String(a).localeCompare(String(b));
  const ys = elevation ? list.map((l) => elevation.get(l)) : [];
  const usable = elevation && list.length > 1 && ys.every((y) => Number.isFinite(y)) && new Set(ys.map((y) => Math.round(y * 10))).size === list.length;
  if (!usable) return list.sort(rank);
  return list.sort((a, b) => elevation.get(a) - elevation.get(b) || rank(a, b));
}

/** The drawings mark many more doors than are drawn here: that is not "some". `m` { marked, drawn }. */
export const mostDoorsGone = (m) => Boolean(m && m.marked >= 4 && m.drawn * 2 < m.marked);

/**
 * What a tapped legend row says: "Posts: 45 drawn on the 2nd floor." It is what is DRAWN, never the floor's own count: a door or a
 * window the reader missed is on the drawing all the same, and the answer says so. A number is said only of things a person can count:
 * a wall is drawn in as many pieces as its lines have, and one column stands on every floor of the building. `marks` how many doors the
 * drawings mark there and how many are drawn: asked about the doors, the answer is the one that stands under the picture.
 */
export function legendNote(label, count, level, marks = null) {
  const name = String(label).replace(/\s*\(.*\)\s*$/, '');
  const where = level == null ? 'in the whole building' : `on the ${floorName(level).toLowerCase() === 'roof' ? 'roof' : floorName(level).replace(/^./, (c) => c.toLowerCase())}`;
  const missed = name === 'Doors' && marks && marks.marked > 0 && !count ? ' The drawings show some.' : name === 'Doors' && mostDoorsGone(marks) ? ' Most doors are not drawn.'
    : /^(Doors|Windows|Openings in walls)$/.test(name) ? ` The drawings may show more${name === 'Windows' ? ' or fewer' : ''}.` : '';
  const things = /^(Doors|Windows|Openings in walls)$/.test(name) || (level != null && /^(Columns|Posts|Pipes going up through floors)$/.test(name));
  if (count > 0 && !things) return `The ${name.replace(/^./, (c) => c.toLowerCase())} ${where} are lit up.`.replace(/framing (.*) are lit/, 'framing $1 is lit');
  return count > 0 ? `${name}: ${count} drawn ${where}.${missed}` : `${name}: none drawn ${where}.${missed}`;
}

// ── a tap on a part: what it is, where, and which drawing it is on ───────────────────────────────────────────────────
function sheetSaid(sheet) {
  const t = String(sheet == null ? '' : sheet).trim();
  return t ? `Drawing ${t}.` : '';
}
const cap1 = (t) => String(t).replace(/^./, (c) => c.toUpperCase());

/**
 * The drawing a part was READ from, and the plan it stands on. The structure and the pipes are read from their own drawings and laid
 * on the architect's plan: `sheet` is that plan, `read_sheet` (or the start of the part's label, in a model made before it was
 * written: "S-104.00 beam") the drawing somebody has to open to check the part. A wall's label starts with its TYPE ("W2 wall"), and a
 * post's can start with a mark ("HD4 post"): only a structural part whose label starts the way a drawing is numbered (a dash, or three
 * figures) names a drawing.
 */
const READ_FROM = new RegExp(`^\\s*(${SHEET_LEAD}[A-Z]{1,3}(?:-\\d+|\\d{3,})(?:\\.\\d+)?)\\s+\\S`);
const OWN_PLAN = new Set(['wall', 'lighter wall', 'door', 'window', 'opening', 'stair', 'stair treads', 'area label', 'apartment label', 'plumbing stack']);
export function sheetWords(ex) {
  const x = ex || {};
  const on = String(x.sheet == null ? '' : x.sheet).trim();
  const m = OWN_PLAN.has(legendKey(x.kind || x.class)) ? null : READ_FROM.exec(String(x.label == null ? '' : x.label));
  const from = String(x.read_sheet || (m ? m[1] : '')).trim();
  if (from && on && from !== on) return `Read from drawing ${from} and placed on the floor plan, drawing ${on}.`;
  if (!from && on && legendKey(x.kind || x.class) === 'plumbing stack') return `Read from the plumbing drawings and placed on the floor plan, drawing ${on}.`;
  return sheetSaid(from || on);
}

// The names of the kinds that have no sentence of their own, the same words the colour list uses.
const TAP_NAMES = { 'plumbing stack': 'Pipe', 'joist bay': 'Floor framing', 'hold-down zone': 'Anchor spot', 'structural post': 'Post', post: 'Post', 'bearing wall': 'Load-bearing wall', 'braced frame': 'Steel brace' };

/**
 * THE SIZE OF A DOOR OR A WINDOW: only one the drawings PRINT, and where: beside it, or in the schedule row of its mark. Two printed
 * sizes that differ are both said. A width measured off the lines is never a size: it is not said at all.
 * { size: ", 3 ft wide and 7 ft high", said: "This size is printed beside it, on drawing A-102.00.", sheet }
 */
export function sizeWords(x, thing, inches) {
  const len = (v) => { const n = Number(v); return v != null && Number.isFinite(n) && n > 0 ? (typeof inches === 'function' ? inches(n) : `${n} in`) : ''; };
  const both = (w, h) => (len(w) ? `${len(w)} wide${len(h) ? ` and ${len(h)} high` : ''}` : '');
  const size = both(x.size_w_in, x.size_h_in);
  if (!size) return { size: '', said: 'Its size was not read.', sheet: '' };
  const type = x[`${thing}_type`] ? `, type ${x[`${thing}_type`]}` : '';
  const from = String(x.size_sheet || '').trim();
  const on = from ? `${x.size_from === 'schedule' && !type ? '' : ','} on drawing ${from}` : '';
  const said = x.size_from === 'schedule' ? `This size is in the ${thing} schedule${type}${on}.` : `This size is printed beside it${on}.`;
  const other = both(x.size_other_w_in, x.size_other_h_in);
  return { size: `, ${size}`, said: other ? `${said} The ${thing} schedule says ${other}. The two do not agree, so ask before you order.` : said, sheet: from };
}

/**
 * What a tap on a part says, in plain words, from the part's own extras. Never a door unless the part's kind is "door".
 * `name` is the generic name for kinds that have no sentence of their own (the app's plainPart name); `inches` turns
 * 36 into "3 ft" (the app's length words). Every sentence names the floor and the drawing when the model carries them.
 *   "Door, 3 ft wide and 7 ft high, 2nd floor. This size is printed beside it, on drawing A-102.00."
 * `noWindows`: no window was read on this floor, so a piece drawn as wall can be a window of the drawing, and the answer says so.
 */
export function tapSentence(ex, name, inches, { noWindows = false } = {}) {
  const x = ex && typeof ex === 'object' ? ex : {};
  const kind = legendKey(x.kind || x.class);
  const status = legendKey(x.status);
  const where = x.level ? `, ${floorName(x.level)}` : '';
  const note = x.typical_note ? ` ${cap1(String(x.typical_note).trim().replace(/\.$/, ''))}.` : '';
  const sheet = sheetWords(x);
  const tail = `${note}${sheet ? ` ${sheet}` : ''}`;
  const unconfirmed = x.height_confirmed === false ? ' Its height is not confirmed.' : '';
  if (kind === 'door') {
    const z = sizeWords(x, 'door', inches);
    const swing = x.swing === 'drawn' ? ' The open door is shown the way the drawing draws it.' : '';
    return `Door${!z.size && x.door_type ? ` type ${x.door_type}` : ''}${z.size}${where}. ${z.said}${swing}${z.sheet && z.sheet === String(x.sheet || '').trim() ? note : tail}`;
  }
  if (kind === 'column') return `Column${where}.${unconfirmed}${tail}`;
  if (kind === 'window' || (kind === 'wall' && status === 'window')) {
    const z = sizeWords(x, 'window', inches);
    return `Window${!z.size && x.window_type ? ` type ${x.window_type}` : ''}${z.size}${where}. ${z.said} The window was read from lines, so check it on the drawing.${tail}`;
  }
  if (kind === 'opening') return `Opening in a wall${where}. No door is drawn here. Its size was not read.${tail}`;
  if (x.above_opening === true && / ?wall$/.test(kind)) return `Wall above a door or opening${where}. It is the part over the gap, not a wall of its own.${tail}`;
  if (kind === 'wall') {
    const open = noWindows ? ' No window was read on this floor, so this can be one.' : '';
    if (status === 'unproven') return `Wall${where}.${open} Lighter wall: read from the drawing, length not confirmed.${unconfirmed}${tail}`;
    const type = x.wall_type || (status === 'typed' && x.tag) || '';
    // a wall whose tag is not settled says what the takeoff says of it ("tagged P2, being asked: ...")
    const said = x.type_note ? cap1(String(x.type_note).trim().replace(/\.$/, '')) : '';
    const lead = /^furring$/i.test(type) ? `Thin wall layer in front of a wall${where}.${said ? ` ${said}.` : ''}` : type ? `Wall of type ${type}${where}.${said ? ` ${said}.` : ''}`
      : said ? `Wall${where}. ${said}.` : `Wall${where}. Its type is not stated.`;
    return `${lead}${open}${unconfirmed}${tail}`;
  }
  if (kind === 'beam' && !speaks(x) && x.z_top_ft != null && x.z_bottom_ft != null) {
    const deep = /^\s*(\d+(?:[ .\/-]\d+)*)\s*in deep/.exec(String(x.height_status || ''));
    const size = deep ? `${deep[1]} inches deep, as the beam list prints it.` : 'No size was read for it here.';
    return `Beam${x.tag ? ` ${x.tag}` : ''}${where}. ${size} It hangs under the floor it holds up.${unconfirmed}${tail}`;
  }
  if (speaks(x)) return `${lineSentence(x, where)}${x.placed_by ? '' : tail}`;
  const own = TAP_NAMES[kind] ? `${TAP_NAMES[kind]}${x.tag ? ` ${String(x.tag)}` : ''}` : name || 'Part of the building';
  // An outline lying on the floor has no height at all to confirm; what stands up is drawn floor to floor.
  const height = x.z_top_ft == null && 'z_top_ft' in x ? ' Only its outline is drawn: the drawing does not say how high it is.' : unconfirmed;
  const solid = kind === 'shear wall' || kind === 'bearing wall' ? ' A doorway through it may not be shown.' : '';
  return `${tappedLine(own, x.level, '')}.${kind === 'stair' || kind === 'stair treads' ? '' : height}${solid}${tail}`;
}

/** What a tap on a printed name says: that home or that room, never whatever stands behind the name. */
export function nameSentence({ text, apartment, level, sheet } = {}) {
  const where = level ? `, ${floorName(level)}` : '';
  const on = sheetSaid(sheet);
  const what = apartment ? `Apartment ${text}${where}.` : `${text}${where}. The drawing prints this name here. The room itself can be right beside it.`;
  return `${what}${on ? ` ${on}` : ''}`;
}
