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
  // Without a modified time, a corrected file of the same name and size would
  // look like a retry and not be saved: it is not matched at all.
  if (!file || file.lastModified == null) return newId();
  const key = keyOf(projectId, file);
  if (!pending.has(key)) pending.set(key, newId());
  return pending.get(key);
}

/** The id this file's upload WILL carry, or null when no two asks about it give the same one. */
export function sameIdFor(projectId, file) {
  return file && file.lastModified != null ? uploadIdFor(projectId, file) : null;
}

export function uploadDone(projectId, file) {
  pending.delete(keyOf(projectId, file));
}

const MINUTE = 60000;

/** The host drops a request still sending its body after 5 minutes (Railway,
 * "public networking: specs and limits"; a whole request may run 15). We stop
 * just before that, so the person gets our words and not a dropped line. */
const LONGEST = 5 * MINUTE - 10000;

/** How long to wait for one file: a slow site connection (64 KB/s) plus the
 * server's own saving, never under the old 120 s. An unknown size waits the
 * longest. */
export function uploadTimeoutMs(size) {
  const bytes = Number(size);
  if (!Number.isFinite(bytes) || bytes <= 0) return LONGEST;
  const ms = MINUTE + Math.ceil(bytes / (64 * 1024)) * 1000;
  return Math.min(LONGEST, Math.max(2 * MINUTE, ms));
}

/** A wait we gave up on carries words where the screens read the server's. */
export function uploadTimeoutError(error) {
  if (error && error.code === 'ECONNABORTED' && !error.response) {
    error.response = { data: { detail: 'The upload took too long and was stopped. Try again on a faster connection. Trying the same file again will not save it twice.' } };
  }
  return error;
}
