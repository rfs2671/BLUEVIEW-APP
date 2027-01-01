// ONE ANSWER FOR MANY PICTURES HOLDS FOR THE PICTURES THAT WERE LOOKED AT. A question that comes with several plans or places gets its Yes only when each of
// them was really drawn on the screen (never one that was only fetched ahead). Shared by every card of that kind: `q.plans` is [{ key, picture }], `picture`
// what the plan's picture is known by today, and `looked` is { key: the picture that was up }. A plan whose picture is another one now is looked at again.
export const lookedPlan = (p, looked) => !!looked[p.key] && looked[p.key] === p.picture;
export const everyPlan = (q, looked) => q.plans.every((p) => lookedPlan(p, looked));
/** The next plan nobody looked at yet, after plan `n` and round the end; -1: none but the one on the screen. */
export const nextToLook = (q, looked, n) => {
  const m = q.plans.length;
  for (let k = 1; k < m; k += 1) if (!lookedPlan(q.plans[(n + k) % m], looked)) return (n + k) % m;
  return -1;
};
export const lookedWords = (q, looked) => `${q.plans.filter((p) => lookedPlan(p, looked)).length} of ${q.plans.length} looked at`;
/** `looked` with one more. The oldest of other questions go first; those of the question on the screen (`plans`) all stay, however many it has: each counts for its Yes. */
export const withLooked = (looked, key, picture, plans = [], most = 200) => {
  const mine = new Set([key, ...plans.map((p) => p.key)]);
  const all = [...Object.entries(looked).filter(([k]) => k !== key), [key, picture]];
  let over = all.length - Math.max(most, all.filter(([k]) => mine.has(k)).length);
  return Object.fromEntries(all.filter(([k]) => mine.has(k) || (over -= 1) < 0));
};
