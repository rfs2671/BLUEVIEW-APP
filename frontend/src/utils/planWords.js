/**
 * The words of the plan tools, in one place: the beta line, and how a number says where it came from.
 * backend/lib/plan_words.py holds the same words (a test keeps the two equal). Pure.
 */

// On every screen and export of the plan tools while they are in beta. EMPTY IT TO REMOVE IT (and in plan_words.py).
export const BETA_LINE = "Beta. Check these numbers against the drawings before you order or build.";

export const LABELS = {
  "read": "Read from the drawings",
  "checkedBy": "Checked by {name}",
  "partlyChecked": "Read from the drawings, partly checked by {name}",
  "notFinished": "Not finished",
  "howWeKnow": "How we know",
  "takeoffTitle": "Takeoff: what the drawings show",
  "noProblems": "No problems found in what the app could check",
  "nothingCompared": "Nothing was compared",
  "comparedLine": "Compared: the pipes on the plumbing plans with the steel walls and braces on the structural plans.",
  "comparedUnknown": "An empty list does not mean the drawings are clear. Read what was not checked.",
  "notCheckedHead": "What was not checked",
};

export function nameList(who) {
  const w = (who || []).filter(Boolean);
  if (w.length < 2) return w[0] || '';
  return `${w.slice(0, -1).join(', ')} and ${w[w.length - 1]}`;
}

export const checkedBy = (who) => LABELS.checkedBy.replace('{name}', nameList(who));

// "<Project> - Takeoff - 2026-12-23.xlsx" for every download, on phone and web (plan_words.download_name).
const KINDS = {
  'takeoff.xlsx': ['Takeoff', 'xlsx'],
  'takeoff.pdf': ['Takeoff', 'pdf'],
  'plan-clash.xlsx': ['Problems to check', 'xlsx'],
  '3d': ['3D model', 'glb'],
};

export function downloadName(project, name, at = new Date()) {
  const [what, ext] = KINDS[name] || ['Plans', String(name).split('.').pop()];
  const clean = String(project || '').replace(/[\u0000-\u001f\u007f\\/:*?"<>|]+/g, ' ').replace(/\s+/g, ' ')
    .replace(/^[ .]+|[ .]+$/g, '').slice(0, 60).replace(/[ .]+$/, '') || 'Project';
  return `${clean} - ${what} - ${at.toISOString().slice(0, 10)}.${ext}`;
}


/** What to say about pages with no text of their own: { lines: [{ words, more: { show, hide, rows } | null }] }, or
 * null. A file with no readable page is named (nobody guesses from its name what it is); single pages of a read file are
 * listed by number; pages read from their picture are their own line. */
export function scanNotice(r) {
  const names = (r && r.unread_files) || [];
  const ocr = Number(r && r.ocr) || 0;
  const lines = [];
  if (names.length) {
    const many = names.length > 3;
    const said = many ? `${names.slice(0, 3).join(', ')} and ${names.length - 3} more` : nameList(names);
    lines.push({
      words: `The app could not read ${names.length} file${names.length === 1 ? '' : 's'}: ${said}. `
        + `If ${names.length === 1 ? 'it' : 'one of them'} is a drawing, upload the original PDF.`,
      more: many ? { show: 'Show which files', hide: 'Hide the files', rows: names } : null,
    });
  }
  ((r && r.partial) || []).forEach(({ file, pages }) => {
    const one = pages.length === 1;
    lines.push({
      words: `${pages.length} page${one ? '' : 's'} of ${file} could not be fully read (page${one ? '' : 's'} ${pages.join(', ')}). `
        + `Check anything the app shows from ${one ? 'it' : 'them'} against the drawing.`,
      more: null,
    });
  });
  if (ocr) {
    const rows = (r.where_ocr || []).map((w) => `${w.file}: ${(w.pages || []).join(', ')}`);
    lines.push({
      words: ocr === 1
        ? '1 page has no text of its own. The app read it from the picture, so check those numbers against the drawing.'
        : `${ocr} pages have no text of their own. The app read them from the picture, so check those numbers against the drawing.`,
      more: rows.length ? { show: 'Show which pages', hide: 'Hide the pages', rows } : null,
    });
  }
  return lines.length ? { lines } : null;
}
