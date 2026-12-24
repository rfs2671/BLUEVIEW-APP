/**
 * WHAT THIS BROWSER HAS STORED, WITHOUT WAITING. On the web AsyncStorage is localStorage behind a promise, and a promise
 * means one more drawing of the whole screen: first empty, then with what was stored. That first drawing is the slow
 * part on a phone, so the few things that decide what the first screen looks like are read directly. On the phone app
 * there is no such store: this answers null and the promise is waited for, as before.
 */
export function readNow(key) {
  try {
    if (!key || typeof window === 'undefined' || !window.localStorage) return null;
    return window.localStorage.getItem(key);
  } catch (_e) { return null; }           // a browser that forbids it
}

export function readNowJson(key) {
  try { return JSON.parse(readNow(key)); } catch (_e) { return null; }
}
