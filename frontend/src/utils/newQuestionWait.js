// TWO TAPS BY A SHAKY HAND: the second one lands on the question that has just come up and would answer that one too, for
// a door type the person never read. For this long after a question (or the screen after the last one) appears, a tap
// on an answer does nothing. The buttons keep their look: nobody reads two places in under a second.
export const NEW_QUESTION_WAIT_MS = 700;

// What is on screen now, and since when. The same screen keeps its time; another one starts its own.
export function shownSince(prev, key, now) {
  return prev && prev.key === key ? prev : { key, at: now };
}

export function tooSoon(shown, now) {
  return !!shown && now >= shown.at && now - shown.at < NEW_QUESTION_WAIT_MS;
}
