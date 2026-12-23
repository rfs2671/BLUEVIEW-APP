/**
 * The Dropbox tree, as one shape shared by every screen that renders it.
 *
 * Plans and documents were two screens because they were two lists. They are
 * one tree: `/api/projects/{id}/dropbox-files` returns a FLAT array whose rows
 * each carry a `path`, and the folder structure is already in those paths. The
 * grouping below is the only thing that was ever missing, and app/site/
 * documents.jsx had been carrying a private copy of it.
 *
 * ── THE COUNTS DESCRIBE WHAT IS ON SCREEN, AND COME FROM ONE LIST ──────────
 *
 * `POST /sync-dropbox` returns a `file_count` taken from a recursive Dropbox
 * listing, and the screens use it for the "N files" line after a sync (#242).
 * That number is CORRECT for what Dropbox holds and WRONG for what the tree is
 * showing, because the background copy into project_files has not finished —
 * that is the same gap that once produced "3 files synced" on a folder of 15.
 *
 * So a headline reading "412 files in 9 folders" must take BOTH numbers from
 * the file list it is sitting above, never one from the list and one from the
 * sync response. Half a sentence from each source is a sentence that is true
 * of nothing. The count climbing as rows arrive is the honest behaviour: it
 * describes the tree, and the tree is what the reader is looking at.
 *
 * ── THE TREE MUST NOT ASSERT THAT TWO FILES ARE TWO FILES ──────────────────
 *
 * The sync used to store every file as `{company}/{project}/{filename}` from a
 * recursive listing, so two folders' `plan.pdf` were two rows over one stored copy.
 * Each file now has its own; a row from before can still share, the server marks it
 * (`shares_stored_copy`), and `collidingNames` finds those so the screen says what
 * is true of them.
 */

export const UNFILED = '__unfiled__';

/**
 * The folder a file sits in, as a full path relative to the listing root.
 *
 * FULL PATH, not the immediate parent name. `Approved/Plans` and
 * `Superseded/Plans` are two different folders and collapsing both to "Plans"
 * merges them into one group that belongs to neither.
 */
export function folderPathOf(file) {
  const raw = String((file && file.path) || '');
  const parts = raw.split('/').filter(Boolean);
  parts.pop(); // drop the filename
  return parts.length ? parts.join('/') : UNFILED;
}

/** The last segment, for display when the full path is too long to show. */
export function folderLabel(folderPath) {
  if (folderPath === UNFILED) return 'Project root';
  const parts = String(folderPath).split('/').filter(Boolean);
  return parts.length ? parts[parts.length - 1] : 'Project root';
}

/**
 * Group a flat file list into [folderPath, files[]] pairs.
 *
 * Folders alphabetical, root-level files last; files alphabetical within a
 * folder. Deterministic order matters here — a tree that reshuffles between
 * renders is one the reader cannot learn.
 */
export function groupByFolder(files) {
  const list = Array.isArray(files) ? files : [];
  const byFolder = new Map();
  for (const f of list) {
    const key = folderPathOf(f);
    if (!byFolder.has(key)) byFolder.set(key, []);
    byFolder.get(key).push(f);
  }
  return [...byFolder.entries()]
    .sort(([a], [b]) => {
      if (a === UNFILED) return 1;
      if (b === UNFILED) return -1;
      return a.localeCompare(b);
    })
    .map(([folder, items]) => [
      folder,
      [...items].sort((x, y) =>
        String((x && x.name) || '').localeCompare(String((y && y.name) || ''))),
    ]);
}

/**
 * Both numbers, from one list.
 *
 * `folders` counts the GROUPS THIS TREE RENDERS, root-level files included as
 * one. It is a description of what is on screen, which is the only count that
 * can be checked by looking.
 */
export function treeCounts(files) {
  const groups = groupByFolder(files);
  return {
    files: groups.reduce((n, [, items]) => n + items.length, 0),
    folders: groups.length,
  };
}

/**
 * Names of the rows the server says were saved as one copy with another
 * (`shares_stored_copy`). Only rows from before each file had its own stored
 * copy can; a shared name alone no longer means anything.
 */
export function collidingNames(files) {
  const list = Array.isArray(files) ? files : [];
  const seen = new Set();
  for (const f of list) {
    const n = String((f && f.name) || '').toLowerCase();
    if (n && f.shares_stored_copy) seen.add(n);
  }
  return seen;
}

/** True when this row was saved as one copy with another. */
export function isColliding(file, colliding) {
  const n = String((file && file.name) || '').toLowerCase();
  return Boolean(n && file.shares_stored_copy && colliding && colliding.has(n));
}

/**
 * What to say about such a row: what he will see, and what to do.
 */
export const COLLISION_NOTE =
  'This file and another one were saved as one copy, so both open the same '
  + 'document and one of them is wrong. Delete both, then add them again '
  + '(or press Sync).';

/** The same file on two rows: one stored copy, the same contents. */
export const LISTED_TWICE_NOTE = 'This file is listed twice. Delete one.';

/** The row is kept; Sync cannot copy the file again. */
export const GONE_FROM_DROPBOX_NOTE = 'This file is no longer in Dropbox.';

/** "3:04 PM", or null when there is nothing to format. */
export function formatSyncedAt(value) {
  if (!value) return null;
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return null;
  return d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
}

/**
 * "412 files in 9 folders · last synced 3:04 PM".
 *
 * NEVER a bare count under an ambiguous label: the sentence names both
 * quantities and what the timestamp refers to. When the folder has never been
 * synced it says so rather than omitting the clause, because a missing clause
 * reads as "synced, time unknown".
 */
export function treeHeadline(files, lastSynced) {
  const { files: fileCount, folders } = treeCounts(files);
  const when = formatSyncedAt(lastSynced);
  const counts =
    `${fileCount} file${fileCount === 1 ? '' : 's'} in `
    + `${folders} folder${folders === 1 ? '' : 's'}`;
  return `${counts} · ${when ? `last synced ${when}` : 'never synced'}`;
}

/**
 * WHAT TO SAY ON A FILE WHOSE INDEXING GAVE UP, or null when there is nothing
 * to say.
 *
 * The plan-index queue marks a file `failed` after three attempts and writes
 * the reason onto the job row; `document-index-status` has always returned it
 * as `queue_status` plus `queue.error`. Nothing read it. A drawing set that
 * failed three times looked, in Plans & Files, exactly like one that worked —
 * and the first anyone heard of it was the bot answering "not on the indexed
 * drawings" about a sheet sitting on this screen.
 *
 * `cancelled` is included: the queue uses it when the file went away under a
 * running job, which is worth a line for the same reason.
 *
 * Everything else says nothing. Queued and running are work in progress, and a
 * badge on every file during a re-index is noise that trains people to ignore
 * the one that matters.
 */
/**
 * What a file LOST while indexing, for a file that otherwise looks fine.
 *
 * MEASURED ON 588 BOYLAND, 2026-09-17: 19 of 129 indexed pages carried a
 * failed section call — one in seven — ten of them a timeout on the title
 * block. Every one was written complete. The flags were on the rows from the
 * first index and nothing read them, so a set that lost seventeen title blocks
 * rendered here identically to one that indexed cleanly, and it stayed that
 * way for two weeks. A silent failure rate is one nobody budgets for.
 *
 * Deliberately NOT an error: the pages are indexed and the drawings open. It
 * says what is thin, so a re-index is a decision rather than a discovery.
 */
export function indexGapNote(row) {
  if (!row) return null;
  const lost = Number(row.pages_missing_sections) || 0;
  const unfinished = Number(row.pages_unfinished) || 0;
  if (!lost && !unfinished) return null;
  const parts = [];
  if (lost) parts.push(`${lost} page${lost === 1 ? '' : 's'} missing part of what was read`);
  if (unfinished) parts.push(`${unfinished} unfinished`);
  return `Indexed with gaps — ${parts.join(', ')}. Re-index to fill them.`;
}

export function indexFailureNote(row) {
  if (!row) return null;
  const state = row.queue_status;
  if (state !== 'failed' && state !== 'cancelled') return null;
  const why = (row.queue && row.queue.error) || '';
  const head = state === 'cancelled' ? 'Indexing cancelled' : 'Indexing failed';
  const done = Number(row.indexed_pages) || 0;
  const total = Number(row.total_pages) || 0;
  const pages = total && done < total ? ` after ${done} of ${total} pages` : '';
  return why ? `${head}${pages} — ${why}` : `${head}${pages}`;
}
