import { planToolsAPI } from '../utils/api';
import { openingPlan } from './modelViewerPlans';
import { makeStage } from './modelViewerStage';

/**
 * NOBODY WAITS FOR THE BUILDING. Once the page has settled and there IS a building to open, what the first picture needs comes
 * down quietly: the 3D library, the model file, and the drawing of the floor it opens on. A tap then finds them here.
 *
 *   warmBuilding({ url, bytes, plans })  fetch them ahead. Never on a phone told to save data or on a very slow line.
 *   takeEarly(url, onProgress)           what was fetched ahead for this address, once; null when nothing was
 *   takeStage()                          the drawing surface with its paints ready (modelViewerStage.js), once; null when there is none
 *   loadThree()                          the 3D library: the one door to it (modelViewerThree.js)
 *
 * What was fetched ahead is held for KEEP_MS and handed over once, so a big file does not sit in memory for the whole day; the
 * browser keeps its own copy anyway (the addresses name exactly what is in them).
 */
const KEEP_MS = 5 * 60 * 1000;
let three = null;
const opened = new Set();                // addresses a viewer asked for before the quiet fetch began
const early = new Map();                 // address -> { promise, seen, tell, at }

export function loadThree() {
  if (!three) { three = import('./modelViewerThree'); three.catch(() => { three = null; }); }
  return three;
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
