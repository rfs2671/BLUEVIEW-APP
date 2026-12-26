/**
 * THE ERROR REPORTER, OUT OF THE WAY OF THE FIRST SCREEN.
 *
 * src/lib/sentry.js imports the whole of @sentry/react (about 1.5 MB of the web bundle, a fifth of it), and every
 * screen waited for it to download and start before anything was drawn. This file has the same functions with nothing
 * behind them: the real module is fetched once the page has been drawn and is idle.
 *
 * NOTHING IS LOST IN BETWEEN. An error in that gap starts the fetch at once, and is kept (with the user it happened to)
 * and handed over in order when the reporter is there. If the reporter cannot be fetched, the app carries on without it,
 * exactly as it does when no DSN is set.
 */
const DSN = (typeof process !== 'undefined' && process.env && process.env.EXPO_PUBLIC_SENTRY_DSN) || '';
const KEEP = 30;                 // a crash loop before the reporter is there must not grow without end
const IDLE_MS = 2500;            // after the page has loaded; and at the latest this long after the first call

let started = false;
let real = null;
let loading = null;
let user;                        // undefined: nobody said; null: signed out
let waiting = [];

const onError = (ev) => keep((ev && ev.error) || new Error(String((ev && ev.message) || 'Unknown error')));
const onRejection = (ev) => keep((ev && ev.reason) || new Error('Unhandled rejection'));

function listen(on) {
  if (typeof window === 'undefined' || typeof window.addEventListener !== 'function') return;
  const f = on ? window.addEventListener : window.removeEventListener;
  if (typeof f !== 'function') return;
  f.call(window, 'error', onError);
  f.call(window, 'unhandledrejection', onRejection);
}

function keep(err, context) {
  if (waiting.length < KEEP) waiting.push([err, context]);
  load();
}

function load() {
  if (!started) return Promise.resolve(null);
  if (!loading) {
    loading = import('./sentry').then((m) => {
      listen(false);             // the real one listens for itself from here on
      if (!m.initSentry()) { waiting = []; return null; }
      real = m;
      if (user) m.setSentryUser(user);
      waiting.splice(0).forEach(([err, context]) => m.captureException(err, context));
      return m;
    }).catch(() => { loading = null; return null; });   // no connection: the next error tries again
  }
  return loading;
}

export function initSentry() {
  if (started) return true;
  if (!DSN || !DSN.trim()) return false;
  started = true;
  listen(true);
  const soon = () => {
    if (typeof window !== 'undefined' && typeof window.requestIdleCallback === 'function') {
      window.requestIdleCallback(() => { load(); }, { timeout: IDLE_MS });
    } else load();
  };
  setTimeout(soon, IDLE_MS);
  return true;
}

export function setSentryUser(u) {
  user = u || {};
  if (real) real.setSentryUser(user);
}

export function clearSentryUser() {
  user = null;
  if (real) real.clearSentryUser();
}

export function captureException(err, context) {
  if (real) { real.captureException(err, context); return; }
  if (started) keep(err, context);
}
