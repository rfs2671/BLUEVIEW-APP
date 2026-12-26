import { startTransition, useState } from 'react';
import { afterPaint } from '../utils/afterPaint';

/**
 * A CONTROL THAT ANSWERS THE FINGER BEFORE THE PAGE DOES.
 *
 * Tapping a card or a switch changes a long page, and on a phone drawing that page took longer than a tap may take. So
 * the control alone is drawn, and is on the screen, as it will be; only then is the page told, and drawn in between other
 * work. Until the page has followed, what was tapped is shown; from then on what the page says, so a tap the page did not
 * take is not left standing. A second tap in between is shown at once too, and the first one no longer ends it.
 *
 * const [shown, tap] = useTapFirst(value);   tap(next, () => tellThePage(next));
 */
export function useTapFirst(value) {
  const [tapped, setTapped] = useState(null);
  const tap = (next, tell) => {
    const mine = { next };
    setTapped(mine);
    afterPaint().then(() => startTransition(() => {
      tell();
      setTapped((now) => (now === mine ? null : now));
    }));
  };
  return [tapped ? tapped.next : value, tap];
}
