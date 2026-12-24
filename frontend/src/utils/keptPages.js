import AsyncStorage from '@react-native-async-storage/async-storage';
import { ownerOfToken, currentOwner } from './accountQueues';
import { readNow } from './readNow';

/**
 * WHOSE PAGES ARE KEPT ON THIS DEVICE.
 *
 * Several screens keep what they showed last, so the next visit opens at once and a dead zone still has a list: the jobs,
 * one job, the check-ins, a worker, a job's files and orientations. They were kept under the job's id alone. A normal
 * sign-out removed some of them; a session that ran out, or somebody signing in over it, removed none, and the next
 * person was shown the last one's jobs before the server had said a word.
 *
 * ONE OWNER FOR ALL OF THEM (`sub|company_id`, the same owner a queued write has: see accountQueues).
 *   - a session that ends, in any way, removes them (api.js: clearAuth, expireSession);
 *   - somebody else signing in removes them (api.js: setToken);
 *   - an answer that comes back after that is not kept (mayKeep: whose request was it?);
 *   - they are read before the first drawing only when they are this person's (areMine).
 * What is UNSENT is not a page and is not touched here.
 *
 * A GATE TABLET whose session ran out has not ended it (sessionSurvival): it keeps everything it holds.
 */
export const PAGES_OWNER_KEY = 'bv_pages_owner';
const JOBS = 'bv_projects_cache';
const JOB = 'bv_project:';
const PREFIXES = [JOB, 'bv_checkins_today:', 'bv_checkins:', 'bv_worker:', 'bv_worker_osha:', 'bv_orientations:', 'bv_doclist:'];

const isPage = (k) => k === JOBS || PREFIXES.some((p) => k.startsWith(p));
const isJob = (k) => k === JOBS || k.startsWith(JOB);

async function removeWhere(which) {
  let keys = [JOBS];
  try { keys = ((await AsyncStorage.getAllKeys()) || []).map(String).filter(which); } catch (_e) { /* the fixed one only */ }
  for (const k of keys) {
    try { await AsyncStorage.removeItem(k); } catch (_e) { /* best effort */ }
  }
}

let turn = Promise.resolve();       // one at a time: whose they are is read, and then they are removed or claimed
const inTurn = (fn) => { turn = turn.then(fn, fn); return turn; };

/** The session is over: every kept page goes. Never throws. */
export const clearKeptPages = () => inTurn(() => removeWhere((k) => isPage(k) || k === PAGES_OWNER_KEY));

/** `token` is about to be this device's. Pages of anybody else go first; true when there may have been some. */
export const pagesFor = (token) => inTurn(async () => {
  const next = ownerOfToken(token);
  try {
    if (!next || (await AsyncStorage.getItem(PAGES_OWNER_KEY)) === next || (await currentOwner()) === next) return false;
    await removeWhere(isPage);
    await AsyncStorage.setItem(PAGES_OWNER_KEY, next);
  } catch (_e) { /* no owner on record: nothing is read before the server answers */ }
  return true;
});

// ── whose request brought this answer ────────────────────────────────────────
const askers = new WeakMap();
/** api.js says it for every answer: the owner of the token the request was sent with. */
export function noteAsker(data, token) {
  const who = ownerOfToken(token);
  if (!who || !data || typeof data !== 'object') return;
  askers.set(data, who);
  if (!Array.isArray(data)) Object.values(data).forEach((v) => { if (Array.isArray(v)) askers.set(v, who); });
}

/** May this answer be kept as a page? Not when it was asked for by somebody who is no longer the one signed in. */
export const mayKeep = (data) => inTurn(async () => {
  const me = await currentOwner();
  const asker = data && typeof data === 'object' ? askers.get(data) : null;
  if (asker && asker !== me) return false;
  if (!me) return true;                       // no name in the token: nobody to tell apart
  try {
    const owner = await AsyncStorage.getItem(PAGES_OWNER_KEY);
    if (owner === me) return true;
    // Kept by a version that did not write down whose they were: the jobs are read again right after this, so they go.
    // The file lists stay: they are what the plans saved for offline hang on.
    await removeWhere(owner ? isPage : isJob);
    await AsyncStorage.setItem(PAGES_OWNER_KEY, me);
  } catch (_e) { /* kept without an owner: shown only after the server was asked */ }
  return true;
});

/** Before the first drawing, on the web: are the kept pages this person's? */
export const areMine = () => {
  const me = ownerOfToken(readNow('blueview_token'));
  return !!me && readNow(PAGES_OWNER_KEY) === me;
};

/** When the server could not be asked: nobody else's. (Pages with no owner on record are from before there was one.) */
export const notAnothers = async () => {
  try {
    const owner = await AsyncStorage.getItem(PAGES_OWNER_KEY);
    return !owner || owner === (await currentOwner());
  } catch (_e) { return true; }
};
