/**
 * "COULD NOT CHECK" GOES AWAY BY ITSELF. 2026-12-24: the line came back and the Log Books screen went on saying "Could not
 * check. Tap to try again." until somebody tapped it. It asks again when the line returns, when the page is looked at
 * again, and now and then while it says so.
 *
 * Run:  node src/utils/askAgain.test.cjs
 */
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
let pass = 0; let fail = 0;
const ok = (c, m) => { if (c) { pass += 1; console.log('  PASS ', m); } else { fail += 1; console.log('  FAIL ', m); } };

const use = (on) => {
  const w = { asked: 0, net: null, app: null, every: null, off: 0 };
  let stop = null;
  const stubs = {
    react: { useEffect: (f) => { stop = f(); }, useRef: (v) => ({ current: v }) },
    'react-native': { AppState: { addEventListener: (_t, f) => { w.app = f; return { remove: () => { w.off += 1; } }; } } },
    '@react-native-community/netinfo': { __esModule: true, default: { addEventListener: (f) => { w.net = f; return () => { w.off += 1; }; } } },
  };
  const globals = { setInterval: (f, ms) => { w.every = { f, ms }; return 1; }, clearInterval: () => { w.off += 1; } };
  loadEsm('src/hooks/useAskAgain.js', { stubs, globals }).useAskAgain(on, () => { w.asked += 1; });
  w.stop = () => stop && stop();
  return w;
};
try {
  let w = use(true);
  w.net({ isConnected: true }); ok(w.asked === 0, 'the line is up and was up: nothing new to ask');
  w.net({ isConnected: false }); ok(w.asked === 0, 'the line went');
  w.net({ isConnected: true, isInternetReachable: false }); ok(w.asked === 0, 'connected to a wall: not back yet');
  w.net({ isConnected: true, isInternetReachable: true }); ok(w.asked === 1, 'the line is back: it asks');
  w.net({ isConnected: true, isInternetReachable: true }); ok(w.asked === 1, 'once');
  w.app('background'); ok(w.asked === 1, 'put away'); w.app('active'); ok(w.asked === 2, 'looked at again: it asks');
  ok(w.every.ms >= 10000 && w.every.ms <= 60000, 'and now and then, when it was the server and not the line'); w.every.f(); ok(w.asked === 3, 'like that');
  w.stop(); ok(w.off === 3, 'and stops with the screen');
  w = use(false); ok(!w.net && !w.app && !w.every, 'nothing is wrong: nothing is asked');
} catch (e) { ok(false, String(e.message).slice(0, 80)); }

const home = fs.readFileSync(path.join(__dirname, '..', '..', 'app', 'logbooks', 'index.jsx'), 'utf8');
ok(/useAskAgain\(notChecked === true, \(\) => readAgain\(\)\)/.test(home), 'the Log Books screen does');
const row = home.slice(home.indexOf('gapsOldestFirst.map('), home.indexOf('OLDER SERVER FALLBACK'));
ok(!/numberOfLines/.test(row), 'and the name of a log to sign is never cut ("Pre-...", "Dail...") on a small phone');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
