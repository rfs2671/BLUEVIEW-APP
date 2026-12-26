/**
 * NO SIGNAL IS NOT AN ANSWER, and "not now" is not "no".
 *
 * The errors here are made by the axios this app ships, over a phone's request
 * that fails: written by hand they had no `response`, and that is not what a
 * dead radio gives. It gives the request itself there, with status 0.
 *
 * Run:  node src/utils/offlineState.test.cjs
 */
const { loadEsm } = require('./esmHarness.cjs');
const M = loadEsm('src/utils/offlineState.js');

let passed = 0; let failed = 0;
function ok(cond, label) {
  if (cond) { passed += 1; } else { failed += 1; console.log(`  FAIL ${label}`); }
}

const sent = async (how, status) => {
  class XMLHttpRequest {
    constructor() { this.readyState = 0; this.status = 0; this.upload = {}; this.onloadend = null; }
    open() {}
    setRequestHeader() {}
    getAllResponseHeaders() { return ''; }
    abort() {}
    send() { setTimeout(() => { this.readyState = 4; this.status = status || 0; this[how](); }, 0); }
  }
  global.XMLHttpRequest = XMLHttpRequest;
  const xhr = require('axios/lib/adapters/xhr');
  const config = { ...require('axios').defaults, adapter: undefined, url: 'http://127.0.0.1/x', method: 'get', headers: {}, timeout: 5 };
  return xhr(config).then(() => null, (e) => e);
};

(async () => {
  for (const how of ['onerror', 'ontimeout']) {
    const e = await sent(how);
    ok(e && M.isOfflineError(e), `${how}: no signal`);
    ok(!M.isRefusal(e) && !M.isNotNow(e), `${how}: nobody said no`);
  }
  for (const status of [400, 403, 404, 409, 422, 423]) {
    const e = await sent('onloadend', status);
    ok(e?.response?.status === status && M.isRefusal(e) && !M.isNotNow(e) && !M.isOfflineError(e), `${status}: no`);
  }
  for (const status of [401, 408, 429]) {
    const e = await sent('onloadend', status);
    ok(M.isNotNow(e) && !M.isRefusal(e) && !M.isOfflineError(e), `${status}: not now`);
  }
  for (const status of [500, 502, 503]) {
    const e = await sent('onloadend', status);
    ok(!M.isNotNow(e) && !M.isRefusal(e) && !M.isOfflineError(e), `${status}: the server failed`);
  }
  for (const e of [undefined, null, new Error('x')]) {
    ok(!M.isNotNow(e) && !M.isRefusal(e) && !M.isOfflineError(e), 'no request, no verdict');
  }
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
})();
