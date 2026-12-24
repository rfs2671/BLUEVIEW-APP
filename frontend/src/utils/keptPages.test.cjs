// Run: node src/utils/keptPages.test.cjs
//
// WHAT A DEVICE KEEPS, WHOSE IT IS, AND HOW LONG IT IS TRUE.
//   1. A list asked for before a reading of the drawings ended is about the old drawings: it is asked for again.
//   2. Kept pages belong to one person. They go when the session ends, in any way, and nobody else is shown them.
//   3. The page before the app paints what this person saw last, before any answer, and never anybody else's.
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
function device() {
  const store = new Map();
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
    'expo-constants': { expoConfig: { version: '1' } }, 'react-native': { Platform: { OS: 'web' } } };
  const globals = { console: QUIET, window: { localStorage: { getItem: (k) => (store.has(k) ? store.get(k) : null) } } };
  const load = (p, more = {}) => loadEsm(p, { stubs: { ...stubs, ...more }, globals });
  const kept = fs.existsSync(path.join(__dirname, 'keptPages.js')) ? { './keptPages': load('src/utils/keptPages.js') } : {};
  const cache = load('src/utils/projectCache.js', kept);
  const api = load('src/utils/api.js', { ...kept, './projectCache': cache });
  const refused = (status, data = { detail: 'no' }) => Object.assign(new Error(`HTTP ${status}`), { response: { status, data, headers: {} } });
  return { store, net, api, cache, refused };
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

  await section('every screen that keeps a list asks again', async () => {
    const t = code('app/projects/[id]/plan-tools.jsx'); const q = code('app/projects/[id]/plan-questions.jsx');
    ok([t, q].every((s) => /readingSeen\(projectId, await planToolsAPI\.planReadingStatus\(projectId\)\)/.test(s) && /useReadingWatch\(projectId, allowed/.test(s)), 'both watch the reading');
    const onEnd = (s) => { const i = s.indexOf('if (!ends) return;'); return i < 0 ? '' : s.slice(i, s.indexOf('}, [ends', i)); };
    ok(/reloadModel\(.*reloadClash\(.*reloadSummary\(/.test(onEnd(t)) && /setAsksAgain\(/.test(onEnd(t)), 'Takeoff & Model: the results and the questions box');
    ok(/<PlanQuestionsBanner[^>]*again=\{asksAgain\}/.test(t) && /<DrawingsDisagree[^>]*again=\{asksAgain\}/.test(t) && /\[load, again\]/.test(code('src/components/DrawingsDisagree.jsx')), 'and the drawings that disagree');
    ok(/crops\.current\.clear\(\)/.test(onEnd(q)) && /checking: true/.test(onEnd(q)) && /load\(\)/.test(onEnd(q)), 'the questions: the old one cannot be answered, its pictures go, all is asked for again');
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
    ok(/sendAnswer\(\(\) => afterPaint\(\)\.then\(/.test(q), 'the next question is up before the answer is sent, and the answer already counts as on its way');
    ok(/setIndex\(to\);\s*const picture = pictureHere\(live\.current\.questions\[to\]\);\s*if \(picture\) setImage\(picture\);/.test(q), 'and its picture comes up with it, in one drawing');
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
