// Run: node src/utils/fastScreens.test.cjs
//
// HOW FAST SCREENS APPEAR, AND WHAT THEY MAY SAY MEANWHILE.
// A screen opens on what this person saw last time, says so, and the server's answer replaces it in the open: a change
// is named, an old number is never shown as a current one, and nobody sees another account's answers. Requests that do
// not need each other are not made to wait for each other. The first screen does not download what it does not use.
const fs = require('fs');
const path = require('path');
const babel = require('@babel/core');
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
const tick = async (n = 12) => { for (let i = 0; i < n; i += 1) await new Promise((r) => setImmediate(r)); };
const deferred = () => { let go; let no; const p = new Promise((a, b) => { go = a; no = b; }); return { p, go, no }; };

// A session's token, for the person whose id it holds. The device starts with u1 signed in.
const tokenOf = (sub) => ['h', Buffer.from(JSON.stringify({ sub })).toString('base64url'), 's'].join('.');
function disk({ full = false, who = 'u1' } = {}) {
  const m = new Map();
  if (who) m.set('blueview_token', tokenOf(who));
  return { m, getItem: async (k) => (m.has(k) ? m.get(k) : null), removeItem: async (k) => { m.delete(k); }, getAllKeys: async () => [...m.keys()],
    setItem: async (k, v) => { if (full && k.startsWith('bv_last:')) throw new Error('QuotaExceededError'); m.set(k, v); } };
}
const lastWith = (d) => loadEsm('src/utils/lastKnown.js', { stubs: { '@react-native-async-storage/async-storage': { __esModule: true, default: d } } });
const when = () => 'on Dec 18';

(async () => {
  await section('the last visit, kept on the device', async () => {
    const d = disk(); const L = lastWith(d);
    const mine = L.lastKey('u1', 'p1', 'clash');
    await L.keepLast(mine, { items: [1, 2] }, 1000);
    const back = await L.readLast(mine);
    ok(back.data.items.length === 2 && back.at === 1000, 'an answer comes back with the time it was fetched');
    ok(await L.readLast(L.lastKey('u2', 'p1', 'clash')) === null && await L.readLast(L.lastKey('u1', 'p2', 'clash')) === null,
      'another account or another job gets nothing');
    ok(L.lastKey('', 'p1', 'clash') === null && await L.readLast(null) === null, 'nobody signed in: no key, nothing read');
    await L.keepLast(L.lastKey('u1', 'p1', 'big'), 'x'.repeat(L.MAX_ONE + 1));
    ok(await L.readLast(L.lastKey('u1', 'p1', 'big')) === null, 'an answer too big for a phone is not kept');
    for (let i = 0; i < L.MAX_KEPT + 5; i += 1) L.keepLast(L.lastKey('u1', `q${i}`, 'clash'), { i });
    await L.keepLast(mine, { items: [3] });
    ok([...d.m.keys()].filter((k) => k.startsWith('bv_last:')).length === L.MAX_KEPT, 'only the newest few are kept');
    d.m.set('bv_drafts', 'unsent');
    await L.wipeLast();
    ok([...d.m.keys()].join() === 'blueview_token,bv_drafts', 'signing out deletes all of them and nothing else');
    const f = disk({ full: true }); f.m.set('bv_last:u1:p0:clash', '{}'); f.m.set('bv_drafts', 'unsent');
    await lastWith(f).keepLast('bv_last:u1:p1:clash', { a: 1 });
    ok([...f.m.keys()].join() === 'blueview_token,bv_drafts', 'no room left: the kept answers go, unsent work stays');
    const gone = disk({ who: null }); const other = disk({ who: 'u2' });
    await lastWith(gone).keepLast('bv_last:u1:p1:clash', { a: 1 }); await lastWith(other).keepLast('bv_last:u1:p1:clash', { a: 1 });
    ok(![...gone.m.keys(), ...other.m.keys()].some((k) => k.startsWith('bv_last')), 'an answer that comes after the person signed out is not kept, whoever is signed in by then');
    const big = disk(); const B = lastWith(big);
    for (let i = 0; i < 12; i += 1) await B.keepLast(B.lastKey('u1', `p${i}`, 'clash'), 'x'.repeat(300 * 1024));
    const held = [...big.m].filter(([k]) => k.startsWith('bv_last')).reduce((s, [k, v]) => s + k.length + v.length, 0);
    ok(held <= 1.6 * 1024 * 1024 && await B.readLast(B.lastKey('u1', 'p11', 'clash')) && !(await B.readLast(B.lastKey('u1', 'p0', 'clash'))),
      `all of them together stay small, the oldest go first (${Math.round(held / 1024)} KB of about 5000)`);
    const api = code('src/utils/api.js');
    const body = (name) => { const i = api.indexOf(`export const ${name} = async () => {`); return api.slice(i, api.indexOf('\n};', i)); };
    ok(/wipeLast\(\)/.test(body('clearAuth')) && /wipeLast\(\)/.test(body('expireSession')), 'both ways of signing out do it');
  });

  await section('an old answer is never shown as a current one', async () => {
    const L = lastWith(disk());
    const start = { loadState: 'loading', data: null };
    const shape = (r) => ({ n: r.n });
    const old = L.showLast(start, { data: { n: 40, computed_at: 'a' }, at: 5 }, shape);
    ok(old.loadState === 'ok' && old.data.n === 40 && old.asOf === 5, 'it is shown, marked with its date');
    ok(L.freshLine([['Problems to check', old]], when).text === 'This is what you saw on Dec 18. Checking for changes...', 'and the screen says so');
    const changed = L.showFresh(old, { n: 41, computed_at: 'b' }, shape);
    ok(changed.data.n === 41 && !changed.asOf && changed.changed === true, 'the server\'s answer replaces it');
    ok(L.freshLine([['Quantities', { loadState: 'ok' }], ['Problems to check', changed]], when).text === 'Changed since your last visit: Problems to check.', 'and the change is named');
    const same = L.showFresh(old, { n: 40, computed_at: 'a' }, shape);
    ok(same.data === old.data && !same.changed && L.freshLine([['x', same]], when).kind === 'same', 'the same answer draws nothing again and is said to be checked');
    ok(!L.showFresh(old, { n: 40, computed_at: 'later' }, shape).changed, 'the time an answer was put together is not a change in it');
    ok(L.showFresh(changed, { n: 41, computed_at: 'b' }, shape).changed === true, 'a later look does not take the word "changed" away');
    const later = L.showFresh(same, { n: 3, computed_at: 'c' }, shape);
    ok(L.freshLine([['Problems to check', later]], when).text === 'Changed since your last visit: Problems to check.', 'the drawings were read again and the answer is another one: named, never "nothing has changed"');
    ok(L.freshLine([['x', L.showFresh(later, { n: 40, computed_at: 'd' }, shape)]], when).kind === 'same', 'back to what it was: no change to name');
    const now = L.showFresh(start, { n: 11 }, shape);
    const again = L.showAgain(now);
    ok(again.data === now.data && L.freshLine([['Quantities', again]], when).text === 'Checking for changes...', 'asked again while the page is open: it says so, and what is on show stays');
    ok(L.freshLine([['Quantities', L.showFresh(again, { n: 12 }, shape)]], when).text === 'Updated: Quantities.', 'and the new answer is named');
    ok(L.freshLine([['Quantities', L.showFresh(again, { n: 11 }, shape)]], when).kind === 'same', 'or said to be the same');
    const keep = (r) => r; const before = L.showLast(start, { data: { url: '/a', reason: null }, at: 1 }, keep);
    const making = L.showFresh(before, { url: '/a', preparing: true, reason: 'A newer 3D building is being prepared.' }, keep);
    ok(!making.changed && L.freshLine([['3D building', making]], when) === null, 'while a newer building is being made nobody is told that nothing has changed, nor that something has');
    ok(L.freshLine([['Quantities', L.showFresh(L.showAgain(changed), { n: 41 }, shape)]], when).text === 'Changed since your last visit: Quantities.', 'a change since the last visit is not forgotten by asking again');
    ok(L.freshLine([['Quantities', L.showFresh(again, { n: 12 }, shape)], ['3D building', changed]], when).text === 'Changed since your last visit: 3D building. Updated: Quantities.', 'both, each in its own words');
    const lost = L.freshLine([['Quantities', L.showFailed(again, 'failed', 9)]], when);
    ok(lost.kind === 'unchecked' && /could not check/.test(lost.text), 'asked again and no answer: said');
    ok(L.showAgain(start) === start && L.showAgain(old) === old, 'nothing on show, or already being checked: nothing to mark');
    ok(L.showLast(changed, { data: { n: 1 }, at: 1 }, shape) === changed, 'an old answer never lands on top of a new one');
    ok(L.freshLine([['x', L.showFresh(start, { n: 1 }, shape)]], when) === null, 'a first visit says nothing about last time');
    const off = L.showFailed(old, 'offline');
    ok(off.data.n === 40 && off.asOf === 5 && /offline.*may have changed/.test(L.freshLine([['x', off]], when).text), 'offline: it stays, with its date and that it may have changed');
    ok(/could not check/.test(L.freshLine([['a', old], ['x', L.showFailed(old, 'failed')]], when).text), 'a failed check is said, not hidden behind another part still loading');
    ok(L.showFailed(old, 'forbidden').data === null && L.showFailed(old, 'unavailable').data === null, 'refused or gone: it is taken off the screen');
    ok(L.showFailed(start, 'failed').loadState === 'failed', 'nothing kept: a failure is a failure, as before');
    const scr = code('app/projects/[id]/plan-tools.jsx');
    ok(/ok: readingAtRest/.test(scr) && /!r\.running && !r\.failedLast/.test(scr), 'a reading in progress is never shown again on another day');
    ok(/setTimeout\(\(\) => setGone\(true\), SAME_MS\)/.test(scr) && /quiet=\{running\}/.test(scr), '"Nothing has changed" goes away after a moment, and at once while the drawings are being read');
    ok(/useFocusEffect\(/.test(scr) && /answersSent\(\)/.test(scr) && /reloadSummary\(\{ after \}\)/.test(scr) && /<PlanQuestionsBanner[^>]*again=\{looks\}/.test(scr), 'back from the questions: the quantities and the questions box are asked for again');
    ok(/\['Drawings read', running \? null : readingPart\]/.test(scr), 'a reading that is still going on is not named as a change');
    ok(/hero\.again && !readingPart\.asOf/.test(scr), '"Read again" waits for today\'s answer');
    ok(/state === 'forbidden' \|\| state === 'unavailable'\) dropLast\(key\)/.test(scr), 'a refusal deletes what was kept');
    ok(/'forbidden', 'unavailable'\]\.includes\(classifyFailure\(e\)\.state\)\) dropLast\(key\)/.test(code('src/components/PlanQuestionsBanner.jsx')), 'and the questions box with it');
  });

  await section('the app opens on the stored account', async () => {
    const O = loadEsm('src/utils/openFromStored.js');
    const pm = { id: 'u', role: 'admin', company_id: 'c' };
    ok(O.mayOpenFromStored(pm), 'an ordinary signed-in person');
    ok(![null, {}, { id: 'u' }, { ...pm, site_mode: true }, { ...pm, role: 'site_device' }, { ...pm, account_status: 'pending' },
      { ...pm, onboarding_step: 2 }, { id: 'u', role: 'cp' }].some((u) => O.mayOpenFromStored(u)),
    'not a gate tablet, a pending account, somebody in set-up, or a CP with no company: those wait for the server');
    ok(O.sameAccount({ a: [1], b: 2 }, { b: 2, a: [1] }) && !O.sameAccount({ role: 'pm' }, { role: 'admin' }) && !O.sameAccount({ a: 1 }, { a: 1, x: 1 }), 'any difference is a difference');
  });

  await section('what is stored is in the first drawing, where the device can answer at once', async () => {
    const store = { bv_x: '{"at":7,"data":{"n":1}}', bad: '{' };
    const R = loadEsm('src/utils/readNow.js', { globals: { window: { localStorage: { getItem: (k) => (k in store ? store[k] : null) } } } });
    ok(R.readNow('bv_x') === store.bv_x && R.readNowJson('bv_x').data.n === 1 && R.readNowJson('bad') === null && R.readNow('none') === null, 'the web reads it directly; rubbish reads as nothing');
    ok(loadEsm('src/utils/readNow.js', { globals: { window: {} } }).readNow('bv_x') === null, 'the phone app has no such store: null, and the usual read is waited for');
    const L = loadEsm('src/utils/lastKnown.js', { stubs: { '@react-native-async-storage/async-storage': { __esModule: true, default: disk() }, './readNow': { readNowJson: (k) => JSON.parse(store[k] || 'null') } } });
    ok(L.peekLast('bv_x').at === 7 && L.peekLast(null) === null && L.peekLast('other') === null, 'the last visit, with its date');
    ok(/useState\(\(\) => readNow\(THEME_KEY\) !== 'light'\)/.test(code('src/context/ThemeContext.js')), 'the light theme is not drawn dark first and then built again');
    const auth = code('src/context/AuthContext.js');
    ok(/useState\(accountAtStart\)/.test(auth) && /isTokenExpired\(token\) \|\| isSiteDeviceToken\(token\)\) return null/.test(auth), 'the account too, never on a run-out token or a gate tablet');
    ok(/setTimeout\(\(\) => \{ stop = setupAdminPlanPrefetch/.test(code('app/_layout.jsx')), 'saving plans for offline waits until the app has opened');
    ok(/if \(now && !missed\) keepLast\(key, now\); else if \(!missed && !coming\) dropLast\(key\)/.test(code('src/components/PlanQuestionsBanner.jsx')), 'the questions box stands in its place from the start, and goes when there is nothing to ask');
  });

  await section('no screen sends a signed-in person away before the router is up', async () => {
    const O = loadEsm('src/utils/openFromStored.js', {});
    const yes = ['/', '/projects', '/projects/', '/project/a1', '/projects/a1/files', '/projects/a1/plan-tools', '/projects/a1/plan-questions', '/logbooks'];
    const no = ['/login', '/register', '/demo', '/onboarding', '/site', '/site/logbooks', '/admin/users', '/admin/site-devices', '/project/a1/report-settings', '/projects/a1/reports', '/logbooks/review', '/checkin', '', null, '/something/new'];
    ok(yes.every(O.inFirstDrawing) && !no.some(O.inFirstDrawing), 'a closed list: an address nobody thought of waits');
    ok(/!inFirstDrawing\(window\.location\.pathname\)\) return null/.test(code('src/context/AuthContext.js')), 'and the account at the start asks it');
    for (const f of ['app/index.jsx', 'app/projects/index.jsx', 'app/project/[id].jsx', 'app/projects/[id]/files.jsx', 'app/projects/[id]/plan-tools.jsx', 'app/projects/[id]/plan-questions.jsx', 'app/logbooks/index.jsx']) {
      const effects = [...code(f).matchAll(/useEffect\(\(\) => \{([\s\S]*?)\n  \}, \[/g)].map((m) => m[1]).filter((b) => /router\.(replace|push|navigate)\(|<Redirect/.test(b));
      const bad = effects.filter((b) => [...b.matchAll(/router\.\w+\(\s*([^)]*)\)/g)].some((m) => !(m[1] === "'/login'" && /!isAuthenticated|isAuthenticated === false/.test(b)) && !/if \(!layoutReady\) return;/.test(b)));
      ok(!bad.length && !/<Redirect/.test(code(f)), `${f}: only a signed-out person is sent away at the start`);
    }
  });

  await section('the questions are fetched ahead', async () => {
    const M0 = loadEsm('src/utils/planQuestions.js');
    const calls = []; let wait;
    const ask = (name) => () => { calls.push(name); return wait[name].p; };
    const planToolsAPI = {
      spotQuestions: ask('spot'), deckQuestions: ask('deck'), wallQuestions: ask('walls'), columnQuestions: ask('columns'), layerQuestions: ask('layers'),
      spotCrop: async (_p, g, s) => { calls.push(`picture ${g}/${s}`); return { image: 'x' }; },
      deckCrop: async (_p, id, part, n, k) => { calls.push(`slab picture ${id} ${part} ${n} ${k}`); return {}; },
      wallCrop: async () => ({}),
    };
    // a new visit, with nothing answered yet by the server
    const open = () => {
      calls.length = 0; wait = { spot: deferred(), deck: deferred(), walls: deferred(), columns: deferred(), layers: deferred() };
      wait.columns.go(null); wait.layers.go(null);
      return loadEsm('src/utils/questionsAhead.js', { stubs: { './api': { planToolsAPI } } });
    };
    const refused = (status) => Object.assign(new Error(`HTTP ${status}`), { response: { status } });
    const tags = { state: 'ready', questions: [{ group_id: 'g', spot_id: 'a', answer: 'yes' }, { group_id: 'g', spot_id: 'b', answer: null }] };
    const slab = { kind: 'deck_height', id: 'd1', group_id: 'deck', spot_id: 'd1', evidence: 'e1', answer: null, pictures: [{ part: 'note', n: 2, k: 1, sheet: 'S-1' }] };

    let A = open();
    A.spotAhead('u1', 'p1'); A.spotAhead('u1', 'p1');
    ok(calls.join() === 'spot', 'asked for once, however many parts of the screen want it');
    A.boxAhead('u1', 'p1');
    ok(calls.join() === 'spot,deck', 'the box on Takeoff & Model needs the slab questions too');
    const five = A.listsAhead('u1', 'p1');
    ok(calls.join() === 'spot,deck,columns,layers,walls' && Object.keys(five).join() === Object.keys(M0.QUESTION_LISTS).join(), 'every list of questions the server keeps is asked for, together, before the first has answered');
    A.openAhead('u1', 'p1');
    wait.spot.go(tags);
    await tick();
    ok(calls.includes('picture g/b') && !!A.pictureAhead('u1', 'p1', 'g/b//'), 'the picture of the first OPEN question is there before the slower lists are');
    ok(!A.pictureAhead('u2', 'p1', 'g/b//') && !A.pictureAhead('u1', 'p2', 'g/b//'), 'for this person and this job only');
    wait.deck.go({ questions: [slab] }); wait.walls.go(null);
    ok((await five.deck).questions.length === 1 && await five.walls === null && await five.spot === tags, 'then the whole list');

    A = open();
    A.openAhead('u1', 'p1');
    wait.spot.go({ state: 'done', questions: [] }); wait.deck.go({ questions: [slab] }); wait.walls.go(null);
    await tick();
    ok(calls.includes('slab picture d1 note 2 1') && !calls.some((c) => / wall /.test(c)), 'a slab question\'s picture is its own slab note, never the wall drawing');
    ok(!!A.pictureAhead('u1', 'p1', M0.pictureKey(slab)) && !A.pictureAhead('u1', 'p1', M0.pictureKey({ ...slab, evidence: 'e2' })), 'and it is not used once the slab notes are other ones');
    ok(await A.askPicture('p1', { ...slab, pictures: [] }).then(() => false, () => true), 'no slab note to show: no picture, not another one');

    for (const [say, e] of [['the drawings could not be read', refused(503)], ['no answer at all', new Error('Network Error')], ['refused for another reason', refused(404)]]) {
      A = open();
      const lists = A.listsAhead('u1', 'p1');
      wait.spot.go(tags); wait.walls.go(null); wait.deck.no(e);
      ok(await lists.deck.then(() => false, (x) => x === e) && await lists.spot === tags, `the slab list, ${say}: the others open, and the screen hears that one is missing`);
      await tick();
      A.listsAhead('u1', 'p1');
      ok(calls.filter((c) => c === 'deck').length === 2, 'and the next opening asks for it again');
    }

    A = open(); wait.columns = deferred();
    const some = A.listsAhead('u1', 'p1');
    wait.columns.go({ questions: [], coming: true }); await some.columns; await tick();
    A.listsAhead('u1', 'p1');
    ok(calls.filter((c) => c === 'columns').length === 2 && calls.filter((c) => c === 'walls').length === 1, 'a list the server is still putting together is asked for again, and only that one');

    A = open(); A.spotAhead('u1', 'p1');
    ok(A.answersSent() === 0 && !A.answersWaiting() && await A.answersIn() === true, 'nothing answered yet');
    const one = deferred();
    A.sendAnswer(() => one.p).catch(() => {});
    A.spotAhead('u1', 'p1');
    ok(calls.filter((c) => c === 'spot').length === 2, 'after an answer the server is asked again');
    ok(A.answersSent() === 1 && A.answersWaiting(), 'an answer on its way is known to the page before this one');
    one.no(new Error('down'));
    ok(await A.answersIn() === false && !A.answersWaiting(), 'and so is that it was not saved');
    A.spotAhead('u1', 'p1');
    ok(calls.filter((c) => c === 'spot').length === 3, 'a list asked for while it was on its way is not trusted afterwards');

    const scr = code('app/projects/[id]/plan-questions.jsx');
    ok(/listsAhead\(who, projectId\)/.test(scr) && !/await planToolsAPI\.(deck|wall)Questions/.test(scr), 'the questions screen uses them; no list waits for another');
    // Every call that saves an answer, of any kind of question, stands inside a sendAnswer(...): in it, or in `send`, which deliver hands to it
    // (a size's own sender is only called from there).
    const body = (name, from = scr) => { const i = from.indexOf(name); return i < 0 ? '' : from.slice(i, from.indexOf('\n  }, [', i)); };
    const SAVES = /planToolsAPI\.\w*(Answer|AnswerMany|Missing)\(/g;
    const del = body('const deliver = '), size = body('const sendSize = ');
    const rest = scr.replace(del, '').replace(size, '').replace(/sendAnswer\(\(\) => [\s\S]*?\);\n/g, '');
    ok(['wall', 'column', 'layer', 'deck', 'spot'].every((k) => del.includes(`planToolsAPI.${k}Answer(`)) && /return sendAnswer\(\(\) => [^\n]*send\(now\(\)\)/.test(del)
      && (size.match(SAVES) || []).length === 1 && (scr.match(/sendSize\(/g) || []).length === 1 && !(rest.match(SAVES) || []).length, 'every answer goes through sendAnswer');
    ok(/if \(onItsWay\.current\) \{[^}]*await onItsWay\.current;\s*if \(passed\(\)\) return;/.test(scr) && /\.\.\.mine\.before \}/.test(scr) && /before: heldBy\(list\[at\]\)/.test(scr), 'a tap moves on at once; the next one waits until it is saved, so one answer at most can be lost; it comes back if it was not saved');
    ok(/Saving your answer\.\.\./.test(scr) && /addEventListener\('beforeunload'/.test(scr), 'an answer still on its way is said, and closing the page then asks first');
    ok(/if \(!q \|\| saving \|\| checking \|\| !settled\) return/.test(scr) && /const blind = checking \|\|/.test(scr), 'a question from the last visit, or one whose picture is not up, cannot be answered');
    ok(/settled = useSettled\(view\)/.test(scr) && /< SETTLE_MS/.test(scr), 'a double tap is one answer');
    ok(/if \(first && see !== 'floors'\)/.test(scr) && /setFailSaid/.test(scr), 'the finished floors and the server\'s own reason still open as they did');
  });

  await section('requests that do not need each other do not wait for each other', async () => {
    const p = code('app/project/[id].jsx');
    ok(/Promise\.all\(\[projectRead, readTags\(\), readDevices\(\), readWhatsapp\(\), readOnSite\(\)\]\)/.test(p), 'project page: five answers, one wait');
    ok(/setProjectState\('checking'\)/.test(p) && /Checking for changes/.test(p), 'its saved copy is shown first and says it is being checked');
    ok(['nfc', 'devices', 'onSite'].every((n) => new RegExp(`\\[${n}State, set\\w+\\] = useState\\('checking'\\)`).test(p)), 'a count nobody has answered yet is a dash, not a 0');
    ok(!/Loading project\.\.\./.test(p) && /waitBlock/.test(p) && /waitBlock/.test(code('app/projects/[id]/plan-questions.jsx')), 'a placeholder in the shape of the page, not a spinner');
    const l = code('app/logbooks/index.jsx');
    ok(/const reading = readProjectLogs\(projectId\);[\s\S]*await logbooksAPI\.syncLateArrivals/.test(l) && /late\.created && shown\.current\.job === projectId\) await readProjectLogs\(projectId\)/.test(l), 'logbooks: the logs do not wait for the late-arrival check, and are read again when it opened a correction');
    ok(/if \(shown\.current\.job !== projectId \|\| ask < shown\.current\.logs\) return/.test(l), 'and logs that come after another job was chosen are not shown under it (run in cpHomeOneJob.test.cjs, with one opening asking once)');
  });

  await section('what the first screen downloads', async () => {
    const plugin = require(path.join(ROOT, 'scripts/babel/one-icon-at-a-time.cjs'));
    const out = (src) => babel.transformSync(src, { plugins: [plugin], configFile: false, babelrc: false }).code;
    const one = out("import { X, AlertTriangle as Warn } from 'lucide-react-native';");
    ok(/import X from "lucide-react-native\/dist\/esm\/icons\/x\.js"/.test(one) && /import Warn from ".*\/triangle-alert\.js"/.test(one) && !/'lucide-react-native'|"lucide-react-native"/.test(one),
      'an icon is imported from its own file, old names too');
    ok(/import \{ NotAnIcon \} from ['"]lucide-react-native['"]/.test(out("import { NotAnIcon } from 'lucide-react-native';")), 'a name the library does not list is left as written');
    ok(/one-icon-at-a-time/.test(read('babel.config.js')), 'the build uses it');
    const used = new Set();
    const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).forEach((e) => {
      const f = path.join(d, e.name);
      if (e.isDirectory()) walk(f);
      else if (/\.jsx?$/.test(e.name) && !/\.test\./.test(e.name)) {
        for (const m of fs.readFileSync(f, 'utf8').matchAll(/import \{([^}]*)\} from 'lucide-react-native'/g)) m[1].split(',').map((x) => x.trim().split(/\s+as\s+/)[0]).filter(Boolean).forEach((n) => used.add(n));
      }
    });
    walk(path.join(ROOT, 'src')); walk(path.join(ROOT, 'app'));
    const packages = [path.join(ROOT, 'node_modules'), ...(process.env.NODE_PATH || '').split(path.delimiter).filter(Boolean)];
    const missing = [...used].filter((n) => { const f = plugin.iconFiles().get(n); return !f || !packages.some((d) => fs.existsSync(path.join(d, f))); });
    ok(used.size > 50 && missing.length === 0, `every one of the ${used.size} icons the app names has its own file (${missing.join(', ') || 'none missing'})`);
    ok(!/from ['"][^'"]*lib\/sentry['"]/.test(code('app/_layout.jsx') + code('src/context/AuthContext.js')), 'the error reporter is not imported by the first screen');
  });

  await section('the error reporter comes later and loses nothing', async () => {
    const seen = []; const timers = []; const heard = {};
    const load = deferred();
    const src = babel.transformSync(read('src/lib/sentryLazy.js').replace("import('./sentry')", '__load()'), {
      configFile: false, babelrc: false, plugins: [require.resolve('@babel/plugin-transform-modules-commonjs')] }).code;
    const M = {};
    const win = { addEventListener: (n, f) => { heard[n] = f; }, removeEventListener: (n) => { delete heard[n]; } };
    // eslint-disable-next-line no-new-func
    new Function('exports', '__load', 'process', 'window', 'setTimeout', src)(M, () => load.p, { env: { EXPO_PUBLIC_SENTRY_DSN: 'https://k@o/1' } }, win, (f) => timers.push(f));
    ok(M.initSentry() === true && timers.length === 1, 'it is started, and nothing is fetched yet');
    M.setSentryUser({ id: 'u1' });
    M.captureException(new Error('one'), { where: 'x' });
    heard.error({ error: new Error('two') });
    heard.unhandledrejection({ reason: new Error('three') });
    load.go({ initSentry: () => true, setSentryUser: (u) => seen.push(`user ${u.id}`), clearSentryUser: () => seen.push('out'), captureException: (e) => seen.push(e.message) });
    await tick();
    ok(seen.join() === 'user u1,one,two,three', `errors from before it was there are handed over, in order, with the user (${seen.join()})`);
    ok(!heard.error && !heard.unhandledrejection, 'and it listens for itself from then on: nothing is reported twice');
    M.captureException(new Error('four'));
    ok(seen[seen.length - 1] === 'four', 'later ones go straight through');
  });

  await section('the page before the app', async () => {
    const html = read('public/index.html');
    ok(html.includes('%WEB_TITLE%') && html.includes('%LANG_ISO_CODE%') && /<div id="root">/.test(html), 'it is still Expo\'s template');
    ok(/get\('blueview_token'\)/.test(html) && /textContent = t/.test(html) && !/innerHTML/.test(html), 'the job\'s name only for somebody signed in, as text');
    const v = JSON.parse(read('vercel.json'));
    const long = (v.headers || []).filter((h) => h.headers.some((x) => /immutable/.test(x.value))).map((h) => h.source);
    ok(long.length === 2 && long.every((s) => /^\/(_expo\/static|assets)\//.test(s)), 'files named after their content are kept by the browser; the page itself is not');
    ok(!v.rewrites.some((r) => r.destination === '/index.html' && r.source === '/:path*'), 'a missing script is a 404, never the page in its place');
  });

  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
