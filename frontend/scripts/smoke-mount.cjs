#!/usr/bin/env node
/**
 * MOUNT SMOKE TEST — loads real routes against the production web build and
 * fails on any console error or error-boundary render.
 *
 * WHY THIS EXISTS
 * Four shared components (IconPod, SiteNav, ToastProvider, FloatingNav) were
 * converted to per-render theming but each kept a reference to a `styles`
 * const that no longer existed. Every gate was green:
 *   - the frozen-theme-ref grep passed (the refs WERE rewired)
 *   - the wiring checker passed (it scanned to EOF and swallowed the last
 *     component in each file)
 *   - the backend suite passed (irrelevant)
 *   - the frontend suite passed (it parses source, it does not MOUNT)
 * and the app still crashed to "Something went wrong · styles is not defined"
 * on first paint. Nothing in CI executes a component. This does.
 *
 * It is deliberately cheap and dumb: no assertions about appearance, no
 * snapshots to rot. One question per route — did it mount without throwing.
 *
 * USAGE
 *   npx expo export --platform web --output-dir dist
 *   node scripts/smoke-mount.cjs --dist dist
 *
 * Requires playwright-core and a Chromium binary. See --help for env vars.
 * Exits 1 on the first route that errors, 0 if every route mounts clean.
 */
const http = require('http');
const https = require('https');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync } = require('child_process');

function arg(name, fallback) {
  const i = process.argv.indexOf(`--${name}`);
  return i > -1 && process.argv[i + 1] ? process.argv[i + 1] : fallback;
}
if (process.argv.includes('--help')) {
  console.log(`smoke-mount — mount every route, fail on console errors.

  --dist <dir>     production export dir (default: dist)
  --port <n>       static server port (default: 5810)
  --theme <t>      light | dark | both (default: both)
  PW_CORE          path to playwright-core (default: resolve 'playwright-core')
  CHROME           path to a Chromium executable (default: playwright default)`);
  process.exit(0);
}

const DIST = path.resolve(arg('dist', 'dist'));
const PORT = Number(arg('port', 5810));
const ONLY_ROUTE = arg('only', null);   // local debugging: run just the routes containing this text (CI passes nothing)
const THEMES = arg('theme', 'both') === 'both' ? ['light', 'dark'] : [arg('theme', 'both')];

// ── A GATE THAT CANNOT SEE ITS SUBJECT MUST SAY SO ───────────────────────────
//
// `npx expo export` run from a path with a DOT-DIRECTORY ANCESTOR silently
// emits a ROUTELESS bundle — 986 kB instead of 6.38 MB — because a leading dot
// in an ancestor segment defeats expo-router's route discovery. Nothing errors.
// The export succeeds, `dist/index.html` exists, and this job then mounts 78
// routes that are all "No routes found".
//
// IT FAILS CLOSED, and that was checked rather than assumed: ROUTES is a fixed
// list, every entry fails, and the verdict at the bottom exits 1. So the number
// was never a false green. It was a SIX-MINUTE RUN THAT PROVED NOTHING, which
// on this repo is the whole agent-worktree path — `.claude/worktrees/…` — and
// this is the only gate that executes a screen.
//
// SO: REFUSE, rather than produce a number. A run that cannot see its subject
// should not report on it, in either direction. The same rule the
// no-preflight guard at the bottom of this file already follows.
//
// Checked against the EXPORT's own tree, not just cwd: `--dist` may point
// somewhere clean while the app directory that was exported is not.
function dotDirAncestor(p) {
  const parts = path.resolve(p).split(/[\\/]+/);
  // Skip the root ("C:" or ""), and ignore "." / ".." which are navigation
  // rather than a real directory name.
  return parts.slice(1).find((seg) => seg.startsWith('.') && seg !== '.' && seg !== '..') || null;
}
for (const [label, target] of [['the working directory', process.cwd()], ['--dist', DIST]]) {
  const bad = dotDirAncestor(target);
  if (!bad) continue;
  console.error(
    `\n✗ REFUSING TO RUN: ${label} sits under a dot-directory ("${bad}").\n`
    + `    ${path.resolve(target)}\n\n`
    + '  expo export emits a ROUTELESS bundle from such a path and every route\n'
    + '  mount then fails for a reason that has nothing to do with your change.\n'
    + '  This is the only gate that executes a screen; a number from here would\n'
    + '  be six minutes spent proving nothing.\n\n'
    + '  Copy the tree to a path with no dot-directory ancestor and run it there,\n'
    + '  or let CI run it — CI checks out to a clean path and is unaffected.\n',
  );
  process.exit(1);
}

// ── THE API IS A REAL ORIGIN, NOT AN INTERCEPTED ONE ─────────────────────
//
// This job used to answer every API call with `page.route(...).fulfill()` and
// a header block containing `Access-Control-Allow-Headers: '*'`. It had an
// `if (method === 'OPTIONS')` branch, so it read as though it covered CORS.
//
// IT NEVER RAN. Playwright's route interception short-circuits BEFORE the
// browser issues a preflight: with interception on, the handler is asked for
// GET and the preflight does not happen at all. Measured, not assumed --
// handler saw ["GET"], the origin server saw []; with interception off the
// same page produced ["OPTIONS /api/probe", "GET /api/probe"]. The OPTIONS
// branch was dead code from the day it was written, and the '*' in it was
// never sent to anything.
//
// That is what cost seven days. X-Client-Version shipped on every request from
// 2026-08-28 and was missing from allow_headers, so the real server answered
// `400 Disallowed CORS headers` and Chrome refused to send the request at all
// -- every endpoint, including auth/login. Native sends no Origin and gets no
// preflight; /api/version is a simple GET and needs none; the post-deploy
// login check speaks urllib. This job is the only thing in CI that runs the
// real web bundle in a real browser, and it had removed the browser's CORS
// machinery from the picture entirely. It reported 37/37 clean while the web
// app could not sign in.
//
// So the stub is now a REAL HTTPS ORIGIN. Chromium resolves the hostname the
// production bundle is built against to a local server
// (--host-resolver-rules), which answers preflights from server.py's OWN
// allow_headers list. The browser does real CORS against it: a header the real
// server would refuse is refused here, the request is blocked, and the console
// error that follows is already a mount failure to this job.
const REPO = path.join(__dirname, '..', '..');
const SERVER_PY = path.join(REPO, 'backend', 'server.py');
const API_HOST = 'api.levelog.com';
const API_PORT = Number(arg('api-port', 5899));

function serverAllowHeaders() {
  const src = fs.readFileSync(SERVER_PY, 'utf8');
  // TWO SPELLINGS, because this change introduced the second one and the
  // resolver only knew the first — so the branch broke its own gate.
  //
  //   allow_headers=["Authorization", ...]      the original inline list
  //   allow_headers=CORS_ALLOW_HEADERS          a named constant, now that the
  //                                             refusal counter reports the
  //                                             same list back over the wire
  //
  // Resolving the NAME rather than accepting either shape blindly keeps the
  // guarantee this function exists for: the browser is preflighted against the
  // list the middleware actually receives, not against a copy of it.
  let block = src.match(/allow_headers=\[([^\]]*)\]/);
  if (!block) {
    const named = src.match(/allow_headers=([A-Z][A-Z0-9_]*)/);
    if (named) {
      block = src.match(
        new RegExp(`^${named[1]}\\s*=\\s*\\[([^\\]]*)\\]`, 'm'),
      );
      if (!block) {
        throw new Error(
          `allow_headers=${named[1]} but no \`${named[1]} = [...]\` definition ` +
          `found in ${SERVER_PY}`,
        );
      }
    }
  }
  if (!block) throw new Error(`no allow_headers=[...] found in ${SERVER_PY}`);
  // Entries are string literals or module constants (CLIENT_REQUEST_ID_HEADER,
  // CLIENT_VERSION_HEADER). Resolve the constants out of the same file.
  const consts = {};
  for (const m of src.matchAll(/^([A-Z][A-Z0-9_]*)\s*=\s*["']([A-Za-z0-9-]+)["']/gm)) consts[m[1]] = m[2];
  const names = [];
  for (const raw of block[1].split(',')) {
    const tok = raw.replace(/#.*$/, '').trim();
    if (!tok) continue;
    const lit = tok.match(/^["']([A-Za-z0-9-]+)["']$/);
    if (lit) { names.push(lit[1]); continue; }
    if (consts[tok]) { names.push(consts[tok]); continue; }
    // NEVER FALL BACK TO PERMISSIVE. An entry this cannot resolve means the
    // derivation has rotted, and a stub that guesses wide is the original bug.
    throw new Error(`unresolved entry in allow_headers: ${tok} — add it to the resolver, do not widen the stub`);
  }
  if (!names.length) throw new Error('allow_headers parsed to an empty list');
  return names;
}

// Starlette unions the fetch-spec safelist onto whatever is configured, so the
// real preflight response carries these too.
const SAFELISTED = ['Accept', 'Accept-Language', 'Content-Language', 'Content-Type'];
const ALLOW_HEADERS = [...new Set([...SAFELISTED, ...serverAllowHeaders()])].sort();
const ALLOW_SET = new Set(ALLOW_HEADERS.map((h) => h.toLowerCase()));

// A throwaway cert for a hostname we are impersonating locally. Chromium is
// launched with --ignore-certificate-errors, so this only has to exist.
function selfSignedCert() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'smoke-tls-'));
  const key = path.join(dir, 'k.pem');
  const crt = path.join(dir, 'c.pem');
  try {
    execFileSync('openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-nodes',
      '-keyout', key, '-out', crt, '-days', '1',
      '-subj', `/CN=${API_HOST}`, '-addext', `subjectAltName=DNS:${API_HOST}`],
      { stdio: 'ignore' });
  } catch (e) {
    // LOUD, NOT PERMISSIVE. Falling back to route interception here would
    // silently restore the blind spot this whole change exists to remove.
    throw new Error('openssl is required to serve the local API origin: ' + e.message);
  }
  return { key: fs.readFileSync(key), cert: fs.readFileSync(crt), dir };
}

// STRICTNESS THAT IS NEVER EXERCISED IS THE SAME BUG IN A DIFFERENT HAT — the
// counter below is what caught the dead OPTIONS branch. The run fails if it
// never saw a preflight.
const seen = { preflights: 0, refused: [] };
const REAL_DECK = process.env.SMOKE_REAL_DECK ? JSON.parse(fs.readFileSync(process.env.SMOKE_REAL_DECK, 'utf8')) : null;

// What the API answers depends on which route is mounting (the gate tablet
// sees a different /auth/me; a filed route needs the filed by-project read).
// Pages are driven strictly one at a time, so a single mutable cell is enough.
const current = { me: null, filed: null, pt: null };

if (!fs.existsSync(path.join(DIST, 'index.html'))) {
  console.error(`✗ no index.html in ${DIST} — run: npx expo export --platform web --output-dir ${DIST}`);
  process.exit(1);
}

let chromium;
try {
  ({ chromium } = require(process.env.PW_CORE || 'playwright-core'));
} catch {
  console.error('✗ playwright-core not resolvable. Install it, or set PW_CORE=/path/to/playwright-core.');
  process.exit(1);
}

// Routes worth mounting: the main surfaces plus the screens that render the
// shared components which caused the original crash (nav, toasts, glass cards,
// icon pods). A route added here costs ~2s.
const ROUTES = [
  '/',                                  // dashboard — FloatingNav, SiteNav, IconPod, GlassCard
  '/login',
  '/projects',                          // ProjectsTable
  '/project/p1',                        // project detail — CompliancePanel, DefconHeader
  '/project/p1/dob-logs',               // Compliance screen
  // ── THE PLAN LIST ────────────────────────────────────────────────────────
  //
  // Nothing in CI executed this screen, and it is the one the CP spends his
  // day in: it owns the file listing, the folder grouping and the PDF viewer
  // it launches. It earned a route the moment its rows started rendering an
  // <Image> per plan — a thumbnail component that throws takes the whole list
  // with it, and every static gate here would still be green.
  '/projects/p1/files',
  '/projects/p1/whatsapp-groups',       // a job's WhatsApp groups and the link-by-code steps
  // TAKEOFF & MODEL: nothing else executes it, and its 3D viewer is the one
  // screen that loads a library on demand (a dynamic import of three) and
  // draws a canvas. The stub below answers the model, clash and plan-reading
  // routes with scripts/fixtures/plan_tools.json (the SHIP contract shapes) so
  // the READY branches mount; PLAN_TOOLS_MUST_SHOW is what the mount checks.
  '/projects/p1/plan-tools',
  // The other states: the clash pass could not run (reason shown, the stale item NOT shown) and the
  // (the plan-settings route is no longer used by this screen)
  '/projects/p1/plan-tools?pt=stale',
  // The other three states of the one next step: not read yet, reading now, the last reading failed.
  '/projects/p1/plan-tools?pt=unread',
  '/projects/p1/plan-tools?pt=reading',
  '/projects/p1/plan-tools?pt=failed',
  // A reading that finished and found nothing usable (the 3846 Bailey shape): every takeoff line refused, no level marks,
  // no steel walls. Every sentence on the screen must be TRUE of that: nothing says Ready, nothing blames the drawings.
  '/projects/p1/plan-tools?pt=baily',
  // A long list of concrete places: the places of one sort are one line that opens, the rest is under "More places".
  '/projects/p1/plan-tools?pt=problems',
  // ANSWERING THE PROBLEMS: "What is it?" under each picture, one tap, the next one opens, Undo, a whole line at once, no connection, somebody else first.
  '/projects/p1/plan-tools?pt=answers',
  // WHAT PEOPLE ALWAYS SAID IS FINE: one closed line at the end of the list, one picture and one question for all of it, each place one tap away.
  '/projects/p1/plan-tools?pt=usual',
  // "WHAT IS THIS HATCHING?": two questions that each stand for several areas, first in their section, counted once each. The first load of them fails.
  '/projects/p1/plan-tools?pt=hatching',
  // Nothing to ask at all, but floors with no slab question: the way in from this page, and the screen it opens.
  '/projects/p1/plan-tools?pt=noslab',
  // The same with wall questions still open: "See why" opens the floor list itself, and a refused save there never says All done.
  '/projects/p1/plan-tools?pt=noslab_walls',
  '/projects/p1/plan-tools?pt=noslab_retry',
  // THE PHONE: a short menu that fits one screen, each line a page of its own with Back; and the building alone, as the phone app shows it.
  '/projects/p1/plan-tools?pt=phone',
  '/projects/p1/plan-tools?only=3d&set=filed&pt=phone',
  '/projects/p1/plan-tools?only=3d&set=filed&pt=in_app',      // the same with nobody signed in in the web view: the app hands it over, late
  // THE SLEEVE DRAWING: the picture of a floor first, the hole size picked once, what an engineer must decide, the numbered pipe ends, the files.
  '/projects/p1/plan-tools?pt=sleeves',
  // The same three answers for the drawings that disagree (and, inside the sleeve drawing, for what an engineer must decide).
  '/projects/p1/plan-tools?pt=disagree',
  // THE QUICK QUESTIONS: one picture, one question, three big buttons (the list is in fixtures/plan_tools.json).
  '/projects/p1/plan-questions',
  '/projects/p1/plan-questions?pt=stuck',   // pictures and answers that fail: there is always a way on
  '/projects/p1/plan-questions?pt=visit',   // one round of every question, then the end, on a slow line too
  '/projects/p1/plan-questions?pt=ends',    // the end says only what is true: new questions, a change that was lost, a list that did not come
  '/projects/p1/plan-questions?pt=floors',  // slab questions that get another name: refused for somebody else's answer, left Not sure
  // A SET THAT CHANGED AFTER THE READING, with a file that could not be read and one that is not used: said on
  // Files, on Takeoff & Model and on the questions.
  '/projects/p1/files?pt=changed',
  '/projects/p1/files?pt=reading',
  '/projects/p1/files?pt=setdone',
  '/projects/p1/plan-tools?pt=changed',
  '/projects/p1/plan-questions?pt=changed',
  // while the drawings are read, and after a reading that is not all of the set
  '/projects/p1/plan-questions?pt=making',
  '/projects/p1/files?pt=setgaps',
  '/projects/p1/files?pt=setlost',          // one file never arrived, another one was left out by a person
  '/projects/p1/plan-tools?pt=address',     // the drawings print another address: the quiet line, and the window that corrects it
  // The walls with no tag: the pictured walls, the legend's types as buttons, "They are different types".
  '/projects/p1/plan-questions?pt=walltype',
  // The corridor, stairs and outer walls of a set, one card: a picture for every plan, one Yes, a No marked on its plan.
  '/projects/p1/plan-questions?pt=wallcard',
  '/projects/p1/plan-questions?pt=layerpick',
  // NO '/admin/device-capabilities' HERE ANY MORE. The capability-read screen
  // was removed on the operator's ruling of 2026-10-07, and this list is not
  // optional bookkeeping: a route whose file is gone mounts the unmatched
  // screen and fails this job outright — it did, 76/78 with both themes of
  // that one path red, which is how the removal was checked.
  //
  // THE LIVE COUNT IS BELOW, NOT IN THE PROSE ABOVE. The two "78"s in the
  // header and in the stub-principal note are accounts of earlier runs and
  // stay as written. ROUTES is 38 entries, so a clean run prints 76/76
  // route-mounts — 38 paths across light and dark.
  '/workers',
  '/workers/w1',                        // worker detail — cert/OSHA expiry
  '/logbooks',
  '/logbooks/daily_jobsite?projectId=p1',
  // ── THE FILED VIEW, WHICH IS A DIFFERENT SCREEN FROM THE EDITOR ───────────
  //
  // A locked log no longer renders its steps behind pointerEvents='none'; it
  // renders FiledLogView. Every route above mounts an UNFILED day (the stub
  // answers [] for the by-project read), so none of them executes that branch
  // at all — the filed view would have had zero executed coverage and this
  // job's whole claim is that it is the only thing that executes a screen.
  //
  // TWO TYPES, DELIBERATELY, because the branch that matters most is the one
  // that differs between them: daily_jobsite CARRIES activities[].photos and
  // must render the photographs section; toolbox_talk cannot and must render
  // NO such section. A single fixture would execute one side of that rule and
  // report clean while the other was broken.
  //
  // `filed=daily_jobsite` / `filed=toolbox_talk` is read by the stub below,
  // which answers the by-project read with a FILED document instead of [].
  '/logbooks/daily_jobsite?projectId=p1&filed=daily_jobsite',
  '/logbooks/toolbox_talk?projectId=p1&filed=toolbox_talk',
  // AND THE PHOTOGRAPHS SCREEN ITSELF — the dedicated screen a filed log
  // routes to. Nothing else in CI renders it, and it owns a camera, an
  // offline queue and the per-row refusal for a crew row with no identity.
  '/logbooks/photos?logbookId=lb1',
  // The two forms ported onto the shared stepper. They are here for the same
  // reason daily_jobsite is: this job is the ONLY thing that executes a logbook
  // screen, and the port moved every one of their constants into a model and
  // their whole chrome into a shared component. A bad import or a stale
  // reference in either would mount to an error boundary and nothing else in
  // the suite would notice.
  '/logbooks/osha_log?projectId=p1',
  '/logbooks/scaffold_maintenance?projectId=p1',
  // Ported onto the shared stepper in batch 1a. Same reason as the pair
  // above: this job is the only thing that executes a logbook screen.
  '/logbooks/toolbox_talk?projectId=p1',
  // THE ONLY NEW EDITOR SINCE THE PORT, and the one with the strongest claim
  // to a mount: every other route here was an existing screen moved onto the
  // stepper, whereas this one was written against it from nothing. It also
  // reaches for two things at mount that no other editor does — dobAPI for the
  // violation suggestions and useCpProfile before the log read returns — and
  // an error-boundary render is the only way either would surface, since the
  // rest of the suite reads this file's source without ever executing it.
  '/logbooks/site_superintendent_log?projectId=p1',
  // ── AND THE SEVEN THAT WERE NEVER EXECUTED BY ANYTHING ────────────────────
  //
  // Eleven editors share one load path and one save path, and until now four of
  // them could be mounted here while the other seven were only ever READ — by
  // the source sweeps, which cannot see a missing binding or a bad import.
  //
  // That gap was not theoretical. The fetch-and-compare change
  // (src/utils/draftFreshness.js) added an import, a hook and a new prop to all
  // eleven at once; a typo in any of the seven below would have mounted to an
  // error boundary and every other gate in this workflow would have stayed
  // green. The rule the file already states — this job is the ONLY thing that
  // executes a logbook screen — applies to all of them or to none.
  //
  // ~2s each. Cheap next to a CP meeting a blank screen at the gate.
  '/logbooks/crane_operations?projectId=p1',
  '/logbooks/concrete_operations?projectId=p1',
  '/logbooks/excavation_monitoring?projectId=p1',
  '/logbooks/hot_work?projectId=p1',
  '/logbooks/fall_protection?projectId=p1',
  '/logbooks/ssc_daily_safety_log?projectId=p1',
  // The one editor that owns no stepper — so it renders DraftConflictNotice
  // itself, and is the only place that wiring can be executed at all.
  '/logbooks/preshift_signin?projectId=p1',
  // THE ORIENTATION, WHICH THIS LIST HAD SIMPLY MISSED. The rule stated four
  // comments up — this job is the only thing that executes a logbook screen,
  // and it applies to all of them or to none — named eleven editors and then
  // covered ten. The gap is not a small one: this is the MULTI-RECORD screen,
  // the only editor that renders an inline sign panel per card as well as a
  // create form, so it has two independent mount paths where the others have
  // one, and it is the screen a first-day worker is oriented on AT THE GATE.
  '/logbooks/subcontractor_orientation?projectId=p1',
  // THE CONSENT SCREEN. Reached only from a signing path, so nothing else in
  // CI would ever execute it — and it is the page a man reads before he signs
  // a statutory record. The stub returns {} for /api/esra-consent, so this
  // mounts the OUTAGE branch; the agreement branch is verified separately.
  //
  // AND THIS ENTRY WAS GREEN THROUGH A TWO-DAY TOTAL SIGNING OUTAGE. Every CP
  // signature on the platform was blocked from 2026-09-01 to 2026-09-03 because
  // RouteGuard's CP allowlist did not carry /consent, and this job never saw
  // it: it signs in as an OWNER, so the CP arm of the guard never runs, and it
  // asks only "did anything throw", which a redirect does not. The two
  // questions it cannot ask - does the agreement PAINT, and does the accept
  // POST fire, for the role the guard actually confines - are answered by
  // scripts/consent-paint.cjs.
  // THE CP'S DECISION SURFACE on flagged check-ins — approve, send home,
  // assign trade. It is not a logbook editor, so nothing above covers it, and
  // like every other screen here it is executed nowhere else in CI. It now
  // holds a decision on the device when the server is unreachable and overlays
  // the queue onto every refetch, so it has real work to do at mount.
  '/logbooks/review?projectId=p1',
  '/consent',
  '/admin/site-devices',
  '/admin/users',
  '/reports',
  '/settings',
  '/checkin',
  '/owner',
  // THE PURGE QUEUE. The only screen from which a project's entire compliance
  // history can be destroyed, and it had no executed coverage — nothing else
  // in CI renders it. It also now renders the retention brake (hold banner,
  // blocked purge control) off GET /projects/pending-deletion, and a screen
  // that silently failed to draw that would offer a live delete button on a
  // project the server is going to refuse.
  '/owner/pending-deletion',
  // THE OWNER PORTAL'S OTHER TWO SCREENS: Deleted items (restore, preview)
  // and a company's users (add admin, change role, remove). Nothing else in
  // CI renders them.
  '/owner/deleted',
  '/owner/company/c1',
  // THE REVIEW QUEUE (L6.4): queued findings, approve / deny.
  '/owner/review',
  // ANSWERS (L6.4): search the answer log, Mark wrong with the correct answer.
  '/owner/answers',
  // THE SITE DEVICE — a fixed tablet at the gate, read by DOB inspectors, and
  // until now the only surface in the app with ZERO executed coverage. These
  // five need more than a URL: every one of them redirects away unless
  // useAuth() reports siteMode true AND a siteProject, which AuthContext only
  // sets when /api/auth/me (or the stored user) carries site_mode. So they run
  // against SITE_USER instead of USER — see siteRoute() below. Without that
  // the screens would bounce to '/' and report a vacuous green.
  '/site',
  '/site/logbooks',
  '/site/documents',
  // '/site/daily-logs' RETIRED with its editor. Leaving it here is not a
  // harmless stale entry: this smoke MOUNTS every route it lists, and an
  // expo-router path with no file renders the developer "Unmatched Route"
  // page -- which is precisely what this run caught.
  '/site/checkins',
];

const MIME = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.png': 'image/png', '.ico': 'image/x-icon', '.svg': 'image/svg+xml', '.ttf': 'font/ttf', '.woff': 'font/woff', '.woff2': 'font/woff2', '.map': 'application/json' };
const server = http.createServer((req, res) => {
  const p = decodeURIComponent(req.url.split('?')[0]);
  let fp = path.join(DIST, p);
  if (!fs.existsSync(fp) || fs.statSync(fp).isDirectory()) {
    const h = path.join(DIST, `${p}.html`);
    fp = fs.existsSync(h) ? h : path.join(DIST, 'index.html');   // SPA fallback
  }
  try {
    res.writeHead(200, { 'Content-Type': MIME[path.extname(fp)] || 'application/octet-stream' });
    res.end(fs.readFileSync(fp));
  } catch { res.writeHead(404); res.end('nf'); }
});

const b64 = (o) => Buffer.from(JSON.stringify(o)).toString('base64url');
const JWT = `${b64({ alg: 'HS256', typ: 'JWT' })}.${b64({ exp: 4102444800, sub: 'u1' })}.x`;
// ── THE PRINCIPAL EVERY ROUTE-MOUNT RUNS AS, AND WHY IT IS THIS SHAPE ───────
//
// IT WAS `role: 'owner'`, AND THAT HAD ALREADY STOPPED BEING TRUE ONCE.
// /admin/users gates on `role === 'admin'` exactly, so what this job mounted
// there for months was the "Admin Access Required" panel rather than the
// screen -- and it reported green, because MOUNTING A DENIAL PANEL IS A
// SUCCESSFUL MOUNT. /owner was the same: it reads `is_platform_operator ===
// true`, which this stub did not carry, so that entry mounted "Operator
// access required".
//
// Retiring the "owner" role would have turned one lying route into an unknown
// number of them. That role was what every self-serve signup received, it is
// now in no gate anywhere, and a stub holding it would match NOTHING -- while
// this job went on printing 78/78.
//
// `role: 'admin'` PLUS THE OPERATOR FLAG, and that pairing is honest rather
// than convenient: it is exactly the shape the real operator's account has
// once its role is migrated. He IS a company admin of his own company, and
// the operator portal is his. One principal reaches every route in ROUTES for
// a reason, not because the flags were chosen to keep the number up.
//
// `is_platform_operator` IS SET EXPLICITLY, not left to a default. /auth/me
// returns the principal document minus secrets -- it is not a response model
// -- so on a non-operator the key is ABSENT rather than false, and the
// screens test `=== true`. A stub that omitted it would be a non-operator.
//
// THE NUMBER IS NOT THE GATE, and DENIAL_PANELS below is what makes that so:
// if a screen refuses this principal, the mount now FAILS instead of being
// counted clean. Do not widen this object to silence that -- the answer is
// either the gate is wrong or this principal is, and both are findings.
const USER = { id: 'u1', email: 'smoke@test.local', full_name: 'Smoke', name: 'Smoke', role: 'admin', is_platform_operator: true, company_name: 'Acme', company_id: 'c1', account_status: 'approved' };

// ── A REFUSAL IS NOT A MOUNT ────────────────────────────────────────────────
//
// The on-screen TITLE of every access-denied panel a route in ROUTES can
// render. Each is a distinctive full sentence, so a screen cannot trip this
// by happening to contain the word "admin".
//
// This list exists because "did anything throw" is a question a denial panel
// answers cleanly: it renders, nothing errors, and the route is counted. Every
// assertion this job makes about a screen is then an assertion about a page
// that was never reached.
//
// IF ONE OF THESE FIRES, THE FIX IS NOT TO DELETE THE STRING. Either the
// principal above is wrong for that route, or the route's gate is. Adding an
// exception here would restore precisely the blindness it was written to end.
const DENIAL_PANELS = [
  'Admin Access Required',
  'Operator access required',
  'Platform operator access required',
];
// job_completion_date / purge_eligible_at are present so the retention card on
// /project/p1 mounts its POPULATED branch. Its empty branch is the default
// everywhere else in this file, so both get executed across the run.
const PROJECT = { id: 'p1', _id: 'p1', name: 'Smoke Site', address: '1 Test St, Brooklyn', company_id: 'c1', status: 'active', nyc_bin: '2115914', job_completion_date: '2020-03-01', job_completion_co_number: '121234567', completion_source: 'admin_attested', purge_eligible_at: '2027-03-01', legal_hold: false, no_completion_attested: false };
// FOUR rows, one per branch the retention block can take — each is reachable
// only from a row in that exact state and nothing else in the run renders it:
//
//   p9  BLOCKED by a legal hold
//   p8  BLOCKED for a missing completion — the state EVERY project in
//       production is in, and the branch this change added
//   p7  CLEARED by a never-completed attestation
//   p6  CLEARED by an elapsed retention period. The only row that renders the
//       completed line, and therefore the ONLY place the C of O number is ever
//       drawn on this screen: the blocked branch renders the refusal instead,
//       so p9's number never paints.
//
// p7 and p6 are also the only rows that draw a LIVE purge button, which keeps
// "Permanently Delete" present as a positive control — without one, "Deletion
// blocked" everywhere would be indistinguishable from a screen stuck blocked.
// The Compliance screen's DOB feed and freshness line, as the BACKEND serves
// them: scripts/fixtures/dob_logs_546.json is get_dob_logs + get_dob_freshness
// run over the real 2026-11-10 BIS pages for 546 Saratoga (complaints 3A88489
// and 3A88492). Before this the screen was mounted on an empty feed, so no DOB
// card ever rendered here. DOB_SCREEN_MUST_SHOW below is what the mount checks.
const DOB_546 = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'dob_logs_546.json'), 'utf8'));
const DOB_LOGS = DOB_546.dob_logs;
const DOB_FRESHNESS = DOB_546.freshness;
const DOB_SCREEN_MUST_SHOW = ['3A88489', '3A88492', 'NO ROOF PROTECTION', 'Complaints checked on DOB BIS'];

const PLAN_TOOLS = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'plan_tools.json'), 'utf8'));
// An INVENTED building through the real backend code (fixtures/make_sleeve_drawing.py): the floors before and after the hole size is picked.
const SLEEVES = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'sleeve_drawing.json'), 'utf8'));
// The pieces of the made-up plan that its questions are asked about, by the question.
const SLEEVE_LOOKS = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'sleeve_looks.json'), 'utf8'));
const SLEEVE_PLACE = 'data:image/png;base64,' + fs.readFileSync(path.join(__dirname, 'fixtures', 'sleeve_place.png')).toString('base64');
const SLEEVE_PNG = 'data:image/png;base64,' + fs.readFileSync(path.join(__dirname, 'fixtures', 'sleeve_plan.png')).toString('base64');
const PLAN_TOOLS_GLB = fs.readFileSync(path.join(__dirname, 'fixtures', 'plan_tools_model.glb'));
// The newer shape of the model (windows, doors with an open leaf, openings, lighter walls, room names, a stair run): INVENTED, made by
// fixtures/make_model_v3.py. The "latest drawings" set (the one the screen opens) is this; the "city-filed" set stays the OLD shape, so
// both a model made before windows and doors existed and one made after are opened by the same viewer.
const PLAN_TOOLS_GLB_V3 = fs.readFileSync(path.join(__dirname, 'fixtures', 'plan_tools_model_v3.glb'));
// What the invented file holds, read from the file itself: the viewer's numbers are checked against these, never against a constant.
function glbParts(buf) {
  const j = JSON.parse(buf.slice(20, 20 + buf.readUInt32LE(12)).toString('utf8'));
  return j.nodes.filter((n) => n.mesh != null).map((n) => n.extras || {});
}
const V3_PARTS = glbParts(PLAN_TOOLS_GLB_V3);
const v3Count = (level, f) => V3_PARTS.filter((x) => x.level === level && f(x)).length;
const V3_LIGHT = (level) => v3Count(level, (x) => x.kind === 'wall' && x.status === 'unproven');
// a 2x2 grey PNG for the picture of a question: what matters is that the screen mounts and shows it
// An INVENTED floor plan (grey neighbours, one apartment in blue), portrait like a real apartment crop: a phone has to show it big.
const WALL_PNG = 'data:image/png;base64,' + fs.readFileSync(path.join(__dirname, 'fixtures', 'pq_wall_plan.png')).toString('base64');
const SPOT_PNG = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAYAAABytg0kAAAAEklEQVR42mNkYGD4z8DAwMgAAAMABAEBkB4FAAAAAElFTkSuQmCC';
const PLAN_TOOLS_MUST_SHOW = ['10 quick questions to answer', 'No interior design drawings were found in this project', 'Smoke Site', 'Quantities', 'Download the Excel list of what the drawings show.', 'Beta. Check these numbers against the drawings before you order or build.', '3D building',
  'Problems to check', 
  'Latest drawings', 'City-filed drawings', '1 to check', 'Duct D-1 meets Beam B-5',
  'An engineer should look at this one', 'More detail', 'What we could not check (1)',
  'Read the drawings again', 'Drawings read on Dec 3', 'Part of this could be counted. The lines below say how much, trade by trade.', 'Doors and windows: 11 of 15 types counted', 'Room areas: 391 of 419 printed areas counted, 52,340 sq ft', 'What was left out (40)'];
// "Drawings that disagree": the section's words, and the picture a tap on "See it on the drawing" brings up.
// ... and what is on the screen before anything is tapped: the menu, and the Quantities page beside it
const PLAN_TOOLS_FIRST = ['Smoke Site', 'Drawings read on Dec 3', '7 to look at', '3D building', 'Problems to check', 'Sleeve drawing', 'Drawings that disagree', 'Drawing files', 'Download Excel', '10 quick questions to answer', 'What was left out (40)'];
const PLAN_TOOLS_DISAGREE_MUST_SHOW = ['Doors F1, F2 and F3: the door schedule shows both', 'the FIRE RATING line says None', 'S18 (18 x 84): 56 doors on floors 1 to 7', 'but on no floor plan',
  'A-101: door G2 is labelled 36 in x 88 in, but the door schedule (A-402) and A-103 to A-105 say 36 in x 100 in. Check with the architect.',
  'APT 5K, 6K, 7K BEDROOM #2', 'See it on the drawing', 'the table itself shows less light or air than it requires in 10 rooms',
  'We compared 554 door and window sizes'];
// The not-read / reading / failed states: the words the first screen must carry, and words it must never carry.
const PLAN_TOOLS_STATES = {
  unread: ['Smoke Site', 'Start here: read the drawings', 'Read the drawings', 'It can take up to an hour and a half', 'Waiting for the drawings to be read',
    'Ready after the drawings are read'],
  reading: ['Reading the drawings for Smoke Site', 'Reading the floor plans', 'Counting doors and windows: 12 of 35 sheets', 'About 50 minutes to 1 hour 10 left', 'Everything should be ready', '42%',
    'Looking for clashes and sleeves', 'Ready. You can open it now.', 'so there is more to read', 'You can leave this screen. We will keep going'],
  failed: ['The last reading did not finish', 'Try again', 'tell the LeveLog office'],
};
// THE ONE PROGRESS BAR (GET plan-set-run, backend lib/plan_set_run.py): as the server says it, on both screens. The times are
// taken from now, as the server's are.
const setRun = (state) => {
  const now = Date.now();
  const iso = (minutes) => new Date(now + minutes * 60000).toISOString();
  const live = state === 'working';
  const words = [['send', 'Sending the files'], ['open', 'Opening the drawings'], ['sheets', 'Reading every sheet'], ['plans', 'Reading the floor plans'],
    ['agree', 'Checking that the drawings agree with each other'], ['pipes', 'Finding pipes that run through floors'], ['structure', 'Reading the structure'],
    ['model', 'Building the 3D model'], ['clash', 'Looking for clashes and sleeves'], ['sleeves', 'Drawing the sleeves of each floor'], ['saving', 'Saving the results'], ['questions', 'Getting the picture questions ready']];
  return { read_before: !live, run: {
    run_id: 'r1', state, bar: live ? 0.4231 : 1, step: 'plans', words: live ? 'Reading the floor plans' : 'Your drawings are ready', detail: live ? 'Counting doors and windows: 12 of 35 sheets' : 'The lists, the 3D building, the problems to check and the picture questions are ready.',
    server_time: iso(0), computed_at: iso(0), opened_at: iso(-60), ended_at: live ? null : iso(-5), ready_from: live ? iso(51) : null, ready_to: live ? iso(69) : null, rough: false, asleep: false, asleep_words: '',
    reads_after: true, missing: [], notes: [{ words: '1 more drawing file was added, so there is more to read.', at: iso(-20) }],
    steps: words.map(([key, w], i) => ({ key, words: w, state: !live || i < 3 ? 'done' : i === 3 ? 'now' : 'next' })),
    parts: [{ key: 'sheets', words: 'Every sheet, to look at and search', ready: true, ready_from: null, ready_to: null },
      { key: 'results', words: 'The lists, the 3D building and the problems to check', ready: !live, ready_from: live ? iso(40) : null, ready_to: live ? iso(55) : null },
      { key: 'questions', words: 'The picture questions', ready: !live, ready_from: live ? iso(51) : null, ready_to: live ? iso(69) : null }] } };
};
// The drawing files of the changed set (GET drawing-files-status), and the folder listing the Files screen shows.
const CHANGED_SENTENCE = 'The drawings changed on Dec 22, after these numbers were read.';
const DRAWING_FILES = {
  files: [
    { file_id: 'f1', name: 'Architectural.pdf', state: 'read', label: 'Read, 42 pages', next_step: '', pages: 42, not_used: null, in_use: 'This one is used, not "Architectural old.pdf".' },
    { file_id: 'f2', name: 'Structural.pdf', state: 'failed', label: 'Could not be read: it is locked with a password',
      next_step: 'Ask whoever sent it for a copy without a password. Add the new copy, then delete this one.', pages: 0, not_used: null },
    { file_id: 'f3', name: 'Plumbing.pdf', state: 'reading', label: 'Reading', next_step: 'This can take a while.', pages: 0, not_used: null },
    { file_id: 'f4', name: 'Building B.pdf', state: 'partial', label: 'Read 6 of 8 pages. 2 pages could not be opened.', next_step: 'Press Sync to try them again.', pages: 6,
      not_used: '"Building B.pdf" is not used: "Architectural.pdf" has the same sheet numbers, and "Architectural.pdf" is used instead. If they are two different buildings, keep only this job\'s drawings here.' },
  ],
  failed_count: 1,
  not_in_numbers: { gaps: true, words: 'Structural.pdf could not be read. It is not in these numbers. 2 pages of Building B.pdf could not be read. They are not in these numbers.' },
  drawings_changed: { sentence: CHANGED_SENTENCE, on: '2026-12-22T15:00:00+00:00' },
};
const DRAWING_LIST = DRAWING_FILES.files.map((f, i) => ({ listed_twice: i === 0, gone_from_dropbox: i === 3, id: f.file_id, name: f.name, path: `/Job/${f.name}`, type: 'file', size: 1048576, modified: '2026-12-20T12:00:00Z', r2_url: 'x', cache_version: 1, source: 'direct_upload' }));
const takeoffList = (q) => {
  const [jobs, floors] = ['jobs', 'floors'].map((k) => (q.get(k) || '').split(',').filter(Boolean));
  const row = (what, qty, unit, more) => ({ set: '', trade: 'Walls', what, qty, unit, at_least: false, checked: true, why: '', sum: false, ...more });
  return { choices: { jobs: [{ key: 'framing', label: 'Framing' }, { key: 'sheetrock', label: 'Sheetrock' }, { key: 'doors', label: 'Doors and windows' }], floors: ['1', '2', '3'].map((f) => ({ key: f, label: `Floor ${f}` })) },
    list: !jobs.length && !floors.length ? null : { title: jobs.map((j) => ({ framing: 'Framing', sheetrock: 'Sheetrock', doors: 'Doors and windows' }[j])).join(', ') || 'Every trade', where: floors.map((f) => `Floor ${f}`).join(', ') || 'The whole building',
      rows: [row('Wall type P1, sheetrock (at least)', 1234.5, 'sq ft', { at_least: true, checked: false, why: 'Not finished. Two walls there are still open' }), row('Wall type P2, sheetrock', null, 'sq ft', { checked: false, why: 'the drawings do not say its height' })], notes: [], left_out: 0 } };
};
const CHANGED_MUST_SHOW = {
  '/projects/p1/files?pt=setlost': ['Ready, but PL.pdf did not arrive', 'Go on without it', 'OLD.pdf did not arrive. Sam said to go on without it.', 'Put it back'],
  '/projects/p1/files?pt=changed': ['Read, 42 pages', 'This one is used, not "Architectural old.pdf".', 'Could not be read: it is locked with a password', 'Ask whoever sent it for a copy without a password', '"Building B.pdf" is not used', 'This file is listed twice. Delete one.', 'This file is no longer in Dropbox.', 'Read 6 of 8 pages. 2 pages could not be opened.'],
  '/projects/p1/files?pt=reading': ['Reading the drawings for Smoke Site', '42%', 'About 50 minutes to 1 hour 10 left', 'Read the drawings when all files are uploaded', 'Open Takeoff & Model'],
  '/projects/p1/files?pt=setdone': ['The drawings for Smoke Site are ready', 'Open Takeoff & Model'],
  '/projects/p1/files?pt=setgaps': ['Ready, but ST.pdf could not be read', 'It is not in these numbers.', 'Open Takeoff & Model'],
  '/projects/p1/plan-questions?pt=making': ['Reading the floor plans', '42%', 'The picture questions'],
  '/projects/p1/plan-tools?pt=changed': [CHANGED_SENTENCE, 'Update from drawings', 'Structural.pdf could not be read. It is not in these numbers.', 'Could not be read: it is locked with a password', 'Read, 42 pages', '"Building B.pdf" is not used', 'Drawings read on Dec 3', '2 pages of Building B.pdf could not be read. They are not in these numbers.'],
  '/projects/p1/plan-questions?pt=changed': [CHANGED_SENTENCE, 'Go to Update from drawings'],
};

// The Bailey state: said, and never said.
const PLAN_TOOLS_BAILY = ['Nothing could be counted from these drawings yet.',
  'Cannot be made from these drawings. The app could not read the elevation of two floors from them, so the floors cannot be stacked into a building.',
  'Cannot be made from these drawings. The structural drawings could not be read for walls and braces, so pipes cannot be checked against them.',
  'Drawings read on Dec 3', 'The app could not read 1 file: Owners set.pdf. If it is a drawing, upload the original PDF.'];
const PLAN_TOOLS_BAILY_NEVER = /Ready: |The drawings do not print|could not finish the problem check/;
const PLAN_TOOLS_NEVER = /\b(rows?|stored|clash list|computed|glyph|registration|track|post_co|basis)\b/i;

// ── THE SLAB QUESTION (Roy's ruling 2026-12-22: the structural slab decides, so the question asks the SLAB) ───────────────
// What an old person who never used an app needs: the title asks the thickness, two short lines say why, the long reasons are behind a
// tap, the first picture is a STRUCTURAL sheet, and the answer buttons are on the first screen without scrolling.
// every question screen has a way to make the picture bigger; on a phone it is a magnifier and "Bigger", the full words its label
async function hasZoom(page) {
  return page.evaluate(() => !!document.querySelector('[aria-label="Make the picture bigger"]') || (document.body.innerText || '').includes('Make the picture bigger'));
}
async function zoomOnOneLine(page, errors, tag) {
  const z = await page.evaluate(() => {
    const b = document.querySelector('[aria-label="Make the picture bigger"]');
    return b ? { h: b.getBoundingClientRect().height, words: (b.textContent || '').trim(), vw: window.innerWidth } : null;
  });
  if (z && z.vw < 768 && !(z.words === 'Bigger' && z.h >= 44 && z.h <= 56)) errors.push(`${tag}: the zoom button is not one line "Bigger", 44 px or more (${JSON.stringify(z)})`);
}
// WORDS NO SLAB SCREEN SAYS: engineer's wording, and a bare height on a button
// (in the page) the part of an element that is not scrolled away: what is under the foot of the screen is in nobody's way
const SEEN_PART = () => {
  window.seenPart = (e) => {
    const r = e.getBoundingClientRect(); let [l, t, x, b] = [r.left, r.top, r.right, r.bottom];
    for (let p = e.parentElement; p; p = p.parentElement) {
      if (getComputedStyle(p).overflowY === 'visible') continue;
      const c = p.getBoundingClientRect(); l = Math.max(l, c.left); t = Math.max(t, c.top); x = Math.min(x, c.right); b = Math.min(b, c.bottom);
    }
    return { left: l, top: t, right: x, bottom: b, width: x - l, height: b - t };
  };
};
// The answers can be pressed a moment after a question came up, when its pictures are there: a second quick tap is not an answer to it.
const answersReady = (page) => page.waitForFunction(() => { const b = [...document.querySelectorAll('[role="button"]')].filter((e) => /^(Not sure|Yes\b|It is a tag)/.test((e.getAttribute('aria-label') || e.textContent || '').trim())); return !b.length || b.every((e) => e.getAttribute('aria-disabled') !== 'true'); }, null, { timeout: 8000 }).catch(() => null);
// NOT COUNTED, AND WHY: one plain row under the question, closed. Opened: a card a place, the picture left of the words on a
// laptop and above them on a phone, one outlined button (48 high or more, 320 wide or less on a laptop). Tapping it says the
// place was counted, and Undo takes that back.
async function notCountedList(page, errors, viewW, theme) {
  const shot = async (name) => {
    if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `${name}-${viewW}-${theme}.png`), fullPage: false });
  };
  const words = () => page.evaluate(() => document.body.innerText || '');
  const row = page.getByText('Not counted, and why (2)', { exact: true }).first();
  const count = 'Count it: this is a real door';
  const why = ["It's a line in a table on the sheet, not a real door.", "It's in the drawing's legend, not a real window."];
  const shut = await words();
  if (why.some((w) => shut.includes(w)) || shut.includes(count)) errors.push('not counted: the list is open before anybody opened it');
  await row.scrollIntoViewIfNeeded().catch(() => errors.push('not counted: no row on the question screen'));
  const order = await page.evaluate(() => {
    const at = (t) => { const e = [...document.querySelectorAll('div, span')].filter((x) => x.textContent === t).pop(); return e ? e.getBoundingClientRect().top : null; };
    return { q: at('Is this a D36 door?'), row: at('Not counted, and why (2)') };
  });
  if (!(order.q !== null && order.row > order.q)) errors.push(`not counted: the row is not under the question (${JSON.stringify(order)})`);
  await shot('not-counted-closed');
  await row.click().catch(() => null);
  await page.waitForTimeout(900);
  const open = await words();
  for (const w of [...why, '2nd floor, D1', '3rd floor, W1', 'Sheet A-101', count, 'Count it: this is a real window']) {
    if (!open.includes(w)) errors.push(`not counted did not show: ${w}`);
  }
  await bannedWords(page, errors, 'not counted list');
  const box = await page.evaluate((c) => {
    const btn = [...document.querySelectorAll('[role="button"]')].find((e) => (e.textContent || '').trim() === c);
    const pic = document.querySelector('[aria-label^="2nd floor, D1: the place on the drawing"]');
    const head = [...document.querySelectorAll('div, span')].filter((x) => x.textContent === '2nd floor, D1').pop();
    if (!btn || !pic || !head) return null;
    const [b, p, h] = [btn, pic, head].map((e) => e.getBoundingClientRect());
    return { w: b.width, h: b.height, rim: parseFloat(getComputedStyle(btn).borderTopWidth), left: p.right <= h.left, above: p.bottom <= h.top, off: b.right > window.innerWidth };
  }, count);
  if (!box) errors.push('not counted: no picture, name or button on the card');
  else {
    if (box.h < 48 || box.rim < 1 || box.off) errors.push(`not counted: the button is not a full-size outlined button (${JSON.stringify(box)})`);
    if (viewW >= 768 ? !(box.left && box.w <= 320) : !box.above) errors.push(`not counted: the card is not laid out for this screen (${JSON.stringify(box)})`);
  }
  const btn = page.getByText(count, { exact: true }).first();
  await btn.scrollIntoViewIfNeeded().catch(() => null);
  await shot('not-counted');
  await btn.click().catch(() => errors.push('not counted: the button could not be tapped'));
  await page.waitForTimeout(900);
  const after = await words();
  for (const w of ['Counted. A person said this is a real door.', 'Undo', 'Not counted, and why (1). Counted by a person (1)']) {
    if (!after.includes(w)) errors.push(`not counted: after counting it did not say: ${w}`);
  }
  await page.getByText('Undo', { exact: true }).first().scrollIntoViewIfNeeded().catch(() => null);
  await shot('not-counted-done');
  await page.getByText('Undo', { exact: true }).first().click().catch(() => null);
  await page.waitForTimeout(900);
  const back = await words();
  if (!back.includes(count) || !back.includes('Not counted, and why (2)')) errors.push('not counted: Undo did not take it back');
  await row.click().catch(() => null);
  await page.waitForTimeout(400);
}
async function bannedWords(page, errors, tag) {
  const bad = await page.evaluate(() => {
    const body = document.body.innerText || '';
    const words = (body.match(/text layer|used: neither/gi) || []);
    const bare = [...document.querySelectorAll('[role="button"]')].map((e) => (e.getAttribute('aria-label') || e.textContent || '').trim()).filter((l) => /^(Yes, )?\d+'\s?-?\s?\d/.test(l));
    return [...words, ...bare];
  });
  if (bad.length) errors.push(`${tag}: banned words or a bare height as a button: ${bad.join(' | ')}`);
}

// no sheet number on screen may split: every one carries the non-breaking hyphen
async function sheetsOnOneLine(page, errors, tag) {
  const bad = await page.evaluate(() => {
    const out = [];
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      if (/\b[A-Z]{1,4}-\d{3}\.\d{2}/.test(n.nodeValue || '') && n.parentElement.getClientRects().length) out.push(n.nodeValue.trim().slice(0, 80));
    }
    return out;
  });
  if (bad.length) errors.push(`${tag}: a sheet number can break across lines: ${bad[0]}`);
}

// "Another thickness" / "Enter the slab thickness": open it, tap the inches, read the wall height; `use` saves it, otherwise Cancel
async function pickThickness(page, errors, tag, { inches, part, use, shot }) {
  await page.getByText(/^(Another thickness|Enter the slab thickness)$/).first().click().catch(() => null);
  await page.getByText('1. Tap the inches', { exact: true }).first().waitFor({ timeout: 5000 }).catch(() => errors.push(`${tag}: the thickness picker did not open`));
  await page.getByRole('button', { name: `${inches} inches`, exact: true }).first().click().catch(() => errors.push(`${tag}: no ${inches} inches button`));
  if (part) await page.getByRole('button', { name: `and ${part} of an inch`, exact: true }).first().click().catch(() => errors.push(`${tag}: no ${part} button`));
  await page.waitForTimeout(500);
  const t = await page.evaluate(() => document.body.innerText || '');
  const words = `Use ${inches}${part ? ` ${part}` : ''}" slab`;
  for (const w of ['Walls would be ', words, 'Cancel']) if (!t.includes(w)) errors.push(`${tag}: the picker did not show ${w}`);
  const low = await page.evaluate((w) => { const b = [...document.querySelectorAll('[role="button"]')].find((x) => (x.getAttribute('aria-label') || '') === w); return b ? b.getBoundingClientRect().bottom - window.innerHeight : null; }, words);
  if (low === null || low > 1) errors.push(`${tag}: "${words}" is not on the screen (${low})`);
  if (shot && process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `${shot}.png`), fullPage: false });
  await page.getByText(use ? words : 'Cancel', { exact: true }).first().click().catch(() => errors.push(`${tag}: could not tap ${use ? words : 'Cancel'}`));
  await page.waitForTimeout(600);
}

async function slabAskChecks(page, errors, tag, whyText) {
  const g = await page.evaluate(() => {
    const body = document.body.innerText || '';
    const btns = [...document.querySelectorAll('[role="button"]')];
    const label = (e) => (e.getAttribute('aria-label') || e.textContent || '').trim();
    const first = btns.find((e) => /^\d+(\.\d+)?" slab( \(.*\))?$/.test(label(e)));
    const back = btns.find((e) => /Go back one question/.test(label(e)));
    const lead = [...document.querySelectorAll('div,span')].find((e) => e.children.length === 0 && /( prints? \d.*"\.|could not be sure|could not read|could not tell)/.test((e.textContent || '').trim()));
    const pic = [...document.querySelectorAll('[aria-label]')].map((e) => e.getAttribute('aria-label')).find((l) => /^Sheet [A-Z]-\d/.test(l || ''));
    return { body, vh: window.innerHeight, first: first && first.getBoundingClientRect().bottom, dockTop: back ? back.getBoundingClientRect().top : window.innerHeight,
             lead: lead ? lead.textContent.trim() : null, pic: pic || null };
  });
  if (!/: how thick is the slab over (?:it|each)\?/.test(g.body)) errors.push(`${tag}: the title does not ask the slab thickness`);
  if (/full-height walls there/.test(g.body)) errors.push(`${tag}: the title still asks the wall height`);
  if (!g.lead) errors.push(`${tag}: the two short lines are missing`);
  else if (g.lead.length > 220) errors.push(`${tag}: the reasons on the screen are too long: ${g.lead}`);
  if (g.body.includes(whyText)) errors.push(`${tag}: the long reasons are showing before "Why is the app asking?" is tapped`);
  if (!g.body.includes('Why is the app asking?')) errors.push(`${tag}: no "Why is the app asking?" tap`);
  if (!g.pic || !/^Sheet S-/.test(g.pic)) errors.push(`${tag}: the first picture is not a structural sheet (${g.pic})`);
  if (g.first === null || g.first === undefined || g.first > g.dockTop - 4) errors.push(`${tag}: no thickness button is on the first screen without scrolling (${g.first} vs ${g.dockTop})`);
  await page.getByText('Why is the app asking?', { exact: true }).first().click().catch(() => null);
  await page.waitForTimeout(400);
  const after = await page.evaluate(() => document.body.innerText || '');
  if (!after.includes(whyText)) errors.push(`${tag}: tapping "Why is the app asking?" did not show the reasons`);
  await page.getByText('Hide', { exact: true }).first().click().catch(() => null);
}

// ── THE PHONE CHECKS (Takeoff & Model, a phone-sized run only) ──────────────────────────────────────────────────
//
// Roy: on his phone the screen is "broken and unpleasant to use". Each property below is one thing a thumb notices; each
// was measured FAILING before the fix (see the PR) and passes after. A run at 1280 wide skips them.
// Roy on his phone, 2026-12-27: "horrible", "extremely tedious and unclear with way too much scrolling". The page was every result under
// the other, open. Now: the whole menu is on the first screen, a line opens a page of its own, and Back is always there.
async function phoneMenuChecks(page, errors, theme) {
  const tag = `the phone's menu [${theme}]`;
  const shot = async (name) => { if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `phone-${name}-${theme}.png`) }); };
  const row = (t) => page.getByRole('button', { name: new RegExp(`^${t}(\\. |$)`) }).first();
  const has = (w) => page.waitForFunction((x) => (document.body.innerText || '').includes(x), w, { timeout: 20000 }).catch(() => errors.push(`${tag}: never showed "${w}"`));
  const rows = [['Quantities', 'Download Excel', 'quantities'], ['Problems to check', 'Download this list (Excel)', 'problems'], ['Drawings that disagree', 'See it on the drawing', 'disagree'],
    ['Drawing files', 'Add or change files', 'files'], ['3D building', '', '3d']];
  await has('Drawings that disagree');
  await page.waitForTimeout(500);
  await shot('menu');
  const vh = page.viewportSize().height;
  for (const t of ['Quantities', '3D building', 'Problems to check', 'Sleeve drawing']) {
    const b = await row(t).boundingBox().catch(() => null);
    if (!b || b.y < 0 || b.y + b.height > vh) errors.push(`${tag}: "${t}" is not on the first screen: ${JSON.stringify(b)}`);
  }
  const tall = await page.evaluate(() => Math.max(...[...document.querySelectorAll('*')].filter((e) => /auto|scroll/.test(getComputedStyle(e).overflowY)).map((e) => e.scrollHeight), 0));
  if (tall > vh * 1.35) errors.push(`${tag}: the menu is ${tall} points long on a ${vh} point screen`);
  if (await page.evaluate(() => !!document.querySelector('[data-testid="model-canvas"]'))) errors.push(`${tag}: the 3D building loaded before anybody opened it`);
  for (const [t, w, name] of rows) {
    await row(t).click({ timeout: 8000 }).catch(() => errors.push(`${tag}: could not open ${t}`));
    if (w) await has(w);
    else await page.waitForSelector('[data-testid="model-canvas"]', { timeout: 20000 }).catch(() => errors.push(`${tag}: no 3D picture after ${t} was tapped`));
    await page.waitForTimeout(w ? 400 : 2500);
    await shot(name);
    const at = await page.evaluate((x) => ({ head: [...document.querySelectorAll('[role="heading"],h1,h2')].some((e) => e.textContent === x && e.getBoundingClientRect().top < 80), menu: /Sleeve drawing/.test(document.body.innerText || '') }), t);
    if (!at.head) errors.push(`${tag}: the page of "${t}" does not say its name at the top`);
    if (at.menu) errors.push(`${tag}: the menu is still under the page of "${t}"`);
    await page.getByRole('button', { name: 'Back', exact: true }).first().click({ timeout: 8000 }).catch(() => errors.push(`${tag}: no Back on ${t}`));
    await has('Sleeve drawing');
  }
}

// What the phone app's web view shows: the building, and none of the page around it.
async function buildingAloneChecks(page, errors, theme) {
  await page.waitForSelector('[data-testid="model-canvas"]', { timeout: 25000 }).catch(() => errors.push('the building alone: no 3D picture'));
  if (/pt=in_app/.test(page.url())) {
    const g = await page.evaluate(() => ({ asked: window.__asked, up: window.__up, kept: Object.keys(localStorage).join() }));
    if (!g.asked) errors.push('the building in the app: the page never asked who is signed in');
    if (!g.up) errors.push('the building in the app: the page never told the app that it is up');
    if (g.kept) errors.push(`the building in the app: something was written down in the web view: ${g.kept}`);
  }
  await page.waitForTimeout(2500);
  if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `building-alone-${theme}.png`) });
  const t = await page.evaluate(() => document.body.innerText || '');
  for (const w of ['Quantities', 'Drawing files', 'Problems to check']) if (t.includes(w)) errors.push(`the building alone: the page around it is there too ("${w}")`);
  if (await page.getByRole('button', { name: 'Back', exact: true }).count()) errors.push('the building alone: a second Back button inside the app');
}

async function phoneChecks(page, route, errors) {
  const a = await page.evaluate(() => {
    const out = { overflow: document.documentElement.scrollWidth - window.innerWidth, small: [], tiny: [], clipped: [] };
    for (const el of document.querySelectorAll('body *')) {
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden') continue;
      const r = el.getBoundingClientRect();
      if (!r.width || !r.height) continue;
      const own = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
      if (own) {
        if (parseFloat(cs.fontSize) < 16) out.small.push(`${cs.fontSize} "${el.textContent.trim().slice(0, 30)}"`);
        if (r.right > window.innerWidth + 1 || r.left < -1) out.clipped.push(el.textContent.trim().slice(0, 30));
      }
      if (el.getAttribute('role') === 'button' || el.tagName === 'BUTTON') {
        if (el.getAttribute('aria-label') === 'Settings') continue;      // the app's own corner button, on every screen: 44 points and 8 more around it (CornerSettings)
        if (r.width < 48 || r.height < 48) out.tiny.push(`${Math.round(r.width)}x${Math.round(r.height)} "${(el.getAttribute('aria-label') || el.textContent || '').trim().slice(0, 30)}"`);
      }
    }
    return out;
  });
  if (a.overflow > 0) errors.push(`phone: the page scrolls sideways by ${a.overflow}px`);
  if (a.clipped.length) errors.push(`phone: text runs off the screen edge: ${a.clipped.slice(0, 3).join(' | ')}`);
  if (a.small.length) errors.push(`phone: text under 16px: ${a.small.slice(0, 3).join(' | ')}`);
  if (a.tiny.length) errors.push(`phone: buttons under 48x48: ${[...new Set(a.tiny)].slice(0, 4).join(' | ')}`);
  // A figure and its unit never split across two lines (1,525.8 LF is one thing).
  const body = await page.evaluate(() => document.body.innerText || '');
  if (/\d,?\d* (LF|SF)\b/.test(body)) errors.push('phone: a figure and its LF/SF unit can break across two lines');
  if (route === '/projects/p1/plan-tools?pt=unread') {
    // The one thing to do is on the first screen, whole.
    const b = await page.getByRole('button', { name: /^Read the drawings/ }).first().boundingBox();
    const vh = page.viewportSize().height;
    if (!b || b.y < 0 || b.y + b.height > vh) errors.push(`phone: "Read the drawings" is not fully on the first screen: ${JSON.stringify(b)}`);
  }
}

// ── THE 3D BUILDING, AS IT LOOKS (the opened viewer, on the invented newer-shape model) ─────────────────────────────
//
// Roy on the real model: "3d looks awful, doors opening aren't by doors, looks like a big mess". The mount smoke said the canvas drew;
// nothing said what was on it. Each check below is one thing a person sees, was measured FAILING on main (see the PR) and passes now:
// the building opens on ONE floor, not a heap of all of them; the lighter-walls note is on the first screen; the counts on screen are
// the counts IN THE FILE; a door is a door only where the file says kind "door"; room names do not pile on each other; a tap says
// what the part is and which drawing it is on; a floor is a few draw calls, not one per wall.
async function modelLookChecks(page, errors, phone, theme) {
  const tag = `3D building [${theme}${phone ? ', phone' : ''}]`;
  await page.waitForFunction(() => !(document.body.innerText || '').includes('Loading the building'), null, { timeout: 30000 }).catch(() => null);
  await page.waitForTimeout(600);
  const L1 = 'FLOOR_1';
  const first = await page.evaluate(() => {
    const body = document.body.innerText || '';
    const on = [...document.querySelectorAll('[role="radio"]')].filter((e) => e.getAttribute('aria-checked') === 'true').map((e) => (e.getAttribute('aria-label') || '').trim());
    const rooms = [...document.querySelectorAll('[data-testid="room-name"]')].filter((e) => getComputedStyle(e).display !== 'none')
      .map((e) => { const r = e.getBoundingClientRect(); return { t: e.textContent, l: r.left, t0: r.top, r: r.right, b: r.bottom }; });
    const info = window.__mvInfo ? window.__mvInfo() : null;
    const cv = document.querySelector('[data-testid="model-canvas"]');
    const cr = cv ? cv.getBoundingClientRect() : null;
    return { body, on, rooms, info, stageH: cr ? cr.height : 0, vh: window.innerHeight };
  });
  if (first.on.join() !== '1st floor') errors.push(`${tag}: it opens on "${first.on.join() || 'nothing'}", not on the 1st floor alone`);
  const note = 'Lighter walls: read from the drawing, length not confirmed';
  if (!first.body.includes(`${note}. ${V3_LIGHT(L1)} on this floor.`)) errors.push(`${tag}: the lighter-walls note with the file's count (${V3_LIGHT(L1)}) is not on the first screen`);
  for (const w of ['Doors', 'Windows', 'Openings in walls (no door drawn)', note]) if (!first.body.includes(w)) errors.push(`${tag}: the legend lacks "${w}"`);
  if (/Where a room's area is printed/.test(first.body)) errors.push(`${tag}: the legend still lists the printed-area boxes as a colour`);
  if (!first.info) errors.push(`${tag}: no draw-call counter (the viewer's test hook is missing)`);
  else {
    if (first.info.calls > 24) errors.push(`${tag}: ${first.info.calls} draw calls for one floor of ${V3_PARTS.length} parts (want 24 or fewer: parts are merged per floor and look)`);
    if (first.info.drawnMeshes >= first.info.parts) errors.push(`${tag}: ${first.info.drawnMeshes} meshes for ${first.info.parts} parts: nothing was merged`);
  }
  // THE PLAN UNDER THE FLOOR: printed only on the floor the server named one for, and the page says whose drawing it is.
  const prints = await page.waitForFunction(() => { const i = window.__mvInfo && window.__mvInfo(); return i && i.prints && i.prints.length ? i.prints : null; }, null, { timeout: 8000 }).then((h) => h.jsonValue()).catch(() => []);
  if (prints.join() !== 'FLOOR_1') errors.push(`${tag}: the server named a plan drawing for the 1st floor only; the viewer printed one on "${prints.join() || 'nothing'}"`);
  if (!/architect's own floor plan, drawing A-101\.00/.test(first.body)) errors.push(`${tag}: the page does not say which drawing lies under the floor`);
  if (!first.body.includes('It is not the floor slab.')) errors.push(`${tag}: the page does not say the board is only a stand`);
  // THE NAMES ARE ON THEIR PLACES: each name's dot is within 2px of a fresh projection of the place it names, and no name sits under the
  // floor's name or the note. (Names used to be placed with the PREVIOUS frame's camera: on a phone's first open they were 74px off.)
  const checkNames = async (when) => {
    await page.waitForTimeout(900);
    const n = await page.evaluate(() => (window.__mvNames ? window.__mvNames() : null));
    if (!n) { errors.push(`${tag}: no name-position measure (${when})`); return; }
    if (!n.length) errors.push(`${tag}: no names on the picture (${when})`);
    const worst = n.reduce((m, x) => (x.err > m.err ? x : m), { err: 0, text: '' });
    if (worst.err > 2) errors.push(`${tag}: the name "${worst.text}" is ${worst.err.toFixed(1)}px from the place it names (${when}; want 2px or less)`);
    for (const x of n) {
      if (x.underChip) errors.push(`${tag}: the name "${x.text}" sits under the floor's name (${when})`);
      if (x.overOther) errors.push(`${tag}: the name "${x.text}" sits on another name or its dot (${when})`);
      if (x.underNote) errors.push(`${tag}: the name "${x.text}" sits under the apartments note (${when})`);
    }
  };
  await checkNames('first open');
  // THE FLOOR BUTTONS DO NOT MOVE when "All" is tapped, and a floor picked from the stack has its names again.
  const allAt = () => page.evaluate(() => { const e = [...document.querySelectorAll('[role="radio"]')][0]; const c = document.querySelector('[data-testid="model-canvas"]'); return e && c ? e.getBoundingClientRect().top - c.getBoundingClientRect().top : NaN; });
  const before = await allAt();
  const chips = page.locator('[role="radio"]');
  await chips.nth(0).click({ timeout: 4000 }).catch(() => null);
  await page.waitForTimeout(700);
  const after = await allAt();
  if (!(Math.abs(after - before) < 1)) errors.push(`${tag}: the floor buttons moved ${Math.round(after - before)}px when "All" was tapped`);
  await chips.nth(1).click({ timeout: 4000 }).catch(() => null);
  await checkNames('a floor picked after "All"');
  // 1. THE NAMES ARE THE APARTMENTS, once each. A room word printed all over the floor ("Bathroom") is not shown by default.
  const shown = first.rooms.map((r) => r.t);
  for (const apt of ['1A', '1B', '1C']) if (!shown.includes(apt)) errors.push(`${tag}: the apartment name ${apt} is not on the floor (shows: ${shown.join(', ') || 'nothing'})`);
  const said = new Set();
  for (const t of shown) { if (said.has(t)) errors.push(`${tag}: the name "${t}" is shown more than once on the floor`); said.add(t); }
  if (shown.some((t) => /bathroom|kitchenette/i.test(t))) errors.push(`${tag}: a room name printed over and over is shown by default (${shown.join(', ')})`);
  // 2. THE FLOOR FILLS A PHONE'S PICTURE one way or the other (the picture keeps one height for every floor, so the buttons never move),
  // and no part of it runs off the picture.
  if (phone && first.info && !first.info.fill) errors.push(`${tag}: the viewer does not measure how much of the picture the floor covers`);
  if (phone && first.info && first.info.fill && ((first.info.fill.w < 0.85 && first.info.fill.h < 0.7) || !first.info.fill.inside)) {
    errors.push(`${tag}: the floor covers ${Math.round(first.info.fill.w * 100)}% of the picture's width and ${Math.round(first.info.fill.h * 100)}% of its height (want 85% or 70%, and nothing cut off)`);
  }
  // 5. THE STRUCTURE (framing, beams) is muted until asked for, and there is a button to ask.
  await page.getByText('More ways to look', { exact: true }).first().click().catch(() => null);
  const ways = await page.waitForFunction(() => (document.body.innerText || '').includes('Show the structure in colour'), null, { timeout: 4000 }).then(() => true).catch(() => false);
  if (!ways) errors.push(`${tag}: no button to show the structure in colour under "More ways to look"`);
  await page.getByText('More ways to look', { exact: true }).first().click().catch(() => null);
  // THE LINES UNDER THE PICTURE name what is drawn, with no figure a person could take for the floor's own count, and say what may be missing.
  const under = first.body.split('Drawings that disagree')[0];      // (that list, further down, quotes the door schedule's own counts)
  if (/\d+ (walls|doors|windows)\b/.test(under)) errors.push(`${tag}: a number of walls, doors or windows stands under the picture (${(under.match(/.{0,60}\d+ (walls|doors|windows)\b.{0,60}/) || [])[0]}): what is drawn is not the floor's own count`);
  if (!first.body.includes('Some doors and windows may be missing or wrong.')) errors.push(`${tag}: nothing under the picture says that doors and windows may be missing or wrong`);
  if (!/Drawing A-101\.00/.test(first.body)) errors.push(`${tag}: no tag on the picture says which drawing the floor was read from`);
  // 4. COLUMNS have their own look: a legend line, a tap sentence, a count in the caption, and are never counted as walls.
  if (!first.body.includes('Columns (concrete)')) errors.push(`${tag}: the legend has no line for columns`);
  for (let i = 0; i < first.rooms.length; i++) for (let j = i + 1; j < first.rooms.length; j++) {
    const a = first.rooms[i]; const b = first.rooms[j];
    if (a.l < b.r && b.l < a.r && a.t0 < b.b && b.t0 < a.b) errors.push(`${tag}: room names "${a.t}" and "${b.t}" sit on each other`);
  }
  // A TAP says what it is and which drawing it is on. A door: only from the part of kind "door".
  const tapSays = async (kind) => {
    // the answer to the last tap stands on the picture until it is closed (or another part is tapped beside it)
    await page.evaluate(() => { const b = document.querySelector('[aria-label="Close this answer"]'); if (b) b.click(); });
    await page.evaluate(() => document.querySelector('[data-testid="model-canvas"]').scrollIntoView({ block: 'center' }));
    await page.waitForTimeout(150);
    const at = await page.evaluate((k) => (window.__mvPartAt ? window.__mvPartAt(k) : null), kind);
    if (!at) return null;
    if (!at) return null;
    await page.mouse.click(at.x, at.y);
    await page.waitForTimeout(250);
    // The answer takes a third of the picture at most and never lies over what was tapped; the rest of a long one is behind "More".
    const lies = await page.evaluate(([x, y]) => {
      const c = document.querySelector('[aria-label="Close this answer"]'); const p = document.querySelector('[data-testid="model-canvas"]').getBoundingClientRect();
      const r = c && c.parentElement.getBoundingClientRect();
      return r && { share: r.height / p.height, over: x > r.left && x < r.right && y > r.top && y < r.bottom };
    }, [at.x, at.y]);
    if (lies && (lies.share > 0.34 || lies.over)) errors.push(`${tag}: the answer to a tap (${kind}) takes ${Math.round(lies.share * 100)}% of the picture${lies.over ? ' and covers what was tapped' : ''}`);
    await page.evaluate(() => { const b = document.querySelector('[aria-label="Show all of this answer"]'); if (b) b.click(); });
    await page.waitForTimeout(120);
    // the tapped part's card and the whole answer under it, not the standing lighter-walls note that shares the live-region marking
    return page.evaluate(() => [...[...document.querySelectorAll('[aria-label="Show less of this answer"]')].map((e) => e.parentElement), ...document.querySelectorAll('[aria-live]')].map((e) => e.innerText.replace(/\s+/g, ' ').trim())
      .filter((t) => t.length > 6 && !/^Lighter walls: read from the drawing, length not confirmed\. \d+ (on this floor|in the building)\.$/.test(t)).sort((a, b) => b.length - a.length).join(' | '));
  };
  const door = await tapSays('door');
  if (!door || !/^Door, 1st floor\. Its size was not read\. The open door is shown the way the drawing draws it\./.test(door.split(' | ').find((t) => /^Door/.test(t)) || '')
      || !/Drawing A-101\.00\./.test(door)) errors.push(`${tag}: tapping a door did not say "Door, 1st floor. Its size was not read. ... Drawing A-101.00." (got: ${String(door).slice(0, 160)})`);
  const gap = await tapSays('opening');
  if (!gap || !/Opening in a wall, 1st floor\. No door is drawn here\. Its size was not read\./.test(gap) || /^Door/.test(gap)) errors.push(`${tag}: tapping a gap did not say it is an opening with no door (got: ${String(gap).slice(0, 160)})`);
  const col = await tapSays('column');
  if (!col || !/Column, 1st floor\.( Its height is not confirmed\.)? Drawing A-101\.00\./.test(col)) errors.push(`${tag}: tapping a column did not say "Column, 1st floor. Drawing A-101.00." (got: ${String(col).slice(0, 160)})`);
  const lw = await tapSays('lighter wall');
  if (!lw || !/Lighter wall: read from the drawing, length not confirmed\./.test(lw) || !/Drawing A-101\.00\./.test(lw)) errors.push(`${tag}: tapping a lighter wall did not say why it is lighter and which drawing (got: ${String(lw).slice(0, 160)})`);
  // The answer stands on the picture and can be closed.
  await page.locator('[aria-label="Close this answer"]').first().click({ timeout: 3000 }).catch(() => null);
  await page.waitForTimeout(150);
  if (await page.evaluate(() => [...document.querySelectorAll('[aria-live]')].some((e) => /^Wall, 1st floor/.test(e.innerText)))) errors.push(`${tag}: the answer to a tap could not be closed`);
  // THE WALK: one tap goes inside, over the whole window; one can move; "Leave" gives the building back as it was.
  await page.waitForTimeout(400);                 // (right after an answer is closed the walk button lets the second half of a double tap pass)
  const outside = await page.evaluate(() => { const c = document.querySelector('[data-testid="model-canvas"] canvas'); return c && [c.clientWidth, c.clientHeight].join(); });
  await page.getByText('Walk through', { exact: true }).first().click().catch(() => null);
  await page.waitForFunction(() => window.__mvWalk && window.__mvWalk.me.mode && !window.__mvWalk.me.busy(), null, { timeout: 15000 }).catch(() => null);
  await page.waitForTimeout(400);
  const within = await page.evaluate(() => {
    const w = document.querySelector('[data-testid="walk"]'); const r = w && w.getBoundingClientRect(); const me = window.__mvWalk && window.__mvWalk.me;
    return { full: !!r && r.width >= window.innerWidth && r.height >= window.innerHeight, words: w ? w.innerText.replace(/\s+/g, ' ') : '', at: me && [me.i, me.x, me.z] };
  });
  if (!within.full || !within.at || !/Leave/.test(within.words) || !/1st floor/.test(within.words)) errors.push(`${tag}: "Walk through" should go inside on the 1st floor, over the whole window, with "Leave" in sight (${JSON.stringify(within).slice(0, 200)})`);
  await page.keyboard.down('w');
  await page.waitForFunction((q) => { const me = window.__mvWalk && window.__mvWalk.me; return me && q && Math.hypot(me.x - q[1], me.z - q[2]) > 0.6; }, within.at, { timeout: 10000 }).catch(() => null);
  await page.keyboard.up('w');
  const moved = await page.evaluate(() => { const me = window.__mvWalk && window.__mvWalk.me; return me && [me.i, me.x, me.z]; });
  if (within.at && (!moved || Math.hypot(moved[1] - within.at[1], moved[2] - within.at[2]) < 0.5)) errors.push(`${tag}: in the walk the W key did not move the person`);
  await page.getByText('Leave', { exact: true }).first().click().catch(() => null);
  await page.waitForTimeout(500);
  const back = await page.evaluate(() => { const c = document.querySelector('[data-testid="model-canvas"] canvas'); return document.querySelector('[data-testid="walk"]') ? 'still inside' : c && [c.clientWidth, c.clientHeight].join(); });
  if (back !== outside) errors.push(`${tag}: "Leave" should give the building back as it was (${outside} before, ${back} after)`);
  // A printed box that serves two floors reads "2M,3M": each floor shows only its own.
  for (const [chip, want2] of [['2nd floor', '2M'], ['3rd floor', '3M']]) {
    await page.click(`[role="radio"][aria-label="${chip}"]`).catch(() => null);
    await page.waitForTimeout(1500);
    const names = await page.evaluate(() => [...document.querySelectorAll('[data-testid="room-name"]')].filter((e) => getComputedStyle(e).display !== 'none').map((e) => e.textContent));
    await checkNames(`on the ${chip}`);
    if (!names.includes(want2) || names.some((t) => /,/.test(t))) errors.push(`${tag}: on the ${chip} the apartment should be named "${want2}" alone (shows: ${names.join(', ') || 'nothing'})`);
  }
  // THE OLD SHAPE opens too: the city-filed set is a model made before windows and doors existed (no kinds at all).
  await page.getByText('City-filed drawings', { exact: true }).first().click().catch(() => null);
  await page.waitForFunction(() => (document.body.innerText || '').includes('Loading the building') === false
    && [...document.querySelectorAll('[role="radio"]')].some((e) => e.getAttribute('aria-checked') === 'true'), null, { timeout: 20000 }).catch(() => null);
  await page.waitForTimeout(600);
  const old = await page.evaluate(() => ({
    on: [...document.querySelectorAll('[role="radio"]')].filter((e) => e.getAttribute('aria-checked') === 'true').map((e) => (e.getAttribute('aria-label') || '').trim()),
    body: document.body.innerText || '',
    canvas: !!document.querySelector('[data-testid="model-canvas"]'),
  }));
  // Changing the set of drawings keeps the floor the person is on (the 3rd, from the check above).
  if (!old.canvas || old.on.join() !== '3rd floor') errors.push(`${tag}: the older-shaped model did not keep the 3rd floor (opened on "${old.on.join()}")`);
  if (/(^|\n)(Doors|Windows)(\n|$)|Lighter walls: read from/.test(old.body)) errors.push(`${tag}: the older-shaped model (no doors, no windows) is shown with doors, windows or lighter walls`);
}

// THE SLEEVE DRAWING: picture first, the hole size once, what the engineer decides, the numbered ends, the files, and never a word that says "build it".
// THE PROBLEMS, ANSWERED: the invented long list, each place with the server's mark of what it showed.
const marked = (i) => ({ ...i, shown: `mark-${i.id}`, engineer: i.status !== 'within_tolerance', ...(i.places ? { places: i.places.map(marked) } : {}) });
const UNREAD = (id, what, why, crosses, key) => ({ id, what, why, crosses, track: PLAN_TOOLS.clash_long.items[0].track, level: null, picture_key: key,
  crop: { page_id: 'pg1', sheet: 'A-1', box: [40, 155, 160, 245], tint_of: 'unread', tint: [[[60, 170], [140, 170], [140, 200], [60, 200]]], marks: crosses ? [[100, 200, 3]] : [], hits: [], member: [], runs: [] } });
const ANSWER_LIST = { ...PLAN_TOOLS.clash_long, items: PLAN_TOOLS.clash_long.items.map(marked), not_checked: [...(PLAN_TOOLS.clash_long.not_checked || []),
  UNREAD('unread-1', 'Check on site: floor 1, near STORAGE ROOM, plan A-1', 'A pipe goes through what looks like a hatched shape on S-1. The app does not know this drawing style: look at it on the structural plan, S-1. Crosses it on the drawing: gas pipe (P-1).', true,
    'Yellow: the area the app could not read. Pink rings: the pipes or holes drawn at it.'),
  UNREAD('unread-2', 'Diagonal hatching with dashed edges not checked as concrete: floor 1, plan A-1', 'Diagonal hatching with dashed edges (3 areas) was not checked as concrete.', false, 'Yellow: the area the app could not read.')].map((n) => (n.id ? marked(n) : n)) };

const TRACK = PLAN_TOOLS.clash_long.items[0].track;
const HATCH_Q = (id, title, sheets, count, more = {}) => ({ id, kind: 'hatch_style', track: TRACK, style: 'x', title, question: 'What does this hatching mean on the structural drawings?', sheets, count, places: [], hint: null, legend: null, crossed: 1,
  geometry_hash: `g-${id}`, answers: [['below', 'Concrete wall below'], ['here', 'Concrete wall on this floor'], ['not', 'Not concrete'], ['not_sure', 'Not sure']].map(([value, label]) => ({ value, label })), ...more });
const HATCH_QS = [HATCH_Q('hatch_a1', 'diagonal hatching with dashed edges', ['S-101', 'S-102'], 24, { hint: 'The same kind of hatching elsewhere in this set lies on walls that S-103 draws.', places: [{}, {}, {}], legend: { sheet: 'S-001', words: 'NEW WORK', box: [0, 0, 9, 9], page_id: 'pg1' } }),
  HATCH_Q('hatch_b2', 'light cross hatching with solid edges', ['S-102'], 1)];
const HATCH_LIST = { ...ANSWER_LIST, hatch_asked: HATCH_QS.map((q) => ({ id: q.id, track: q.track })), not_checked: [...ANSWER_LIST.not_checked.filter((n) => n.id !== 'unread-2'), ...[
  ['unread-h1', 'Check on site: floor 1, near LOBBY, plan A-1', 'hatch_a1', true], ['unread-h2', 'Check on site: floor 2, near OFFICE, plan A-2', 'hatch_a1', true], ['unread-h3', 'Cross hatching not checked as concrete: floor 2, plan A-2', 'hatch_b2', false]]
  .map(([id, what, q, crosses]) => ({ ...marked(UNREAD(id, what, 'A pipe goes through what looks like a hatched shape on S-101.', crosses, 'Yellow: the area the app could not read.')), hatch_questions: [q] }))] };
// the same list, some of whose places people always said are fine (backend lib/plan_clash_learn.py)
const USUAL_IDS = ANSWER_LIST.items.filter((i) => i.track === TRACK).flatMap((i) => (i.places && i.places.length ? i.places : [i])).filter((p) => p.status === 'within_tolerance').slice(0, 4).map((p) => p.id);
const USUAL_LIST = { ...ANSWER_LIST, usual: [{ one: 'pipe drawn beside concrete', many: 'pipes drawn beside concrete', line: 'Not asked one by one: people on your jobs always said these are fine.', ids: USUAL_IDS }] };

/** The city answered with another place when the address came in, and nobody looked yet: the project's page asks for a look, and the address can be looked up as it is. */
async function addressToCheck(page, errors, theme, phone) {
  const bad = (w) => errors.push(`address to check [${theme}${phone ? ', phone' : ''}]: ${w}`);
  const shot = async (name) => { if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `check-${name}-${phone ? 'phone-' : ''}${theme}.png`) }); };
  if (!await page.getByText('Change address', { exact: true }).first().waitFor({ timeout: 15000 }).then(() => true).catch(() => false)) bad('an address that is known has no "Change address"');
  seen.addressToCheck = true;
  try {
    await page.reload({ waitUntil: 'domcontentloaded' });
    const button = page.getByText('Check the address', { exact: true }).first();
    await button.waitFor({ timeout: 20000 }).catch(() => bad('nothing asks to check it'));
    await shot('page');
    await button.click({ timeout: 8000 }).catch(() => bad('the window did not open'));
    await page.waitForTimeout(500);
    if (!await page.getByText(/no building number yet, and city records may be missing/).first().isVisible().catch(() => false)) bad('the window does not say why');
    await shot('why');
    await page.getByText('Look it up', { exact: true }).last().click({ timeout: 5000 }).catch(() => bad('the address cannot be looked up as it is'));
    if (!await page.getByText('Is this the right place?', { exact: true }).last().waitFor({ timeout: 8000 }).then(() => true).catch(() => false)) bad('the look-up of the same address showed nothing');
  } finally {
    seen.addressToCheck = false;
  }
}

async function usualChecks(page, errors, theme, phone) {
  const tag = `usually fine [${theme}${phone ? ', phone' : ''}]`;
  const bad = (w) => errors.push(`${tag}: ${w}`);
  const shot = async (name) => { if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `usual-${name}-${theme}.png`) }); };
  const text = () => page.evaluate(() => document.body.innerText || '');
  const has = (w) => page.waitForFunction((x) => (document.body.innerText || '').includes(x), w, { timeout: 15000 }).then(() => true).catch(() => { bad(`never showed "${w}"`); return false; });
  const button = (name) => page.getByRole('button', { name }).filter({ visible: true }).first();
  const tap = (name) => button(name).click({ timeout: 8000 }).catch(() => bad(`could not tap ${name}`));
  const sent = seen.problemAnswers.sent;
  const N = USUAL_IDS.length;
  if (N < 3) { bad('the made-up list has too few places for this'); return; }
  await page.getByText('Problems to check', { exact: true }).first().waitFor({ timeout: 20000 }).catch(() => null);
  await page.waitForTimeout(1200);
  if (phone) await tap(/^Problems to check(\. |$)/);
  await page.getByText('City-filed drawings', { exact: true }).first().click({ timeout: 8000 }).catch(() => bad('no way to the other drawings'));
  await page.waitForTimeout(700);
  if (!/of \d+ answered/.test(await text())) await tap(/^Problems to check(\. |$)/);
  const title = (n) => `Usually fine: ${n} pipes drawn beside concrete`;
  await has(title(N));
  await has(`${N} of them are at the end of the list, under \u201cUsually fine\u201d.`);
  await has('Not asked one by one: people on your jobs always said these are fine.');
  const total = Number(((await text()).match(/of (\d+) answered/) || [])[1]);
  await page.waitForTimeout(600);
  const line = () => button(new RegExp(`^Usually fine: \\d+ pipes`));
  if ((await line().getAttribute('aria-expanded', { timeout: 8000 }).catch(() => '')) !== 'false') bad('it is open before anybody opened it');
  await line().evaluate((e) => e.scrollIntoView({ block: 'center' })).catch(() => bad('the line is not there'));
  await shot('0-closed');
  await line().click({ timeout: 8000 }).catch(() => bad('it does not open'));
  await has(`What are these ${N} places?`);
  await page.waitForTimeout(1800);       // it comes up by itself: it is the last line, and would open under the edge of the screen
  const all = await page.evaluate(() => {
    const at = (e) => e && e.getBoundingClientRect();
    const on = (r) => r && r.width && r.bottom > 0 && r.top < window.innerHeight;
    const pic = [...document.querySelectorAll('[aria-label*="The plan at this place"]')].map(at).find(on);
    const ks = ['Real problem', 'Not a problem', 'Ask the engineer'].map((w) => [...document.querySelectorAll('[role="button"]')].filter((b) => (b.getAttribute('aria-label') || '').startsWith(`${w}. Usually fine`)).map(at).find(on));
    return { pic: pic && [pic.top, pic.bottom], ks: ks.map((k) => k && [k.top, k.bottom]), vh: window.innerHeight };
  });
  await shot('1-open');
  if (!all.pic || all.ks.some((k) => !k)) bad(`the picture or an answer is missing: ${JSON.stringify(all)}`);
  else if (all.vh >= 780 && (all.pic[0] < 0 || all.ks.some((k) => k[1] > all.vh))) bad(`the picture and the three answers do not fit one screen: ${JSON.stringify(all)}`);
  // each of them can be opened by itself
  await tap(new RegExp(`^See the ${N} places`));
  await page.waitForTimeout(500);
  await shot('2-places');
  await tap(new RegExp('^Hide the places'));
  await page.waitForTimeout(400);
  await tap(/^Not a problem\. Usually fine/);
  await has(`You said: Not a problem, for all ${N} places`);
  await has(`${N} of ${total} answered`);
  await page.waitForTimeout(900);
  if (!sent.length || sent[0].items.length !== N || sent[0].items.some((i) => !USUAL_IDS.includes(i.id))) bad(`one tap sent ${JSON.stringify(sent.map((x) => x.items.length))}`);
  if ((await text()).includes('Usually fine:')) bad('the line stays when all of it is answered');
  await shot('3-answered');
  await tap(/^Undo: /);
  await has(title(N));
  await has(`0 of ${total} answered`);
  await page.waitForTimeout(900);
  // one of them by itself: the rest stay in the line
  if (!(await text()).includes(`Hide the places`)) { if (!(await text()).includes(`What are these ${N} places?`)) await line().click({ timeout: 8000 }).catch(() => null); await tap(new RegExp(`^See the ${N} places`)); }
  await page.waitForTimeout(500);
  const first = ANSWER_LIST.items.flatMap((i) => (i.places && i.places.length ? i.places : [i])).find((p) => p.id === USUAL_IDS[0]);
  await page.locator('[role="button"][aria-expanded="false"]').filter({ hasText: first.title.slice(0, 24) }).filter({ visible: true }).last().click({ timeout: 8000 }).catch(() => bad('a place in it does not open'));
  await has('What is it?');
  await page.waitForTimeout(700);
  await button(/^Real problem\. (?!Usually)/).click({ timeout: 8000 }).catch(() => bad('a place in it cannot be answered'));
  await has(`1 of ${total} answered`);
  await has(title(N - 1));
  await page.waitForTimeout(900);
  await shot('4-one');
  const t = await text();
  if (PLAN_TOOLS_NEVER.test(t)) bad(`jargon: ${(t.match(PLAN_TOOLS_NEVER) || [])[0]}`);
  if (/\bsafe\b/i.test(t)) bad('it says that a place is safe');
}

const hatchNow = (q) => {
  const k = seen.hatch.kept[q.id];
  return { ...q, number: 1, of: 2, rev: k ? k.rev : 0, answer: k ? k.answer : null, evidence_hash: `${q.id}@${k ? k.rev : 0}`, provenance: k ? 'answered by Stub Person, Admin, December 27, 2026' : null };
};

async function hatchChecks(page, errors, theme, phone) {
  const tag = `what is this hatching [${theme}${phone ? ', phone' : ''}]`;
  const bad = (w) => errors.push(`${tag}: ${w}`);
  const shot = async (name) => { if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `answers-h${name}-${theme}.png`) }); };
  const text = () => page.evaluate(() => (document.body.innerText || '').replace(/[\u2060]/g, '').replace(/\u2011/g, '-').replace(/\u00a0/g, ' '));
  const has = async (w) => { for (let k = 0; k < 150; k++) { if ((await text()).includes(w)) return true; await page.waitForTimeout(100); } bad(`never showed "${w}"`); return false; };
  const button = (name) => page.getByRole('button', { name }).filter({ visible: true }).first();
  const tap = (name) => button(name).click({ timeout: 8000 }).catch(() => bad(`could not tap ${name}`));
  const rest = () => page.waitForTimeout(900);
  const { sent } = seen.hatch;
  const came = async (n) => { for (let k = 0; k < 100 && sent.length < n; k++) await page.waitForTimeout(100); if (sent.length !== n) bad(`${sent.length} answers were sent, not ${n}`); };
  const mine = (n) => !n.track || n.track === TRACK;
  const total = HATCH_LIST.items.filter(mine).reduce((n, i) => n + (i.places ? i.places.length : 1), 0) + 1 + HATCH_QS.length;      // one area on its own, and each question once
  await page.getByText('Problems to check', { exact: true }).first().waitFor({ timeout: 20000 }).catch(() => null);
  await page.waitForTimeout(1200);
  if (phone) await tap(/^Problems to check(\. |$)/);
  await page.getByText('City-filed drawings', { exact: true }).first().click({ timeout: 8000 }).catch(() => bad('no way to the other drawings'));
  await page.waitForTimeout(700);
  if (!/of \d+ answered/.test(await text())) await tap(/^Problems to check(\. |$)/);
  await has(`0 of ${total} answered`);
  // they did not load: said, no line of the list is gone, and one tap asks again
  await has('The questions about hatching did not load. The list itself is complete.');
  for (const w of ['near STORAGE ROOM', 'near LOBBY', 'near OFFICE', 'Cross hatching not checked']) if (!(await text()).includes(w)) bad(`with the questions missing, "${w}" is not on the list`);
  await button(/^Load the questions about hatching again$/).scrollIntoViewIfNeeded().catch(() => null);
  await shot('0-not-loaded');
  await tap(/^Load the questions about hatching again$/);
  await has('24 places on S-101 and S-102.');
  const t0 = await text();
  if (t0.includes('did not load')) bad('it still says that they did not load');
  if (t0.split('What is this hatching?').length !== 3) bad(`${t0.split('What is this hatching?').length - 1} questions are shown, not 2`);
  if (t0.includes('near LOBBY') || t0.includes('near OFFICE')) bad('an area that a question stands for is asked about a second time');
  if (t0.indexOf('What is this hatching?') > t0.indexOf('near STORAGE ROOM')) bad('the questions do not come first in their section');
  await tap(/Diagonal hatching with dashed edges\. 24 places/);
  await has('One tap answers all 24 places.');
  await page.waitForFunction(() => !!document.querySelector('[aria-label*="The plan at this place"] img'), null, { timeout: 15000 }).catch(() => bad('no picture over the question'));
  await rest();
  await page.evaluate(() => { const e = [...document.querySelectorAll('[aria-label*="The plan at this place"]')].pop(); if (e) window.scrollBy(0, 0), e.scrollIntoView({ block: 'start' }); });
  await page.waitForTimeout(300);
  await shot('1-question');
  const seenAll = await page.evaluate(() => ['Concrete wall below', 'Concrete wall on this floor', 'Not concrete', 'Not sure'].map((w) => {
    const b = [...document.querySelectorAll('[role="button"]')].find((e) => (e.getAttribute('aria-label') || '').startsWith(`${w}. `) && e.getBoundingClientRect().width);
    const r = b && b.getBoundingClientRect();
    return r && [Math.round(r.width), Math.round(r.height), b.scrollWidth > b.clientWidth + 1];
  }));
  if (seenAll.some((r) => !r || r[0] < 240 || r[1] < 48 || r[2])) bad(`an answer is missing, narrow, low or cut: ${JSON.stringify(seenAll)}`);
  const small = await page.evaluate(() => [...document.querySelectorAll('[role="button"][aria-label*="hatching"] *, [aria-live] *')].filter((e) => !e.children.length && e.textContent.trim() && e.getBoundingClientRect().width && parseFloat(getComputedStyle(e).fontSize) < 16).map((e) => e.textContent.slice(0, 40)));
  if (small.length) bad(`words under 16 points: ${small.join(' | ')}`);
  await tap(/^See the places on this list \(2\)$/);
  await has('near LOBBY');
  if (!(await text()).includes('The question above is about this place too.')) bad('a covered area does not say which question it belongs to');
  await tap(/near LOBBY/);
  await rest();
  if (await page.getByRole('button', { name: /^Real problem\. .*LOBBY/ }).filter({ visible: true }).count()) bad('a covered area has answers of its own');
  await shot('2-covered');
  // one tap: it shows at once, says from when it counts, and is one of the count
  await tap(/^Concrete wall below\. /);
  await has('You said: Concrete wall below');
  await has('This counts from the next reading of the drawings.');
  await has(`1 of ${total} answered`);
  await came(1);
  if (sent[0] && (sent[0].id !== 'hatch_a1' || sent[0].answer !== 'below' || sent[0].rev !== 0 || sent[0].evidence_hash !== 'hatch_a1@0')) bad(`it sent ${JSON.stringify(sent[0])}`);
  await rest();
  await shot('3-answered');
  await tap(/^Undo: /);
  await has(`0 of ${total} answered`);
  await came(2);
  await rest();
  // "Not sure" is an answer that leaves it open
  await tap(/^Not sure\. /);
  await has('The question stays open.');
  await has(`0 of ${total} answered`);
  await came(3);
  await rest();
  // no connection: kept, and sent later
  await page.context().setOffline(true);
  if (!(await button(/^Not concrete\. .*(cross|24 places)/i).count())) await tap(/Light cross hatching/);
  await rest();
  await tap(/^Not concrete\. /);
  await has('You are offline. Your answer is kept here');
  await has('The engineer still decides this.');
  await rest();
  await shot('4-offline');
  if (sent.length !== 3) bad('something was sent without a connection');
  await page.context().setOffline(false);
  await came(4);
  await has(`1 of ${total} answered`);
  await rest();
  // somebody else was first
  seen.hatch.taken = true;
  if (!(await button(/^Concrete wall on this floor\. /).count())) await tap(/Diagonal hatching with dashed edges\. 24 places/);
  await rest();
  await tap(/^Concrete wall on this floor\. /);
  await has('Ann Stub answered this question since your screen loaded');
  await has(`2 of ${total} answered`);
  await rest();
  await shot('5-somebody-else');
  await tap('Look at it');
  await has('Answered: Concrete wall below');
  await rest();
  await tap(/^Change the answer\. .*Diagonal/);
  await tap(/^Concrete wall on this floor\. .*Diagonal/);
  await came(6);
  await has('You said: Concrete wall on this floor');
  await rest();
  await shot('6-answered');
  const t9 = await text();
  if (!t9.includes('Answered (2)')) bad('the two are not under "Answered (2)"');
  if (!t9.includes('near STORAGE ROOM')) bad('the area no question stands for lost its place');
  if (PLAN_TOOLS_NEVER.test(t9)) bad(`jargon: ${(t9.match(PLAN_TOOLS_NEVER) || [])[0]}`);
  if (/\bsafe\b/i.test(t9)) bad('it says that a place is safe');
}

async function problemAnswerChecks(page, errors, theme, phone) {
  const tag = `answering the problems [${theme}${phone ? ', phone' : ''}]`;
  const bad = (w) => errors.push(`${tag}: ${w}`);
  const shot = async (name) => { if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `answers-${name}-${theme}.png`) }); };
  const text = () => page.evaluate(() => document.body.innerText || '');
  const has = (w) => page.waitForFunction((x) => (document.body.innerText || '').includes(x), w, { timeout: 15000 }).then(() => true).catch(() => { bad(`never showed "${w}"`); return false; });
  const button = (name) => page.getByRole('button', { name }).first();
  const tap = (name) => button(name).click({ timeout: 8000 }).catch(() => bad(`could not tap ${name}`));
  const track = ANSWER_LIST.items[0].track;
  const total = ANSWER_LIST.items.filter((i) => i.track === track).reduce((n, i) => n + (i.places ? i.places.length : 1), 0)
    + ANSWER_LIST.not_checked.filter((n) => n.id && n.crop && n.crosses && (!n.track || n.track === track)).reduce((n, p) => n + (p.places || 1), 0);
  const sent = seen.problemAnswers.sent;
  const came = async (f) => { for (let k = 0; k < 100 && !f(); k++) await page.waitForTimeout(100); return f(); };      // the screen says it at once, the server hears it in turn
  if (phone) {
    // come in as a person does, from the list of jobs: then the round settings button stands in the corner of these pages too
    await page.goto(new URL('/projects', page.url()).href, { waitUntil: 'domcontentloaded' });
    await page.getByText(PROJECT.name, { exact: true }).first().click({ timeout: 25000 }).catch(() => bad('no way in from the list of jobs'));
    await page.getByText('Takeoff & Model', { exact: true }).first().click({ timeout: 25000 }).catch(() => bad('no way in from the page of the job'));
    for (const [row, title] of [['Quantities', 'Quantities'], ['Drawings that disagree', 'Drawings that disagree'], ['Sleeve drawing', 'Sleeve drawing'], ['Drawing files', 'Drawing files'], ['3D building', '3D building'], ['Problems to check', 'Problems to check']]) {
      await page.getByRole('button', { name: new RegExp(`^${row}(\\. |$)`) }).first().click({ timeout: 20000 }).catch(() => bad(`could not open ${row}`));
      await page.waitForTimeout(700);
      const top = await page.evaluate((t) => {
        const seenBox = (e) => { const r = e.getBoundingClientRect(); return r.width && r.height && r.top < 120 ? r : null; };
        const range = (e) => { const g = document.createRange(); g.selectNodeContents(e); return g.getBoundingClientRect(); };
        const head = [...document.querySelectorAll('[role="heading"],h1,h2')].filter((e) => e.textContent === t && seenBox(e))[0];
        const gear = [...document.querySelectorAll('[aria-label="Settings"]')].map(seenBox).find(Boolean);
        const back = [...document.querySelectorAll('[aria-label="Back"]')].map(seenBox).find(Boolean);
        const h = head && range(head);
        return { gear: !!gear, back: back && [back.left, back.right], head: h && [h.left, h.right], gearAt: gear && [gear.left, gear.right], cut: !!head && head.scrollHeight > head.clientHeight + 2 };
      }, title);
      if (!top.gear) bad(`${title}: the settings button is not there, so nothing was checked`);
      else if (!top.head || !top.back || top.head[1] > top.gearAt[0] - 4 || top.head[0] < top.back[1] - 1 || top.cut) bad(`${title}: the title, Back and the settings button do not fit side by side: ${JSON.stringify(top)}`);
      if (title === '3D building' || title === 'Drawings that disagree') await shot(`8-head-${title.slice(0, 2)}`);
      await tap('Back');
      await page.waitForTimeout(400);
    }
  }
  await page.getByText('Problems to check', { exact: true }).first().waitFor({ timeout: 20000 }).catch(() => null);
  await page.waitForTimeout(1200);
  if (phone) await tap(/^Problems to check(\. |$)/);
  await page.getByText('City-filed drawings', { exact: true }).first().click({ timeout: 8000 }).catch(() => bad('no way to the other drawings'));
  await page.waitForTimeout(700);
  if (!/of \d+ answered/.test(await text())) await tap(/^Problems to check(\. |$)/);
  await has(`0 of ${total} answered`);
  await page.waitForTimeout(400);
  await shot('0-start');
  if (phone) await tap('Answer them one by one');
  await has('What is it?');
  await page.waitForFunction(() => !!document.querySelector('[aria-label*="The plan at this place"] img'), null, { timeout: 15000 }).catch(() => bad('no picture over the question'));
  await page.waitForTimeout(700);
  if (!phone) await page.getByText('What is it?', { exact: true }).first().evaluate((e) => e.scrollIntoView({ block: 'center' })).catch(() => null);      // a laptop opens the first one where it stands in the page
  // the picture and all three answers are on the screen together: nobody scrolls between looking and answering
  const seenAll = await page.evaluate(() => {
    const at = (e) => e && e.getBoundingClientRect();
    const pic = at(document.querySelector('[aria-label*="The plan at this place"]'));
    const ks = ['Real problem', 'Not a problem', 'Ask the engineer'].map((w) => at([...document.querySelectorAll('[role="button"]')].find((b) => (b.getAttribute('aria-label') || '').startsWith(`${w}. `))));
    return { pic: pic && [pic.top, pic.bottom], ks: ks.map((k) => k && [k.top, k.bottom, k.width]), vh: window.innerHeight };
  });
  await shot('1-question');
  if (!seenAll.pic || seenAll.ks.some((k) => !k)) bad(`the picture or an answer is missing: ${JSON.stringify(seenAll)}`);
  else if (seenAll.vh >= 780 && (seenAll.pic[0] < 0 || seenAll.ks.some((k) => k[1] > seenAll.vh))) bad(`the picture and its three answers do not fit one screen: ${JSON.stringify(seenAll)}`);
  if (seenAll.ks.some((k) => k && (k[1] - k[0] < 48 || k[2] < 48))) bad(`an answer is too small for a thumb: ${JSON.stringify(seenAll.ks)}`);
  // a quick double tap answers one place, not the next one too
  await button(/^Not a problem\. /).dblclick({ timeout: 8000 }).catch(() => bad('could not tap Not a problem'));
  await has('You said: Not a problem');
  await has(`1 of ${total} answered`);
  await page.waitForTimeout(900);
  const t1 = await text();
  if (sent.length !== 1 || sent[0].items.length !== 1 || sent[0].answer !== 'not_a_problem') bad(`a double tap sent ${JSON.stringify(sent.map((x) => [x.items.length, x.answer]))}`);
  if (!t1.includes('The engineer still decides this.')) bad('"Not a problem" does not say that the engineer still decides');
  if (!t1.includes(`${total - 1} to check, 1 answered`)) bad('the headline does not say both numbers');
  if (!/What (is it|are these \d+ places)\?/.test(t1)) bad('the next open one did not open by itself');
  await shot('2-answered');
  const undoSeen = async () => {
    const u = await button(/^Undo: /).boundingBox().catch(() => null);
    if (!u || u.y < 68 || u.y > seenAll.vh) bad(`Undo is not on the screen after an answer: ${JSON.stringify(u)}`);
  };
  await undoSeen();
  // the note: one line, may stay empty
  await page.getByLabel(/^Why\? You can leave this empty/).first().fill('Old pipe').catch(() => bad('no line for a note'));
  await tap(/^Save what you wrote$/);
  if (!(await came(() => sent.some((x) => x.note === 'Old pipe' && x.answer === 'not_a_problem')))) bad('the note was not sent');
  await tap(/^Undo: /);
  await has(`0 of ${total} answered`);
  if (!(await came(() => sent.some((x) => x.undo)))) bad('Undo was not sent');
  await page.waitForTimeout(900);
  // a line that holds several places: all of them with one tap
  const line = ANSWER_LIST.items.find((i) => i.places && i.track === track && !i.more);
  if (phone) await tap(/^Check on site \(\d+\)$/);
  await page.waitForTimeout(500);
  const isOpen = (await text()).includes(`What are these ${line.places.length} places?`);
  if (!isOpen) await page.getByText(line.title, { exact: true }).first().click({ timeout: 8000 }).catch(() => bad(`could not open the line of ${line.places.length} places`));
  await has(`What are these ${line.places.length} places?`);
  await page.waitForTimeout(300);
  await shot('3-many');
  await tap(/^Ask the engineer\. /);
  await has(`You said: Ask the engineer, for all ${line.places.length} places`);
  await has(`${line.places.length} of ${total} answered`);
  await page.waitForTimeout(900);
  await came(() => sent[sent.length - 1].items.length === line.places.length);
  if (sent[sent.length - 1].items.length !== line.places.length) bad(`one tap for a line of ${line.places.length} places sent ${sent[sent.length - 1].items.length}`);
  await undoSeen();
  await shot('4-many-answered');
  // Back, and in again: the same place is open
  const openNow = () => page.evaluate(() => [...document.querySelectorAll('[role="button"]')].map((b) => b.getAttribute('aria-label') || '').find((l) => l.startsWith('Real problem. ')) || '');
  const was = await openNow();
  if (phone) await tap('Back');
  else await laptopPage(page, 'Quantities', errors);
  await page.waitForTimeout(600);
  await tap(/^Problems to check(\. |$)/);
  await has(`${line.places.length} of ${total} answered`);
  await page.waitForTimeout(700);
  if (!was || (await openNow()) !== was) bad(`Back and in again opened "${await openNow()}" and not "${was}"`);
  // no connection: said so, and the tap is kept and sent later
  await page.context().setOffline(true);
  const before = sent.length;
  await tap(/^Real problem\. /);
  await has('You are offline. Your answer is kept here');
  await page.waitForTimeout(900);
  await shot('5-offline');
  if (sent.length !== before) bad('something was sent without a connection');
  await page.context().setOffline(false);
  await page.waitForFunction(() => !(document.body.innerText || '').includes('You are offline'), null, { timeout: 20000 }).catch(() => bad('back online: it still says offline'));
  await came(() => sent.length > before);
  if (sent.length !== before + 1) bad(`back online ${sent.length - before} answers were sent, not 1`);
  await page.waitForTimeout(900);
  // somebody else was first
  seen.problemAnswers.taken = true;
  await tap(/^Real problem\. /);
  await has('Ann Stub answered this just before you: Real problem.');
  if ((await text()).includes('You said: ')) bad('an answer that came second is said as if it stood');
  if ((await text()).split('Ann Stub answered').length !== 2) bad('one tap that came second is told more than once');
  await page.waitForTimeout(900);
  await shot('6-somebody-else');
  await tap('Look at it');
  await has('Ann Stub said: Real problem');
  await page.waitForTimeout(700);
  await shot('7-answered-list');
  await tap(/^Change the answer\. /);
  await page.waitForTimeout(300);
  if (await page.getByRole('button', { name: /^Real problem\. / }).count() < 2) bad('an answered place cannot be changed');
  const t9 = await text();
  if (!/Answered \(\d+\)/.test(t9)) bad('no "Answered" section');
  if (PLAN_TOOLS_NEVER.test(t9)) bad(`jargon: ${(t9.match(PLAN_TOOLS_NEVER) || [])[0]}`);
  if (/\bsafe\b/i.test(t9)) bad('it says that a place is safe');
  // an area the app could not read is a place like any other: its picture, the same question, and one tap
  const soft = (t) => new RegExp(t.replace(/[ -]/g, '[\\s\\u00a0\\u2011\\u2060-]+'));       // a drawing's number never breaks over two lines: its hyphen is another one
  for (const [title, extra] of [['Floor 1, near STORAGE ROOM, plan A-1', 1], ['Diagonal hatching with dashed edges not checked as concrete: floor 1, plan A-1', 0]]) {
    const had = sent.length;
    const counted = Number((await text()).match(/(\d+) of \d+ answered/)[1]);
    const row = page.getByRole('button', { name: soft(title.slice(0, 26)) }).first();
    if (await row.getAttribute('aria-expanded', { timeout: 8000 }).catch(() => '') !== 'true') await row.click({ timeout: 8000 }).catch(() => bad(`could not open "${title}"`));
    await page.waitForTimeout(900);
    await shot(`9-unread-${extra}`);
    const box = page.locator('[aria-label^="Not a problem. "]').filter({ visible: true });
    let done = false;
    for (let k = 0; k < await box.count(); k++) if (((await box.nth(k).getAttribute('aria-label')) || '').match(soft(title.slice(0, 26)))) { await box.nth(k).click(); done = true; break; }
    if (!done) bad(`"${title}" has no answer buttons`);
    await has('You said: Not a problem');
    await has(`${counted + extra} of ${total} answered`);
    await page.waitForTimeout(900);
    await came(() => sent.length > had);
    if (sent.length !== had + 1 || !/^unread-/.test(sent[sent.length - 1].items[0].id)) bad(`the answer to "${title}" was not sent`);
  }
  await has('1 answered)');
}

// On a laptop the menu stands on the left and one page beside it: a line of the menu opened, and everything its page says.
async function laptopPage(page, title, errors) {
  await page.getByRole('button', { name: new RegExp(`^${title}(\\.|$)`) }).first().click({ timeout: 8000 }).catch(() => errors.push(`the menu has no "${title}"`));
  await page.waitForTimeout(900);
  return page.evaluate(() => document.body.innerText || '');
}
// Every page but the 3D building, which loads its viewer only when it is asked for.
async function laptopPages(page, errors, titles = ['Problems to check', 'Drawings that disagree', 'Drawing files', 'Quantities']) {
  let all = await page.evaluate(() => document.body.innerText || '');
  for (const t of titles) all += `\n${await laptopPage(page, t, errors)}`;
  return all;
}

// A takeoff of one trade and one floor (backend lib/plan_takeoff_pick.py), on the Quantities page.
async function pickChecks(page, errors, theme, phone) {
  const tag = 'one trade or floor';
  if (phone) await page.getByRole('button', { name: /^Quantities\./ }).first().click({ timeout: 8000 }).catch(() => errors.push(`${tag}: no Quantities in the menu`));
  const waits = (w) => page.waitForFunction((x) => (document.body.innerText || '').includes(x), w, { timeout: 15000 }).catch(() => errors.push(`${tag}: never showed "${w}"`));
  const tap = (name) => page.getByRole('button', { name, exact: true }).first().click({ timeout: 8000 }).catch(() => errors.push(`${tag}: could not tap ${name}`));
  await waits('Only one trade or floor');
  await tap('Sheetrock');
  await tap('Floor 2');
  for (const w of ['Sheetrock: Floor 2', 'Wall type P1, sheetrock', 'At least 1,234.5', 'Not counted']) await waits(w);
  if (!/jobs=sheetrock&floors=2|jobs=sheetrock.*floors=2/.test(seen.lists[seen.lists.length - 1])) errors.push(`${tag}: asked the server for ${seen.lists[seen.lists.length - 1]}`);
  seen.pickNames = [];
  page.on('download', (d) => seen.pickNames.push(d.suggestedFilename()));
  await tap('Excel of this');
  await page.waitForTimeout(1500);
  if (!seen.pickNames.some((n) => /^Smoke Site - Takeoff, Sheetrock, Floor 2 - .*\.xlsx$/.test(n))) errors.push(`${tag}: the file's name does not say what it holds: ${seen.pickNames}`);
  if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `pick-${phone ? 'phone-' : ''}${theme}.png`), fullPage: true });
}

// ONE LINE OF A LIST ANSWERED: its picture and the three answers are on the screen together, the next line opens by itself, Undo brings the last one back,
// and the list is as long as it was. `count`: the words that say how long.
async function placeAnswerChecks(page, errors, theme, phone, { tag, start, count }) {
  const shot = async (name) => { if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `${tag.replace(/[^a-z]+/gi, '-')}-${name}-${phone ? 'phone-' : ''}${theme}.png`) }); };
  const text = () => page.evaluate(() => document.body.innerText || '');
  const has = (w) => page.waitForFunction((x) => (document.body.innerText || '').includes(x), w, { timeout: 15000 }).catch(() => errors.push(`${tag}: never showed "${w}"`));
  const button = (n) => page.getByRole('button', { name: n }).filter({ visible: true }).first();
  const tap = (n) => button(n).click({ timeout: 8000 }).catch(() => errors.push(`${tag}: could not tap ${n}`));
  const together = async (when) => {
    await page.waitForTimeout(1700);
    const g = await page.evaluate(() => {
      const see = (e) => { const b = e.getBoundingClientRect(); return { top: b.top, foot: b.bottom, h: b.height }; };
      const all = [...document.querySelectorAll('[role="button"]')].filter((e) => e.offsetParent);
      const said = ['Real problem', 'Not a problem', 'Ask the engineer'].map((w) => { const e = all.find((x) => (x.getAttribute('aria-label') || '').startsWith(`${w}.`)); return e && see(e); });
      const first = said[0] ? said[0].top : 0;
      const pic = [...document.querySelectorAll('img')].filter((i) => (i.getAttribute('src') || '').startsWith('data:image') && i.offsetParent).map(see).filter((b) => b.h > 60 && (innerWidth >= 1000 ? b.foot > 0 && b.top < innerHeight : b.foot <= first + 1)).pop();
      return { said, pic, vh: innerHeight };
    });
    if (g.said.some((b) => !b)) errors.push(`${tag} (${when}): the three answers are not there`);
    else if (!g.pic || g.pic.top < 0 || g.said[2].foot > g.vh || g.said[0].top < 0) errors.push(`${tag} (${when}): the picture and the three answers are not on the screen together: ${JSON.stringify(g)}`);
  };
  const long = await text();
  if (!long.includes(count)) errors.push(`${tag}: does not say "${count}"`);
  await tap(start);
  await together('first');
  await shot('open');
  const sent = seen.placeAnswers.sent.length;
  await tap(/^Not a problem\./);
  await has('You said: Not a problem');
  await together('the next one');
  await shot('next');
  const got = seen.placeAnswers.sent[sent];
  if (!got || got.answer !== 'not_a_problem' || !got.items[0].shown) errors.push(`${tag}: the tap sent ${JSON.stringify(got)}`);
  if (!(await text()).includes(count)) errors.push(`${tag}: the list got shorter by an answer`);
  await tap(/^Undo: Not a problem/);
  await page.waitForTimeout(1200);
  const back = seen.placeAnswers.sent[sent + 1];
  if (!back || back.undo !== true) errors.push(`${tag}: Undo sent ${JSON.stringify(back)}`);
  await tap(/^Real problem\./);
  await has('1 of ');
  await shot('answered');
}

// ELECTRIC: the screen says it is not in the drawing, and a person puts a riser in: tap, make it exact, the pipes, the floors; then finds it again, moves it, takes it out.
async function sleeveRiserChecks(page, errors, { tag, shot, waits, tap, phone }) {
  await waits('Electric risers are not in this drawing');
  await waits(SLEEVES.ready.floors['2'].electric.text);
  const top = await page.evaluate(() => {
    const y = (w) => { const e = [...document.querySelectorAll('*')].find((x) => x.children.length === 0 && (x.textContent || '').includes(w)); return e ? e.getBoundingClientRect().top + window.scrollY : null; };
    return { electric: y('Electric risers are not in this drawing'), list: y('An engineer must decide (') };
  });
  if (!(top.electric < top.list)) errors.push(`${tag}: what is said of electric stands under the lists`);
  await tap(/^Add an electric riser$/);
  await waits('Tap its place on the plan first.');
  const plan = page.getByRole('button', { name: /^The plan of this floor\. Tap the place/ });
  await plan.waitFor({ timeout: 10000 }).catch(() => errors.push(`${tag}: the plan to tap did not come`));
  await shot('riser-start');
  const off = await page.getByRole('button', { name: /^Put it on the drawing$/ }).first().isDisabled().catch(() => null);
  if (off !== true) errors.push(`${tag}: a riser without a place can be saved`);
  const box = await plan.boundingBox();
  if (!box) { errors.push(`${tag}: no plan to tap`); return; }
  // where 6'-10 3/4" right of 2 and 9'-9 1/4" below A is in the picture that shows all of the plan
  const m = SLEEVES.map; const k = Math.min(box.width / m.width, box.height / m.height); const at = m.said[0].at;
  const x = (box.width - m.width * k) / 2 + ((at[0] - m.corner_pt[0]) / m.pt_per_dot) * k; const y = (box.height - m.height * k) / 2 + ((at[1] - m.corner_pt[1]) / m.pt_per_dot) * k;
  await plan.click({ position: { x, y } });
  await waits('to the right of grid line 2');
  await waits('below grid line A');
  const near = page.getByRole('button', { name: /^The plan, close by\. Tap to move/ });
  if (!(await near.count())) errors.push(`${tag}: the plan did not come closer after the tap`);
  const feet = page.getByLabel(/^feet, to the right of grid line 2$/); const inches = page.getByLabel(/^inches, to the right of grid line 2$/);
  await feet.fill('7'); await inches.fill('6 1/2');
  await tap(/^Use 7 feet 6 1\/2 inches/);
  await waits('7\'-6 1/2" to the right of grid line 2');
  await tap(/^Move it 1 inch right$/);
  await waits('7\'-7 1/2" to the right of grid line 2');
  await near.scrollIntoViewIfNeeded().catch(() => null);
  await page.waitForTimeout(400);
  await shot('riser-near');
  const marks = await near.evaluate((el) => ({ numbers: [...el.querySelectorAll('svg text')].map((t) => ({ no: t.textContent, high: parseFloat(getComputedStyle(t).fontSize), box: (({ left, top, right, bottom }) => [left, top, right, bottom])(t.getBoundingClientRect()) })),
    dots: [...el.querySelectorAll('svg circle')].map((c) => c.getBoundingClientRect().width) }));
  if (!marks.dots.length || !marks.numbers.length) errors.push(`${tag}: the holes that are drawn are not on the plan to tap (${marks.dots.length} marks, ${marks.numbers.length} numbers)`);
  if (marks.dots.some((w) => w < 13.5) || marks.numbers.some((n) => n.high < 16)) errors.push(`${tag}: a mark or a number on the plan to tap is too small to read`);
  if (marks.numbers.some((n, i) => marks.numbers.some((o, j) => j > i && n.box[0] < o.box[2] - 1 && o.box[0] < n.box[2] - 1 && n.box[1] < o.box[3] - 3 && o.box[1] < n.box[3] - 3))) errors.push(`${tag}: two numbers on the plan to tap stand on one another`);
  // into the elevator: asked at once, not saved before the answer, kept when the person says so, and asked again after it was moved out and back
  const put = page.getByRole('button', { name: /^Put it on the drawing$/ }).first();
  const tapAt = async (to) => {                           // the whole plan first, then the place on it
    const far = page.getByRole('button', { name: /^Further away$/ }).first();
    while (await far.isEnabled().catch(() => false)) { await far.click(); await page.waitForTimeout(150); }
    const b = await near.boundingBox(); const q = Math.min(b.width / m.width, b.height / m.height);
    await near.click({ position: { x: (b.width - m.width * q) / 2 + ((to[0] - m.corner_pt[0]) / m.pt_per_dot) * q, y: (b.height - m.height * q) / 2 + ((to[1] - m.corner_pt[1]) / m.pt_per_dot) * q } });
  };
  const lift = m.near.areas.find((q) => q.kind === 'elevator').ring; const inLift = [0, 1].map((i) => (Math.min(...lift.map((q) => q[i])) + Math.max(...lift.map((q) => q[i]))) / 2);
  await tapAt(inLift);
  await waits('This is inside an elevator shaft. Is that right?');
  if (!(await put.isDisabled())) errors.push(`${tag}: a riser in an elevator shaft is saved before the question is answered`);
  // right under the plan, where the eyes are after a tap: no more than a few points below it
  const gap = await page.evaluate(() => {
    const plan_ = [...document.querySelectorAll('[aria-label^="The plan, close by"]')].pop(); const q = [...document.querySelectorAll('*')].find((x) => x.children.length === 0 && (x.textContent || '').includes('This is inside an elevator shaft'));
    return plan_ && q ? q.getBoundingClientRect().top - plan_.getBoundingClientRect().bottom : null;
  });
  if (gap === null || gap < 0 || gap > 60) errors.push(`${tag}: the question about the place stands ${gap} from the plan`);
  await page.getByText('This is inside an elevator shaft. Is that right?').first().scrollIntoViewIfNeeded().catch(() => null);
  await shot('riser-in-elevator');
  await tap(/^Yes, keep it here\. This is inside an elevator shaft/);
  await waits('This is inside an elevator shaft. It stays here. An engineer must decide.');
  if (await put.isDisabled()) errors.push(`${tag}: a riser the person keeps in a shaft cannot be saved`);
  await shot('riser-kept');
  await tapAt(at);
  await page.waitForTimeout(300);
  if (await page.getByText('This is inside an elevator shaft.').count()) errors.push(`${tag}: moved out of the shaft, and it is still said to be in it`);
  await tapAt(inLift);
  await waits('This is inside an elevator shaft. Is that right?');
  await tapAt(at);
  await waits('to the right of grid line 2');
  await feet.fill('7'); await inches.fill('7 1/2');
  await tap(/^Use 7 feet 7 1\/2 inches/);
  await waits('7\'-7 1/2" to the right of grid line 2');
  await page.getByText('Move it 1 inch', { exact: true }).first().scrollIntoViewIfNeeded().catch(() => null);
  await shot('riser-distances');
  await tap(/^4 inches$/);
  await tap(/^One pipe more$/); await tap(/^One pipe more$/);
  await tap(/^More floors$/);
  await tap(/^To Roof$/);
  await shot('riser-edit');
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  if (wide > 1) errors.push(`${tag}: adding a riser makes the page ${wide} wider than the screen`);
  // the answer to the first save is lost on the way: the person is told what is not known, moves the hole, and saves again under the same name
  seen.loseAnswer = true;
  await tap(/^Move it 1 inch left$/);
  await tap(/^Put it on the drawing$/);
  await waits('No answer came back, so we do not know if it was saved.');
  await shot('riser-no-answer');
  seen.loseAnswer = false;
  await tap(/^Move it 1 inch right$/);
  await waits('7\'-7 1/2" to the right of grid line 2');
  await tap(/^Put it on the drawing$/);
  await waits('1 electric riser put in by a person, not from a drawing');
  await waits('E-1. Electric riser.');
  const saves = (seen.sleeveRisers || []).filter((v, i, all) => !all.slice(0, i).some((o) => JSON.stringify(o) === JSON.stringify(v)));
  if (saves.length !== 2 || saves[0][1] !== saves[1][1] || saves[0][2].turn !== 1 || saves[1][2].turn !== 2 || Math.abs(saves[1][2].at[0] - saves[0][2].at[0] - m.ppi) > 0.05) errors.push(`${tag}: after a lost answer the riser was saved as ${JSON.stringify(saves.map((v) => [v[0], v[1], v[2].turn, v[2].at]))}`);
  const [how, path_, body] = saves[1] || [];
  const g = m.rulers.lines.find((l) => l.name === '2').p1[0];
  if (how !== 'POST' || !/^\/2\/risers\/r-/.test(path_ || '')) errors.push(`${tag}: a new riser went as ${how} ${path_}`);
  else if (Math.abs(body.at[0] - (g + 91.5 * m.ppi)) > 0.05 || Math.abs(body.at[1] - at[1]) > 6) errors.push(`${tag}: the riser was sent at ${body.at}`);
  else if (JSON.stringify({ ...body, at: 0 }) !== JSON.stringify({ trade: 'electric', what: null, size_in: 4, count: 3, way: 'across', at: 0, shown: m.shown, first: '2', last: 'roof', only_here: false, turn: 2 })) errors.push(`${tag}: a new riser sent ${JSON.stringify(body)}`);
  await page.waitForTimeout(900);
  const seenAt = await page.evaluate(() => { const e = [...document.querySelectorAll('*')].find((x) => x.children.length === 0 && /^E-1\. ?Electric riser\./.test((x.textContent || '').replace(/[\u2060]/g, '').replace(/\u2011/g, '-').replace(/\u00a0/g, ' '))); return e ? e.getBoundingClientRect().top : null; });
  if (seenAt === null || seenAt < 0 || seenAt > (page.viewportSize() || { height: 800 }).height) errors.push(`${tag}: after it is saved the riser is not on the screen (${seenAt})`);
  await shot('riser-added');
  // the 3rd floor of the made-up building has no plumbing plan: that is the first thing its line says, and it stands in full over the plan
  await tap(/^3rd floor\. Missing: plumbing \(no plumbing plan was found\)/);
  await waits('PLUMBING: NOT IN THIS DRAWING. No plumbing plan of this floor was found.');
  await waits('SPRINKLER AND STANDPIPE RISERS: NOT COMPLETE.');
  await shot('floor-lacks');
  await tap(/^Roof\./);
  await waits('CHECK: No plumbing plan was found for the roof. Do pipes go through it?');
  await waits('there is no plan of this floor to show its place on');
  await tap(/^1st floor\./);
  await waits('where is it on this floor?');
  await shot('riser-again');
  await tap(/^Show the place of E-1 on this floor$/);
  await waits('E-1: show its place on this floor');
  await tap(/^Cancel$/);
  await tap(/^2nd floor\./);
  await waits('E-1. Electric riser.');
  await tap(/^Take E-1 out of the drawing$/);
  await waits('It goes out of 4 floors.');
  await tap(/^Yes, take E-1 out of every floor$/);
  await waits('Electric risers are not in this drawing');
  const last = (seen.sleeveRisers || []).slice(-1)[0] || [];
  if (last[0] !== 'DELETE' || !/r-smoke-one$/.test(last[1])) errors.push(`${tag}: taking it out sent ${JSON.stringify(last)}`);
  await tap(/^Add another hole that no drawing shows/);
  await waits('What goes through the hole?');
  await shot('riser-other');
  await tap(/^Cancel$/);
}

// The pipes marked DROP: one question over the plan itself, a page a riser. On a phone the picture and every answer are on one screen.
async function dropChecks(page, errors, { tag, waits, tap, theme, phone }) {
  const floor = SLEEVES.ready.floors['2'];
  const q = floor.questions.find((x) => x.kind === 'drops');
  if (!q || (q.pages || []).length < 2) { errors.push(`${tag}: the made-up building asks nothing about its drops`); return; }
  await waits(q.text);
  const ask = page.getByText(q.text, { exact: true }).first();
  const asked = (n) => seen.sleevePictures.some((s) => { const u = new URLSearchParams(s); return u.get('view') === 'drops' && u.get('line') === q.id && u.get('page') === String(n); });
  const picture = page.getByRole('button', { name: new RegExp(`^${q.pages[0].sheet}, `) }).filter({ has: page.locator('img') });
  await ask.evaluate((e) => e.scrollIntoView({ block: 'start' })).catch(() => errors.push(`${tag}: the question about the drops is not on the screen`));
  await page.waitForTimeout(700);
  await ask.evaluate((e) => e.scrollIntoView({ block: 'start' })).catch(() => {});             // the sheets above it have come by now
  await page.waitForTimeout(200);
  if (!asked(1)) errors.push(`${tag}: the picture of the first drop was not fetched`);
  if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `sleeves-drops-${phone ? 'phone-' : ''}${theme}.png`) });
  const many = q.pages.length;
  const yes = page.getByRole('button', { name: /^Yes: no hole\. / });
  const oneScreen = async (labels) => {
    if (!phone) return;
    const at = await page.evaluate(([text, words]) => {
      const top = [...document.querySelectorAll('*')].find((e) => e.children.length === 0 && e.textContent === text);
      const box = (e) => { const r = e && e.getBoundingClientRect(); return r ? { top: r.top, bottom: r.bottom, h: r.height } : null; };
      const near = (list) => list.map((e) => [e, e.getBoundingClientRect().top]).filter(([, t]) => t >= top.getBoundingClientRect().top - 2).sort((a, b) => a[1] - b[1]).map(([e]) => e)[0];
      return { high: window.innerHeight, ask: box(top), img: box(near([...document.querySelectorAll('img')])), answers: words.map((w) => box(near([...document.querySelectorAll('[role="button"]')].filter((e) => e.innerText.trim() === w)))) };
    }, [q.text, labels]).catch((e) => ({ why: String(e) }));
    const all = at.answers ? [at.ask, at.img, ...at.answers] : [null];
    if (all.some((b) => !b || b.top < -1 || b.bottom > at.high + 1)) errors.push(`${tag}: the question, its picture and all its answers are not on one screen of a phone: ${JSON.stringify(at)}`);
    if (at.img && at.img.h < 140) errors.push(`${tag}: the picture of a drop is only ${Math.round(at.img.h)} high`);
  };
  // yes to all of them only when each was on the screen: until then the main button goes to the next one
  await waits(`Next place (1 of ${many} looked at)`);
  if (await yes.count()) errors.push(`${tag}: yes to all the drops is offered with one place of ${many} looked at`);
  await oneScreen([`Next place (1 of ${many} looked at)`, 'Not all', 'Not sure']);
  await waits(`1 of ${q.pages.length}. Riser ${q.pages[0].name}, ${q.pages[0].floor}, ${q.pages[0].sheet}`);
  await tap(/^Next place \(1 of/);
  await waits(`2 of ${q.pages.length}. Riser ${q.pages[1].name}`);
  await waits(`Next place (2 of ${many} looked at)`);
  await page.waitForTimeout(400);
  if (!asked(2)) errors.push(`${tag}: the next drop has no picture of its own`);
  await tap(/^Not all: mark the ones that go through/);
  await waits('Tap the numbers that go through the floor');
  await waits('The place you did not open stays open and is asked again.');
  if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `sleeves-drops-notall-${phone ? 'phone-' : ''}${theme}.png`) });
  await page.getByRole('button', { name: /^Back$/ }).last().click({ timeout: 8000 }).catch(() => errors.push(`${tag}: no way back from marking`));      // (the first is the page's own)
  for (let n = 3; n <= many; n += 1) { await tap(new RegExp(`^Next place \\(${n - 1} of`)); await waits(`${n} of ${many}. Riser`); }
  await yes.first().waitFor({ timeout: 8000 }).catch(() => errors.push(`${tag}: every place was looked at, and there is no yes to all of them`));
  for (let n = 0; n < 40 && await yes.count() && await yes.first().isDisabled(); n += 1) await page.waitForTimeout(200);              // its picture is still coming
  if (await yes.count() && await yes.first().isDisabled()) errors.push(`${tag}: every place was looked at, and yes to all of them cannot be tapped`);
  await oneScreen(['Yes, all', 'Not all', 'Not sure', 'Next']);
  if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `sleeves-drops-seen-${phone ? 'phone-' : ''}${theme}.png`) });
  await tap(/^The picture before$/);
  await waits(`2 of ${many}. Riser`);
  await tap(/^Not all: mark the ones that go through/);
  await page.getByRole('button', { name: new RegExp(`^Number 2, ${q.choices[1].service}`) }).last().click({ timeout: 8000 }).catch(() => errors.push(`${tag}: could not mark the second drop`));
  await tap(new RegExp(`^1 of ${q.choices.length} goes through`));
  await page.waitForTimeout(500);
  const sent = seen.sleevePuts[seen.sleevePuts.length - 1];
  if (JSON.stringify(sent) !== JSON.stringify(['/2/answer', { id: q.id, value: [q.choices[1].id], shown: q.shown, looked: q.choices.map((c) => c.id) }])) errors.push(`${tag}: marking one drop sent ${JSON.stringify(sent)}`);
}

async function sleeveChecks(page, errors, theme, phone) {
  const tag = 'the sleeve drawing';
  const shot = async (name) => { if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `sleeves-${name}-${phone ? 'phone-' : ''}${theme}.png`), fullPage: true }); };
  const text = () => page.evaluate(() => document.body.innerText || '');
  const waits = (w) => page.waitForFunction((x) => (document.body.innerText || '').includes(x), w, { timeout: 20000 }).catch(() => errors.push(`${tag}: never showed "${w}"`));
  const tap = (name) => page.getByRole('button', { name }).first().click({ timeout: 8000 }).catch(() => errors.push(`${tag}: could not tap ${name}`));
  // Nothing is drawn until somebody asks for it, and the menu says so.
  await waits('Made when you ask for it');
  await tap(/^Sleeve drawing\./);
  await waits('No sleeve drawing has been made yet');
  if (seen.sleeveBuilt) errors.push(`${tag}: the app fetched a floor's drawing before anybody asked for one`);
  await shot('not-asked');
  await tap(/^Make the sleeve drawing$/);
  await waits('How big should the holes be?');
  await waits(SLEEVES.no_rule.floors['2'].checked.text);                      // the floor with most of its pipes placed opens first
  await page.waitForFunction(() => !!document.querySelector('[aria-label*="sleeve drawing. Tap to make it bigger"] img'), null, { timeout: 20000 }).catch(() => null);
  const before = await page.evaluate(() => {
    const pic = document.querySelector('[aria-label*="sleeve drawing. Tap to make it bigger"]');
    const ask = [...document.querySelectorAll('*')].find((e) => e.children.length === 0 && e.textContent === 'How big should the holes be?');
    return { pic: pic && pic.getBoundingClientRect(), img: !!(pic && pic.querySelector('img')), ask: ask && ask.getBoundingClientRect().top };
  });
  if (!before.pic || !before.img) errors.push(`${tag}: no picture of the floor`);
  else if (before.pic.top > before.ask) errors.push(`${tag}: the picture comes after the question about the holes`);
  await shot('ask');
  await tap(/The hole is 2 inches bigger than the pipe/);
  await waits('Hole size: the pipe size plus 2 inches');
  if (JSON.stringify(seen.sleevePuts) !== '[["/ask",{}],["/rule",{"add_in":2}]]') errors.push(`${tag}: picking 2 inches sent ${JSON.stringify(seen.sleevePuts)}`);
  if (!phone) await waits('Draft of 3 floors');
  if (!(await text()).includes('DRAFT FOR ENGINEER REVIEW')) errors.push(`${tag}: the panel does not say DRAFT FOR ENGINEER REVIEW`);
  await tap(/^1st floor\./);
  await waits(`${SLEEVES.ready.floors['1'].checked.text} The engineer still has to check the whole drawing.`);
  await tap(/^2nd floor\./);
  await waits(`An engineer must decide (${SLEEVES.ready.floors['2'].decide.length})`);
  await waits(SLEEVES.ready.floors['2'].decide[0].text);
  await shot('ready');
  await sleeveRiserChecks(page, errors, { tag, shot, waits, tap, phone });
  await placeAnswerChecks(page, errors, theme, phone, { tag: 'what the engineer decides', start: /^Answer them one by one/, count: `An engineer must decide (${SLEEVES.ready.floors['2'].decide.length})` });
  await tap(/^Plumbing: the list of sleeves/);
  await waits('(size from P-501, 1st to 2nd floor)');
  await shot('list');
  await tap(/^Plumbing: the list of sleeves/);
  await tap(/^Make it bigger$/);
  await page.getByText('Close', { exact: true }).last().waitFor({ timeout: 8000 }).catch(() => errors.push(`${tag}: the big picture did not open`));
  // The big view slides sideways under a finger, and opens on the middle of the drawing, not on its corner.
  const slide = await page.waitForFunction(() => {
    const box = [...document.querySelectorAll('[aria-modal="true"] div')].find((e) => ['auto', 'scroll'].includes(getComputedStyle(e).overflowX) && e.scrollWidth > e.clientWidth + 5);
    return box && box.scrollLeft > 0 ? { left: box.scrollLeft, room: box.scrollWidth - box.clientWidth } : false;
  }, null, { timeout: 8000 }).then((h) => h.jsonValue()).catch(() => null);
  if (!slide) errors.push(`${tag}: the big picture does not slide sideways, or opens on its corner`);
  else if (Math.abs(slide.left - slide.room / 2) > 5) errors.push(`${tag}: the big picture opens at ${slide.left} of ${slide.room}, not on its middle`);
  for (let i = 0; i < 40 && !seen.sleevePictures.some((q) => /large=true/.test(q)); i++) await page.waitForTimeout(200);
  if (!seen.sleevePictures.some((q) => /large=true/.test(q))) errors.push(`${tag}: the sharp picture was not fetched for the big view`);
  await page.getByText('Close', { exact: true }).last().click();
  await page.waitForTimeout(500);
  await page.getByText(/^You can help: /).first().click().catch(() => errors.push(`${tag}: no questions to open`));
  await dropChecks(page, errors, { tag, waits, tap, theme, phone });
  await tap(/^Number 1, /);
  await tap(/^Number 3, /);
  await shot('questions');
  await tap(/^Draw these 2$/);
  await page.waitForTimeout(700);
  const ends = SLEEVES.ready.floors['2'].questions.find((q) => q.kind === 'ends');
  const sent = seen.sleevePuts[seen.sleevePuts.length - 1];
  if (JSON.stringify(sent) !== JSON.stringify(['/2/answer', { id: ends.id, value: [ends.choices[0].id, ends.choices[2].id], shown: ends.shown }])) errors.push(`${tag}: the picked numbers sent ${JSON.stringify(sent)}`);
  seen.sleeveNames = [];
  page.on('download', (d) => seen.sleeveNames.push(d.suggestedFilename()));
  for (const [b, f] of [[/^PDF drawing$/, '/2/sheet.pdf'], [/^Excel list$/, '/2/schedule.xlsx'], [/^CAD file \(DXF\)$/, '/2/drawing.dxf'], [/^All floors, PDF$/, '/all/sheets.pdf']]) {
    await tap(b);
    await page.waitForTimeout(400);
    if (!seen.sleeveFiles.includes(f)) errors.push(`${tag}: ${b} did not fetch ${f}`);
  }
  if (!seen.sleeveNames.length || !seen.sleeveNames.every((x) => /^Levelog_sleeves_DRAFT_/.test(x))) errors.push(`${tag}: a file came without DRAFT in its name: ${seen.sleeveNames}`);
  const t = await text();
  const bad = t.match(/\bapproved\b|\bfinal\b|for construction|\bNaN\b|undefined|\[object/i);
  if (bad) errors.push(`${tag}: the screen says "${bad[0]}"`);
}

const PENDING_DELETION = {
  count: 4,
  items: [
    { id: 'p9', name: 'Held Site', address: '9 Hold St', company_id: 'c1', nyc_bin: '2115915', marked_by: 'u1', marked_at: '2026-08-01T00:00:00Z', dob_logs_count: 12, checkins_count: 340, job_completion_date: '2025-06-01', job_completion_co_number: '121234567', completion_source: 'admin_attested', legal_hold: true, legal_hold_reason: 'Kaplan v. 588 Boyland', legal_hold_by: 'u1', legal_hold_at: '2026-08-02T00:00:00Z', purge_eligible_at: '2032-06-01', no_completion_attested: false, no_completion_reason: null, no_completion_attested_by: null, purge_blocked: true, purge_block_reason: 'A legal hold is in force on this project: Kaplan v. 588 Boyland. Records cannot be deleted while the hold stands. A hold does not expire; an admin must lift it.' },
    { id: 'p8', name: 'Unrecorded Site', address: '8 Unknown St', company_id: 'c1', nyc_bin: '2115916', marked_by: 'u1', marked_at: '2026-08-01T00:00:00Z', dob_logs_count: 3, checkins_count: 11, job_completion_date: null, job_completion_co_number: null, completion_source: null, legal_hold: false, legal_hold_reason: null, legal_hold_by: null, legal_hold_at: null, purge_eligible_at: null, no_completion_attested: false, no_completion_reason: null, no_completion_attested_by: null, purge_blocked: true, purge_block_reason: 'This project has no recorded job completion, so the 7-year retention period cannot be computed and its records may not be destroyed. An admin must either record the final Certificate of Occupancy (number and date) or attest on the record that this project was never completed and may be purged.' },
    { id: 'p7', name: 'Attested Site', address: '7 Attested St', company_id: 'c1', nyc_bin: '2115917', marked_by: 'u1', marked_at: '2026-08-01T00:00:00Z', dob_logs_count: 1, checkins_count: 2, job_completion_date: null, job_completion_co_number: null, completion_source: null, legal_hold: false, legal_hold_reason: null, legal_hold_by: null, legal_hold_at: null, purge_eligible_at: null, no_completion_attested: true, no_completion_reason: 'Permit withdrawn; no work performed.', no_completion_attested_by: 'u1', no_completion_attested_at: '2026-08-03T00:00:00Z', purge_blocked: false, purge_block_reason: null },
    { id: 'p6', name: 'Elapsed Site', address: '6 Elapsed St', company_id: 'c1', nyc_bin: '2115918', marked_by: 'u1', marked_at: '2026-08-01T00:00:00Z', dob_logs_count: 7, checkins_count: 84, job_completion_date: '2010-01-01', job_completion_co_number: '121234567', completion_source: 'admin_attested', legal_hold: false, legal_hold_reason: null, legal_hold_by: null, legal_hold_at: null, purge_eligible_at: '2017-01-01', no_completion_attested: false, no_completion_reason: null, no_completion_attested_by: null, purge_blocked: false, purge_block_reason: null },
  ],
};
const WORKER = { id: 'w1', _id: 'w1', name: 'Test Worker', company_id: 'c1', trade: 'Carpenter', certifications: [] };

// ── FILED LOGS, so the filed view has something to render ───────────────────
//
// Both are `status: 'submitted'` + `is_locked` — which is what makes the
// editors set `locked` and the stepper take the FiledLogView branch instead of
// rendering steps.
//
// THE DAILY JOBSITE ONE CARRIES ROWS OF THREE KINDS ON PURPOSE, because each
// draws a different part of the photographs section and nothing else executes
// any of them: a row with a photograph (the thumbnail + the added-after-filing
// badge), a row with an identity and no photograph (the Add control), and a
// row with NO activity_id at all (the refusal, and the `remediable` sentence
// naming the backfill).
const FILED_DAILY = {
  id: 'lb1', _id: 'lb1', project_id: 'p1', log_type: 'daily_jobsite',
  date: '2026-08-25', status: 'submitted', is_locked: true,
  cp_name: 'Smoke CP', cp_signature: { ink: 'AAAA', affirmed: true },
  updated_at: '2026-08-25T22:10:00Z',
  data: {
    weather: 'Clear, 78F',
    general_description: 'Formwork on levels 3 and 4.',
    permits_posted: true,
    site_safety_orange: false,
    activities: [
      {
        activity_id: 'act_1', company: 'Acme Concrete', trade: 'Concrete',
        worker_count: 6, work_description: 'Deck pour',
        photos: [{ photo_id: 'p1', original_r2_key: 'k1', added_after_filing: true }],
      },
      { activity_id: 'act_2', company: 'Beta Steel', trade: 'Ironwork', photos: [] },
      { company: 'Legacy Co', trade: 'Demolition', photos: [] },
    ],
  },
};
// THE OTHER SIDE OF THE RULE. A toolbox talk has no activities[].photos
// concept, so the filed view must render NO photographs section — not an
// empty one. Mounting it is what executes that branch.
const FILED_TOOLBOX = {
  id: 'lb2', _id: 'lb2', project_id: 'p1', log_type: 'toolbox_talk',
  date: '2026-08-25', status: 'submitted', is_locked: true,
  cp_name: 'Smoke CP', cp_signature: { ink: 'AAAA', affirmed: true },
  updated_at: '2026-08-25T22:10:00Z',
  data: { topic: 'Ladder safety', location: 'Level 3', attendees_count: 12 },
};
// The gate tablet. AuthContext reads site_mode/project_id/project_name off
// /api/auth/me to set siteMode + siteProject; a user without them makes every
// /site/* screen router.replace() away before it renders anything.
const SITE_USER = { ...USER, id: 'sd1', email: 'site@test.local', full_name: 'Gate Tablet', name: 'Gate Tablet', role: 'site_device', site_mode: true, project_id: 'p1', project_name: 'Smoke Site', project: PROJECT };
// A /site/* route only reaches its own screen as a site device.
const siteRoute = (r) => r === '/site' || r.startsWith('/site/');

// Every API call resolves to a benign shape. The point is mounting, not data.
// Served over real HTTPS from the hostname the bundle was built against, so
// the browser performs real CORS against it — see the block above.
function apiHandler(req, res) {
  const url = req.url || '/';
  const origin = req.headers.origin || '*';
  const cors = { 'Access-Control-Allow-Origin': origin, 'Vary': 'Origin', 'Content-Type': 'application/json' };
  const me = current.me || USER;
  const filed = current.filed;
  if (req.method === 'OPTIONS') {
    seen.preflights += 1;
    const asked = (req.headers['access-control-request-headers'] || '')
      .split(',').map((h) => h.trim().toLowerCase()).filter(Boolean);
    const refused = asked.filter((h) => !ALLOW_SET.has(h));
    if (refused.length) {
      // EXACTLY WHAT STARLETTE SENDS: 400, and no Access-Control-Allow-Headers.
      // Chrome then blocks the real request and logs a CORS error, which this
      // job already treats as a mount failure.
      refused.forEach((h) => { if (!seen.refused.includes(h)) seen.refused.push(h); });
      res.writeHead(400, { 'Access-Control-Allow-Origin': origin, 'Content-Type': 'text/plain' });
      return res.end('Disallowed CORS headers');
    }
    res.writeHead(204, {
      ...cors,
      'Access-Control-Allow-Headers': ALLOW_HEADERS.join(', '),
      'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE, PATCH, OPTIONS',
      'Access-Control-Max-Age': '600',
    });
    return res.end();
  }
  let body = {};
  if (url.includes('/api/auth/me')) body = me;
  else if (url.includes('feature-flags')) body = { flags: {} };
  else if (url.includes('dob-summary')) body = { by_project: {}, totals: {} };
  // BEFORE the generic /api/projects match below, which would otherwise
  // swallow this literal path and hand back an ARRAY — the screen reads
  // `.items` off it, gets undefined, and renders "Nothing pending deletion".
  // That mounts green while executing none of the retention branches.
  else if (url.includes('/api/projects/pending-deletion')) body = PENDING_DELETION;
  // The Takeoff & Model reads, BEFORE the generic /api/projects match below.
  // A floor's plan drawing, printed under it (backend lib/plan_floor_picture.py): an invented line on white. (SPOT_PNG will not do: it does not decode).
  else if (/\/plan-model3d\/floor\//.test(url)) {
    res.writeHead(200, { ...cors, 'Content-Type': 'image/png' });
    return res.end(Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAAAAADhZOFXAAAAFklEQVR4nGP8zwABTFAaCwMOGHErBgBixAIL9nRkCgAAAABJRU5ErkJggg==', 'base64'));
  }
  else if (/\/plan-model3d\/(filed|post_co)\.glb(\?|$)/.test(url)) {
    res.writeHead(200, { ...cors, 'Content-Type': 'model/gltf-binary' });
    return res.end(/post_co\.glb/.test(url) ? PLAN_TOOLS_GLB_V3 : PLAN_TOOLS_GLB);
  }
  // NOBODY GETS STUCK (?pt=stuck): one question of each kind and two more walls; the pictures and answers named in
  // seen.stuck fail as they did on the live app (404), get no reply at all (a lost line), or never come back.
  else if (current.pt === 'stuck' && seen.stuck && /-questions\/.*\/(crop|answer)(\?|$)/.test(url)) {
    const s = seen.stuck;
    if (/\/answer/.test(url)) {
      s.sent += 1;
      if (s.hang) return undefined;
      if (s.lost) return req.socket.destroy();
      if (s.refuse) { res.writeHead(404, cors); return res.end(JSON.stringify({ detail: 'Not Found' })); }
      body = { answer: 'yes', provenance: '', reason: '' };
    } else if (s.noPicture.test(url)) { res.writeHead(404, cors); return res.end(JSON.stringify({ detail: 'Not Found' })); }
    else body = { image: WALL_PNG, width: 800, height: 960 };
  }
  // ONE ROUND, THEN THE END (?pt=visit, ?pt=ends): a few wall questions, a server that remembers, and a line that is slow or lost on demand.
  else if (seen.visit && /-questions(\?|$|\/.*\/(crop|answer)(\?|$))/.test(url)) {
    const v = seen.visit;
    if (/\/crop/.test(url)) body = { image: WALL_PNG, width: 800, height: 960 };
    else if (/\/answer/.test(url)) {
      const id = url.match(/\/(w\d)\/answer/)[1]; let raw = '';
      if (v.drop) return req.socket.destroy();   // (the browser may send it again by itself: that one is lost too)
      req.on('data', (c) => { raw += c; });
      req.on('end', () => {
        if (v.noPlaces && JSON.parse(raw).missing_taps) { res.writeHead(500, cors); return res.end('{}'); }
        v.saved[id] = JSON.parse(raw).answer; v.sent.push(`${id}=${v.saved[id]}`);
        const slow = v.slow; v.slow = 0;
        setTimeout(() => { res.writeHead(200, cors); res.end(JSON.stringify({ answer: 'x', provenance: '', reason: '' })); }, slow);
      });
      return undefined;
    } else if (!/wall-questions/.test(url)) body = { state: 'none', questions: [], summary: {} };
    else if (v.lose) { res.writeHead(v.lose, cors); return res.end('{}'); }
    else {
      const q = PLAN_TOOLS.wall_questions.questions[0];
      if (v.saved.w3 && v.more) v.n = 4;                      // the server has more to ask once these are answered
      body = { state: 'ready', summary: {}, questions: [1, 2, 3, 4].slice(0, v.n).map((n) => ({ ...q, id: `w${n}`, spot_id: `w${n}`, title: `apartment W${n}`, question: `Are the walls of W${n} covered?`, answer: v.saved[`w${n}`] || null })) };
      if (v.slowList) { const late = JSON.stringify(body); setTimeout(() => { res.writeHead(200, cors); res.end(late); }, v.slowList); return undefined; }
    }
  }
  // SLAB QUESTIONS THAT GET ANOTHER NAME (?pt=floors): floors 3 and 8 are one question until somebody else answers them, then one each;
  // the 5th floor is asked together with the 6th once it was left "Not sure".
  else if (seen.floors && /-questions(\?|$|\/.*\/(crop|answer)(\?|$))/.test(url)) {
    const f = seen.floors;
    if (/\/crop/.test(url)) body = { image: SPOT_PNG, width: 900, height: 625 };
    else if (/\/answer/.test(url)) {
      const id = url.match(/\/([a-z0-9]+)\/answer/)[1]; let raw = '';
      req.on('data', (c) => { raw += c; });
      req.on('end', () => {
        f.sent.push(`${id}=${JSON.parse(raw).choice}`);
        const no = id === 's38' && !f.taken;
        if (no) f.taken = true; else f.unsure = true;
        res.writeHead(no ? 409 : 200, cors);
        res.end(JSON.stringify(no ? { code: 'answered_by_other', detail: 'Someone else just answered this, so your answer was not saved. Look at the question again.' }
          : { id, answer: 'not_sure', saved: null, floor_revs: { FLOOR_5: 1 }, picked: null, provenance: '' }));
      });
      return undefined;
    } else if (!/deck-height/.test(url)) body = { state: 'none', questions: [], summary: {} };
    else {
      const q = PLAN_TOOLS.deck_height.questions.find((x) => x.id === 'dk1');
      const one = (id, floor, keys, more) => ({ ...q, id, spot_id: id, floor, question: `${floor}: how thick is the slab over ${keys.length > 1 ? 'each' : 'it'}?`, floor_keys: keys, evidence: id, split: null, floor_revs: Object.fromEntries(keys.map((k) => [k, 0])), ...more });
      const bo = { answer: 'yes', picked_option: 'o2', where: 'Saved: 8.5" slab (Bo, Dec 22, 2026).', help: 'This is saved. To change it, tap another answer.', finishes: '' };
      body = { state: 'ready', no_slab: [], questions: [
        ...(f.taken ? [one('s3', 'The 3rd floor', ['FLOOR_3'], bo), one('s8', 'The 8th floor', ['FLOOR_8'], bo)] : [one('s38', 'Floors 3 and 8', ['FLOOR_3', 'FLOOR_8'])]),
        f.unsure ? one('s5again', 'The 5th floor again', ['FLOOR_5'], { answer: 'not_sure', tapped: 'not_sure' }) : one('s5', 'The 5th floor', ['FLOOR_5'])] };
    }
  }
  // WHICH SIZE WILL YOU ORDER (backend lib/plan_size_questions.py): the button that was tapped is what is stored.
  else if (/\/spot-questions\/sq-[^/]+\/[^/]+\/answer(\?|$)/.test(url) && seen.size) {
    let raw = '';
    req.on('data', (c) => { raw += c; });
    req.on('end', () => {
      try { seen.size.posts.push(JSON.parse(raw)); } catch (e) { /* not json */ }
      const v = (seen.size.posts[seen.size.posts.length - 1] || {}).verdict;
      res.writeHead(200, cors);
      res.end(JSON.stringify({ answer: v === 'not_sure' || v === 'architect' ? 'not_sure' : 'yes', picked: v, seen: `v${seen.size.posts.length}`, reset_completeness: false }));
    });
    return undefined;
  }
  else if (seen.size && seen.size.alone && /\/(deck-height|column|layer|wall)-questions(\?|$)/.test(url)) body = { state: 'none', questions: [], no_slab: [], summary: {} };
  else if (/\/spot-questions(\?|$)/.test(url) && seen.size) {
    const last = (seen.size.posts[seen.size.posts.length - 1] || {}).verdict;
    const other = { ...PLAN_TOOLS.spot_questions.questions[0], number: 2, of: 2 };
    const open = !last || last === 'not_sure' || last === 'architect';
    const mine = { ...seen.size.q, answer: last ? (open ? 'not_sure' : 'yes') : null, picked: last || null, waiting: last === 'architect', mine: !!last, seen: `v${seen.size.posts.length}` };
    const qs = [...(open ? [mine] : []), ...(seen.size.alone ? [] : [other])];
    body = { ...PLAN_TOOLS.spot_questions, state: qs.length ? 'ready' : 'done', questions: qs,
      answered_sizes: open ? [] : [{ ...mine, chosen: 'Door type D-2: 36", 4 doors', chosen_by: 'Ann A, admin' }],
      summary: { ...PLAN_TOOLS.spot_questions.summary, open: qs.length, ...(seen.size.alone ? { groups: 0 } : {}) } };
  }
  // THE QUICK QUESTIONS (backend lib/plan_spot_questions.py): the list, one picture, and an answer.
  else if (/\/spot-questions\/answer-many(\?|$)/.test(url)) {
    // ASK ONCE: one answer for places that look the same. "Not sure" is stored on every place, so the list read again
    // gives the group back as NOT SURE (seen.grp); a yes or a no takes it off the list. SMOKE_OLD_SERVER=1 plays the
    // server before that was fixed (the group comes back with no answer): the control that shows this step can fail.
    let raw = '';
    req.on('data', (c) => { raw += c; });
    req.on('end', () => {
      try {
        const b = JSON.parse(raw);
        const verdict = (b.members && b.members[0] && b.members[0].verdict) || '';
        if (seen.grp) seen.grp.answered = verdict === 'tag' ? 'yes' : verdict;
        if (seen.aside) { seen.aside.answered = verdict; seen.aside.shown = b.shown; seen.aside.members = (b.members || []).filter((m) => m.verdict === verdict).length; }
      } catch (e) { /* not json */ }
    });
    body = { answered: 2, answer: 'not_sure', groups: {} };
  }
  else if (/\/spot-questions\/[^/]+\/[^/]+\/crop(\?|$)/.test(url)) {
    // (local look only: SMOKE_SPOT_IMAGE=<a png>, or a folder with <spot id>.png, shows a real picture instead of the stub)
    let real = process.env.SMOKE_SPOT_IMAGE || '';
    if (real && fs.statSync(real).isDirectory()) {
      real = path.join(real, `${url.match(/spot-questions\/[^/]+\/([^/]+)\/crop/)[1]}.png`);
      if (!fs.existsSync(real)) real = '';
    }
    const png = real ? fs.readFileSync(real) : null;
    body = png
      ? { image: 'data:image/png;base64,' + png.toString('base64'), width: png.readUInt32BE(16), height: png.readUInt32BE(20) }
      : { image: SPOT_PNG, width: 900 };
    // SMOKE_CROP_DELAY_MS: the picture arrives late, as on a slow line. The checks must wait for it, not for the words.
    const late = Number(process.env.SMOKE_CROP_DELAY_MS) || 0;
    if (late) return setTimeout(() => { res.writeHead(200, cors); res.end(JSON.stringify(body)); }, late);
  }
  else if (/\/spot-questions\/[^/]+\/[^/]+\/answer(\?|$)/.test(url)) {
    if (seen.flow) {
      const m = url.match(/spot-questions\/([^/]+)\/([^/]+)\/answer/);
      let raw = '';
      req.on('data', (c) => { raw += c; });
      // "Not sure" leaves the question open on the real server: only a yes or a no takes it off the list
      req.on('end', () => { try { if (JSON.parse(raw).verdict !== 'not_sure') seen.flow.spot.add(`${m[1]}/${m[2]}`); } catch (e) { /* not json */ } });
    }
    // a place of "Not counted, and why": counted by a person, or taken back
    const left = url.match(/spot-questions\/sc-a\/([^/]+)\/answer/);
    if (left) {
      let raw = '';
      req.on('data', (c) => { raw += c; });
      req.on('end', () => {
        try { seen.leftOut = { ...(seen.leftOut || {}), [left[1]]: JSON.parse(raw).verdict === 'tag' }; } catch (e) { /* not json */ }
        res.writeHead(200, cors); res.end(JSON.stringify({ answer: 'yes' }));
      });
      return undefined;
    }
    body = { state: 'open', answer: 'yes' };
  }
  // What people say of the drawings that disagree and of what an engineer must decide (backend lib/plan_place_answers.py)
  else if (/\/(drawing-disagreements\/answers|decide-answers)(\?|$)/.test(url) && req.method === 'POST') {
    let raw = '';
    req.on('data', (c) => { raw += c; });
    req.on('end', () => {
      const said = JSON.parse(raw || '{}');
      seen.placeAnswers.sent.push(said);
      const answers = {};
      for (const i of said.items) {
        const was = seen.placeAnswers.kept[i.id];
        answers[i.id] = seen.placeAnswers.kept[i.id] = { rev: i.rev + 1, answer: said.undo ? null : said.answer, note: said.note || (was && was.note) || '', by: 'Stub Person', role: 'Admin', day: 'Dec 29', mine: true, engineer: 'The engineer still decides this' };
      }
      res.writeHead(200, cors); res.end(JSON.stringify({ answers, conflicts: {} }));
    });
    return undefined;
  }
  // DRAWINGS THAT DISAGREE (backend lib/plan_disagree.py): the list, and the picture of one place.
  else if (/\/plan-clash\/[^/]+\/crop(\?|$)/.test(url)) body = { image: SPOT_PNG, width: 900, height: 625 };
  else if (/\/drawing-disagreements\/[^/]+\/[^/]+\/crop(\?|$)/.test(url)) body = { image: SPOT_PNG, width: 900, height: 625 };
  else if (/\/drawing-disagreements(\?|$)/.test(url)) {
    const d = PLAN_TOOLS.drawing_disagreements;
    body = current.pt === 'disagree' ? { ...d, findings: d.findings.map((f) => ({ ...f, shown: `mark-${f.key}`, engineer: false })), answers: { ...seen.placeAnswers.kept } } : d;
  }
  else if (current.pt === 'layerpick' && /\/(spot|column|deck-height|wall|layer)-questions(\?|$)/.test(url)) body = /\/layer-questions/.test(url) ? PLAN_TOOLS.layer_pick_questions : { state: 'none', questions: [], summary: {} };
  else if (current.pt === 'wallcard' && /\/(spot|column|deck-height|wall|layer)-questions(\?|$)/.test(url)) body = /\/wall-questions/.test(url) ? PLAN_TOOLS.wall_card_questions : { state: 'none', questions: [], summary: {} };
  else if (current.pt === 'walltype' && /\/(spot|column|deck-height|wall|layer)-questions(\?|$)/.test(url)) body = /\/wall-questions/.test(url) ? PLAN_TOOLS.wall_type_questions : { state: 'none', questions: [], summary: {} };
  // a SET-ASIDE question with dozens of places ("these look like wall-type marks, not window tags")
  else if (/\/spot-questions(\?|$)/.test(url) && seen.aside) {
    const members = Array.from({ length: 41 }, (_, i) => ({ group_id: `am${i}`, spot_id: `as${i}`, floor: `floor ${1 + (i % 6)}`,
      sheet: `A-10${i % 6}.00`, label: `W${1 + (i % 2)} ${i + 1}` }));
    const group = { kind: 'spot_group', group_id: 'aside-1', spot_id: 'aside-1', tag: 'W1, W2', sheet: null, floor: 'floors 1 to 6',
      set_aside: 'other_kind', question: 'These 41 look like wall-type marks, not window tags. Right?', where: '41 places: floors 1 to 6',
      help: 'Each yellow box marks what the app set aside. Look at every picture. Answer Yes only if NONE of them is a real tag.',
      callout: '', hidden: false, not_sure_opens_singles: true, answer: null, members, singles: [], finishes: 'One answer settles 41 places.',
      buttons: { yes: 'Yes, none of them is a tag', no: 'No, let me look one by one', not_sure: 'Not sure: show me one at a time' },
      verdicts: { yes: 'not_a_tag', no: 'open_one_by_one', not_sure: 'open_one_by_one' }, shown: 'stub-aside',
      building_blocked_by: [] };
    body = { ...PLAN_TOOLS.spot_questions, questions: seen.aside.answered ? [] : [group],
      summary: { ...PLAN_TOOLS.spot_questions.summary, open: seen.aside.answered ? 0 : 1 } };
  }
  // ONE PLACE WHOSE MARK THE APP COULD NOT READ, on a set whose schedules list 36 marks; then the whole floor, to tap on
  else if (/\/spot-questions(\?|$)/.test(url) && seen.marks) {
    const marks = Array.from({ length: 36 }, (_, i) => (i < 20 ? `D${i + 1}` : `W${i - 19}`));
    const one = { ...PLAN_TOOLS.spot_questions.questions[0], kind: 'spot', group_id: 'sc-m', spot_id: 'm1', question: 'Is this a door or window tag?',
      marks, answer: null, buttons: { yes: 'It is a tag', no: 'Not a tag', not_sure: 'Not sure' }, verdicts: { yes: 'tag', no: 'not_a_tag', not_sure: 'not_sure' } };
    const floor = { ...one, kind: 'complete', group_id: 'sc-f', spot_id: 'complete', question: 'Are all the door and window tags on this floor circled?', marks: undefined, tap: true,
      buttons: { yes: 'Yes, all circled', no: 'No, one has no circle', not_sure: 'Not sure' }, verdicts: { yes: 'all_marked', no: 'some_missing', not_sure: 'not_sure' } };
    body = { ...PLAN_TOOLS.spot_questions, questions: [seen.marks === 'floor' ? floor : one], not_counted: [], summary: { ...PLAN_TOOLS.spot_questions.summary, open: 1 } };
  }
  else if (/\/spot-questions(\?|$)/.test(url) && seen.grp) {
    const mem = (n) => ({ group_id: `gm${n}`, spot_id: `sm${n}`, floor: `${n}nd floor`, sheet: `A-10${n}.00`, label: `${n}nd floor` });
    const group = { kind: 'spot_group', group_id: 'many-1', spot_id: 'many-1', tag: 'D36', sheet: null, floor: '2nd floor, 3rd floor',
      question: 'Are all 2 of these D36 doors?', where: '2 places that look the same: 2nd floor, 3rd floor', help: 'Each picture is a different place.',
      callout: '', hidden: false, buttons: { yes: 'Yes, all of them', no: 'No, let me look one by one', not_sure: 'Not sure' },
      answer: seen.grp.answered === 'not_sure' && !process.env.SMOKE_OLD_SERVER ? 'not_sure' : null, members: [mem(2), mem(3)], singles: [],
      finishes: 'One answer settles 2 places of D36.', building_blocked_by: [],
      verdicts: { yes: 'tag', no: 'open_one_by_one', not_sure: 'not_sure' }, shown: 'stub-group' };
    const other = { ...PLAN_TOOLS.spot_questions.questions[0], tag: 'G2', question: 'Is this a G2 door?', group_id: 'g2', spot_id: 'sg2', number: 2, of: 2 };
    const qs = seen.grp.answered === 'yes' ? [other] : [group, other];
    body = { ...PLAN_TOOLS.spot_questions, questions: qs, summary: { ...PLAN_TOOLS.spot_questions.summary, open: qs.length } };
  }
  else if (/\/spot-questions(\?|$)/.test(url)) {
    body = /^noslab|^making$/.test(current.pt || '') ? { state: 'none', questions: [], summary: {} } : PLAN_TOOLS.spot_questions;
    if (seen.leftOut && body.not_counted) body = { ...body, not_counted: body.not_counted.map((r) => ({ ...r, counted: !!seen.leftOut[r.spot_id] })) };
    // the counting walk (seen.flow): the server stops listing what was answered, and says "done" when nothing is left
    if (seen.flow) {
      const left = body.questions.filter((q) => !seen.flow.spot.has(`${q.group_id}/${q.spot_id}`));
      body = left.length ? { ...body, questions: left } : { state: 'done', questions: [], summary: { ...body.summary, open: 0 } };
    }
  }
  // HOW TALL ARE THE FULL-HEIGHT WALLS (backend lib/plan_deck_height.py): one question per floor, the drawings' own heights.
  // DO THE BLUE LINES COVER EVERY WALL (backend lib/plan_wall_confirm.py): one question per apartment, its picture, an answer.
  // (local look only: SMOKE_WALL_IMAGE=<a png> shows a real picture of an apartment instead of the stub)
  else if (current.pt === 'wallcard' && /\/wall-questions\/[^/]+\/crop(\?|$)/.test(url)) body = { image: WALL_PNG, ...PLAN_TOOLS.wall_card_pictures[Number((url.match(/plan=(\d+)/) || [])[1] || 0)] };
  else if (/\/wall-questions\/[^/]+\/crop(\?|$)/.test(url)) {
    body = process.env.SMOKE_WALL_IMAGE
      // the size the server would say: the picture's own, read from the PNG's header
      ? (() => { const png = fs.readFileSync(process.env.SMOKE_WALL_IMAGE);
        return { image: 'data:image/png;base64,' + png.toString('base64'), width: png.readUInt32BE(16), height: png.readUInt32BE(20), geometry_hash: 'abc123' }; })()
      : { image: WALL_PNG, width: 800, height: 960, geometry_hash: 'abc123' };
  }
  else if (/\/wall-questions\/[^/]+\/answer(\?|$)/.test(url)) {
    // keep what was posted, so the smoke can check the optional taps ride only on a No
    if (seen.wallFail) { res.writeHead(seen.wallFail, cors); return res.end(JSON.stringify({ detail: 'stub' })); }   // a 409 (walls changed) or a 403, on demand
    let raw = '';
    req.on('data', (c) => { raw += c; });
    req.on('end', () => { try { (seen.wallPosts = seen.wallPosts || []).push(JSON.parse(raw)); } catch (e) { /* not json */ } });
    if (seen.flow) { const m = url.match(/wall-questions\/([^/]+)\/answer/); if (m) seen.flow.wall.add(decodeURIComponent(m[1])); }
    body = { id: 'w1', answer: 'yes', provenance: 'answered by Roy, Admin, Dec 18, 2026', reason: '' };
  }
  else if (/\/wall-questions(\?|$)/.test(url)) {
    body = /^(noslab|making)$/.test(current.pt || '') ? { questions: [] } : PLAN_TOOLS.wall_questions;
    if (seen.flow) { const left = body.questions.filter((q) => !seen.flow.wall.has(q.id)); body = left.length ? { ...body, questions: left } : { state: 'none', questions: [], summary: body.summary }; }
  }
  // IS THIS A COLUMN (backend lib/plan_column_questions.py): one question per place the structural reader could not measure.
  else if (/\/column-questions\/[^/]+\/crop(\?|$)/.test(url)) body = { image: SPOT_PNG, width: 900, height: 450, geometry_hash: 'c1h' };
  else if (/\/column-questions\/[^/]+\/answer(\?|$)/.test(url)) {
    if (seen.flow) seen.flow.columns = true;
    body = { id: 'col_1', answer: 'yes', provenance: 'answered by Roy, Admin, Dec 22, 2026' };
  }
  else if (/\/column-questions(\?|$)/.test(url)) body = (/^noslab|^making$/.test(current.pt || '') || (seen.flow && seen.flow.columns) ? null : PLAN_TOOLS.column_questions) || { state: 'none', questions: [], summary: { questions: 0, answered: 0 } };
  // ARE THESE WALLS (backend lib/plan_layer_questions.py): one question per layer per set; none on the fixture projects
  else if (/\/layer-questions\/[^/]+\/crop(\?|$)/.test(url)) body = { image: SPOT_PNG, width: 900, height: 450, geometry_hash: 'l1h' };
  else if (/\/layer-questions\/[^/]+\/answer(\?|$)/.test(url)) {
    let raw = '';
    req.on('data', (c) => { raw += c; });
    req.on('end', () => { try { (seen.layerPosts = seen.layerPosts || []).push(JSON.parse(raw)); } catch (e) { /* not json */ } });
    body = { id: 'layer_1', answer: 'no', provenance: 'answered by Roy, Admin, Dec 23, 2026' };
  }
  else if (/\/layer-questions(\?|$)/.test(url)) body = (!/^noslab|^making$/.test(current.pt || '') && PLAN_TOOLS.layer_questions) || { state: 'none', questions: [], summary: { questions: 0, answered: 0 } };
  // LOCAL LOOK ONLY (SMOKE_REAL_DECK=<json outside the repo>): the questions, crops and answers captured from the real routes on a real
  // project, so the screenshots show the real printed notes. Never committed: they are a customer's drawings.
  else if (REAL_DECK && /\/deck-height-questions\/([^/?]+)\/crop/.test(url)) {
    const id = url.match(/\/deck-height-questions\/([^/?]+)\/crop/)[1];
    const q = new URL(url, 'http://x').searchParams;
    body = REAL_DECK.crops[`${id}|${q.get('part')}|${q.get('n')}|${q.get('k')}`] || { image: SPOT_PNG, width: 900 };
  }
  else if (REAL_DECK && /\/deck-height-questions\/([^/?]+)\/answer/.test(url)) {
    const id = url.match(/\/deck-height-questions\/([^/?]+)\/answer/)[1];
    let raw = '';
    req.on('data', (c) => { raw += c; });
    req.on('end', () => {
      let b = {}; try { b = JSON.parse(raw); } catch (e) { /* not json */ }
      (seen.deckPosts = seen.deckPosts || []).push({ id, ...b });
      const two = REAL_DECK.before.questions.find((q) => q.proposal && /2 and 3/.test(q.floor));
      if (b.choice === 'not_sure' && two && id === two.id) seen.deckNo = true;
      res.writeHead(200, cors);
      res.end(JSON.stringify({ id, floor_revs: b.floor_revs, answer: b.choice === 'not_sure' ? 'not_sure' : 'yes', picked: null, provenance: '' }));
    });
    return;
  }
  else if (REAL_DECK && /\/deck-height-questions(\?|$)/.test(url)) body = seen.deckNo ? REAL_DECK.after : REAL_DECK.before;
  else if (/\/deck-height-questions\/[^/]+\/crop(\?|$)/.test(url)) body = { image: SPOT_PNG, width: 900 };
  else if (/^noslab_(walls|retry)$/.test(current.pt || '') && /\/deck-height-questions\/[^/]+\/answer(\?|$)/.test(url)) {
    seen.floorRefused = true;     // the drawings changed under the floor list: the floor is now a question
    seen.listFails = current.pt === 'noslab_retry';   // ... and the next read of the list fails once
    res.writeHead(409, cors); return res.end(JSON.stringify({ detail: 'stub', code: 'drawings_changed' }));
  }
  else if (/\/deck-height-questions\/[^/]+\/answer(\?|$)/.test(url)) {
    if (seen.flow) { const m = url.match(/deck-height-questions\/([^/]+)\/answer/); if (m) seen.flow.deck.add(decodeURIComponent(m[1])); }
    let raw = '';
    req.on('data', (d) => { raw += d; });
    req.on('end', () => { try { (seen.deckPosts = seen.deckPosts || []).push(JSON.parse(raw)); } catch (e) { /* not json */ } });
    body = { id: 'dk1', answer: 'yes', picked: '9\'-8"' };
  }
  else if (seen.listFails && /\/deck-height-questions(\?|$)/.test(url)) {
    seen.listFails = false;
    res.writeHead(503, cors); return res.end(JSON.stringify({ detail: 'The drawings could not be read just now. Try again in a few minutes.' }));
  }
  else if (/\/deck-height-questions(\?|$)/.test(url)) {
    body = current.pt === 'making' ? { state: 'none', questions: [] } : !/^noslab/.test(current.pt || '') ? PLAN_TOOLS.deck_height
      : { state: seen.floorRefused ? 'ready' : 'none', questions: seen.floorRefused ? [PLAN_TOOLS.deck_height.questions.find((q) => !q.answer)] : [], no_slab: PLAN_TOOLS.deck_height.no_slab, why_none: 'stub' };
    if (seen.flow) { const left = body.questions.filter((q) => !seen.flow.deck.has(q.id)); body = left.some((q) => q.answer !== 'yes') ? { ...body, questions: left } : { ...body, state: 'none', questions: [] }; body = { ...body, no_slab: [] }; }  // (the floors with no slab question end the run on their own list: checked on ?pt=noslab)
  }
  else if (/\/plan-scan-check(\?|$)/.test(url)) body = { unread_files: current.pt === 'baily' ? ['Owners set.pdf'] : [], partial: [], ocr: 0, where_ocr: [] };
  // THE SLEEVE DRAWING (backend lib/plan_sleeve_store.py)
  else if (/\/sleeve-drawings(\/|\?|$)/.test(url)) {
    const u = new URL(url, 'http://x');
    const rest = u.pathname.split('/sleeve-drawings')[1];
    const has = seen.sleeveRiser ? SLEEVES.added : seen.sleeveRule ? SLEEVES.ready : SLEEVES.no_rule;
    if (/\/risers\//.test(rest) && req.method !== 'OPTIONS') {
      let raw = '';
      req.on('data', (c) => { raw += c; });
      req.on('end', () => {
        (seen.sleeveRisers = seen.sleeveRisers || []).push([req.method, rest, JSON.parse(raw || '{}'), u.search]);
        if (req.method === 'POST' && seen.loseAnswer) { res.destroy(); return; }      // it came through, and the answer to it is lost (a browser sends it once more by itself)
        seen.sleeveRiser = req.method !== 'DELETE';
        res.writeHead(200, cors); res.end(JSON.stringify({ ok: true, changed_at: 'x' }));
      });
      return undefined;
    }
    if (req.method === 'PUT') {
      let raw = '';
      req.on('data', (c) => { raw += c; });
      req.on('end', () => {
        const said = JSON.parse(raw || '{}');
        (seen.sleevePuts = seen.sleevePuts || []).push([rest, said]);
        if (rest === '/rule') seen.sleeveRule = said.add_in;
        if (rest === '/ask') seen.sleeveAsked = true;
        res.writeHead(200, cors); res.end(JSON.stringify({ ok: true, changed_at: 'x' }));
      });
      return undefined;
    }
    if (/\/place-map$/.test(rest)) body = { ...SLEEVES.map, image: SLEEVE_PLACE };
    else if (/\/picture$/.test(rest)) {
      (seen.sleevePictures = seen.sleevePictures || []).push(u.search);
      const looks = SLEEVE_LOOKS[u.searchParams.get('line')];
      const look = looks && looks[Number(u.searchParams.get('page') || 1) - 1];
      body = look ? { ...look, image: `data:image/png;base64,${look.image}` } : { ...SLEEVES.picture, image: SLEEVE_PNG };
    } else if (/\.(pdf|xlsx|dxf)$/.test(rest)) {
      (seen.sleeveFiles = seen.sleeveFiles || []).push(rest);
      res.writeHead(200, { ...cors, 'Content-Type': 'application/octet-stream' });
      return res.end('stub');
    } else if (rest) {
      const f = has.floors[decodeURIComponent(rest.slice(1))];
      body = f && { ...f, decide: f.decide.map((t) => ({ ...t, id: `e${f.key}-${t.no}`, shown: `mark-${t.no}` })), answers: { ...seen.placeAnswers.kept } };
      seen.sleeveBuilt = true;
    }
    else if (current.pt === 'sleeves' && !seen.sleeveAsked && u.searchParams.get('ask')) body = { status: 'not_asked', can: true, own: [], floors: [], sets: [] };
    else body = current.pt === 'sleeves' ? has.list : { status: 'not_ready', floors: [], sets: [] };
  }
  else if (/\/takeoff-list(\?|$)/.test(url)) { (seen.lists = seen.lists || []).push(decodeURIComponent(url)); body = takeoffList(new URL(url, 'http://x').searchParams); }
  else if (/\/takeoff-summary(\?|$)/.test(url)) body = current.pt === 'baily' ? PLAN_TOOLS.takeoff_summary_baily : PLAN_TOOLS.takeoff_summary;
  else if (/\/plan-model3d(\?|$)/.test(url)) body = current.pt === 'baily' ? PLAN_TOOLS.model_baily : ['unread', 'reading', 'failed'].includes(current.pt) ? PLAN_TOOLS.model_unread : PLAN_TOOLS.model;
  // "What is this hatching?" (backend lib/plan_hatch_meaning.py)
  else if (/\/hatch-questions(\?|$)/.test(url)) {
    if (current.pt === 'hatching' && seen.hatch.down) { seen.hatch.down = false; res.writeHead(503, cors); res.end('{"detail":"down"}'); return undefined; }
    body = current.pt === 'hatching' ? { state: 'ready', questions: HATCH_QS.map(hatchNow), summary: { questions: 2, answered: 0 } } : { state: 'none', questions: [], summary: { questions: 0, answered: 0 } };
  }
  else if (/\/hatch-questions\/[^/]+\/crop(\?|$)/.test(url)) body = /hatch_a1/.test(url) ? { image: WALL_PNG, width: 800, height: 960 } : { image: SPOT_PNG, width: 900, height: 625 };
  else if (/\/hatch-questions\/[^/]+\/answer(\?|$)/.test(url) && req.method === 'POST') {
    let raw = '';
    req.on('data', (c) => { raw += c; });
    req.on('end', () => {
      const said = JSON.parse(raw || '{}');
      const id = url.match(/hatch-questions\/([^/]+)\/answer/)[1];
      const { kept, sent } = seen.hatch;
      sent.push({ id, ...said });
      if (seen.hatch.taken) { seen.hatch.taken = false; kept[id] = { rev: (kept[id] ? kept[id].rev : 0) + 1, answer: 'below' }; }
      const rev = kept[id] ? kept[id].rev : 0;
      const stale = said.rev !== rev || said.evidence_hash !== `${id}@${rev}`;
      if (!stale) kept[id] = { rev: rev + 1, answer: said.answer };
      res.writeHead(stale ? 409 : 200, cors);
      res.end(JSON.stringify(stale ? { detail: { message: 'Ann Stub answered this question since your screen loaded (concrete wall below). Look at the question again, then answer.', answer: 'below' } } : hatchNow(HATCH_QS.find((q) => q.id === id))));
    });
    return undefined;
  }
  else if (/\/plan-clash(\?|$)/.test(url) && current.pt === 'hatching') body = { ...HATCH_LIST, answers: { ...seen.problemAnswers.kept } };
  // What people say of the problems list (backend lib/plan_clash_answers.py)
  else if (/\/plan-clash\/answers(\?|$)/.test(url) && req.method === 'POST') {
    let raw = '';
    req.on('data', (c) => { raw += c; });
    req.on('end', () => {
      const said = JSON.parse(raw || '{}');
      seen.problemAnswers.sent.push(said);
      const answers = {}; const conflicts = {};
      for (const i of said.items) {
        const was = seen.problemAnswers.kept[i.id];
        if (seen.problemAnswers.taken) {
          conflicts[i.id] = 'Ann Stub answered this just before you: Real problem. You can still change it.';
          seen.problemAnswers.kept[i.id] = { rev: 1, answer: 'real_problem', words: 'Real problem', note: '', by: 'Ann Stub', role: 'Project Manager', day: 'Dec 27', mine: false, engineer: 'The engineer still decides this' };
        } else {
          seen.problemAnswers.kept[i.id] = { rev: i.rev + 1, answer: said.undo ? null : said.answer, note: said.note || (was && was.answer === said.answer ? was.note : ''), by: 'Stub Person', role: 'Admin', day: 'Dec 27', mine: true, engineer: 'The engineer still decides this' };
        }
        answers[i.id] = seen.problemAnswers.kept[i.id];
      }
      const none = Object.keys(conflicts).length === said.items.length;
      seen.problemAnswers.taken = false;
      res.writeHead(none ? 409 : 200, cors);
      res.end(JSON.stringify(none ? { detail: { message: Object.values(conflicts)[0], conflicts, answers } } : { answers, conflicts }));
    });
    return undefined;
  }
  else if (/\/plan-clash(\?|$)/.test(url) && current.pt === 'usual') body = { ...USUAL_LIST, answers: { ...seen.problemAnswers.kept } };
  else if (/\/plan-clash(\?|$)/.test(url) && current.pt === 'answers') body = { ...ANSWER_LIST, answers: { ...seen.problemAnswers.kept } };
  else if (/\/plan-clash(\?|$)/.test(url)) {
    body = current.pt === 'baily' ? PLAN_TOOLS.clash_baily : ['unread', 'reading', 'failed'].includes(current.pt) ? PLAN_TOOLS.clash_unread
      : current.pt === 'stale' ? PLAN_TOOLS.clash_not_ready : current.pt === 'problems' ? PLAN_TOOLS.clash_long : PLAN_TOOLS.clash;
  }
  else if (/\/drawing-files-status(\?|$)/.test(url)) body = current.pt === 'changed' ? DRAWING_FILES : { files: [], failed_count: 0, drawings_changed: null };
  else if (current.pt === 'changed' && /\/dropbox-files(\?|$)/.test(url)) body = DRAWING_LIST;
  else if (/\/plan-address(\?|$)/.test(url)) body = current.pt === 'address' ? { drawings: '9 East Test Street, Bronx', project: '1 Test St, Brooklyn', may_edit: true } : { drawings: null, project: null, may_edit: true };
  else if (/\/address\/look-up(\?|$)/.test(url)) body = { typed: '9 East Test Street, Bronx', address: '9 EAST TEST STREET, Bronx, NY, USA', nyc_bin: '2000001', bbl: '2000010002', known: true, differs: false, same_building: false,
    now: { address: PROJECT.address, nyc_bin: PROJECT.nyc_bin, bbl: '3000010002' } };
  else if (current.pt === 'setlost' && /\/plan-set-run(\?|$)/.test(url)) body = { ...setRun('done'), run: { ...setRun('done').run, gaps: true, words: 'Ready, but PL.pdf did not arrive', detail: 'PL.pdf did not arrive. Send it again.',
    never_came: ['PL.pdf'], left_out: [{ name: 'OLD.pdf', by: 'Sam' }] } };
  else if (/\/plan-set-run(\?|$)/.test(url)) body = /^(reading|making)$/.test(current.pt || '') ? setRun('working') : current.pt === 'setdone' ? setRun('done')
    : current.pt === 'setgaps' ? { ...setRun('done'), run: { ...setRun('done').run, gaps: true, words: 'Ready, but ST.pdf could not be read', detail: 'ST.pdf could not be read. It is not in these numbers.' } } : { run: null, read_before: current.pt !== 'unread' };
  else if (/\/plan-glyphs\/status(\?|$)/.test(url)) {
    body = { unread: PLAN_TOOLS.reading_unread, reading: PLAN_TOOLS.reading_running, failed: PLAN_TOOLS.reading_failed }[current.pt] || PLAN_TOOLS.reading;
  }
  else if (url.includes('/dob-freshness')) body = DOB_FRESHNESS;
  else if (url.match(/\/api\/projects\/p1\/dob-logs(\?|$)/)) body = DOB_LOGS;
  else if (url.match(/\/api\/projects\/p1(\?|$)/)) body = seen.addressToCheck ? { ...PROJECT, nyc_bin: null, address_unmatched: 'unseen' } : PROJECT;
  else if (url.match(/\/api\/projects(\?|\/|$)/)) body = [PROJECT];
  else if (url.match(/\/api\/workers\/w1(\?|$)/)) body = WORKER;
  else if (url.match(/\/api\/workers(\?|$)/)) body = [WORKER];
  // THE FILED READS, BEFORE the generic /logbooks match below — which would
  // otherwise swallow them and hand back [], mounting the UNFILED branch and
  // reporting green while executing none of the filed view.
  else if (/\/api\/logbooks\/lb2(\?|$)/.test(url)) body = FILED_TOOLBOX;
  else if (/\/api\/logbooks\/lb[0-9]+(\?|$)/.test(url)) body = FILED_DAILY;
  else if (filed && /\/api\/logbooks\/project\//.test(url)) {
    body = filed === 'toolbox_talk' ? [FILED_TOOLBOX] : [FILED_DAILY];
  }
  else if (/\/(logbooks|checkins|nfc|site-devices|documents|reports|notifications|annotations|admins|companies)/.test(url)) body = [];
  res.writeHead(200, cors);
  if (current.pt === 'stuck' && body && Array.isArray(body.questions)) {
    const open = body.questions.filter((q) => !q.answer);
    body = { ...body, no_slab: [], questions: /wall-questions/.test(url) ? open : open.slice(0, 1) };
  }
  // every list of questions reads back answered, the column and layer questions too (the server's do after "Not sure")
  if (seen.stored && body && Array.isArray(body.questions) && /\/(spot|deck-height|wall|column|layer)-questions(\?|$)/.test(url)) {
    body = { ...body, questions: body.questions.map((q) => ({ ...q, answer: q.answer || 'not_sure' })) };
  }
  res.end(JSON.stringify(body));
}

// Console noise that is not a mount failure. Keep this list SHORT and specific —
// every entry is a class of bug this test can no longer see.
const IGNORE = [
  /Download the React DevTools/i,
  /useNativeDriver/i,
  /componentWillReceiveProps/i,
  /was not wrapped in act/i,
  /favicon\.ico/i,
  /Failed to load resource.*404/i,
];
const ignored = (t) => IGNORE.some((re) => re.test(t));

(async () => {
  await new Promise((r) => server.listen(PORT, r));

  // The API, as a real origin on the real hostname. --host-resolver-rules
  // points Chromium's DNS at it; --ignore-certificate-errors accepts the
  // throwaway cert. Nothing is intercepted, so the browser preflights for real.
  const tls = selfSignedCert();
  const apiServer = https.createServer({ key: tls.key, cert: tls.cert }, apiHandler);
  await new Promise((r) => apiServer.listen(API_PORT, '127.0.0.1', r));

  const launch = {
    headless: true,
    args: [
      '--no-sandbox',
      `--host-resolver-rules=MAP ${API_HOST} 127.0.0.1:${API_PORT}`,
      '--ignore-certificate-errors',
      // Takeoff & Model draws a WebGL canvas; a headless Chromium with no GPU needs the software rasteriser.
      '--use-angle=swiftshader',
      '--enable-unsafe-swiftshader',
      '--ignore-gpu-blocklist',
    ],
  };
  if (process.env.CHROME) launch.executablePath = process.env.CHROME;
  const browser = await chromium.launch(launch);

  const failures = [];
  let checked = 0;

  for (const theme of THEMES) {
    const VIEW_W = Number(process.env.SMOKE_VIEWPORT_WIDTH) || 1280;
    const PHONE = VIEW_W <= 500;   // a phone-sized run: a touch screen, and the phone checks below apply
    const ctx = await browser.newContext({ viewport: { width: VIEW_W, height: Number(process.env.SMOKE_VIEWPORT_HEIGHT) || 900 }, hasTouch: PHONE, isMobile: PHONE });
    await ctx.addInitScript(([t, u, th, stale]) => {
      localStorage.setItem('blueview_token', t);
      localStorage.setItem('blueview_user', u);
      localStorage.setItem('blueview_theme', th);
      window.__mvStats = [];   // the viewer's frame counter and test hooks (draw calls, where a part is on screen)
      window.__mvStale = !!stale;   // CONTROL RUN ONLY: the viewer skips its camera refresh, as it did before the names were measured
    }, [JWT, JSON.stringify(USER), theme, process.env.SMOKE_STALE_CAMERA === '1']);

    for (const route of (process.env.SMOKE_ONLY_ROUTE ? [process.env.SMOKE_ONLY_ROUTE] : ROUTES)) {
      if (ONLY_ROUTE && !route.includes(ONLY_ROUTE)) continue;
      const page = await ctx.newPage();
      await page.addInitScript(SEEN_PART);
      // a plan screen shows sheet numbers with a non-breaking hyphen (U+2011) so they never split across lines: the text
      // checks read it as a hyphen; sheetsOnOneLine() reads the raw text
      await page.addInitScript(() => {
        const d = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'innerText');
        Object.defineProperty(HTMLElement.prototype, 'innerText', { ...d, get() { return d.get.call(this).replace(/\u2011/g, '-'); } });
      });
      const me = siteRoute(route) ? SITE_USER : USER;
      // Page-level init scripts run after the context one, so this overwrites
      // the stored user for the gate tablet without disturbing the other routes.
      if (me !== USER) await page.addInitScript((u) => localStorage.setItem('blueview_user', u), JSON.stringify(me));
      // The route says whether this mount is of a FILED log; the stub answers
      // the by-project read accordingly. Without it every logbook route mounts
      // an empty editable day and the filed view is never executed.
      current.filed = (route.match(/[?&]filed=([a-z_]+)/) || [])[1] || null;
      current.me = me;
      seen.floorRefused = false;
      seen.listFails = false;
      seen.sleeveRule = null; seen.sleeveRiser = false; seen.sleeveRisers = []; seen.sleeveAsked = false; seen.sleeveBuilt = false; seen.lists = []; seen.sleevePuts = []; seen.sleevePictures = []; seen.sleeveFiles = [];
      seen.problemAnswers = { sent: [], kept: {}, taken: false };
      seen.placeAnswers = { sent: [], kept: {} };
      seen.hatch = { sent: [], kept: {}, taken: false, down: true };
      seen.stored = false;
      seen.stuck = /pt=stuck/.test(route) ? { noPicture: /./, refuse: true, lost: false, hang: false, sent: 0 } : null;
      seen.visit = /pt=(visit|ends)/.test(route) ? { saved: {}, sent: [], slow: 0, lose: 0, n: 3, more: /pt=ends/.test(route), slowList: 0, drop: false, noPlaces: false } : null;
      seen.floors = /pt=floors/.test(route) ? { taken: false, unsure: false, sent: [] } : null;
      seen.deckNo = false;   // a fresh mount of the questions screen starts from the list before any No
      current.pt = (route.match(/[?&]pt=([a-z_]+)/) || [])[1] || null;
      // A FIRST VISIT. The routes share one browser, and this screen opens on the question the last visit left open: one that
      // a plan-tools route above had looked at came up instead of question 1, when the machine was slow enough to keep it.
      if (route.startsWith('/projects/p1/plan-questions')) {
        await page.addInitScript(() => Object.keys(localStorage).filter((k) => k.startsWith('bv_last:')).forEach((k) => localStorage.removeItem(k)));
      }
      // The phone app's web view: its storage is empty, and the script with the sign-in comes 700 ms after the page asked for it.
      if (/pt=in_app/.test(route)) {
        const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'utils', 'buildingInApp.js'), 'utf8').replace(/export (const|function)/g, '$1')
          .replace(/https:\/\/app\.levelog\.com/g, `http://localhost:${PORT}`);
        const script = new Function('process', `${src}; return startScript({ token: ${JSON.stringify(JWT)}, user: ${JSON.stringify(me)}, dark: ${theme === 'dark'} });`)({ env: {} });
        await page.addInitScript((give) => {
          if (window.top !== window) return;
          localStorage.clear();
          window.__asked = 0; window.__up = false;
          window.ReactNativeWebView = { postMessage: (m) => {
            const { type } = JSON.parse(m);
            if (type === 'building-page') window.__up = true;
            if (type === 'building-needs-sign-in' && !window.__asked++) setTimeout(() => window.eval(give), 700);
          } };
        }, script);
      }
      const errors = [];
      page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`));
      page.on('console', (m) => {
        if (m.type() !== 'error') return;
        const t = m.text();
        if ((seen.stuck || seen.visit || seen.floors) && /Failed to load resource/.test(t)) return;   // the failures this route is about
        if (seen.floorRefused && /Failed to load resource.*\b(409|503)\b/.test(t)) return;
        if (seen.wallFail && /Failed to load resource.*\b(409|403)\b/.test(t)) return;   // the refusal this run asked the stub for
        if (/pt=address/.test(route) && /Failed to load resource.*\b409\b/.test(t)) return;   // the refused save this run asks for
        if (seen.loseAnswer && /Failed to load resource/.test(t)) return;   // the answer this run lost on purpose
        if (/pt=(answers|hatching)/.test(route) && /Failed to load resource/.test(t)) return;   // no connection and a refusal are what this route is about
        if (!ignored(t)) errors.push(`console: ${t.slice(0, 300)}`);
      });

      try {
        // The no-slab-question checks are a phone's: LOAD at phone width. Resizing a loaded desktop page across 1024 swaps
        // the app's shell, which mounts the screen again and reads everything again, so a check made right after the
        // resize saw the old page go and the new one not there yet.
        if (/plan-tools\?(pt=noslab|pt=phone|only=3d)/.test(route)) await page.setViewportSize({ width: 390, height: 844 });
        await page.goto(`http://localhost:${PORT}${route}`, { waitUntil: 'networkidle', timeout: 45000 });
        await page.waitForTimeout(1800);
        const boundary = await page.evaluate(() => {
          const body = document.body.innerText || '';
          const hit = ['Something went wrong', 'is not defined', 'is not a function', 'Unmatched Route']
            .find((s) => body.includes(s));
          return hit || null;
        });
        if (boundary) errors.push(`error-boundary/undefined-ref: "${boundary}"`);
        if (route === '/project/p1/dob-logs') {
          const missing = await page.evaluate((want) => {
            const body = document.body.innerText || '';
            return want.filter((s) => !body.includes(s));
          }, DOB_SCREEN_MUST_SHOW);
          if (missing.length) errors.push(`Compliance screen did not show: ${missing.join(', ')}`);
          if (process.env.SMOKE_SHOT_DIR) {
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `compliance-546-${theme}.png`),
                                    fullPage: true });
          }
        }
        if (REAL_DECK && route === '/projects/p1/plan-questions') {
          // the real Baily confirm questions: Yes and No together under the picture, then "after No"
          const grab = async (name) => { if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `${name}-${theme}.png`), fullPage: false }); };
          const until = async (re) => {
            for (let i = 0; i < 12; i += 1) {
              const now = await page.evaluate(() => document.body.innerText || '');
              if (re.test(now)) return true;
              await page.getByText('Not sure', { exact: true }).first().click().catch(() => null);
              await page.waitForTimeout(600);
            }
            return false;
          };
          // every slab question shows its first answer in full without scrolling (read before anything is tapped on it)
          const firstVisible = async (tag) => {
            const g = await page.evaluate(() => {
              const btns = [...document.querySelectorAll('[role="button"]')];
              const label = (e) => (e.getAttribute('aria-label') || e.textContent || '').trim();
              const slabs = btns.filter((e) => /^(Yes, )?\d+(\.\d+)?" slab$/.test(label(e))).map((e) => e.getBoundingClientRect());
              const back = btns.find((e) => /Go back one question/.test(label(e)));
              return { top: slabs.length ? slabs[0].top : null, bottom: slabs.length ? Math.max(...slabs.map((r) => r.bottom)) : null, dockTop: back ? back.getBoundingClientRect().top : window.innerHeight };
            });
            if (g.bottom === null || g.top < 0 || g.bottom > g.dockTop) errors.push(`${tag} (${theme}): the slab choices are not all on the first screen ${JSON.stringify(g)}`);
            if (!(await page.evaluate(() => document.body.innerText || '')).includes('Another thickness')) errors.push(`${tag} (${theme}): no "Another thickness" choice`);
            await sheetsOnOneLine(page, errors, `${tag} (${theme})`);
            await bannedWords(page, errors, `${tag} (${theme})`);
            await zoomOnOneLine(page, errors, `${tag} (${theme})`);
          };
          const conflict = REAL_DECK.before.questions.some((q) => q.conflict);
          if (conflict) {
            if (!(await until(/The 2nd floor: S-202\.00 now prints an 8" slab\. Use 8"\?/))) errors.push('real: the conflict question never showed');
            await page.waitForTimeout(1500);
            await firstVisible('real conflict');
            const c = await page.evaluate(() => document.body.innerText || '');
            for (const w of ['It printed 10" when Admin answered on ', 'Full-height walls would be 9\'-8" (they were 9\'-6").', 'Yes, 8" slab', 'No, keep 10"', 'Not sure']) if (!c.includes(w)) errors.push(`real conflict: did not show ${w}`);
            await grab('real-conflict');
            await page.getByText(/(other|general) slab notes? (on these sheets|for every floor)/).first().click().catch(() => null);
            await page.waitForTimeout(1500);
            await bannedWords(page, errors, `real conflict notes open (${theme})`);
          }
          // the first slab question also lists the notes of the sheets that cover every floor
          if (await until(/how thick is the slab over (?:it|each)\?[\s\S]*general slab notes? for every floor/)) {
            await page.waitForTimeout(1500);
            await firstVisible('real first slab question');
            await grab('real-first-closed');
            await grab('real-floor-1');
            if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `real-floor-1-full-${theme}.png`), fullPage: true });
            await pickThickness(page, errors, `real picker (${theme})`, { inches: 10, part: '1/4', shot: `real-picker-${theme}` });
            await page.getByText(/(other|general) slab notes? (on these sheets|for every floor)/).first().click().catch(() => null);
            await page.waitForTimeout(2000);
            const long = async (name) => { if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `${name}-${theme}.png`), fullPage: true }); };
            await long('real-first-open');
            await page.getByText(/^Also on these sheets:/).first().click().catch(() => null);
            await page.waitForTimeout(800);
            await page.getByText(/^Also on these sheets:/).first().scrollIntoViewIfNeeded().catch(() => null);
            await grab('real-first-also');
          }
          // floor 1 and floors 4 to 6 are two questions, each opening on its own structural sheet
          for (const [name, re, sheet] of [['real-floor-1', /^The 1st floor: how thick is the slab over it\?$/, 'S-201.00'], ['real-floors-4-to-6', /^Floors 4 to 6: how thick is the slab over each\?$/, 'S-204.00']]) {
            const mine = REAL_DECK.before.questions.find((q) => re.test(q.question));
            if (!mine) continue;                                        // another variant of the captured data
            if ((mine.pictures[0] || {}).sheet !== sheet) errors.push(`${name}: opens on ${(mine.pictures[0] || {}).sheet}, not ${sheet}`);
            if (name === 'real-floors-4-to-6') {
              if (!(await until(/Floors 4 to 6: how thick is the slab over each\?/))) { errors.push('real: floors 4 to 6 never showed'); continue; }
              await page.waitForTimeout(1500);
              if (!(await page.evaluate(() => document.body.innerText || '')).includes('These floors are different')) errors.push('real floors 4 to 6: no way to take the floors apart');
              await grab(name);
              if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `${name}-full-${theme}.png`), fullPage: true });
            }
          }
          // the roof question (one figure): the same screen as a proposal
          if (!(await until(/The roof and bulkhead: 8" slab, read from S-206\.00\. Correct\?/))) errors.push('real: the roof question never showed');
          else {
            await page.waitForTimeout(1500);
            await firstVisible('real roof');
            const roof = await page.evaluate(() => document.body.innerText || '');
            for (const w of ['Then the full-height walls are 8\'-0" (floor to floor 8\'-8"). Nothing is counted until you confirm it.', 'Yes, 8" slab', 'No, that is not right', 'Not sure']) if (!roof.includes(w)) errors.push(`real roof: did not show ${w}`);
            if (/read the thickness on|from a picture/.test(roof)) errors.push('real roof: how the figure was read shows before the notes tap');
            const order = ['Yes, 8" slab', 'No, that is not right', 'Not sure', 'Walls this is about'].map((w) => roof.indexOf(w));
            if (order.some((x, i) => x < 0 || (i && x <= order[i - 1]))) errors.push(`real roof: wrong order ${order}`);
            await grab('real-roof');
            await page.getByText(/(other|general) slab notes? (on these sheets|for every floor)/).first().click().catch(() => null);
            await page.waitForTimeout(1500);
            if (!(await page.evaluate(() => document.body.innerText || '')).includes('from a picture of the sheet')) errors.push('real roof: the notes tap does not say it was read from the picture');
          }
          if (conflict) {
            if (!(await until(/The 7th floor: 10" slab, read from S-205.00. Correct\?/))) errors.push('real: the 7th floor confirm question never showed');
            await page.waitForTimeout(1500);
            await firstVisible('real 7th floor');
            await grab('real-confirm-7th-floor');
          } else {
          if (!(await until(/Floors 2 and 3: 8" slab, read from S-202.00 and S-203.00. Correct\?/))) errors.push('real: the floors 2 and 3 confirm question never showed');
          await page.waitForTimeout(1500);
          await firstVisible('real floors 2 and 3');
          const geo = await page.evaluate(() => {
            const b = (re) => { const e = [...document.querySelectorAll('[role="button"]')].find((x) => re.test(x.getAttribute('aria-label') || x.textContent || '')); return e && e.getBoundingClientRect(); };
            const img = [...document.querySelectorAll('img')].find((i) => (i.src || '').startsWith('data:image') && i.getBoundingClientRect().height > 40);
            const ir = img && img.getBoundingClientRect(); const y = b(/^Yes, 8" slab/); const n = b(/^No, that is not right/);
            return { vh: window.innerHeight, vw: window.innerWidth, pic: ir && { t: ir.top, b: ir.bottom, w: ir.width }, yes: y && { t: y.top, b: y.bottom, w: y.width, h: y.height }, no: n && { t: n.top, b: n.bottom, w: n.width, h: n.height },
                     body: document.body.innerText || '' };
          });
          if (!geo.yes || !geo.no) errors.push(`real: Yes/No buttons not found ${JSON.stringify(geo.yes)} ${JSON.stringify(geo.no)}`);
          else {
            if (Math.abs(geo.yes.w - geo.no.w) > 1 || Math.abs(geo.yes.h - geo.no.h) > 1) errors.push('real: Yes and No are not the same size');
            if (!(geo.no.t >= geo.yes.b - 1 && geo.no.t - geo.yes.b < 40)) errors.push('real: No is not directly below Yes');
            if (geo.pic && !(geo.yes.t >= geo.pic.b - 1 && geo.yes.t - geo.pic.b < 60)) errors.push('real: Yes is not directly under the picture');
          }
          for (const w of ['Then the full-height walls are 9\'-8" (floor to floor 10\'-4").', 'Nothing is counted until you confirm it.']) if (!geo.body.includes(w)) errors.push(`real: did not show ${w}`);
          for (const w of ['Walls this is about', 'What the app read', 'layer(s)']) if (geo.body.includes(w)) errors.push(`real: should not show ${w}`);
          await grab('real-confirm-floors-2-3');
          // the other slab notes on these sheets: one tap shows the notes and their pictures
          const notes = page.getByText(/other slab notes? on these sheets/).first();
          if (await notes.count()) {
            await grab('real-notes-line');
            await notes.click().catch(() => null);
            await page.waitForTimeout(1500);
            if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `real-notes-open-${theme}.png`), fullPage: true });
            await page.getByText(/^Also on these sheets:/).first().click().catch(() => null);
            await page.waitForTimeout(800);
            await page.getByText(/^Also on these sheets:/).first().scrollIntoViewIfNeeded().catch(() => null);
            await grab('real-notes-also');
          }
          await page.getByText(/^See it on sheet S.203\.00$/).first().click().catch(() => null);
          await page.waitForTimeout(1500);
          if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `real-confirm-floors-2-3-sheet-S-203-${theme}.png`), fullPage: true });
          await page.getByText('No, that is not right', { exact: true }).first().click().catch(() => null);
          await page.waitForTimeout(1500);
          // the very next screen is the ask for those floors (no clicking through): "then how thick is it?"
          const nowNo = await page.evaluate(() => document.body.innerText || '');
          if (!/Floors 2 and 3: how thick is the slab over each\?/.test(nowNo) || !nowNo.includes('said 8" was not right.') || /You said/.test(nowNo)) errors.push('real: after a No the next screen is not the ask for those floors');
          await grab('real-after-no-first-screen');
          await page.waitForTimeout(1500);
          await grab('real-after-no-ask');
          await slabAskChecks(page, errors, 'real ask', 'The app read 8" slab (S-202.00 and S-203.00)');
          if (!(await until(/The 7th floor: 10" slab, read from S-205.00. Correct\?/))) errors.push('real: the 7th floor confirm question never showed');
          await page.waitForTimeout(1500);
          await firstVisible('real 7th floor');
          await grab('real-confirm-7th-floor');
          }
        } else if (route === '/projects/p1/plan-questions?pt=layerpick') {
          // layered walls with no tag (lib/plan_layer_questions.py): the type is picked; what is sent is a Yes with that type
          const ASKED = '4" walls with no tag: 212 ft on 2 floor plans. What type are they?';
          await page.waitForFunction((q) => (document.body.innerText || '').includes(q)
            && [...document.querySelectorAll('img')].some((i) => (i.src || '').startsWith('data:image') && i.getBoundingClientRect().height > 40),
            ASKED, { timeout: 20000 }).catch(() => null);
          await page.waitForTimeout(700);
          const t = await page.evaluate(() => document.body.innerText || '');
          for (const w of [ASKED, 'All of them are type 2: one-hour partition, one layer of board each side', 'All of them are type 3: same with moisture resistant board',
            'On A-103 a wall at the same place is tagged 3.', 'None of these, or not all one type', 'Not sure', 'Skip this one']) {
            if (!t.includes(w)) errors.push(`layer pick question did not show: ${w}`);
          }
          if (PLAN_TOOLS_NEVER.test(t)) errors.push(`layer pick question shows jargon: ${(t.match(PLAN_TOOLS_NEVER) || [])[0]}`);
          const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
          if (wide > 1) errors.push(`layer pick question: the page scrolls sideways by ${wide}`);
          if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `layer-pick-${theme}.png`), fullPage: false });
          seen.layerPosts = [];
          await page.getByText('All of them are type 3: same with moisture resistant board', { exact: true }).first().click();
          await page.waitForTimeout(700);
          const p = (seen.layerPosts || [])[0];
          if (!(p && p.answer === 'yes' && p.choice === '3')) errors.push(`layer pick question: the pick was not sent: ${JSON.stringify(p)}`);
        } else if (route === '/projects/p1/plan-questions?pt=wallcard') {
          seen.wallPosts = [];
          const says = (w) => page.waitForFunction((x) => (document.body.innerText || '').includes(x), w, { timeout: 20000 }).then(() => true, () => { errors.push(`the corridor card did not say: ${w}`); return false; });
          const up = () => page.waitForFunction(() => [...document.querySelectorAll('img')].some((i) => (i.src || '').startsWith('data:image') && i.getBoundingClientRect().height > 40), null, { timeout: 20000 }).catch(() => errors.push('the corridor card has no picture'));
          const push = async (re) => { await page.waitForTimeout(700); await page.getByRole('button', { name: re }).first().click({ timeout: 8000 }).catch(() => errors.push(`the corridor card has no working button ${re}`)); };
          await says('on all 3 plans?'); await up();
          await says('of 1 of the 2 places marked then'); await says('Plan 1 of 3: A-22');      // the plan with an open place is first
          // A YES IS FOR THE PLANS THAT WERE LOOKED AT: it is not on the screen until each one was
          await says('Next plan (1 of 3 looked at)');
          if (await page.getByRole('button', { name: /^Yes, on all/ }).count()) errors.push('the corridor card offers Yes with one plan of three looked at');
          if (PLAN_TOOLS_NEVER.test(await page.evaluate(() => document.body.innerText || ''))) errors.push('the corridor card shows jargon');
          // the picture and every answer are on the first screen
          const m = await page.evaluate(() => ({ h: window.innerHeight, foot: [...document.querySelectorAll('[role="button"]')].filter((b) => /^(Next plan \(|No|Not sure)/.test((b.getAttribute('aria-label') || b.innerText || '').trim())).map((b) => Math.round(b.getBoundingClientRect().bottom)),
            img: Math.max(...[...document.querySelectorAll('img')].filter((i) => (i.src || '').startsWith('data:image')).map((i) => Math.round(i.getBoundingClientRect().bottom))) }));
          if (m.foot.length < 3 || m.foot.some((b) => b > m.h) || m.img > m.h) errors.push(`the corridor card does not fit one screen: ${JSON.stringify(m)}`);
          await push(/^No, one of them/); await says('Which plan isn');
          if ((seen.wallPosts || []).length) errors.push('the corridor card saved a No before its plan was marked');
          await push(/^Next plan/); await says('Plan 2 of 3: A-21'); await up(); await page.waitForTimeout(500);
          // a finger on one of its lines: what is wrong there is asked, and the line is drawn round before anything can be saved
          const line = PLAN_TOOLS.wall_card_pictures[1].walls.find((w) => w.lf === 59);
          const spot = await page.evaluate(([x0, y0, x1, y1]) => { const b = [...document.querySelectorAll('[aria-label^="The plan. Tap"]')].pop(); const r = b && b.getBoundingClientRect(); return r && [r.left + r.width * (x0 + x1) / 2, r.top + r.height * (y0 + y1) / 2]; }, line.at);
          if (spot) await page.mouse.click(spot[0], spot[1]);
          await says('1 place marked'); await says('What is wrong there?');
          const saves = async () => page.getByRole('button', { name: /^Save this place/ }).first().isEnabled().catch(() => false);
          if (await saves()) errors.push('the corridor card saves a place without what is wrong there');
          await push(/^This line isn't a wall/); await says('This line, 59.0 ft, P1A, comes out of the total.');
          const drawn = await page.evaluate(() => [...document.querySelectorAll('[data-testid="line-picked"]')].map((e) => { const r = e.getBoundingClientRect(); return [r.width, r.height]; }));
          if (drawn.length !== 1 || drawn[0][0] < 60) errors.push(`the line that comes out is not shown: ${JSON.stringify(drawn)}`);
          const fit = await page.evaluate(() => ({ h: window.innerHeight, foot: Math.max(...[...document.querySelectorAll('[role="button"]')].filter((b) => /^(A wall is missing|This line|Save this)/.test((b.getAttribute('aria-label') || '').trim())).map((b) => b.getBoundingClientRect().bottom)) }));
          if (fit.foot > fit.h) errors.push(`what is wrong at a mark does not fit one screen: ${JSON.stringify(fit)}`);
          await push(/^Save this place/); await says('Now the other plans');
          await says('Next plan (2 of 3 looked at)'); await push(/^Next plan \(/); await says('Plan 3 of 3');
          await push(/^Yes, on all 3/); await page.waitForTimeout(900);
          const [no, yes] = seen.wallPosts || [];
          const keys = PLAN_TOOLS.wall_card_questions.questions[0].plans.map((p) => p.key), shown = PLAN_TOOLS.wall_card_questions.questions[0].plans.map((p) => ({ plan: p.key, picture: p.picture }));
          if (!(no && no.answer === 'no' && no.marks && no.marks.length === 1 && no.marks[0].plan === keys[1] && no.marks[0].taps.length === 1 && no.marks[0].taps[0].says === 'not_wall' && no.marks[0].taps[0].wall === line.key)) errors.push(`the corridor card's No is not about the plan it was marked on: ${JSON.stringify(no)}`);
          if (!(yes && yes.answer === 'yes' && JSON.stringify(yes.plans) === JSON.stringify(shown))) errors.push(`the corridor card's Yes does not name its plans and their pictures: ${JSON.stringify(yes)}`);
        } else if (route === '/projects/p1/plan-questions?pt=walltype') {
          const ASKED = '4 in walls with no tag: 1,059 ft on 3 floor plans. What type are they?';
          await page.waitForFunction((q) => (document.body.innerText || '').includes(q)
            && [...document.querySelectorAll('img')].some((i) => (i.src || '').startsWith('data:image') && i.getBoundingClientRect().height > 40),
            ASKED, { timeout: 20000 }).catch(() => null);
          await page.waitForTimeout(700);
          const t = await page.evaluate(() => document.body.innerText || '');
          for (const w of [ASKED, 'All of them are P2: PROPOSED 4" UNRATED', 'All of them are P3: PROPOSED 4" UNRATED - MOLD RESIST.', 'Plan 1 of 3: A-102, 2nd floor', 'They are different types', 'Not sure']) {
            if (!t.includes(w)) errors.push(`wall type question did not show: ${w}`);
          }
          if (PLAN_TOOLS_NEVER.test(t)) errors.push(`wall type question shows jargon: ${(t.match(PLAN_TOOLS_NEVER) || [])[0]}`);
          const m = await page.evaluate(() => {
            const vw = window.innerWidth; const vh = window.innerHeight;
            const img = [...document.querySelectorAll('img')].find((i) => (i.src || '').startsWith('data:image') && i.getBoundingClientRect().height > 40);
            const r = img ? img.getBoundingClientRect() : null;
            const btns = [...document.querySelectorAll('[role="button"]')].filter((b) => /^(All of them are|They are different|Not sure)/.test((b.getAttribute('aria-label') || b.innerText || '').trim()))
              .map((b) => b.getBoundingClientRect());
            // the box the picture sits in (its button), and the picture's own shape: a box taller than the picture is a grey band
            const holder = img && img.closest('[role="button"]');
            const h = holder ? holder.getBoundingClientRect() : null;
            const nat = img && img.naturalWidth ? img.naturalWidth / img.naturalHeight : 0;
            return { vw, vh, scrollW: document.documentElement.scrollWidth, picW: r ? r.width : 0, picH: r ? r.height : 0,
                     top: h ? h.top : -1, bottom: h ? h.bottom : -1, boxRatio: h && h.height ? h.width / h.height : 0, nat,
                     answersTop: btns.length ? Math.min(...btns.map((b) => b.top)) : 0,
                     bigger: !!document.querySelector('[aria-label="Make the picture bigger"]'),
                     buttons: btns.length, onScreen: btns.filter((b) => b.top >= 0 && b.bottom <= vh && b.height >= 44).length };
          });
          if (m.scrollW > m.vw + 1) errors.push(`wall type question: the page scrolls sideways (${m.scrollW} > ${m.vw})`);
          if (m.vw < 768) {
            // the WHOLE plan is on screen above the answers, as big as that space allows, with no band around it
            if (!(m.top >= 0 && m.bottom <= m.answersTop)) errors.push(`wall type question: part of the picture is behind the answers (${JSON.stringify(m)})`);
            if (!(m.nat && Math.abs(m.boxRatio / m.nat - 1) < 0.03)) errors.push(`wall type question: a band beside or above the picture (${JSON.stringify(m)})`);
            if (!(m.picW >= 0.9 * m.vw || m.answersTop - m.bottom <= 48)) errors.push(`wall type question: the picture does not use the height left (${JSON.stringify(m)})`);
            if (!m.bigger) errors.push('wall type question: no Bigger button');
            if (!(m.buttons === 4 && m.onScreen === 4)) errors.push(`wall type question: the four answers are not all on the phone screen (${JSON.stringify(m)})`);
            if (!(m.picH >= 0.3 * m.vh)) errors.push(`wall type question: the picture is under three tenths of the phone screen (${JSON.stringify(m)})`);
          }
          if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `wall-type-${theme}.png`), fullPage: false });
          // the pictures of the other plans turn under the same question
          await page.getByText('Next plan', { exact: true }).first().click();
          await page.waitForTimeout(700);
          if (!(await page.evaluate(() => document.body.innerText || '')).includes('Plan 2 of 3: A-103')) errors.push('wall type question: Next plan did not turn the picture');
          seen.wallPosts = [];
          await page.getByText('All of them are P3: PROPOSED 4" UNRATED - MOLD RESIST.', { exact: true }).first().click();
          await page.waitForTimeout(700);
          const p = (seen.wallPosts || [])[0];
          if (!(p && p.answer === 'yes' && p.choice === 'P3')) errors.push(`wall type question: the pick was not sent: ${JSON.stringify(p)}`);
        } else if (route === '/projects/p1/plan-questions') {
          // wait for the PICTURE too: the question's words are on screen before its picture arrives, and "Make the picture bigger"
          // is drawn only once it has (waiting for the words alone failed now and then on a loaded machine)
          await page.waitForFunction(() => (document.body.innerText || '').includes('Is this a D36 door?')
            && (!!document.querySelector('[aria-label="Make the picture bigger"]') || (document.body.innerText || '').includes('Make the picture bigger')),
            null, { timeout: 20000 }).catch(() => null);
          const t = await page.evaluate(() => document.body.innerText || '');
          if (!(await hasZoom(page))) errors.push('spot question: no button to make the picture bigger');
          for (const w of ['10 questions left', 'Is this a D36 door?', '2nd floor (sheet A-102.00)', 'Yes, it is a D36 door', 'No, it is not', 'Not sure']) {
            if (!t.includes(w)) errors.push(`quick questions did not show: ${w}`);
          }
          if (PLAN_TOOLS_NEVER.test(t)) errors.push(`quick questions show jargon: ${(t.match(PLAN_TOOLS_NEVER) || [])[0]}`);
          if (process.env.SMOKE_SHOT_DIR) {
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `plan-questions-${theme}.png`), fullPage: true });
          }
          await notCountedList(page, errors, VIEW_W, theme);
          const ready = () => answersReady(page);
          // the slab questions (the wall heights) come after the tag questions: answer those "Not sure" to reach them
          for (let i = 0; i < 6; i += 1) {
            const now = await page.evaluate(() => document.body.innerText || '');
            if (now.includes('Floors 3 and 8: how thick is the slab over each?')) break;
            await ready();
            await page.getByText('Not sure', { exact: true }).first().click().catch(() => null);
            await page.waitForTimeout(500);
          }
          const dt = await page.evaluate(() => document.body.innerText || '');
          await bannedWords(page, errors, 'wall height question');
          for (const w of ['Floors 3 and 8: how thick is the slab over each?', 'These floors are different', 'Another thickness', 'Walls would be 9\'-8" tall.', 'See it on sheet A-501.00']) {
            if (!dt.includes(w)) errors.push(`deck question did not show: ${w}`);
          }
          if (process.env.SMOKE_SHOT_DIR) {
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `deck-slab-ask-${theme}.png`), fullPage: true });
          }
          await page.getByText('Go back one question', { exact: true }).first().click().catch(() => null);
          await page.waitForTimeout(500);
          const back = await page.evaluate(() => document.body.innerText || '');
          if (!back.includes('The 2nd floor: how thick is the slab over it?') || !back.includes('height picked by Roy, Admin, Dec 18, 2026')) errors.push('an answered floor did not show who picked its height');
          if (process.env.SMOKE_SHOT_DIR) {
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `deck-answered-${theme}.png`), fullPage: true });
          }
          // ROY'S RULING (2026-12-22): a slab thickness is always confirmed. The app's reading is a PROPOSAL question with the
          // pictures of the notes it read, a Yes button naming the height, and a No: "Not sure" through the floors to reach it.
          for (let i = 0; i < 6; i += 1) {
            const now = await page.evaluate(() => document.body.innerText || '');
            if (now.includes('Correct?')) break;
            await ready();
            await page.getByText('Not sure', { exact: true }).first().click().catch(() => null);
            await page.waitForTimeout(500);
          }
          const pt = await page.evaluate(() => document.body.innerText || '');
          await bannedWords(page, errors, 'proposal question');
          for (const w of ['Floors 5 and 6: 8" slab, read from S-202.00 and S-203.00. Correct?', "Yes, 8\" slab", 'No, that is not right', 'See it on sheet S-203.00',
            'See it on sheet A-501.00', "Then the full-height walls are 9'-8\" (floor to floor 10'-4\").", 'Nothing is counted until you confirm it']) {
            if (!pt.includes(w)) errors.push(`confirm question did not show: ${w}`);
          }
          if (PLAN_TOOLS_NEVER.test(pt)) errors.push(`confirm question shows jargon: ${(pt.match(PLAN_TOOLS_NEVER) || [])[0]}`);
          if (process.env.SMOKE_SHOT_DIR) {
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `deck-confirm-${theme}.png`), fullPage: true });
            await page.getByText(/^See it on sheet S.203\.00$/).first().click().catch(() => null);
            await page.waitForTimeout(700);
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `deck-confirm-picture-${theme}.png`), fullPage: true });
          }
          await ready();
          await page.getByText('Yes, 8" slab', { exact: true }).first().click().catch(() => null);
          await page.waitForTimeout(500);
          // the ask for the thickness (what is asked when the app could not be sure, or after a No)
          for (let i = 0; i < 4; i += 1) {
            const now = await page.evaluate(() => document.body.innerText || '');
            if (/: how thick is the slab over (?:it|each)\?/.test(now)) break;
            await page.waitForTimeout(500);
          }
          await page.waitForTimeout(1200);
          await slabAskChecks(page, errors, 'slab ask', 'its slab note could not be read; here it is');
          if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `deck-slab-ask-${theme}.png`), fullPage: false });
          await sheetsOnOneLine(page, errors, 'slab ask');
          seen.deckPosts = [];
          await pickThickness(page, errors, 'picker', { inches: 10, part: '1/4', use: true });
          const sent = (seen.deckPosts || []).map((p) => p.choice);
          if (!sent.includes('slab:10.25')) errors.push(`picker: the answer sent was ${JSON.stringify(sent)}, not slab:10.25`);
          // "Is this a column?" comes after the floor heights: "Not sure" through what is left to reach it
          for (let i = 0; i < 8; i += 1) {
            const now = await page.evaluate(() => document.body.innerText || '');
            if (now.includes('Is this a column?')) break;
            await page.getByText('Not sure', { exact: true }).first().click().catch(() => null);
            await page.waitForTimeout(500);
          }
          const ct = await page.evaluate(() => document.body.innerText || '');
          for (const w of ['Is this a column?', 'The same place on 2 floors: A-102, A-103', 'Yes, it is a column', 'No, it is not a column', 'Not sure']) {
            if (!ct.includes(w)) errors.push(`column question did not show: ${w}`);
          }
          if (!(await hasZoom(page))) errors.push('the column question has no way to make the picture bigger');
          const under = await page.evaluate(() => { const b = document.querySelector('[role="button"][aria-label^="Yes,"]'); return b ? Math.round(b.getBoundingClientRect().bottom - window.innerHeight) : null; });
          if (under === null || under > 0) errors.push(`column question: "Yes" is not on the first screen (${under})`);
          if (PLAN_TOOLS_NEVER.test(ct)) errors.push(`column question shows jargon: ${(ct.match(PLAN_TOOLS_NEVER) || [])[0]}`);
          if (process.env.SMOKE_SHOT_DIR) {
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `column-question-${theme}.png`), fullPage: true });
          }
          // the wall questions come last (biggest first): "Not sure" through what is left to reach them
          for (let i = 0; i < 6; i += 1) {
            const now = await page.evaluate(() => document.body.innerText || '');
            if (now.includes('Do the blue lines cover every wall')) break;
            await ready();
            await page.getByText('Not sure', { exact: true }).first().click().catch(() => null);
            await page.waitForTimeout(500);
          }
          // (the stub answers every height "yes", so the one height asked is answered by the "Not sure" click; what was left as Not sure in this visit is not counted: 3 walls)
          // the "Saved" line takes the count's place in the top bar for a moment after an answer: wait for the count
          await page.waitForFunction(() => /3 questions left/.test(document.body.innerText || ''), null, { timeout: 5000 }).catch(() => null);
          const wt = await page.evaluate(() => document.body.innerText || '');
          if (!(await hasZoom(page))) errors.push('wall question: no button to make the picture bigger');
          for (const w of ['Do the blue lines cover every wall inside apartment 3M?', '3 questions left', 'Yes, all walls are there', 'No, some are missing or wrong', 'Not sure']) {
            if (!wt.includes(w)) errors.push(`wall question did not show: ${w} (the screen says: ${(wt.match(/\d+ questions? left/) || ['no count'])[0]})`);
          }
          if (PLAN_TOOLS_NEVER.test(wt)) errors.push(`wall question shows jargon: ${(wt.match(PLAN_TOOLS_NEVER) || [])[0]}`);
          // THE FIRST SCREEN (no scrolling): the picture is on it, big, and the question's words start on it.
          await page.waitForTimeout(700);
          const first = await page.evaluate(() => {
            const vh = window.innerHeight; const vw = window.innerWidth;
            const img = [...document.querySelectorAll('img')].find((i) => (i.src || '').startsWith('data:image') && i.getBoundingClientRect().height > 40);
            const q = [...document.querySelectorAll('div,span')].find((e) => e.children.length === 0 && (e.textContent || '').startsWith('Do the blue lines cover every wall'));
            const r = img ? img.getBoundingClientRect() : null; const qr = q ? q.getBoundingClientRect() : null;
            const seen = r ? Math.max(0, Math.min(r.bottom, vh) - Math.max(r.top, 0)) : 0;
            const bottomOf = (starts) => { const t = [...document.querySelectorAll('div,span')].find((e) => e.children.length === 0 && (e.textContent || '').startsWith(starts));
              if (!t) return null; let n = t; for (let i = 0; i < 6 && n.parentElement; i++) { if (n.getBoundingClientRect().height >= 40) break; n = n.parentElement; } return n.getBoundingClientRect().bottom; };
            // the answer buttons are found as BUTTONS: a big "Yes," followed by plain words is two text pieces in one button
            const btnBottom = (re) => { const b = [...document.querySelectorAll('[role="button"]')].find((e) => re.test(e.getAttribute('aria-label') || '')); return b ? b.getBoundingClientRect().bottom : null; };
            const yb = btnBottom(/^Yes/) ?? bottomOf('Yes'); const nb = btnBottom(/^No, some/) ?? bottomOf('No, some');
            return { vh, vw, picSeen: seen, picW: r ? r.width : 0, picH: r ? r.height : 0, qTop: qr ? qr.top : null, yesBottom: yb, noBottom: nb, scrolled: window.scrollY };
          });
          // a wide short picture (the stub) is as big as it can be when it spans the screen's width
          if (!((first.picSeen >= 0.3 * first.vh || first.picW >= 0.8 * first.vw) && first.picSeen >= 0.85 * first.picH)) errors.push(`wall question: the picture is not on the first screen (${JSON.stringify(first)})`);
          if (!(first.qTop !== null && first.qTop < first.vh - 24)) errors.push(`wall question: the question does not start on the first screen (${JSON.stringify(first)})`);
          // on a phone BOTH Yes and No are on the first screen: a first screen that hides No pushes people to Yes
          if (first.vw < 768 && !(first.yesBottom !== null && first.yesBottom <= first.vh && first.noBottom !== null && first.noBottom <= first.vh)) errors.push(`wall question: the Yes and No buttons are not both on the first screen (${JSON.stringify(first)})`);
          // THE PHONE (under 768 wide): what a person who answers dozens in one sitting needs on every screen.
          if (first.vw < 768) {
            const ph = await page.evaluate(() => {
              const vw = window.innerWidth; const vh = window.innerHeight; const body = document.body.innerText || '';
              const img = [...document.querySelectorAll('img')].find((i) => (i.src || '').startsWith('data:image') && i.getBoundingClientRect().height > 40);
              const ir = img ? img.getBoundingClientRect() : null;
              const btn = (re) => { const b = [...document.querySelectorAll('[role="button"]')].find((e) => re.test(e.getAttribute('aria-label') || e.innerText || '')); return b ? b.getBoundingClientRect() : null; };
              const y = btn(/^Yes, all walls/); const n = btn(/^No, some are/);
              const taps = [...document.querySelectorAll('[role="button"]')].map((b) => b.getBoundingClientRect()).filter((r) => r.width > 0 && r.height > 0 && r.top < vh && r.bottom > 0);
              const small = [...document.querySelectorAll('div,span')].filter((e) => e.children.length === 0 && (e.textContent || '').trim() && e.getBoundingClientRect().height > 0 && parseFloat(getComputedStyle(e).fontSize) < 16).map((e) => `${e.textContent.trim().slice(0, 24)}@${getComputedStyle(e).fontSize}`);
              return { vw, vh, scrollW: document.documentElement.scrollWidth, picW: ir ? ir.width : 0, picInside: !!ir && ir.left >= -1 && ir.right <= vw + 1,
                       step: (body.match(/\d+ questions? left/) || [null])[0],
                       yes: y && { l: y.left, r: y.right, w: y.width, h: y.height, t: y.top, b: y.bottom }, no: n && { l: n.left, r: n.right, w: n.width, h: n.height, t: n.top, b: n.bottom },
                       tooSmallTaps: taps.filter((r) => r.height < 44 || r.width < 44).length, small };
            });
            // 90% of the width at 390x844 and wider; a 375x812 phone is shorter, so 85% there
            if (!(ph.picW >= (ph.vw >= 390 ? 0.9 : 0.85) * ph.vw && ph.picInside)) errors.push(`phone: the picture is under 90% (85% on a 375 phone) of the width (${JSON.stringify({ picW: ph.picW, vw: ph.vw })})`);
            if (ph.scrollW > ph.vw + 1) errors.push(`phone: the page scrolls sideways (${ph.scrollW} > ${ph.vw})`);
            if (!ph.step) errors.push('phone: no "N questions left" on the screen');
            if (!(ph.yes && ph.no && ph.yes.l >= 0 && ph.no.r <= ph.vw && ph.yes.t >= 0 && ph.no.t >= 0 && ph.yes.b <= ph.vh && ph.no.b <= ph.vh)) errors.push(`phone: Yes and No are not both fully on the screen (${JSON.stringify({ yes: ph.yes, no: ph.no, vh: ph.vh })})`);
            if (ph.yes && ph.no && !(Math.abs(ph.yes.w - ph.no.w) <= 1 && Math.abs(ph.yes.h - ph.no.h) <= 1 && Math.abs(ph.yes.t - ph.no.t) <= 1)) errors.push(`phone: Yes and No are not the same size, side by side (${JSON.stringify({ yes: ph.yes, no: ph.no })})`);
            if (ph.yes && ph.no && !(ph.yes.h >= 56 && ph.yes.w >= 120)) errors.push('phone: the Yes/No buttons are small');
            if (ph.tooSmallTaps) errors.push(`phone: ${ph.tooSmallTaps} tap target(s) on the first screen are under 44 points`);
            if (ph.small.length) errors.push(`phone: words under 16px: ${ph.small.slice(0, 4).join(' | ')}`);
            // the picture opens bigger, and Bigger makes it bigger
            await zoomOnOneLine(page, errors, 'wall question');
            await page.locator('[aria-label="Make the picture bigger"]').first().click();
            await page.waitForTimeout(500);
            const bigA = await page.evaluate(() => { const i = [...document.querySelectorAll('img')].filter((x) => (x.src || '').startsWith('data:image')).map((x) => x.getBoundingClientRect().width); return Math.max(0, ...i); });
            await page.getByText('Bigger', { exact: true }).last().click();      // the big view's own button, above the page's
            await page.waitForTimeout(400);
            const bigB = await page.evaluate(() => { const i = [...document.querySelectorAll('img')].filter((x) => (x.src || '').startsWith('data:image')).map((x) => x.getBoundingClientRect().width); return Math.max(0, ...i); });
            if (!(bigB > bigA && bigA >= ph.vw - 20)) errors.push(`phone: the big view did not open or Bigger did not enlarge (${bigA} -> ${bigB})`);
            if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `wall-zoomed-${theme}.png`), fullPage: false });
            await page.getByText('Close', { exact: true }).first().click();
            await page.waitForTimeout(400);
          }
          if (process.env.SMOKE_SHOT_DIR) {
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `wall-question-${theme}.png`), fullPage: false });
          }
          // "No" -> the follow-up: tap the place that is wrong (big markers) and say what is wrong there, or skip.
          seen.wallPosts = [];
          await ready();
          await page.getByText('No, some are missing or wrong', { exact: true }).first().click();
          await page.waitForFunction(() => (document.body.innerText || '').includes('Tap the place that is wrong'), null, { timeout: 8000 }).catch(() => null);
          const tt = await page.evaluate(() => document.body.innerText || '');
          if (process.env.SMOKE_SHOT_DIR) {
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `wall-tap-${theme}.png`), fullPage: false });
          }
          if (!/2 questions left/.test(tt)) errors.push(`the follow-up after No lost the count (it must say 2 questions left: the No is already saved): ${(tt.match(/\d+ questions? left/) || ['no count'])[0]}`);
          for (const w of ['Tap the place that is wrong', 'You can skip this', 'No places marked yet.', 'Skip']) {
            if (!tt.includes(w)) errors.push(`the follow-up after No did not show: ${w}`);
          }
          if (!(seen.wallPosts.length === 1 && seen.wallPosts[0].answer === 'no' && !('missing_taps' in seen.wallPosts[0]))) errors.push(`the No was not saved first, alone: ${JSON.stringify(seen.wallPosts)}`);
          await page.waitForTimeout(700);   // let the picture settle at its size before it is measured and tapped
          const box = await page.locator('[aria-label="The drawing. Tap the place that is wrong."]').first().boundingBox();
          if (!box) errors.push('the follow-up has no picture to tap');
          else {
            await page.mouse.click(box.x + box.width * 0.4, box.y + box.height * 0.5);
            await page.waitForTimeout(300);
            const m1 = await page.evaluate(() => document.body.innerText || '');
            if (!m1.includes('1 place marked')) errors.push('a tap on the picture did not mark a place');
            const mk = await page.locator('[aria-label^="Place 1."]').first().boundingBox();
            if (!mk || mk.width < 44 || mk.height < 44) errors.push(`the marker is not a big target: ${JSON.stringify(mk)}`);
            if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `wall-tap-${theme}.png`), fullPage: false });
            await page.getByRole('button', { name: 'A wall is missing here' }).first().click();
            await page.getByText('Save and go on', { exact: true }).first().click();
            await page.waitForTimeout(700);
            const sent = seen.wallPosts[1];
            if (!(sent && sent.answer === 'no' && Array.isArray(sent.missing_taps) && sent.missing_taps.length === 1
                  && sent.missing_taps[0].x > 0.3 && sent.missing_taps[0].x < 0.5 && sent.missing_taps[0].says === 'missing')) errors.push(`the tap was not sent as a fraction of the picture: ${JSON.stringify(sent)}`);
            // it moved on by itself to question 2, and says so
            const nx = await page.evaluate(() => document.body.innerText || '');
            if (!/2 questions left/.test(nx)) errors.push('after the places were sent the number did not stay at 2 questions left (the No was counted once, when it was given)');
            // a 409 (the walls changed since the picture) is SAID, inside the screen, and the question stays
            seen.wallFail = 409;
            await ready();
            await page.getByText('Yes, all walls are there', { exact: false }).first().click();
            // until it is said, not for a fixed time: on a busy machine the answer is sent later than half a second
            await page.waitForFunction(() => /walls of .* changed/.test(document.body.innerText || ''), null, { timeout: 15000 }).catch(() => null);
            await page.waitForTimeout(300);   // let the notice settle before it is measured
            seen.wallFail = 0;
            const er = await page.evaluate(() => {
              const e = [...document.querySelectorAll('div,span')].find((x) => x.children.length === 0 && /walls of .* changed/.test(x.textContent || ''));
              const r = e ? e.getBoundingClientRect() : null;
              return { text: e ? e.textContent : null, onScreen: !!r && r.top >= 0 && r.bottom <= window.innerHeight, body: document.body.innerText || '' };
            });
            if (!er.text) errors.push('a 409 on an answer was not said on the screen');
            else if (!er.onScreen) errors.push('a 409 on an answer is said below the first screen');
            if (!/\d+ questions? left/.test(er.body) || !er.body.includes('Do the blue lines cover every wall')) errors.push('after a 409 the question did not stay on screen with its count');
            // the notice never sits on the picture or on any button, and the top bar still says which question this is
            const ov = await page.evaluate(() => {
              const al = [...document.querySelectorAll('[role="alert"]')].find((x) => /walls of .* changed/.test(x.textContent || '')); if (!al) return { none: true };
              const a = al.getBoundingClientRect();
              const hit = (r) => r.width > 0 && r.height > 0 && a.left < r.right && a.right > r.left && a.top < r.bottom && a.bottom > r.top;
              // what is scrolled away under the foot of the screen is not in sight (the row "Not counted, and why" is below the question)
              const imgs = [...document.querySelectorAll('img')].filter((i) => i.getBoundingClientRect().width > 150 && hit(i.getBoundingClientRect())).length;   // the drawing itself (not a sliver of the app shell)
              const btns = [...document.querySelectorAll('[role="button"]')].filter((b) => !al.contains(b) && hit(window.seenPart(b))).length;
              const R = (r) => [Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom)];
              return { imgs, btns, alert: R(a), pics: [...document.querySelectorAll('img')].filter((i) => hit(i.getBoundingClientRect())).map((i) => R(i.getBoundingClientRect())) };
            });
            if (ov.none) errors.push('the 409 notice has no alert role');
            else if (ov.imgs || ov.btns) errors.push(`the 409 notice overlaps the picture or a button (${JSON.stringify(ov)})`);
          }
          // the floors with no slab question are never silent: on the finished screen, never under another question
          if ((await page.evaluate(() => document.body.innerText || '')).includes('can\'t be worked out for these floors')) errors.push('the floors with no slab question were shown under a question');
          seen.stored = true;   // from here the lists read back answered, as the server's do after "Not sure"
          for (let i = 0; i < 40; i += 1) {
            if ((await page.evaluate(() => document.body.innerText || '')).includes('can\'t be worked out for these floors')) break;
            await ready();
            await page.getByText('Not sure', { exact: true }).first().click().catch(() => null);
            await page.waitForTimeout(700);
          }
          const ns = await page.evaluate(() => document.body.innerText || '');
          await bannedWords(page, errors, 'floors with no slab question');
          for (const w of ['Wall square feet can\'t be worked out for these floors', 'The 3rd floor: the app could not read a slab thickness on S-203.00, the structural plan for this floor.',
            'The bulkhead: S', 'but the app could not tell which floor it is.', 'Enter the slab thickness', 'All done. Thank you.',
            'S-001.00: "ALL SLABS 10" THK. U.O.N."', 'S-002.00: "SLAB: SEE SCHEDULE"', 'S-203.00: "10" FLAT PLATE"', 'See sheet S-203.00']) {
            if (!ns.includes(w)) errors.push(`floors with no slab question did not show: ${w}`);
          }
          for (const w of ['Another thickness', 'questions left', 'Yes, all walls are there', 'No, some are missing', 'Go back one question']) {
            if (ns.includes(w)) errors.push(`the finished screen still shows: ${w}`);
          }
          if (process.env.SMOKE_SHOT_DIR) {
            await page.getByText('Wall square feet can\'t be worked out for these floors', { exact: true }).first().evaluate((e) => e.scrollIntoView({ block: 'start' })).catch(() => null);
            await page.waitForTimeout(400);
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `no-slab-floors-${theme}.png`), fullPage: false });
          }
          // a person who knows the slab enters it from its line
          seen.deckPosts = [];
          await pickThickness(page, errors, 'no-slab picker', { inches: 8, use: true });
          const entered = (seen.deckPosts || []).map((p) => p.choice);
          if (!entered.includes('slab:8')) errors.push(`floors with no slab question: the answer sent was ${JSON.stringify(entered)}, not slab:8`);
        }
        if (route === '/projects/p1/plan-questions?pt=stuck') {
          // Live, 2026-12-23: a picture and every answer to it gave 404, and there was no way past it.
          const s = seen.stuck;
          const body = () => page.evaluate(() => document.body.innerText || '');
          const until = (w) => page.waitForFunction((x) => (document.body.innerText || '').includes(x), w, { timeout: 8000 }).then(() => page.waitForTimeout(900)).catch(() => errors.push(`stuck: the screen never showed ${w}`));
          const grab = async (name) => { if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `${name}-${theme}.png`), fullPage: false }); };
          const tap = (w) => page.getByText(w, { exact: true }).first().click({ timeout: 4000 }).catch(() => errors.push(`stuck: could not tap ${w}`));
          // every button on the page: can it be pressed, and is it on the screen
          const buttons = () => page.evaluate(() => [...document.querySelectorAll('[role="button"]')].map((b) => {
            const r = b.getBoundingClientRect();
            return { t: (b.getAttribute('aria-label') || b.textContent || '').trim(), off: b.getAttribute('aria-disabled') === 'true', w: Math.round(r.width), h: Math.round(r.height), seen: r.top >= 0 && r.bottom <= window.innerHeight };
          }));
          const phone = (await page.evaluate(() => window.innerWidth)) < 768;
          const noPicture = async (what, blocked) => {
            await until('The picture did not load.');
            const b = await buttons();
            const held = b.filter((x) => blocked.test(x.t));
            if (!held.length || held.some((x) => !x.off)) errors.push(`stuck, ${what}: an answer can be given to a picture that is not there (${JSON.stringify(held)})`);
            for (const w of ['Try again', 'Skip this one']) {
              const x = b.find((y) => y.t === w);
              if (!x || x.off || x.h < 48) errors.push(`stuck, ${what}: no working ${w} (${JSON.stringify(x)})`);
              else if (phone && !x.seen) errors.push(`stuck, ${what}: ${w} is not on the first screen`);
            }
            if (/Tap "Not sure"/.test(await body())) errors.push(`stuck, ${what}: still says to tap Not sure`);
          };
          // an answer that was not taken: said beside the buttons, on the screen, over nothing, and the question stays
          const notTaken = async (what, words) => {
            await until(words);
            const g = await page.evaluate(() => {
              const al = document.querySelector('[role="alert"]'); if (!al) return null;
              const a = al.getBoundingClientRect();
              const over = (r) => r.width > 0 && r.height > 0 && a.left < r.right && a.right > r.left && a.top < r.bottom - 1 && a.bottom > r.top + 1;
              const btn = [...document.querySelectorAll('[role="button"]')].filter((b) => /^(Yes|No|Not sure|Skip this one)/.test(b.getAttribute('aria-label') || '')).map((b) => b.getBoundingClientRect());
              return { text: al.textContent, seen: a.top >= 0 && a.bottom <= window.innerHeight, over: [...document.querySelectorAll('[role="button"]')].some((b) => over(window.seenPart(b))),
                       gap: Math.round(Math.min(...btn.map((r) => r.top)) - a.bottom) };
            });
            if (!g || !g.seen || g.over || g.gap < 0 || g.gap > 60) errors.push(`stuck, ${what}: the refusal is not beside the buttons (${JSON.stringify(g)})`);
            else if (!g.text.includes('Tap "Skip this one"') && !g.text.includes('tap "Skip this one"')) errors.push(`stuck, ${what}: the refusal does not say how to go on`);
          };
          // 1. a tag: no picture; Try again brings it; the answer is refused; skip
          await noPicture('tag', /^(Yes|No),/);
          await bannedWords(page, errors, 'stuck: no picture');
          await grab('stuck-1-no-picture');
          s.noPicture = /deck-height|column-questions|wall-questions.*3M/;
          await tap('Try again');
          await page.waitForFunction(() => [...document.querySelectorAll('img')].some((i) => (i.src || '').startsWith('data:image') && i.getBoundingClientRect().height > 40), null, { timeout: 8000 }).catch(() => errors.push('stuck: Try again did not bring the picture'));
          await page.waitForTimeout(1000);
          await page.locator('[role="button"][aria-label^="Yes,"]').first().click({ timeout: 4000 }).catch(() => errors.push('stuck: Yes cannot be pressed under its picture'));
          await notTaken('refused', 'The app could not take it.');
          if (!(await body()).includes('Is this a D36 door?')) errors.push('stuck: the question did not stay after a refusal');
          await grab('stuck-2-refused');
          await tap('Skip this one');
          await until('Skipped. It stays open.');
          await grab('stuck-3-skipped');
          // 2. a slab question: no thickness without its picture
          await noPicture('slab', /^(Yes, )?\d+(\.\d+)?" slab$|^Another thickness$/);
          await grab('stuck-4-slab-no-picture');
          const sentBefore = s.sent;
          await tap('Skip this one');
          // a column question: no Yes or No without its picture
          await until('Is this a column?');
          await noPicture('column', /^(Yes|No),/);
          await grab('stuck-4-column-no-picture');
          await tap('Skip this one');
          // 3. a wall question with no picture: Not sure is allowed, and is refused too
          await until('Do the blue lines cover every wall');
          await noPicture('wall', /^(Yes|No),/);
          await grab('stuck-5-wall-no-picture');
          if (s.sent !== sentBefore) errors.push('stuck: a skip sent something to the server');
          await tap('Not sure');
          await notTaken('Not sure refused', 'The app could not take it.');
          await grab('stuck-6-wall-refused');
          await tap('Skip this one');
          // 4. the line is lost
          await until('2 questions left');
          s.lost = true;
          await tap('Not sure');
          await notTaken('line lost', 'The internet may be off.');
          await grab('stuck-7-line-lost');
          await tap('Skip this one');
          // 5. the answer never comes back: skipping does not wait for it
          await until('1 question left');
          s.lost = false; s.hang = true;
          await tap('Not sure');
          await page.waitForTimeout(400);
          await tap('Skip this one');
          // the end: every one is still open, and that is what it says
          await until('You skipped 6 questions.');
          await until('one of your answers was saved. The others are still open.');   // the one still on its way is not called open
          const end = await body();
          for (const w of [ 'Answer them now', 'Back to Takeoff & Model']) if (!end.includes(w)) errors.push(`stuck: the end screen did not show ${w}`);
          if (/All done|Thank you/.test(end)) errors.push('stuck: says All done over skipped questions');
          await bannedWords(page, errors, 'stuck: end');
          await grab('stuck-8-end');
          s.hang = false; s.refuse = false; s.noPicture = /nothing/;
          await tap('Answer them now');
          await until('Is this a D36 door?');
        }
        if (seen.visit) {
          const v = seen.visit;
          const body = () => page.evaluate(() => document.body.innerText || '');
          const until = (w) => page.waitForFunction((x) => (document.body.innerText || '').includes(x), w, { timeout: 12000 }).then(() => page.waitForTimeout(900)).catch(() => errors.push(`visit: the screen never showed ${w}`));
          const press = (re) => page.evaluate((r) => { const b = [...document.querySelectorAll('[role="button"]')].find((e) => new RegExp(r).test((e.getAttribute('aria-label') || e.textContent || '').trim())); const x = b && b.getBoundingClientRect(); return x && { x: x.left + x.width / 2, y: x.top + x.height / 2 }; }, re)
            .then((at) => (at ? page.mouse.click(at.x, at.y).then(() => at) : errors.push(`visit: no button ${re}`)));
          const grab = async (name) => { if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `${name}-${theme}.png`), fullPage: false }); };
          const pictureUp = () => page.waitForFunction(() => { const b = [...document.querySelectorAll('[role="button"]')].find((e) => /^Yes,/.test(e.getAttribute('aria-label') || '')); return b && b.getAttribute('aria-disabled') !== 'true'; }, null, { timeout: 8000 }).then(() => page.waitForTimeout(900)).catch(() => errors.push('visit: Yes never came on'));
          if (v.more) {
            const says = async (what, never) => { const t = await body(); if (never.test(t)) errors.push(`ends, ${what}: says ${t.match(never)[0]}`); };
            const yes = async (n) => { await until(`Are the walls of W${n} covered?`); await pictureUp(); await press('^Yes,'); };
            // 1. "Skip this one" while the list is read again: never "All done" before it came, and the new question opens by itself
            await yes(1); await yes(2); v.slowList = 4000; await yes(3);
            await page.waitForTimeout(900); await press('^Skip this one$');
            await until('Looking for more questions'); await says('while looking', /All done|Go to the questions/);
            await grab('ends-1-looking');
            await until('Are the walls of W4 covered?');
            v.slowList = 0;
            // 2. a Yes corrected to No that never arrives: the end names it, with a button to it
            await yes(4); await until('All done. Thank you.');
            await press('^Go back to the questions$'); await until('Are the walls of W4 covered?'); await pictureUp();
            v.drop = true;
            await press('^No,'); await until('Your answer may not be saved.');
            v.drop = false;
            await press('^Skip this one$'); await until('Your change to 1 question was not saved.');
            await says('a change was lost', /All done|Your answers are saved/);
            await bannedWords(page, errors, 'ends: a change was lost');
            await grab('ends-2-change-lost');
            // 3. the way back works; the places tapped are refused: said there, not over the next question
            await press('^Change it now$'); await until('Are the walls of W4 covered?'); await pictureUp();
            await press('^No,'); await until('Tap the place that is wrong');
            const pic = await page.locator('[aria-label^="The drawing. Tap"]').first().boundingBox();
            if (pic) await page.mouse.click(pic.x + pic.width / 2, pic.y + pic.height / 2);
            v.noPlaces = true;
            await until('1 place marked.'); await press('^A wall is missing here'); await press('^Save and go on'); await until('The places were not saved. Your No is saved.');
            if (!(await body()).includes('1 place marked')) errors.push('ends: the places were refused, and another screen came up under it');
            await grab('ends-3-places');
            await press('^Skip$'); await until('All done. Thank you.');
            await says('all saved', /not saved|skipped/);
            // 4. the list is refused (too many calls) after the last answer: not done, and "Try again" brings it
            v.lose = 429;
            await press('^Go back to the questions$'); await until('Are the walls of W4 covered?');
            await press('^Not sure$'); await until('The app could not look for more questions.');
            await says('no list', /All done|Nothing to ask/);
            await grab('ends-4-no-list');
            v.lose = 0;
            await press('^Try again$'); await until('All done. Thank you.');
            if (v.sent.join() !== 'w1=yes,w2=yes,w3=yes,w4=yes,w4=no,w4=not_sure') errors.push(`ends: sent ${v.sent.join()}`);
            await grab('ends-5-done');
          } else {
          // 1. a double tap on Yes answers ONE question: nobody confirms a drawing he has not seen
          await until('Are the walls of W1 covered?'); await pictureUp();
          const at = await press('^Yes,');
          await page.waitForTimeout(350);
          if (at) await page.mouse.click(at.x, at.y);
          await until('Are the walls of W2 covered?'); await pictureUp();
          if (v.sent.join() !== 'w1=yes') errors.push(`visit: two taps on Yes sent ${v.sent.join()}`);
          // 2. a slow Yes, skipped, then corrected to No: No is what stays, on the server and on the screen
          v.slow = 3000;
          await press('^Yes,'); await page.waitForTimeout(200);
          await press('^Skip this one$'); await until('Are the walls of W3 covered?');
          await press('^Go back one question$'); await until('Are the walls of W2 covered?'); await pictureUp();
          await press('^No,'); await until('Tap the place that is wrong');
          await press('^Skip$'); await until('Are the walls of W3 covered?'); await pictureUp();
          if (v.saved.w2 !== 'no') errors.push(`visit: the corrected No is ${v.saved.w2} on the server (${v.sent.join()})`);
          await press('^Go back one question$'); await until('No: only the walls the drawings prove are counted.');
          // 3. the last one skipped: the end names it
          await press('^Skip this one$'); await until('Are the walls of W3 covered?');
          await press('^Skip this one$'); await until('You skipped 1 question.');
          // 4. then "Not sure" on it, and the wall list does not come any more: the end says so, not question 1 again, "All done" or "Nothing to ask"
          await press('^Answer it now$'); await until('Are the walls of W3 covered?');
          v.lose = 500;
          await press('^Not sure$'); await until('The app could not look for more questions.');
          const end = await body();
          if (!/1 left as Not sure/.test(end) || /Question \d|All done|Nothing to ask/.test(end)) errors.push('visit: the end does not say what was left as Not sure');
          await bannedWords(page, errors, 'visit: end');
          await grab('visit-end');
          if (v.sent.join() !== 'w1=yes,w2=yes,w2=no,w3=not_sure') errors.push(`visit: sent ${v.sent.join()}`);
          }
        }
        if (seen.floors) {
          const f = seen.floors; const leave = theme === 'light';     // light: "Leave it as it is"; dark: "Skip this one"
          const body = () => page.evaluate(() => document.body.innerText || '');
          const until = (w) => page.waitForFunction((x) => (document.body.innerText || '').includes(x), w, { timeout: 12000 }).then(() => page.waitForTimeout(900)).catch(() => errors.push(`floors: the screen never showed ${w}`));
          const tap = (w) => page.getByRole('button', { name: w, exact: true }).first().click({ timeout: 6000 }).catch(() => errors.push(`floors: could not tap ${w}`));
          const grab = async (name) => { if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `${name}-${theme}.png`), fullPage: false }); };
          await until('Floors 3 and 8: how thick is the slab over each?');
          await tap('8" slab');
          // refused: what is saved for these floors is shown, though that question has another name now, with the way on that keeps it
          await until('The 3rd floor: how thick is the slab over it?');
          const no = await body();
          for (const w of ['Someone else just answered this, so your answer was not saved.', 'Saved: 8.5" slab (Bo, Dec 22, 2026).', 'Leave it as it is']) if (!no.includes(w)) errors.push(`floors: after a refusal the screen did not show ${w}`);
          if (/All done|no longer open/.test(no)) errors.push('floors: a refused tap is told as done, or as a question that is gone');
          if ((no.match(/Someone else just answered this/g) || []).length !== 1) errors.push('floors: the refusal is said more than once');
          const at = await page.evaluate(() => [...document.querySelectorAll('[role="button"]')].filter((e) => /^(8" slab|8\.5" slab|Leave it as it is)$/.test((e.getAttribute('aria-label') || e.textContent || '').trim()))
            .map((e) => ({ w: (e.getAttribute('aria-label') || e.textContent).trim(), y: e.getBoundingClientRect().top, on: e.getAttribute('aria-selected') === 'true' || /"selected":true/.test(JSON.stringify(e.dataset)) || !!e.querySelector('svg') })));
          if (!(at.length === 3 && at[0].w === 'Leave it as it is')) errors.push(`floors: "Leave it as it is" is not above the answers (${JSON.stringify(at)})`);
          if (!at.some((b) => b.w === '8.5" slab' && b.on) || at.some((b) => b.w === '8" slab' && b.on)) errors.push(`floors: the tick is not on the saved answer (${JSON.stringify(at)})`);
          await bannedWords(page, errors, 'floors: refused');
          await grab('floors-1-refused');
          await tap(leave ? 'Leave it as it is' : 'Skip this one');
          await until('The 5th floor: how thick is the slab over it?');
          if (/Someone else just answered/.test(await body())) errors.push('floors: the refusal is still said over the next question');
          // left "Not sure": it comes back under another name, and is not asked a second time
          await tap('Not sure');
          await until(leave ? 'All done. Thank you.' : 'Your change to 1 question was not saved.');
          const end = await body();
          // (the list of answers under it repeats what was asked: only what stands above that list is asked now)
          if (!/1 left as Not sure/.test(end) || /how thick is the slab/.test(end.split('See or change your answers')[0])) errors.push(`floors: the end is not the end (${end.slice(0, 200)})`);
          if (!leave && /All done/.test(end)) errors.push('floors: says All done over a change that was lost');
          await grab('floors-2-end');
          if (!leave) { await tap('Change it now'); await until('The 3rd floor: how thick is the slab over it?'); }
          if (f.sent.join() !== 's38=o1,s5=not_sure') errors.push(`floors: sent ${f.sent.join()}`);
        }
        // ONE NUMBER, WALKED TO THE DONE SCREEN. The fixture asks 2 tag questions, 1 floor question, 3 slab questions (the 2nd floor's
        // is already answered and is not shown again) and 3 wall questions and 1 column question in ONE flow: 10. Every answer takes exactly one off, "Not
        // sure" too (it is not shown again in this visit); it never goes up. The stub stops listing what was answered yes or no; the last
        // answer reaches the done screen, which says that one was left as Not sure.
        if (route === '/projects/p1/plan-questions') {
          seen.stored = false;   // the slab checks above read the lists back answered; the walk starts open again
          seen.flow = { spot: new Set(), deck: new Set(), wall: new Set() };
          const ready = () => answersReady(page);
          await page.goto(`http://localhost:${PORT}${route}`, { waitUntil: 'networkidle', timeout: 45000 });
          await page.waitForFunction(() => /\d+ questions? left/.test(document.body.innerText || ''), null, { timeout: 20000 }).catch(() => null);
          const readN = async () => {
            const t = await page.evaluate(() => document.body.innerText || '');
            const m = t.match(/(\d+) questions? left/);
            if (m) return { n: Number(m[1]), body: t };
            return { n: /All done/.test(t) ? 0 : -1, body: t };
          };
          const walk = [];
          let cur = await readN();
          walk.push(cur.n);
          if (cur.n !== 10) errors.push(`the first screen says ${cur.n} questions left; the fixture asks 10 (2 tags, 1 floor, 3 slabs, 1 column, 3 walls)`);
          if (/Question \d+ of \d+|\d+ of \d+ answered/.test(cur.body)) errors.push('a second number ("Question N of M") is on the first screen');
          // "Not sure" on the first question: each question is shown once in a visit, so it is not counted again; the end screen says it
          await ready();
          await page.getByText('Not sure', { exact: true }).first().click().catch(() => null);
          await page.waitForTimeout(800);
          let after = await readN();
          walk.push(after.n);
          if (after.n !== cur.n - 1) errors.push(`"Not sure" moved the number from ${cur.n} to ${after.n}; the question is not shown again in this visit, so it takes one off`);
          cur = after;
          for (let step = 0; step < 14 && cur.n > 0; step += 1) {
            if (/Question \d+ of \d+|\d+ of \d+ answered/.test(cur.body)) errors.push(`a second number is on the screen at ${cur.n} left: ${(cur.body.match(/Question \d+ of \d+|\d+ of \d+ answered/) || [''])[0]}`);
            await ready();
            const yes = page.getByText(/^(Yes|Same as the)/).first();
            await page.waitForTimeout(800);
            if (await yes.count()) await yes.click().catch(() => null);
            else if (/how thick is the slab over (?:it|each)\?/.test(cur.body)) await page.getByText('8" slab', { exact: true }).first().click().catch(() => null);
            else await page.getByText('9\'-8"', { exact: true }).first().click().catch(() => null);
            await page.waitForTimeout(1000);
            after = await readN();
            walk.push(after.n);
            if (after.n !== cur.n - 1) { errors.push(`an answer moved the number from ${cur.n} to ${after.n} (walk ${walk.join(' > ')}; answered: ${JSON.stringify([...seen.flow.spot])} ${JSON.stringify([...seen.flow.deck])} ${JSON.stringify([...seen.flow.wall])}; screen: ${after.body.slice(0, 160).replace(/\n/g, ' ')})`); break; }
            cur = after;
          }
          if (cur.n !== 0 || !/All done/.test(cur.body)) errors.push(`the walk did not end on the done screen (walk ${walk.join(' > ')})`);
          if (!/1 left as Not sure/.test(cur.body)) errors.push('the done screen does not say that one question was left as Not sure');
          if (process.env.SMOKE_SHOT_DIR) fs.writeFileSync(path.join(process.env.SMOKE_SHOT_DIR, `count-walk-${theme}.txt`), walk.join(' > '));
          seen.flow = null;
          // NOT SURE ON A GROUP, READ BACK: the group comes back as not sure and the screen goes on to a DIFFERENT question;
          // pressing it again must not keep the person on the same group.
          seen.grp = { answered: null };
          await page.goto(`http://localhost:${PORT}${route}`, { waitUntil: 'networkidle', timeout: 45000 });
          await page.waitForFunction(() => (document.body.innerText || '').includes('Are all 2 of these D36 doors?'), null, { timeout: 20000 }).catch(() => null);
          const g0 = await page.evaluate(() => document.body.innerText || '');
          if (!g0.includes('Are all 2 of these D36 doors?')) errors.push('the group question did not show first');
          await ready();
          await page.getByText('Not sure', { exact: true }).first().click().catch(() => null);
          await page.waitForFunction(() => (document.body.innerText || '').includes('Is this a G2 door?'), null, { timeout: 8000 }).catch(() => null);
          const g1 = await page.evaluate(() => document.body.innerText || '');
          if (!g1.includes('Is this a G2 door?') || g1.includes('Are all 2 of these D36 doors?')) errors.push('after "Not sure" on the group the next question was not a different one');
          seen.grp = null;
          // MANY PLACES SET ASIDE: every picture is there by scrolling, several across, the answers stay on the screen.
          seen.aside = { answered: '' };
          await page.goto(`http://localhost:${PORT}${route}`, { waitUntil: 'networkidle', timeout: 45000 });
          await page.waitForFunction(() => (document.body.innerText || '').includes('These 41 look like'), null, { timeout: 20000 }).catch(() => null);
          await page.waitForTimeout(2500);
          const layout = () => page.evaluate(() => {
            const imgs = [...document.querySelectorAll('img')].filter((i) => (i.src || '').startsWith('data:image')).map((i) => i.getBoundingClientRect()).filter((r) => r.width > 40);
            const top = imgs.length ? Math.min(...imgs.map((r) => Math.round(r.top))) : 0;
            const btn = (re) => { const b = [...document.querySelectorAll('[role="button"]')].find((e) => re.test(e.getAttribute('aria-label') || e.innerText || '')); const r = b && b.getBoundingClientRect(); return r ? { t: r.top, b: r.bottom, h: r.height } : null; };
            return { vh: window.innerHeight, scrollW: document.documentElement.scrollWidth, vw: window.innerWidth, pictures: imgs.length,
                     across: imgs.filter((r) => Math.abs(Math.round(r.top) - top) <= 2).length, yes: btn(/^Yes, none of them/), no: btn(/^No, let me look/),
                     last: (document.body.innerText || '').includes('W1 41') };
          });
          const a = await layout();
          if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `set-aside-top-${theme}.png`), fullPage: false });
          if (!a.last) errors.push('set aside: not all 41 places are on the page');
          if (a.vw < 768 && a.across !== 3) errors.push(`set aside: ${a.across} pictures across on a phone, 3 expected (${a.pictures} pictures)`);
          if (a.vw < 768 && !(a.yes && a.no && a.yes.t >= 0 && a.yes.b <= a.vh && a.no.b <= a.vh)) errors.push(`set aside: Yes and No are not on the screen (${JSON.stringify({ yes: a.yes, no: a.no, vh: a.vh })})`);
          if (a.scrollW > a.vw + 1) errors.push('set aside: the page scrolls sideways');
          await page.getByText('W1 41', { exact: true }).first().scrollIntoViewIfNeeded().catch(() => null);
          await page.waitForTimeout(600);
          const b = await layout();
          if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `set-aside-end-${theme}.png`), fullPage: false });
          if (a.vw < 768 && !(a.yes && b.yes && Math.abs(a.yes.t - b.yes.t) <= 1)) errors.push('set aside: the answers move when the pictures scroll');
          const big = () => page.evaluate(() => [...document.querySelectorAll('img')].filter((i) => (i.src || '').startsWith('data:image')).map((i) => i.getBoundingClientRect()).filter((r) => r.width > 0.7 * window.innerWidth).length);
          const tile = page.getByLabel(/Tap to make it bigger/).last();
          await tile.click().catch(() => null);
          await page.waitForTimeout(1500);
          const opened = await big();
          if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `set-aside-big-${theme}.png`), fullPage: false });
          if (!opened) errors.push('set aside: tapping a picture did not make it big');
          await page.getByText('Close', { exact: true }).last().click().catch(() => null);
          await page.waitForTimeout(800);
          if (await big()) errors.push('set aside: the big picture did not close');
          await ready();
          await page.getByText('Yes, none of them is a tag', { exact: true }).first().click().catch(() => null);
          await page.waitForTimeout(1200);
          if (!(seen.aside.answered === 'not_a_tag' && seen.aside.shown === 'stub-aside' && seen.aside.members === 41)) errors.push(`set aside: Yes did not save "not a tag" on all 41 places (${JSON.stringify(seen.aside)})`);
          seen.aside = null;
          // WHICH MARK IS IT? Every mark of a long list has a button a finger can hit, nothing is off the side, and there is a way back.
          seen.marks = 'one';
          await page.goto(`http://localhost:${PORT}${route}`, { waitUntil: 'networkidle', timeout: 45000 });
          await page.getByText(/It is a tag/).first().waitFor({ timeout: 20000 }).catch(() => null);
          await ready();
          await page.getByLabel('It is a tag', { exact: true }).first().click().catch(() => null);
          await page.waitForTimeout(700);
          const grid = await page.evaluate(() => ({ vw: window.innerWidth, vh: window.innerHeight, scrollW: document.documentElement.scrollWidth,
            btns: [...document.querySelectorAll('[role="button"]')].filter((e) => /^It is [DW]\d+$/.test(e.getAttribute('aria-label') || '')).map((e) => { const r = e.getBoundingClientRect(); return { w: Math.round(r.width), h: Math.round(r.height), l: r.left, r: r.right }; }) }));
          if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `which-mark-${theme}.png`), fullPage: false });
          if (grid.btns.length !== 36) errors.push(`which mark: ${grid.btns.length} buttons, 36 expected`);
          const thin = grid.btns.filter((r) => r.w < 60 || r.h < 44 || r.l < 0 || r.r > grid.vw);
          if (thin.length) errors.push(`which mark: ${thin.length} buttons are too small for a finger or off the screen (${JSON.stringify(thin[0])})`);
          if (grid.scrollW > grid.vw + 1) errors.push('which mark: the page scrolls sideways');
          await page.getByText('Go back: it is not one of these', { exact: true }).first().click().catch(() => null);
          await page.waitForTimeout(400);
          if (!(await page.evaluate(() => (document.body.innerText || '').includes('Not a tag')))) errors.push('which mark: no way back to "Not a tag"');
          // A TAG WITH NO CIRCLE: the whole floor, zoomed in to tap
          seen.marks = 'floor';
          await page.goto(`http://localhost:${PORT}${route}`, { waitUntil: 'networkidle', timeout: 45000 });
          await page.getByText(/one has no circle/).first().waitFor({ timeout: 20000 }).catch(() => null);
          await ready();
          await page.getByLabel(/^No, one has no circle/).first().click().catch(() => null);
          await page.waitForTimeout(1500);
          if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `floor-tap-${theme}.png`), fullPage: false });
          const pic = page.getByLabel('The floor. Tap each tag with no circle.').first();
          const wide = await pic.boundingBox().catch(() => null);
          if (!wide || wide.width < 2 * grid.vw) errors.push('floor tap: the floor is not shown big enough to read its tags');
          if (wide && Math.abs(wide.x + wide.width / 2 - grid.vw / 2) > 0.25 * grid.vw && grid.vw < 768) errors.push('floor tap: the picture does not open on the middle of the floor');
          await page.mouse.click(Math.round(grid.vw < 768 ? grid.vw / 2 : wide ? wide.x + wide.width / 2 : 0), Math.round(wide ? wide.y + wide.height / 2 : 0));
          await page.waitForTimeout(500);
          if (!(await page.evaluate(() => /1 place marked/.test(document.body.innerText || '')))) errors.push('floor tap: a tap on the picture marked no place');
          if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `floor-tapped-${theme}.png`), fullPage: false });
          seen.marks = null;
          // WHICH SIZE WILL YOU ORDER: both places in one picture, both sizes as buttons, the suggested one named; on a phone the
          // picture and every answer are on the first screen, and the tapped button is what is sent.
          // (local look only: SMOKE_SIZE_JSON=<a question outside the repo> with SMOKE_SPOT_IMAGE=<its picture>)
          seen.size = { posts: [], q: process.env.SMOKE_SIZE_JSON ? { ...PLAN_TOOLS.size_question, ...JSON.parse(fs.readFileSync(process.env.SMOKE_SIZE_JSON, 'utf8')) } : PLAN_TOOLS.size_question };
          await page.goto(`http://localhost:${PORT}${route}`, { waitUntil: 'networkidle', timeout: 45000 });
          await page.waitForFunction(() => (document.body.innerText || '').includes('Which size will you order?')
            && (!!document.querySelector('[aria-label="Make the picture bigger"]') || (document.body.innerText || '').includes('Make the picture bigger')), null, { timeout: 20000 }).catch(() => null);
          await page.waitForTimeout(600);
          const sizeTexts = seen.size.q.choices.map((c) => c.text);
          const sz = await page.evaluate((want) => {
            const box = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom, h: r.height }; };
            const btns = [...document.querySelectorAll('[role="button"]')];
            const img = [...document.querySelectorAll('img')].filter((i) => (i.src || '').startsWith('data:image')).map(box).filter((r) => r.r - r.l > 40)[0] || null;
            return { t: document.body.innerText || '', vw: window.innerWidth, vh: window.innerHeight, scrollW: document.documentElement.scrollWidth, img,
                     found: want.map((w) => { const b = btns.find((e) => (e.innerText || '').includes(w)); return b ? { w, ...box(b), label: b.getAttribute('aria-label') } : { w, missing: true }; }) };
          }, sizeTexts);
          if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `size-question-${VIEW_W}-${theme}.png`), fullPage: false });
          if (!sz.t.includes(seen.size.q.question)) errors.push('size question: its words are not on the screen');
          if (!/Suggested: the schedule's size/.test(sz.t)) errors.push('size question: the suggested size is not named');
          for (const f of sz.found) {
            if (f.missing) { errors.push(`size question: no button "${f.w}"`); continue; }
            if (f.h < 48) errors.push(`size question: the button "${f.w}" is ${Math.round(f.h)} tall`);
            if (PHONE && (f.t < 0 || f.b > sz.vh || f.r > sz.vw)) errors.push(`size question: "${f.w}" is not on the first screen (${JSON.stringify(f)})`);
          }
          if (!sz.img) errors.push('size question: no picture');
          if (sz.scrollW > sz.vw + 1) errors.push('size question: the page scrolls sideways');
          if (PLAN_TOOLS_NEVER.test(sz.t)) errors.push(`size question: jargon: ${(sz.t.match(PLAN_TOOLS_NEVER) || [])[0]}`);
          if (seen.size.q.also_line) {
            await page.getByText(seen.size.q.also_line, { exact: true }).first().click().catch(() => errors.push('size question: no list of the other places'));
            await page.waitForTimeout(400);
            const more = await page.evaluate(() => document.body.innerText || '');
            const placeSaid = `${seen.size.q.also_notes[0].sheet}: ${seen.size.q.also_notes[0].quote}`;
            if (!more.includes(placeSaid)) errors.push('size question: the other places are not named');
            if (!more.includes('Hide the places')) errors.push('size question: the button of the open list does not say "Hide the places"');
            await page.waitForTimeout(500);
            const readable = await page.evaluate((said) => [...document.querySelectorAll('[dir="auto"]')].filter((e) => (e.innerText || '').trim() === said).some((e) => {
              const r = e.getBoundingClientRect(); const at = document.elementFromPoint(r.left + 5, r.top + r.height / 2);
              return r.height > 0 && r.top >= 0 && r.bottom <= window.innerHeight && !!at && (at === e || e.contains(at) || at.contains(e));
            }), placeSaid);
            if (!readable) errors.push('size question: the list of other places opened out of sight');
            if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `size-question-places-${VIEW_W}-${theme}.png`), fullPage: false });
          }
          // a size is shown with a hyphen that never breaks (sheetText)
          await page.getByText(new RegExp(`^${sizeTexts[0].replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/-/g, '[-\\u2011]')}$`)).last().click().catch(() => null);
          await page.waitForFunction((w) => (document.body.innerText || '').includes(`Saved: ${w}.`), sizeTexts[0], { timeout: 8000 }).catch(() => null);
          const done = await page.evaluate(() => document.body.innerText || '');
          if (!done.includes(`Saved: ${sizeTexts[0]}.`)) errors.push('size question: the saved size was not said');
          if (!done.includes('Is this a D36 door?')) errors.push('size question: the next question did not follow');
          const sent = seen.size.posts[0] || {};
          if (sent.verdict !== 'schedule' || sent.shown !== seen.size.q.shown) errors.push(`size question: the answer sent was ${JSON.stringify(sent)}`);
          if (PHONE) {
            await page.getByText('Go back one question', { exact: true }).first().click().catch(() => null);
            await page.waitForTimeout(800);
            const back = await page.evaluate(() => [...document.querySelectorAll('[role="button"]')].map((e) => e.getAttribute('aria-label') || '').filter((l) => /saved answer/.test(l)));
            if (!(back.length === 1 && back[0].startsWith(sizeTexts[0]))) errors.push(`size question: going back does not mark the saved size (${JSON.stringify(back)})`);
          }
          // THE ARCHITECT, AND A CHANGED MIND: the words to send come up at once, the question waits on the list, and the size that
          // is then given can be seen and changed from the closing screen.
          const says = async (what, words) => {
            await page.waitForFunction((x) => (document.body.innerText || '').replace(/\u2011/g, '-').includes(x), words, { timeout: 8000 }).catch(() => errors.push(`size question: ${what}: "${words}" is not on the screen`));
            if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `size-${what.replace(/\W+/g, '-')}-${VIEW_W}-${theme}.png`), fullPage: false });
          };
          // (a tap in the first 700 ms of a new screen is the second half of a double tap, and does nothing)
          const press = (name) => page.waitForTimeout(800).then(() => page.getByRole('button', { name }).last().click({ timeout: 8000 })).catch(() => errors.push(`size question: no button ${name}`));
          seen.size = { posts: [], q: PLAN_TOOLS.size_question, alone: true };
          await page.goto(`http://localhost:${PORT}${route}`, { waitUntil: 'networkidle', timeout: 45000 });
          await page.getByText('Which size will you order?').first().waitFor({ timeout: 20000 }).catch(() => null);
          await press(/^Ask the architect/);
          await says('asked the architect', 'Door type D-2: the door schedule on sheet A-900 says');
          await press(/^Go on/);
          await says('waiting', 'One size is waiting for the architect.');
          await press(/^Say what the architect said/);
          await says('architect answered', 'You asked the architect. What did the architect say?');
          if (/No questions left/.test(await page.evaluate(() => document.body.innerText || ''))) errors.push('size question: "No questions left" stands over a question');
          await press(/^36"/);
          await says('chosen', 'Door type D-2: 36", 4 doors');
          const end = await page.evaluate(() => document.body.innerText || '');
          if (/Nothing to ask|confirmed by a person from the drawing|Nothing is counted/.test(end)) errors.push('size question: the closing words are about counts');
          await press(/^Change my answer/);
          await says('change', 'Keep this answer');
          const marked = await page.evaluate(() => [...document.querySelectorAll('[role="button"]')].map((e) => e.getAttribute('aria-label') || '').filter((l) => /saved answer/.test(l)));
          if (!(marked.length === 1 && marked[0].startsWith('36"'))) errors.push(`size question: the saved size is not marked when it is changed (${JSON.stringify(marked)})`);
          await press(/^Keep this answer/);
          await says('kept', 'Sizes that were chosen');
          seen.size = null;
        }
        if (!PHONE && route === '/projects/p1/plan-tools?pt=stale') {
          await page.waitForTimeout(1200);
          const t = await laptopPages(page, errors, ['Problems to check', 'Drawing files']);
          if (!t.includes('Not ready yet: The problem check could not be run on the last reading, although the drawings were read.')) errors.push('stale clash: the plain reason was not shown on the Problems card');
          if (PLAN_TOOLS_NEVER.test(t)) errors.push(`stale clash: jargon on the screen: ${(t.match(PLAN_TOOLS_NEVER) || [])[0]}`);
          if (t.includes('Old A')) errors.push('stale clash: an old item was shown although the status is not_ready');
          // (that they can NOT be worked out for a floor is said, with the way to see why)
          if (/floor height|square feet/i.test(t.replace(/Wall square feet can't be worked out for \d+ floors?/, ''))) errors.push('the screen must not offer a floor height or square feet');
        }
        if (!PHONE && route === '/projects/p1/plan-tools?pt=baily') {
          await page.waitForFunction((w) => (document.body.innerText || '').includes(w), PLAN_TOOLS_BAILY[1], { timeout: 20000 }).catch(() => null);
          await page.waitForTimeout(800);
          const t = await laptopPages(page, errors, ['3D building', 'Problems to check', 'Drawing files', 'Quantities']);
          const lacking = PLAN_TOOLS_BAILY.filter((w) => !t.includes(w));
          if (lacking.length) errors.push(`Takeoff & Model (baily) did not show: ${lacking.join(' | ')}`);
          if (PLAN_TOOLS_BAILY_NEVER.test(t)) errors.push(`Takeoff & Model (baily) says something untrue: ${(t.match(PLAN_TOOLS_BAILY_NEVER) || [])[0]}`);
          if (PLAN_TOOLS_NEVER.test(t)) errors.push(`Takeoff & Model (baily) shows jargon: ${(t.match(PLAN_TOOLS_NEVER) || [])[0]}`);
          // Each card owns its toggle: none of the "More detail" links is a loose sibling of the card row.
          const loose = await page.evaluate(() => [...document.querySelectorAll('[role="button"]')].filter((b) => /More detail/.test(b.getAttribute('aria-label') || '') && !/about /.test(b.getAttribute('aria-label') || '')).length);
          if (loose) errors.push(`Takeoff & Model (baily): ${loose} detail link(s) say nothing about what they open`);
          if (process.env.SMOKE_SHOT_DIR) {
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `plan-tools-baily-${theme}.png`), fullPage: true });
          }
        }
        if (!PHONE && route === '/projects/p1/plan-tools?pt=problems') {
          const long = PLAN_TOOLS.clash_long;
          // the list is of the city-filed set; on the other set the card must not say that nothing was found
          await page.getByText('Problems to check', { exact: true }).first().waitFor({ timeout: 20000 }).catch(() => null);
          await page.waitForTimeout(1500);
          if (/None found/.test(await page.evaluate(() => document.body.innerText || ''))) errors.push('the long problem list: a set that was never compared says "None found"');
          await page.getByText('City-filed drawings', { exact: true }).first().click().catch(() => null);
          await page.waitForTimeout(700);
          await laptopPage(page, 'Problems to check', errors);
          const text = () => page.evaluate(() => document.body.innerText || '');
          await page.waitForFunction((w) => (document.body.innerText || '').includes(w), long.summary.headline, { timeout: 20000 }).catch(() => null);
          const t = await text();
          if (!t.includes(long.summary.headline)) errors.push('the long problem list: the headline was not shown');
          const open_ = long.items.filter((i) => !i.more);
          if (open_.length > 12) errors.push('the long problem list: the fixture itself opens with more than 12 lines');
          const lacking = open_.filter((i) => !t.includes(i.title)).map((i) => i.title);
          if (lacking.length) errors.push(`the long problem list did not show: ${lacking.join(' | ')}`);
          const many = long.items.find((i) => i.places && !i.more);
          if (t.includes(many.places[1].title)) errors.push('the long problem list: the places of a line were open before anybody tapped it');
          // one line is open at a time: this one is tapped first when it is not the one that opened by itself
          if (!t.includes(`See the ${many.places.length} places`)) await page.getByText(many.title, { exact: true }).first().click();
          await page.getByText(`See the ${many.places.length} places`, { exact: true }).first().click();
          await page.waitForTimeout(700);
          const t2 = await text();
          const gone = many.places.filter((p) => !t2.includes(p.title) || !t2.includes(p.place)).map((p) => p.title);
          if (gone.length) errors.push(`the long problem list: opening a line did not show its places: ${gone.join(' | ')}`);
          if (!t2.includes('Hide the places')) errors.push('the long problem list: an open line has no way to close it');
          if (PLAN_TOOLS_NEVER.test(t2)) errors.push(`the long problem list shows jargon: ${(t2.match(PLAN_TOOLS_NEVER) || [])[0]}`);
          if (process.env.SMOKE_SHOT_DIR) {
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `plan-tools-problems-${PHONE ? 'phone-' : ''}${theme}.png`), fullPage: true });
          }
        }
        if (route === '/projects/p1/plan-tools?pt=noslab') {
          const want = 'Wall square feet can\'t be worked out for 2 floors';
          await page.waitForTimeout(1500);   // the page is drawn anew when the laptop layout gives way to the phone's: the words are gone for a moment
          await page.waitForFunction((w) => (document.body.innerText || '').includes(w), want, { timeout: 20000 }).catch(() => null);
          if (!(await page.evaluate(() => document.body.innerText || '')).includes(want)) errors.push('no questions: Takeoff & Model has no way to the floors with no slab question');
          if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `no-questions-banner-${theme}.png`), fullPage: false });
          await page.getByText('See why', { exact: true }).first().click().catch(() => errors.push('no questions: could not tap See why'));
          await page.waitForFunction(() => (document.body.innerText || '').includes('Enter the slab thickness'), null, { timeout: 20000 }).catch(() => null);
          const t = await page.evaluate(() => document.body.innerText || '');
          for (const w of ['Nothing to ask right now.', 'can\'t be worked out for these floors', 'Enter the slab thickness']) if (!t.includes(w)) errors.push(`no questions: the screen did not show ${w}`);
          if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `no-questions-no-slab-${theme}.png`), fullPage: false });
        }
        if (route === '/projects/p1/plan-tools?pt=noslab_walls') {
          await page.getByText('See why', { exact: true }).first().click().catch(() => errors.push('walls open: could not tap See why'));
          await page.waitForFunction(() => (document.body.innerText || '').includes('Go to the questions'), null, { timeout: 20000 }).catch(() => null);
          const t = await page.evaluate(() => document.body.innerText || '');
          for (const w of ['can\'t be worked out for these floors', 'Enter the slab thickness', 'Go to the questions']) if (!t.includes(w)) errors.push(`walls open: See why did not show ${w}`);
          if (/All done|Nothing to ask|Do the blue lines/.test(t)) errors.push('walls open: See why did not open the floor list itself');
          if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `see-why-walls-open-${theme}.png`), fullPage: false });
          await pickThickness(page, errors, 'refused floor', { inches: 10, use: true });
          await page.waitForFunction(() => (document.body.innerText || '').includes('new question'), null, { timeout: 20000 }).catch(() => null);
          const r = await page.evaluate(() => document.body.innerText || '');
          for (const w of ['The drawings changed. There is 1 new question.', 'Answer it']) if (!r.includes(w)) errors.push(`refused floor: did not show ${w}`);
          if (/All done/.test(r)) errors.push('refused floor: says All done over an open question');
          if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `refused-floor-new-question-${theme}.png`), fullPage: false });
          await page.getByText('Answer it', { exact: true }).first().click().catch(() => errors.push('refused floor: could not tap Answer it'));
          await page.waitForTimeout(800);
          if (!(await page.evaluate(() => document.body.innerText || '')).includes('how thick is the slab over')) errors.push('refused floor: Answer it did not open the new question');
        }
        if (route === '/projects/p1/plan-tools?pt=noslab_retry') {
          await page.getByText('See why', { exact: true }).first().click().catch(() => errors.push('retry: could not tap See why'));
          await page.waitForFunction(() => (document.body.innerText || '').includes('Enter the slab thickness'), null, { timeout: 20000 }).catch(() => null);
          await pickThickness(page, errors, 'retry', { inches: 10, use: true });
          await page.waitForFunction(() => (document.body.innerText || '').includes('The app could not look for more questions.'), null, { timeout: 20000 }).catch(() => null);
          const f = await page.evaluate(() => document.body.innerText || '');
          if (!f.includes('The drawings could not be read just now.')) errors.push('retry: did not show the reason the server gave');
          await page.getByText('Try again', { exact: true }).first().click().catch(() => errors.push('retry: could not tap Try again'));
          await page.waitForTimeout(1500);
          const r = await page.evaluate(() => document.body.innerText || '');
          if (/All done/.test(r)) errors.push('retry: says All done over an open question');
          if (!/how thick is the slab over (?:it|each)\?|Answer it|Go to the questions/.test(r)) errors.push('retry: the open question cannot be reached');
          if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `retry-after-failed-read-${theme}.png`), fullPage: false });
        }
        const ptState = (route.match(/plan-tools\?pt=(unread|reading|failed)$/) || [])[1];
        if (ptState) {
          await page.waitForFunction((w) => (document.body.innerText || '').includes(w), PLAN_TOOLS_STATES[ptState][1], { timeout: 20000 }).catch(() => null);
          if (PHONE && ptState === 'reading') await page.getByRole('button', { name: 'See the steps', exact: true }).first().click({ timeout: 8000 }).catch(() => errors.push('reading on a phone: no "See the steps"'));
          const t = await page.evaluate(() => document.body.innerText || '');
          const lacking = PLAN_TOOLS_STATES[ptState].filter((w) => !t.includes(PHONE ? w.replace(' for Smoke Site', '') : w));
          if (lacking.length) errors.push(`Takeoff & Model (${ptState}) did not show: ${lacking.join(', ')}`);
          if (PLAN_TOOLS_NEVER.test(t)) errors.push(`Takeoff & Model (${ptState}) shows jargon: ${(t.match(PLAN_TOOLS_NEVER) || [])[0]}`);
          if (process.env.SMOKE_SHOT_DIR) {
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `plan-tools-${ptState}-${theme}.png`), fullPage: true });
          }
        }
        if (!PHONE && route === '/projects/p1/plan-tools') {
          // The questions line comes from its own request and can arrive after the drawings' date: wait for every
          // line that is asserted, not for one of them.
          await page.waitForFunction((want) => want.every((s) => (document.body.innerText || '').includes(s)), PLAN_TOOLS_FIRST, { timeout: 20000 }).catch(() => null);
          const first = await page.evaluate(() => document.body.innerText || '');
          const lackFirst = PLAN_TOOLS_FIRST.filter((s) => !first.includes(s));
          if (lackFirst.length) errors.push(`Takeoff & Model: the first page did not show: ${lackFirst.join(', ')}`);
          // THE MENU AND ONE PAGE, SIDE BY SIDE: nothing of the other pages is under it, and nothing runs off the window.
          const lay = await page.evaluate(() => {
            const box = (re) => { const e = [...document.querySelectorAll('[role="button"]')].find((b) => re.test(b.getAttribute('aria-label') || '')); return e && e.getBoundingClientRect(); };
            const [m, x] = [box(/^Problems to check\./), box(/^Download Excel/)];
            return { m: m && [m.left, m.right, m.bottom], x: x && [x.left, x.top], over: document.documentElement.scrollWidth - window.innerWidth, deep: document.documentElement.scrollHeight - window.innerHeight };
          });
          if (!lay.m || !lay.x || lay.m[1] > lay.x[0] || lay.over > 0 || lay.deep > 0) errors.push(`Takeoff & Model on a laptop: the menu is not beside its page (${JSON.stringify(lay)})`);
          if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `plan-tools-first-${theme}.png`) });
          const everyPage = await laptopPages(page, errors);
          const seenText = { missing: PLAN_TOOLS_MUST_SHOW.filter((s) => !everyPage.includes(s)), canvas: await page.evaluate(() => !!document.querySelector('[data-testid="model-canvas"]')) };
          if (seenText.missing.length) errors.push(`Takeoff & Model did not show: ${seenText.missing.join(', ')}`);
          // Nothing 3D loads until the person asks: no canvas on the first screen.
          if (seenText.canvas) errors.push('Takeoff & Model: the 3D viewer loaded before anybody opened it');
          if (PLAN_TOOLS_NEVER.test(await page.evaluate(() => document.body.innerText || ''))) errors.push('Takeoff & Model (ready) shows jargon on the first screen');
          const dis = PLAN_TOOLS_DISAGREE_MUST_SHOW.filter((x) => !everyPage.includes(x));
          if (dis.length) errors.push(`Takeoff & Model did not show (drawings that disagree): ${dis.join(' | ')}`);
          await page.getByText(/^Walls, floor by floor/).first().click().catch(() => null);
          await page.waitForTimeout(300);
          const walls = await page.evaluate(() => ['Walls, floor by floor', 'Confirmed by Ann Rivera', 'no wall length yet'].filter((x) => !(document.body.innerText || '').includes(x)));
          if (walls.length) errors.push(`Takeoff & Model did not show the walls floor by floor: ${walls.join(' | ')}`);
          if (process.env.SMOKE_SHOT_DIR) {
            await page.getByText(/^Walls, floor by floor/).first().evaluate((el) => el.scrollIntoView({ block: 'start' })).catch(() => null);
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `plan-tools-walls-${theme}.png`) });
            await laptopPage(page, 'Drawings that disagree', errors);
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `plan-tools-disagree-closed-${theme}.png`) });
            await page.getByText(/^Doors F1, F2 and F3: the door schedule shows/).first().scrollIntoViewIfNeeded();
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `plan-tools-disagree-schedule-${theme}.png`) });
            await page.getByText(/^Doors D30 and F4 are in the door schedule/).first().scrollIntoViewIfNeeded();
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `plan-tools-disagree-unplanned-${theme}.png`) });
          }
          await laptopPage(page, 'Drawings that disagree', errors);
          await page.getByText('See it on the drawing', { exact: true }).first().click();
          await page.waitForFunction(() => (document.body.innerText || '').includes('On A-402 it says'), null, { timeout: 10000 }).catch(() => null);
          const pics = await page.evaluate(() => (document.body.innerText || '').includes('On A-101 it says') && (document.body.innerText || '').includes('On A-402 it says') && document.querySelectorAll('img').length);
          if (!pics) errors.push('Takeoff & Model: "See it on the drawing" did not show the two places with a picture each');
          if (!(await page.evaluate(() => (document.body.innerText || '').includes('(UL design D502) is described with')))) errors.push('Takeoff & Model: opening a finding did not show its extra detail (`more`: the fire rating / local thickness note)');
          if (process.env.SMOKE_SHOT_DIR) {
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `plan-tools-disagree-${theme}.png`) });
          }
          await laptopPage(page, 'Problems to check', errors);
          await page.getByText('More detail', { exact: true }).filter({ visible: true }).first().click();
          await page.waitForTimeout(300);
          const det = await page.evaluate(() => document.body.innerText || '');
          if (!det.includes('How far they overlap')) errors.push('Takeoff & Model: Details did not open the numbers');
          await laptopPage(page, '3D building', errors);
          // The viewer loads three on demand and draws a canvas: wait for it.
          await page.waitForSelector('[data-testid="model-canvas"]', { timeout: 20000 }).catch(() => null);
          const after = await page.evaluate(() => {
            const body = document.body.innerText || '';
            const c = document.querySelector('[data-testid="model-canvas"]');
            return { canvas: !!c, nonBlank: !!(c && c.width > 0 && c.height > 0),
                     buttons: ['All floors', 'Start over'].filter((s) => !body.includes(s) && !document.querySelector(`[aria-label="${s}"]`)) };      // a phone's button is short: its full name is read out
          });
          if (!after.canvas) errors.push('Takeoff & Model: the 3D viewer drew no canvas after the 3D card was tapped (is WebGL available to this Chromium?)');
          if (after.buttons.length) errors.push(`Takeoff & Model 3D did not show: ${after.buttons.join(', ')}`);
          await modelLookChecks(page, errors, PHONE, theme);
          if (process.env.SMOKE_SHOT_DIR) {
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `plan-tools-${theme}.png`), fullPage: true });
          }
        }
        // A PARTIAL LIST'S WARNING COMES BEFORE ITS DOWNLOADS, at every width: nobody orders from a partial list unread.
        if (!PHONE && (route === '/projects/p1/plan-tools' || route === '/projects/p1/plan-tools?pt=baily')) {
          await laptopPage(page, 'Quantities', errors);
          const w = await page.evaluate(() => {
            const els = [...document.querySelectorAll('*')].filter((e) => e.getBoundingClientRect().height > 0);
            const warn = els.filter((e) => /^(Part of this could be counted|Nothing could be counted from these drawings yet)/.test((e.innerText || '').trim()) && e.children.length <= 2)
              .map((e) => e.getBoundingClientRect()).sort((x, y) => (x.height - y.height))[0];
            const xl = els.find((e) => e.getAttribute('role') === 'button' && /^Download Excel/.test(e.getAttribute('aria-label') || ''));
            return { warnBottom: warn ? warn.bottom : null, dlTop: xl ? xl.getBoundingClientRect().top : null };
          });
          if (w.warnBottom == null || w.dlTop == null) errors.push('Quantities: could not find the partial-list warning and Download Excel');
          else if (w.warnBottom > w.dlTop) errors.push(`Quantities: the warning (bottom ${Math.round(w.warnBottom)}) sits below Download Excel (top ${Math.round(w.dlTop)}); it must come first`);
        }
        if (CHANGED_MUST_SHOW[route]) {
          if (PHONE && route === '/projects/p1/plan-questions?pt=making') await page.getByRole('button', { name: 'See the steps', exact: true }).first().click({ timeout: 8000 }).catch(() => errors.push('making on a phone: no "See the steps"'));
          await page.waitForFunction((all) => all.every((w) => (document.body.innerText || '').includes(w)), CHANGED_MUST_SHOW[route], { timeout: 20000 }).catch(() => null);
          let t = await page.evaluate(() => document.body.innerText || '');
          if (/plan-tools/.test(route)) {
            // the menu says that something is missing; what it is stands on the page behind that line
            if (!t.includes('Some drawings are not in the numbers')) errors.push('changed drawings: the menu does not say that drawings are missing from the numbers');
            await page.getByRole('button', { name: /^Drawing files\./ }).first().click({ timeout: 8000 }).catch(() => errors.push('changed drawings: could not open Drawing files'));
            await page.waitForTimeout(1200);
            t += await page.evaluate(() => document.body.innerText || '');
          }
          for (const w of CHANGED_MUST_SHOW[route]) if (!t.includes(w)) errors.push(`changed drawings: did not show: ${w}`);
          if (route === '/projects/p1/plan-questions?pt=making' && /Nothing to ask/.test(t)) errors.push('the questions screen says there is nothing to ask while the drawings are read');
          if (PHONE && /plan-questions\?pt=changed/.test(route)) {     // while the drawings are read there is no picture yet
            // the notice does not push the picture off the first screen: nobody answers about a drawing he has to look for
            await page.waitForTimeout(1500);
            const g = await page.evaluate(() => {
              const pic = [...document.querySelectorAll('img')].filter((i) => (i.src || '').startsWith('data:image')).map((i) => i.getBoundingClientRect()).find((b) => b.height > 40);
              const yes = [...document.querySelectorAll('[role="button"]')].find((e) => /^Yes,/.test(e.getAttribute('aria-label') || ''));
              return { top: pic && pic.top, foot: pic && pic.bottom, yes: yes && yes.getBoundingClientRect().top };
            });
            if (!g.foot || !g.yes || (page.viewportSize().height >= 700 && g.foot > g.yes + 1)) errors.push(`changed drawings: the picture is not whole over the answers (${JSON.stringify(g)})`);
          }
          if (process.env.SMOKE_SHOT_DIR) {
            await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `changed-${route.split('/')[3].split('?')[0]}-${theme}.png`), fullPage: true });
          }
        }
        if (route === '/project/p1') await addressToCheck(page, errors, theme, PHONE);
        if (route === '/projects/p1/plan-tools?pt=answers') await problemAnswerChecks(page, errors, theme, PHONE);
        if (route === '/projects/p1/plan-tools?pt=disagree') {
          await page.getByRole('button', { name: /^Drawings that disagree\./ }).first().click({ timeout: 20000 }).catch(() => errors.push('Drawings that disagree: could not be opened'));
          await page.waitForTimeout(800);
          await placeAnswerChecks(page, errors, theme, PHONE, { tag: 'drawings that disagree', start: /^Answer them one by one/, count: 'These are places where the drawings say two different things' });
        }
        if (route === '/projects/p1/plan-tools?pt=address') {
          const shot = async (name) => { if (process.env.SMOKE_SHOT_DIR) await page.screenshot({ path: path.join(process.env.SMOKE_SHOT_DIR, `address-${name}-${PHONE ? 'phone-' : ''}${theme}.png`) }); };
          if (!await page.getByText('The drawings say 9 East Test Street, Bronx. The project says 1 Test St, Brooklyn.', { exact: true }).first().waitFor({ timeout: 15000 }).then(() => true).catch(() => false)) errors.push('address: the line is not shown');
          await shot('line');
          // a corner building has two addresses: one press says so. A save that fails is said, and the line stays.
          const same = () => page.getByRole('button', { name: 'Same building. Keep the address.', exact: true }).first();
          const answerSame = (status) => page.route('**/plan-address/same', async (r) => {
            if (r.request().method() === 'OPTIONS') { await r.fallback(); return; }
            await r.fulfill({ status, headers: { 'access-control-allow-origin': (await r.request().allHeaders()).origin || '*', 'access-control-allow-credentials': 'true' }, json: status === 200 ? { ok: true } : { detail: 'no' } });
          });
          await answerSame(409);
          await same().click({ timeout: 15000 }).catch(() => errors.push('address: no "Same building"'));
          if (!await page.getByText('That was not saved. Please try again.', { exact: true }).first().waitFor({ timeout: 8000 }).then(() => true).catch(() => false)) errors.push('address: a failed "Same building" is not said');
          await page.unroute('**/plan-address/same');
          await page.getByRole('button', { name: 'Change the address', exact: true }).first().click({ timeout: 15000 }).catch(() => errors.push('address: the window did not open'));
          await page.waitForTimeout(500);
          await shot('type');
          const put = await page.getByLabel('Address', { exact: true }).first().inputValue().catch(() => '');
          if (put !== '9 East Test Street, Bronx') errors.push(`address: the field starts with "${put}", not with what the drawings say`);
          await page.getByText('Look it up', { exact: true }).last().click({ timeout: 5000 }).catch(() => errors.push('address: no "Look it up"'));
          await page.waitForTimeout(700);
          for (const said of ['Is this the right place?', '9 EAST TEST STREET, Bronx, NY, USA', '2000001', `Now: ${PROJECT.nyc_bin}`, 'Yes, save it', 'Go back']) {
            if (!await page.getByText(said, { exact: true }).last().isVisible().catch(() => false)) errors.push(`address: "${said}" is not shown before it is saved`);
          }
          await shot('found');
          // the city answers with another place: that is said, and the words typed can be kept
          const mine = '9 West Test Street, Bronx';
          await page.route('**/address/look-up', async (r) => {
            if (r.request().method() === 'OPTIONS') { await r.fallback(); return; }
            // answered here: a request of this check never leaves the machine
            await r.fulfill({ status: 200, headers: { 'access-control-allow-origin': (await r.request().allHeaders()).origin || '*', 'access-control-allow-credentials': 'true' },
              json: { typed: mine, address: '9 EAST TEST STREET, Bronx, NY, USA', nyc_bin: '2000001', bbl: '2000010002', known: true, differs: true, same_building: false, drawings: '9 East Test Street, Bronx', as_drawings: false,
                now: { address: PROJECT.address, nyc_bin: PROJECT.nyc_bin, bbl: '3000010002' } } });
          });
          await page.getByText('Go back', { exact: true }).last().click({ timeout: 5000 }).catch(() => errors.push('address: no "Go back"'));
          await page.getByLabel('Address', { exact: true }).first().fill(mine).catch(() => errors.push('address: the field cannot be typed in again'));
          await page.getByText('Look it up', { exact: true }).last().click({ timeout: 5000 }).catch(() => errors.push('address: no second "Look it up"'));
          await page.waitForTimeout(700);
          for (const said of ['The city found a different place', 'Use the address the city found', `Keep ${mine}`, 'Look up 9 East Test Street, Bronx', 'Go back']) {
            if (!await page.getByText(said, { exact: true }).last().isVisible().catch(() => false)) errors.push(`address: "${said}" is not shown when the city answers with another place`);
          }
          await shot('another');
          await page.unroute('**/address/look-up');
          await page.reload({ waitUntil: 'domcontentloaded' });
          await answerSame(200);
          await same().click({ timeout: 20000 }).catch(() => errors.push('address: no "Same building" after a reload'));
          if (!await page.getByText(/^The drawings say /).first().waitFor({ state: 'detached', timeout: 8000 }).then(() => true).catch(() => false)) errors.push('address: the line stays after "Same building"');
          await page.unroute('**/plan-address/same');
        }
        if (route === '/projects/p1/plan-tools?pt=hatching') await hatchChecks(page, errors, theme, PHONE);
        if (route === '/projects/p1/plan-tools?pt=sleeves') { await pickChecks(page, errors, theme, PHONE); if (PHONE) await page.getByRole('button', { name: 'Back', exact: true }).first().click(); await sleeveChecks(page, errors, theme, PHONE); }
        if (/plan-tools\?pt=phone/.test(route)) await phoneMenuChecks(page, errors, theme);
        if (route === '/projects/p1/plan-tools?pt=usual') await usualChecks(page, errors, theme, PHONE);
        if (/plan-tools\?only=3d/.test(route)) await buildingAloneChecks(page, errors, theme);
        if (PHONE && route.startsWith('/projects/p1/plan-tools')) await phoneChecks(page, route, errors);
        // A REFUSAL IS NOT A MOUNT. See DENIAL_PANELS.
        const denied = await page.evaluate((panels) => {
          const body = document.body.innerText || '';
          return panels.find((s) => body.includes(s)) || null;
        }, DENIAL_PANELS);
        if (denied) {
          errors.push(`access-denied panel: "${denied}" — this route mounted a`
            + ' refusal, not the screen. The principal is wrong for this route,'
            + ' or the route\'s gate is. Do not remove the string.');
        }
      } catch (e) {
        errors.push(`navigation: ${e.message.split('\n')[0]}`);
      }

      checked += 1;
      if (errors.length) {
        failures.push({ theme, route, errors });
        console.log(`✗ [${theme}] ${route}`);
        errors.slice(0, 10).forEach((e) => console.log(`    ${e}`));
      } else {
        console.log(`✓ [${theme}] ${route}`);
      }
      await page.close();
    }
    await ctx.close();
  }

  await browser.close();
  server.close();
  apiServer.close();

  console.log(`\n${checked - failures.length}/${checked} route-mounts clean`);
  console.log(`preflights answered from server.py allow_headers: ${seen.preflights}`
    + ` [${ALLOW_HEADERS.join(', ')}]`);
  if (seen.refused.length) console.log(`refused, as the server would: ${seen.refused.join(', ')}`);
  if (!seen.preflights) {
    console.log('\n\u2717 NOT ONE PREFLIGHT was intercepted, so the CORS half of'
      + ' this job proved nothing this run. Either the client stopped sending a'
      + ' non-safelisted header, or route interception stopped surfacing OPTIONS.'
      + ' Do not widen the stub to make this pass.');
    process.exit(1);
  }
  if (failures.length) {
    console.log(`\n${failures.length} FAILED:`);
    failures.forEach((f) => console.log(`  [${f.theme}] ${f.route}`));
    process.exit(1);
  }
})().catch((e) => { console.error(e); process.exit(2); });
