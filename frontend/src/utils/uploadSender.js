import { AppState, Platform } from 'react-native';
import * as FileSystem from 'expo-file-system/legacy';
import { requireOptionalNativeModule } from 'expo-modules-core';

/**
 * AN UPLOAD THAT OUTLIVES A DROPPED LINE AND A PUT-AWAY PHONE (dropboxAPI.uploadFile).
 *
 * iPhone: the system sends the file itself, from the disk (a background URLSession), so it goes on while the app is
 * out of sight. Its answer is read when the app is back. Closing the app from the app list ends it.
 * Android: expo-file-system has no such thing (`sessionType` is ignored there), so the request stays the app's own, which
 * reads from the disk already. The system stops it some time after the app is left.
 * Both: a file that did not finish is sent again once the app is in front, under the same upload id, five times at most.
 * No new native module: expo-file-system and expo-keep-awake (a part of `expo`) are in the installed app.
 */

/** The pause before each time a file is sent again: so many, and then it is given up. */
export const WAITS = [3000, 10000, 30000, 60000];
const TICK = 5000;
/** No byte went out for this long with the app in front: the line is dead. Less on Android after the app was left. */
const SILENT_MS = 90000;
const SILENT_AFTER_LEAVING_MS = 30000;

const front = () => AppState.currentState !== 'background';
const pause = (ms) => new Promise((r) => { setTimeout(r, ms); });
const inFront = () => (front() ? Promise.resolve() : new Promise((r) => {
  const sub = AppState.addEventListener('change', (s) => { if (s === 'active') { sub.remove(); r(); } });
}));

/** On an iPhone every file that waits its turn is handed to the system when the app is left: after that nothing can start. */
export const whenLeaving = Platform.OS === 'ios' ? (fn) => {
  const sub = AppState.addEventListener('change', (s) => { if (s === 'background') fn(); });
  return () => sub.remove();
} : null;

let staying = 0;
const ask = (e) => { e.preventDefault(); e.returnValue = ''; return ''; };
/** While a file is sent the screen does not go dark by itself; in a browser, leaving the page asks first. Returns the end of it. */
export function stayWhileSending() {
  const turn = (on) => {
    if (Platform.OS === 'web') {
      if (typeof window !== 'undefined' && window.addEventListener) window[on ? 'addEventListener' : 'removeEventListener']('beforeunload', ask);
      return;
    }
    try {
      const awake = requireOptionalNativeModule('ExpoKeepAwake');
      const done = awake && awake[on ? 'activate' : 'deactivate']('sending-files');
      if (done && done.catch) done.catch(() => {});
    } catch (_e) { /* the screen may go dark: the file is sent again */ }
  };
  staying += 1;
  if (staying === 1) turn(true);
  let over = false;
  return () => {
    if (over) return;
    over = true;
    staying -= 1;
    if (!staying) turn(false);
  };
}

// ── iPhone: the system sends it ─────────────────────────────────────────────

const turns = new Map();
/** One at a time under one name: the system's copy of what is sent is kept by the file's name. */
async function oneOfAName(name, run) {
  const before = turns.get(name) || Promise.resolve();
  const mine = before.then(run);
  const kept = mine.catch(() => {});
  turns.set(name, kept);
  try { return await mine; } finally { if (turns.get(name) === kept) turns.delete(name); }
}

let copies = 0;
/** An axios adapter: the same request, answers and errors as the app's own, sent by the system. `plain`: the app's own way, when the file cannot be laid out for it. */
export const sentBySystem = (plain) => async (config) => {
  const parts = config.data.getParts();
  const file = parts.find((p) => p.uri);
  // The name goes out as the file is called on the disk, and the picker's copy is called by a number.
  const name = String(file.name || 'file.pdf').replace(/[/\\\r\n]/g, '_').replace(/"/g, "'");
  return oneOfAName(name, async () => {
    copies += 1;
    const dir = `${FileSystem.cacheDirectory}to-send/${Date.now().toString(36)}-${copies}/`;
    const clean = (uri) => FileSystem.deleteAsync(uri, { idempotent: true }).catch(() => {});
    const from = `${dir}${encodeURIComponent(name)}`;
    try {
      try {
        await FileSystem.makeDirectoryAsync(dir, { intermediates: true });
        await FileSystem.copyAsync({ from: file.uri, to: from });
      } catch (_e) {
        return await plain(config);
      }
      const headers = {};
      Object.keys(config.headers || {}).forEach((k) => {
        if (k.toLowerCase() !== 'content-type' && config.headers[k] != null) headers[k] = String(config.headers[k]);
      });
      const task = FileSystem.createUploadTask(`${config.baseURL}${config.url}`, from, {
        httpMethod: 'POST',
        sessionType: FileSystem.FileSystemSessionType.BACKGROUND,
        uploadType: FileSystem.FileSystemUploadType.MULTIPART,
        fieldName: file.fieldName,
        mimeType: file.type || 'application/pdf',
        parameters: Object.fromEntries(parts.filter((p) => p.string != null).map((p) => [p.fieldName, p.string])),
        headers,
      }, (p) => { if (config.onUploadProgress) config.onUploadProgress({ loaded: p.totalBytesSent, total: p.totalBytesExpectedToSend }); });
      const stop = () => { task.cancelAsync().catch(() => {}); };
      const broke = (more) => Object.assign(new Error('Network Error'), { isAxiosError: true, code: 'ERR_NETWORK', config, ...more });
      if (config.signal && config.signal.aborted) throw broke();
      if (config.signal) config.signal.addEventListener('abort', stop);
      let got;
      try {
        got = await task.uploadAsync();
      } catch (cause) {
        throw broke({ cause });
      } finally {
        if (config.signal) config.signal.removeEventListener('abort', stop);
      }
      if (!got || !got.status) throw broke();
      const low = {};
      Object.keys(got.headers || {}).forEach((k) => { low[k.toLowerCase()] = got.headers[k]; });
      const response = { data: got.body, status: got.status, statusText: '', headers: low, config, request: null };
      if (got.status >= 200 && got.status < 300) return response;
      throw Object.assign(new Error(`Request failed with status code ${got.status}`), { isAxiosError: true, config, response });
    } finally {
      clean(dir);
      clean(`${FileSystem.cacheDirectory}uploads/${encodeURIComponent(name)}`);      // the system's copy
    }
  });
};

// ── sent again until it is there ────────────────────────────────────────────

/** Is this the line's fault, or the host's while our server starts, and no answer of our server about the file. */
function mayGoAgain(e, { left, slow }, tries) {
  const r = e && e.response;
  if (r) {
    if (r.status === 409) return tries > 0;                  // the time before got there, and is being saved
    return [502, 503, 504].includes(r.status) && !(r.data && r.data.detail);
  }
  return slow || (e && e.code === 'ECONNABORTED') ? left : true;      // too slow a line stays too slow, unless the app was away
}

async function once(post, { size, wait, onSent }) {
  const ctl = new AbortController();
  const how = { left: !front(), slow: false };
  let silent = 0; let spent = 0; let sent = 0; let whole = Number(size) || 0;
  const tick = setInterval(() => {                           // only time in front counts: nothing is known of the rest
    if (!front()) return;
    silent += TICK; spent += TICK;
    if (spent >= wait) { how.slow = true; ctl.abort(); return; }
    if ((!whole || sent < whole) && silent >= (how.left && Platform.OS === 'android' ? SILENT_AFTER_LEAVING_MS : SILENT_MS)) ctl.abort();
  }, TICK);
  const app = AppState.addEventListener('change', (s) => { if (s === 'background') how.left = true; if (s === 'active') silent = 0; });
  try {
    return { got: await post({
      signal: ctl.signal,
      onUploadProgress: (e) => {
        const n = Number(e && e.loaded) || 0;
        if (n !== sent) silent = 0;
        sent = n;
        whole = Number(e && e.total) || whole;
        if (onSent) onSent(n, false);
      },
    }) };
  } catch (error) {
    return { error: how.slow && !error.response ? Object.assign(new Error('timeout'), { code: 'ECONNABORTED' }) : error, how };
  } finally {
    clearInterval(tick);
    app.remove();
  }
}

let line = Promise.resolve();
/** Files that go again go one after another: a weak line gets one of them there. */
const myTurn = async () => {
  const before = line;
  let done;
  line = new Promise((r) => { done = r; });
  await before;
  return done;
};

/**
 * `post(more)` sends it once. `uri`: where the picked file is. `onSent(bytes, again)`: again = the line dropped and it is sent anew.
 */
export async function sendUntilThere(post, { uri, size, wait, onSent }) {
  let free = null;
  for (let i = 0; ; i += 1) {
    const { got, error, how } = await once(post, { size, wait, onSent });
    if (free) free();
    if (!error) return got;
    if (i >= WAITS.length || !mayGoAgain(error, how, i)) throw error;
    if (onSent) onSent(0, true);
    await inFront();
    await pause(how.left ? 1000 : WAITS[i]);
    free = await myTurn();
    await inFront();
    const there = await FileSystem.getInfoAsync(uri).catch(() => null);
    if (!there || !there.exists) { free(); throw error; }      // the phone cleared it away: it has to be picked again
  }
}
