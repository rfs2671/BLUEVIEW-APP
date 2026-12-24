// Run: node src/utils/keptPages.test.cjs
//
// WHAT A DEVICE KEEPS, WHOSE IT IS, AND HOW LONG IT IS TRUE.
//   1. A list asked for before a reading of the drawings ended is about the old drawings: it is asked for again.
//   2. Kept pages belong to one person. They go when the session ends, in any way, and nobody else is shown them.
//   3. The plans saved for offline outlive a session: they are lost only when another person signs in.
//   4. The page before the app paints what this person saw last, before any answer, and never anybody else's.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { loadEsm } = require('./esmHarness.cjs');

const ROOT = path.join(__dirname, '..', '..');
const read = (p) => { try { return fs.readFileSync(path.join(ROOT, p), 'utf8'); } catch (_e) { return ''; } };
const code = (p) => read(p).replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
let pass = 0; let fail = 0;
function ok(cond, label) { if (cond) { pass += 1; console.log(`  PASS  ${label}`); } else { fail += 1; console.log(`  FAIL  ${label}`); } }
const section = async (title, fn) => {
  console.log(`\n── ${title} ──`);
  try { await fn(); } catch (e) { ok(false, `${title}: ${e.message.split('\n')[0]}`); }
};
const tick = async (n = 40) => { for (let i = 0; i < n; i += 1) await new Promise((r) => setImmediate(r)); };
const QUIET = { log() {}, warn() {}, error() {}, info() {} };

const NOW = Math.floor(Date.now() / 1000);
const jwt = (sub, company, exp = NOW + 3600) => ['h', Buffer.from(JSON.stringify({ sub, company_id: company, exp })).toString('base64url'), 's'].join('.');
const A = jwt('anna', 'c1'); const B = jwt('ben', 'c2');

/** One device, with the app's real api.js, kept pages and saved lists on it. `answer(config)` is the server. */
function device({ phone = false } = {}) {
  const store = new Map(); const disk = new Set();
  const AsyncStorage = {
    getItem: async (k) => (store.has(k) ? store.get(k) : null), setItem: async (k, v) => { store.set(k, String(v)); },
    removeItem: async (k) => { store.delete(k); }, getAllKeys: async () => [...store.keys()],
    multiRemove: async (l) => { l.forEach((k) => store.delete(k)); },
  };
  const net = { answer: async () => ({}) };
  const axios = { create: () => {
    const before = []; const after = [];
    const send = async (cfg) => {
      let c = { ...cfg, headers: { ...(cfg.headers || {}) } };
      for (const f of before) c = await f(c);
      try {
        let res = { status: 200, headers: {}, config: c, data: await net.answer(c) };
        for (const [f] of after) res = await f(res);
        return res;
      } catch (e) { e.config = c; for (const [, r] of after) { if (r) await r(e); } throw e; }
    };
    const get = (url, c = {}) => send({ ...c, method: 'get', url });
    return { interceptors: { request: { use: (f) => before.push(f) }, response: { use: (f, r) => after.push([f, r]) } }, get,
      post: (url, data, c = {}) => send({ ...c, method: 'post', url, data }), put: get, delete: get, patch: get };
  } };
  const stubs = { '@react-native-async-storage/async-storage': { __esModule: true, default: AsyncStorage }, axios,
    'expo-constants': { expoConfig: { version: '1' } }, 'react-native': { Platform: { OS: phone ? 'ios' : 'web' } },
    'expo-file-system/legacy': { documentDirectory: phone ? '/doc/' : null, readDirectoryAsync: async () => [...disk],
      deleteAsync: async (u) => (/\/$/.test(u) ? disk.clear() : disk.delete(u.split('/').pop())),
      getInfoAsync: async () => ({ exists: true, size: 1 }), makeDirectoryAsync: async () => {} } };
  const globals = { console: QUIET, window: { localStorage: { getItem: (k) => (store.has(k) ? store.get(k) : null) } } };
  const load = (p, more = {}) => loadEsm(p, { stubs: { ...stubs, ...more }, globals });
  const kept = fs.existsSync(path.join(__dirname, 'keptPages.js')) ? { './keptPages': load('src/utils/keptPages.js') } : {};
  const cache = load('src/utils/projectCache.js', kept);
  const last = load('src/utils/lastKnown.js');
  const api = load('src/utils/api.js', { ...kept, './projectCache': cache, './lastKnown': last });
  const docs = load('src/utils/docCache.js', { ...kept, './api': { __esModule: true, default: {}, getToken: api.getToken } });
  const refused = (status, data = { detail: 'no' }) => Object.assign(new Error(`HTTP ${status}`), { response: { status, data, headers: {} } });
  // the send queue, and the rows the Orientation screen makes of it
  const more = { ...kept, './api': { __esModule: true, default: {}, logbooksAPI: {}, getToken: api.getToken }, '@react-native-community/netinfo': { __esModule: true, default: {} } };
  const drafts = load('src/utils/logbookDrafts.js', more);
  const rows = read('src/utils/orientationRows.js') ? load('src/utils/orientationRows.js', more)
    : { unsentOrientations: async () => [], withUnsent: (list) => list, withServer: (server, shown) => [...shown.filter((o) => o._pending), ...server] };
  return { store, disk, net, api, cache, docs, last, drafts, rows, pages: kept['./keptPages'], refused };
}
const JOBS = [{ id: 'j1', name: 'Job one' }];
const PAGES = ['bv_project:j1', 'bv_projects_cache', 'bv_checkins_today:j1', 'bv_checkins:2026-01-01', 'bv_worker:w1', 'bv_worker_osha:w1', 'bv_orientations:j1', 'bv_doclist:plans:j1', 'bv_last:anna:j1:cover-files'];
const UNSENT = ['blueview_offline_queue', 'logbook_draft:j1:x', 'bv_orientation_draft_ptr:j1'];

(async () => {
  await section('a reading of the drawings that ended', async () => {
    const W = loadEsm('src/utils/readingWatch.js'); const heard = [];
    W.onReading((id, what) => heard.push(`${id} ${what}`));
    const idle = { running: false, last_written_at: 'monday' };
    W.readingSeen('p1', idle); W.readingSeen('p1', idle);
    ok(!heard.length, 'nothing is being read, and the same reading as before: nothing is said');
    W.readingSeen('p1', { running: true }); W.readingSeen('p1', { running: true });
    ok(heard.join() === 'p1 started' && W.readingRunning('p1') && !W.readingRunning('p2'), 'a start is said once, for its own job');
    W.readingSeen('p1', null); W.readingSeen('p1', undefined);
    ok(heard.length === 1 && W.readingRunning('p1'), 'an answer that did not come is not an end');
    W.readingSeen('p1', { running: false, last_written_at: 'tuesday' });
    ok(heard[1] === 'p1 ended' && heard.length === 2, 'the end is said');
    W.readingSeen('p1', { running: false, last_written_at: 'wednesday' });
    ok(heard[2] === 'p1 ended' && heard.length === 3, 'read by somebody else in between: that is an end too');
    const sorted = { running: false, last_written_at: 'wednesday' };
    W.readingSeen('p1', { ...sorted, reindex_in_flight: [{ job_id: 1 }] }); W.readingSeen('p1', { ...sorted, reindex_in_flight: [{ job_id: 1 }] });
    ok(heard[3] === 'p1 started' && heard.length === 4 && W.readingRunning('p1'), 'changed drawings being sorted in after a sync: like a reading');
    W.readingSeen('p1', { ...sorted, reindex_in_flight: [] });
    ok(heard[4] === 'p1 ended' && heard.length === 5 && !W.readingRunning('p1'), 'they are in: the lists on the screen are about the old ones');
  });

  await section('the questions asked for before it ended', async () => {
    const W = loadEsm('src/utils/readingWatch.js'); const calls = [];
    const planToolsAPI = { spotQuestions: async () => { calls.push('spot'); return { state: 'ready', questions: [] }; }, deckQuestions: async () => null, wallQuestions: async () => null,
      spotCrop: async () => ({}), deckCrop: async () => ({}), wallCrop: async () => ({}) };
    const Q = loadEsm('src/utils/questionsAhead.js', { stubs: { './api': { planToolsAPI }, './readingWatch': W } });
    W.readingSeen('p1', { running: true });
    await Q.spotAhead('anna', 'p1'); await Q.spotAhead('anna', 'p1');
    ok(calls.length === 1, 'kept while nothing changes');
    W.readingSeen('p2', { running: true }); W.readingSeen('p2', { running: false, rows: 1 });
    await Q.spotAhead('anna', 'p1');
    ok(calls.length === 1, 'another job\'s reading does not touch them');
    W.readingSeen('p1', { running: false, last_written_at: 'now' });
    await Q.spotAhead('anna', 'p1');
    ok(calls.length === 2, 'the reading ended: asked for again');
  });

  await section('a screen that opened while the drawings were being read', async () => {
    // one mounted screen: the real hook, a clock that is moved by hand, and a server that says how the reading stands
    const mount = async (say, { opts, before } = {}) => {
      let now = 1e6; const timers = []; const box = { i: 0, at: [], todo: [] }; const doc = { hidden: false };
      const react = {
        useState: (v) => { const i = box.i; box.i += 1; if (!(i in box.at)) box.at[i] = v; return [box.at[i], (f) => { box.at[i] = typeof f === 'function' ? f(box.at[i]) : f; }]; },
        useRef: (v) => { const i = box.i; box.i += 1; if (!(i in box.at)) box.at[i] = { current: v }; return box.at[i]; },
        useEffect: (f, d) => { const i = box.i; box.i += 1; if (!box.at[i] || d.some((x, k) => x !== box.at[i][k])) { box.at[i] = d; box.todo.push(f); } },
      };
      class Clock extends Date { static now() { return now; } }
      const globals = { Date: Clock, document: doc, setInterval: (f, ms) => { timers.push({ f, ms, at: now + ms }); return timers.length; }, clearInterval() {} };
      const W = loadEsm('src/utils/readingWatch.js', { globals });
      const H = loadEsm('src/hooks/useReadingWatch.js', { stubs: { react, '../utils/readingWatch': W }, globals });
      if (before) W.readingSeen('p1', before);
      let asks = 0; const look = async () => { asks += 1; const a = say(now - 1e6); if (a === null) throw new Error('offline'); return W.readingSeen('p1', a); };
      const draw = () => { box.i = 0; const n = H.useReadingWatch('p1', true, look, opts); box.todo.splice(0).forEach((f) => f()); return n; };
      draw(); await tick(4);
      const go = async (s) => { for (let k = 0; k < s; k += 1) { now += 1000; timers.forEach((t) => { if (now >= t.at) { t.at += t.ms; t.f(); } }); await tick(2); } return draw(); };
      return { go, asks: () => asks };
    };
    const opts = { now: true }; const idle = (w) => ({ running: false, last_written_at: w });
    let s = await mount((t) => (t < 25000 ? { running: true } : idle('new')), { opts });
    ok(s.asks() === 1, `it asks how the reading stands as it opens, beside its lists (${s.asks()})`);
    let n = await s.go(40);
    ok(n === 1, `a reading that ends 25 seconds later: its lists are asked for again (${n})`);
    s = await mount((t) => idle(t < 5000 ? 'old' : 'new'), { opts }); n = await s.go(70);
    ok(n === 1, `begun and ended between two looks: again too (${n})`);
    s = await mount(() => idle('old'), { opts }); n = await s.go(200);
    ok(n === 0 && s.asks() <= 5, `nothing was read: nothing is asked again, one look a minute (${s.asks()} in 200 seconds)`);
    s = await mount((t) => (t < 15000 ? null : idle('new')), { opts }); n = await s.go(40);
    ok(n === 1, `the first look did not get through: what came before the first answer is asked for again (${n})`);
    n = await s.go(100); ok(n === 1, `and only once (${n})`);
    s = await mount(() => idle('new'), { opts, before: { running: true } }); n = await s.go(12);
    ok(n === 1, `another screen had seen it running, and it is over (${n})`);
    ok(/useReadingWatch\(projectId, allowed, async \(\) => readingSeen\([^;]*\), \{ now: true \}\)/.test(code('app/projects/[id]/plan-questions.jsx')), 'the questions open that way');
  });

  await section('every screen that keeps a list asks again', async () => {
    const t = code('app/projects/[id]/plan-tools.jsx'); const q = code('app/projects/[id]/plan-questions.jsx');
    ok([t, q].every((s) => /readingSeen\(projectId, await planToolsAPI\.planReadingStatus\(projectId\)\)/.test(s) && /useReadingWatch\(projectId, allowed/.test(s)), 'both watch the reading');
    const onEnd = (s) => { const i = s.indexOf('if (!ends) return;'); return i < 0 ? '' : s.slice(i, s.indexOf('}, [ends', i)); };
    ok(/reloadModel\(.*reloadClash\(.*reloadSummary\(/.test(onEnd(t)) && /setAsksAgain\(/.test(onEnd(t)), 'Takeoff & Model: the results and the questions box');
    ok(/<PlanQuestionsBanner[^>]*again=\{asksAgain\}/.test(t) && /<DrawingsDisagree[^>]*again=\{asksAgain\}/.test(t) && /\[load, again\]/.test(code('src/components/DrawingsDisagree.jsx')), 'and the drawings that disagree');
    ok(/crops\.current\.clear\(\)/.test(onEnd(q)) && /checking: true, came: \{\}/.test(onEnd(q)) && /reads\.shown = reads\.begun \+ 1/.test(onEnd(q)) && /load\(/.test(onEnd(q)), 'the questions: the old one cannot be answered, its pictures go, all is asked for again');
    ok(/!readingRunning\(projectId\)\) spotAhead/.test(t), 'nothing is asked for ahead while the drawings are being read');
  });

  await section('kept pages go when the session ends, in any way', async () => {
    const fill = async (d) => {
      await d.api.setToken(A); await d.api.setStoredUser({ id: 'anna' });
      await d.cache.cacheProjectList(JOBS); await d.cache.cacheProject(JOBS[0]);
      [...PAGES, ...UNSENT].forEach((k) => { if (!d.store.has(k)) d.store.set(k, '[]'); });
    };
    const left = (d) => PAGES.filter((k) => d.store.has(k));
    let d = device(); await fill(d);
    ok(left(d).length === PAGES.length && d.cache.peekCachedProject('j1').name === 'Job one', 'her own pages are there, before the first drawing');
    await d.api.clearAuth();
    ok(!left(d).length, `signing out (left: ${left(d)})`);
    d = device(); await fill(d);
    d.store.set('blueview_token', jwt('anna', 'c1', NOW - 60));
    d.net.answer = async () => { throw d.refused(401, { detail: 'Token expired' }); };
    await d.api.projectsAPI.getAll().catch(() => {}); await tick();
    ok(!d.store.has('blueview_token') && !left(d).length, `the session ran out (left: ${left(d)})`);
    ok(UNSENT.every((k) => d.store.has(k)), 'what is unsent stays');
    d = device(); await fill(d);
    await d.api.setToken(B);
    ok(!left(d).length && UNSENT.every((k) => d.store.has(k)), `somebody else signed in over it (left: ${left(d)})`);
    d = device(); await fill(d);
    await d.api.setToken(jwt('anna', 'c1', NOW + 7200));
    ok(left(d).length === PAGES.length, 'her own session made longer: everything stays');
    await d.api.setToken(jwt('anna', 'c9'));
    ok(!d.cache.peekCachedProject('j1') && !d.cache.peekCachedProjectList().length, 'the same person in another company: that company\'s jobs are other ones');
  });

  await section('a worker recorded on this device and not yet on the server', async () => {
    // as the screen does it: his draft, the list with his row in it, and the draft into the send queue
    const LIST = 'bv_orientations:j1'; const ink = { paths: [1], signer_name: 'Anna' };
    const data = { worker_id: 'w1', worker_name: 'Test Man', worker_company: 'Test Sub', worker_trade: '' };
    const key = (d, w = 'w1', job = 'j1') => d.drafts.draftKey({ projectId: job, logType: 'subcontractor_orientation', date: '2026-01-02', workerId: w });
    const record = async (d) => {
      await d.api.setToken(A);
      await d.drafts.writeDraft(key(d), { data, cp_signature: ink, cp_name: 'Anna', status: 'submitted', finalized: true });
      await d.pages.keepPage(LIST, [{ _local_id: 'w1', project_id: 'j1', date: '2026-01-02', data, cp_signature: ink, cp_name: 'Anna', status: 'submitted', is_locked: true, _pending: true }], d.pages.asking());
      await d.drafts.markPending(key(d));
    };
    const open = async (d, server) => {
      const unsent = await d.rows.unsentOrientations('j1');
      const shown = d.rows.withUnsent((await d.pages.readPage(LIST)) || [], unsent);
      return server ? d.rows.withServer(server, shown, unsent, await d.rows.unsentOrientations('j1')) : shown;
    };
    const isHe = (l) => l.length === 1 && l[0].data.worker_name === 'Test Man' && l[0]._pending === true && l[0].status === 'submitted' && l[0].is_locked === true && l[0].cp_signature.signer_name === 'Anna';
    const ranOut = async (d) => { d.store.set('blueview_token', jwt('anna', 'c1', NOW - 60)); d.net.answer = async () => { throw d.refused(401, { detail: 'Token expired' }); };
      await d.api.projectsAPI.getAll().catch(() => {}); await tick(); };

    let d = device(); await record(d);
    ok(isHe(await open(d)) && isHe(await open(d, [])), 'he is on the screen, said to be only on this device, and once');
    d.store.delete('bv_pages_owner'); await d.cache.cacheProjectList(JOBS);
    let l = await open(d, []);
    ok(isHe(l), `the version before this one left no owner, and the first answer is kept: he is still there (${l.length})`);
    d = device(); await record(d); await ranOut(d);
    ok(!d.store.has(LIST) && d.store.has(key(d)), 'the session ran out: the list goes, his orientation stays in the queue');
    await d.api.setToken(jwt('anna', 'c1', NOW + 7200)); l = await open(d, []);
    ok(isHe(l), `the same person signs in again: he is still there (${l.length})`);
    ok(isHe(await open(d)), 'and with no answer from the server');
    d = device(); await record(d); await ranOut(d); await d.api.setToken(B);
    ok(!(await open(d)).length && !(await open(d, [])).length, 'somebody else signs in: he is not shown him');
    d = device(); await record(d); await d.api.clearAuth(); await d.api.setToken(A);
    ok(!(await open(d, [])).length, 'she signed out, which empties the queue: he is gone from the screen as well');
    d = device(); await record(d);
    await d.drafts.markPending(key(d, 'w1', 'j2')); await d.drafts.writeDraft(key(d, 'w1', 'j2'), { data });
    ok(isHe(await open(d, [])), 'another job\'s are not mixed in');

    // a signature, or a trade, put on an orientation the server already has
    const srv = { id: 's1', date: '2026-01-01', data: { ...data }, cp_signature: null, status: 'draft' };
    d = device(); await d.api.setToken(A);
    const k1 = d.drafts.draftKey({ projectId: 'j1', logType: 'subcontractor_orientation', date: srv.date, workerId: 'w1' });
    await d.drafts.writeDraft(k1, { data: { ...data, worker_trade: 'Concrete' }, status: 'draft' }); await d.drafts.markPending(k1);
    l = await open(d, [srv, { id: 's2', data: { worker_id: 'w2' }, status: 'draft' }]);
    ok(l.length === 2 && l[0].id === 's1' && l[0].data.worker_trade === 'Concrete' && l[0]._pending && !l[1]._pending, 'the trade given with no signal is on it, in its place');
    l = await open(d, [{ ...srv, status: 'submitted', cp_signature: ink, is_locked: true }]);
    ok(l.length === 1 && l[0].status === 'submitted' && !l[0]._pending, 'signed on the server in the meantime: it is not shown as unsigned');
    await d.drafts.writeDraft(k1, { cp_signature: ink, cp_name: 'Anna', status: 'submitted' });
    l = await open(d, [srv]);
    ok(l.length === 1 && l[0].id === 's1' && l[0].status === 'submitted' && l[0]._pending, 'so is the signature');
    // it is sent while the server is answering the screen: the answer may be from before
    const before = await d.rows.unsentOrientations('j1'); const shown = d.rows.withUnsent([], before); await d.drafts.clearPending(k1);
    const done = { ...srv, data: { ...data, worker_trade: 'Concrete' }, status: 'submitted', cp_signature: { ...ink } };
    ok(d.rows.withServer([srv], shown, before, [])[0].status === 'submitted' && !d.rows.withServer([done], shown, before, [])[0]._pending, 'an older answer does not make it look unsigned; the newer one ends the note');
    await d.pages.keepPage(LIST, shown, d.pages.asking());
    ok(!(await open(d, [done]))[0]._pending, 'and the note does not stay once nothing is waiting');
    const s = code('app/logbooks/subcontractor_orientation.jsx');
    ok(/withUnsent\(await readCachedList\(projectId\), unsent\)/.test(s) && /withServer\([^;]*, cached, unsent, await unsentOrientations\(projectId\)\)/.test(s), 'the screen opens that way');
  });

  await section('the plans saved for offline outlive the session', async () => {
    const plans = (j) => [1, 2, 3, 4].map((n) => ({ id: `${j}f${n}`, cache_version: 1 }));
    const phone = async () => {
      const d = device({ phone: true }); await d.api.setToken(A);
      for (const j of ['ja', 'jb', 'jc']) { await d.docs.cacheDocList(`plans:${j}`, plans(j)); plans(j).forEach((f) => d.disk.add(`${f.id}.1.pdf`)); }
      PAGES.filter((k) => !/doclist/.test(k)).forEach((k) => d.store.set(k, '[]'));
      return d;
    };
    const ranOut = async (d) => {
      d.store.set('blueview_token', jwt('anna', 'c1', NOW - 60)); d.net.answer = async () => { throw d.refused(401, { detail: 'Token expired' }); };
      await d.api.projectsAPI.getAll().catch(() => {}); await tick();
    };
    // files.jsx, every time one job's files are opened with a connection
    const openFiles = async (d, j) => { await d.docs.cacheDocList(`plans:${j}`, plans(j)); await d.docs.sweepDocCache(); };
    for (const [how, end] of [['the session ran out', ranOut], ['she signed out', (d) => d.api.clearAuth()]]) {
      const d = await phone(); await end(d);
      ok(!d.store.has('blueview_token') && !PAGES.some((k) => !/doclist/.test(k) && d.store.has(k)), `${how}: every other page is gone`);
      ok(!(await d.docs.readCachedDocList('plans:jb')).length && !d.docs.peekCachedDocList('plans:jb').length, 'nobody is shown the lists while nobody is signed in');
      await d.api.setToken(jwt('anna', 'c1', NOW + 9000)); await openFiles(d, 'ja');
      ok(d.disk.size === 12, `the same person signs in and opens Files of one job: the plans of all three are still there (${d.disk.size} of 12)`);
      ok((await d.docs.readCachedDocList('plans:jb')).length === 4, 'and can be found with no signal');
    }
    let d = await phone(); await d.api.clearAuth(); await d.api.setToken(jwt('anna', 'c9', NOW + 9000)); await openFiles(d, 'jz');
    ok(d.disk.size === 12, `the same person in another company: the plans stay (${d.disk.size} of 12)`);
    for (const [how, end] of [['ran out', ranOut], ['was ended', (x) => x.api.clearAuth()], ['was signed in over', async () => {}]]) {
      d = await phone(); await end(d); await d.api.setToken(B);
      ok(!d.disk.size && ![...d.store.keys()].some((k) => /doclist/.test(k)), `her session ${how} and somebody else signs in: her lists and her plans go together (${d.disk.size} files left)`);
    }
    d = await phone(); d.store.delete('bv_pages_owner'); d.store.delete('blueview_token'); await d.api.setToken(A); await openFiles(d, 'ja');
    ok(d.disk.size === 12, `signed out by an older version, which did not write down whose they are: no plan is deleted (${d.disk.size} of 12)`);
    d = device(); await d.api.setToken(A); await d.docs.cacheDocList('plans:ja', plans('ja')); await d.api.clearAuth();
    ok(![...d.store.keys()].some((k) => /^bv_/.test(k)), 'in a browser no plans are saved: the lists go with the session');
  });

  await section('a renewed session cannot bring back one that was ended', async () => {
    // the server hands out a longer token with an answer; at every step after that she may be signing out
    const late = [];
    for (let steps = 0; steps < 14; steps += 1) {
      const d = device(); await d.api.setToken(A);
      const writes = []; const put = d.store.set.bind(d.store); const cut = d.store.delete.bind(d.store);
      d.store.set = (k, v) => { if (k === 'blueview_token') writes.push('in'); return put(k, v); };
      d.store.delete = (k) => { if (k === 'blueview_token') writes.push('out'); return cut(k); };
      const renew = d.api.setToken(jwt('anna', 'c1', NOW + 9000), { renewed: true });
      for (let i = 0; i < steps; i += 1) await null;
      await Promise.all([renew, d.api.removeToken()]);
      if (d.store.has('blueview_token')) late.push(steps);
    }
    ok(!late.length, `signed out stays signed out, whenever the renewed one arrives (came back at step ${late.join()})`);
    ok(/setToken\(fresh, \{ renewed: true \}\)/.test(code('src/utils/api.js')), 'a renewed token is written at once');
    const d = device(); await d.api.setToken(A); d.store.set('bv_last:anna:j1:cover-files', '{}');
    await d.api.setToken(jwt('anna', 'c9'));
    ok(!d.store.has('bv_last:anna:j1:cover-files'), 'signing in to another company: what the first one showed goes too');
  });

  await section('nobody is shown another person\'s pages', async () => {
    let d = device(); await d.api.setToken(A);
    let go; d.net.answer = () => new Promise((r) => { go = r; });
    const late = d.api.projectsAPI.getAll(); await tick();
    await d.api.clearAuth(); await d.api.setToken(B);
    go(JOBS); await d.cache.cacheProjectList(await late); await tick();
    ok(!d.store.has('bv_projects_cache'), 'an answer she asked for that comes after he signed in is not kept');
    d = device();
    d.store.set('blueview_token', B); d.store.set('bv_project:j1', JSON.stringify(JOBS[0])); d.store.set('bv_projects_cache', JSON.stringify(JOBS));
    ok(!d.cache.peekCachedProject('j1') && !d.cache.peekCachedProjectList().length, 'kept by an older version, nobody knows whose: not shown before the server answers');
    d.store.set('bv_pages_owner', 'anna|c1');
    ok(await d.cache.readCachedProject('j1') === null && !(await d.cache.readCachedProjectList()).length, 'another person\'s: not shown even when the server cannot be asked');
  });

  await section('an answer that comes too late, on every screen that keeps a page', async () => {
    const d = device(); await d.api.setToken(A);
    const go = []; d.net.answer = () => new Promise((r) => { go.push(r); });
    const hers = d.pages.asking();                                       // what a screen puts together itself
    const late = d.api.checkinsAPI.getByDate(new Date()); await tick();
    await d.api.clearAuth();
    ok(!(await d.pages.keepPage('bv_checkins:x', [], hers)) && !(await d.pages.keepPage('bv_checkins:x', [])), 'nobody is signed in: nothing is kept');
    await d.api.setToken(B);
    go[0]({ items: [{ worker_name: 'one of hers' }] }); const list = await late;
    ok(list.length === 1 && !(await d.pages.keepPage('bv_checkins:x', list)) && !(await d.pages.keepPage('bv_checkins:x', list.map((x) => ({ ...x })), hers)) && !d.store.has('bv_checkins:x'),
      'he is signed in: her workers are not kept, not as they came and not put together again');
    ok((await d.pages.keepPage('bv_checkins:x', [{ a: 1 }], d.pages.asking())) && (await d.pages.readPage('bv_checkins:x'))[0].a === 1, 'his own are');
    ok(!(await d.docs.cacheDocList('manifest:j1', [{ id: 'f1' }], hers)) && !d.store.has('bv_doclist:manifest:j1'), 'a long walk through a job\'s files that she began is not kept for him');
    ok(['src/utils/siteManifestStore.js', 'src/utils/siteLogbookHistory.js'].every((f) => { const s = code(f);
      return (s.match(/(?<!function )writeManifestList\(sc[^;]*;/g) || []).every((c) => /from \}\)/.test(c)) && /const from = asking\(\);/.test(s); }), 'and every such walk says who began it');
    d.store.set('bv_pages_owner', 'anna|c1');
    ok((await d.pages.readPage('bv_checkins:x')) === null, 'and nobody else\'s are read');
  });

  await section('every screen that keeps a page keeps it through keptPages', async () => {
    const names = ['bv_checkins_today:', 'bv_checkins:', 'bv_worker:', 'bv_worker_osha:', 'bv_orientations:'];
    const files = []; const walk = (p) => fs.readdirSync(path.join(ROOT, p), { withFileTypes: true }).forEach((e) => {
      if (e.isDirectory()) walk(`${p}/${e.name}`); else if (/\.jsx?$/.test(e.name) && e.name !== 'keptPages.js') files.push(`${p}/${e.name}`); });
    walk('app'); walk('src');
    const uses = []; const wrong = [];
    for (const f of files) {
      const s = code(f);
      for (const n of names.filter((x) => s.includes(`'${x}'`))) {
        const as = (new RegExp(`const (\\w+) = '${n}'`).exec(s) || [])[1];
        uses.push(n);
        const lines = s.split('\n').filter((l) => as && l.includes(as));
        if (!as || !lines.some((l) => /keepPage\(/.test(l)) || !lines.some((l) => /readPage\(/.test(l)) || !/asking\(\)/.test(s)
          || new RegExp(`AsyncStorage\\.\\w+\\(\\s*[^;)]*${as}`).test(s)) wrong.push(`${f} ${n}`);
      }
    }
    ok(uses.length === names.length && !wrong.length, `all ${uses.length} of them (not: ${wrong.join(', ') || 'none'})`);
  });

  await section('a tool this person may no longer open', async () => {
    const d = device(); await d.api.setToken(A);
    const mine = ['j1', 'j2'].flatMap((j) => d.last.PLAN_PARTS.map((p) => d.last.lastKey('anna', j, p)));
    const other = [d.last.lastKey('anna', 'all', 'cover-home'), d.last.lastKey('anna', 'j1', 'cover-files')];
    for (const k of [...mine, ...other]) await d.last.keepLast(k, { x: 1 });
    await d.last.dropPlanPages('anna');
    ok(mine.length === 16 && !mine.some((k) => d.store.has(k)) && other.every((k) => d.store.has(k)), 'its pages go, of every job, and the others stay');
    const parts = ['app/projects/[id]/plan-tools.jsx', 'app/projects/[id]/plan-questions.jsx', 'src/components/PlanQuestionsBanner.jsx'].flatMap((f) => {
      const s = code(f);
      return [...s.matchAll(/(?:lastKey\([^)]*, |\{ key: kept\()'([\w-]+)'\)/g)].map((m) => m[1]).concat([...s.matchAll(/useCover\(who, projectId, '([\w-]+)'/g)].map((m) => `cover-${m[1]}`)); });
    ok(parts.length === 8 && parts.every((p) => d.last.PLAN_PARTS.includes(p)), `every page those screens keep is on the list (${parts.join(', ')})`);
    ok(/if \([^;]*user && !canUsePlanTools\(user\)\) dropPlanPages\(/.test(code('app/_layout.jsx')), 'on every start, wherever the app sends them');
  });

  await section('a page is dated by the server\'s answer, not by the visit', async () => {
    const h = code('app/index.jsx');
    ok(/setAnswered\(projectsResult\.online\)/.test(h) && (h.match(/setAnswered\(/g) || []).length === 1, 'home: a list that was not answered keeps its own date');
  });

  await section('a job that is refused, or gone', async () => {
    const d = device(); await d.api.setToken(A);
    await d.cache.cacheProjectList([...JOBS, { id: 'j2' }]); await d.cache.cacheProject(JOBS[0]);
    d.net.answer = async () => { throw d.refused(503); };
    await d.api.projectsAPI.getById('j1').catch(() => {});
    d.net.answer = async () => { throw d.refused(404, 'Application not found'); };
    await d.api.projectsAPI.getById('j1').catch(() => {});
    ok(!!(await d.cache.readCachedProject('j1')), 'a server that is down says nothing about the job: its copy stays');
    d.net.answer = async () => { throw d.refused(403); };
    const said = await d.api.projectsAPI.getById('j1').then(() => 0, (e) => e.response.status);
    ok(said === 403 && !(await d.cache.readCachedProject('j1')) && (await d.cache.readCachedProjectList()).length === 1, 'refused: the copy goes, on its own and in the list, and the screen is told');
    ok(/isRefusal\(projectError\) \? null/.test(code('app/project/[id].jsx')) && /isRefusal\(projRes\.error\)/.test(code('app/projects/[id]/files.jsx')), 'and no screen falls back on it');
  });

  await section('the page before the app', async () => {
    const js = /<script>([\s\S]*?)<\/script>/.exec(read('public/index.html'))[1];
    const el = (tag) => ({ tag, kids: [], own: '', className: '', appendChild(n) { this.kids.push(n); },
      set textContent(t) { this.own = t; this.kids = []; }, get textContent() { return this.own + this.kids.map((k) => ` ${k.textContent}`).join(''); } });
    const open = (pathname, store) => {
      const ids = {}; const get = (id) => (ids[id] = ids[id] || el('div'));
      const document = { getElementById: get, createElement: el, documentElement: {} };
      vm.runInNewContext(js, { document, window: { localStorage: { getItem: (k) => (k in store ? store[k] : null) }, location: { pathname } }, atob, setTimeout() {}, Date, JSON });
      const pics = []; const walk = (n) => { if (n.src) pics.push(n.src); n.kids.forEach(walk); }; Object.values(ids).forEach(walk);
      return { text: Object.values(ids).map((n) => n.textContent).join(' '), pics };
    };
    const cover = JSON.stringify({ at: Date.now(), data: { title: 'Job one', page: 'Takeoff & Model', cards: [{ h: '12 things to check', lines: ['one <b>line</b>'] }] } });
    const base = { blueview_user: '{"id":"anna"}', blueview_token: A, bv_pages_owner: 'anna|c1', 'bv_project:j1': '{"name":"Job one"}',
      'bv_last:anna:j1:cover-plan-tools': cover, 'bv_last:anna:all:cover-home': cover, 'bv_last:anna:all:cover-projects': cover, 'bv_last:anna:all:cover-logbooks': cover,
      'bv_last:anna:j1:cover-project': cover, 'bv_last:anna:j1:cover-files': cover,
      'bv_last:anna:j1:questions': JSON.stringify({ at: Date.now(), data: { q: { question: 'Is this a door?' }, picture: { image: 'data:image/png;base64,AA' } } }) };
    const pages = ['/', '/projects', '/project/j1', '/projects/j1/plan-tools', '/projects/j1/files', '/logbooks'];
    const seen = pages.filter((p) => /12 things to check/.test(open(p, base).text) && /This is what you saw earlier today/.test(open(p, base).text));
    ok(seen.length === pages.length, `what the page said last time is up before the app, and says when it is from (${seen.length} of ${pages.length} screens)`);
    const q = open('/projects/j1/plan-questions', base);
    ok(/Is this a door\?/.test(q.text) && q.pics.length === 1, 'the open question and its picture');
    const none = (store) => pages.concat('/projects/j1/plan-questions').every((p) => { const o = open(p, store); return !/Job one|12 things|door/.test(o.text) && !o.pics.length; });
    ok(none({ ...base, blueview_token: B, blueview_user: '{"id":"ben"}' }), 'nothing of it for somebody else');
    ok(none({ ...base, blueview_token: jwt('anna', 'c1', NOW - 5) }), 'nothing of it once the session has run out');
    ok(none({ ...base, blueview_token: undefined }) && none({ ...base, blueview_token: 'broken' }), 'nothing of it signed out');
    ok(!/12 things/.test(open('/projects/j2/plan-tools', base).text), 'nothing of it on another job');
    ok(/one <b>line<\/b>/.test(open('/logbooks', base).text) && !/innerHTML/.test(js), 'put in as text');
    const { coverOf } = loadEsm('src/hooks/useCover.js', { stubs: { react: { useEffect() {}, useRef() {} }, '../utils/lastKnown': { lastKey() {}, keepLast() {}, dropLast() {} } } });
    ok(coverOf({ title: 'x'.repeat(999), cards: Array.from({ length: 50 }, () => ({ h: 'a', lines: ['', null, 'b'] })) }).cards.length === 8, 'a cover is small');
    const long = coverOf({ cards: [{ h: 'a', lines: ['word '.repeat(200)] }] }).cards[0].lines[0];
    ok(long.length <= 400 && /word\.\.\.$/.test(long), 'a long line is cut between two words, and shows it');
    const users = ['app/index.jsx', 'app/projects/index.jsx', 'app/logbooks/index.jsx', 'app/project/[id].jsx', 'app/projects/[id]/files.jsx', 'app/projects/[id]/plan-tools.jsx'];
    ok(users.every((f) => /useCover\(/.test(code(f)) && /import \{ useCover[^}]*\} from '[./]+src\/hooks\/useCover'/.test(code(f))), 'each of these screens keeps one, and has the means to');
  });

  await section('a refusal is said, not waited for', async () => {
    const M = loadEsm('src/utils/planTools.js');
    ok(M.readingHero({ load: 'forbidden', known: false }).title === 'Your account cannot open this', 'refused: the page does not say it is still checking');
    ok(M.readingHero({ load: 'loading', known: false }).kind === 'checking' && M.readingHero({ load: 'ok', known: false }).kind === 'checking', 'no answer yet: still no read button');
  });

  await section('a tap draws what it changed, and not the whole page', async () => {
    const t = code('app/projects/[id]/plan-tools.jsx'); const q = code('app/projects/[id]/plan-questions.jsx'); const s = code('src/components/SoftPanel.jsx');
    ok(['BleedImage', 'TileRow', 'TileCol', 'NineSlice', 'PillLayer'].every((n) => new RegExp(`const ${n} = React\\.memo\\(`).test(s)), 'the pictures under every card and button are drawn once');
    ok(/<Only on=\{\[modelPart, readingPart, openCard, firstTime, colors, isDesktop\]\}/.test(t) && (t.match(/<Only on=/g) || []).length === 4
      && ['PlanQuestionsBanner', 'DrawingsDisagree'].every((n) => new RegExp(`export default React\\.memo\\(${n}\\)`).test(code(`src/components/${n}.jsx`))), 'hiding a list leaves the other cards alone');
    const O = loadEsm('src/components/Only.jsx', { stubs: { react: { __esModule: true, default: { memo: (fn, same) => ({ fn, same }) } } } }).default;
    const x = {};
    ok(O.same({ on: [x, 1] }, { on: [x, 1] }) && !O.same({ on: [x, 1] }, { on: [{}, 1] }) && !O.same({ on: [x] }, { on: [x, 1] }) && O.fn({ draw: () => 'part' }) === 'part', 'a part is drawn again when anything it shows is another one');
    // the control that was tapped is drawn alone, before the page: a real tap through the hook
    let state = null; let painted = []; let page = true; const told = [];
    const react = { useState: () => [state, (n) => { state = typeof n === 'function' ? n(state) : n; }], startTransition: (f) => f() };
    const { useTapFirst } = loadEsm('src/hooks/useTapFirst.js', { stubs: { react,
      '../utils/afterPaint': { afterPaint: () => ({ then: (f) => { painted.push(f); } }) } } });
    const draw = () => useTapFirst(page); const turn = (to) => draw()[1](to, () => { told.push(to); page = to; });
    turn(false);
    ok(draw()[0] === false && page === true && !told.length, 'the row has turned over, and is painted, before the page is told');
    painted.shift()();
    ok(draw()[0] === false && page === false && state === null, 'then the page follows, and the row shows what the page says');
    turn(true); turn(false); painted.shift()();
    ok(draw()[0] === false, 'a second tap stays shown while the page still follows the first');
    painted.shift()();
    ok(draw()[0] === false && page === false && told.join() === 'false,true,false', 'and the page ends where the last tap left it');
    ok(/onPress=\{\(\) => \(row\.current \? row\.current\(\) : onPress\(\)\)\}/.test(t) && /useTapFirst\(open\)/.test(t) && /useTapFirst\(value\)/.test(code('src/components/PlanUI.jsx')), 'the cards that open, and the switch between drawings');
    ok(/const toggle = \(name\) => setPicked\(\(p\) =>/.test(t), 'a second tap counts from the first one, not from what is still drawn');
    ok(/sendAnswer\(\(\) => inOrder\(queue, nameOf\(q\), \(\) => afterPaint\(\)\.then\(/.test(q), 'the next question is up before the answer is sent, and the answer already counts as on its way');
    ok(/setIndex\(to\);\s*const picture = pictureHere\(list\[to\]\);\s*if \(picture\) setImage\(picture\);/.test(q), 'and its picture comes up with it, in one drawing');
    ok(/delayPressIn=\{0\}/.test(q.slice(q.indexOf('function AnswerButton'), q.indexOf('function Notice'))), 'an answer button looks pressed at once');
  });

  await section('nothing runs on a page by itself', async () => {
    ok(!/Animated\.loop|Animated\.timing/.test(code('src/components/AnimatedBackground.js')), 'the background does not redraw every page on every frame');
    ok(!/toLocaleDateString/.test(code('src/utils/planTools.js')), 'the first drawing does not load the browser\'s language tables for one date');
    const D = loadEsm('src/utils/plainDates.js');
    for (const d of [new Date(2026, 0, 1), new Date(2025, 11, 31, 23, 59), new Date(2028, 1, 29)]) {
      const say = (o) => d.toLocaleDateString('en-US', o);
      ok(D.monthDay(d) === say({ month: 'short', day: 'numeric' }) && D.monthDay(d, true) === say({ month: 'short', day: 'numeric', year: 'numeric' })
        && D.longDate(d) === say({ month: 'long', day: 'numeric', year: 'numeric' }) && D.dayName(d) === say({ weekday: 'long' }), `the same words as before (${D.longDate(d)})`);
    }
  });

  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
