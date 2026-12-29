/**
 * LONG WORK IN SHORT PIECES, so that the screen never stands still for it. Pure (the clock and the timer can be handed in).
 *
 * The work is a generator that yields wherever it may be put down. `drain` does it in one go, for whoever needs the answer now; `inSlices` does it
 * in turns of about `ms`, and lets the browser paint and answer taps in between.
 */
export function drain(work) {
  let r = work.next();
  while (!r.done) r = work.next();
  return r.value;
}

/** Runs `work` in turns, then done(value), or failed(error). Returns a function that stops it for good. */
export function inSlices(work, done, { ms = 12, failed = null, now = () => performance.now(), later = (f) => setTimeout(f, 0), drop = clearTimeout } = {}) {
  let over = false; let timer = 0;
  const turn = () => {
    if (over) return;
    let r;
    try { const t = now(); do r = work.next(); while (!r.done && now() - t < ms); } catch (e) { over = true; if (failed) { failed(e); return; } throw e; }
    if (!r.done) { timer = later(turn); return; }
    over = true; done(r.value);
  };
  timer = later(turn);
  return () => { over = true; drop(timer); };
}

/**
 * One thing worked out once, by whoever comes first, and carried on by whoever comes next: `store` a Map, `key` its name in it, `make` the generator
 * of it. To be used as `const v = yield* once(...)`.
 */
export function* once(store, key, make) {
  let q = store.get(key);
  if (!q) { q = { work: make(), done: false, value: null }; store.set(key, q); }
  while (!q.done) {
    const r = q.work.next();
    if (r.done) { q.done = true; q.value = r.value; q.work = null; } else yield;
  }
  return q.value;
}
