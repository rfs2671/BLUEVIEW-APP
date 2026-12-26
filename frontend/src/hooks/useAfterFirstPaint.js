import { useEffect, useState } from 'react';

// False in the first drawing, true right after it is on the screen: what is below the fold is built then, so what is on
// the first screen does not wait for it.
export function useAfterFirstPaint() {
  const [after, setAfter] = useState(false);
  useEffect(() => {
    let t;
    const f = requestAnimationFrame(() => { t = setTimeout(() => setAfter(true), 0); });
    return () => { cancelAnimationFrame(f); clearTimeout(t); };
  }, []);
  return after;
}
