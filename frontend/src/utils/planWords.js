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

export function downloadName(project, name, at = new Date(), only = '') {
  const bare = String(name).split('?')[0];
  const [kind, ext] = KINDS[bare] || ['Plans', bare.split('.').pop()];
  const what = only ? `${kind}, ${only}` : kind;          // a list cut to one trade or floor says so in its name
  const clean = String(project || '').replace(/[\u0000-\u001f\u007f\\/:*?"<>|]+/g, ' ').replace(/\s+/g, ' ')
    .replace(/^[ .]+|[ .]+$/g, '').slice(0, 60).replace(/[ .]+$/, '') || 'Project';
  return `${clean} - ${what} - ${at.toISOString().slice(0, 10)}.${ext}`;
}


// why a file is not in the numbers: [said of one file, said of several]
const LEFT_WHY = {
  open: ['It would not open.', 'They would not open.'],
  copy: ['It did not finish copying.', 'They did not finish copying.'],
  copy_of_others: ['Its sheets look like they are already in other files.', 'Their sheets look like they are already in other files.'],
};

/** What to say about pages with no text of their own: { lines: [{ first, rest, rows }], show, hide }, or null.
 * `first` is read in bold, `rest` is what to do; `rows` are behind the one button (show / hide, "" when there are none).
 * One or two names or page numbers are said in the sentence, more are behind the button. A file whose reading stopped or
 * was skipped is named too, with why: nothing left out of the numbers is left unsaid. `listed`: the names the page
 * already says that of. */
export function scanNotice(r, listed = []) {
  const names = ((r && r.unread_files) || []).filter((n) => !listed.includes(n));
  const ocr = Number(r && r.ocr) || 0;
  const lines = [];
  const opens = [];
  if (names.length) {
    const few = names.length < 3;
    const count = `The app could not read ${names.length} file${names.length === 1 ? '' : 's'}`;
    lines.push({
      first: few ? `${count}: ${nameList(names)}.` : `${count}.`,
      rest: `If ${names.length === 1 ? 'it' : 'one of them'} is a drawing, upload the original PDF.`,
      rows: few ? [] : names,
    });
    if (!few) opens.push('files');
  }
  let pageRows = false;
  [['The app stopped reading', r && r.stopped], ['The app did not read', r && r.left_out]].forEach(([lead, list]) => {
    const byWhy = new Map();
    (list || []).filter((x) => !listed.includes(x.file)).forEach(({ file, why }) => byWhy.set(why || '', [...(byWhy.get(why || '') || []), file]));
    byWhy.forEach((files, why) => {
      const one = files.length === 1;
      const few = files.length < 3;
      lines.push({
        first: few ? `${lead} ${nameList(files)}.` : `${lead} ${files.length} files.`,
        rest: [(LEFT_WHY[why] || [])[one ? 0 : 1], one ? 'It is not in these numbers.' : 'They are not in these numbers.'].filter(Boolean).join(' '),
        rows: few ? [] : files,
      });
      if (!few && !opens.includes('files')) opens.push('files');
    });
  });
  ((r && r.partial) || []).forEach(({ file, pages }) => {
    const one = pages.length === 1;
    const few = pages.length < 3;
    const said = `${pages.length} page${one ? '' : 's'} of ${file} could not be fully read`;
    lines.push({
      first: few ? `${said} (page${one ? '' : 's'} ${pages.join(', ')}).` : `${said}.`,
      rest: `Check ${one ? 'it' : 'those'} against the drawing.`,
      rows: few ? [] : [`Pages ${pages.join(', ')}`],
    });
    pageRows = pageRows || !few;
  });
  if (ocr) {
    const rows = (r.where_ocr || []).map((w) => `${w.file}: ${(w.pages || []).join(', ')}`);
    lines.push({
      first: ocr === 1 ? '1 page was read from the picture.' : `${ocr} pages were read from the picture.`,
      rest: `Check ${ocr === 1 ? 'its' : 'those'} numbers against the drawing.`,
      rows,
    });
    pageRows = pageRows || rows.length > 0;
  }
  if (!lines.length) return null;
  if (pageRows) opens.push('pages');
  const what = opens.join(' and ');
  return { lines, show: what ? `Show which ${what}` : '', hide: what ? `Hide the ${what}` : '' };
}
