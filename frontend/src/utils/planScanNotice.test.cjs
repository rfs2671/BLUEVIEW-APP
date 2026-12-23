// Run: node src/utils/planScanNotice.test.cjs
// Pages the app could not read are said, truthfully, on Plans & Files and on Takeoff & Model.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const read = (p) => fs.readFileSync(path.join(__dirname, '..', '..', p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}
function section(label, fn) { try { fn(); } catch (e) { ok(false, `${label}: ${e.message}`); } }

section('the words', () => {
  const W = loadEsm('src/utils/planWords.js');
  const words = (r) => W.scanNotice(r).lines.map((l) => l.words);
  const one = W.scanNotice({ unread_files: ['Agreement.pdf'] });
  ok(one.lines[0].words === 'The app could not read 1 file: Agreement.pdf. If it is a drawing, upload the original PDF.'
    && one.lines[0].more === null, 'one file, by name, nothing behind a tap');
  ok(words({ unread_files: ['a.pdf', 'b.pdf', 'c.pdf'] })[0]
    === 'The app could not read 3 files: a.pdf, b.pdf and c.pdf. If one of them is a drawing, upload the original PDF.', 'three files, all named');
  const five = W.scanNotice({ unread_files: ['a.pdf', 'b.pdf', 'c.pdf', 'd.pdf', 'e.pdf'] }).lines[0];
  ok(five.words === 'The app could not read 5 files: a.pdf, b.pdf, c.pdf and 2 more. If one of them is a drawing, upload the original PDF.',
    'three named and the rest counted');
  ok(five.more.show === 'Show which files' && five.more.rows.join('|') === 'a.pdf|b.pdf|c.pdf|d.pdf|e.pdf', 'the full list behind a tap');
  ok(words({ partial: [{ file: 'cross connection - 6.13.25.pdf', pages: [4, 5, 6] }] })[0]
    === '3 pages of cross connection - 6.13.25.pdf could not be fully read (pages 4, 5, 6). Check anything the app shows from them against the drawing.',
    'single pages of a read file, by number');
  ok(words({ partial: [{ file: 'P.pdf', pages: [2] }] })[0]
    === '1 page of P.pdf could not be fully read (page 2). Check anything the app shows from it against the drawing.', 'one page');
  const ocr = W.scanNotice({ ocr: 3, where_ocr: [{ file: 'S.pdf', pages: ['page 2'] }] }).lines[0];
  ok(ocr.words === '3 pages have no text of their own. The app read them from the picture, so check those numbers against the drawing.',
    'read from the picture is not called unread');
  ok(ocr.more.show === 'Show which pages' && ocr.more.rows[0] === 'S.pdf: page 2', 'which pages were read from the picture');
  ok(W.scanNotice({ ocr: 1 }).lines[0].words === '1 page has no text of its own. The app read it from the picture, so check those numbers against the drawing.'
    && W.scanNotice({ ocr: 1 }).lines[0].more === null, 'one page, no list to show');
  ok(words({ unread_files: ['a.pdf'], partial: [{ file: 'P.pdf', pages: [2] }], ocr: 1 }).length === 3, 'each kind its own line');
  ok(W.scanNotice({ unread_files: [], partial: [], ocr: 0 }) === null && W.scanNotice(null) === null, 'else silent');
  ok(!('SCANS_LINE' in W) && !('ASK_ORIGINAL_LINE' in W), 'the old sentences are gone');
});
section('shown', () => {
  const box = read('src/components/ScanNotice.jsx');
  ok(/scanCheck\(projectId\)/.test(box) && /scanNotice\(/.test(box), 'asks the server');
  ok(/line\.more\.show/.test(box) && /onPress/.test(box), 'the lists are behind a tap');
  ok(/<ScanNotice projectId=\{projectId\}/.test(read('app/projects/[id]/files.jsx')), 'on Plans & Files, where drawings are uploaded');
  ok(/<ScanNotice projectId=\{projectId\}/.test(read('app/projects/[id]/plan-tools.jsx')), 'and on Takeoff & Model');
  ok(/plan-scan-check/.test(read('src/utils/api.js')), 'the call');
  ok([...box.matchAll(/fontSize: (\d+)/g)].every((m) => Number(m[1]) >= 16), 'nothing under 16px: a plan screen is read on a phone');
  const after = (file, first) => { const t = read(file); return t.indexOf('<ScanNotice') > t.indexOf(first) && t.indexOf(first) > 0; };
  ok(after('app/projects/[id]/files.jsx', 'accessibilityLabel="Upload PDF"'), 'below the upload button: a long notice never pushes it off the screen');
  ok(after('app/projects/[id]/plan-tools.jsx', '<PlanQuestionsBanner'), 'below the first button on Takeoff & Model');
});

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
