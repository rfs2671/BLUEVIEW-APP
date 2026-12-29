/**
 * The 3D building inside the phone app: which page the web view opens, what it may open, and how the sign-in gets there.
 * (src/components/ModelViewer.jsx draws it; app/projects/[id]/plan-tools.jsx answers `?only=3d` with the building alone.)
 */
// The app's own address. www.levelog.com is the front page: it sends a job's address on to this one, which is another address to a web view.
const given = String(process.env.EXPO_PUBLIC_WEB_APP_URL || '').replace(/\/+$/, '');
export const WEB_ORIGIN = /^https:\/\/[^/]+$/.test(given) ? given : 'https://app.levelog.com';

/** The building's page. No sign-in in it: an address is written down in too many places. */
export function buildingUrl(projectId, { set, level } = {}) {
  const q = [['only', '3d'], ['set', set], ['floor', level]].filter(([, v]) => v).map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`);
  return `${WEB_ORIGIN}/projects/${encodeURIComponent(String(projectId))}/plan-tools?${q.join('&')}`;
}

/** Exactly our own address: not one that only starts with the same letters. */
export function isOurs(url) {
  const u = String(url || '');
  return u === 'about:blank' || u === WEB_ORIGIN || u.startsWith(`${WEB_ORIGIN}/`);
}

export const isSignIn = (url) => isOurs(url) && /^\/login(\/|\?|#|$)/.test(String(url).slice(WEB_ORIGIN.length));

/**
 * Runs in the page before any of its own code. The page asks its storage who is signed in (the token AND the account: AuthContext
 * takes one without the other for nobody); in here that storage is memory, all of it, so neither the sign-in nor the job's pages are
 * written down in the web view, and the next person on a shared phone finds nothing. On any other address it does nothing.
 * `__levelogInApp` tells the page that it is drawn inside the app.
 */
export function startScript({ token, user, dark }) {
  const held = JSON.stringify({ blueview_token: String(token), blueview_user: JSON.stringify(user), blueview_theme: dark ? 'dark' : 'light' }).replace(/</g, '\\u003c')
    .replace(/\u2028/g, '\\u2028').replace(/\u2029/g, '\\u2029');
  return `(function(){try{if(window.top!==window||location.origin!==${JSON.stringify(WEB_ORIGIN)}||window.__levelogInApp)return;`
    + `window.__levelogInApp=true;var h=new Map(Object.entries(${held})),P=Storage.prototype;`
    + `P.getItem=function(k){k=String(k);return h.has(k)?h.get(k):null};`
    + `P.setItem=function(k,v){h.set(String(k),String(v))};`
    + `P.removeItem=function(k){h.delete(String(k))};P.clear=function(){h.clear()};`
    + `P.key=function(i){return Array.from(h.keys())[i]||null};Object.defineProperty(P,'length',{configurable:true,get:function(){return h.size}});`
    + `}catch(e){}})();true;`;
}

/** On the page's side: is it drawn inside the phone app? */
export const insideApp = () => typeof window !== 'undefined' && !!window.__levelogInApp;

/**
 * On the page's side: the building's page is in the app, and the sign-in is not there yet. Android runs a web view's first script at
 * about the time the page starts, with no promise that it is before the page's own code (react-native-webview 13.15 evaluates it from
 * onPageStarted), so the page asks and waits (askForSignIn) instead of finding nobody signed in and going to the sign-in page.
 */
export const waitsForSignIn = () => typeof window !== 'undefined' && !!window.ReactNativeWebView && !window.__levelogInApp
  && /[?&]only=3d(&|$)/.test(String((window.location && window.location.search) || ''));

export const NEEDS_SIGN_IN = 'building-needs-sign-in';

/** Asks until the app has answered; `then` runs once. Returns the way to stop. */
export function askForSignIn(then) {
  const ask = () => {
    if (window.__levelogInApp) { clearInterval(t); then(); return; }
    try { window.ReactNativeWebView.postMessage(JSON.stringify({ type: NEEDS_SIGN_IN })); } catch (_e) { /* asked again */ }
  };
  const t = setInterval(ask, 150);
  ask();
  return () => clearInterval(t);
}

/** On the page's side: tells the app that the page is there. */
export function sayPageIsUp() {
  try { if (window.ReactNativeWebView) window.ReactNativeWebView.postMessage(JSON.stringify({ type: 'building-page' })); } catch (_e) { /* a browser */ }
}

export const WALKING = 'building-walk';

/** On the page's side: somebody is walking through the building, or has left it. The app's Back button then leaves the walk first. */
export function sayWalking(on) {
  try { if (window.ReactNativeWebView) window.ReactNativeWebView.postMessage(JSON.stringify({ type: WALKING, on: !!on })); } catch (_e) { /* a browser */ }
}
