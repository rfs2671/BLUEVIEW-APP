import { planToolsAPI } from './api';
import { onReading } from './readingWatch';
import { isDeckQuestion, isWallQuestion, mergeDeck, mergeWalls, nextToAnswer } from './planQuestions';

/**
 * THE QUESTIONS, ASKED FOR BEFORE THEY ARE OPENED. Takeoff & Model asks for the tag questions as it opens, for the slab
 * questions when its questions box is there (the box needs both) and, once that box has something to answer, for the wall
 * list and the first picture. The questions screen then opens on what is already here instead of starting from nothing.
 *
 * ONE PERSON, ONE JOB, TWO MINUTES. What is held is for one account and one project, and is thrown away after FRESH_MS,
 * as soon as an answer is given, or when any list failed: then the server is asked again. The server also checks every
 * answer it is sent.
 *
 * NOT ACROSS A READING. Questions asked for before the drawings were read are about the old drawings: a reading that
 * starts or ends throws them away (readingWatch), pictures included.
 */
export const FRESH_MS = 2 * 60 * 1000;
let held = null;                    // { who, projectId, at, spot, deck, walls, lists, pictures }

const fresh = (who, projectId) => !!held && held.who === who && held.projectId === projectId && Date.now() - held.at < FRESH_MS;

/** Which picture this is: the question, the walls it was drawn with (geometry_hash) and the slab notes it shows (evidence). */
export const pictureKey = (q) => `${q.group_id}/${q.spot_id}/${q.geometry_hash || ''}/${q.evidence || ''}`;

/** The one picture a question opens with. A slab question's is the note it was read from, never the wall drawing. */
export function askPicture(projectId, q) {
  if (isWallQuestion(q)) return planToolsAPI.wallCrop(projectId, q.id);
  if (isDeckQuestion(q)) {
    const p = q.pictures && q.pictures[0];
    return p ? planToolsAPI.deckCrop(projectId, q.id, p.part, p.n, p.k) : Promise.reject(new Error('no slab picture'));
  }
  return planToolsAPI.spotCrop(projectId, q.group_id, q.spot_id);
}

const part = (name, ask) => {
  const mine = held;
  if (!mine[name]) {
    mine[name] = ask();
    mine[name].catch(() => { if (held === mine) held = null; });      // a failed one is asked again
  }
  return mine[name];
};

/** The tag questions: the request in flight or just answered, or a new one. */
export function spotAhead(who, projectId) {
  if (!fresh(who, projectId)) held = { who, projectId, at: Date.now(), pictures: new Map() };
  return part('spot', () => planToolsAPI.spotQuestions(projectId));
}

/** What the questions box needs: the tag questions and the slab questions, at the same time. */
export function boxAhead(who, projectId) {
  const spot = spotAhead(who, projectId);
  return { spot, deck: part('deck', () => planToolsAPI.deckQuestions(projectId)) };
}

/**
 * All three lists at the same time. { spot, all }: `all` waits for every one. The drawings could not be read (503), or
 * nobody answered: the slab list is missing and `all` fails, never a partial list. Another refusal of it, or a wall list
 * that failed, is left out.
 */
export function listsAhead(who, projectId) {
  const { spot, deck } = boxAhead(who, projectId);
  const walls = part('walls', () => planToolsAPI.wallQuestions(projectId));
  if (!held.lists) {
    const slabs = deck.catch((e) => {
      const status = e && e.response && e.response.status;
      if (!status || status === 503) throw e;
      return null;
    });
    held.lists = Promise.all([spot, slabs, walls.catch(() => null)]).then(([s, d, w]) => mergeWalls(mergeDeck(s, d), w));
    held.lists.catch(() => null);
  }
  return { spot, all: held.lists };
}

/** The first picture as well: the tag questions come first, so it does not wait for the other lists when one of them is open. */
export async function openAhead(who, projectId) {
  try {
    const { spot, all } = listsAhead(who, projectId);
    const mine = held;
    const open = ((await spot) || {}).questions || [];
    let q = open.find((x) => !x.answer);
    if (!q) { const qs = ((await all) || {}).questions || []; q = qs[nextToAnswer(qs, 0)]; }
    if (!q || held !== mine || mine.pictures.size) return;
    const p = askPicture(projectId, q);
    mine.pictures.set(pictureKey(q), p);
    p.catch(() => mine.pictures.delete(pictureKey(q)));
  } catch (_e) { /* the questions screen asks for itself and says so if it cannot */ }
}

export const pictureAhead = (who, projectId, key) => (fresh(who, projectId) ? held.pictures.get(key) : undefined);

export function forgetAhead() { held = null; }
onReading((projectId) => { if (held && held.projectId === projectId) held = null; });

// ── answers on their way ─────────────────────────────────────────────────────
// Every answer goes through sendAnswer, so that the page before this one (Takeoff & Model) can tell that something was
// answered, wait until it is in, and say so when it was not saved after the person had already left the questions.
let sent = 0;
let waiting = 0;
let latest = Promise.resolve(true);

/** Send one answer. What was fetched ahead does not know it, so it is thrown away now and again when the answer is in. */
export function sendAnswer(ask) {
  sent += 1;
  waiting += 1;
  forgetAhead();
  const p = ask();
  latest = p.then(() => true, () => false).then((ok) => { waiting -= 1; forgetAhead(); return ok; });
  return p;
}
export const answersSent = () => sent;
export const answersWaiting = () => waiting > 0;
/** True when the last answer was saved, false when it was not; waits for it, never fails. */
export const answersIn = () => latest;
