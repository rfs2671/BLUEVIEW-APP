#!/usr/bin/env node
/**
 * MODEL LOOK: open the REAL 3D building screen in a real Chromium and photograph / measure it.
 *
 * smoke-mount.cjs asks "does it mount"; this asks "what does it LOOK like, on the model somebody actually has".
 * It serves a production web export (npx expo export --platform web --output-dir <dist>) and answers the
 * screen's API calls itself, handing out the .glb you name. Nothing here touches a real server.
 *
 *   node scripts/model-look.cjs --dist <dist> --glb <file.glb> --out <dir> --tag <name> \
 *        [--manifest <model_manifest.json>] [--w 390 --h 844] [--theme light|dark] \
 *        [--do "open,wait:1500,shot:first,floor:2nd floor,shot:floor2,metrics"]
 *
 * Steps (comma separated)
 *   open            tap "3D building" and wait for the picture to be ready
 *   wait:<ms>
 *   shot:<name>     <out>/<tag>-<name>-<w>x<h>-<theme>.png of the picture only; shotfull: of the whole page
 *   click:<text>    tap a button by its words
 *   floor:<text>    tap a floor button by its words
 *   tap:<fx>,<fy>   tap the picture at a fraction of its size
 *   metrics         print draw calls, triangles, load time and what is on screen, as one JSON line
 *   text            print the words on the page below the picture
 *
 * The .glb is customer data when it is a real model: keep outputs OUT of the repository.
 */
const http = require('http');
const fs = require('fs');
const path = require('path');

function arg(name, fallback) {
  const i = process.argv.indexOf(`--${name}`);
  return i > -1 && process.argv[i + 1] ? process.argv[i + 1] : fallback;
}
const DIST = path.resolve(arg('dist', 'dist'));
const GLB = arg('glb', path.join(__dirname, 'fixtures', 'plan_tools_model.glb'));
const MANIFEST = arg('manifest', null);
const OUT = path.resolve(arg('out', '.'));
const TAG = arg('tag', 'look');
const W = Number(arg('w', 1280));
const H = Number(arg('h', 800));
const THEME = arg('theme', 'light');
const PORT = Number(arg('port', 5840));
const STEPS = arg('do', 'open,wait:1500,shot:first,metrics').split(',').map((s) => s.trim()).filter(Boolean);
const TRACK_EXTRA = arg('track-json', null);

const { chromium } = require(process.env.PW_CORE || 'playwright-core');
if (!fs.existsSync(path.join(DIST, 'index.html'))) {
  console.error(`no web build in ${DIST}`);
  process.exit(2);
}
fs.mkdirSync(OUT, { recursive: true });

const MIME = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.png': 'image/png', '.ico': 'image/x-icon', '.svg': 'image/svg+xml', '.ttf': 'font/ttf', '.woff': 'font/woff', '.woff2': 'font/woff2', '.map': 'application/json' };
const server = http.createServer((req, res) => {
  const p = decodeURIComponent(req.url.split('?')[0]);
  let fp = path.join(DIST, p);
  if (!fs.existsSync(fp) || fs.statSync(fp).isDirectory()) {
    const h = path.join(DIST, `${p}.html`);
    fp = fs.existsSync(h) ? h : path.join(DIST, 'index.html');
  }
  let body;
  try { body = fs.readFileSync(fp); } catch { res.writeHead(404); res.end('nf'); return; }
  res.writeHead(200, { 'Content-Type': MIME[path.extname(fp)] || 'application/octet-stream' });
  res.end(body);
});

const b64 = (o) => Buffer.from(JSON.stringify(o)).toString('base64url');
const JWT = `${b64({ alg: 'HS256', typ: 'JWT' })}.${b64({ exp: 4102444800, sub: 'u1' })}.x`;
const USER = { id: 'u1', email: 'look@test.local', full_name: 'Look', name: 'Look', role: 'admin', is_platform_operator: true, company_name: 'Acme', company_id: 'c1', account_status: 'approved' };
const PROJECT = { id: 'p1', _id: 'p1', name: 'Look Site', address: '1 Test St, Brooklyn', company_id: 'c1', status: 'active', nyc_bin: '2115914' };
const FIX = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'plan_tools.json'), 'utf8'));

function modelAnswer() {
  const track = { track: 'post_co', label: 'Latest', url: '/api/projects/p1/plan-model3d/post_co.glb', elements: {}, refused: [], heights_basis: 'printed floor elevations' };
  if (MANIFEST) {
    const m = JSON.parse(fs.readFileSync(MANIFEST, 'utf8')).filed || {};
    const counts = {};
    for (const e of Array.isArray(m.elements) ? m.elements : []) counts[e.kind] = (counts[e.kind] || 0) + 1;
    track.elements = counts;
    track.refused = m.refused || [];
    for (const k of ['levels', 'not_drawn', 'typical', 'scale', 'door_marks', 'ceiling']) if (m[k] != null) track[k] = m[k];
  }
  if (TRACK_EXTRA) Object.assign(track, JSON.parse(fs.readFileSync(TRACK_EXTRA, 'utf8')));
  return { status: 'ready', reason: null, tracks: [track], made_at: '2026-12-05T10:00:00Z' };
}

(async () => {
  await new Promise((r) => server.listen(PORT, r));
  const browser = await chromium.launch({ headless: true, args: ['--no-sandbox', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const phone = W <= 500;
  const ctx = await browser.newContext({ viewport: { width: W, height: H }, hasTouch: phone, isMobile: phone, deviceScaleFactor: phone ? 2 : 1 });
  await ctx.addInitScript(([t, u, th]) => {
    localStorage.setItem('blueview_token', t);
    localStorage.setItem('blueview_user', u);
    localStorage.setItem('blueview_theme', th);
    window.__mvStats = [];
    // Draw calls, counted from the GL itself so an OLD build (no counter of its own) can be measured the same way as a new one.
    window.__gl = { draws: 0, clears: 0 };
    for (const C of [window.WebGL2RenderingContext, window.WebGLRenderingContext]) {
      if (!C) continue;
      for (const f of ['drawElements', 'drawArrays', 'drawElementsInstanced', 'drawArraysInstanced']) {
        const o = C.prototype[f];
        if (o) C.prototype[f] = function (...a) { window.__gl.draws++; return o.apply(this, a); };
      }
      const oc = C.prototype.clear;
      C.prototype.clear = function (...a) { window.__gl.clears++; return oc.apply(this, a); };
    }
  }, [JWT, JSON.stringify(USER), THEME]);
  const GLB_BYTES = fs.readFileSync(GLB);
  await ctx.route('https://api.levelog.com/**', async (route) => {
    const url = route.request().url();
    const cors = { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*', 'access-control-allow-methods': '*' };
    if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers: cors });
    if (/plan-model3d\/(filed|post_co)\.glb/.test(url)) return route.fulfill({ status: 200, headers: { ...cors, 'content-type': 'model/gltf-binary' }, body: GLB_BYTES });
    let body = [];
    if (/\/api\/auth\/me/.test(url)) body = USER;
    else if (/feature-flags/.test(url)) body = { flags: {} };
    else if (/\/plan-model3d(\?|$)/.test(url)) body = modelAnswer();
    else if (/\/takeoff-summary(\?|$)/.test(url)) body = FIX.takeoff_summary;
    else if (/\/plan-clash(\?|$)/.test(url)) body = FIX.clash;
    else if (/\/plan-glyphs\/status/.test(url)) body = FIX.reading;
    else if (/\/api\/projects\/p1(\?|$)/.test(url)) body = PROJECT;
    else if (/\/api\/projects(\?|\/|$)/.test(url)) body = [PROJECT];
    else if (/dob-summary/.test(url)) body = { by_project: {}, totals: {} };
    return route.fulfill({ status: 200, headers: { ...cors, 'content-type': 'application/json' }, body: JSON.stringify(body) });
  });
  const page = await ctx.newPage();
  const logs = [];
  page.on('pageerror', (e) => logs.push(`pageerror: ${e.message}`));
  page.on('console', (m) => { if (m.type() === 'error') logs.push(`console: ${m.text().slice(0, 200)}`); });
  const t0 = Date.now();
  await page.goto(`http://localhost:${PORT}/projects/p1/plan-tools`, { waitUntil: 'networkidle', timeout: 60000 });
  await page.waitForTimeout(1500);
  const name = (s) => path.join(OUT, `${TAG}-${s}-${W}x${H}-${THEME}.png`);
  let openedAt = 0;
  let readyMs = null;
  for (const st of STEPS) {
    const [cmd, ...restParts] = st.split(':');
    const rest = restParts.join(':');
    if (cmd === 'open') {
      openedAt = Date.now();
      await page.getByText('3D building', { exact: true }).first().click();
      await page.waitForSelector('[data-testid="model-canvas"]', { timeout: 30000 }).catch(async (e) => { await page.screenshot({ path: path.join(OUT, "open-failed.png"), fullPage: true }); console.log((await page.evaluate(() => document.body.innerText)).slice(-900)); throw e; });
      await page.waitForFunction(() => !(document.body.innerText || '').includes('Loading the building'), null, { timeout: 40000 }).catch((e) => { console.log('LOGS', logs.join(' | ')); throw e; });
      readyMs = Date.now() - openedAt;
    } else if (cmd === 'wait') await page.waitForTimeout(Number(rest));
    else if (cmd === 'shot' || cmd === 'shotfull') {
      const cv = await page.$('[data-testid="model-canvas"]');
      if (cmd === 'shot' && cv) {
        await cv.scrollIntoViewIfNeeded();
        const box = await page.evaluate(() => { const c = document.querySelector('[data-testid="model-canvas"]'); const r = c.parentElement.getBoundingClientRect(); return { x: r.left, y: r.top + window.scrollY, width: r.width, height: r.height }; });
        await page.screenshot({ path: name(rest), fullPage: true, clip: box });
      } else await page.screenshot({ path: name(`${rest}-page`), fullPage: true });
    } else if (cmd === 'click') await page.getByText(rest, { exact: true }).first().click();
    else if (cmd === 'floor') await page.getByRole('radio', { name: rest }).first().click();
    else if (cmd === 'tap') {
      const [fx, fy] = rest.split(',').map(Number);
      const r = await page.evaluate(() => { const c = document.querySelector('[data-testid="model-canvas"]').getBoundingClientRect(); return { x: c.left, y: c.top, w: c.width, h: c.height }; });
      await page.mouse.click(r.x + r.w * fx, r.y + r.h * fy);
    } else if (cmd === 'radios') {
      console.log(JSON.stringify(await page.evaluate(() => [...document.querySelectorAll('[role="radio"]')].map((e) => [e.textContent, [...e.attributes].map((a) => a.name + '=' + a.value).join(' ')]))));
    } else if (cmd === 'text') {
      console.log(await page.evaluate(() => document.body.innerText || ''));
    } else if (cmd === 'metrics') {
      const m = await page.evaluate(() => {
        const s = window.__mvStats || [];
        const info = window.__mvInfo ? window.__mvInfo() : null;
        const js = s.map((x) => x.js).filter((x) => x > 0).sort((a, b) => a - b);
        return { frames: s.length, jsMedianMs: js.length ? js[Math.floor(js.length / 2)] : null, info };
      });
      console.log(JSON.stringify({ tag: TAG, w: W, h: H, theme: THEME, loadReadyMs: readyMs, ...m }));
    } else if (cmd === 'stale') {
      await page.evaluate(() => { window.__mvStale = true; });   // the viewer skips its camera refresh: reproduces the old placement
    } else if (cmd === 'rm') {
      await page.emulateMedia({ reducedMotion: 'reduce' });
    } else if (cmd === 'resize') {
      const [rw, rh] = rest.split('x').map(Number);
      await page.setViewportSize({ width: rw, height: rh });
      await page.waitForTimeout(900);
    } else if (cmd === 'names') {
      await page.waitForTimeout(1200);
      const n = await page.evaluate(() => (window.__mvNames ? window.__mvNames() : null));
      if (!n) console.log(`NAMES ${rest}: no measure hook`);
      else console.log(`NAMES ${rest}: ${n.length} names, max error ${n.length ? Math.max(...n.map((x) => x.err)).toFixed(1) : '0'} px, under the floor chip ${n.filter((x) => x.underChip).length}, under the note ${n.filter((x) => x.underNote).length}${n.length ? ` [${n.map((x) => `${x.text}:${x.err.toFixed(0)}`).join(' ')}]` : ''}`);
    } else if (cmd === 'gl') {
      // draw calls in ONE frame: poke the picture (a wheel turn with Ctrl held redraws it) and read what the GL saw between two clears
      const r = await page.evaluate(() => { const c = document.querySelector('[data-testid="model-canvas"]').getBoundingClientRect(); return { x: c.left + c.width / 2, y: c.top + c.height / 2 }; });
      await page.mouse.move(r.x, r.y);
      await page.evaluate(() => { window.__gl.draws = 0; window.__gl.clears = 0; });
      await page.keyboard.down('Control');
      for (let i = 0; i < 4; i++) { await page.mouse.wheel(0, 60); await page.waitForTimeout(250); }
      await page.keyboard.up('Control');
      const g = await page.evaluate(() => window.__gl);
      console.log(JSON.stringify({ tag: TAG, glFrames: g.clears, glDraws: g.draws, drawCallsPerFrame: g.clears ? Math.round(g.draws / g.clears) : null }));
    } else if (cmd === 'tapkind') {
      const at = await page.evaluate((k) => (window.__mvPartAt ? window.__mvPartAt(k) : null), rest);
      if (!at) console.log(`TAPKIND ${rest}: no tappable part on screen`);
      else {
        await page.mouse.click(at.x, at.y);
        await page.waitForTimeout(300);
        console.log(`TAPKIND ${rest}:`, await page.evaluate(() => [...document.querySelectorAll('[aria-live]')].map((e) => e.innerText).filter(Boolean).join(' | ')));
      }
    } else if (cmd === 'tapmsg') {
      console.log('TAPPED:', await page.evaluate(() => { const e = [...document.querySelectorAll('[aria-live]')].map((x) => x.innerText).filter(Boolean); return e.join(' | '); }));
    } else console.log(`unknown step ${st}`);
  }
  if (logs.length) console.log('LOGS', JSON.stringify(logs.slice(0, 6)));
  await browser.close();
  server.close();
})().catch((e) => { console.error(e); process.exit(2); });
