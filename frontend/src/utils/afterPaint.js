/**
 * Settles once what was just drawn is on the glass, so work that is not part of the answer to a tap can wait for it.
 * A page that is not being looked at draws nothing, so there it is only a short wait.
 */
export const afterPaint = () => new Promise((done) => {
  setTimeout(done, 120);
  if (typeof requestAnimationFrame === 'function') requestAnimationFrame(() => setTimeout(done, 0));
});
