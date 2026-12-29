/**
 * BACK LEAVES WHAT IS OPEN, ONE STEP AT A TIME. A page of the web app that opens something over itself (the 3D building, the walk in it) has no
 * address of its own for it: the phone's Back button, the swipe and the browser's Back would leave the whole job page. So whatever opens puts a step
 * into the browser's history, on the same address, and Back takes the last step away first.
 *
 *   open(shut) -> close()   `shut` is called when the person goes Back. close() is for the page's own button: it takes its step out again.
 *   let(go)                 before the app itself goes to the page before this one: the steps are taken out first, then `go` runs.
 *                         From a page on top of the one with the steps, `go` runs at once: it comes back to them, and they stay.
 *
 * A step is the page's own history entry once more, with `step: n` written on it (how many steps are open there). The router keeps its entries by
 * their `id`; the id stays, so to the router nothing happened, and what is a step here never reaches it. No React, and the window is handed in: the
 * same code runs in a test. hooks/useBackStep.js is the hook.
 */
export function backSteps(win) {
  const open = [];                    // what is open now, the last one opened last
  let mine = 0;                       // moves asked for here: what the browser tells of them is nobody else's business
  let then = [];
  let tidying = false;
  let id = null;                      // the page the steps were made on
  const state = () => win.history.state || {};
  const depth = () => Number(state().step) || 0;
  const hold = (e) => { if (e && e.stopImmediatePropagation) e.stopImmediatePropagation(); };
  const after = () => { const list = then; then = []; for (const go of list) go(); };
  const move = (n) => { mine += 1; win.history.go(n); };

  const moved = (e) => {
    if (mine) { mine -= 1; hold(e); if (!mine) after(); return; }
    if (state().id !== id) return;                                       // another page: the router's
    const at = depth();
    if (at === open.length) return;                                      // back on this page from another one
    hold(e);
    if (at > open.length) { move(open.length - at); return; }            // Forward, to something that is closed: it stays closed
    for (const q of open.splice(at).reverse()) q.shut();
  };
  win.addEventListener('popstate', moved, true);

  // Several things that close at once are one move of the browser.
  const tidy = () => {
    if (tidying) return;
    tidying = true;
    Promise.resolve().then(() => {
      tidying = false;
      const more = state().id === id ? depth() - open.length : 0;
      if (more > 0) move(-more); else if (!mine) after();
    });
  };
  return {
    open(shut) {
      const q = { shut };
      if (!open.length) id = state().id;
      open.push(q);
      // The page was laid out afresh, or loaded again: its old step is still there, and is used again.
      if (depth() < open.length) {
        win.history.replaceState({ ...state(), step: open.length - 1 }, '');
        win.history.pushState({ ...state(), step: open.length }, '');
      }
      // stay: the page itself is gone. Its step is left alone: the browser is on another page by now, or the page is laid out afresh and uses it again.
      return (stay = false) => {
        const k = open.indexOf(q);
        if (k < 0) return;
        open.splice(k, 1);
        if (!stay || open.length) tidy();
      };
    },
    let(go) {
      const here = state().id === id;                                     // else: a page over the one with the steps, which is still open underneath
      if ((!open.length || !here) && !mine && !tidying) { go(); return; }
      then.push(go);
      if (here) open.length = 0;
      tidy();
    },
    count: () => open.length,
  };
}

let own = null;
/** The one of this window; null in the phone app, where Back is a button of the phone's own (BackHandler). */
export function ownSteps() {
  if (own) return own;
  if (typeof window === 'undefined' || !window.history || !window.history.pushState || !window.addEventListener || !window.document) return null;
  own = backSteps(window);
  return own;
}
