// A sheet number never breaks across two lines: its hyphen is the non-breaking one (U+2011) wherever it is shown.
const SHEET = /\b([A-Z]{1,4})-(?=\d{2,4}(?![\d-]))/g;

export const keepSheets = (s) => (typeof s === 'string' ? s.replace(SHEET, '$1\u2011') : s);
