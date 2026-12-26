import { useEffect, useRef, useState } from 'react';
import { onReading, readingAge, readingRunning } from '../utils/readingWatch';

const TICK_MS = 10000;
const QUIET_MS = 60000;             // nothing is being read: look once a minute, somebody else may start it

/**
 * How many readings of this job have ENDED while this screen is open. A screen that keeps a list asks for it again when
 * the number goes up. `look` asks the server how the reading stands (and says it to readingSeen): every 10 seconds while
 * the drawings are being read, once a minute otherwise, never when another screen has just asked or nobody is looking.
 *
 * AN END IS SEEN ONLY BY COMPARING WITH HOW IT STOOD WHEN THE LISTS WERE ASKED FOR. So that is asked beside the lists:
 * by the screen itself, or here when `now` is set (a screen that does not ask it for anything else). When that first
 * answer did not get through, the lists on the screen are of an unknown age: it is asked again every 10 seconds, and
 * the first answer that does come counts as an end.
 */
export function useReadingWatch(projectId, on, look, { now = false } = {}) {
  const [ends, setEnds] = useState(0);
  const lookRef = useRef(look);
  lookRef.current = look;
  useEffect(() => onReading((id, what) => { if (what === 'ended' && id === projectId) setEnds((n) => n + 1); }), [projectId]);
  useEffect(() => {
    if (!on || !projectId) return undefined;
    const known = () => readingAge(projectId) !== Infinity;
    let tried = Date.now();
    let live = true;
    let busy = false;
    const ask = async (opening) => {
      const blind = !opening && !known();
      tried = Date.now();
      busy = true;
      try { await lookRef.current(); } catch (_e) { /* not an end */ }
      busy = false;
      if (live && blind && known() && !readingRunning(projectId)) setEnds((n) => n + 1);
    };
    if (now && readingAge(projectId) >= TICK_MS) ask(true);       // also in a tab nobody is looking at yet
    const t = setInterval(() => {
      if (busy || (typeof document !== 'undefined' && document.hidden)) return;
      const every = (readingRunning(projectId) || !known() ? TICK_MS : QUIET_MS) - TICK_MS / 2;
      if (Math.min(Date.now() - tried, readingAge(projectId)) < every) return;
      ask(false);
    }, TICK_MS);
    return () => { live = false; clearInterval(t); };
  }, [projectId, on, now]);
  return ends;
}
