// Run: node src/utils/planScanNotice.test.cjs
// Scanned drawings are said to be scans, on Plans & Files and on Takeoff & Model.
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
  ok(W.SCANS_LINE === 'These drawings are scans. The app can read very little from scans. Ask your architect for the original PDF.', 'the sentence');
});
section('shown', () => {
  const box = read('src/components/ScanNotice.jsx');
  ok(/scanCheck\(projectId\)/.test(box) && /SCANS_LINE/.test(box) && /scans \?|!scans/.test(box), 'asks the server and says it only for scans');
  ok(/<ScanNotice projectId=\{projectId\}/.test(read('app/projects/[id]/files.jsx')), 'on Plans & Files, where drawings are uploaded');
  ok(/<ScanNotice projectId=\{projectId\}/.test(read('app/projects/[id]/plan-tools.jsx')), 'and on Takeoff & Model');
  ok(/plan-scan-check/.test(read('src/utils/api.js')), 'the call');
});

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
