import { getPendingKeys, readDraft } from './logbookDrafts';
import { parseDraftKey } from './draftSync';
import { mayISend } from './accountQueues';

/**
 * THE ORIENTATIONS OF ONE JOB: what the server said, and what is still only on this device.
 *
 * An orientation recorded, signed or given a trade with no signal waits in the send queue as a draft, under this person's
 * name (accountQueues). THE QUEUE IS THE RECORD OF WHAT IS NOT ON THE SERVER, and the rows for it are made from it every
 * time the screen opens. They used to be found only in the kept list, which is a page and goes when the session ends
 * (keptPages): the worker was off the screen while his orientation was still waiting to be sent.
 */
const LOG_TYPE = 'subcontractor_orientation';

const idOf = (o) => o?.id || o?._id || null;
const workerOf = (o) => o?.data?.worker_id || null;

/** The rows waiting to be sent for this job, newest first. Only those that would be sent as the person signed in now. */
export async function unsentOrientations(projectId) {
  const rows = [];
  for (const key of await getPendingKeys()) {
    const p = parseDraftKey(key);
    if (!p || p.logType !== LOG_TYPE || p.projectId !== String(projectId) || !(await mayISend(key))) continue;
    const d = await readDraft(key);
    if (!d || !(workerOf(d) || d.backend_id)) continue;
    rows.unshift({
      ...(d.backend_id ? { id: d.backend_id } : null),
      _local_id: p.workerId,
      project_id: projectId,
      log_type: LOG_TYPE,
      date: p.date,
      data: d.data,
      cp_signature: d.cp_signature,
      cp_name: d.cp_name,
      status: d.status,
      ...(d.finalized ? { is_locked: true } : null),
      // A correction is queued under its own record's id, not the worker's: the screen finds its draft that way.
      ...(d.backend_id && workerOf(d) && p.workerId === String(d.backend_id) ? { is_amendment: true } : null),
      _pending: true,
    });
  }
  return rows;
}

/** Where `row` is in `list`: the same document, or else the same worker's (one orientation per worker and job, as the server counts). */
const placeOf = (list, row) => {
  const id = idOf(row); const w = workerOf(row);
  const same = id ? list.findIndex((o) => idOf(o) === id) : -1;
  if (same >= 0 || row.is_amendment) return same;          // a correction is never the record it corrects
  const own = w ? list.findIndex((o) => workerOf(o) === w && !o.is_amendment) : -1;
  return own >= 0 || !w ? own : list.findIndex((o) => workerOf(o) === w);
};

/** The kept list with what is waiting on it: also when the list itself is gone, or never knew. */
export function withUnsent(kept, unsent) {
  const list = [...kept]; const added = [];
  unsent.forEach((u) => {
    const i = placeOf(list, u);
    if (i >= 0) list[i] = { ...list[i], ...u }; else added.push(u);
  });
  return [...added, ...list];
}
