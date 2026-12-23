/**
 * THE SHORT WORDS ON AND UNDER THE PICTURE. Pure: what the model holds in, plain sentences out. Every number is a real count.
 *
 *   guideLine(step, i, counts)   what the guide says at a step of the tour: { title, say, more }
 *   keyRows(counts, swatches)    the line under the picture: "37 columns", each with the colour it is drawn in
 *   gapsLine(kinds, notDrawn)    what a person would look for and not find: "No windows are drawn. ..."
 *   flatLine(kinds)              what is only an outline on the floor, and why it is not a standing thing
 */
import { floorName } from './modelViewerWords';
import { CAPTION_KINDS, countPhrase, partsLine, thePhrase } from './modelViewerTour';

/** ['a','b','c'] -> "a, b and c". */
export function andWords(xs) {
  const l = (xs || []).filter(Boolean);
  return l.length < 2 ? l.join('') : `${l.slice(0, -1).join(', ')} and ${l[l.length - 1]}`;
}

/** "37 columns, 10 shear walls, 2 stairs" -> "37 columns, 10 shear walls and 2 stairs". */
export function andList(line) {
  return andWords(String(line || '').split(', '));
}

export function guideLine(step, i, counts) {
  const s = step || {};
  const c = (counts instanceof Map ? counts.get(s.level) : null) || new Map();
  const seen = andList(partsLine(c));
  if (s.type === 'floor') {
    return { title: floorName(s.level), say: `${i === 0 ? 'We start here. ' : ''}${seen ? `You can see ${seen}.` : 'Nothing could be read on this floor yet.'}`, more: '' };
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
  return { title: 'All the floors', say: String(s.caption || '').replace(/([^.])$/, '$1.'), more: '' };
}

/**
 * The line under the picture. `counts` Map kind -> n; `swatches` Map kind -> { side, top }. Two kinds that are one thing in words
 * (posts) are one row. A kind with no colour (nothing of it is drawn) has no row.
 */
export function keyRows(counts, swatches, max = 6) {
  const rows = [];
  for (const [kind, noun] of CAPTION_KINDS) {
    const n = (counts && counts.get(kind)) || 0;
    if (!n || !swatches || !swatches.has(kind)) continue;
    const old = rows.find((r) => r.noun === noun);
    if (old) { old.n += n; continue; }
    rows.push({ noun, n, ...swatches.get(kind) });
  }
  return rows.slice(0, max).map((r) => ({ text: countPhrase(r.noun, r.n), side: r.side, top: r.top }));
}

/** A model with walls and no windows must not look like a building with none. What the server already gave a reason for is left out. */
export function gapsLine(kinds, notDrawn) {
  const have = new Set(kinds || []);
  if (!have.has('wall') && !have.has('bearing wall')) return '';
  const told = (Array.isArray(notDrawn) ? notDrawn : []).map((n) => String((n && n.what) || '').toLowerCase()).join(' ');
  const gone = [['window', 'windows'], ['door', 'doors']].filter(([k, w]) => !have.has(k) && !told.includes(w)).map(([, w]) => w);
  return gone.length ? `No ${gone.join(' or ')} are drawn. None could be read from these drawings, so this does not mean the building has none.` : '';
}

const FLAT_WORDS = [['beam', 'beams'], ['header', 'headers'], ['joist bay', 'floor framing']];
/** `flat` the kinds that are only an outline lying on the floor. */
export function flatLine(flat) {
  const have = new Set(flat || []);
  const said = FLAT_WORDS.filter(([k]) => have.has(k)).map(([, w]) => w);
  if (!said.length) return '';
  const t = andWords(said);
  return `${t.charAt(0).toUpperCase()}${t.slice(1)} ${said.length === 1 && said[0] === 'floor framing' ? 'is' : 'are'} shown as stripes on the floor, because the drawings do not say how high.`;
}

/** The floor on a small button: "1st", "Roof", "All". The whole name is read out to those who listen. */
export function shortFloor(level) {
  return floorName(level).replace(/ floor$/i, '').replace(/^Mezzanine/, 'Mezz.');
}
