/**
 * THE SHORT WORDS ON AND UNDER THE PICTURE. Pure: what the model holds in, plain sentences out.
 *
 *   guideLine(step, i, about)    what the guide says at a step of the tour: { title, say, more }
 *   keyRows(kinds, swatches)     the line under the picture: "Columns", each with the colour it is drawn in, and how many more there are
 *   shortGaps(kinds, notDrawn)   the one line that is always there: "No windows are drawn here. Some doors may be missing."
 *   gapsLine(all, notDrawn)      the same thing in full: why, and what stands in a missing one's place
 *   notAll(all, notDrawn)        what the closing words of the tour own up to: "Room walls, doors and windows are not drawn."
 *   arriveLine, skippedLine      stairs and pipes a person would look for on this floor and not find
 *   cutLine, heightLine, flatLine   how the parts are drawn, where that is not how they are built
 *
 * NO NUMBER ON THE SCREEN READS AS THE FLOOR'S COUNT. What is drawn is what could be read; a door that was missed is on the drawing all
 * the same. So the kinds are named without figures, and a figure is only ever "3 drawn", on a tap.
 */
import { KIND_WORDS, andWords, floorName, kindWords } from './modelViewerWords';
import { partsLine, thePhrase } from './modelViewerTour';

const list = (kinds) => (kinds instanceof Map ? [...kinds.keys()] : [...(kinds || [])]);
const cap1 = (t) => t.charAt(0).toUpperCase() + t.slice(1);
const lower = (level) => floorName(level).replace(/^./, (c) => c.toLowerCase());

/** `about` { kinds: Map(level -> kinds drawn there), arrive: Map(level -> stair numbers), notDrawn: the server's rows, all: kinds of the whole model }. */
export function guideLine(step, i, about) {
  const s = step || {};
  const a = about || {};
  const here = (a.kinds && a.kinds.get(s.level)) || [];
  const seen = partsLine(here);
  if (s.type === 'floor') {
    const more = [shortGaps(here, a.notDrawn), arriveLine((a.arrive && a.arrive.get(s.level)) || [])].filter(Boolean).join(' ');
    return { title: floorName(s.level), say: `${i === 0 ? 'We start here. ' : ''}${seen ? `You can see ${seen}.` : 'This floor has only its drawing.'}`, more };
  }
  if (s.type === 'glide' || s.type === 'rise') {
    // The caption is "Stair 1 – goes up to the 2nd floor. <what was read>": the first sentence is said, the drawings' numbers are the small print.
    const m = String(s.caption || '').match(/^(Stair \S+) – (goes up to [^.]*\.)\s*(.*)$/);
    if (!m) return { title: floorName(s.level), say: String(s.caption || ''), more: '' };
    const read = [...new Set(m[3].match(/\b[A-Z]{1,3}-?\d+(?:\.\d+)?\b/g) || [])];
    return { title: m[1], say: `This stair ${m[2]}`, more: read.length ? `Read from ${read.length > 1 ? 'drawings' : 'drawing'} ${andWords(read)}.` : m[3] };
  }
  if (s.type === 'lift') return { title: 'Going up', say: `Next, ${thePhrase(s.to)}.`, more: '' };
  // The closing words are the tour's own, whole: they are where what is missing is said.
  const gaps = shortGaps(a.all || [], a.notDrawn, 'at all');
  return { title: 'All the floors', say: String(s.caption || '').replace(/([^.])$/, '$1.'), more: /are not drawn\.$/.test(String(s.caption)) ? gaps.replace(/^No [^.]*\.\s*/, '') : gaps };
}

/**
 * The key under the picture. `kinds` what is drawn on the floor on show; `swatches` Map kind -> { side, top }. Never cut short in
 * silence: `more` is how many further kinds the colour list names. Anchor spots lie under the posts, so they are never in the picture's
 * own key (tapping their colour brings them out).
 */
export function keyRows(kinds, swatches, max = 6) {
  const have = new Set(list(kinds));
  const rows = [];
  for (const [ks, word] of KIND_WORDS) {
    const kind = ks.find((k) => have.has(k) && swatches && swatches.has(k));
    if (kind) rows.push({ text: cap1(word), kind, ...swatches.get(kind) });
  }
  const seen = rows.filter((r) => r.kind !== 'hold-down zone');
  // one place short is no reason to hide one kind: "and 1 more" takes as much room as its name
  const shown = seen.length <= max + 1 ? seen : seen.slice(0, max);
  const unknown = [...have].filter((k) => k && swatches && swatches.has(k) && !/ label$/.test(k) && !KIND_WORDS.some(([ks]) => ks.includes(k))).length;
  return { rows: shown.map(({ text, side, top }) => ({ text, side, top })), more: rows.length + unknown - shown.length };
}

const orWords = (xs) => andWords(xs).replace(/ and ([^ ]+(?: [^ ]+)*)$/, ' or $1');
const rowsOf = (notDrawn) => (Array.isArray(notDrawn) ? notDrawn : []).map((n) => String((n && n.what) || '').trim().toLowerCase()).filter(Boolean);

// Room walls, doors and windows: which are not drawn at all, and which are drawn but may not be all of them. `told` what the server gave
// a reason for, left out. The strong walls of the structure are no room walls: with only those drawn a floor has no rooms.
function gone(kinds, told = []) {
  const have = new Set(list(kinds));
  const said = told.join(' ');
  const rows = [['wall', 'room walls', /(^|room |partition )walls/], ['door', 'doors', /doors/], ['window', 'windows', /windows/]].filter(([, , re]) => !re.test(said));
  const drawn = (k) => have.has(k) || (k === 'wall' && have.has('lighter wall'));
  return { none: rows.filter(([k]) => !drawn(k)).map(([, w]) => w), some: rows.filter(([k]) => k !== 'wall' && drawn(k)).map(([, w]) => w) };
}

/**
 * What the closing words of the tour must own up to: every kind that is not drawn, the server's rows with it. '' when nothing is known to
 * be missing; the tour may then call it the whole building.
 */
export function notAll(kinds, notDrawn) {
  const none = gone(kinds).none;
  for (const w of rowsOf(notDrawn).flatMap((t) => t.split(/,\s*| and /))) if (w && !none.includes(w) && w !== 'walls') none.push(w);
  return none.length ? `${cap1(andWords(none))} are not drawn.` : '';
}

/** The tag on the picture of a model with no room walls. Where the strong walls ARE drawn it must not say there are no walls. */
export function noWallsTag(kinds) {
  const have = new Set(list(kinds));
  return ['shear wall', 'bearing wall', 'braced frame'].some((k) => have.has(k)) ? 'Room walls not drawn' : 'Walls not drawn';
}

/** The line that is never folded away: a floor with three doors drawn must not look like a floor that has three doors. */
export function shortGaps(kinds, notDrawn, where = 'here') {
  if (where === 'here' && !kindWords(list(kinds)).length) return 'Only the drawing is here. No parts of this floor could be read.';
  const g = gone(kinds);                            // always, also where the server gave the reason further down: this line is the one that is read
  return [g.none.length ? `No ${orWords(g.none)} are drawn${where === 'here' ? ' here' : ''}.` : '', g.some.length ? `Some ${andWords(g.some)} may be missing${g.some.includes('windows') ? ' or wrong' : ''}.` : ''].filter(Boolean).join(' ');
}

/** In full, for the box under the picture. `all` the kinds of the whole model. What the server already gave a reason for is left out. */
export function gapsLine(all, notDrawn) {
  const g = gone(all, rowsOf(notDrawn));
  const have = new Set(list(all));
  const none = g.none.length ? `No ${orWords(g.none)} are drawn. None could be read from these drawings, so this does not mean the building has none.` : '';
  const some = g.some.length ? `Some ${g.some.join(' or ')} may not have been read${g.some.includes('windows') ? ', and other lines on the drawing can be taken for a window' : ''}. Count them on the drawings, not here.` : '';
  const said = [none, some].filter(Boolean).join(' ');
  return said && (have.has('wall') || have.has('lighter wall')) ? `${said} Where one is missing you see a plain wall or a gap.` : said;
}

/** Stairs that come up to a floor that has none drawn on it. */
export function arriveLine(nos) {
  const n = nos || [];
  if (!n.length) return '';
  return `${n.length === 1 ? 'Stair' : 'Stairs'} ${andWords(n.map(String))} ${n.length === 1 ? 'comes' : 'come'} up to this floor. No stair is drawn going on from here.`;
}

/**
 * A kind drawn on a floor below AND on a floor above but not on this one: pipes do not stop for two floors. Doors and windows have
 * their own line. `kindsOf` Map(level -> kinds), `floors` bottom to top.
 */
export function skippedLine(kindsOf, floors, level) {
  const at = (floors || []).indexOf(level);
  if (at < 1 || at > floors.length - 2) return '';
  const on = (l) => new Set(kindWords(list(kindsOf.get(l))));
  const here = on(level);
  const below = floors.slice(0, at).map(on); const above = floors.slice(at + 1).map(on);
  const out = ['walls', 'columns', 'posts', 'shear walls', 'load-bearing walls', 'pipes'].filter((w) => !here.has(w) && below.some((s) => s.has(w)) && above.some((s) => s.has(w)));
  return out.length ? `No ${out.join(' or ')} are drawn on the ${lower(level)}, but there are some on the floors below and above it. They could not be placed on this one.` : '';
}

/** What is cut low, by name: only what stands on the floor on show. */
export function cutLine(kinds) {
  const up = kindWords(kinds).filter((w) => ['walls', 'columns', 'posts', 'shear walls', 'load-bearing walls', 'steel braces', 'pipes'].includes(w));
  const said = up.includes('walls') ? up.filter((w) => !/ walls$/.test(w)) : up;
  return said.length ? `${cap1(andWords(said))} are cut low so you can see inside.` : '';
}

/** Said when the model has standing parts whose height no drawing confirms. `glass` true when there are windows among them. */
export function heightLine(open, glass) {
  if (!open) return '';
  return glass ? 'Heights are not confirmed. The glass shows where a window is, not how tall it is.' : 'Heights are not confirmed: parts are drawn from floor to floor.';
}

const FLAT_WORDS = [['beam', 'beams'], ['header', 'headers'], ['joist bay', 'floor framing']];
/** `flat` the kinds that are only an outline lying on the floor. */
export function flatLine(flat) {
  const have = new Set(flat || []);
  const said = FLAT_WORDS.filter(([k]) => have.has(k)).map(([, w]) => w);
  if (!said.length) return '';
  return `${cap1(andWords(said))} ${said.length === 1 && said[0] === 'floor framing' ? 'is' : 'are'} shown as stripes on the floor, because the drawings do not say how high.`;
}

/** The floor on a small button: "1st", "Roof", "All". The whole name is read out to those who listen. */
export function shortFloor(level) {
  return floorName(level).replace(/ floor$/i, '').replace(/^Mezzanine/, 'Mezz.');
}
