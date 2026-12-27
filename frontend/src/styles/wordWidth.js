import { Platform } from 'react-native';
import { softWords } from '../utils/softWords';

/**
 * NO COLUMN OF WORDS IS NARROWER THAN ITS LONGEST WORD. A column beside something else (an icon, a pill, a button) shrinks to whatever is
 * left over, down to one letter a line. With this a column keeps the room its longest word needs, and a row that wraps (`flexWrap`) puts
 * the neighbour on the next line instead. Only a browser has such a width to ask for. The phone app gets a width in points (NARROWEST): there
 * `flexBasis` alone is not enough, a neighbour that comes later is put in the same row and the words are squeezed to a strip.
 */
const NARROWEST = 150;
export const LONGEST_WORD = Platform.OS === 'web' ? { minWidth: 'min-content' } : null;

/** A name somebody typed, for a column of words: a word too long for a phone can go over to the next line with a hyphen. */
export const typedName = (t) => (Platform.OS === 'web' ? softWords(t) : String(t == null ? '' : t));

/** A column of words in a row: takes what is left, starts from `basis`, and never breaks a word into letters. */
export const wordColumn = (basis = 180) => ({ flexGrow: 1, flexShrink: 1, flexBasis: basis,
  ...(LONGEST_WORD || { minWidth: Math.min(basis, NARROWEST) }) });
