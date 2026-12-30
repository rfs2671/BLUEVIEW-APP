// A sheet number (A-401), a door type (D-4) or a size (3'-2") never breaks across two lines: its hyphen is the non-breaking
// one (U+2011) wherever it is shown.
const SHEET = /\b([A-Z]{1,4})-(?=\d{1,4}(?![\d-]))/g;
// Two trades on one sheet ("SP/SD-004.00"): put before the letters in a pattern that looks for a drawing's number, it takes in
// the first of them. Without it the number is found from "SD" on and the "SP/" is left behind.
const TRADES = '(?:SP|SD|FP|FA|PL|ME|MH|EL|ST|AR)';
export const SHEET_LEAD = `(?:${TRADES}/(?=${TRADES}-?\\d))?`;
const FEET = /(\d')-(?=\d)/g;

export const keepSheets = (s) => (typeof s === 'string' ? s.replace(SHEET, '$1\u2011').replace(FEET, '$1\u2011') : s);
