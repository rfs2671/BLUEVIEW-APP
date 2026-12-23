// "Another thickness": the numbers of the picker. A slab is whole inches 4 to 36, plus a quarter, half or three quarters;
// the server (lib/plan_deck_height) refuses anything else, and a slab that leaves no wall height.
export const WHOLE_INCHES = Array.from({ length: 33 }, (_, i) => i + 4);
export const PARTS = [{ v: 0, label: 'None' }, { v: 0.25, label: '1/4' }, { v: 0.5, label: '1/2' }, { v: 0.75, label: '3/4' }];

const part = (v) => (PARTS.find((p) => p.v === v && v) || { label: '' }).label;

export const slabWords = (whole, frac) => `${whole}${part(frac) ? ` ${part(frac)}` : ''}"`;
export const slabChoice = (whole, frac) => `slab:${whole + frac}`;

/** The inches and the part to open the picker on. Only a figure the picker can SEND is shown: 8 5/8" would open as 8". */
export const prefillParts = (prefill) => {
  const n = Number(prefill);
  return n >= 4 && n <= 36 && Number.isInteger(n * 4) ? { whole: Math.floor(n), frac: n - Math.floor(n) } : { whole: null, frac: 0 };
};

/** 114 -> 9'-6" ; 113.75 -> 9'-5 3/4" (to the quarter inch) */
export function feetInches(inches) {
  const q = Math.round(inches * 4) / 4;
  const ft = Math.floor(q / 12);
  const rest = q - ft * 12;
  const whole = Math.floor(rest);
  const f = part(rest - whole);
  return `${ft}'-${whole}${f ? ` ${f}` : ''}"`;
}

/** the wall height a slab leaves, or null when it leaves none */
export const wallHeight = (floorToFloorIn, whole, frac) => {
  const deck = Number(floorToFloorIn) - (whole + frac);
  return deck > 0 ? feetInches(deck) : null;
};
