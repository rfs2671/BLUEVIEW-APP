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

/** How long to wait before a drawing that did not come is asked for again, by how often it failed: soon at first, then every minute. */
export function retryWait(times) {
  return Math.min(60000, 3000 * 2 ** Math.max(0, times - 1));
}

/** The address of the drawing under the floor the building opens on: the lowest numbered floor the server named one for. */
export function openingPlan(rows) {
  const list = planOrder(rows);
  const at = (l) => { const m = /(\d+)/.exec(l); return /ROOF|BULKHEAD/i.test(l) ? 900 : /MEZZ/i.test(l) ? 800 : /CELLAR|BASEMENT/i.test(l) ? -1 : m ? Number(m[1]) : 700; };
  const first = list.slice().sort((a, b) => at(a.level) - at(b.level))[0];
  return first ? first.url : null;
}

/**
 * What is said about the drawing under the floor on show: where it comes from, or why there is none. '' with no plans at all.
 * `failed` the addresses that did not download yet (they are asked for again: retryWait); `refused` the ones the server looked at and would not show.
 */
export function planLine(plans, level, failed = [], refused = []) {
  if (!plans || !plans.length || level == null) return '';
  const p = planOf(plans, level);
  if (p && failed.includes(p.url)) return 'The floor plan picture did not download. We are trying again.';
  if (p && !refused.includes(p.url)) return `Under the model: the architect's own floor plan${p.sheet ? `, drawing ${p.sheet}` : ''}. Small writing is left out, so do not read sizes from it.`;
  return 'No floor plan is shown under this floor: we could not line its drawing up with the model.';
}

/** The small tag on the picture: whose drawing this floor was read from, or that none is shown. */
export function planTag(plans, level, failed = [], refused = []) {
  if (!plans || !plans.length || level == null) return '';
  const p = planOf(plans, level);
  if (!p || refused.includes(p.url)) return 'No floor plan shown';
  if (failed.includes(p.url)) return 'Floor plan did not download';
  return p.sheet ? `Drawing ${p.sheet}` : 'Floor plan shown';
}
