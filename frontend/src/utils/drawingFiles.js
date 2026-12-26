/**
 * The drawing files, as GET /api/projects/{id}/drawing-files-status reports them:
 *   { files: [{ file_id, name, state: 'reading'|'read'|'partial'|'waiting'|'not_used'|'failed',
 *               label, next_step, pages, not_used, in_use }],
 *     not_in_numbers: { words, gaps }, failed_count, drawings_changed: { sentence, on } | null }
 * The words for one file and the "drawings changed" sentence are the server's; nothing
 * is re-worded here. Anything missing reads as "nothing to say", never as "read".
 */

export function filesById(data) {
  const out = new Map();
  for (const f of (data && Array.isArray(data.files) ? data.files : [])) {
    if (f && f.file_id) out.set(String(f.file_id), f);
  }
  return out;
}

/**
 * What is not in the numbers, for the head of Takeoff & Model: { words, gaps }. The server's one list of every drawing and
 * sheet of the job, by name, the same as the last word of the bar. `gaps`: something is missing that should be there.
 */
export function notInNumbers(data) {
  const n = data && data.not_in_numbers;
  if (n && typeof n.words === 'string') return { words: n.words, gaps: !!n.gaps };
  const words = [failedLine(data), missingLine(data)].filter(Boolean).join(' ');   // a server that does not send it
  return { words, gaps: !!words };
}

/** Files that could not be read, or '' when every file was read. */
export function failedLine(data) {
  const n = Math.max(0, Math.floor(Number(data && data.failed_count) || 0));
  if (!n) return '';
  return n === 1 ? '1 file could not be read. It is not in these numbers.'
    : `${n} files could not be read. They are not in these numbers.`;
}

/** The pages of partly read files that are not in the numbers, named by the server. */
export function missingLine(data) {
  return String((data && data.missing_pages) || '');
}

/** True when a file needs a person to look: it failed, some of its pages did, or another file is used instead. */
export function needsLooking(data) {
  return [...filesById(data).values()].some((f) => f.state === 'failed' || f.state === 'partial' || !!f.not_used
    || (f.state === 'waiting' && !!f.next_step));    // held for the daily page limit
}

/** The files whose own line in a list of files says that they are not in the numbers, or not all of them: a notice beside that list
 * (ScanNotice) does not say it again. */
export function namesSaid(data) {
  return [...filesById(data).values()].filter((f) => ['failed', 'partial', 'not_used', 'waiting'].includes(f.state)).map((f) => String(f.name || ''));
}

export function anyReading(data) {
  return [...filesById(data).values()].some((f) => f.state === 'reading');
}

export function changedSentence(data) {
  const c = data && data.drawings_changed;
  return c && typeof c.sentence === 'string' ? c.sentence : '';
}
