import { useEffect, useRef } from 'react';
import { AppState } from 'react-native';
import NetInfo from '@react-native-community/netinfo';

const EVERY_MS = 20000;

/** While `on` (the screen says it could not check): `ask` when the line comes back, when the app or the page is looked at
 * again, and every 20 seconds, so nobody has to tap to get rid of old news. */
export function useAskAgain(on, ask) {
  const askRef = useRef(ask);
  askRef.current = ask;
  useEffect(() => {
    if (!on) return undefined;
    const again = () => askRef.current();
    let up = true;
    const line = NetInfo.addEventListener((s) => {
      const now = !!s.isConnected && s.isInternetReachable !== false;
      if (now && !up) again();
      up = now;
    });
    const looks = AppState.addEventListener('change', (s) => { if (s === 'active') again(); });
    const t = setInterval(again, EVERY_MS);
    return () => { line(); looks.remove(); clearInterval(t); };
  }, [on]);
}
