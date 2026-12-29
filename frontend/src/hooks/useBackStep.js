import { useEffect, useRef } from 'react';
import { ownSteps } from '../utils/backSteps';

/** While `on`, the browser's Back (and the phone's, in a browser) calls `shut` instead of leaving the page. See utils/backSteps.js. */
export function useBackStep(on, shut) {
  const now = useRef(shut);
  now.current = shut;
  const gone = useRef(false);
  useEffect(() => { gone.current = false; return () => { gone.current = true; }; }, []);      // (runs before the one below when the page goes)
  useEffect(() => {
    const steps = on ? ownSteps() : null;
    if (!steps) return undefined;
    const close = steps.open(() => now.current());
    return () => close(gone.current);
  }, [on]);
}
