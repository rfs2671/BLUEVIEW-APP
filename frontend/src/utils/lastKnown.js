import AsyncStorage from '@react-native-async-storage/async-storage';
import { readNowJson } from './readNow';
import { decodeJwtPayload } from './sessionSurvival';

/**
 * WHAT A SCREEN SHOWED LAST TIME, kept on the device so the next visit opens on it at once while the server is asked.
 *
 * AN OLD ANSWER IS NEVER SHOWN AS A CURRENT ONE. What is read here comes with the time it was fetched, and a part that
 * shows it carries `asOf` until the server has answered (freshLine below says so on the screen, and says it when
 * something changed). A refusal from the server deletes it.
 *
 * ONE PERSON'S ANSWERS ARE ONE PERSON'S. The key holds the account's id, and clearAuth / expireSession (utils/api.js)
 * delete all of them when somebody signs out. An answer that was still on its way then is not kept: only what belongs to
 * the person whose session is on the device is written.
 *
 * SMALL ON PURPOSE. A browser gives the app about 5 MB for everything, the unsent logs included: an answer over
 * MAX_ONE is not kept, and only the last MAX_KEPT are, never more than MAX_ALL together. If the device has no room,
 * nothing is kept and nothing breaks.
 */
const PREFIX = 'bv_last:';
const INDEX = 'bv_last_index';
export const MAX_ONE = 400 * 1024;
export const MAX_KEPT = 40;
export const MAX_ALL = 1.5 * 1024 * 1024;

export const lastKey = (who, projectId, part) => (who && projectId ? `${PREFIX}${who}:${projectId}:${part}` : null);

let turn = Promise.resolve();       // one write at a time: the list of what is kept is read and written back
const inTurn = (fn) => { turn = turn.then(fn, fn); return turn; };

// What is kept, oldest first: [[key, how long], ...]
async function keptList() {
  try { const l = JSON.parse(await AsyncStorage.getItem(INDEX)); return Array.isArray(l) ? l.filter(Array.isArray) : []; } catch (_e) { return []; }
}

// Is the person this key belongs to the one signed in on this device right now?
async function stillTheirs(key) {
  const payload = decodeJwtPayload(await AsyncStorage.getItem('blueview_token'));
  return !!(payload && payload.sub && key.startsWith(`${PREFIX}${payload.sub}:`));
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
    try {
      if (!(await stillTheirs(key))) return;
      const list = (await keptList()).filter(([k]) => k !== key);
      if (text.length > MAX_ONE) { await AsyncStorage.removeItem(key); await AsyncStorage.setItem(INDEX, JSON.stringify(list)); return; }
      list.push([key, text.length]);
      while (list.length > MAX_KEPT || list.reduce((s, [, n]) => s + n, 0) > MAX_ALL) await AsyncStorage.removeItem(list.shift()[0]);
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
  return inTurn(async () => {
    try {
      await AsyncStorage.removeItem(key);
      const list = await keptList();
      if (list.some(([k]) => k === key)) await AsyncStorage.setItem(INDEX, JSON.stringify(list.filter(([k]) => k !== key)));
    } catch (_e) { /* nothing kept, nothing shown */ }
  });
}

async function wipe() {
  try {
    const all = await AsyncStorage.getAllKeys();
    for (const k of all.filter((x) => x.startsWith(PREFIX) || x === INDEX)) await AsyncStorage.removeItem(k);
  } catch (_e) { /* best effort */ }
}
export const wipeLast = () => inTurn(wipe);

/** Everything the plan tools keep, of any job. */
export const PLAN_PARTS = ['job', 'model', 'clash', 'hatch', 'reading', 'takeoff', 'questions', 'questions-box', 'plans-looked-at', 'cover-plan-tools'];

/** This person may not open the plan tools (any more): no request of theirs will be refused, so nothing else drops these. */
export const dropPlanPages = (who) => inTurn(async () => {
  try {
    const list = await keptList();
    const gone = list.map(([k]) => k).filter((k) => k.startsWith(`${PREFIX}${who}:`) && PLAN_PARTS.some((p) => k.endsWith(`:${p}`)));
    for (const k of gone) await AsyncStorage.removeItem(k);
    if (gone.length) await AsyncStorage.setItem(INDEX, JSON.stringify(list.filter(([k]) => !gone.includes(k))));
  } catch (_e) { /* nothing kept, nothing shown */ }
});

// ── what a part of a screen holds ────────────────────────────────────────────
// { loadState, data, raw, asOf?, checkFailed?, again?, seen?, since?, changed?, checked? }
//   asOf         this is from an earlier visit, fetched then (ms)
//   checkFailed  'offline' | 'failed': it could not be checked against the server
//   again        it is on show and is being asked for once more
//   seen, since  what every later answer is compared with, and what that was: 'visit' (the last visit) or 'now' (what was
//                on the screen when it was asked again)
//   changed      the server's newest answer is different from `seen`
//   checked      the server has answered since `seen`

// The time an answer was put together is not a change in it; nor is what people said of its lines.
const compared = (raw) => {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return JSON.stringify(raw);
  const { computed_at: _a, made_at: _b, built_at: _c, answers: _d, answers_kept: _e, answers_unread: _f, ...rest } = raw;
  if (rest.preparing === true) { delete rest.preparing; rest.reason = null; }      // the building from before, sent once more
  if (rest.summary && rest.summary.answered_line) { const { answered_line: _g, ...sum } = rest.summary; rest.summary = sum; }
  return JSON.stringify(rest);
};

/** The last visit's answer, while the server is being asked. Never over an answer the server already gave. */
export function showLast(prev, last, shape = (x) => x) {
  if (!last || (prev && prev.loadState === 'ok' && prev.data != null)) return prev;
  return { loadState: 'ok', data: shape(last.data), raw: last.data, asOf: last.at, seen: compared(last.data), since: 'visit' };
}

/** What is on show is being asked for again (a reading finished, questions were answered). A change since the last visit stays named. */
export function showAgain(prev) {
  if (!prev || prev.asOf || prev.loadState !== 'ok' || prev.raw == null) return prev;
  return prev.changed ? { ...prev, again: true } : { ...prev, again: true, seen: compared(prev.raw), since: 'now' };
}

/** The server's answer. The same answer keeps the object that is on show, so nothing on the screen is drawn twice. */
export function showFresh(prev, raw, shape = (x) => x) {
  const same = !!(prev && prev.loadState === 'ok' && prev.raw != null) && JSON.stringify(prev.raw) === JSON.stringify(raw);
  const next = { loadState: 'ok', data: same ? prev.data : shape(raw), raw };
  if (prev && prev.seen != null) {
    Object.assign(next, { seen: prev.seen, since: prev.since, checked: true });
    if (compared(raw) !== prev.seen) next.changed = true;
  }
  return next;
}

/** The server could not be asked: what is on show stays, with its date and the reason. Refused or gone: it goes. */
export function showFailed(prev, state, now = Date.now()) {
  if ((state === 'offline' || state === 'failed') && prev && prev.loadState === 'ok' && prev.raw != null) {
    return { ...prev, again: false, asOf: prev.asOf || now, checkFailed: state };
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
  if (parts.some(([, p]) => p && p.again)) return { kind: 'checking', text: 'Checking for changes...' };
  const changed = (since) => parts.filter(([, p]) => p && p.changed && p.since === since).map(([name]) => name).join(', ');
  const [visit, now] = [changed('visit'), changed('now')];
  if (visit || now) {
    return { kind: 'changed', text: [visit && `Changed since your last visit: ${visit}.`, now && `Updated: ${now}.`].filter(Boolean).join(' ') };
  }
  if (parts.some(([, p]) => p && p.data && p.data.preparing)) return null;      // a newer one is on its way: "nothing has changed" would be said too early
  if (parts.some(([, p]) => p && p.checked)) return { kind: 'same', text: 'Checked just now. Nothing has changed.' };
  return null;
}
