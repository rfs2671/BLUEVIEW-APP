/**
 * The 3D building inside the phone app: which page the web view opens, what it may open, and how the sign-in gets there.
 * (src/components/ModelViewer.jsx draws it; app/projects/[id]/plan-tools.jsx answers `?only=3d` with the building alone.)
 */
const given = String(process.env.EXPO_PUBLIC_WEB_APP_URL || '').replace(/\/+$/, '');
export const WEB_ORIGIN = /^https:\/\/[^/]+$/.test(given) ? given : 'https://www.levelog.com';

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
 * Runs in the page before any of its own code. The page asks its storage who is signed in; these answers come from memory
 * instead, so nothing of the sign-in is written down in the web view and it is gone when the page is. On any other address it does
 * nothing. `__levelogInApp` tells the page that it is drawn inside the app.
 */
export function startScript({ token, dark }) {
  const held = JSON.stringify({ blueview_token: String(token), blueview_theme: dark ? 'dark' : 'light' }).replace(/</g, '\\u003c')
    .replace(/\u2028/g, '\\u2028').replace(/\u2029/g, '\\u2029');
  return `(function(){try{if(window.top!==window||location.origin!==${JSON.stringify(WEB_ORIGIN)}||window.__levelogInApp)return;`
    + `window.__levelogInApp=true;var h=${held},P=Storage.prototype,g=P.getItem,s=P.setItem,r=P.removeItem;`
    + `P.getItem=function(k){return Object.prototype.hasOwnProperty.call(h,k)?h[k]:g.call(this,k)};`
    + `P.setItem=function(k,v){if(Object.prototype.hasOwnProperty.call(h,k)){h[k]=String(v)}else{s.call(this,k,v)}};`
    + `P.removeItem=function(k){if(Object.prototype.hasOwnProperty.call(h,k)){h[k]=null}else{r.call(this,k)}};`
    + `}catch(e){}})();true;`;
}

/** On the page's side: is it drawn inside the phone app? */
export const insideApp = () => typeof window !== 'undefined' && !!window.__levelogInApp;

/** On the page's side: tells the app that the page is there. */
export function sayPageIsUp() {
  try { if (window.ReactNativeWebView) window.ReactNativeWebView.postMessage(JSON.stringify({ type: 'building-page' })); } catch (_e) { /* a browser */ }
}
