/**
 * A STALLED PHOTO UPLOAD IS ABANDONED AND RETRIED.
 *
 * Field case: an Android phone held POST /logbook-photo open for 143 s with
 * ~50 KB sent while the axios `timeout` was 60 s. A fake clock and a fake
 * apiClient.post that never progresses stand in for the dead radio.
 *
 * SOURCE UNDER TEST: src/utils/logbookDrafts.js, or the file named by
 * LOGBOOK_DRAFTS_SRC (the control run points it at origin/main's copy).
 */
const fs = require('fs');
const path = require('path');

const FRONTEND = path.resolve(__dirname, '..', '..');
const srcPath = process.env.LOGBOOK_DRAFTS_SRC
  || path.join(FRONTEND, 'src', 'utils', 'logbookDrafts.js');
const draftsSrc = fs.readFileSync(srcPath, 'utf8').replace(/\r\n/g, '\n');
const queueSrc = fs.readFileSync(
  path.join(FRONTEND, 'src', 'utils', 'filedPhotoQueue.js'), 'utf8').replace(/\r\n/g, '\n');
const offlineSrc = fs.readFileSync(
  path.join(FRONTEND, 'src', 'utils', 'offlineState.js'), 'utf8').replace(/\r\n/g, '\n');

let passed = 0; let failed = 0;
const ok = (c, m) => { if (c) { passed += 1; console.log(`  PASS  ${m}`); } else { failed += 1; console.log(`  FAIL  ${m}`); } };
const section = (t) => console.log(`\n== ${t}`);

const strip = (src) => src
  .replace(/^import[\s\S]*?;\s*$/gm, '')
  .replace(/^export (async function|function|const|class) /gm, '$1 ');

// ---- fake clock -----------------------------------------------------------
function makeClock() {
  let now = 0; let seq = 0; const timers = new Map();
  return {
    now: () => now,
    setTimeout: (fn, ms) => { seq += 1; timers.set(seq, { at: now + ms, fn }); return seq; },
    clearTimeout: (id) => { timers.delete(id); },
    async advance(ms) {
      const end = now + ms;
      for (;;) {
        await new Promise((r) => setImmediate(r));
        const due = [...timers.entries()].filter(([, t]) => t.at <= end)
          .sort((a, b) => a[1].at - b[1].at)[0];
        if (!due) break;
        timers.delete(due[0]); now = due[1].at; due[1].fn();
      }
      now = end;
      await new Promise((r) => setImmediate(r));
    },
  };
}

const isOfflineError = new Function(`${strip(offlineSrc).replace(/^import[^\n]*\n/gm, '')}; return isOfflineError;`)();
const shouldQueueError = new Function('isOfflineError', `${
  queueSrc.slice(queueSrc.indexOf('export function shouldQueueError'))
    .replace(/^export /, '').split(/\n}\n/)[0]}\n}\n return shouldQueueError;`)(isOfflineError);

function load(postImpl) {
  const clock = makeClock();
  const posts = [];
  const env = {
    AsyncStorage: { getItem: async () => null, setItem: async () => {} },
    Platform: { OS: 'android' },
    FileSystem: { documentDirectory: 'file:///d/', getInfoAsync: async () => ({ exists: true }),
      makeDirectoryAsync: async () => {}, copyAsync: async () => {} },
    apiClient: { post: (url, form, cfg) => { posts.push({ url, cfg, at: clock.now() }); return postImpl(url, form, cfg, clock); } },
    isOfflineError,
    FormData: class { constructor() { this.p = {}; } append(k, v) { this.p[k] = v; } },
    fetch: async () => ({ blob: async () => 'B' }),
    stampDraftOwner: (x) => x,
    setTimeout: clock.setTimeout, clearTimeout: clock.clearTimeout,
  };
  const mod = new Function('__env', `
    const { AsyncStorage, Platform, FileSystem, apiClient, isOfflineError, FormData, fetch,
      stampDraftOwner, setTimeout, clearTimeout } = __env;
    ${strip(draftsSrc)}
    return { uploadCapturePhoto, appendPhotoToFiledLog, uploadPendingActivityPhotos };
  `)(env);
  return { ...mod, posts, clock };
}

const CAP = { projectId: 'p1', photoId: 'ph1', uri: 'file:///a.jpg' };
const settle = (p) => { const s = { done: false }; p.then((v) => { s.done = true; s.value = v; }, (e) => { s.done = true; s.err = e; }); return s; };

(async () => {
  section('1. A request that never progresses is abandoned inside the stall window');
  {
    let signal = null;
    const t = load((u, f, cfg) => { signal = cfg.signal; return new Promise(() => {}); });
    const s = settle(t.uploadCapturePhoto(CAP));
    await t.clock.advance(19000);
    ok(!s.done, 'still waiting at 19 s (inside the window)');
    await t.clock.advance(2000);
    ok(s.done && s.err, 'rejected by 21 s -- not 60 s, not 143 s');
    ok(s.err && s.err.stalled === true && s.err.code === 'ECONNABORTED' && !s.err.response,
      'error is the stall error: ECONNABORTED, no response');
    ok(signal && signal.aborted === true, 'the in-flight request was aborted via its AbortSignal');
    ok(isOfflineError(s.err) && shouldQueueError(s.err),
      'both retry paths classify it as retry-later (offline + queueable)');
  }

  section('2. Progress keeps an upload alive; the hard cap still ends it');
  {
    const t = load((u, f, cfg, clock) => new Promise((res) => {
      let sent = 0;
      const tick = () => { sent += 10; (cfg.onUploadProgress || (() => {}))({ loaded: sent, total: 1000 });
        if (sent >= 1000) res({ data: { original_r2_key: 'k1' } }); else clock.setTimeout(tick, 10000); };
      clock.setTimeout(tick, 10000);
    }));
    const s = settle(t.uploadCapturePhoto(CAP));
    await t.clock.advance(1_000_000);
    ok(s.done && s.err && /hard cap/.test(s.err.message), 'trickling upload is cut at the hard cap');
    ok(s.err && s.err.stalled, 'and reported as stalled/retryable');
  }
  {
    const t = load((u, f, cfg, clock) => new Promise((res) => {
      clock.setTimeout(() => (cfg.onUploadProgress || (() => {}))({ loaded: 5, total: 10 }), 15000);
      clock.setTimeout(() => (cfg.onUploadProgress || (() => {}))({ loaded: 10, total: 10 }), 30000);
      clock.setTimeout(() => res({ data: { original_r2_key: 'k2' } }), 60000);
    }));
    const s = settle(t.uploadCapturePhoto(CAP));
    await t.clock.advance(61000);
    ok(s.done && s.value === 'k2', 'a slow-but-moving upload (15 s gaps) is NOT aborted, and the server answer after full send is waited for');
  }
  {
    const t = load((u, f, cfg, clock) => new Promise(() => {
      clock.setTimeout(() => (cfg.onUploadProgress || (() => {}))({ loaded: 10, total: 10 }), 1000);
    }));
    const s = settle(t.uploadCapturePhoto(CAP));
    await t.clock.advance(44000);
    ok(!s.done, 'fully sent, awaiting server: still waiting at 45 s since send');
    await t.clock.advance(3000);
    ok(s.done && s.err && s.err.stalled, 'fully sent but no answer: abandoned after the response wait');
  }

  section('3. An adapter that honours the signal still yields OUR error');
  {
    const t = load((u, f, cfg) => new Promise((_, rej) => {
      (cfg.signal || { addEventListener() {} }).addEventListener('abort', () => rej(Object.assign(new Error('canceled'), { __CANCEL__: true })));
    }));
    const s = settle(t.uploadCapturePhoto(CAP));
    await t.clock.advance(21000);
    ok(s.done && s.err && s.err.stalled === true && s.err.code === 'ECONNABORTED', 'axios-style Cancel is replaced by the stall error');
  }

  section('4. The draft drain keeps a stalled photo and retries it next pass');
  {
    let mode = 'hang'; const sent = [];
    const t = load((u, f) => {
      sent.push(f.p.photo_id);
      if (mode === 'hang') return new Promise(() => {});
      return Promise.resolve({ data: { original_r2_key: `k/${f.p.photo_id}` } });
    });
    const acts = [{ activity_id: 'a1', photos: [
      { id: 'x1', uri: 'file:///1.jpg' }, { id: 'x2', uri: 'file:///2.jpg' }] }];
    const s = settle(t.uploadPendingActivityPhotos('p1', acts, 'lb1'));
    await t.clock.advance(21000);
    ok(s.done && s.value, 'the drain RETURNS after the stall (it does not hang the save)');
    const r = s.value || { activities: [{ photos: [] }] };
    const ph = r.activities[0].photos;
    ok(r.uploaded === 0 && r.remaining === 2 && r.offline === true, 'nothing lost: 2 remaining, flagged offline');
    ok(ph.every((p) => p.upload_pending && !p.upload_rejected && p.uri && !p.original_r2_key),
      'both photos keep their local uri + upload_pending and are NOT marked rejected');
    mode = 'ok';
    const s2 = settle(t.uploadPendingActivityPhotos('p1', r.activities, 'lb1'));
    await t.clock.advance(1000);
    ok(s2.done && s2.value && s2.value.uploaded === 2 && s2.value.remaining === 0, 'the next drain uploads both');
    ok(s2.value && s2.value.activities[0].photos.every((p) => p.original_r2_key && !p.upload_pending), 'rows now carry their keys');
  }

  section('5. The filed-log append route has the same watchdog');
  {
    const t = load(() => new Promise(() => {}));
    const s = settle(t.appendPhotoToFiledLog({ logbookId: 'lb1', activityId: 'a1', photoId: 'ph1', uri: 'file:///a.jpg' }));
    await t.clock.advance(21000);
    ok(s.done && s.err && s.err.stalled === true, 'append is abandoned at the stall window');
    ok(s.err && shouldQueueError(s.err), 'filedPhotoQueue.shouldQueueError keeps it queued');
  }

  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
  console.log('ALL PASSED');
})().catch((e) => { console.error(e); process.exit(1); });
