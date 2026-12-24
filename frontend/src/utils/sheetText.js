// A sheet number (A-401), a door type (D-4) or a size (3'-2") never breaks across two lines: its hyphen is the non-breaking
// one (U+2011) wherever it is shown.
const SHEET = /\b([A-Z]{1,4})-(?=\d{1,4}(?![\d-]))/g;
const FEET = /(\d')-(?=\d)/g;

export const keepSheets = (s) => (typeof s === 'string' ? s.replace(SHEET, '$1\u2011').replace(FEET, '$1\u2011') : s);
