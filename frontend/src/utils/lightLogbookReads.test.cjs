/**
 * Which screens ask for a light answer, and that a light answer says the same.
 *
 * A log holds its pictures inline, so one list of a job's orientations was 8 MB
 * and the CP's home was 6 MB, for screens that draw neither. The server sends a
 * light form when asked (`view=index`, `view=text`, `signatures=0`); an app
 * that does not ask gets what it always got.
 *
 * WHO MUST NOT ASK. An editor loads the record it will save, and the pre-shift
 * sheet puts each man's signature on its form. Those stay whole.
 *
 * Run:  node src/utils/lightLogbookReads.test.cjs
 */
const fs = require('fs');
const path = require('path');
const babel = require('@babel/core');

const FRONTEND = path.join(__dirname, '..', '..');
const read = (...p) => fs.readFileSync(path.join(FRONTEND, ...p), 'utf8');
const code = (src) => src.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
const load = (...p) => {
  const file = path.join(FRONTEND, ...p);
  const out = babel.transformSync(fs.readFileSync(file, 'utf8'), {
    filename: file, configFile: false, babelrc: false,
    plugins: [require.resolve('@babel/plugin-transform-modules-commonjs')],
  });
  const mod = { exports: {} };
  // eslint-disable-next-line no-new-func
  new Function('exports', 'module', 'require', out.code)(mod.exports, mod, require);
  return mod.exports;
};

let passed = 0;
let failed = 0;
const ok = (c, name) => {
  if (c) { passed += 1; } else { failed += 1; console.log(`  FAIL ${name}`); }
};

// ── the requests, by running the client's own methods ───────────────────────
const api = read('src', 'utils', 'api.js');
const start = api.indexOf('export const logbooksAPI = {');
const block = api.slice(start, api.indexOf('\n};', start) + 3).replace('export const', 'const');
const asked = [];
const apiClient = { get: async (url, opts) => { asked.push([url, (opts && opts.params) || {}]); return { data: { items: [] } }; } };
// eslint-disable-next-line no-new-func
const logbooksAPI = new Function('apiClient', `${block}; return logbooksAPI;`)(apiClient);

(async () => {
  const request = async (fn) => { asked.length = 0; await fn(); return asked[0]; };
  const same = (got, want, name) => ok(JSON.stringify(got) === JSON.stringify(want), `${name}: ${JSON.stringify(got)}`);

  ok(typeof logbooksAPI.getDayStatus === 'function', 'the home has its own read');
  if (logbooksAPI.getDayStatus) {
    same(await request(() => logbooksAPI.getDayStatus('p', '2026-01-02')),
      ['/api/logbooks/project/p', { date: '2026-01-02', view: 'index', limit: 500 }], 'home');
  }
  same(await request(() => logbooksAPI.getAllByProject('p', 'subcontractor_orientation')),
    ['/api/logbooks/project/p', { log_type: 'subcontractor_orientation', limit: 500, view: 'text' }], 'orientation list');
  same(await request(() => logbooksAPI.getById('x', { light: true })), ['/api/logbooks/x', { view: 'text' }], 'filed record view');
  same(await request(() => logbooksAPI.getCheckinsForDate('p', 'd', { marks: false })),
    ['/api/logbooks/project/p/checkins-today', { date: 'd', signatures: 0 }], 'roster without marks');
  same(await request(() => logbooksAPI.getCheckinsRoster('p', 'd')),
    ['/api/logbooks/project/p/checkins-today', { envelope: 1, signatures: 0, date: 'd' }], 'daily log roster');
  // The whole forms, as an editor and the pre-shift sheet ask for them.
  same(await request(() => logbooksAPI.getById('x')), ['/api/logbooks/x', {}], 'whole record');
  same(await request(() => logbooksAPI.getCheckinsForDate('p', 'd')),
    ['/api/logbooks/project/p/checkins-today', { date: 'd' }], 'roster with marks');
  ok(!('view' in (await request(() => logbooksAPI.getByProject('p', 'toolbox_talk', 'd')))[1]), 'an editor loads the whole log');

  // ── who calls which ───────────────────────────────────────────────────────
  const screen = (f) => code(read('app', 'logbooks', f));
  ok(/logbooksAPI\.getDayStatus\(projectId, today\)/.test(screen('index.jsx')), 'the home uses the light read');
  ok(!/getByProject\(/.test(screen('index.jsx')), 'the home no longer reads whole records');
  ok(/getById\(logbookId, \{ light: true \}\)/.test(screen('photos.jsx')), 'photos: light');
  ok(/getById\(logId, \{ light: true \}\)/.test(code(read('src', 'components', 'logbookStepper', 'FiledLogView.jsx'))), 'filed view: light');
  for (const f of ['osha_log.jsx', 'toolbox_talk.jsx', 'fall_protection.jsx']) {
    const src = screen(f);
    ok(!/worker_signature/.test(src), `${f}: draws no gate signature`);
    ok(!/getCheckinsForDate\(projectId, date\)/.test(src), `${f}: asks without them`);
  }
  const pre = screen('preshift_signin.jsx');
  ok(/c\.worker_signature/.test(pre) && !/marks: false/.test(pre), 'pre-shift still gets every signature');

  // ── the home shows the logs without waiting for the late arrivals ─────────
  const home = screen('index.jsx');
  const at = home.indexOf('const fetchProjectData');
  const body = home.slice(at, home.indexOf('const readProjectLogs'));
  ok(body.indexOf('readProjectLogs(projectId)') !== -1
    && body.indexOf('readProjectLogs(projectId)') < body.indexOf('syncLateArrivals'), 'both reads start together');
  ok(/late\.created && shown\.current\.job === projectId\) await readProjectLogs/.test(body), 'a correction it opened is read again');

  // The focus effect reads the selected project; choosing the cached one must
  // not ask a second time.
  ok(/if \(isAuthenticated && selectedProject\) \{\s*fetchProjectData\(/.test(home), 'selecting a project reads its logs');
  ok((home.match(/fetchProjectData\(/g) || []).length === 3, 'and nothing else asks, but picking the same job again, and a tap to try again');

  // ── the same words on the screen from a light record ──────────────────────
  const { logTypeStatus, collapseChains } = load('src', 'utils', 'amendmentChain.js');
  const FIELDS = ['id', 'date', 'log_type', 'status', 'is_locked', 'is_amendment', 'parent_logbook_id', 'created_at', 'updated_at', 'project_id'];
  const light = (r) => {
    const o = {};
    FIELDS.forEach((k) => { if (k in r) o[k] = r[k]; });
    o.data = { worker_id: r.data.worker_id, worker_name: r.data.worker_name };
    return o;
  };
  const server = read('..', 'backend', 'server.py');
  const listed = server.slice(server.indexOf('LOGBOOK_STATUS_FIELDS = {'), server.indexOf('def _logbook_view'));
  FIELDS.filter((k) => k !== 'id').concat('data.worker_id', 'data.worker_name')
    .forEach((k) => ok(listed.includes(`"${k}": 1`), `the server sends ${k}`));
  const row = (id, status, extra = {}, who = id) => ({ id, status, log_type: 't', created_at: `2026-01-01T0${id.length}:00:00Z`, data: { worker_id: who, worker_name: who, worker_signature: 'x' }, ...extra });
  const days = {
    nothing: [],
    draft: [row('a', 'draft')],
    filed: [row('a', 'submitted', { is_locked: true })],
    'one man not signed': [row('a', 'submitted'), row('b', 'draft')],
    'a correction open on a filed log': [row('a', 'submitted'), row('bb', 'draft', { is_amendment: true, parent_logbook_id: 'a' }, 'a')],
    'a correction filed': [row('a', 'submitted'), row('bb', 'submitted', { is_amendment: true, parent_logbook_id: 'a' }, 'a')],
    'a correction withdrawn': [row('a', 'submitted'), row('bb', 'withdrawn', { is_amendment: true, parent_logbook_id: 'a' }, 'a')],
  };
  Object.entries(days).forEach(([name, rows]) => {
    ok(logTypeStatus(rows) === logTypeStatus(rows.map(light)), `same status: ${name}`);
    ok(JSON.stringify(collapseChains(rows).map((h) => h.id)) === JSON.stringify(collapseChains(rows.map(light)).map((h) => h.id)), `same record: ${name}`);
  });

  // ── a left-out picture is never printed as if it were an answer ───────────
  const { summarizeFiledLog } = load('src', 'utils', 'filedLogSummary.js');
  const shown = JSON.stringify(summarizeFiledLog({
    log_type: 'toolbox_talk', data: { topic: 'Ladders', worker_signature_deferred: true, attendees: [{ name: 'A', signature_deferred: true }] },
  }));
  ok(shown.includes('Ladders'), 'the record itself is shown');
  ok(!/deferred/i.test(shown), 'no "Deferred: Yes" on a filed record');

  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
})();
