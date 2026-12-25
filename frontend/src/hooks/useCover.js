import { useEffect, useRef } from 'react';
import { lastKey, keepLast, dropLast } from '../utils/lastKnown';

/**
 * THE COVER OF A PAGE: what it said, as plain words, for the moment before the app itself has started.
 *
 * On a phone the app needs a second or more to start, and until then only public/index.html is there. It puts this cover
 * up at once: the job, a line that it is from an earlier visit and is being opened, and a few cards of words. There is
 * nothing on it to tap, so nobody taps something that does not answer yet.
 *
 * `cover`: { title, page, cards: [{ h, lines: [] }] } once everything on it has come from the server; null while it has
 * not (what was kept stays); false when this person may not have it, or there is nothing to say (what was kept goes).
 * It is one person's, like everything lastKnown keeps, and goes with their session.
 */
const WAIT_MS = 1500;               // after the page has settled: keeping it is never in the way of showing it
// Too long is cut between two words, and shows that it was.
const cut = (s, n) => {
  const t = String(s == null ? '' : s).replace(/\s+/g, ' ').trim();
  return t.length <= n ? t : `${t.slice(0, n - 3).replace(/\s+\S*$/, '')}...`;
};

export const coverOf = (c) => ({
  title: cut(c.title, 120),
  page: cut(c.page, 60),
  cards: (c.cards || []).slice(0, 8).map((k) => ({ h: cut(k.h, 120), lines: (k.lines || []).map((l) => cut(l, 400)).filter(Boolean).slice(0, 12) })).filter((k) => k.h || k.lines.length),
});

/** A list of jobs: each one's name, and its address when that is something else. */
export const coverOfJobs = (title, jobs) => (jobs && jobs.length ? {
  title, cards: jobs.map((p) => ({ h: p.name || p.address, lines: p.address && p.name && p.address !== p.name ? [p.address] : [] })),
} : false);

export function useCover(who, projectId, name, cover) {
  const key = lastKey(who, projectId || 'all', `cover-${name}`);
  const text = cover ? JSON.stringify(coverOf(cover)) : cover === false ? 'none' : '';
  const kept = useRef('');
  useEffect(() => {
    if (!key || !text || kept.current === key + text) return undefined;
    if (text === 'none') { kept.current = key + text; dropLast(key); return undefined; }
    const t = setTimeout(() => { kept.current = key + text; keepLast(key, JSON.parse(text)); }, WAIT_MS);
    return () => clearTimeout(t);
  }, [key, text]);
}
