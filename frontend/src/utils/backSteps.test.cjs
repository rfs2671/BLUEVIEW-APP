// Run: node src/utils/backSteps.test.cjs
// BACK IN A BROWSER: the walk is left first, then the 3D building, then the job's page. Run against the router's own history (expo-router), on a
// window made up here, so that what is a step of ours is shown never to reach the router, and the router's pages never to be taken for a step.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { loadEsm } = require('./esmHarness.cjs');

let pass = 0; let fail = 0;
const ok = (c, m) => { if (c) { pass += 1; console.log('  PASS ', m); } else { fail += 1; console.log('  FAIL ', m); } };
const read = (p) => fs.readFileSync(path.join(__dirname, '..', '..', p), 'utf8');
const { backSteps } = loadEsm('src/utils/backSteps.js');
// long enough for a move, what is told of it, and a move that answers it: counted in turns, not in milliseconds, so a busy computer says the same
const tick = async () => { for (let i = 0; i < 6; i += 1) await new Promise((r) => { setTimeout(r, 2); }); };

/** A browser window: entries, a place among them, and moves that are told of a moment later. Listeners that ask to be first are first. */
function browser(first = '/job') {
  const list = [{ state: null, url: first }]; let at = 0; const ears = [];
  const url = (u) => u || list[at].url;
  const fire = () => { const e = { stop: false, stopImmediatePropagation() { this.stop = true; } }; for (const c of [true, false]) for (const q of [...ears]) if (!e.stop && q.c === c && ears.includes(q)) q.f(e); };
  const go = (n) => setTimeout(() => { if (list[at + n] && n) { at += n; fire(); } }, 0);
  const win = {
    document: { title: '' }, location: { hash: '', get pathname() { return list[at].url; }, search: '' },
    addEventListener: (k, f, c) => { if (k === 'popstate') ears.push({ f, c: c === true }); }, removeEventListener: (k, f) => { const i = ears.findIndex((q) => q.f === f); if (i >= 0) ears.splice(i, 1); },
    history: { get state() { return list[at].state; }, pushState: (s, _t, u) => { list.splice(at + 1); list.push({ state: s, url: url(u) }); at += 1; }, replaceState: (s, _t, u) => { list[at] = { state: s, url: url(u) }; }, go, back: () => go(-1) },
  };
  return { win, press: async (n = -1) => { go(n); await tick(); }, at: () => at, count: () => list.length, url: () => list[at].url };
}
/** The router's own keeping of the history, as it ships. */
function router(win) {
  const file = require.resolve('expo-router/build/fork/createMemoryHistory.js');
  const m = { exports: {} };
  vm.runInNewContext(fs.readFileSync(file, 'utf8'), { exports: m.exports, module: m, require: (n) => (n.startsWith('nanoid') ? { nanoid: () => `id${Math.random()}` } : null), window: win, location: win.location, setTimeout, clearTimeout, Promise, Object, Math, Error });
  return m.exports.createMemoryHistory();
}
const setUp = () => {
  const b = browser(); const r = router(b.win); const heard = [];
  r.replace({ path: '/job', state: 1 }); r.push({ path: '/tools', state: 2 });
  r.listen(() => heard.push(b.url()));
  return { b, r, heard, steps: backSteps(b.win) };
};

(async () => {
  { const { b, heard, steps } = setUp(); const did = [];
    steps.open(() => did.push('building')); steps.open(() => did.push('walk'));
    ok(b.count() === 4 && b.url() === '/tools', 'the building and the walk are two steps on the same address');
    await b.press(); ok(did.join() === 'walk' && !heard.length, 'Back leaves the walk, and the router hears nothing');
    await b.press(); ok(did.join() === 'walk,building' && !heard.length && b.url() === '/tools', 'Back again closes the building, still on the page');
    await b.press(); ok(did.length === 2 && heard.join() === '/job', 'and only the third Back leaves the page, by the router'); }

  { const { b, r, heard, steps } = setUp(); const did = [];
    steps.open(() => did.push('building')); const leave = steps.open(() => did.push('walk'));
    leave(); await tick(); ok(b.at() === 2 && !did.length && !heard.length, 'the button "Leave" takes its own step out again');
    await b.press(); ok(did.join() === 'building', 'so that the next Back closes the building');
    steps.open(() => did.push('again')); const l2 = steps.open(() => did.push('walk')); const l1 = steps.open(() => did.push('x')); l1(); l2(); await tick();
    ok(b.at() === 2 && !heard.length, 'two things closed at once are one move');
    await b.press(+1); ok(b.at() === 2 && steps.count() === 1 && !heard.length, 'Forward does not open what was closed');
    r.push({ path: '/questions', state: 3 }); await b.press(); ok(did.join() === 'building' && steps.count() === 1 && b.url() === '/tools' && r.index === 1, 'another page and back: the building is still open there');
    await b.press(); ok(did.join() === 'building,again', 'and Back closes it then'); }

  { const { b, heard, steps } = setUp(); const did = [];
    const old = steps.open(() => did.push('old')); old(true); steps.open(() => did.push('new')); await tick();
    ok(b.count() === 3, 'a page laid out afresh (the phone was turned) uses the step it had');
    const next = steps.open(() => did.push('made before the old one went')); next(true); await tick(); ok(b.at() === 2, 'and none is left over when the new one came first');
    await b.press(); ok(did.join() === 'new' && !heard.length, 'one Back closes it'); }

  { const { b, r, heard, steps } = setUp(); const did = [];
    steps.open(() => did.push('building')); steps.let(() => { did.push('gone'); r.go(-1); }); await tick(); await tick(); await tick();
    ok(did.join() === 'gone' && b.url() === '/job' && !heard.length, 'the page\'s own Back arrow with something open: the page before, not a step of this one');
    steps.let(() => did.push('plain')); ok(did.join() === 'gone,plain', 'with nothing open it goes at once'); }

  { const { b, r, steps } = setUp(); const did = [];
    steps.open(() => did.push('building')); r.replace({ path: '/tools', state: 5 });
    await b.press(); ok(did.join() === 'building' && b.url() === '/tools', 'the router writes its entry again: Back still closes the building'); }

  for (const walk of [false, true]) { const { b, r, heard, steps } = setUp(); const did = []; const n = walk ? 2 : 1; const what = walk ? 'the building and the walk' : 'a section';
    steps.open(() => did.push('section')); if (walk) steps.open(() => did.push('walk'));
    r.push({ path: '/questions', state: 3 }); steps.let(() => { did.push('gone'); r.go(-1); }); await tick(); await tick();
    ok(did.join() === 'gone' && b.url() === '/tools' && r.index === 1 && steps.count() === n, `${what} open, to the questions, and the questions' own Back arrow: still open`);
    const told = heard.length; for (let i = 0; i < n; i += 1) await b.press();
    ok(did.join() === (walk ? 'gone,walk,section' : 'gone,section') && b.url() === '/tools' && heard.length === told, 'and Back closes it, still on the page, and the router hears nothing');
    await b.press(); ok(b.url() === '/job' && heard.length === told + 1, 'and only then Back leaves the page'); }

  { const { b, r, steps } = setUp(); const did = [];
    steps.open(() => did.push('section')); const leave = steps.open(() => did.push('walk'));
    leave(); r.push({ path: '/questions', state: 3 }); steps.let(() => { did.push('gone'); r.go(-1); }); await tick(); await tick();
    ok(did.join() === 'gone' && b.url() === '/tools' && steps.count() === 1, 'the arrow in the same moment as something closes: the section under it is still open'); }

  const page = read('app/projects/[id]/plan-tools.jsx'); const web = read('src/components/ModelViewer.web.jsx'); const app = read('src/components/ModelViewer.jsx');
  ok(/useBackStep\(Platform\.OS === 'web' && !alone && \(isDesktop \? picked === '3d' : Boolean\(section\)\)/.test(page) && /useBackStep\(walking, endWalk\)/.test(web), 'the page and the walk each have their step');
  ok(/sayWalking\(true\)/.test(web) && /if \(m\.type === WALKING\) setWalking\(!!m\.on\)/.test(app) && /web\.current\.goBack\(\); return true/.test(app), 'in the phone app Back leaves the walk before the building');
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
