// A SIGNED LOG SENT AS THE SESSION ENDS IS QUEUED, NOT "REFUSED". The logbook
// forms each decided what a refusal is, and counted a 401: the log was then not
// queued, while the sign-in screen promised it would send. One rule, isRefusal.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');

const dir = path.join(__dirname, '..', '..', 'app', 'logbooks');
let failed = 0; let forms = 0;
const ok = (c, l) => { console.log(`  ${c ? 'PASS' : 'FAIL'}  ${l}`); if (!c) failed += 1; };

for (const f of fs.readdirSync(dir).filter((n) => n.endsWith('.jsx'))) {
  const src = fs.readFileSync(path.join(dir, f), 'utf8');
  ok(!/status >= 400 && status < 500/.test(src), `${f} has no rule of its own for a refusal`);
  if (/isRefusal\((push|freeze)Err\)/.test(src)) {
    forms += 1;
    ok(/import \{[^}]*\bisRefusal\b[^}]*\} from '[^']*offlineState'/.test(src), `${f} imports the one it uses`);
  }
}
ok(forms >= 11, `the forms were found (${forms})`);

const { isRefusal } = loadEsm('src/utils/offlineState.js', { stubs: {}, globals: {} });
const err = (status) => ({ response: { status, data: {} } });
ok(!isRefusal(err(401)) && !isRefusal(err(503)) && !isRefusal(new Error('Network Error')), 'an ended session, a failure and silence are not refusals');
ok(isRefusal(err(400)) && isRefusal(err(409)) && isRefusal(err(423)), 'a judgement of the log still is');
process.exit(failed ? 1 : 0);
