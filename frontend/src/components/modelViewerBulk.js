/**
 * WHICH PARTS STAND FAR AWAY FROM THE BUILDING. Pure: boxes in, the few that are not part of the bulk out.
 *
 * One wall read a hundred feet off must not shrink the building to a dot: the picture is framed on the bulk, and the viewer names the
 * stray. The same rule the server uses for the ground its plan pictures cover (lib/plan_model3d.py, stray): at most two parts together
 * (or one in a hundred), across an empty strip wider than 25 feet and a third of everything else. A second building is no stray.
 */
const EMPTY_FT = 25;

/** `boxes` [{ min: {x,z}, max: {x,z} }]; `of(i)` says which drawn part a box is: one shown on several floors counts once. Returns a Set of indexes. */
export function strayParts(boxes, of = (i) => i) {
  const all = (boxes || []).map((_, i) => i);
  const count = (g) => new Set(g.map(of)).size;
  const total = count(all);
  const away = new Set();
  if (total < 8) return away;
  const few = Math.max(2, Math.floor(total / 100));
  for (let more = true; more;) {
    more = false;
    for (const k of ['x', 'z']) {
      const order = all.filter((i) => !away.has(i)).sort((a, b) => boxes[a].min[k] - boxes[b].min[k]);
      const groups = [];
      let end = -Infinity;
      for (const i of order) {
        if (!groups.length || boxes[i].min[k] - end > EMPTY_FT) groups.push([]);
        groups[groups.length - 1].push(i);
        end = Math.max(end, boxes[i].max[k]);
      }
      if (groups.length < 2) continue;
      const big = groups.reduce((a, g) => (count(g) > count(a) ? g : a));
      const span = (g) => g.reduce(([lo, hi], i) => [Math.min(lo, boxes[i].min[k]), Math.max(hi, boxes[i].max[k])], [Infinity, -Infinity]);
      const [lo, hi] = span(big);
      for (const g of groups) {
        if (g === big || count(g) > few) continue;
        const [a, b] = span(g);
        if (Math.max(lo - b, a - hi) > (hi - lo) / 3) { for (const i of g) away.add(i); more = true; }
      }
    }
  }
  return away;
}
