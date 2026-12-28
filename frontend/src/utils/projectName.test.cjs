// Run: node src/utils/projectName.test.cjs
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const { newProjectName: n } = loadEsm('src/utils/projectName.js');
let pass = 0, fail = 0;
const ok = (c, l) => { if (c) { pass++; console.log(`  PASS  ${l}`); } else { fail++; console.log(`  FAIL  ${l}`); } };
ok(n('  12   Oak  Street ', 'x') === '12 Oak Street', 'spaces are tidied');
ok(n('', 'x') === '' && n('   ', 'x') === '' && n(undefined, 'x') === '', 'an empty name is never saved');
ok(n('Oak', 'Oak') === '' && n(' Oak ', 'Oak') === '', 'the same name is nothing to save');
const src = fs.readFileSync(path.join(__dirname, '..', 'components', 'RenameProject.jsx'), 'utf8');
ok(/projectsAPI\.update\(id, \{ name: next \}\)/.test(src) && !/levelPatch|building_stories|project_class/.test(src), 'only the name is sent: no level, so the job class is not worked out again');
const page = fs.readFileSync(path.join(__dirname, '..', '..', 'app', 'project', '[id].jsx'), 'utf8');
ok((page.match(/\{isAdmin \? <RenameProject project=\{project\} onRenamed=\{setProject\} \/> : null\}/g) || []).length === 2, 'on the project page, on a phone and on a laptop, for a company admin (who the server lets)');
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
