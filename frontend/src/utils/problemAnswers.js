import { coveredBy, everyPlace, filterClash, unreadFor } from './planTools';
import { HATCH_WORDS, WORDS, oneSaid, text } from './problemSaid';

export { CHOICES, normalizeSaid, toCheckWords } from './problemSaid';

/**
 * ANSWERING THE PROBLEMS TO CHECK. One tap says what a place is; the tap shows at once, is sent in its turn, and is kept on this device until the
 * server has it. An answered place leaves the open list for "Answered", where it stays and can be changed: no place is ever lost, and the counts say both
 * numbers. The app never says that a place is safe: what carries the building is still the engineer's to decide.
 */
export const STILL = 'The engineer still decides this.';
export const NOTE_ASK = 'Why? You can leave this empty.';
export const OFFLINE_LINE = 'You are offline. Your answer is kept here and is sent when you are back online.';
export const LATER_LINE = 'Your answer is not saved yet. It is kept here and the app tries again by itself.';
const OPEN = { rev: 0, answer: null, words: '', note: '', by: '', role: '', day: '', mine: false, engineer: '', before: null };

/** The server's answers with the taps that are still on their way over them. */
export function saidNow(server, queue) {
  if (!queue.length) return server;
  const out = { ...server };
  for (const p of queue) {
    for (const i of p.items) {
      const was = out[i.id] || OPEN;
      if (p.undo) out[i.id] = { ...((p.back && p.back[i.id]) || OPEN), rev: was.rev, waiting: true };
      else if (!p.answer) out[i.id] = { ...OPEN, rev: was.rev, waiting: true };
      else if (i.hatch) {
        out[i.id] = { ...OPEN, hatch: true, rev: was.rev, shown: was.shown, answer: p.answer === 'not_sure' ? null : p.answer, unsure: p.answer === 'not_sure', words: HATCH_WORDS[p.answer], mine: true, by: 'You', waiting: true };
      } else {
        out[i.id] = { ...was, answer: p.answer, words: WORDS[p.answer], note: p.note != null ? p.note : was.answer === p.answer ? was.note : '', mine: true, by: 'You', role: '', day: '', before: null,
          engineer: i.engineer === false ? '' : STILL, waiting: true };
      }
    }
  }
  return out;
}

export const isAnswered = (said, item) => !!(item && said && said[item.id] && said[item.id].answer);

// ── the counts ──────────────────────────────────────────────────────────────
/** The places the list is counted by, each with how many it stands for: those of the list, and the unread ones a pipe goes through. A question about a
 *  hatching is one, however many lines it stands for, and those are not counted beside it. */
export function countedPlaces(clash, set) {
  if (!clash || clash.status !== 'ready') return [];
  return [...everyPlace(filterClash(clash.items, { track: set })).map((i) => [i, 1]), ...(clash.hatchAsked || []).filter((q) => !q.track || !set || q.track === set).map((q) => [q, 1]),
    ...unreadFor(clash, set).places.filter((p) => p.crosses && !coveredBy(clash, p).length).map((p) => [p, p.count || 1])];
}

/** { total, answered, open } */
export function tally(clash, set, said) {
  let total = 0; let answered = 0;
  for (const [i, n] of countedPlaces(clash, set)) { total += n; if (isAnswered(said, i)) answered += n; }
  return { total, answered, open: total - answered };
}

/** "3 of 15 answered" */
export const progressWords = (t) => (t && t.total ? `${t.answered} of ${t.total} answered` : '');

// ── the open list ───────────────────────────────────────────────────────────
/** The list without what is answered: a line that holds several places keeps the ones still open, and says how many it had. */
export function openItems(items, said) {
  return (items || []).flatMap((i) => {
    if (!i.places || !i.places.length) return isAnswered(said, i) ? [] : [i];
    const left = i.places.filter((p) => !isAnswered(said, p));
    return left.length === i.places.length ? [i] : left.length ? [{ ...i, places: left, of: i.places.length }] : [];
  });
}

/** The answered places of the list, one by one. */
export const answeredItems = (items, said) => everyPlace(items).filter((i) => isAnswered(said, i));

/** Every open place in the order it is shown, with the line it stands in. */
export const openOrder = (items) => (items || []).flatMap((i) => (i.places && i.places.length ? i.places.map((p) => ({ id: p.id, line: i.id })) : [{ id: i.id, line: i.id }]));

/** What opens by itself after `done` is answered: the next place still open below it, else the first one. null: none is left. */
export function nextAfter(order, done) {
  const gone = new Set(done);
  let last = -1;
  order.forEach((o, n) => { if (gone.has(o.id)) last = n; });
  const left = (o) => !gone.has(o.id);
  return order.slice(last + 1).find(left) || order.find(left) || null;
}

// ── where a person was: kept while the app is open, so Back and in again finds the same place ─
const spots = new Map();
export const spotOf = (key) => spots.get(key) || null;
export const keepSpot = (key, spot) => { if (spot) spots.set(key, spot); else spots.delete(key); };

// ── the words of an answer ──────────────────────────────────────────────────
export function saidLine(a) {
  if (!a || !a.answer) return '';
  if (a.hatch && !a.mine) return `Answered: ${a.words}`;
  return a.mine ? `You said: ${a.words}` : `${a.by || 'Somebody'} said: ${a.words}`;
}
export const whoLine = (a) => (a && a.hatch ? (a.mine ? '' : a.who || '') : a && a.answer ? [a.mine ? '' : a.role, a.day].filter(Boolean).join(', ') : '');
export const askWords = (n) => (n > 1 ? `What are these ${n} places?` : 'What is it?');

/** The marks of what the screen shows of one place: sent with an answer, so that the server knows what was answered. */
export const placeSent = (i, said) => {
  const a = (said || {})[i.id] || OPEN;
  return { id: i.id, shown: a.shown || i.shown || '', rev: a.rev || 0, ...(i.hatch ? { hatch: true } : {}) };
};

// ── the taps on their way ───────────────────────────────────────────────────
const RETRY_MS = 10000;
export const AT_ONCE = 500;         // ClashAnswer.items, max_length (server.py)
const NOT_SAVED = 'Your last answer was not saved. Answer it again.';

/**
 * One line of taps: each is sent when the one before it is in, so two taps never meet at the server. A tap that finds no connection stays in the line
 * (and on the device: `keep`) and is sent again by itself. `send(press)` gives { answers, conflicts }.
 */
export function makeSayer({ send, keep, onChange = () => {}, onSettled = () => {}, retryMs = RETRY_MS }) {
  let queue = [];
  let server = {};
  let told = [];
  let trouble = '';                 // '' | 'offline' | 'later'
  let sending = false;
  let awake = false;
  let timer = null;
  let seen = null;
  const change = () => { seen = null; onChange(); };
  const store = () => { if (keep) keep.write(queue); };
  const merge = (more) => {
    const next = { ...server };
    Object.entries(more || {}).forEach(([k, v]) => { if (!next[k] || (Number(v.rev) || 0) >= next[k].rev) next[k] = oneSaid(v); });
    server = next;
  };
  const again = () => { clearTimeout(timer); if (awake) timer = setTimeout(kick, retryMs); };
  async function kick() {
    if (sending || !awake || !queue.length) return;
    clearTimeout(timer);
    sending = true;
    const p = queue[0];
    let done = true;
    try {
      const r = await send(p);
      merge(r && r.answers);
      // a second tap on a question that was made before this one was in is an answer to what this one left
      queue.forEach((q) => { if (q !== p) q.items = q.items.map((i) => (i.hatch && r && r.answers && r.answers[i.id] ? { ...i, rev: r.answers[i.id].rev, shown: r.answers[i.id].shown } : i)); });
      trouble = '';
      const c = Object.entries((r && r.conflicts) || {});
      if (c.length) told = [...told, ...c.map(([id, words]) => ({ id, words: text(words) }))];
    } catch (e) {
      const status = e && e.response && e.response.status;
      const d = e && e.response && e.response.data && e.response.data.detail;
      if (status === 409) {
        trouble = '';
        merge(d && d.answers);
        const c = Object.entries((d && d.conflicts) || {});
        told = [...told, ...(c.length ? c.map(([id, words]) => ({ id, words: text(words) })) : [{ id: p.items[0].id, words: (d && text(d.message)) || NOT_SAVED }])];
      } else if (!status || status >= 500 || status === 408 || status === 429 || status === 401) {
        done = false;
        trouble = status ? 'later' : 'offline';
      } else {
        trouble = '';
        told = [...told, { id: p.items[0].id, words: NOT_SAVED }];
      }
    }
    sending = false;
    if (done) { queue = queue.filter((q) => q !== p); store(); }
    change();
    if (!done) again();
    else if (queue.length) kick();
    else onSettled();
  }
  return {
    /** `items`: the places as the screen shows them */
    say(items, { answer = null, note = null, undo = false, back = null } = {}) {
      const list = items.filter((i) => i && i.id);
      if (!list.length) return;
      const sent = list.map((i) => ({ ...placeSent(i, server), engineer: i.engineer !== false }));
      const parts = [];                                        // the server takes so many places in one go: a longer line goes in parts
      for (let k = 0; k < sent.length; k += AT_ONCE) parts.push(sent.slice(k, k + AT_ONCE));
      queue = [...queue, ...parts.map((part) => ({ items: part, answer, note: note == null ? null : String(note), undo, back: undo ? back || {} : null }))];
      told = told.filter((t) => !list.some((i) => i.id === t.id));
      store();
      change();
      kick();
    },
    now() { if (!seen) seen = saidNow(server, queue); return seen; },
    told: () => told,
    hear(id) { told = told.filter((t) => t.id !== id); change(); },
    waiting: () => queue.length,
    trouble: () => trouble,
    /** the list has come from the server: the newer of the two answers of a place stands */
    fresh(said) {
      const next = {};
      Object.entries(said || {}).forEach(([k, v]) => { next[k] = server[k] && server[k].rev > v.rev ? server[k] : v; });
      server = next;
      change();
    },
    async wake() {
      awake = true;
      if (keep && !keep.done) {
        keep.done = true;
        const old = await keep.read();
        if (Array.isArray(old) && old.length) { queue = [...old.filter((p) => p && Array.isArray(p.items) && p.items.length), ...queue]; change(); }
      }
      kick();
    },
    sleep() { awake = false; clearTimeout(timer); },
    kick() { kick(); },
  };
}

/** What somebody has to be told, said once: a tap for seven places that somebody else was first at is one message, not seven. */
export function toldTogether(told) {
  const by = new Map();
  for (const t of told || []) by.set(t.words, [...(by.get(t.words) || []), t.id]);
  return [...by].map(([words, ids]) => ({ id: ids[0], ids, words: ids.length > 1 ? `${ids.length} places: ${words}` : words }));
}

/** How high the pictures of a line may be, so that its words, its pictures and the three answers are on a phone's screen together. `words`: how high what stands
 *  over them came out; `n`: how many pictures, each with a line of words over it. */
const OVER_AND_ANSWERS = 68 + 252 + 84;       // Back and the page's name; "What is it?" and three buttons; the edges and the room between
export const pictureRoom = (height, words, n) => Math.max(84, Math.min(230, Math.floor((height - OVER_AND_ANSWERS - words) / Math.max(1, n)) - 32));
