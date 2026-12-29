// Run: node src/utils/planDownloadNames.test.cjs
// A downloaded file is named for the project, what it is and the day: "<Project> - Takeoff - 2026-12-23.xlsx".
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const read = (p) => fs.readFileSync(path.join(__dirname, '..', '..', p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}
function section(label, fn) { try { fn(); } catch (e) { ok(false, `${label}: ${e.message}`); } }

section('the names', () => {
  const { downloadName } = loadEsm('src/utils/planWords.js');
  const at = new Date('2026-12-23T15:00:00Z');
  ok(downloadName('588 Boyland', 'takeoff.xlsx', at) === '588 Boyland - Takeoff - 2026-12-23.xlsx', 'the Excel takeoff');
  ok(downloadName('588 Boyland', 'takeoff.pdf', at) === '588 Boyland - Takeoff - 2026-12-23.pdf', 'the PDF');
  ok(downloadName('588 Boyland', 'plan-clash.xlsx', at) === '588 Boyland - Problems to check - 2026-12-23.xlsx', 'the problem list');
  ok(downloadName('588 Boyland', '3d', at) === '588 Boyland - 3D model - 2026-12-23.glb', 'the 3D file');
  ok(downloadName(' A/B: "C"? <D>|*\\ ', 'takeoff.xlsx', at) === 'A B C D - Takeoff - 2026-12-23.xlsx', 'only safe characters');
  ok(downloadName('', 'takeoff.xlsx', at) === 'Project - Takeoff - 2026-12-23.xlsx' && downloadName('..', 'takeoff.xlsx', at).startsWith('Project - '), 'no name');
  ok(downloadName('x'.repeat(300), 'takeoff.xlsx', at).length <= 100, 'never too long for a phone');
  ok(downloadName('588 Boyland', 'takeoff.xlsx?jobs=sheetrock&floors=3', at, 'Sheetrock, Floor 3') === '588 Boyland - Takeoff, Sheetrock, Floor 3 - 2026-12-23.xlsx', 'a list of one trade and floor says so in its name');
});
section('used on phone and web', () => {
  const tools = read('app/projects/[id]/plan-tools.jsx');
  // the sleeve drawing's files carry DRAFT in their name (sleeveDrawing.fileNameOf); every other file has the one rule's name
  ok(/a\.download = own \|\| downloadName\(projectName, name, undefined, only\)/.test(tools) && /cacheDirectory\}\$\{encodeURIComponent\(own \|\| downloadName\(projectName, name, undefined, only\)\)/.test(tools)
    && /const own = name\.startsWith\('sleeve-drawings\/'\) \? fileNameOf\(/.test(tools), 'web and phone use the same name');
  ok(!/levelog_\$\{/.test(tools) && /downloadName\(projectName, '3d'/.test(tools), 'the 3D file too');
  ok(!/Levelog_\$\{stem\}/.test(read('src/utils/api.js')), 'no internal file name is made');
});

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
