/**
 * ONE BROWSER, TWO TABS, TWO PEOPLE. 2026-12-24: the first person signed out in one tab and somebody of another company
 * signed in there. The other tab went on showing the first person's job under his name, sent everything as the second
 * one, and opened the whole 3D building from memory. All tabs of a browser share one sign-in, so a tab whose person is no
 * longer the one signed in must stop being his.
 *
 * Run:  node src/utils/otherTabs.test.cjs
 */
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');

let pass = 0; let fail = 0;
const ok = (c, m) => { if (c) { pass += 1; console.log('  PASS ', m); } else { fail += 1; console.log('  FAIL ', m); } };
const b64 = (o) => Buffer.from(JSON.stringify(o)).toString('base64url');
const token = (sub, more = {}) => `${b64({ alg: 'HS256' })}.${b64({ sub, exp: Date.now() / 1000 + 9999, ...more })}.sig`;

const page = (user, stored) => {
  const on = {}; const said = [];
  const add = (t, f) => { (on[t] = on[t] || []).push(f); };
  const drop = (t, f) => { on[t] = (on[t] || []).filter((x) => x !== f); };
  const store = { blueview_token: stored };
  global.window = { addEventListener: add, removeEventListener: drop, localStorage: { getItem: (k) => (k in store ? store[k] : null) } };
  global.document = { addEventListener: add, removeEventListener: drop, hidden: false };
  const stop = loadEsm('src/utils/otherTabs.js').watchOtherTabs(() => user, () => said.push('left'));
  return { store, said, stop, on, tell: (type, e = {}) => (on[type] || []).forEach((f) => f({ type, ...e })) };
};

const anna = { id: 'anna' };
let p = page(anna, token('anna'));
p.tell('storage', { key: 'blueview_token' }); p.tell('visibilitychange'); p.tell('pageshow');
ok(!p.said.length, 'nothing changed: nothing happens');
p.store.blueview_token = token('anna', { exp: Date.now() / 1000 + 99999 }); p.tell('storage', { key: 'blueview_token' });
ok(!p.said.length, 'her session was renewed in the other tab: still hers');
p.store.blueview_token = null; p.tell('storage', { key: 'blueview_token' });
ok(p.said.length === 1, 'she signed out in the other tab');
p = page(anna, token('anna')); p.store.blueview_token = token('ben'); p.tell('storage', { key: 'blueview_token' });
ok(p.said.length === 1, 'somebody else signed in there');
p = page(anna, token('anna')); p.store.blueview_token = null; p.tell('storage', { key: null });
ok(p.said.length === 1, 'everything was cleared at once');
p = page(anna, token('anna')); p.store.blueview_token = token('ben'); p.tell('storage', { key: 'theme' });
ok(!p.said.length, 'another key says nothing about who is signed in');
p.tell('visibilitychange');
ok(p.said.length === 1, 'a tab that slept through it finds out when it is looked at');
p = page(anna, token('anna')); p.store.blueview_token = token('ben'); p.tell('pageshow');
ok(p.said.length === 1, 'and so does a page the browser had put away and brings back');
p = page(null, token('ben')); p.tell('storage', { key: 'blueview_token' });
ok(!p.said.length, 'nobody is signed in here (the sign-in page): nothing to leave');
p = page({ id: 'x', site_mode: true }, token('gate', { site_mode: true })); p.tell('visibilitychange');
ok(!p.said.length, 'a gate tablet stays on its own token');
p.store.blueview_token = token('ben'); p.tell('visibilitychange');
ok(p.said.length === 1, 'but not on a person\'s');
p = page(anna, token('anna')); p.stop();
ok(Object.values(p.on).every((l) => !l.length), 'it can be stopped');
delete global.window; delete global.document;
ok(typeof loadEsm('src/utils/otherTabs.js').watchOtherTabs(() => anna, () => {}) === 'function', 'the phone app has no tabs');

const ctx = fs.readFileSync(path.join(__dirname, '..', 'context', 'AuthContext.js'), 'utf8').replace(/\/\/.*$/gm, '');
ok(/watchOtherTabs\(\(\) => userRef\.current, \(\) => \{[^}]*endCheck\(\);[^}]*setUser\(null\);[^}]*setIsAuthenticated\(false\);[\s\S]{0,300}?window\.location\.replace\('\/'\)/.test(ctx), 'the page then shows nobody\'s work, and the app starts again as whoever is signed in: nothing the old page held stays in memory');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
