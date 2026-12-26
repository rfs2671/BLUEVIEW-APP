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

/** What the walls would be, for the picker's line; null when a floor is left with none. `heights`: [{floors, floor_to_floor_in}]
 * when the question's floors are not all the same height. */
export function wallWords(floorToFloorIn, heights, whole, frac) {
  if (!heights || heights.length < 2) {
    const one = wallHeight(floorToFloorIn, whole, frac);
    return one && `Walls would be ${one} tall (floor to floor ${feetInches(Number(floorToFloorIn))}).`;
  }
  const rows = heights.map((h) => ({ floors: h.floors, inches: Number(h.floor_to_floor_in), wall: wallHeight(h.floor_to_floor_in, whole, frac) }));
  if (rows.some((r) => !r.wall)) return null;
  if (rows.length > 3) {
    const by = [...rows].sort((a, b) => a.inches - b.inches);
    return `Walls would be ${by[0].wall} to ${by[by.length - 1].wall} tall, by floor.`;
  }
  const said = rows.map((r) => `${r.wall} on ${r.floors}`);
  return `Walls would be ${said.slice(0, -1).join(', ')} and ${said[said.length - 1]}.`;
}

/** the wall height a slab leaves, or null when it leaves none */
export const wallHeight = (floorToFloorIn, whole, frac) => {
  const deck = Number(floorToFloorIn) - (whole + frac);
  return deck > 0 ? feetInches(deck) : null;
};
