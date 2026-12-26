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
  const line = (r) => W.scanNotice(r).lines[0];
  const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  ok(eq(line({ unread_files: ['A.pdf'] }), { first: 'The app could not read 1 file: A.pdf.', rest: 'If it is a drawing, upload the original PDF.', rows: [] }), 'one file is named');
  ok(eq(line({ unread_files: ['a.pdf', 'b.pdf'] }), { first: 'The app could not read 2 files: a.pdf and b.pdf.', rest: 'If one of them is a drawing, upload the original PDF.', rows: [] }), 'two are named');
  ok(eq(line({ unread_files: ['a.pdf', 'b.pdf', 'c.pdf'] }), { first: 'The app could not read 3 files.', rest: 'If one of them is a drawing, upload the original PDF.', rows: ['a.pdf', 'b.pdf', 'c.pdf'] }),
    'three or more: the count, and the names once, under the button');
  const x = 'cross.pdf';
  ok(eq(line({ partial: [{ file: x, pages: [4] }] }), { first: '1 page of cross.pdf could not be fully read (page 4).', rest: 'Check it against the drawing.', rows: [] }), 'one page is named');
  ok(eq(line({ partial: [{ file: x, pages: [4, 5] }] }), { first: '2 pages of cross.pdf could not be fully read (pages 4, 5).', rest: 'Check those against the drawing.', rows: [] }), 'two are named');
  ok(eq(line({ partial: [{ file: x, pages: [4, 5, 6] }] }), { first: '3 pages of cross.pdf could not be fully read.', rest: 'Check those against the drawing.', rows: ['Pages 4, 5, 6'] }),
    'more than two: numbers under the button');
  ok(eq(line({ ocr: 3, where_ocr: [{ file: 'S.pdf', pages: ['page 2'] }] }), { first: '3 pages were read from the picture.', rest: 'Check those numbers against the drawing.', rows: ['S.pdf: page 2'] }),
    'read from the picture is not called unread');
  ok(eq(line({ ocr: 1 }), { first: '1 page was read from the picture.', rest: 'Check its numbers against the drawing.', rows: [] }), 'one page');
  ok(eq(line({ stopped: [{ file: 'a.pdf', why: '' }] }), { first: 'The app stopped reading a.pdf.', rest: 'It is not in these numbers.', rows: [] }), 'a reading that stopped');
  ok(line({ stopped: [{ file: 'a.pdf', why: 'open' }] }).rest === 'It would not open. It is not in these numbers.'
    && line({ stopped: [{ file: 'a.pdf', why: 'copy' }] }).rest === 'It did not finish copying. It is not in these numbers.', 'with the true reason');
  ok(eq(line({ stopped: ['a', 'b', 'c'].map((file) => ({ file, why: '' })) }), { first: 'The app stopped reading 3 files.', rest: 'They are not in these numbers.', rows: ['a', 'b', 'c'] }), 'three or more behind the button');
  ok(eq(line({ left_out: [{ file: 'a.pdf', why: 'copy_of_others' }] }), { first: 'The app did not read a.pdf.', rest: 'Its sheets look like they are already in other files. It is not in these numbers.', rows: [] }), 'left out as a likely copy');
  ok(W.scanNotice({ left_out: [{ file: 'a', why: '' }, { file: 'b', why: 'copy_of_others' }] }).lines.length === 2, 'one point for each reason');
  const all = { unread_files: ['a', 'b', 'c'], partial: [{ file: x, pages: [4, 5, 6] }], ocr: 1 };
  ok(W.scanNotice(all).lines.length === 3, 'each kind its own point');
  ok(W.scanNotice(all).show === 'Show which files and pages' && W.scanNotice(all).hide === 'Hide the files and pages', 'one button for all the lists');
  ok(W.scanNotice({ unread_files: ['a', 'b', 'c'] }).show === 'Show which files' && W.scanNotice({ partial: [{ file: x, pages: [4, 5, 6] }] }).show === 'Show which pages', 'named for what it opens');
  ok(W.scanNotice({ unread_files: ['a'] }).show === '', 'no button when there is nothing behind it');
  const r = { unread_files: ['a.pdf'], stopped: [{ file: 'b.pdf', why: 'open' }], left_out: [{ file: 'c.pdf', why: 'not_pdf' }] };
  ok(W.scanNotice(r).lines.length === 3 && W.scanNotice(r, ['b.pdf', 'c.pdf']).lines.length === 1 && W.scanNotice(r, ['a.pdf', 'b.pdf', 'c.pdf']) === null,
    'a file the list on the same page already speaks of is not named twice');
  const D = loadEsm('src/utils/drawingFiles.js');
  ok(eq(D.namesSaid({ files: [{ file_id: '1', name: 'a', state: 'read' }, { file_id: '2', name: 'b', state: 'failed' }, { file_id: '3', name: 'c', state: 'not_used' }] }), ['b', 'c']), 'those are the ones that say they are not in the numbers');
  ok(W.scanNotice({ unread_files: [], partial: [], ocr: 0 }) === null && W.scanNotice(null) === null, 'else silent');
});
section('shown', () => {
  const box = read('src/components/ScanNotice.jsx');
  ok(/scanCheck\(projectId\)/.test(box) && /scanNotice\(/.test(box), 'asks the server');
  ok(/notice\.show/.test(box) && /onPress/.test(box) && (box.match(/<PlanButton/g) || []).length === 1, 'the lists are behind one tap');
  ok(/fontWeight: '700'[\s\S]*line\.first|styles\.first[^\n]*>\{line\.first\}/.test(box) && !/text: \{[^}]*fontWeight/.test(box), 'only the first sentence of a point is bold');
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
