/* eslint-disable */
// The 3D building inside the phone app: the address, what may open there, and the sign-in that is never written down.
const fs = require('fs'); const path = require('path'); const vm = require('vm');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
let pass = 0; let fail = 0;
const ok = (c, m) => { if (c) { pass += 1; console.log(`  PASS  ${m}`); } else { fail += 1; console.log(`  FAIL  ${m}`); } };
const asCjs = (src) => src.replace(/^import .*$/gm, '').replace(/export const (\w+)/g, 'const $1 = exports.$1').replace(/export function (\w+)/g, 'exports.$1 = $1; function $1');
const load = (p, env = {}) => { const m = {}; vm.runInNewContext(asCjs(read(p)), { exports: m, process: { env }, encodeURIComponent, JSON, String, Object, Map, Array, ...env.globals }); return m; };

const B = load('src/utils/buildingInApp.js');
const TOKEN = 'aaa.b</script>b.ccc';
const url = B.buildingUrl('p1', { set: 'filed', level: 'FLOOR_2' });
ok(url === 'https://app.levelog.com/projects/p1/plan-tools?only=3d&set=filed&floor=FLOOR_2', 'the address names the job, the set and the floor');
ok(B.buildingUrl('p1') === 'https://app.levelog.com/projects/p1/plan-tools?only=3d', 'and only what is known');
ok(B.isOurs(url) && B.isOurs('https://app.levelog.com'), 'our own pages open');
for (const u of ['https://app.levelog.com.evil.example/x', 'https://app.levelog.comx', 'http://app.levelog.com/', 'https://evil.example/https://app.levelog.com/', 'https://app.levelog.com@evil.example/', 'javascript:alert(1)', '', null])
  ok(!B.isOurs(u), `not ours: ${u}`);
ok(B.isSignIn('https://app.levelog.com/login?x=1') && !B.isSignIn(url) && !B.isSignIn('https://evil.example/login'), 'the sign-in page is known when it comes');
ok(load('src/utils/buildingInApp.js', { EXPO_PUBLIC_WEB_APP_URL: 'https://other.levelog.com/' }).WEB_ORIGIN === 'https://other.levelog.com', 'another address can be set');
ok(load('src/utils/buildingInApp.js', { EXPO_PUBLIC_WEB_APP_URL: 'http://plain.example' }).WEB_ORIGIN === 'https://app.levelog.com', 'never one that is not https');

// the script, run in a page
const page = (origin, top) => {
  const disk = { other: 'kept' };
  function Storage() {}
  Storage.prototype.getItem = (k) => (k in disk ? disk[k] : null); Storage.prototype.setItem = (k, v) => { disk[k] = String(v); }; Storage.prototype.removeItem = (k) => { delete disk[k]; };
  const w = { Storage, Object, String, Map, Array, location: { origin } }; w.window = w; w.top = top === undefined ? w : top; w.localStorage = new Storage();
  return { w, disk };
};
const script = B.startScript({ token: TOKEN, user: { name: 'Ann </script>' }, dark: false });
ok(!script.includes('</script'), 'nothing in the sign-in can end the script');
{ const { w, disk } = page('https://app.levelog.com'); vm.runInNewContext(script, w);
  ok(w.localStorage.getItem('blueview_token') === TOKEN && w.localStorage.getItem('blueview_theme') === 'light', 'the page finds the person signed in, in the app\'s colours');
  w.localStorage.setItem('blueview_token', 'new'); w.localStorage.setItem('x', '1');
  ok(w.localStorage.getItem('blueview_token') === 'new' && !JSON.stringify(disk).includes('new') && !JSON.stringify(disk).includes('aaa'), 'the sign-in is never written into the web view, a renewed one neither');
  ok(JSON.parse(w.localStorage.getItem('blueview_user')).name === 'Ann </script>', 'the account comes with it: a sign-in alone is nobody');
  ok(w.localStorage.length === 4 && w.localStorage.key(3) === 'x', 'and it can be counted like any storage');
  w.localStorage.removeItem('blueview_token');
  ok(w.localStorage.getItem('blueview_token') === null && w.localStorage.getItem('other') === null && JSON.stringify(disk) === '{"other":"kept"}', 'nothing at all is written down, and nothing older is read'); }
for (const [o, t, m] of [['https://evil.example', undefined, 'another address'], ['https://app.levelog.com', {}, 'a frame inside another page']]) {
  const { w } = page(o, t); vm.runInNewContext(script, w);
  ok(w.localStorage.getItem('blueview_token') === null && !w.__levelogInApp, `${m} is given nothing`); }

// Android can run the first script late: the page asks, and starts only when it was answered.
{ const said = []; let tick = null; const { w } = page('https://app.levelog.com'); w.location.search = '?only=3d&set=filed';
  w.ReactNativeWebView = { postMessage: (m) => said.push(JSON.parse(m).type) };
  const m = load('src/utils/buildingInApp.js', { globals: { window: w, setInterval: (f) => { tick = f; return 1; }, clearInterval: () => { tick = null; } } });
  let started = 0;
  ok(m.waitsForSignIn() === true, 'in the app with no sign-in yet, the page waits');
  m.askForSignIn(() => { started += 1; }); tick();
  ok(started === 0 && said.length === 2 && said[0] === m.NEEDS_SIGN_IN, 'it keeps asking, and does not start');
  vm.runInNewContext(script, w); tick();
  ok(started === 1 && tick === null && m.waitsForSignIn() === false && w.localStorage.getItem('blueview_token') === TOKEN, 'answered: it starts once, signed in');
  delete w.__levelogInApp; w.location.search = '?set=filed'; ok(!m.waitsForSignIn(), 'another page never waits');
  w.location.search = '?only=3d'; delete w.ReactNativeWebView; ok(!m.waitsForSignIn(), 'a browser never waits'); }

// 2026-12-27: it named www.levelog.com, which answers with a redirect: the building opened in the phone's browser instead. One address, everywhere.
for (const f of ['../.github/workflows/postdeploy-web-check.yml', 'src/viewer/SheetWebViewPane.native.jsx']) ok(read(f).includes(B.WEB_ORIGIN), `the address the release is checked at: ${f}`);
ok(/insideApp\(\)/.test(read('src/hooks/useIsDesktop.js')), 'a tablet as wide as a laptop still gets the building alone');

const viewer = read('src/components/ModelViewer.jsx');
ok(!/token=|Bearer/.test(viewer) && /injectedJavaScriptBeforeContentLoaded=\{before\}/.test(viewer), 'the sign-in is handed over in memory, never in the address');
ok(/onShouldStartLoadWithRequest=\{may\}/.test(viewer) && /isOurs\(r\.url\)/.test(viewer), 'only our own address opens in the app');
ok(/m\.type === NEEDS_SIGN_IN/.test(viewer) && /!isOurs\(e\.nativeEvent\.url\)/.test(viewer), 'the app answers its own page only');
ok(/SLOW_MS/.test(viewer) && /setState\('failed'\)/.test(viewer) && /onRenderProcessGone=\{fail\}/.test(viewer), 'a page that never comes, or dies, is said');

// Words beside something else on a real phone: the job's name was a strip one letter wide (2026-12-27).
const wide = (os) => { const m = {}; vm.runInNewContext(asCjs(read('src/styles/wordWidth.js')), { exports: m, Platform: { OS: os }, softWords: (x) => x, Math, String }); return m; };
for (const os of ['ios', 'android']) for (const basis of [150, 220, 260]) {
  const c = wide(os).wordColumn(basis);
  ok(typeof c.minWidth === 'number' && c.minWidth >= 140 && c.minWidth <= Math.min(basis, 170), `${os}: a column of ${basis} keeps a width in points (${c.minWidth})`); }
ok(wide('web').wordColumn(150).minWidth === 'min-content', 'a browser asks for the longest word');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
