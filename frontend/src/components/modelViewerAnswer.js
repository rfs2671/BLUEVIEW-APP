/**
 * THE ANSWER THAT STANDS ON THE PICTURE. Pure: how much of it fits, and where it goes.
 *
 * What was tapped stays in sight: the answer takes a third of the picture at most, never lies over the place that was tapped, and what
 * does not fit waits behind "More", under the picture.
 */
export const ANSWER = { edge: 10, pad: 10, line: 21, side: 12, close: 44, more: 58, top: 64 };
const NARROW = 280;
const LETTER = 7.4;                       // the middle width of a letter of the answer's writing, in dots

/** How high a card of so many lines is. */
export function cardHeight(lines) {
  return Math.max(56, 2 * ANSWER.pad + ANSWER.line * lines);
}

/** How many lines, and about how many letters a line, an answer has on a picture of w by h. */
/**
 * A narrow picture (the smallest phones) has no room for the words beside "More": there the words take the card's width, "More" is their
 * last word, and the card may be a little higher. `part` how much of the picture the card takes at most.
 */
export function answerRoom(w, h) {
  if (w < NARROW) {
    const lines = Math.max(2, Math.min(4, Math.floor((h * 0.42 - 2 * ANSWER.pad) / ANSWER.line)));
    const wide = w - 2 * ANSWER.edge - 2 * ANSWER.side - ANSWER.close;
    return { lines, perLine: Math.max(10, Math.floor(wide / LETTER)), narrow: true, part: Math.max(1 / 3, cardHeight(lines) / h) };
  }
  const lines = Math.max(1, Math.min(4, Math.floor((h / 3 - 2 * ANSWER.pad) / ANSWER.line)));
  const wide = Math.min(w - 2 * ANSWER.edge, 560) - 2 * ANSWER.side - ANSWER.close - ANSWER.more;
  return { lines, perLine: Math.max(10, Math.floor(wide / LETTER)) };
}

/** { say, more }: whole sentences while they fit, and the rest. A first sentence too long for the room is cut between two words. */
export function splitAnswer(text, { lines, perLine, narrow = false }) {
  const t = String(text || '').trim();
  let room = Math.floor(lines * perLine * 0.8);         // a line never fills up: words go over whole
  if (t.length <= room) return { say: t, more: '' };
  if (narrow) room -= ' More'.length;
  const bits = t.split(/(?<=[.!?])\s+(?=[A-Z0-9])/).reduce((l, b) => { if (l.length && /(^|\s)[A-Z]\.$/.test(l[l.length - 1])) l[l.length - 1] += ` ${b}`; else l.push(b); return l; }, []);      // "A. Smith" is one name
  let n = 0;
  let used = -1;
  while (n < bits.length && used + 1 + bits[n].length <= room) { used += 1 + bits[n].length; n += 1; }
  if (n) return { say: bits.slice(0, n).join(' '), more: bits.slice(n).join(' ') };
  const at = t.lastIndexOf(' ', room);
  return at < 1 ? { say: t, more: '' } : { say: t.slice(0, at), more: t.slice(at + 1) };
}

/**
 * Does the card stand at the top? When the place that was tapped would lie under it at the bottom, or when it would cover more of what is
 * lit there (`y0` to `y1`) than at the top. `y` from the picture's top.
 */
export function cardAtTop(y, h, { y0, y1, part = 1 / 3 } = {}) {
  if (typeof y !== 'number') return false;
  const low = h - ANSWER.edge - h * part - 8;
  if (y > low) return true;
  if (y < ANSWER.top + h * part + 8 || typeof y0 !== 'number') return false;
  return Math.max(0, y1 - low) > Math.max(0, ANSWER.top + h * part + 8 - Math.max(y0, ANSWER.top));
}
