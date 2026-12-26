/**
 * BACK ALWAYS GOES SOMEWHERE, AND EVERY ADDRESS IS A REAL SCREEN.
 *
 * 2026-12-24: "Back" on Takeoff & Model went to /projects/<id>, which is no screen (the job is /project/<id>), and a
 * person who had opened the page from a link got a black "Unmatched Route" page. Fifty other Back buttons did nothing at
 * all there: router.back() with no page before this one is a dead tap. So both are read from the code, everywhere:
 * nobody calls router.back() by himself, and every address the app goes to is one of the files in app/.
 *
 * Run:  node src/utils/goBack.test.cjs
 */
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');

let pass = 0; let fail = 0;
const ok = (c, m) => { if (c) { pass += 1; console.log('  PASS ', m); } else { fail += 1; console.log('  FAIL ', m); } };
const ROOT = path.join(__dirname, '..', '..');
const walk = (d) => fs.readdirSync(path.join(ROOT, d), { withFileTypes: true })
  .flatMap((e) => (e.isDirectory() ? walk(`${d}/${e.name}`) : /\.(jsx?|tsx?)$/.test(e.name) ? [`${d}/${e.name}`] : []));
const code = (f) => fs.readFileSync(path.join(ROOT, f), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:])\/\/.*$/gm, '$1');
const files = [...walk('app'), ...walk('src')];

// ── the screens there are ────────────────────────────────────────────────────
const screens = walk('app').map((f) => f.slice(4).replace(/\.(jsx?|tsx?)$/, ''))
  .filter((f) => !/(^|\/)(_layout|\+[^/]+)$/.test(f))
  .map((f) => f.replace(/(^|\/)index$/, '').split('/').filter((s) => s && !/^\(.*\)$/.test(s)));
const isScreen = (address) => {
  const at = address.split(/[?#]/)[0].split('/').filter(Boolean);
  return screens.some((s) => s.length === at.length && s.every((part, i) => part === at[i] || at[i] === 'X' || /^\[.+\]$/.test(part)));
};
ok(isScreen('/') && isScreen('/project/X') && isScreen('/projects/X/plan-tools') && isScreen('/logbooks'), 'real screens are known');
ok(!isScreen('/projects/X') && !isScreen('/nothing'), 'and /projects/<id> is not one');

// 'x' | "x" | `/a/${b}/c`: a part that is filled in later is X; one glued to the end of a word (a query) ends the address
const addressIn = (s) => { const m = /^(['"`])(\/(?!\/)[^'"`]*)/.exec(s); return m ? m[2].replace(/\/\$\{[^}]*\}/g, '/X').split('${')[0] : null; };
ok(addressIn('`/projects/${p._id || p.id}/files`') === '/projects/X/files' && addressIn("`/projects/${id}/plan-questions${see ? `?see=${see}` : ''}`") === '/projects/X/plan-questions'
  && addressIn('home') === null, 'addresses are read from the code');

// ── every address the app goes to ────────────────────────────────────────────
const gone = [];
let addresses = 0;
for (const f of files) {
  for (const m of code(f).matchAll(/(?:router\.(?:push|replace|navigate|dismissTo)\(|backOr\(router,\s*|\bhref=\{?|pathname:\s*)\s*(['"`][^\n]*)/g)) {
    const a = addressIn(m[1]);
    if (a) { addresses += 1; if (!isScreen(a)) gone.push(`${f}: ${a}`); }
  }
}
ok(addresses > 100 && !gone.length, `every address is a real screen (${addresses} read)${gone.length ? `: ${gone.join(', ')}` : ''}`);

// ── every Back ───────────────────────────────────────────────────────────────
const dead = files.filter((f) => f !== 'src/utils/goBack.js' && /\b(router|navigation)\.(back|goBack|canGoBack)\b/.test(code(f)));
ok(!dead.length, `no Back that does nothing on a page opened from a link${dead.length ? `: ${dead.join(', ')}` : ''}`);
const nameless = files.filter((f) => f !== 'src/utils/goBack.js').flatMap((f) => [...code(f).matchAll(/\bbackOr\(router,?\s*([^\n]*)/g)].filter((m) => !addressIn(m[1])).map((m) => `${f}: ${m[1].slice(0, 40)}`));
ok(!nameless.length, `each says where it goes then${nameless.length ? `: ${nameless.join(', ')}` : ''}`);
ok(files.every((f) => f === 'src/utils/goBack.js' || !/\bbackOr\(router/.test(code(f)) || /import \{ backOr \} from '[./]+(?:src\/)?utils\/goBack'/.test(code(f))), 'and has the means to');

const tap = (can) => { const did = []; loadEsm('src/utils/goBack.js').backOr({ canGoBack: () => can, back: () => did.push('back'), replace: (h) => did.push(h) }, '/project/1'); return did.join(); };
ok(tap(true) === 'back', 'there is a page before this one: back to it');
ok(tap(false) === '/project/1', 'there is none: the page this one belongs to');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
