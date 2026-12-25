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
