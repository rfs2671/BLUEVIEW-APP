/**
 * THE FLOOR PLAN PICTURES, ASKED FOR ONE AFTER ANOTHER. No 3D library, no React; the clock and the fetching are handed in.
 *
 * The floor on show comes first, and at once, whatever else is on its way. One that is slow (a big drawing is made the first time somebody
 * looks at it, and that takes a while) does not hold up the others: after WAIT_MS the next one is asked for beside it.
 *
 * WHAT IS SAID IS TRUE: a picture is 'failed' only when its request really ended in an error, never because it takes long. While a request
 * is open, or the server answers that it is still being made (`coming`), it is on its way.
 */
import { retryWait } from './modelViewerPlans';

export const WAIT_MS = 20000;        // a picture that has not come by now no longer holds up the others
const MOST = 3;                      // and so many are asked for side by side at most,
const MOST_SHOWN = 5;                // or so many while somebody goes from floor to floor: each floor on show is asked for at once
const SOON_MS = 1000;                // one that is still being made is asked for again after this

/**
 * order() the addresses, the floor on show first ([] while nothing is to be fetched); get(url) -> promise; show(url, picture);
 * say(url, 'failed' | 'refused' | 'coming'). Returns { go, again(url?), have(url), stop }.
 */
export function planQueue({ order, get, show, say, now = () => performance.now(), later = setTimeout, cancel = clearTimeout }) {
  const rows = new Map();            // address -> { times: how often it failed, at: when it is due (Infinity: here, or refused), open, slow }
  let stopped = false; let timer = 0;
  const ask = (url) => {
    const q = rows.get(url) || { times: 0 };
    rows.set(url, q);
    Object.assign(q, { at: Infinity, open: true, slow: false });
    const t = later(() => { q.slow = true; go(); }, WAIT_MS);
    get(url).then((got) => { if (stopped) { if (got && got.bmp && got.bmp.close) got.bmp.close(); return; } show(url, got); }).catch((e) => {
      if (stopped) return;
      if (e && e.coming) { q.at = now() + SOON_MS; say(url, 'coming'); return; }
      if (e && e.response && e.response.status === 409) { say(url, 'refused'); return; }
      // The picture is an extra: without it the floor stands on a plain board, and the words on the picture say so.
      q.times += 1; q.at = now() + retryWait(q.times); say(url, 'failed');
    }).then(() => { cancel(t); q.open = false; go(); });
  };
  function go() {
    cancel(timer);
    if (stopped) return;
    const list = order();
    for (const url of list) {
      const q = rows.get(url);
      if (q && (q.open || q.at > now())) continue;
      const open = [...rows.values()].filter((x) => x.open);
      if (open.length >= (url === list[0] ? MOST_SHOWN : MOST) || (url !== list[0] && open.some((x) => !x.slow))) break;
      ask(url);
    }
    const soon = Math.min(...[...rows.values()].filter((x) => !x.open).map((x) => x.at));
    if (list.length && Number.isFinite(soon)) timer = later(go, Math.max(500, soon - now()));
  }
  return {
    go,
    /** The internet is back, the building was opened again, a floor was chosen: what failed is asked for now. */
    again(url) { for (const [u, q] of rows) if (!q.open && Number.isFinite(q.at) && (!url || u === url)) q.at = 0; go(); },
    have(url) { rows.set(url, { times: 0, at: Infinity, open: false, slow: false }); },
    stop() { stopped = true; cancel(timer); },
  };
}
