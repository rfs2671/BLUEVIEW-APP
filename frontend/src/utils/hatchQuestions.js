import { coveredBy, unreadFor } from './planTools';
import { HATCH_WORDS, text } from './problemSaid';

/**
 * "WHAT IS THIS HATCHING?" The app could not tell what one hatching on the structural drawings means, so it asks once, with one picture, for every
 * place that has it (backend lib/plan_hatch_meaning.py). The question is a line of the list of problems like any other and its answer goes the way of
 * every other answer (problemAnswers.js: `sendHatch` is how it is sent). The lines of the list that it stands for are shown under it, not asked again.
 */
export const APPLIES = 'This counts from the next reading of the drawings.';
const STILL = 'The engineer still decides this.';
const GONE = 'This question is not asked any more: the drawings were read again.';
const CHANGED = 'This question changed since your screen loaded. Look at it again, then answer.';
const NOT_SURE = 'not_sure';

/** What is said right under an answer. */
export const afterWords = (answer) => (answer === NOT_SURE ? 'The question stays open.' : answer === 'not' ? `${APPLIES} ${STILL}` : APPLIES);

/** "S-1, S-2 and S-3"; many: "S-1, S-2, S-3, S-4 and 2 more drawings". */
export function sheetWords(sheets) {
  const s = (sheets || []).map(text).filter(Boolean);
  if (s.length > 5) return `${s.slice(0, 4).join(', ')} and ${s.length - 4} more drawings`;
  return s.length > 1 ? `${s.slice(0, -1).join(', ')} and ${s[s.length - 1]}` : s[0] || '';
}

/** The answer of one question as the list keeps answers. "Not sure" leaves it open. `shown`: what a stale screen is told apart by. */
export function hatchSaid(q, mine = false) {
  const sure = !!HATCH_WORDS[q.answer] && q.answer !== NOT_SURE;
  const who = text(q.provenance);
  return { hatch: true, rev: Number(q.rev) || 0, shown: text(q.evidence_hash), answer: sure ? q.answer : null, unsure: q.answer === NOT_SURE, words: HATCH_WORDS[q.answer] || '',
    note: '', by: '', role: '', day: '', who: who.charAt(0).toUpperCase() + who.slice(1), mine: mine && !!q.answer, engineer: '', before: null };
}

const oneQuestion = (q) => {
  const legend = q.legend && typeof q.legend === 'object' ? { sheet: text(q.legend.sheet), words: text(q.legend.words).trim() } : null;
  return { id: String(q.id), track: typeof q.track === 'string' ? q.track : null, style: text(q.title), sheets: (Array.isArray(q.sheets) ? q.sheets : []).map(String), count: Math.max(1, Number(q.count) || 1),
    seen: Array.isArray(q.places) ? q.places.length : 0, hint: text(q.hint), legend, shown: text(q.evidence_hash), cropKey: text(q.geometry_hash),
    choices: (Array.isArray(q.answers) ? q.answers : []).filter((a) => a && HATCH_WORDS[a.value]).map((a) => ({ key: a.value, label: text(a.label) || HATCH_WORDS[a.value] })) };
};

/** The server's questions: { questions, said: {id: answer} } */
export function normalizeHatch(body) {
  const qs = (body && Array.isArray(body.questions) ? body.questions : []).filter((q) => q && typeof q === 'object' && q.id);
  return { questions: qs.map(oneQuestion), said: Object.fromEntries(qs.map((q) => [String(q.id), hatchSaid(q)])) };
}

/** What is what in the picture: up to three of the places one under the other, then the legend's sample. The first shows, a tap shows them all. */
function pictureSaid(q) {
  const all = [q.seen > 1 ? `${q.seen} of the places` : '', q.legend ? `the legend on ${q.legend.sheet}` : ''].filter(Boolean).join(' and ');
  return `The hatching is inside the red lines. Tap the picture to ${all ? `see ${all}` : 'make it bigger'}.`;
}

/** A question as a line of the list. `covers`: the lines it stands for. */
function hatchLine(q, covers) {
  const at = sheetWords(q.sheets);
  const style = q.style.charAt(0).toUpperCase() + q.style.slice(1);
  return { ...q, hatch: true, unread: true, title: 'What is this hatching?', place: `${style ? `${style}. ` : ''}${q.count} place${q.count === 1 ? '' : 's'}${at ? ` on ${at}` : ''}.`, covers,
    story: [q.hint, q.legend && q.legend.words ? `The legend on ${q.legend.sheet} prints: "${q.legend.words}".` : ''].filter(Boolean),
    hasCrop: true, pictureSheet: '', pictureKey: pictureSaid(q), spot: null, engineer: false,
    level: null, detail: [], sheets: [], perFloor: [], lessCertain: [], crosses: true };
}

/**
 * The section "areas the app could not name", for one set of drawings: { asked: how many questions there are, lines: the questions, alone: the areas that
 * are asked one by one, left: those a question stands for that is not on this screen (it did not load) }. No area is in two of them, and none is in none.
 */
export function hatchFor(clash, data, set) {
  const mine = (x) => !x.track || !set || x.track === set;
  const qs = ((data && data.questions) || []).filter(mine);
  const under = new Map(qs.map((q) => [q.id, []]));
  const alone = []; const left = [];
  for (const p of unreadFor(clash, set).places) {
    const by = coveredBy(clash, p);
    const at = by.find((id) => under.has(id));
    (at ? under.get(at) : by.length ? left : alone).push(p);
  }
  return { asked: ((clash && clash.hatchAsked) || []).filter(mine).length, lines: qs.map((q) => hatchLine(q, under.get(q.id))), alone, left };
}

/**
 * One tap on its way to the server, with the answer in the shape every other one has. Undo gives back what was there before the tap: an answer, "Not
 * sure", or no answer at all ("undo": the server takes the answer back). When somebody else was first, what he said is asked for, so that the next tap is an answer to it.
 */
export async function sendHatch({ post, list }, press) {
  const i = press.items[0];
  const was = press.undo ? (press.back && press.back[i.id]) || null : null;
  const answer = press.undo ? (was && (was.answer || (was.unsure && NOT_SURE))) || 'undo' : press.answer || NOT_SURE;
  try {
    const q = await post(i.id, { answer, rev: i.rev, evidence_hash: i.shown });
    return { answers: { [i.id]: hatchSaid(q, true) }, conflicts: {} };
  } catch (e) {
    if (!(e && e.response && e.response.status === 409)) throw e;
    const d = e.response.data && e.response.data.detail;
    let answers = {}; let gone = false;
    try {
      const body = await list();
      answers = normalizeHatch(body).said;
      gone = !answers[i.id];
    } catch (_e) { gone = /no longer open/.test(text(d)); }
    const message = gone ? GONE : (d && text(d.message)) || CHANGED;
    throw Object.assign(new Error('409'), { response: { status: 409, data: { detail: { message, conflicts: { [i.id]: message }, answers } } } });
  }
}
