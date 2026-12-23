/**
 * THE FLOOR PLAN PRINTED UNDER EACH FLOOR, AS PURE FUNCTIONS. No 3D library, no React.
 *
 * The server names, floor by floor, a clean picture of the architect's own plan and the exact patch of the model it covers, in
 * feet. It names one ONLY for a floor whose sheet is proven to line up with the model. No picture named, none drawn: the floor
 * then stands on a plain board, and the viewer says so.
 */

/** Walls are cut this high above the floor (feet) when the building is opened up to look inside. */
export const CUT_FT = 4.5;

const num = (v) => typeof v === 'number' && Number.isFinite(v);

/** The usable rows of the server's `floor_plans`: { level, url, sheet, box: { x0, z0, x1, z1 } }. A row missing anything is dropped. */
export function planOrder(rows) {
  return (Array.isArray(rows) ? rows : []).map((r) => {
    const b = r && r.box_ft;
    if (!r || !r.level || !r.url || !b || ![b.x0, b.z0, b.x1, b.z1].every(num) || b.x1 - b.x0 < 1 || b.z1 - b.z0 < 1) return null;
    return { level: String(r.level), url: String(r.url), sheet: r.sheet ? String(r.sheet) : '', box: { x0: b.x0, z0: b.z0, x1: b.x1, z1: b.z1 } };
  }).filter(Boolean);
}

/** The picture for a floor, or null. */
export function planOf(plans, level) {
  return (plans || []).find((p) => p.level === level) || null;
}

/**
 * Which pictures to fetch, in what order: the floor on show first, then its neighbours (the next floor a person taps), then the rest.
 * One drawing used for several floors is fetched once. `floors` bottom to top.
 */
export function fetchOrder(plans, floors, level) {
  const list = floors || [];
  const at = Math.max(0, list.indexOf(level));
  const near = list.map((f, i) => ({ f, d: Math.abs(i - at) + (i < at ? 0.5 : 0) })).sort((a, b) => a.d - b.d);
  const urls = [];
  for (const { f } of near) {
    const p = planOf(plans, f);
    if (p && !urls.includes(p.url)) urls.push(p.url);
  }
  return urls;
}

/**
 * What is said about the drawing under the floor on show: where it comes from, or why there is none. '' with no plans at all.
 * `failed` the addresses that did not download.
 */
export function planLine(plans, level, failed = []) {
  if (!plans || !plans.length || level == null) return '';
  const p = planOf(plans, level);
  if (p && failed.includes(p.url)) return 'The floor plan picture did not download. Open the building again to try once more.';
  if (p) return `Under the model: the architect's own floor plan${p.sheet ? `, drawing ${p.sheet}` : ''}. Small writing is left out, so do not read sizes from it.`;
  return 'No floor plan is shown under this floor: we could not line its drawing up with the model.';
}
