// Run: node src/utils/browserOnline.test.cjs
// Back online is noticed even in a browser whose `navigator.connection` never says so.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const { onBrowserOnline } = loadEsm('src/utils/browserOnline.js');
let pass = 0, fail = 0;
function ok(cond, label) { if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); } }
const browser = () => { const on = {}; return { document: {}, on, addEventListener: (t, f) => { (on[t] = on[t] || []).push(f); }, removeEventListener: (t, f) => { on[t] = (on[t] || []).filter((g) => g !== f); }, say: (t) => (on[t] || []).forEach((f) => f()) }; };
(async () => {
  const w = browser(); let asked = 0;
  const stop = onBrowserOnline(() => { asked++; }, w);
  w.say('offline'); await null; await null;
  ok(asked === 1, 'gone: asked again');
  w.say('online'); await null; await null;
  ok(asked === 2, 'back: asked again');
  stop(); w.say('online'); await null; await null;
  ok(asked === 2, 'nothing after the screen is closed');
  const x = browser(); onBrowserOnline(() => Promise.reject(new Error('no')), x); x.say('online'); await new Promise((r) => { setTimeout(r, 5); });
  ok(true, 'a question that fails breaks nothing');
  ok(typeof onBrowserOnline(() => {}, null) === 'function' && typeof onBrowserOnline(() => {}, {}) === 'function', 'a phone has no such window: nothing is done');
  const hook = fs.readFileSync(path.join(__dirname, '..', 'hooks', 'useNetworkStatus.js'), 'utf8');
  ok(/onBrowserOnline\(\(\) => NetInfo\.refresh\(\)\)/.test(hook) && /unhear\(\); unsubscribe\(\);/.test(hook), 'the app listens, and stops listening');
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
