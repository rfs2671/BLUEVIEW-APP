/**
 * THE BROWSER'S OWN WORD THAT THE CONNECTION IS GONE OR BACK.
 *
 * On the web NetInfo listens to `navigator.connection` alone where that exists, and a browser need not tell it that the connection is gone or back
 * (Chrome on Windows sends it neither; on the build machine the screen went on saying "You are offline"). The window's own two events are always sent. They say only that
 * something changed; NetInfo is asked again what it is. On a phone's app there is no such window, and nothing is done.
 */
export function onBrowserOnline(ask, win = typeof window === 'undefined' ? null : window) {
  if (!win || typeof win.addEventListener !== 'function' || typeof win.document === 'undefined') return () => {};
  const go = () => { Promise.resolve().then(ask).catch(() => {}); };
  win.addEventListener('online', go);
  win.addEventListener('offline', go);
  return () => { win.removeEventListener('online', go); win.removeEventListener('offline', go); };
}
