import { useCallback, useEffect, useRef, useState } from 'react';
import { planToolsAPI } from '../utils/api';
import { isLive } from '../utils/readingProgress';

// The run of this job's drawings as the server last worked it out: every 10 seconds while it goes on, every minute
// otherwise (somebody else may have sent files). An answer that does not come leaves what is shown.
// -> { run, readBefore (null = not known), again }
export default function useSetRun(projectId, allowed) {
  const [got, setGot] = useState({ run: null, readBefore: null });
  const [n, setN] = useState(0);
  const seq = useRef(0);
  const live = isLive(got.run);
  useEffect(() => { setGot({ run: null, readBefore: null }); }, [projectId]);
  useEffect(() => {
    if (!allowed || !projectId) return undefined;
    const mine = (seq.current += 1);
    let timer;
    const look = async () => {
      let next = live;
      try {
        const d = await planToolsAPI.setRun(projectId);
        if (mine !== seq.current) return;
        next = isLive(d && d.run);
        setGot({ run: (d && d.run) || null, readBefore: d && typeof d.read_before === 'boolean' ? d.read_before : null });
      } catch (_e) { /* asked again */ }
      if (mine === seq.current) timer = setTimeout(look, next ? 10000 : 60000);
    };
    look();
    return () => { seq.current += 1; clearTimeout(timer); };
    // `live` is only the first guess of how soon to ask again
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, allowed, n]);
  return { ...got, live, again: useCallback(() => setN((x) => x + 1), []) };
}
