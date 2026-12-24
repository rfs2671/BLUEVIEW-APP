/**
 * WHAT IS KNOWN ABOUT A READING OF THE DRAWINGS, on every screen at once.
 *
 * Lists that were asked for before a reading ended are about the old drawings. Whoever hears from the server how the
 * reading stands says it here (readingSeen); everything that keeps a list hears when a reading STARTED or ENDED and
 * throws its list away: the questions fetched ahead, the open questions screen, Takeoff & Model.
 *
 * ENDED is also: it was over before and is over now, but the drawings were read in between (another person, another
 * phone, or this page was asleep). The stamp of the last reading says so.
 *
 * AN ANSWER THAT DID NOT COME IS NOT AN END. A failed look changes nothing here.
 */
const known = new Map();            // projectId -> { running, stamp, at }
const hears = new Set();

const stampOf = (raw) => {
  const last = (raw.last_result && typeof raw.last_result === 'object') ? raw.last_result : {};
  return JSON.stringify([last.ended_at || null, raw.last_written_at || null, raw.rows == null ? null : raw.rows]);
};

// Drawings that a sync changed are being sorted in: they are read afterwards too, and until then nothing on the screen fits.
const sorting = (raw) => !!(raw.reindex_in_flight && (!Array.isArray(raw.reindex_in_flight) || raw.reindex_in_flight.length));

/** The server's own answer about the reading of this job. Returns it, so it can sit in a chain. */
export function readingSeen(projectId, raw, now = Date.now()) {
  if (!raw || typeof raw !== 'object') return raw;
  const was = known.get(projectId);
  const is = { running: !!raw.running || sorting(raw), stamp: stampOf(raw), at: now };
  known.set(projectId, is);
  const what = is.running ? (was && was.running ? '' : 'started')
    : was && (was.running || was.stamp !== is.stamp) ? 'ended' : '';
  if (what) [...hears].forEach((f) => f(projectId, what));
  return raw;
}

/** f(projectId, 'started' | 'ended'); returns how to stop hearing it. */
export function onReading(f) { hears.add(f); return () => hears.delete(f); }

export const readingRunning = (projectId) => !!(known.get(projectId) || {}).running;
/** How long ago the server last said how it stands (ms); Infinity when it never did. */
export const readingAge = (projectId, now = Date.now()) => { const k = known.get(projectId); return k ? now - k.at : Infinity; };
