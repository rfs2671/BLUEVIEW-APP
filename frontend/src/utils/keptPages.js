import AsyncStorage from '@react-native-async-storage/async-storage';
import * as FileSystem from 'expo-file-system/legacy';
import { Platform } from 'react-native';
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
 * What is UNSENT is not a page and is not touched here. A screen that shows it makes it from the send queue each time it
 * opens, so a list that is removed here takes nothing unsent off the screen (orientationRows, checkins.jsx).
 *
 * THE PLANS SAVED FOR OFFLINE ARE NOT PAGES EITHER, and on the phone app a job's file list is a part of them: it is how a
 * plan is found with no signal, and the only record of which files on the phone are to be kept (docCache.sweepDocCache
 * deletes every file no list names). So there the lists stay when a session ends, and are shown to nobody but the same
 * person signed in again. ANOTHER person signing in takes the lists and the files away together: never the one without
 * the other. Signed out by a version that did not write down whose they were: they stay. A browser saves no plans, so
 * there the lists are pages like the rest.
 *
 * A GATE TABLET whose session ran out has not ended it (sessionSurvival): it keeps everything it holds.
 */
export const PAGES_OWNER_KEY = 'bv_pages_owner';
const JOBS = 'bv_projects_cache';
const JOB = 'bv_project:';
const LISTS = 'bv_doclist:';
const PREFIXES = [JOB, 'bv_checkins_today:', 'bv_checkins:', 'bv_worker:', 'bv_worker_osha:', 'bv_orientations:'];

const plansDir = () => (Platform.OS !== 'web' && FileSystem.documentDirectory ? `${FileSystem.documentDirectory}documents/` : null);
const isList = (k) => k.startsWith(LISTS);
const isPage = (k) => k === JOBS || PREFIXES.some((p) => k.startsWith(p)) || (isList(k) && !plansDir());

async function removeWhere(which) {
  let keys = [JOBS];
  try { keys = ((await AsyncStorage.getAllKeys()) || []).map(String).filter(which); } catch (_e) { /* the fixed one only */ }
  for (const k of keys) {
    try { await AsyncStorage.removeItem(k); } catch (_e) { /* best effort */ }
  }
}

const personOf = (owner) => String(owner || '').split('|')[0];

/** What is kept here is `owner`'s (null: nobody wrote it down) and becomes `next`'s. */
async function handOver(owner, next) {
  const saved = plansDir();
  if (saved && owner && personOf(owner) !== personOf(next)) {
    // The files first: stopped half way, whose they are is still written down and the next sign-in does it again.
    try { await FileSystem.deleteAsync(saved, { idempotent: true }); } catch (_e) { /* no list names them: the next sweep takes them */ }
    await removeWhere(isList);
  }
  await removeWhere(isPage);
  await AsyncStorage.setItem(PAGES_OWNER_KEY, next);
}

let turn = Promise.resolve();       // one at a time: whose they are is read, and then they are removed or claimed
const inTurn = (fn) => { turn = turn.then(fn, fn); return turn; };

/** The session is over: every kept page goes. Whose the saved plans are stays written down while they are here. Never throws. */
export const clearKeptPages = () => inTurn(() => removeWhere((k) => isPage(k) || (k === PAGES_OWNER_KEY && !plansDir())));

/** `token` is about to be this device's. Pages of anybody else go first; true when there may have been some. */
export const pagesFor = (token) => inTurn(async () => {
  const next = ownerOfToken(token);
  try {
    const now = await currentOwner();
    const owner = (await AsyncStorage.getItem(PAGES_OWNER_KEY)) || now;
    if (!next || owner === next || now === next) return false;
    await handOver(owner, next);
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

/**
 * Whose session it is right now. A screen takes it before it asks, and gives it to keepPage with what it put together
 * from the answers: that is a new object, and nothing on it says who asked.
 */
export const asking = () => { const a = {}; askers.set(a, currentOwner()); return a; };

async function may(data) {
  const me = await currentOwner();
  const known = !!data && typeof data === 'object' && askers.has(data);
  if (known && (await askers.get(data)) !== me) return false;
  // no name in the token: nobody to tell apart. No token at all: the session is over, and so are its pages.
  if (!me) return !!(await AsyncStorage.getItem('blueview_token').catch(() => null));
  try {
    const owner = await AsyncStorage.getItem(PAGES_OWNER_KEY);
    if (owner !== me) await handOver(owner, me);
  } catch (_e) { /* kept without an owner: shown only after the server was asked */ }
  return true;
}

/** May this answer be kept as a page? Not when it was asked for by somebody who is no longer the one signed in. */
export const mayKeep = (data) => inTurn(() => may(data));

/** Keep one page. `from`: the answer it was made of, or what asking() gave before it was asked for. */
export const keepPage = (key, value, from = value) => inTurn(async () => {
  try {
    if (!(await may(from))) return false;
    await AsyncStorage.setItem(key, JSON.stringify(value));
    return true;
  } catch (_e) { return false; }                // no room: the page on the screen is still right
});

/**
 * Change one kept list where it lies, for a screen that may be changing it from two places at once: `change` gets the list as
 * it is now, never as a screen read it a while ago. The same rule on whose it is, and one at a time with everything here.
 */
export const changePage = (key, change, from) => inTurn(async () => {
  try {
    if (!(await may(from))) return false;
    let list = null;
    const raw = await AsyncStorage.getItem(key);        // cannot be read: thrown, never taken for an empty list
    try { list = JSON.parse(raw); } catch (_e) { /* not a list any more: start again */ }
    if (!Array.isArray(list)) list = [];
    const next = change(list);
    if (next !== list) await AsyncStorage.setItem(key, JSON.stringify(next));
    return true;
  } catch (_e) { return false; }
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

/** One kept page, for when the server could not be asked; null when there is none, or it is somebody else's. */
export async function readPage(key) {
  try { return (await notAnothers()) ? JSON.parse(await AsyncStorage.getItem(key)) : null; } catch (_e) { return null; }
}
