// "Ask again every few seconds" for a screen that follows something. ONE QUESTION AT A TIME: while the last one has no
// answer yet no new one is sent. A new one would make the screen throw the slow answer away, so a server that needs longer
// than the pause was never heard at all, and every question made it slower. A question that gets no answer for GIVE_UP_MS
// is given up.

export const GIVE_UP_MS = 90000;

/** Calls `look` every `ms`; the returned function stops it. `look` answers with a promise. */
export function lookEvery(look, ms, now = Date.now) {
  let since = null;
  let turn = 0;
  const t = setInterval(() => {
    if (since !== null && now() - since < GIVE_UP_MS) return;
    since = now();
    const mine = (turn += 1);
    Promise.resolve().then(look).catch(() => {}).then(() => { if (mine === turn) since = null; });
  }, ms);
  return () => clearInterval(t);
}

/** `ask(how)` for a screen where several things look at the same answer: a look by itself (`how.quiet`) that comes while a
 * question is still out waits for that answer instead of putting a new question over it. Anything a person asked for is asked. */
export function oneQuestion(ask, now = Date.now) {
  let out = null;
  return (how = {}) => {
    if (how.quiet && out && now() - out.at < GIVE_UP_MS) return out.answer;
    const mine = { at: now() };
    const done = () => { if (out === mine) out = null; };
    mine.answer = ask(how).then((v) => { done(); return v; }, (e) => { done(); throw e; });
    out = mine;
    return mine.answer;
  };
}
