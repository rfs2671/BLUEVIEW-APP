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
/** `looked` with one more; the oldest go first. */
export const withLooked = (looked, key, picture, most = 200) => Object.fromEntries([...Object.entries(looked).filter(([k]) => k !== key), [key, picture]].slice(-most));
