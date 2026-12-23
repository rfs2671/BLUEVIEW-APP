/**
 * ONE UPLOAD, HOWEVER MANY TRIES.
 *
 * The app used to give up after 120 s while the server went on and saved the
 * file; picking it again saved a second copy that was read (and paid for)
 * again. Each file now carries an id made here and kept until the server says
 * it has it, so a retry is answered with the file already saved.
 */
const pending = new Map();

const keyOf = (projectId, file) =>
  [projectId, file && file.name, file && file.size, file && file.lastModified].join('|');

const newId = () => `up-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

export function uploadIdFor(projectId, file) {
  const key = keyOf(projectId, file);
  if (!pending.has(key)) pending.set(key, newId());
  return pending.get(key);
}

export function uploadDone(projectId, file) {
  pending.delete(keyOf(projectId, file));
}

const MINUTE = 60000;

/** How long to wait for one file: a slow site connection (64 KB/s) plus the
 * server's own saving, never under the old 120 s, never over 30 minutes (the
 * server takes up to 100 MB). An unknown size gets 15 minutes. */
export function uploadTimeoutMs(size) {
  const bytes = Number(size);
  if (!Number.isFinite(bytes) || bytes <= 0) return 15 * MINUTE;
  const ms = MINUTE + Math.ceil(bytes / (64 * 1024)) * 1000;
  return Math.min(30 * MINUTE, Math.max(2 * MINUTE, ms));
}
