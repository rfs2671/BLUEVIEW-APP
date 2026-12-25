/**
 * THE WORDS OF THE 3D VIEWER. Pure functions, no 3D library, no React: the
 * viewer (ModelViewer.web.jsx) imports them and the suite runs them directly.
 *
 * The model file names what each part IS in the contractor's drawing words
 * ("shear wall", "structural post", "hold-down zone", "FLOOR_3"). Here those
 * become the words a person who has never opened a drawing would use.
 */
import { LIGHTER_WALLS_LEGEND } from './modelViewerLook';

function ordinal(n) {
  const k = n % 100;
  if (k >= 11 && k <= 13) return `${n}th`;
  return `${n}${({ 1: 'st', 2: 'nd', 3: 'rd' })[n % 10] || 'th'}`;
}

/** "FLOOR_3" -> "3rd floor", "ROOF" -> "Roof", "MEZZANINE" -> "Mezzanine". */
export function floorName(level) {
  if (level == null || String(level).trim() === '') return 'Floor not stated';
  const s = String(level).trim();
  const up = s.toUpperCase();
  const num = up.match(/(\d+)/);
  if (/ROOF/.test(up)) return 'Roof';
  if (/BULKHEAD/.test(up)) return 'Bulkhead';
  if (/BELOW|BASEMENT|CELLAR/.test(up)) return 'Basement';
  if (/MEZZ/.test(up)) return num && Number(num[1]) > 1 ? `Mezzanine ${num[1]}` : 'Mezzanine';
  if (num && /^(FLOOR|LEVEL|LVL|FL|STORY|STOREY)?[\s_-]*\d+$/.test(up)) return `${ordinal(Number(num[1]))} floor`;
  const t = s.replace(/[_-]+/g, ' ').toLowerCase();
  return t.charAt(0).toUpperCase() + t.slice(1);
}

/** The legend row for stairs: the tour lights it while it shows a stair. */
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
  { key: 'bearing wall', label: 'Walls that hold up the floors above' },
  { key: 'structural post', label: 'Posts' },
  { key: 'post', label: 'Posts' },
  { key: 'beam', label: 'Beams' },
  { key: 'header', label: 'Headers (beams over doors and windows)' },
  { key: 'joist bay', label: 'Floor framing' },
  { key: 'hold-down zone', label: 'Anchor spots (where walls are tied down)' },
  { key: 'plumbing stack', label: 'Pipes going up through floors' },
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

const NOUNS = [
  [/shear walls?/, 'shear wall'], [/braced frames?/, 'steel brace'], [/bearing walls?/, 'load-bearing wall'],
  [/structural posts?|posts?/, 'post'], [/beams?/, 'beam'], [/headers?/, 'header'],
  [/joist bays?/, 'floor-framing area'], [/hold-down zones?/, 'anchor spot'],
  [/plumbing stacks?/, 'pipe run'], [/stairs?/, 'stair'], [/area labels?/, 'room label'], [/stack tags?/, 'pipe tag'],
  [/columns?/, 'column'], [/doors?/, 'door'], [/windows?/, 'window'], [/openings?/, 'opening'],
  [/walls?/, 'wall'],
];

function plural(noun, n) {
  if (n === 1) return noun;
  if (/(ss|ch|sh|x)$/.test(noun)) return `${noun}es`;
  return `${noun}s`;
}

/** "3 shear wall on S-104" -> "3 shear walls on S-104". */
export function partsText(what) {
  const m = String(what == null ? '' : what).trim().match(/^(\d+)\s+(.*?)(\s+on\s+.+)?$/i);
  if (!m) return String(what == null ? '' : what).trim();
  const n = Number(m[1]);
  const rest = m[2].toLowerCase();
  const hit = NOUNS.find(([re]) => new RegExp(`^${re.source}$`).test(rest));
  const noun = hit ? hit[1] : rest;
  return `${n} ${plural(noun, n)}${m[3] ? m[3].replace(/^\s+on\s+/i, ' (drawing ') + ')' : ''}`;
}

/** The server's reason for leaving a part out, said plainly. */
export function whyText(why) {
  const t = String(why == null ? '' : why).toLowerCase();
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
  if (/no model of this kind/.test(t)) return 'we do not draw this kind of part yet';
  if (/names no level/.test(t)) return 'the drawing does not say which floor it is';
  if (/not placed on the architectural plan|does not register|no registered polygon/.test(t)) return 'we could not tell where it sits on the floor plan';
  if (/scale/.test(t)) return 'the drawing does not say its size clearly';
  if (/not convex/.test(t)) return 'the shape is too complicated to draw yet';
  if (/a line, not an outline/.test(t)) return 'the drawing shows only a line';
  if (/no geometry/.test(t)) return 'the drawing has no shape for it';
  if (/no footprint/.test(t)) return 'the drawing does not show where it stands';
  return 'the drawing does not give enough yet';
}

/** One calm line: "Some parts are not shown yet (3 beams, 2 posts)." or '' when nothing is left out. */
export function notShownLine(refused) {
  const rows = Array.isArray(refused) ? refused.filter((r) => r && (r.what || r.why)) : [];
  if (!rows.length) return '';
  const names = [];
  for (const r of rows) {
    const t = partsText(r.what).replace(/\s*\(drawing [^)]*\)/, '');
    if (t && !names.includes(t)) names.push(t);
  }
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

/** The one sentence above the building: it says the building shown is not the whole building. */
export function missingLevelsLine(missing) {
  const list = missingLevelsList(missing);
  return list ? `Not in this model: ${list}. The drawings show these levels. "More detail" below says why each is missing.` : '';
}

/** The rows under "More detail" for the missing levels: [{ text, why }]. */
export function missingLevelRows(missing) {
  return (Array.isArray(missing) ? missing : []).filter((m) => m && m.level)
    .map((m) => ({ text: floorName(m.level), why: whyText(m.why) }));
}

/**
 * What the model leaves out ON PURPOSE, said plainly: the server's [{ kind, what, why }] for the kinds of part it holds
 * none of. "Walls are not drawn: these drawings have no wall layers, so no wall is read from them."
 */
export function notDrawnLines(notDrawn) {
  return (Array.isArray(notDrawn) ? notDrawn : []).filter((n) => n && n.what && n.why).map((n) => {
    const why = String(n.why).trim().replace(/\.$/, '');
    const verb = /s$/i.test(String(n.what).trim()) ? 'are' : 'is';
    return `${String(n.what).trim()} ${verb} not drawn: ${why}.`;
  });
}

/** What IS in the model, from the kinds it holds (the server's own plain names): "the stairs and the printed room areas". */
export function whatIsHere(kinds) {
  const have = new Set([...(kinds || [])].map((k) => legendKey(k)));
  const parts = [];
  if (have.has('stair') || have.has('stair treads')) parts.push('the stairs');
  if (have.has('wall') || have.has('lighter wall') || have.has('shear wall') || have.has('bearing wall') || have.has('braced frame')) parts.push('walls');
  if (have.has('window') || have.has('door') || have.has('opening')) parts.push([have.has('door') ? 'doors' : '', have.has('window') ? 'windows' : '', have.has('opening') ? 'openings' : ''].filter(Boolean).join(' and '));
  if (have.has('structural post') || have.has('post') || have.has('beam') || have.has('header')) parts.push('posts and beams');
  if (have.has('plumbing stack')) parts.push('pipes');
  if (have.has('column')) parts.push('columns');
  if (have.has('apartment label')) parts.push('the apartment names the plans print');
  else if (have.has('area label')) parts.push('the room names the plans print');
  if (!parts.length) return '';
  const said = parts.length === 1 ? parts[0] : `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}`;
  return `What you can see: ${said}.`;
}

/** The rows under "More detail": [{ text, why }]. */
export function notShownRows(refused) {
  return (Array.isArray(refused) ? refused : []).filter((r) => r && (r.what || r.why))
    .map((r) => ({ text: partsText(r.what), why: whyText(r.why) }));
}

/** The 3D words for the view-the-parts tap: "Beam, 2nd floor". */
export function tappedLine(name, where, note) {
  const w = where ? String(where) : '';
  const line = w ? `${name}, ${floorName(w)}` : String(name || '');
  return note ? `${line}. ${String(note).replace(/^./, (c) => c.toUpperCase())}.` : line;
}

// Building order when the model carries no heights: basement, 1st..Nth, mezzanine above the
// highest numbered floor, roof, bulkhead.
function buildingRank(level) {
  const up = String(level == null ? '' : level).toUpperCase();
  const num = up.match(/(\d+)/);
  const n = num ? Number(num[1]) : 0;
  if (/BELOW|BASEMENT|CELLAR/.test(up)) return -1000 + n;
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

/** What a tapped legend row says: "Posts: 45 on the 2nd floor." / "... in the whole building." */
export function legendNote(label, count, level) {
  const name = String(label).replace(/\s*\(.*\)\s*$/, '');
  const where = level == null ? 'in the whole building' : `on the ${floorName(level).toLowerCase() === 'roof' ? 'roof' : floorName(level).replace(/^./, (c) => c.toLowerCase())}`;
  return count > 0 ? `${name}: ${count} ${where}.` : `${name}: none ${where}.`;
}

// ── a tap on a part: what it is, where, and which drawing it is on ───────────────────────────────────────────────────
function sheetSaid(sheet) {
  const t = String(sheet == null ? '' : sheet).trim();
  return t ? `Drawing ${t}.` : '';
}
const cap1 = (t) => String(t).replace(/^./, (c) => c.toUpperCase());

/**
 * What a tap on a part says, in plain words, from the part's own extras. Never a door unless the part's kind is "door".
 * `name` is the generic name for kinds that have no sentence of their own (the app's plainPart name); `inches` turns
 * 36 into "3 ft" (the app's length words). Every sentence names the floor and the drawing when the model carries them.
 *   "Door, 3 ft wide, 2nd floor. The open door is shown the way the drawing draws it. Drawing A-102.00."
 */
export function tapSentence(ex, name, inches) {
  const x = ex && typeof ex === 'object' ? ex : {};
  const kind = legendKey(x.kind || x.class);
  const status = legendKey(x.status);
  const where = x.level ? `, ${floorName(x.level)}` : '';
  const note = x.typical_note ? ` ${cap1(String(x.typical_note).trim().replace(/\.$/, ''))}.` : '';
  const sheet = sheetSaid(x.sheet);
  const tail = `${note}${sheet ? ` ${sheet}` : ''}`;
  const wide = (w) => {
    const n = Number(w);
    if (!Number.isFinite(n) || n <= 0) return '';
    const t = typeof inches === 'function' ? inches(n) : `${n} in`;
    return t ? `, ${t} wide` : '';
  };
  const unconfirmed = x.height_confirmed === false ? ' Its height is not confirmed.' : '';
  if (kind === 'door') {
    const swing = x.swing === 'drawn' ? ' The open door is shown the way the drawing draws it.' : '';
    return `Door${wide(x.width_in)}${where}.${swing}${unconfirmed}${tail}`;
  }
  if (kind === 'column') return `Column${where}.${tail}`;
  if (kind === 'window' || (kind === 'wall' && status === 'window')) return `Window${wide(x.width_in)}${where}.${unconfirmed}${tail}`;
  if (kind === 'opening') return `Opening in a wall${wide(x.width_in)}${where}. No door is drawn here.${tail}`;
  if (kind === 'wall' && x.above_opening === true) return `Wall above a door or opening${where}. It is the part over the gap, not a wall of its own.${tail}`;
  if (kind === 'wall') {
    if (status === 'unproven') return `Wall${where}. Lighter wall: read from the drawing, length not confirmed.${unconfirmed}${tail}`;
    const type = x.wall_type || (status === 'typed' && x.tag) || '';
    // a wall whose tag is not settled says what the takeoff says of it ("tagged P2, being asked: ...")
    const said = x.type_note ? cap1(String(x.type_note).trim().replace(/\.$/, '')) : '';
    const lead = type ? `Wall of type ${type}${where}.${said ? ` ${said}.` : ''}`
      : said ? `Wall${where}. ${said}.` : `Wall${where}. Its type is not stated.`;
    return `${lead}${unconfirmed}${tail}`;
  }
  return `${tappedLine(name || 'Part of the building', x.level, '')}.${tail}`;
}
