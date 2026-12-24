import { readNow } from './readNow';
import { isSiteDeviceToken } from './sessionSurvival';
import { storedFor } from './openFromStored';

/**
 * ALL TABS OF A BROWSER SHARE ONE SIGN-IN. When somebody signs out or in in one of them, the others still show the
 * person before him, and send what he taps as the new one. `left()` is called once this tab's person (`whoIsHere()`) is
 * no longer the one signed in: at once, and also when a tab that slept through it is looked at again. Returns how to
 * stop. The phone app has no tabs: nothing happens there.
 */
const KEY = 'blueview_token';

export function watchOtherTabs(whoIsHere, left) {
  if (typeof window === 'undefined' || !window.addEventListener || typeof document === 'undefined') return () => {};
  const look = (e) => {
    if (e.type === 'storage' && e.key !== null && e.key !== KEY) return;      // (null: everything was cleared)
    const here = whoIsHere();
    if (!here) return;
    const token = readNow(KEY);
    if (token && (here.site_mode ? isSiteDeviceToken(token) : storedFor(here, token))) return;
    left();
  };
  window.addEventListener('storage', look);
  window.addEventListener('pageshow', look);
  document.addEventListener('visibilitychange', look);
  return () => {
    window.removeEventListener('storage', look);
    window.removeEventListener('pageshow', look);
    document.removeEventListener('visibilitychange', look);
  };
}
