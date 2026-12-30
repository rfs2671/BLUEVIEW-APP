import { planToolsAPI } from '../utils/api';
import { openingPlan } from './modelViewerPlans';
import { makeStage } from './modelViewerStage';

/**
 * NOBODY WAITS FOR THE BUILDING. Once the page has settled and there IS a building to open, what the first picture needs comes
 * down quietly: the 3D library, the model file, and the drawing of the floor it opens on. A tap then finds them here.
 *
 *   warmBuilding({ url, bytes, plans })  fetch them ahead. Never on a phone told to save data or on a very slow line.
 *   takeEarly(url, onProgress)           what was fetched ahead for this address, once; null when nothing was
 *   liveStage(stage, make)               that surface, or a new one when the phone took it back meanwhile
 *   takeStage()                          the drawing surface with its paints ready (modelViewerStage.js), once; null when there is none
 *   loadThree()                          the 3D library: the one door to it (modelViewerThree.js)
 *   loadThreeAgain()                     somebody tapped "Try again" while it was still on its way: it is asked for once more beside the one that hangs
 *
 * What was fetched ahead is held for KEEP_MS and handed over once, so a big file does not sit in memory for the whole day; the
 * browser keeps its own copy anyway (the addresses name exactly what is in them).
 */
const KEEP_MS = 5 * 60 * 1000;
let three = null;
let here = false;                        // the 3D library is in
let asked = [];                          // the page's own scripts when it was asked for: any other one still on the page is it, on its way
const opened = new Set();                // addresses a viewer asked for before the quiet fetch began
const early = new Map();                 // address -> { promise, seen, tell, at }

export function loadThree() {
  if (!three) {
    asked = scripts();
    three = import('./modelViewerThree');
    const mine = three;
    mine.then(() => { here = true; }, () => { if (three === mine) three = null; });
  }
  return three;
}
const scripts = () => (typeof document !== 'undefined' && document.head ? [...document.head.querySelectorAll('script[src]')] : []);

/**
 * A line that went dead in the middle leaves the library's file neither here nor failed, for minutes, and the browser gives every new try
 * for the same address that same dead one. So it is asked for under an address of its own ("?again="); when that one is in, the page's
 * loader, still waiting on the first script, is told its file has come, or that it failed.
 */
export function loadThreeAgain() {
  if (here || !three) return;
  for (const s of scripts()) {
    if (asked.includes(s) || s.dataset.again) continue;
    const next = document.createElement('script');
    next.dataset.again = '1';
    const say = (what) => () => { next.remove(); s.dispatchEvent(new Event(what)); };
    next.onload = say('load');
    next.onerror = say('error');
    next.src = `${s.src.split('?')[0]}?again=${Date.now()}`;
    document.head.appendChild(next);
  }
}

/** The drawing surface, made ready on a page where a building can be opened, and given back if nobody opens it. */
let stage = null; let stageT = 0; let wanted = false;
export function setStage(lib, make = makeStage) {
  if (!wanted || (stage && !stage.lost())) return;                       // opened already, or the page was left: nobody needs it
  try { stage = make(lib); } catch (_e) { stage = null; return; }      // no 3D here: the viewer says so when it is opened
  clearTimeout(stageT);
  stageT = setTimeout(dropStage, KEEP_MS);
}
export function dropStage() {
  wanted = false;
  opened.clear();                       // the page is left: the next visit is made ready again
  clearTimeout(stageT);
  const s = stage; stage = null;
  if (s) s.drop();
}
export function takeStage() {
  wanted = false;
  clearTimeout(stageT);
  const s = stage; stage = null;
  if (s && s.lost()) { s.drop(); return null; }
  return s;
}

/** The surface the building is about to be drawn on. One that the phone took back meanwhile stays white for ever: another one is made, or it throws. */
export function liveStage(s, make) {
  if (!s.lost()) return s;
  s.drop();
  const other = make();
  if (!other.lost()) return other;
  other.drop();
  throw new Error('webgl context lost');
}

/** Somebody who asked their phone to save data, or is on a very slow line, pays for the building only when they open it. */
export function mayFetchAhead(connection) {
  const c = connection || null;
  return !(c && (c.saveData || /(^|-)2g$/.test(String(c.effectiveType || ''))));
}

export function fetchEarly(url, get) {
  const e = { promise: null, seen: null, tell: null, timer: 0 };
  e.promise = get((ev) => { e.seen = ev; if (e.tell) e.tell(ev); });
  e.promise.catch(() => { if (early.get(url) === e) early.delete(url); });
  e.timer = setTimeout(() => { if (early.get(url) === e) early.delete(url); }, KEEP_MS);
  early.set(url, e);
  return e.promise;
}

export function takeEarly(url, onProgress) {
  const e = early.get(url);
  if (!e) { opened.add(url); return null; }        // the viewer fetches it itself: a quiet fetch that has not started yet must not fetch it again
  early.delete(url);
  clearTimeout(e.timer);
  if (onProgress) { e.tell = onProgress; if (e.seen) onProgress(e.seen); }
  return e.promise;
}

const idle = (f) => new Promise((r) => {
  const go = () => { f(); r(null); };
  if (typeof window !== 'undefined' && window.requestIdleCallback) window.requestIdleCallback(go, { timeout: 1500 }); else setTimeout(go, 60);
});

export function warmBuilding({ url, plans } = {}) {
  if (!url || early.has(url) || opened.has(url) || !mayFetchAhead(typeof navigator !== 'undefined' ? navigator.connection : null)) return Promise.resolve(null);
  wanted = true;
  const first = openingPlan(plans);
  const all = [loadThree().then((lib) => idle(() => setStage(lib))), fetchEarly(url, (tell) => planToolsAPI.modelFile(url, tell))];
  if (first && !early.has(first)) all.push(fetchEarly(first, () => planToolsAPI.floorPicture(first)));
  return Promise.all(all).catch(() => null);
}
