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
  const some = W.scanNotice({ pages: 205, unread: 39, ask_for_original: false, where: [{ file: 'P.pdf', pages: ['P-101', 'page 4'] }] });
  ok(some.words === 'The app could not read the text on 39 of 205 pages.', 'how many of how many');
  ok(some.ask === '', 'the architect is not asked when most pages are not pictures');
  ok(some.rows.length === 1 && some.rows[0].file === 'P.pdf' && some.rows[0].words === 'P-101, page 4', 'which pages');
  const all = W.scanNotice({ pages: 1, unread: 1, ask_for_original: true, where: [] });
  ok(all.words === 'The app could not read the text on 1 of 1 page.', 'one page');
  ok(all.ask === 'Ask your architect for the original PDF.' && all.rows.length === 0, 'asked when most are pictures');
  ok(W.scanNotice({ pages: 12, unread: 0 }) === null && W.scanNotice(null) === null && W.scanNotice({ scans: true }) === null, 'else silent');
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
