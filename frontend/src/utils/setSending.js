/**
 * WHAT THE SERVER IS TOLD WHILE FILES ARE SENT, so that the bar counts from the tap on Upload and the set is known
 * to be complete only when every chosen file is there: names, sizes and bytes sent, before the first file and then
 * at most every five seconds (POST .../plan-set-run/sending). Telling it never holds up and never fails an upload.
 * `idOf(file)` is the id its upload carries (uploadIdentity.sameIdFor): two files of one name are two files.
 */
export const EVERY_MS = 5000;

export function createSending(files, tell, { readAfter = false, now = () => Date.now(), idOf = () => null } = {}) {
  const rows = (files || []).map((f) => ({ name: (f && f.name) || 'file.pdf', size: Number(f && (f.size ?? (f.file && f.file.size))) || 0, sent: 0, over: false, ...(f && idOf(f) ? { id: idOf(f) } : {}) }));
  let last = -Infinity;
  const say = async (force) => {
    if (!rows.length || (!force && now() - last < EVERY_MS)) return;
    last = now();
    try {
      await tell({ files: rows.map((r) => ({ ...r })), read_after: !!readAfter });
    } catch (_e) { /* an older server, or no signal: the upload itself says what went wrong */ }
  };
  const row = (file) => rows[(files || []).indexOf(file)];
  return {
    /** Before the first file. Awaited, so that the first file finds the whole list there. */
    begin: () => say(true),
    /** `bytes` of this file have gone out (the form around the file counts a little more than the file). */
    sent: (file, bytes) => {
      const r = row(file);
      if (r && Number.isFinite(bytes)) r.sent = Math.max(r.sent, Math.min(bytes, r.size));
      return say(false);
    },
    /** This file did not go: nothing waits for it. */
    failed: (file) => { const r = row(file); if (r) r.over = true; return say(true); },
    /** Still here (a slow line gives no progress for a while). */
    alive: () => say(false),
  };
}

// ── WHAT THIS PHONE IS SENDING, for every screen of the job: the upload goes on when the screen that began it is left ──
const here = new Map();
const ears = new Set();

/** { files, now (which one), pct (of the bytes; null = not known), again, landed (how many are there), lost: [] } while files are sent;
 * { lost: [names] } after an upload that left some behind, until the next one; null otherwise. */
export const sendingHere = (projectId) => here.get(String(projectId)) || null;
export const forgetLost = (projectId) => {
  const v = here.get(String(projectId));
  if (v && !v.files) { here.delete(String(projectId)); ears.forEach((fn) => fn()); }
};
export const watchSending = (fn) => { ears.add(fn); return () => { ears.delete(fn); }; };

export function showSending(projectId, files, sizeOf = (f) => Number(f && (f.size ?? (f.file && f.file.size))) || 0) {
  const rows = (files || []).map((f) => ({ f, name: (f && f.name) || 'file.pdf', size: sizeOf(f), sent: 0, state: 'waits', again: false }));
  const key = String(projectId);
  const say = () => {
    const over = rows.filter((r) => r.state === 'there' || r.state === 'lost');
    const goes = rows.filter((r) => r.state !== 'lost');
    const all = goes.reduce((n, r) => n + r.size, 0);
    const out = goes.reduce((n, r) => n + (r.state === 'there' ? r.size : Math.min(r.sent, r.size)), 0);
    const v = {
      files: rows.length, now: Math.min(rows.length, over.length + 1), pct: all && goes.every((r) => r.size) ? Math.min(99, Math.floor((out / all) * 100)) : null,
      again: rows.some((r) => r.again), landed: rows.filter((r) => r.state === 'there').length, lost: rows.filter((r) => r.state === 'lost').map((r) => r.name),
    };
    const was = here.get(key);
    if (was && JSON.stringify(was) === JSON.stringify(v)) return;
    here.set(key, v);
    ears.forEach((fn) => fn());
  };
  const change = (file, more) => { const r = rows.find((x) => x.f === file); if (r) { Object.assign(r, more); say(); } };
  say();
  return {
    sent: (file, bytes, again) => change(file, { sent: Number(bytes) || 0, again: !!again }),
    there: (file) => change(file, { state: 'there', again: false }),
    lost: (file) => change(file, { state: 'lost', again: false }),
    end: () => {
      const lost = rows.filter((r) => r.state !== 'there').map((r) => r.name);
      if (lost.length) here.set(key, { lost }); else here.delete(key);
      ears.forEach((fn) => fn());
    },
  };
}
