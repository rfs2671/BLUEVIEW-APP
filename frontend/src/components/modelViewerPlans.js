/**
 * THE FLOOR PLAN PRINTED UNDER EACH FLOOR, AS PURE FUNCTIONS. No 3D library, no React.
 *
 * The server names, floor by floor, a clean picture of the architect's own plan and the exact patch of the model it covers, in
 * feet. It names one ONLY for a floor whose sheet is proven to line up with the model. No picture named, none drawn: the floor
 * then stands on a plain board, and the viewer says so.
 */
import { buildingRank } from './modelViewerWords';

/** Walls are cut this high above the floor (feet) when the building is opened up to look inside. */
export const CUT_FT = 4.5;

const num = (v) => typeof v === 'number' && Number.isFinite(v);

/** The usable rows of the server's `floor_plans`: { level, url, sheet, box: { x0, z0, x1, z1 }, searched }. A row missing
 * anything is dropped. `searched`: the picture reaches well past what was read of the building, to hold the whole plan, and is trimmed to
 * it here. `known`: the ground of what was read (every floor's the same), or null. */
export function planOrder(rows) {
  return (Array.isArray(rows) ? rows : []).map((r) => {
    const b = r && r.box_ft;
    if (!r || !r.level || !r.url || !b || ![b.x0, b.z0, b.x1, b.z1].every(num) || b.x1 - b.x0 < 1 || b.z1 - b.z0 < 1) return null;
    return { level: String(r.level), url: String(r.url), sheet: r.sheet ? String(r.sheet) : '', box: { x0: b.x0, z0: b.z0, x1: b.x1, z1: b.z1 }, searched: r.searched === true, known: r.known_ft && ['x0', 'z0', 'x1', 'z1'].every((k) => num(r.known_ft[k])) ? r.known_ft : null };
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

/** The address of the drawing under the floor the building opens on: the lowest floor the server named one for. */
export function openingPlan(rows) {
  const list = planOrder(rows);
  const first = list.slice().sort((a, b) => buildingRank(a.level) - buildingRank(b.level))[0];
  return first ? first.url : null;
}

/**
 * What is said about the drawing under the floor on show: where it comes from, or why there is none. '' with no plans at all.
 * `failed` the addresses that did not download yet (they are asked for again: retryWait); `refused` the ones the server looked at and would
 * not show; `here` the ones that lie under the model now (left out: all of them). Never said to be there before it is.
 */
export function planLine(plans, level, failed = [], refused = [], here = null) {
  if (!plans || !plans.length || level == null) return '';
  const p = planOf(plans, level);
  if (p && failed.includes(p.url)) return 'The floor plan picture did not download. We are trying again.';
  if (p && here && !here.includes(p.url) && !refused.includes(p.url)) return 'The floor plan is on its way. It comes in under the model by itself.';
  if (p && !refused.includes(p.url)) return `Under the model: the architect's own floor plan${p.sheet ? `, drawing ${p.sheet}` : ''}. Small writing is left out, so do not read sizes from it.`;
  return 'No floor plan is shown under this floor: we could not line its drawing up with the model.';
}

/** The small tag on the picture: whose drawing this floor was read from, or that none is shown. */
export function planTag(plans, level, failed = [], refused = [], here = null) {
  if (!plans || !plans.length || level == null) return '';
  const p = planOf(plans, level);
  if (!p || refused.includes(p.url)) return 'No floor plan shown';
  if (failed.includes(p.url)) return 'Floor plan did not download';
  if (here && !here.includes(p.url)) return 'Floor plan is coming';
  return p.sheet ? `Drawing ${p.sheet}` : 'Floor plan shown';
}

/**
 * THE PLAN'S OWN SIZE inside a picture that reaches past it. `grey` w x h dots of light, `box` the feet the whole picture covers, `margin`
 * the feet left round the plan. { box: the plan's own feet, px: [x0, y0, x1, y1] its dots, cut: the sides where its lines run off the
 * picture }, or null for an empty one. With `known` (the feet of what was read, its margin counted in) the size is never less than that,
 * and is that very size on every side where the plan does not go on past it: the ground under the building then stands still.
 */
export function inkBox(grey, w, h, box, margin = 1.5, known = null) {
  let x0 = w; let x1 = -1; let y0 = h; let y1 = -1;
  const edge = { left: 0, right: 0, top: 0, bottom: 0 };
  for (let y = 0; y < h; y += 1) for (let x = 0; x < w; x += 1) {
    if (grey[y * w + x] > 170) continue;
    if (x < x0) x0 = x;
    if (x > x1) x1 = x;
    if (y < y0) y0 = y;
    if (y > y1) y1 = y;
    if (x === 0) edge.left += 1;
    if (x === w - 1) edge.right += 1;
    if (y === 0) edge.top += 1;
    if (y === h - 1) edge.bottom += 1;
  }
  if (x1 < 0 && !known) return null;
  const fx = w / (box.x1 - box.x0); const fz = h / (box.z1 - box.z0);
  let px = x1 < 0 ? null : [x0 - margin * fx, y0 - margin * fz, x1 + 1 + margin * fx, y1 + 1 + margin * fz];
  if (known) {
    const k = [(known.x0 - box.x0) * fx, (known.z0 - box.z0) * fz, (known.x1 - box.x0) * fx, (known.z1 - box.z0) * fz];
    px = px ? [x0 >= k[0] - 0.5 ? k[0] : px[0], y0 >= k[1] - 0.5 ? k[1] : px[1], x1 + 1 <= k[2] + 0.5 ? k[2] : px[2], y1 + 1 <= k[3] + 0.5 ? k[3] : px[3]] : k;
  }
  px = [Math.max(0, px[0]), Math.max(0, px[1]), Math.min(w, px[2]), Math.min(h, px[3])];
  return {
    box: { x0: box.x0 + px[0] / fx, z0: box.z0 + px[1] / fz, x1: box.x0 + px[2] / fx, z1: box.z0 + px[3] / fz },
    px, cut: ['left', 'right', 'top', 'bottom'].filter((k) => edge[k] >= 2),
  };
}

/** "The plan goes on past the right side of this picture." '' when all of it is there. */
export function planCutLine(cut) {
  const c = cut || [];
  if (!c.length) return '';
  const said = c.length === 1 ? c[0] : `${c.slice(0, -1).join(', ')} and ${c[c.length - 1]}`;
  return `The drawn plan goes on past the ${said} side${c.length === 1 ? '' : 's'} of this picture. That part is not shown.`;
}
