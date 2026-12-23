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
  const some = W.scanNotice({ pages: 205, unread: 39, ocr: 0, ask_for_original: false, where: [{ file: 'P.pdf', pages: ['P-101', 'page 4'] }] });
  ok(some.lines.length === 1 && some.lines[0].words === 'The app could not fully read 39 of 205 pages. Check anything it shows from them against the drawing.',
    'how many of how many, without denying what was read from the picture');
  ok(some.lines[0].rows[0].file === 'P.pdf' && some.lines[0].rows[0].words === 'P-101, page 4', 'which pages');
  ok(some.ask === '', 'the architect is not asked when most pages are not pictures');
  const one = W.scanNotice({ pages: 1, unread: 1, ask_for_original: true, where: [] });
  ok(one.lines[0].words.startsWith('The app could not fully read 1 of 1 page.'), 'one page');
  ok(one.ask === 'Ask your architect for the original PDF.' && one.lines[0].rows.length === 0, 'asked when most are pictures');
  const ocr = W.scanNotice({ pages: 9, unread: 0, ocr: 3, where_ocr: [{ file: 'S.pdf', pages: ['page 2'] }] });
  ok(ocr.lines.length === 1 && ocr.lines[0].words === '3 pages have no text of their own. The app read them from the picture, so check those numbers against the drawing.',
    'read from the picture is not called unread');
  ok(ocr.lines[0].rows[0].words === 'page 2', 'which pages were read from the picture');
  const ocr1 = W.scanNotice({ pages: 9, unread: 2, ocr: 1 });
  ok(ocr1.lines.length === 2 && ocr1.lines[1].words === '1 page has no text of its own. The app read it from the picture, so check those numbers against the drawing.',
    'both lines, and one page');
  ok(W.scanNotice({ pages: 12, unread: 0, ocr: 0 }) === null && W.scanNotice(null) === null && W.scanNotice({ scans: true }) === null, 'else silent');
  ok(!('SCANS_LINE' in W), 'the old sentence is gone');
});
section('shown', () => {
  const box = read('src/components/ScanNotice.jsx');
  ok(/scanCheck\(projectId\)/.test(box) && /scanNotice\(/.test(box), 'asks the server');
  ok(/Show which pages/.test(box) && /onPress/.test(box), 'the pages are behind a tap');
  ok(/<ScanNotice projectId=\{projectId\}/.test(read('app/projects/[id]/files.jsx')), 'on Plans & Files, where drawings are uploaded');
  ok(/<ScanNotice projectId=\{projectId\}/.test(read('app/projects/[id]/plan-tools.jsx')), 'and on Takeoff & Model');
  ok(/plan-scan-check/.test(read('src/utils/api.js')), 'the call');
});

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
