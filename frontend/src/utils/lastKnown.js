import AsyncStorage from '@react-native-async-storage/async-storage';
import { readNowJson } from './readNow';

/**
 * WHAT A SCREEN SHOWED LAST TIME, kept on the device so the next visit opens on it at once while the server is asked.
 *
 * AN OLD ANSWER IS NEVER SHOWN AS A CURRENT ONE. What is read here comes with the time it was fetched, and a part that
 * shows it carries `asOf` until the server has answered (freshLine below says so on the screen, and says it when
 * something changed). A refusal from the server deletes it.
 *
 * ONE PERSON'S ANSWERS ARE ONE PERSON'S. The key holds the account's id, and clearAuth / expireSession (utils/api.js)
 * delete all of them when somebody signs out.
 *
 * SMALL ON PURPOSE. A browser gives the app about 5 MB for everything, the unsent logs included: an answer over
 * MAX_ONE is not kept, and only the last MAX_KEPT are. If the device has no room, nothing is kept and nothing breaks.
 */
const PREFIX = 'bv_last:';
const INDEX = 'bv_last_index';
export const MAX_ONE = 400 * 1024;
export const MAX_KEPT = 20;

export const lastKey = (who, projectId, part) => (who && projectId ? `${PREFIX}${who}:${projectId}:${part}` : null);

let turn = Promise.resolve();       // one write at a time: the list of what is kept is read and written back
const inTurn = (fn) => { turn = turn.then(fn, fn); return turn; };

async function keptKeys() {
  try { const l = JSON.parse(await AsyncStorage.getItem(INDEX)); return Array.isArray(l) ? l : []; } catch (_e) { return []; }
}

const whole = (kept) => (kept && kept.data != null && Number(kept.at) > 0 ? { data: kept.data, at: Number(kept.at) } : null);

/** { data, at } of the last visit, or null. */
export async function readLast(key) {
  if (!key) return null;
  try { return whole(JSON.parse(await AsyncStorage.getItem(key))); } catch (_e) { return null; }
}

/** The same, before the first drawing, where the device can answer at once (the web); else null and readLast is waited for. */
export const peekLast = (key) => whole(readNowJson(key));

export function keepLast(key, data, at = Date.now()) {
  if (!key || data == null) return Promise.resolve();
  return inTurn(async () => {
    let text = '';
    try { text = JSON.stringify({ at, data }); } catch (_e) { return; }
    const list = (await keptKeys()).filter((k) => k !== key);
    try {
      if (text.length > MAX_ONE) { await AsyncStorage.removeItem(key); await AsyncStorage.setItem(INDEX, JSON.stringify(list)); return; }
      list.push(key);
      while (list.length > MAX_KEPT) await AsyncStorage.removeItem(list.shift());
      await AsyncStorage.setItem(INDEX, JSON.stringify(list));
      await AsyncStorage.setItem(key, text);
    } catch (_e) {
      // No room: what is unsent matters more than a quick start. Give all of it back.
      await wipe();
    }
  });
}

export function dropLast(key) {
  if (!key) return Promise.resolve();
  return inTurn(async () => { try { await AsyncStorage.removeItem(key); } catch (_e) { /* nothing kept, nothing shown */ } });
}

async function wipe() {
  try {
    const all = await AsyncStorage.getAllKeys();
    for (const k of all.filter((x) => x.startsWith(PREFIX) || x === INDEX)) await AsyncStorage.removeItem(k);
  } catch (_e) { /* best effort */ }
}
export const wipeLast = () => inTurn(wipe);

// ── what a part of a screen holds ────────────────────────────────────────────
// { loadState, data, raw, asOf?, checkFailed?, changed?, checked? }
//   asOf         this is from an earlier visit, fetched then (ms)
//   checkFailed  'offline' | 'failed': it could not be checked against the server
//   changed      the server's answer was different from what was on the screen
//   checked      it was on the screen from an earlier visit and the server has answered since

// The time an answer was put together is not a change in it.
const compared = (raw) => {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return JSON.stringify(raw);
  const { computed_at: _a, made_at: _b, built_at: _c, ...rest } = raw;
  return JSON.stringify(rest);
};

/** The last visit's answer, while the server is being asked. Never over an answer the server already gave. */
export function showLast(prev, last, shape = (x) => x) {
  if (!last || (prev && prev.loadState === 'ok' && prev.data != null)) return prev;
  return { loadState: 'ok', data: shape(last.data), raw: last.data, asOf: last.at };
}

/** The server's answer. The same answer keeps the object that is on show, so nothing on the screen is drawn twice. */
export function showFresh(prev, raw, shape = (x) => x) {
  const old = !!(prev && prev.asOf);
  const same = !!(prev && prev.loadState === 'ok' && prev.raw != null) && JSON.stringify(prev.raw) === JSON.stringify(raw);
  const next = { loadState: 'ok', data: same ? prev.data : shape(raw), raw };
  if (old || (prev && prev.checked)) next.checked = true;
  if ((old && compared(prev.raw) !== compared(raw)) || (prev && prev.changed)) next.changed = true;
  return next;
}

/** The server could not be asked: what is on show stays, with its date and the reason. Refused or gone: it goes. */
export function showFailed(prev, state, now = Date.now()) {
  if ((state === 'offline' || state === 'failed') && prev && prev.loadState === 'ok' && prev.raw != null) {
    return { ...prev, asOf: prev.asOf || now, checkFailed: state };
  }
  return { loadState: state, data: null };
}

/**
 * The one line that says how fresh the screen is, or null when everything came from the server just now.
 * parts: [[name, part], ...]; when: ms -> 'on Dec 18' | 'earlier today'.
 */
export function freshLine(parts, when) {
  const old = parts.filter(([, p]) => p && p.asOf);
  if (old.length) {
    const since = when(Math.min(...old.map(([, p]) => p.asOf)));
    const bad = old.map(([, p]) => p.checkFailed).find(Boolean);
    if (bad) {
      return { kind: 'unchecked', text: bad === 'offline'
        ? `You are offline. This is what you saw ${since}. It may have changed.`
        : `We could not check for changes. This is what you saw ${since}.` };
    }
    return { kind: 'checking', text: `This is what you saw ${since}. Checking for changes...` };
  }
  const changed = parts.filter(([, p]) => p && p.changed).map(([name]) => name);
  if (changed.length) return { kind: 'changed', text: `Changed since your last visit: ${changed.join(', ')}.` };
  if (parts.some(([, p]) => p && p.checked)) return { kind: 'same', text: 'Checked just now. Nothing has changed.' };
  return null;
}
