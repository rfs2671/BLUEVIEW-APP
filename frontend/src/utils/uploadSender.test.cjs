// Run: node src/utils/uploadSender.test.cjs
// An upload goes on when the phone is put away: sent by the system on an iPhone, sent again by itself when the line
// dropped, under one identity and a bounded number of times; and the screen says what this phone is sending.
// The shipped modules run, with the real axios, a fake phone and a fake clock.
// Control before 2026-12-27: src/utils/uploadSender.js is missing; one dropped line and the file was given up.
const fs = require('fs');
const path = require('path');
const axios = require('axios');
const { loadEsm } = require('./esmHarness.cjs');
const read = (p) => fs.readFileSync(path.join(__dirname, '..', '..', p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}

const real = setTimeout;
const settle = async (n = 30) => { for (let i = 0; i < n; i += 1) await new Promise((r) => { setImmediate(r); }); };

/** A phone: which app state, which files are on it, what its system sends; and a clock that is turned by hand. */
function phone(os) {
  const ears = new Set();
  const p = {
    now: 0, timers: [], disk: new Set(['file:///pick/1.pdf', 'file:///pick/2.pdf', 'file:///pick/3.pdf']), tasks: [], removed: [], awake: [], answer: null, window: { ears: {} },
    AppState: { currentState: 'active', addEventListener: (_t, fn) => { ears.add(fn); return { remove: () => ears.delete(fn) }; } },
    go: (s) => { p.AppState.currentState = s; [...ears].forEach((fn) => fn(s)); },
    listening: () => ears.size,
    async pass(ms) {
      const until = p.now + ms;
      for (;;) {
        await settle();
        const next = p.timers.filter((t) => t.at <= until).sort((a, b) => a.at - b.at)[0];
        if (!next) break;
        p.now = Math.max(p.now, next.at);
        if (next.every) next.at += next.every; else p.timers.splice(p.timers.indexOf(next), 1);
        next.fn();
      }
      p.now = until;
      await settle();
    },
  };
  const off = (t) => { const i = p.timers.indexOf(t); if (i >= 0) p.timers.splice(i, 1); };
  const w = p.window;
  w.addEventListener = (n, fn) => { w.ears[n] = fn; };
  w.removeEventListener = (n, fn) => { if (w.ears[n] === fn) delete w.ears[n]; };
  p.S = loadEsm('src/utils/uploadSender.js', {
    stubs: {
      'react-native': { AppState: p.AppState, Platform: { OS: os } },
      'expo-modules-core': { requireOptionalNativeModule: () => ({ activate: async (t) => p.awake.push(`on ${t}`), deactivate: async (t) => p.awake.push(`off ${t}`) }) },
      'expo-file-system/legacy': {
        cacheDirectory: 'file:///cache/',
        FileSystemSessionType: { BACKGROUND: 0, FOREGROUND: 1 }, FileSystemUploadType: { BINARY_CONTENT: 0, MULTIPART: 1 },
        makeDirectoryAsync: async () => {},
        copyAsync: async ({ from, to }) => { if (!p.disk.has(from) || p.full) throw new Error('no'); p.disk.add(to); },
        deleteAsync: async (u) => { p.removed.push(u); },
        getInfoAsync: async (u) => ({ exists: p.disk.has(u) }),
        createUploadTask: (url, uri, options, onBytes) => {
          const t = { url, uri, options, onBytes, stopped: false };
          p.tasks.push(t);
          t.uploadAsync = () => new Promise((res, rej) => { t.res = res; t.rej = rej; if (p.answer) p.answer(t, p.tasks.length); });
          t.cancelAsync = async () => { t.stopped = true; t.res(null); };
          return t;
        },
      },
    },
    globals: {
      window: w,
      setTimeout: (fn, ms) => { const t = { fn, at: p.now + ms }; p.timers.push(t); return t; },
      setInterval: (fn, ms) => { const t = { fn, at: p.now + ms, every: ms }; p.timers.push(t); return t; },
      clearInterval: off,
    },
  });
  return p;
}

const form = (name = 'AR plan.pdf', uri = 'file:///pick/1.pdf') => ({ getParts: () => [
  { uri, name, type: 'application/pdf', headers: {}, fieldName: 'file' }, { string: 'up-1', headers: {}, fieldName: 'upload_id' }] });
const dropped = () => Object.assign(new Error('Network Error'), { code: 'ERR_NETWORK' });
const said = (status, detail) => Object.assign(new Error(`${status}`), { response: { status, data: detail ? { detail } : {} } });
const watch = (promise) => { const o = { done: false }; promise.then((v) => { o.done = true; o.value = v; }, (e) => { o.done = true; o.error = e; }); return o; };
const FILE = { uri: 'file:///pick/1.pdf', size: 1000, wait: 290000 };

(async () => {
  { // ── the iPhone: the system sends it, and the app's own axios sees the same answers as before ─────────────────
    const p = phone('ios');
    const app = axios.create({ baseURL: 'https://api.test', timeout: 5 });
    const seen = { ok: null, bad: null };
    app.interceptors.request.use((c) => { c.headers.Authorization = 'Bearer t'; c.headers['X-Request-Id'] = c.requestId; return c; });
    app.interceptors.response.use((r) => { seen.ok = r; return r; }, (e) => { seen.bad = e; return Promise.reject(e); });
    const bytes = [];
    const send = (f) => app.post('/up', f || form(), { adapter: p.S.sentBySystem(async () => 'plain'), transformRequest: (d) => d, requestId: 'r1', headers: { 'Content-Type': 'multipart/form-data' }, onUploadProgress: (e) => bytes.push(e.loaded) });
    p.answer = (t) => { t.onBytes({ totalBytesSent: 500, totalBytesExpectedToSend: 1000 }); t.res({ status: 200, body: '{"id":"f1","read":{"state":"failed"}}', headers: { 'X-Refreshed-Token': 'new' } }); };
    const got = await send();
    const t = p.tasks[0];
    ok(t.options.sessionType === 0 && t.options.uploadType === 1 && t.url === 'https://api.test/up', 'the system sends it: a background session, from the disk');
    ok(/^file:\/\/\/cache\/to-send\/.+\/AR%20plan\.pdf$/.test(t.uri), `under the file's own name, not the picker's number (${t.uri})`);
    ok(t.options.fieldName === 'file' && t.options.parameters.upload_id === 'up-1' && t.options.mimeType === 'application/pdf', 'the same form: the file and the id of the upload');
    ok(t.options.headers.Authorization === 'Bearer t' && t.options.headers['X-Request-Id'] === 'r1' && !Object.keys(t.options.headers).some((k) => /content-type/i.test(k)), 'with the headers of the app; the border of the form is the system\'s');
    ok(got.data.id === 'f1' && got.data.read.state === 'failed' && got.headers['x-refreshed-token'] === 'new' && seen.ok === got && bytes[0] === 500, 'the answer, the renewed token and the bytes arrive as before');
    ok(p.removed.some((u) => u.startsWith('file:///cache/to-send/')) && p.removed.includes('file:///cache/uploads/AR%20plan.pdf'), 'both copies are cleared away');
    p.answer = (x) => x.res({ status: 401, body: '{"detail":"No"}', headers: {} });
    const no = await send().catch((e) => e);
    ok(no.response.status === 401 && no.response.data.detail === 'No' && seen.bad === no && no.config.headers.Authorization === 'Bearer t', 'a refusal goes through the app\'s own 401 handling, in the server\'s words');
    p.answer = (x) => x.rej(new Error('Unable to upload'));
    const line = await send().catch((e) => e);
    ok(!line.response && line.message === 'Network Error', 'no answer is a dropped line');
    p.full = true;
    const before = p.tasks.length;
    const res = watch(p.S.sentBySystem(async () => ({ status: 200, own: true }))({ data: form(), headers: {} }));
    await settle();
    ok(res.value && res.value.own && p.tasks.length === before, 'no room for the copy: the app sends it itself, as it did');
    p.full = false; p.answer = null;
    const a = watch(send(form('plan.pdf'))); const b = watch(send(form('plan.pdf', 'file:///pick/2.pdf'))); const c = watch(send(form('other.pdf', 'file:///pick/3.pdf')));
    await settle();
    ok(p.tasks.length === before + 2, 'two files of one name are never laid out at the same time');
    p.answer = (x) => x.res({ status: 200, body: '{}', headers: {} });
    p.tasks.slice(before).forEach((x) => p.answer(x));
    await settle();
    ok(a.value && b.value && c.value && p.tasks.length === before + 3, '...and each of them is sent');
  }

  { // ── the line drops: sent again by itself, the same request, and not for ever ────────────────────────────────
    const p = phone('android');
    let n = 0; const told = [];
    const r = watch(p.S.sendUntilThere(async (more) => { n += 1; more.onUploadProgress({ loaded: 400, total: 1000 }); if (n < 3) throw dropped(); return 'there'; }, { ...FILE, onSent: (b, again) => told.push([b, again]) }));
    await p.pass(1000);
    ok(n === 1 && told.some(([b, again]) => b === 0 && again), 'the line dropped: it is said, and it waits a moment');
    await p.pass(20000);
    ok(r.value === 'there' && n === 3, 'then it is sent again until it is there');
    ok(p.listening() === 0 && p.timers.length === 0, 'nothing is left listening');
    n = 0;
    const never = watch(p.S.sendUntilThere(async () => { n += 1; throw dropped(); }, FILE));
    await p.pass(600000);
    ok(never.error && never.error.message === 'Network Error' && n === 5 && p.S.WAITS.length === 4, `five times at most (${n})`);
    n = 0;
    const gone = watch(p.S.sendUntilThere(async () => { n += 1; p.disk.delete(FILE.uri); throw dropped(); }, FILE));
    await p.pass(600000);
    ok(gone.error && n === 1, 'a file that is no longer on the phone is not tried again');
    p.disk.add(FILE.uri);
  }

  { // ── the server's own words are never tried away ─────────────────────────────────────────────────────────────
    const p = phone('android');
    const run = async (errors) => { let n = 0; const r = watch(p.S.sendUntilThere(async () => { n += 1; if (errors[n - 1]) throw errors[n - 1]; return 'there'; }, FILE)); await p.pass(600000); return { n, r }; };
    for (const [e, w] of [[said(400, 'Only PDF files are allowed'), 'a refusal'], [said(401, 'x'), 'a signed-out person'], [said(500, 'Storage error'), 'a storage error'], [said(503, 'File storage (R2) is not configured'), 'a server without storage'], [said(409, 'This file is still being saved.'), 'a file another screen is saving']]) {
      const { n, r } = await run([e]);
      ok(n === 1 && r.error === e, `${w}: said at once, as before`);
    }
    ok((await run([said(502)])).r.value === 'there', 'the host says our server is not up: sent again');
    const saved = await run([dropped(), said(409, 'This file is still being saved.')]);
    ok(saved.r.value === 'there' && saved.n === 3, 'the time before got there and is being saved: asked again until it is');
    const slow = Object.assign(new Error('timeout'), { code: 'ECONNABORTED' });
    ok((await run([slow])).r.error === slow, 'too slow a line is told, as before');
  }

  { // ── the app is left ─────────────────────────────────────────────────────────────────────────────────────────
    const p = phone('android');
    let n = 0; let cut;
    const r = watch(p.S.sendUntilThere((more) => { n += 1; more.onUploadProgress({ loaded: 100, total: 1000 }); return n === 1 ? new Promise((_res, rej) => { cut = rej; }) : Promise.resolve('there'); }, FILE));
    await settle();
    p.go('background');
    cut(Object.assign(new Error('timeout'), { code: 'ECONNABORTED' }));
    await p.pass(3600000);
    ok(n === 1 && !r.done, 'while the app is out of sight nothing is tried and nothing is given up');
    p.go('active');
    await p.pass(1500);
    ok(n === 2 && r.value === 'there', 'back in front it is sent again at once');

    n = 0;
    const dead = watch(p.S.sendUntilThere((more) => { n += 1; more.onUploadProgress({ loaded: 100, total: 1000 }); return n === 1 ? new Promise((_res, rej) => { more.signal.addEventListener('abort', () => rej(new Error('canceled'))); }) : Promise.resolve('there'); }, FILE));
    await settle();
    p.go('background'); await p.pass(3600000); p.go('active');
    await p.pass(25000);
    ok(n === 1, 'a line that says nothing after the app was away is given half a minute');
    await p.pass(10000);
    ok(n === 2 && dead.value === 'there', '...then it is taken for dead, and the file is sent again');
    n = 0;
    const waiting = watch(p.S.sendUntilThere((more) => { n += 1; more.onUploadProgress({ loaded: 1000, total: 1000 }); return new Promise((_res, rej) => { more.signal.addEventListener('abort', () => rej(new Error('canceled'))); }); }, FILE));
    await p.pass(280000);
    ok(n === 1 && !waiting.done, 'all of it is out and the server saves it: it is left alone');
    await p.pass(20000);
    ok(waiting.error && waiting.error.code === 'ECONNABORTED' && n === 1, 'until the longest wait, which has its own words');
  }

  { // ── several files: one after another, and all handed over when an iPhone is put away ────────────────────────
    const { uploadEach } = loadEsm('src/utils/multiUpload.js');
    const p = phone('ios');
    const begun = []; const end = {};
    const all = watch(uploadEach([1, 2, 3, 4], (x) => { begun.push(x); return new Promise((res, rej) => { end[x] = { res, rej }; }); }, p.S.whenLeaving));
    await settle();
    ok(begun.join() === '1', 'in front: one after another');
    p.go('inactive'); await settle();
    ok(begun.join() === '1', 'a glance at the notices changes nothing');
    p.go('background'); await settle();
    ok(begun.join() === '1,2,3,4', 'the phone is put away: the system has every file');
    end[3].res(); end[2].rej(new Error('x')); end[4].res(); end[1].res();
    await settle();
    ok(all.value.ok.join() === '1,3,4' && all.value.failed.length === 1 && all.value.failed[0].item === 2 && p.listening() === 0, 'what went and what did not, in the order picked');
    ok(phone('android').S.whenLeaving === null, 'Android cannot send while it is away: nothing is handed over');
  }

  { // ── the screen stays on; a browser asks before the page is left ─────────────────────────────────────────────
    const p = phone('ios');
    const one = p.S.stayWhileSending(); const two = p.S.stayWhileSending();
    one(); one();
    ok(p.awake.join() === 'on sending-files', 'the screen does not go dark while a file is sent');
    two();
    ok(p.awake.join() === 'on sending-files,off sending-files', '...and may again after the last one');
    const w = phone('web');
    const done = w.S.stayWhileSending();
    const e = { prevented: false, preventDefault() { this.prevented = true; } };
    w.window.ears.beforeunload(e);
    ok(e.prevented && e.returnValue === '' && !w.awake.length, 'leaving the page while files are sent asks first');
    done();
    ok(!w.window.ears.beforeunload, '...and not after');
  }

  { // ── uploadFile and the Files screen use them ────────────────────────────────────────────────────────────────
    const api = read('src/utils/api.js');
    const up = api.slice(api.indexOf('uploadFile: async (projectId, formData, file, onSent)'), api.indexOf('deleteFile: async (projectId, fileId)'));
    ok(/if \(isWeb\) \{\s*response = await post\(/.test(up) && /sendUntilThere\(\(more\) => post\(\{ requestId, \.\.\.adapter, \.\.\.more \}\)/.test(up), 'a browser sends once, as before; a phone until it is there, as one request');
    ok(up.indexOf("formData.append('upload_id'") < up.indexOf('sendUntilThere') && (up.match(/formData\.append\(/g) || []).length === 1, 'every try carries the one upload id');
    ok(/finally \{\s*done\(\);/.test(up), 'the screen may go dark again however it ended');
    const files = read('app/projects/[id]/files.jsx');
    ok(/\}, whenLeaving\);/.test(files) && /const uploading = preparing \|\| !!\(here && here\.files\);/.test(files), 'the Files screen hands over, and knows of an upload begun before it was opened');
    const pkg = JSON.parse(read('package.json'));
    ok(pkg.dependencies['expo-file-system'] && pkg.dependencies['expo-modules-core'] && !pkg.dependencies['expo-keep-awake'], 'no module was added: an over-the-air update carries all of it');
  }

  { // ── what this phone is sending ──────────────────────────────────────────────────────────────────────────────
    const S = loadEsm('src/utils/setSending.js');
    let told = 0; const off = S.watchSending(() => { told += 1; });
    const a = { name: 'A.pdf', size: 1000 }; const b = { name: 'B.pdf', size: 3000 };
    const up = S.showSending('p', [a, b]);
    ok(S.sendingHere('p').now === 1 && S.sendingHere('p').files === 2 && S.sendingHere('p').pct === 0 && S.sendingHere('q') === null, 'known at once, for this job only');
    up.sent(a, 500);
    const same = S.sendingHere('p'); const calls = told;
    up.sent(a, 501);
    ok(same.pct === 12 && S.sendingHere('p') === same && told === calls, 'percent of the bytes of all of them; the same answer draws nothing again');
    up.there(a); up.sent(b, 0, true);
    ok(S.sendingHere('p').now === 2 && S.sendingHere('p').landed === 1 && S.sendingHere('p').again && S.sendingHere('p').pct === 25, 'the second one, and it goes again');
    up.lost(b); up.end();
    ok(!S.sendingHere('p').files && S.sendingHere('p').lost.join() === 'B.pdf', 'what was left behind is remembered');
    S.forgetLost('p');
    ok(S.sendingHere('p') === null, 'until the server says it');
    const again = S.showSending('p', [b]); again.there(b); S.forgetLost('p');
    ok(S.sendingHere('p').files === 1, 'a file on its way is not forgotten');
    again.end(); off();
    ok(S.sendingHere('p') === null, 'all there: nothing is said');
  }

  console.log(`\n${pass} passed, ${fail} failed`);
  real(() => process.exit(fail ? 1 : 0), 0);
})().catch((e) => { console.log(`  FAIL  ${e.stack}`); process.exit(1); });
