import { useEffect, useRef, useState } from 'react';
import { onReading, readingAge, readingRunning } from '../utils/readingWatch';

const TICK_MS = 10000;
const QUIET_MS = 60000;             // nothing is being read: look once a minute, somebody else may start it

/**
 * How many readings of this job have ENDED while this screen is open. A screen that keeps a list asks for it again when
 * the number goes up. `look` asks the server how the reading stands (and says it to readingSeen): every 10 seconds while
 * the drawings are being read, once a minute otherwise, never when another screen has just asked or nobody is looking.
 */
export function useReadingWatch(projectId, on, look) {
  const [ends, setEnds] = useState(0);
  const lookRef = useRef(look);
  lookRef.current = look;
  useEffect(() => onReading((id, what) => { if (what === 'ended' && id === projectId) setEnds((n) => n + 1); }), [projectId]);
  useEffect(() => {
    if (!on || !projectId) return undefined;
    let tried = Date.now();
    const t = setInterval(() => {
      if (typeof document !== 'undefined' && document.hidden) return;
      const every = (readingRunning(projectId) ? TICK_MS : QUIET_MS) - TICK_MS / 2;
      if (Math.min(Date.now() - tried, readingAge(projectId)) < every) return;
      tried = Date.now();
      Promise.resolve(lookRef.current()).catch(() => null);
    }, TICK_MS);
    return () => clearInterval(t);
  }, [projectId, on]);
  return ends;
}
