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
const bare = { name: 'AR.pdf', size: 40 * 1024 * 1024 };
ok(M.uploadIdFor('p1', bare) !== M.uploadIdFor('p1', { ...bare }), 'with no modified time a file is not matched: a corrected one must be saved');
M.uploadDone('p1', file);
ok(M.uploadIdFor('p1', file) !== first, 'after the server has it, a new upload is a new one');

// Railway drops a request whose body is still uploading after 5 minutes (docs:
// networking/public-networking/specs-and-limits). We stop first, and say why.
const RAILWAY_BODY_MS = 5 * 60000;
ok(M.uploadTimeoutMs(10 * 1024 * 1024) === 220000, '10 MB waits for a slow connection');
ok(M.uploadTimeoutMs(100 * 1024 * 1024) === 290000 && M.uploadTimeoutMs(10 * 1024 ** 3) === 290000, 'never over 4 min 50 s');
ok(M.uploadTimeoutMs(undefined) === 290000, 'an unknown size waits as long as the server allows');
ok([1, 1e6, 1e9, undefined].every((n) => M.uploadTimeoutMs(n) < RAILWAY_BODY_MS), 'always below the host limit');
const timedOut = M.uploadTimeoutError({ code: 'ECONNABORTED', message: 'timeout of 290000ms exceeded' });
ok(/took too long/.test(timedOut.response.data.detail) && /will not save it twice/.test(timedOut.response.data.detail), 'a stopped upload says so');
const other = { response: { data: { detail: 'No' } } };
ok(M.uploadTimeoutError(other) === other && other.response.data.detail === 'No', 'the server answer is left alone');

const api = read('src/utils/api.js');
const up = api.slice(api.indexOf('uploadFile: async (projectId, formData, file, onSent)'), api.indexOf('deleteFile: async (projectId, fileId)'));
ok(/formData\.append\('upload_id', uploadIdFor\(projectId, file\)\)/.test(up), 'the request carries the id');
ok(/timeout: uploadTimeoutMs\(file && file\.size\)/.test(up) && !/timeout: 120000/.test(up), 'the wait is set by the size');
ok(up.indexOf('uploadDone(projectId, file)') > up.indexOf('await apiClient.post'), 'the id is dropped only after the server answered');
ok(/throw uploadTimeoutError\(e\)/.test(up), 'the screens are given the words');
for (const screen of ['app/documents.jsx', 'app/projects/[id]/files.jsx']) {
  ok(/dropboxAPI\.uploadFile\(\w+, [\s\S]{0,40}?, file[,)]/.test(read(screen)), `${screen} passes the file`);
}

// The shipped uploadFile on a phone: the line drops while a file is sent, and it is there in the end, as ONE upload.
// Control before 2026-12-27: the first dropped line was the end of it.
async function onAPhone(os, dropsOf) {
  const posts = [];
  const answer = async (url, body, config) => {
    posts.push({ id: body.getParts().find((p) => p.fieldName === 'upload_id').string, request: config.requestId, system: !!config.adapter });
    if (posts.length <= dropsOf) throw Object.assign(new Error('Network Error'), { code: 'ERR_NETWORK' });
    return { data: { id: 'f1' } };
  };
  const nothing = { use: () => {} };
  const api = loadEsm('src/utils/api.js', {
    stubs: {
      axios: { create: () => ({ defaults: { adapter: () => {} }, interceptors: { request: nothing, response: nothing }, post: answer }) },
      '@react-native-async-storage/async-storage': { getItem: async () => null, setItem: async () => {}, removeItem: async () => {} },
      'expo-constants': { expoConfig: { version: '1' }, manifest: null },
      'react-native': { Platform: { OS: os }, AppState: { currentState: 'active', addEventListener: () => ({ remove: () => {} }) } },
      'expo-modules-core': { requireOptionalNativeModule: () => null },
      'expo-file-system/legacy': { documentDirectory: null, cacheDirectory: 'file:///c/', getInfoAsync: async () => ({ exists: true }) },
    },
    globals: { console: { log() {}, warn() {}, error() {} }, setTimeout: (fn) => setTimeout(fn, 0) },
  });
  const parts = [];
  const form = { append: (fieldName, string) => parts.push({ fieldName, string }), getParts: () => parts };
  let got = null;
  try { got = await api.dropboxAPI.uploadFile('p', form, { name: 'A.pdf', size: 9, lastModified: 1, uri: 'file:///a' }); } catch (e) { got = e; }
  return { posts, got };
}

(async () => {
  for (const os of ['android', 'ios']) {
    const { posts, got } = await onAPhone(os, 2);
    ok(got.id === 'f1' && posts.length === 3, `${os}: two dropped lines, and the file is there`);
    ok(posts.length === 3 && new Set(posts.map((p) => p.id)).size === 1 && new Set(posts.map((p) => p.request)).size === 1, `${os}: every try is the same upload and the same request`);
    ok(posts.every((p) => p.system === (os === 'ios')), `${os}: ${os === 'ios' ? 'sent by the system' : 'sent by the app'}`);
  }
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
