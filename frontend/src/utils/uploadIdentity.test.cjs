// Run: node src/utils/uploadIdentity.test.cjs
// One upload keeps one id until the server has it; the wait grows with the file.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}

const M = loadEsm('src/utils/uploadIdentity.js');
const file = { name: 'AR.pdf', size: 40 * 1024 * 1024, lastModified: 5 };
const first = M.uploadIdFor('p1', file);
ok(/^[A-Za-z0-9_-]{4,80}$/.test(first), 'the id is one the server accepts');
ok(M.uploadIdFor('p1', { ...file }) === first, 'the same file picked again after a failure keeps its id');
ok(M.uploadIdFor('p2', file) !== first && M.uploadIdFor('p1', { ...file, size: 1 }) !== first, 'another job or another file gets its own');
M.uploadDone('p1', file);
ok(M.uploadIdFor('p1', file) !== first, 'after the server has it, a new upload is a new one');

ok(M.uploadTimeoutMs(1000) === 120000, 'a small file waits at least the old 120 s');
ok(M.uploadTimeoutMs(100 * 1024 * 1024) === 1660000, '100 MB waits about 28 minutes');
ok(M.uploadTimeoutMs(10 * 1024 ** 3) === 1800000, 'never over 30 minutes');
ok(M.uploadTimeoutMs(undefined) === 900000, 'an unknown size waits 15 minutes');

const api = read('src/utils/api.js');
const up = api.slice(api.indexOf('uploadFile: async (projectId, formData, file)'), api.indexOf('deleteFile: async (projectId, fileId)'));
ok(/formData\.append\('upload_id', uploadIdFor\(projectId, file\)\)/.test(up), 'the request carries the id');
ok(/timeout: uploadTimeoutMs\(file && file\.size\)/.test(up) && !/timeout: 120000/.test(up), 'the wait is set by the size');
ok(up.indexOf('uploadDone(projectId, file)') > up.indexOf('await apiClient.post'), 'the id is dropped only after the server answered');
for (const screen of ['app/documents.jsx', 'app/projects/[id]/files.jsx']) {
  ok(/dropboxAPI\.uploadFile\(\w+, [\s\S]{0,40}?, file\)/.test(read(screen)), `${screen} passes the file`);
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
