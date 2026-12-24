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
    if (!d || !workerOf(d)) continue;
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
      _pending: true,
    });
  }
  return rows;
}

/** Where `row` is in `list`: the same document, or else the same worker's (one orientation per worker and job, as the server counts). */
const placeOf = (list, row) => {
  const id = idOf(row); const w = workerOf(row);
  const same = id ? list.findIndex((o) => idOf(o) === id) : -1;
  if (same >= 0) return same;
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

const signed = (o) => !!o.cp_signature;
const filed = (o) => !!o.is_locked || (o.status === 'submitted' && signed(o));
const tradeOf = (o) => String(o?.data?.worker_trade || '').trim();
const says = (srv, own) => srv.status === own.status && signed(srv) === signed(own) && tradeOf(srv) === tradeOf(own);

/**
 * The server's list, with what it does not have yet.
 *   shown    what was on the screen (withUnsent);
 *   before   what was waiting when the server was asked;
 *   after    what is waiting now that it answered.
 * A row the server has never seen stays, flagged. A row it has: this device's copy is shown while it waits, and also when it
 * was sent while the server was answering and the answer is older than that. Otherwise the server's copy is right; and it is
 * always right about a record that is filed there: a waiting change that is not a signature cannot reopen one.
 */
export function withServer(server, shown, before, after) {
  const list = [...server]; const rest = [];
  shown.filter((o) => o?._pending && workerOf(o)).forEach((own) => {
    const i = placeOf(list, own);
    if (i < 0) { rest.push(own); return; }
    const waits = (rows) => rows.some((u) => workerOf(u) === workerOf(own));
    const srv = list[i];
    if (filed(srv) && !filed(own)) return;
    if (waits(after) || (waits(before) && !says(srv, own))) list[i] = { ...srv, ...own, id: idOf(srv), _id: srv._id, _pending: true };
  });
  return [...rest, ...list];
}
