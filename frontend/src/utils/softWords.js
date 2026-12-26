/** A word up to this many letters is never parted. */
export const LONGEST = 12;

/**
 * A NAME SOMEBODY TYPED CAN HOLD A WORD WIDER THAN A PHONE. Such a word gets soft hyphens at even places: nothing shows until the line is too
 * short for it, and then it goes over with a hyphen, in good-sized pieces, instead of running off the page or down it letter by letter.
 */
export function softWords(text) {
  return String(text == null ? '' : text).replace(new RegExp(`[^\\s\\u00ad-]{${LONGEST + 1},}`, 'gu'), (word) => {
    const letters = Array.from(word);
    const n = Math.ceil(letters.length / LONGEST);
    return Array.from({ length: n }, (_, i) => letters.slice(Math.round((i * letters.length) / n), Math.round(((i + 1) * letters.length) / n)).join('')).join('\u00ad');
  });
}
