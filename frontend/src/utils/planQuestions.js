/**
 * Plain words and small rules for the few questions a person is asked about the drawings
 * (backend lib/plan_spot_questions.py). Pure: no React, no network, so the same words are tested in node.
 *
 * The server decides WHAT is asked (only places on the drawings the app could not read) and in what order
 * (what the answers finish). This file decides how it is said: one question at a time, a number such as
 * "3 of 8", and the sentence a person reads when they are done. Every word is for somebody who has never
 * used an app.
 */
import { nameList } from './planWords';

import { isSizeQuestion, sizesBanner } from './planSizeQuestion';

export const STATES = ['none', 'needs_prepare', 'preparing', 'ready', 'done'];

/** "3 of 8" - the question being shown (1-based) out of the batch. */
export function progressWords(index, total) {
  const n = Math.max(0, Number(total) || 0);
  if (!n) return '';
  const i = Math.min(n, Math.max(1, (Number(index) || 0) + 1));
  return `Question ${i} of ${n}`;
}

/** 0..1 for the bar: questions answered (yes or no) in the batch. */
export function progressShare(questions) {
  const qs = Array.isArray(questions) ? questions : [];
  if (!qs.length) return 0;
  return qs.filter((q) => q.answer === 'yes' || q.answer === 'no').length / qs.length;
}

/** How many of the batch were left "not sure" - they stay as they were, and the person is told. */
export function unsureCount(questions) {
  return (Array.isArray(questions) ? questions : []).filter((q) => q.answer === 'not_sure').length;
}

/** The line on the Takeoff & Model screen. The server words it from what answering everything would
 * really finish ("12 quick questions would finish the D36 and S36 counts for the whole building"); this
 * never makes a promise of its own. '' for nothing to say. */
export function bannerWords(data) {
  const d = data || {};
  const open = Number(d.summary && d.summary.open) || 0;
  if (d.state === 'ready' && open > 0) return String((d.summary && d.summary.banner) || '');
  if (d.state === 'needs_prepare') return 'A few counts need a person to look at the drawing';
  if (d.state === 'preparing') return 'Getting the questions ready';
  return '';
}

/** The list after one answer: that question holds the answer, and when the server says a spot's new answer
 * took the floor's "is every tag boxed?" back, that last question is open again. */
export function withAnswer(questions, index, value, resetCompleteness, seen) {
  const qs = Array.isArray(questions) ? questions : [];
  const q = qs[index];
  if (!q) return qs;
  return qs.map((x, i) => {
    // `seen` is the version of this question the server saved (the next answer to it is checked against it)
    if (i === index) return seen === undefined ? { ...x, answer: value } : { ...x, answer: value, seen };
    if (resetCompleteness && x.group_id === q.group_id && x.kind === 'complete') return { ...x, answer: null, seen: '' };
    return x;
  });
}

/** A slab question after its answer was saved: `res` is what the server said. A saved thickness reads as saved (never "nothing is
 * counted until you confirm it"); after "Not sure" the question's own words are back. `asked`: its words before any answer. */
export function withSaved(q, res) {
  const r = res || {};
  const asked = q.asked || (q.answer === 'yes' ? { where: '', help: q.help, finishes: '' } : { where: q.where, help: q.help, finishes: q.finishes });
  const words = r.answer === 'yes' ? { ...(r.saved || { where: 'Saved.', help: '' }), finishes: '', changed: '', tapped: null }
    : { ...asked, changed: 'Saved as Not sure. Nothing is counted for it.', tapped: 'not_sure' };
  return { ...q, ...words, asked, earlier_option: null, provenance: r.provenance || '', floor_revs: r.floor_revs || q.floor_revs };
}

/** 'S-204' or, for a sheet that is not for all the floors of the question, 'S-204, the 3rd floor' */
export const sheetWords = (p) => `${p.sheet}${p.floors ? `, ${p.floors}` : ''}`;

/** The line under a slab question's first picture: the sheet it shows, unless the question itself names that sheet for all its
 * floors. A heading that names the architect's sheet over a structural plan would else say the picture is the architect's. */
export function picCaption(q) {
  const pics = (isDeckQuestion(q) && q.pictures) || [];
  if (!pics.length) return '';
  const p = pics[0];
  if (!p.floors) return namesSheet(q.question, p.sheet) ? '' : `Sheet ${p.sheet}.`;
  return `Sheet ${sheetWords(p)}.${pics.length > 1 ? ` The other sheet${pics.length > 2 ? 's are' : ' is'} under the answers.` : ''}`;
}

/** Whether some words name this very sheet ('S-20' is not in 'S-204', nor in 'S-20.01'). */
function namesSheet(words, sheet) {
  const plain = (t) => String(t || '').replace(/\u2011/g, '-');
  const s = plain(sheet).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return !!s && new RegExp(`(^|[^A-Za-z0-9.-])${s}(?![A-Za-z0-9-]|\\.\\d)`).test(plain(words));
}

/** Where the question about these floors is in a list that was read again: one still open first, else the one that holds what
 * was saved for them; -1 when none is about them. */
export function questionForFloors(questions, floorKeys) {
  const mine = floorKeys || [];
  const about = (questions || []).map((x, i) => [x, i]).filter(([x]) => isDeckQuestion(x) && (x.floor_keys || []).some((k) => mine.includes(k)));
  const hit = about.find(([x]) => !x.answer) || about[0];
  return hit ? hit[1] : -1;
}

export const isDeckQuestion = (q) => !!q && q.kind === 'deck_height';

/** The server's spot list with the deck-height questions (one per floor) after it. A deck list that failed or is
 * empty changes nothing. The state turns 'ready' when only deck questions are open. */
export function mergeDeck(spot, deck) {
  const d = deck && Array.isArray(deck.questions) ? deck.questions : [];
  // the floors nothing gives the slab of: never silent
  const noSlab = deck && Array.isArray(deck.no_slab) ? deck.no_slab : [];
  const extra = noSlab.length ? { deck_no_slab: noSlab } : {};
  if (!d.length) return noSlab.length ? { ...(spot || { state: 'none', questions: [], summary: {} }), ...extra } : spot;
  const base = spot || { state: 'none', questions: [], summary: {} };
  const qs = [...(base.questions || []), ...d];
  const total = qs.length;
  const numbered = qs.map((q, i) => ({ ...q, number: i + 1, of: total }));
  return { ...base, state: mergedState(base.state), questions: numbered, ...extra };
}

// With questions added the screen is for answering them. While the tag pictures are still to be made it says so, and offers these
// beside it (plan-questions.jsx `aside`): the list is read again until the pictures are there.
const mergedState = (state) => (state === 'none' || state === 'done' ? 'ready' : state);

/** The floors with full-height walls that have no slab question: each with its reason, ready to enter a thickness. */
export function noSlabRows(data) {
  const s = data && Array.isArray(data.deck_no_slab) ? data.deck_no_slab : [];
  return s.filter((x) => x && x.line && x.question_id && x.other);
}

export const NO_SLAB_TITLE = 'Wall square feet can\'t be worked out for these floors';

/** Every question has been given some answer (yes, no or not sure). */
export const allAnswered = (questions) => (Array.isArray(questions) ? questions : []).every((q) => !!q.answer);

/** Every list of questions the server keeps, in the order they are asked, and the call (planToolsAPI) that reads it. */
export const QUESTION_LISTS = { spot: 'spotQuestions', deck: 'deckQuestions', columns: 'columnQuestions', layers: 'layerQuestions', walls: 'wallQuestions' };
const partOf = (q) => (isWallQuestion(q) ? 'walls' : isColumnQuestion(q) ? 'columns' : isLayerQuestion(q) ? 'layers' : isDeckQuestion(q) ? 'deck' : 'spot');
export const isWaiting = (state) => state === 'needs_prepare' || state === 'preparing';

/** One list from those the server keeps. `got`: one entry for each of QUESTION_LISTS, null for one that did not come, whatever the reason. One
 * that failed never hides the others: what came of it before is kept (`unchecked`), and one that never came is said (`lost`).
 * The room questions come in the reading of the layers and can fail alone (`part_unread`), the count questions in that of the columns
 * (`unchecked`; `coming`: not built yet): the same holds for them.
 * `was`: the list on the screen, or null. */
export function mergeLists(was, got) {
  const old = (name) => ((was && was.questions) || []).filter((q) => partOf(q) === name);
  let lost = false, unchecked = false;
  const w = was || {};
  const came = { ...w.came };
  const part = (name, kept) => {
    if (got[name]) { came[name] = true; return got[name]; }
    if (came[name]) unchecked = true; else lost = true;
    return came[name] ? kept : null;
  };
  const spot = part('spot', { state: w.spot_state, questions: old('spot'), summary: w.summary, progress: w.progress, problem: w.problem, not_counted: w.not_counted, answered: w.answered,
    answered_sizes: w.answered_sizes, sizes_left_out: w.sizes_left_out }) || { state: 'none', questions: [], summary: {} };
  const deck = part('deck', { questions: old('deck'), no_slab: w.deck_no_slab });
  const read = (name) => part(name, { questions: old(name) });
  // questions that come in another list and can fail alone: those of before stay, and it is said
  const inside = (name, whole, own, is) => {
    if (!got[name] || !partMissing(name, got)) { if (got[name]) came[own] = true; return whole; }
    const kept = old(name).filter(is).filter((q) => !(whole.questions || []).some((x) => x.id === q.id));
    if (!got[name].coming || got[name].unchecked) { if (came[own] || kept.length) unchecked = true; else lost = true; }
    return { ...whole, questions: [...(whole.questions || []), ...kept] };
  };
  const columns = inside('columns', read('columns'), 'counts', isCountQuestion);
  const layers = inside('layers', read('layers'), 'rooms', isRoomQuestion);
  const walls = read('walls');
  return { ...mergeWalls(mergeLayers(mergeColumns(mergeDeck(spot, deck), columns), layers), walls), spot_state: spot.state, came, lost, unchecked };
}

/** The list came without the questions that can fail alone: the rooms' in the layers, the counts' in the columns. */
const partMissing = (name, got) => !!got[name] && !!(name === 'layers' ? got[name].part_unread : name === 'columns' && (got[name].unchecked || got[name].coming));

/** The server's own reason for a part that did not come, '' when all of it did. */
export const missingWhy = (got) => (got.layers && got.layers.part_unread) || (got.columns && got.columns.unchecked) || '';

/** Whether the server said something about question `q` in what it sent (see mergeLists). */
export const wasRead = (q, got) => !!got[partOf(q)] && !((isRoomQuestion(q) || isCountQuestion(q)) && partMissing(partOf(q), got));

const asSentence = (t) => `${t.charAt(0).toUpperCase()}${t.slice(1)}${/[.!?]$/.test(t) ? '' : '.'}`;

/** The end screen when a part of the questions did not come: never "All done" or "Nothing to ask" over questions nobody saw.
 * `lost`: there is a part the person never saw; else the app could not look if there is more. `why`: the server's own reason. */
export const notAllWords = (lost, why) => ({
  title: lost ? 'Some questions did not open.' : 'The app could not look for more questions.',
  body: `${asSentence(why || 'Try again in a moment.')} Your saved answers are safe.`,
});

/** A list that said `coming` is asked for again this often, and this many times at most: then the app says it could not look. */
export const COMING_MS = 5000, COMING_ASKS = 24;

/** While the list is read again after the last answer: a No can bring a new question, and tags come about ten at a time. */
export const LOOKING = { title: 'Looking for more questions', body: 'This can take a moment. You can leave this page.' };

/** Open questions, on a screen that is not a question. */
export const openWords = (n) => (n === 1 ? '1 question is open.' : `${n} questions are open.`);

/** Why no list opened at all. `errors`: one for each list. */
export function openFailWords(errors) {
  const all = (errors || []).map((e) => (e && e.response) || null);
  const said = all.find((r) => r && r.status === 503 && r.data && typeof r.data.detail === 'string');
  if (said) return said.data.detail;
  if (all.some((r) => !r || !r.status)) return 'Check the internet, then try again.';
  if (all.some((r) => r.status === 429)) return 'The app asked too often. Wait a minute, then try again.';
  return 'The app could not get them. Try again in a moment.';
}

/** Every answered question the lists still hold (a finished group of tags has left the open ones: `answered`), each once. A chosen
 * size is not here: it has its own list, with its own words (planSizeQuestion). */
export function answeredRows(data) {
  const d = data || {};
  const at = (q) => `${q.group_id}/${q.spot_id}`;
  const asked = new Set((d.questions || []).map(at));               // one put back to be changed is as it is there
  return [...(d.answered || []).filter((q) => !asked.has(at(q))), ...(d.questions || [])].filter((q) => q.answer && !isSizeQuestion(q));
}

/** "Yes, by Ann Lee" - what was answered, and who answered it. A question with its own buttons says the one that was pressed. */
export function answerWords(q) {
  const own = (q.choices || []).find((c) => c.value === q.choice);
  const button = String((q.buttons || {})[q.answer] || '');
  const word = q.answer === 'not_sure' ? 'Not sure' : isDeckQuestion(q) ? 'Answered' : q.answer === 'yes' && own ? own.text
    : button && !/^(yes|no)$/i.test(button) ? button : q.answer === 'no' ? 'No' : 'Yes';
  return q.answered_by ? `${word}, by ${q.answered_by}` : word;
}

/** The box on Takeoff & Model that leads to the questions screen: { words, small, button, primary }, or null. It counts every open
 * question of every kind the server lists (`more`: the column, layer and wall lists). With only tag questions the server words it
 * (bannerWords). With nothing open, the answers can still be seen and changed, and floors that have no slab question still get
 * their way in: `also`, beside the button for the questions. */
export function bannerFor(spot, deck, more) {
  const small = 'Each one is a picture and a few buttons to choose from. It takes a few seconds.';
  const openIn = (list) => ((list && list.questions) || []).filter((q) => !q.answer).length;
  const lists = more || {};
  const tags = spot && spot.state === 'ready' ? Number(spot.summary && spot.summary.open) || 0 : 0;
  const counts = openIn({ questions: ((lists.columns && lists.columns.questions) || []).filter(isCountQuestion) });
  const [heights, columns, sides] = [openIn(deck), openIn(lists.columns) - counts, openIn(lists.layers) + openIn(lists.walls)];
  const n = noSlabRows(mergeDeck(null, deck)).length;
  const floors = n ? { words: `Wall square feet can\'t be worked out for ${n} floor${n === 1 ? '' : 's'}`,
    small: 'Open this to see why. If you know a slab thickness, you can enter it.', button: 'See why', primary: false, see: 'floors' } : null;
  const open = tags + heights + columns + counts + sides;
  const tagWords = bannerWords(spot);
  const ask = (words) => ({ words, small, button: 'Answer the questions', primary: true, also: floors });
  if (tagWords && tags === open) return ask(tagWords);             // tags only, or their pictures are still to be made
  if (open) {
    const about = heights === open ? ' about wall heights' : columns + counts + sides === open
      ? ` about ${nameList([sides && 'walls', columns && 'columns', counts && 'counts'].filter(Boolean))}` : ' to answer';
    return ask(`${open} quick question${open === 1 ? '' : 's'}${about}`);
  }
  const done = answeredRows(mergeWalls(mergeLayers(mergeColumns(mergeDeck(spot, deck), lists.columns), lists.layers), lists.walls));
  if (done.length) {
    const who = [...new Set(done.flatMap((q) => String(q.answered_by || '').split(' and ')).filter(Boolean))];
    return { words: 'Your questions are answered', small: who.length ? `Answered by ${nameList(who)}.` : '',
      button: 'See or change your answers', primary: false, also: floors };
  }
  return floors || sizesBanner(spot);
}

/** A save was refused because the drawings changed, and the finished screen now has questions it did not: said in
 * words. `before`: the list as it was; `after`: as read again. '' when nothing new is open. */
export function newQuestionWords(before, after) {
  const key = (q) => `${q.group_id}/${q.spot_id}`;
  const had = new Set((before || []).map(key));
  const n = (after || []).filter((q) => !q.answer && !had.has(key(q))).length;
  if (!n) return '';
  return `The drawings changed. There ${n === 1 ? 'is 1 new question' : `are ${n} new questions`}.`;
}

/** The "Same as the 2nd floor (9'-8")" shortcut for question `index`: the floor just answered before it in the list
 * (a pick), when this floor offers IDENTICAL choices. It is only a quicker way to give THIS floor's answer: the same
 * choice is sent, for this floor. null when there is none. (The server computes the same for a reloaded list.) */
export function sameAsFor(questions, index) {
  const qs = Array.isArray(questions) ? questions : [];
  const q = qs[index];
  const p = index > 0 ? qs[index - 1] : null;
  if (!isDeckQuestion(q) || !isDeckQuestion(p) || p.answer !== 'yes' || q.answer === 'yes' || !p.picked_option) return null;
  const same = (o) => `${o.label}~${o.source || ''}`;      // the same slab, printed in the same place
  const mine = (q.options || []).map(same).join('|');
  if (!mine || mine !== (p.options || []).map(same).join('|')) return null;
  const picked = (p.options || []).find((o) => o.id === p.picked_option);
  const opt = picked && (q.options || []).find((o) => same(o) === same(picked));
  return opt ? { floor: p.floor, option_id: opt.id, label: `Same as the ${p.floor}: ${opt.label}` } : null;
}

export const isFloorQuestion = (q) => !!q && q.kind === 'complete';

// ── ASK ONCE: places that look the same are one question with every picture ──
export const isGroupQuestion = (q) => !!q && (q.kind === 'spot_group' || q.kind === 'complete_group');

/** "No, let me look one by one": the group question is replaced by its own single questions (nothing is saved by this).
 * The numbers are given again so "Question 3 of 9" stays true. */
export function expandGroup(questions, index) {
  const qs = Array.isArray(questions) ? questions : [];
  const q = qs[index];
  if (!isGroupQuestion(q) || !Array.isArray(q.singles) || !q.singles.length) return qs;
  const out = [...qs.slice(0, index), ...q.singles, ...qs.slice(index + 1)];
  return out.map((x, i) => (x.number ? { ...x, number: i + 1, of: out.length } : x));
}

/** The person asked to look at these places one at a time (`opened`: a Set of "group/place"): a list that was read again must not put
 * them back into one question. */
export function keepSingles(questions, opened) {
  const qs = Array.isArray(questions) ? questions : [];
  const i = qs.findIndex((q) => isGroupQuestion(q) && (q.singles || []).length && (q.members || []).length
    && q.members.every((m) => opened.has(`${m.group_id}/${m.spot_id}`)));
  return i < 0 ? qs : keepSingles(expandGroup(qs, i), opened);
}

/** How many questions this person will still be shown before the done screen: tags, floors, heights and walls together,
 * as the person sees them (a group of places that look the same is ONE question). A question already answered yes or no
 * is not shown again and is not counted; nor is one that was skipped or left "Not sure" in this visit (`skipped`, `seen`: Sets or
 * Maps of pictureKey; see nextOpen), for each is seen once and the end screen says what is left. One left "Not sure" at an earlier
 * visit is shown, and counts. The number goes down with every answer; it goes up when "No, let me look one by one" splits a group
 * into its places, or when an answer brings a new question. */
export function openCount(questions, skipped = new Set(), seen = new Set()) {
  return (Array.isArray(questions) ? questions : []).filter((x) => (x.answer ? x.answer === 'not_sure' && !seen.has(pictureKey(x)) : !skipped.has(pictureKey(x)))).length;
}

/** The ONE number a person sees at the top, on every kind of question of this flow: "4 questions left". There is no
 * "Question 1 of 6" and no "12 of 64 answered" beside it. */
export function leftWords(questions, skipped, seen) {
  const open = openCount(questions, skipped, seen);
  if (!open) return 'No questions left';
  return `${open} question${open === 1 ? '' : 's'} left`;
}

/** What is true about the tags the app could not read, and nothing else: how many places it could not read and that the
 * takeoff lists them. Said only when the server says there are some (`summary.unread_places`). */
export function unreadWords(summary) {
  const n = Number(summary && summary.unread_places) || 0;
  if (!n) return '';
  return `The app could not read ${n} tag${n === 1 ? '' : 's'} by itself. The takeoff lists them.`;
}

/** A tag the app now reads itself is never asked: any question about a tag in `summary.read_by_app` is dropped (the server
 * does not send one; this keeps a stale list or a mixed fixture from asking about a tag and saying nobody has to count it). */
export function dropReadByApp(questions, summary) {
  const done = new Set(((summary && summary.read_by_app) || []).map((r) => r.group_id).filter(Boolean));
  if (!done.size) return Array.isArray(questions) ? questions : [];
  return (Array.isArray(questions) ? questions : []).filter((q) => {
    const ids = q && q.members ? q.members.map((m) => m.group_id) : [q && q.group_id];
    return !ids.every((g) => done.has(g));
  });
}

// ── the wall questions (backend lib/plan_wall_confirm.py): "Do the blue lines cover every wall inside apartment 3M?" ──
export const isWallQuestion = (q) => !!q && q.kind === 'wall_confirm';

// ── ONE CARD FOR THE CORRIDOR, STAIRS AND OUTER WALLS OF A SET (backend lib/plan_wall_confirm._one_card): a picture for every plan, one
// Yes for all of them, and a No about the plan it was marked on ──
export const isWallCard = (q) => isWallQuestion(q) && q.unit === 'core' && Array.isArray(q.plans) && q.plans.length > 1;
// A YES IS FOR THE PLANS THAT WERE LOOKED AT (2026-12-31). `looked`: { plan key: the picture that was really on the screen } (never one that was
// only fetched ahead); a plan whose picture is another one now has to be looked at again.
const lookedPlan = (p, looked) => !!looked[p.key] && looked[p.key] === p.picture;
export const allLooked = (q, looked) => !isWallCard(q) || q.plans.every((p) => lookedPlan(p, looked));
/** The next plan nobody looked at yet, after plan `n` and round the end; -1: none but the one on the screen. */
export const nextToLook = (q, looked, n) => {
  const m = q.plans.length;
  for (let k = 1; k < m; k += 1) if (!lookedPlan(q.plans[(n + k) % m], looked)) return (n + k) % m;
  return -1;
};
export const lookedWords = (q, looked) => `${q.plans.filter((p) => lookedPlan(p, looked)).length} of ${q.plans.length} looked at`;
/** What a Yes to the card is about: every plan whose picture was up, with that picture. */
export const cardAbout = (q, value, looked = {}) => (isWallCard(q) && value === 'yes'
  ? { plans: q.plans.filter((p) => lookedPlan(p, looked)).map((p) => ({ plan: p.key, picture: looked[p.key] })) } : undefined);
/** What a No is about: the plans with places marked on them, else the plan on the screen. `marks`: { plan key: taps }. */
export const cardMarks = (q, marks, n = 0) => {
  const on = q.plans.filter((p) => (marks[p.key] || []).length).map((p) => ({ plan: p.key, taps: sentTaps(marks[p.key]) }));
  return { marks: on.length ? on : [{ plan: q.plans[n].key, taps: [] }] };
};
export const CARD_TAP_TITLE = 'Which plan isn\'t right? Tap the place that is wrong';
export const CARD_TAP_HELP = 'Turn to that plan with the buttons above it. Nothing is saved yet, and the other plans are asked once more.';
export const CARD_NEXT = 'Saved. Now the other plans.';

// ── WHAT IS WRONG AT A MARK (2026-12-31): a wall is missing there, or the line there isn't a wall. The second takes exactly that line out of
// the total, so the line is shown before anything is saved, and where a finger covers several the person says which ──
export const SAYS_MISSING = 'A wall is missing here';
export const SAYS_NOT_WALL = 'This line isn\'t a wall';
/** The lines of a picture ({ width, height, reach, walls }, as the server sends it) that a finger at `t` can mean, nearest first. */
export function linesUnder(t, pic) {
  const W = Number(pic && pic.width) || 0, H = Number(pic && pic.height) || 0;
  const away = (w) => {
    let [x0, y0, x1, y1] = w.at.map((v, i) => v * (i % 2 ? H : W)), px = t.x * W, py = t.y * H;
    if (w.turn !== undefined) {
      const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, a = (-w.turn * Math.PI) / 180, dx = px - cx, dy = py - cy;
      px = cx + dx * Math.cos(a) - dy * Math.sin(a); py = cy + dx * Math.sin(a) + dy * Math.cos(a);
      x0 = cx - (w.long * W) / 2; x1 = cx + (w.long * W) / 2; y0 = cy - (w.thick * W) / 2; y1 = cy + (w.thick * W) / 2;
    }
    return Math.hypot(Math.max(x0 - px, 0, px - x1), Math.max(y0 - py, 0, py - y1));
  };
  return W && H ? (pic.walls || []).map((w) => [away(w), w]).filter(([d]) => d <= pic.reach * W).sort((a, b) => a[0] - b[0]).map(([, w]) => w) : [];
}
export const lineWords = (w) => `${(Math.round(Number(w.lf) * 10) / 10).toLocaleString('en-US', { minimumFractionDigits: 1 })} ft, ${w.type}`;
/** The marks with what the person said of mark `i`. One line under the finger is that line; of several none is guessed. */
export function withPick(taps, i, says, pic) {
  const under = says === 'not_wall' ? linesUnder(taps[i], pic) : [];
  return taps.map((t, k) => (k !== i ? t : { x: t.x, y: t.y, says, ...(under.length === 1 ? { wall: under[0].key } : {}) }));
}
export const withLine = (taps, i, key) => taps.map((t, k) => (k === i ? { ...t, wall: key } : t));
export const markDone = (t) => t.says === 'missing' || (t.says === 'not_wall' && !!t.wall);
/** The mark the buttons are about: the first that is not finished, else the last; -1 with none. */
export const markAt = (taps) => { const i = (taps || []).findIndex((t) => !markDone(t)); return i >= 0 ? i : (taps || []).length - 1; };
/** The first plan of the card with a mark that is not finished, or -1. */
export const cardUndone = (q, marks) => q.plans.findIndex((p) => (marks[p.key] || []).some((t) => !markDone(t)));
export const sentTaps = (taps) => (taps || []).map((t) => ({ x: t.x, y: t.y, ...(t.says ? { says: t.says } : {}), ...(t.wall ? { wall: t.wall } : {}) }));
const feet = (v) => (Math.round(Number(v) * 10) / 10).toLocaleString('en-US');
/** What is said of mark `i` under its buttons. `floors`: the floors the plan is for (a typical plan's line leaves the total of each). A wall that
 * stands where one is said to be missing is said at once: it may be the wrong one. */
export function markWords(taps, i, pic, floors) {
  const t = taps[i], of = taps.length > 1 || i ? ` at mark ${i + 1}` : ' there';
  if (!t.says) return `What is wrong${of}?`;
  const under = linesUnder(t, pic), on = under.find((w) => w.key === t.wall), n = (floors || []).length;
  if (t.says === 'missing' && under.length) {
    return `${under.length === 1 ? `There is a wall in the list here, ${lineWords(under[0])}: is it the wrong one?` : `There are ${under.length} walls in the list here: is one of them the wrong one?`} `
      + `Then press "${SAYS_NOT_WALL}".`;
  }
  if (t.says === 'missing') return `A wall is missing${of}. It is not counted; the plan is marked for a look.`;
  if (on) {
    return `This line, ${lineWords(on)}, comes out of the total${n > 1 ? ` on each of floors ${floors.slice(0, -1).join(', ')} and ${floors[n - 1]} (${feet(on.lf * n)} ft)` : ''}.`;
  }
  return under.length ? 'Which line? Tap its letter.' : `No line${of}. Tap the mark to take it away, then tap on the line itself.`;
}

/** The button that saves the No: how many places, or only which plan. */
export const cardSaveWords = (q, marks, n = 0) => {
  const on = q.plans.filter((p) => (marks[p.key] || []).length);
  const places = on.reduce((k, p) => k + marks[p.key].length, 0);
  return places ? `Save ${places === 1 ? 'this place' : `these ${places} places`}` : `Save: ${q.plans[n].sheet} isn't right`;
};

/** A button's value as what is sent: 'type:P2' is a yes with the type P2 (a "these walls have no tag" question). */
export const wallSend = (value) => (String(value).startsWith('type:')
  ? { answer: 'yes', choice: String(value).slice(5) } : { answer: value, choice: null });

/** What a "these walls have no tag" answer leaves behind, in plain words. */
export const typeAnswerNote = (q) => {
  if (isPickQuestion(q)) {
    const c = (q.choices || []).find((x) => x.value === q.choice);
    return q.answer === 'yes' ? `You picked: ${(c && c.text) || q.choice || ''}.` : `You answered: ${(q.buttons || {})[q.answer] || q.answer}.`;
  }
  if (q.answer === 'yes') {
    const c = (q.choices || []).find((x) => x.value === q.choice);
    return `These walls are counted as ${c && /\|/.test(c.value) ? c.text : `type ${q.choice}`}.`;
  }
  if (q.answer === 'no') return 'They are different types: they stay under "type not shown".';
  return 'Not sure: they stay under "type not shown". It is asked again.';
};

/** After a No on a wall question: may the person show where a wall is missing? Only where No says so. Of walls with no tag it says "they
 * are different types", and of a plan for several floors it picks the other floors. */
export const wallNoAsksWhere = (q) => isWallQuestion(q) && !q.choices && q.unit !== 'floors';

/** The buttons of a "these walls have no tag" question, one per legend type of that thickness; [] for any other. The
 * only type there is comes highlighted, and still needs the tap. */
export const typeButtons = (q) => thicknessChoices(q).map((c) => ({
  value: `type:${c.value}`, text: c.text,
  selected: q.answer === 'yes' ? q.choice === c.value : !q.answer && q.prefill === c.value,
  saved: q.answer === 'yes' && q.choice === c.value,
}));

/** The list with the wall questions (biggest first, as the server sent them) after it. The earlier questions keep their
 * own "Question 1 of 5": the walls count on their own ("12 of 64 answered"). A wall list that failed or is empty
 * changes nothing. */
export function mergeWalls(spot, walls) {
  const w = walls && Array.isArray(walls.questions) ? walls.questions : [];
  if (!w.length) return spot;
  const base = spot || { state: 'none', questions: [], summary: {} };
  return { ...base, state: mergedState(base.state), questions: [...(base.questions || []), ...w] };
}

// ── "Is this a column?" (backend lib/plan_column_questions.py): an outline the structural reader could not measure ──
// ... and "Does every one have a ring?" (backend lib/plan_count_questions.py), which comes in the same list and by the same routes
export const isCountQuestion = (q) => !!q && q.kind === 'count_ringed';
export const isColumnQuestion = (q) => !!q && (q.kind === 'column_confirm' || isCountQuestion(q));

/** The list with the column questions after it. They are yes / no questions like the others and count among them
 * ("Question 3 of 9"). A column list that failed or is empty changes nothing. */
export function mergeColumns(spot, cols) {
  const c = cols && Array.isArray(cols.questions) ? cols.questions : [];
  // the server is still putting some of these together: they are asked for again, and no end is said meanwhile
  if (cols && cols.coming) return mergeColumns({ ...(spot || { state: 'none', questions: [], summary: {} }), coming: true }, { questions: c });
  if (!c.length) return spot;
  const base = spot || { state: 'none', questions: [], summary: {} };
  const state = mergedState(base.state);
  return { ...base, state, questions: [...(base.questions || []), ...c] };
}

/** What a button leaves behind on a column question, in plain words. */
export const COLUMN_ANSWER_NOTES = {
  yes: 'Yes: it is counted as a column. Its size is left to be measured on the structural drawing.',
  no: 'No: it is left out of the column count.',
  not_sure: 'Not sure: the column count of this floor stays unconfirmed. It is asked again later.',
};

/** The same, for a question about rings. */
export const COUNT_ANSWER_NOTES = {
  yes: 'Yes: the rings are the number.',
  no: 'No: no number is given. Count by hand, or answer No again and tap what is wrong.',
  not_sure: 'Not sure: no number is given. It is asked again later.',
};
/** After the places were sent: the same plan is asked about once more. */
export const RINGS_CHANGED = 'Saved. Look at the rings once more.';
/** After a Yes to the first plan: the other plans, all in one last look. */
export const OTHER_PLANS = 'Saved. Now one last look at the other plans.';
/** The plan of a ring question that is on the screen (`plan_n`), as the server names it. */
export const planKey = (q) => { const p = isCountQuestion(q) && q.plans && (q.plans[q.plan_n || 0] || q.plans[0]); return p ? p.key : undefined; };
/** What an answer to a ring question is about: every plan it was asked with, and the plan the places were tapped on. */
export const answerPlans = (q) => (isCountQuestion(q) && q.plans ? { plans: q.plans.map((p) => p.key), plan: planKey(q) } : undefined);
/** The same ring question in a list read after an answer to it, when it still asks: its place in the list, else -1. */
export const stillAsked = (list, q) => (list || []).findIndex((x) => isCountQuestion(x) && x.id === q.id && !x.answer);

// ── "Are these walls?" (backend lib/plan_layer_questions.py): a layer that draws paired faces and is not a wall layer by name ──
// and the wall-legend questions asked the same way (backend lib/plan_wall_legend.py): two sheets that define one tag
// differently, a stud with no width, walls drawn off their legend's thickness
// and the walls no tag reaches, asked one question per thickness per set: a type is PICKED from the legend's types of that
// thickness (q.choices, pre-filled when there is one: q.prefill), or "None of these, or not all one type" (no), or "Not sure"
// and a tag whose leader ends where walls meet: the wall it names is PICKED from the walls it reaches (kind 'tag_wall')
// and a wall between two walls tagged differently past doors or windows: its type is PICKED (kind 'wall_between_types')
// and a printed room area nobody could name, or that the plan and the apartment table give two figures for: the room, or the
// figure, is PICKED (kinds 'room_name' and 'room_area', backend lib/plan_room_questions.py)
export const ROOM_KINDS = ['room_name', 'room_area'];
export const LAYER_KINDS = ['layer_confirm', 'legend_conflict', 'stud_width', 'legend_mismatch', 'wall_thickness', 'tag_wall',
  'wall_between_types', ...ROOM_KINDS];
export const isRoomQuestion = (q) => !!q && ROOM_KINDS.includes(q.kind);
export const isLayerQuestion = (q) => !!q && LAYER_KINDS.includes(q.kind);
export const isThicknessQuestion = (q) => !!q && q.kind === 'wall_thickness';
/** A question answered by picking one of its choices (a type for a thickness, a wall for a tag). */
export const isPickQuestion = (q) => !!q && (q.kind === 'wall_thickness' || q.kind === 'tag_wall'
  || q.kind === 'wall_between_types' || isRoomQuestion(q));
/** The choices of a thickness question in the order shown: the pre-filled one first. */
export function thicknessChoices(q) {
  const cs = (q && Array.isArray(q.choices)) ? q.choices : [];
  const pre = q && q.prefill;
  return pre ? [...cs.filter((c) => c.value === pre), ...cs.filter((c) => c.value !== pre)] : cs;
}

/** The list with the layer questions after it: yes / no questions like the others. An empty or failed list changes nothing. */
export function mergeLayers(spot, layers) {
  const c = layers && Array.isArray(layers.questions) ? layers.questions : [];
  if (!c.length) return spot;
  const base = spot || { state: 'none', questions: [], summary: {} };
  const state = mergedState(base.state);
  return { ...base, state, questions: [...(base.questions || []), ...c] };
}

/** What a button leaves behind on a layer question, in plain words. */
export const LAYER_ANSWER_NOTES = {
  yes: 'Yes: this layer is read as walls on every floor of this set the next time the drawings are read.',
  no: 'No: this layer is left out of the walls and not asked about again.',
  not_sure: 'Not sure: the walls of the floors it is on stay unconfirmed. It is asked again later.',
};

/** How many of the wall questions have an answer (yes, no or not sure), out of all of them. */
export function wallCounts(questions) {
  const w = (Array.isArray(questions) ? questions : []).filter(isWallQuestion);
  return { answered: w.filter((q) => q.answer === 'yes' || q.answer === 'no' || q.answer === 'not_sure').length, total: w.length };
}

/** "12 of 64 answered" - plain, for the wall questions only. */
export function wallProgressWords(questions) {
  const c = wallCounts(questions);
  return c.total ? `${c.answered} of ${c.total} answered` : '';
}

export function wallProgressShare(questions) {
  const c = wallCounts(questions);
  return c.total ? c.answered / c.total : 0;
}

/** What a button leaves behind, said in plain words under it, so nobody wonders what "No" does. */
export const WALL_ANSWER_NOTES = {
  yes: 'Yes: these walls are counted. A person confirmed them.',
  no: 'No: only the walls the drawings prove are counted. The takeoff says what you said of this place.',
  not_sure: 'Not sure: these walls are not counted. The takeoff says they are not confirmed.',
};

export const wallNote = (q) => {
  const n = q.answer === 'no' ? (q.taken_out || []).filter((l) => !l.open).length : 0;       // (`open`: one that is not out in this reading)
  return n ? `No: ${n} line${n === 1 ? ' is' : 's are'} taken out, and every other wall the drawings prove is counted.` : WALL_ANSWER_NOTES[q.answer];
};

/** Zoom steps for the big picture: times the width of the screen. */
export const ZOOM_LEVELS = [1, 1.5, 2, 3, 4, 6, 8, 12];
/** A ring a person is to tap is at least this wide on the screen when the tap picture opens. */
export const RING_PX = 36;
/** How much bigger the tap picture opens: `least`, or the first level at which its smallest ring (`share` of the picture's
 * width) is RING_PX in a box `w` wide. */
export const tapZoom = (least, w, share) => (!least || !share || !w ? least
  : ZOOM_LEVELS.find((z) => z >= least && w * z * share >= RING_PX) || ZOOM_LEVELS[ZOOM_LEVELS.length - 1]);
// A short, wide window (a phone on its side, a zoomed laptop page): the picture goes beside the question. Under 480 wide it is a phone
// held upright whose keyboard took the rest.
export const lowWindow = (w, h) => w >= 480 && w > h && h < 600;

export const zoomWidth = (viewWidth, zoom) => Math.round((Number(viewWidth) || 0) * (Number(zoom) || 1));
export function nextZoom(zoom, dir) {
  const i = ZOOM_LEVELS.indexOf(zoom);
  const j = Math.min(ZOOM_LEVELS.length - 1, Math.max(0, (i < 0 ? 0 : i) + (dir > 0 ? 1 : -1)));
  return ZOOM_LEVELS[j];
}

/** The first level of the big view of a picture that stands `inPage` wide on the page and `viewWidth` wide at level 1: the
 * smallest one that is at least half as big again. */
export const firstZoom = (viewWidth, inPage) => ZOOM_LEVELS.find((z) => viewWidth * z >= 1.5 * (Number(inPage) || 0)) || ZOOM_LEVELS[ZOOM_LEVELS.length - 1];

/** What to tell somebody while the app finds the places on the drawings. Honest: the server's own page count
 * and the time the pages already read took. Nothing is invented before one page is done. */
export function preparingWords(progress) {
  const p = progress || {};
  // Waiting its turn behind other jobs' work: the server's own words.
  if (p.waiting) return `${p.waiting} This starts by itself.`;
  const total = Number(p.pages_total) || 0;
  const done = Number(p.pages_done) || 0;
  const head = total ? `Looking at drawing ${Math.min(done + 1, total)} of ${total}` : 'Getting the questions ready';
  const left = Number(p.seconds_left);
  if (!Number.isFinite(left) || p.seconds_left == null) return `${head}. This takes a few minutes.`;
  if (left < 45) return `${head}. Less than a minute left.`;
  const m = Math.round(left / 60);
  return `${head}. About ${m} minute${m === 1 ? '' : 's'} left.`;
}

export function preparingShare(progress) {
  const p = progress || {};
  const total = Number(p.pages_total) || 0;
  return total ? Math.min(1, (Number(p.pages_done) || 0) / total) : 0;
}

/** What the app now reads by itself, said ONCE per tag however many floors it covers: one short line, and the per-floor
 *  sentences (the server's `says`, in building order) kept for a "More detail" tap. */
export function readByAppLines(summary) {
  const by = new Map();
  for (const r of ((summary && summary.read_by_app) || [])) {
    if (!r || !r.tag) continue;
    if (!by.has(r.tag)) by.set(r.tag, { details: [], noun: r.noun === 'door' || r.noun === 'window' ? r.noun : 'tag', answered: false });
    const it = by.get(r.tag);
    if (r.says) it.details.push(r.says);
    it.answered = it.answered || !!r.answered;
  }
  // answers are only spoken of where somebody gave one (the server's `answered`)
  return [...by.entries()].map(([tag, it]) => ({
    tag,
    line: `The app now reads the ${tag} ${it.noun}s by itself.${it.answered ? ' The earlier answers are kept on record.' : ''}`,
    details: it.details,
  }));
}

/** The screen when nothing is left to ask. */
export function doneWords(data) {
  const notAsked = ((data && data.summary && data.summary.not_asked) || []).length;
  const answered = ((data && data.questions) || []).some((q) => q && q.answer) || ((data && data.answered) || []).length > 0;
  return {                                   // nobody is thanked for answers nobody gave
    title: answered ? 'All done. Thank you.' : NOTHING_TO_ASK.title,
    body: answered ? 'Your answers are saved with your name and the date. The counts they finish now say '
      + '"Checked by" with your name.' : notAsked ? 'There is no question for you here now.' : NOTHING_TO_ASK.body,
    // one paragraph each: what could not be turned into a question, what could not be read, then each tag the app now reads
    extra: [
      notAsked ? `${notAsked} count${notAsked === 1 ? '' : 's'} could not be turned into a question here, `
        + 'so the app leaves it unconfirmed.' : '',
      unreadWords(data && data.summary),
    ].filter(Boolean).join(' '),
  };
}

export const NOTHING_TO_ASK = {
  title: 'Nothing to ask right now.',
  body: 'The takeoff shows what was counted, and says what could not be. If new drawings are read later and something is '
    + 'unclear, the question will show up here.',
};

/** Before a reading ever finished there is nothing to be sure about. */
export const NOT_READ_YET = {
  title: 'The drawings are not read yet.',
  body: 'When they are, anything the app is not sure about is shown here as a picture question.',
};

/** What a button does to the count, in one plain sentence under the buttons. */
export const SAVE_NOTE = 'Your answer is saved with your name and today\'s date.';

export const DRAWINGS_CHANGED = 'The drawings changed since this question was shown, so your answer was not saved. '
  + 'Look at the question again, then answer.';

/** A refusal that names who answered the same place since this screen loaded (a wall, column or layer question): the server's own words,
 * else ''. */
export function answeredSince(error) {
  const r = error && error.response;
  const d = r && r.status === 409 && r.data && r.data.detail;
  return d && typeof d === 'object' && typeof d.message === 'string' ? d.message : '';
}

/** Question `i` after an answer: the place's answer document moved on, so a correction from this screen names the new revision. */
export const withVersion = (questions, i, res) => (!res || !Number.isInteger(res.rev) ? questions
  : questions.map((q, k) => (k === i ? { ...q, rev: res.rev, evidence_hash: res.evidence_hash || q.evidence_hash } : q)));

export function failWords(error) {
  if (answeredSince(error)) return answeredSince(error);
  const status = error && error.response && error.response.status;
  // a deck-height 409 says which of three things happened (`code`), each in its own words
  const data = (error && error.response && error.response.data) || {};
  if (status === 409 && data.code === 'drawings_changed') return DRAWINGS_CHANGED;
  if (status === 409 && (data.code === 'answered_by_other' || data.code === 'refresh') && typeof data.detail === 'string') return data.detail;
  const detail = error && error.response && error.response.data && String(error.response.data.detail || '');
  if (status === 409 && /someone else answered/i.test(detail)) {
    return 'Someone else answered this since you loaded it. The list was reloaded: look at it again and answer.';
  }
  if (status === 409 && /question changed since it was shown/i.test(detail)) {
    return 'The answers or the circles on the drawing changed since this question was shown, so your answer was not saved. '
      + 'The list was reloaded: look at it again, then answer.';
  }
  if (status === 409) return 'This question is no longer open, so your answer was not saved. The drawings may have changed.';
  if (status === 403) return 'Only a company admin or a project manager can answer these questions.';
  return 'The answer was not saved. Check the internet and tap the button again.';
}

/** "Get the questions ready" did not start: nobody gave an answer there, so nothing is said about one. */
export const prepareFailWords = (error) => (error && error.response && error.response.status
  ? 'The app could not start. Tap the button again in a moment.'
  : 'The app could not start. Check the internet and tap the button again.');

/** An answer was refused and then no list came: said over whatever opens next. */
export const LAST_NOT_SAVED = 'Your last answer was not saved. The drawings may have changed.';

/** An answer to a question that has left the list, said over the NEXT question: it must not read as if it were about that one. */
export function goneWords(error) {
  const data = (error && error.response && error.response.data) || {};
  const own = answeredSince(error) || ((data.code === 'answered_by_other' || data.code === 'refresh') && typeof data.detail === 'string' ? data.detail : '');
  return own ? `About the question before this one: ${own}`
    : 'The question before this one is no longer open, so your answer to it was not saved. The drawings may have changed.';
}

/** The end screen when `n` answers were refused because their questions had left the list. */
export const goneDone = (n, others) => ({
  title: 'No more questions.',
  body: `${n === 1 ? '1 question is' : `${n} questions are`} no longer open, so your answer${n === 1 ? ' to it was' : 's to them were'} not saved. `
    + `The drawings may have changed.${others ? ' Your other answers are saved with your name and the date.' : ''}`,
});

/** The places tapped after a No did not arrive. Said beside their own buttons, while that question is still on the screen. */
export function placesFailWords(error) {
  const status = error && error.response && error.response.status;
  if (status === 409) return 'The drawings changed, so the places were not saved. Your No is saved. Tap "Skip" to go on.';
  return `The places ${status ? 'were not' : 'may not be'} saved. Your No is saved. Try again, or tap "Skip".`;
}

// ── "Tap the place that is wrong": the follow-up after a No on a wall question, which can be skipped ─────────────────────
// A tap is stored as a fraction (0 to 1) of the picture's width and height, from its top left, with what the person says of it (above;
// backend lib/plan_wall_confirm.make_answer, `missing_taps` and `missing_says`).
export const MAX_TAPS = 24;
export const TAP_TITLE = 'Tap the place that is wrong';

// ── "No, one has no circle": tap the tag on the floor picture; each place is then asked "which mark is it?" ──
export const TAG_TAP_TITLE = 'Tap each tag with no circle';
export const TAG_TAP_HELP = 'Tap the picture on every door or window tag that has no circle. You are then asked which mark '
  + 'each one is. Make sure to tap the tag itself.';
/** The same, for a floor whose question is only about the door tags or only about the window tags (the server's `tags`). */
export const tagTapHelp = (q) => (q && (q.tags === 'door' || q.tags === 'window')
  ? TAG_TAP_HELP.replace('door or window', q.tags) : TAG_TAP_HELP);

/** What came of the places a person tapped (server: `added`, `reopened`, `already`). A tap that changed nothing says so and
 * why, so nobody taps the same place again and wonders. */
export function tappedWords(res) {
  const r = res || {};
  const n = (Number(r.added) || 0) + (Number(r.reopened) || 0);
  const same = Number(r.already) || 0;
  const back = Number(r.reopened) || 0;
  const it = (k) => (k === 1 ? 'place' : 'places');
  const kept = same ? `${same} ${it(same)} you tapped ${same === 1 ? 'is' : 'are'} already counted or already waiting for an answer.` : '';
  if (!n) return kept ? `Nothing was added. ${kept}` : 'Nothing was added.';
  return [`Saved ${n} ${it(n)}. Next: which mark is ${n === 1 ? 'it' : 'each one'}?`,
    back ? `${back} of them had been answered before and ${back === 1 ? 'is' : 'are'} asked again.` : '', kept].filter(Boolean).join(' ');
}

/** The mark buttons: how many to a row, so every one is wide enough for a finger and for its own word. */
export const MARK_MIN_W = 84;
export function markColumns(marks, width, gap = 8) {
  const longest = Math.max(1, ...(marks || []).map((m) => String(m).length));
  const need = Math.max(MARK_MIN_W, 28 + 13 * longest);
  return Math.max(1, Math.min((marks || []).length || 1, Math.floor(((Number(width) || 0) + gap) / (need + gap))));
}
export const WHICH_MARK = 'Which mark is written in it?';
export const NO_MARK_THERE = 'Go back: it is not one of these';

/** "It is a tag": one button for each mark of the schedule. The value carries the mark. */
export const markValue = (mark) => `mark:${mark}`;
export const markOf = (value) => (String(value).startsWith('mark:') ? String(value).slice(5) : null);
/** A question about several floors' lists, or several places: answered in one call. */
export const answersMany = (q) => isGroupQuestion(q) || !!(q && q.members && q.members.length);
export const TAP_HELP = 'Then say what is wrong there: a wall is missing, or the line isn\'t a wall. You can skip this: your No is saved.';

// PLACES THE APP DID NOT COUNT WITHOUT ASKING (server `not_counted`): each is named with its reason and its picture, and one
// button counts it. A place a PERSON said is not a tag is listed too, with who and when. Undo leaves the place as if nobody had said anything ("not sure"): it is not a person's "this is no door".
const nounOf = (r) => (r.noun === 'door' || r.noun === 'window' ? r.noun : 'door or window');
export function notCountedTitle(rows) {
  const all = rows || [];
  const out = all.filter((r) => !r.counted).length;   // left out by the app, or by a person who said "Not a tag"
  const back = all.length - out;
  if (!back) return `Not counted, and why (${out})`;
  return out ? `Not counted, and why (${out}). Counted by a person (${back})` : `Counted by a person (${back})`;
}
export const notCountedHead = (r) => [r.floor, r.mark].filter(Boolean).join(', ');
export const notCountedSheet = (r) => (r.sheet ? `Sheet ${r.sheet}` : '');
// a person's own answer is shown as they gave it (who, what, when), so a mistaken one can be seen
export const notCountedReason = (r) => (r.counted && r.person && r.why ? `Counted. ${r.why}` : r.counted ? `Counted. A person said this is a real ${nounOf(r)}.` : String(r.why || ''));
export const notCountedButton = (r) => (r.counted || r.person ? 'Undo' : `Count it: this is a real ${nounOf(r)}`);
export const notCountedVerdict = (r) => (r.counted || r.person ? 'not_sure' : 'tag');

/** Where a picture of `ratio` (width / height) sits inside a box of boxW x boxH when it is shown whole (resizeMode contain). */
export function pictureRect(boxW, boxH, ratio) {
  const W = Number(boxW) || 0, H = Number(boxH) || 0, r = Number(ratio) > 0 ? Number(ratio) : 1;
  if (!(W > 0 && H > 0)) return { x: 0, y: 0, w: 0, h: 0 };
  const w = Math.min(W, H * r), h = w / r;
  return { x: (W - w) / 2, y: (H - h) / 2, w, h };
}

/** A press at (px, py) in the box -> the fraction of the picture, or null when the press landed beside the picture. */
export function tapFraction(px, py, boxW, boxH, ratio) {
  const r = pictureRect(boxW, boxH, ratio);
  if (!(r.w > 0 && r.h > 0)) return null;
  const fx = (px - r.x) / r.w, fy = (py - r.y) / r.h;
  if (!(fx >= 0 && fx <= 1 && fy >= 0 && fy <= 1)) return null;
  return { x: Math.round(fx * 10000) / 10000, y: Math.round(fy * 10000) / 10000 };
}

/** The box position of a stored fraction (for drawing the marker). */
export function tapPosition(tap, boxW, boxH, ratio) {
  const r = pictureRect(boxW, boxH, ratio);
  return { left: r.x + tap.x * r.w, top: r.y + tap.y * r.h };
}

/** Add a tap (at most MAX_TAPS). A press on or very near an existing marker removes it instead, so a wrong tap is undone
 *  by tapping it again. `near` is a fraction of the picture width. */
export function toggleTap(taps, tap, near = 0.03) {
  const list = Array.isArray(taps) ? taps : [];
  if (!tap) return list;
  const i = list.findIndex((t) => Math.hypot(t.x - tap.x, t.y - tap.y) <= near);
  if (i >= 0) return list.filter((_, j) => j !== i);
  return list.length >= MAX_TAPS ? list : [...list, tap];
}

export function tapWords(n) {
  if (!n) return 'No places marked yet.';
  return `${n} place${n === 1 ? '' : 's'} marked. Tap a marker to take it away.`;
}

// ── nobody gets stuck: "Skip this one", and what is said when an answer was not taken ───────────────────────────────────

/** Which picture this is: the question, the walls it was drawn with (geometry_hash), the slab notes it shows (evidence) and the places it
 * draws (picture_hash: a wall question can stand for several apartments).
 * A question that was skipped is remembered by it too, so one whose drawing changed is asked again. */
export const pictureKey = (q) => `${q.group_id}/${q.spot_id}/${q.geometry_hash || ''}/${q.evidence || ''}${q.picture_hash ? `/${q.picture_hash}` : ''}${circlesOf(q)}`;
/** The same for the picture itself: walls on several plans have one for each plan (`plan_n`), under one question. */
export const imageKey = (q) => `${pictureKey(q)}${q.plan_n ? `#plan${q.plan_n}` : ''}`;

/** The circles a floor question's picture shows (the server puts them after the "~" of `seen`): with other circles it is another picture. */
const circlesOf = (q) => (q.kind !== 'complete' && q.kind !== 'complete_group' ? ''
  : [...new Set([q, ...(q.members || [])].map((m) => String(m.seen || '').split('~')[1] || '').filter(Boolean))].map((c) => `/${c}`).join(''));

/** The button that always works: it sends nothing, so it needs neither the server nor the internet. */
export const SKIP = 'Skip this one';

/** The questions the person skipped that nobody has answered. `skipped`: a Set of pictureKey. */
export const skippedOpen = (questions, skipped) => (Array.isArray(questions) ? questions : [])
  .filter((q) => !q.answer && skipped.has(pictureKey(q)));

/** The question to show next, looking from `from` and going round once: first one nobody answered, then one left "Not sure"
 * at an earlier visit. A question the person skipped, or already saw to in this visit, does not come back by itself: -1 then, the
 * end screen, which says what is left. `skipped` and `seen` hold pictureKeys. */
export function nextOpen(questions, from = 0, skipped = new Set(), seen = new Set()) {
  const qs = Array.isArray(questions) ? questions : [];
  const find = (fits) => {
    for (let k = 0; k < qs.length; k += 1) {
      const i = (from + k) % qs.length;
      if (fits(qs[i], pictureKey(qs[i]))) return i;
    }
    return -1;
  };
  const i = find((q, key) => !q.answer && !skipped.has(key));
  return i >= 0 ? i : find((q, key) => q.answer === 'not_sure' && !seen.has(key));
}

/** A slab question that comes back "Not sure" for floors the person left "Not sure" in this visit (`floors`: a Set of floor keys): it was
 * seen, also when an answer to other floors changed which floors are asked together, and so its name. */
export const leftUnsure = (q, floors) => isDeckQuestion(q) && q.answer === 'not_sure' && !!(q.floor_keys || []).length
  && q.floor_keys.every((k) => floors.has(k));

/** Calls about ONE question reach the server in the order they were given, however slow the line: the next leaves when the one
 * before it has come back. (A slow Yes must not land after the No that corrected it.) `queue`: a Map; `send`: makes the call. */
export function inOrder(queue, id, send) {
  const before = queue.get(id);
  const mine = before ? before.then(() => send(), () => send()) : send();
  queue.set(id, mine);
  const done = () => { if (queue.get(id) === mine) queue.delete(id); };
  mine.then(done, done);
  return mine;
}

/** Two quick taps are one answer: this long after something new came on the screen, the answers to it can be pressed. */
export const SETTLE_MS = 700;

/** The end screen when questions were skipped. `maybe`: how many of them had an answer on its way that got no reply, so the
 * app cannot say it is open. */
export function skippedWords(n, maybe = 0) {
  const one = n === 1;
  const state = !maybe ? `${one ? 'It is' : 'They are'} still open.`
    : maybe >= n ? `The app does not know yet if your answer${one ? ' was' : 's were'} saved.`
      : `The app does not know yet if ${maybe === 1 ? 'one of your answers was' : `${maybe} of your answers were`} saved. The other${n - maybe === 1 ? ' is' : 's are'} still open.`;
  return {
    title: `You skipped ${n} question${one ? '' : 's'}.`,
    body: `${state} You can answer ${one ? 'it' : 'them'} now, or the next time you open this page.`,
    button: one ? 'Answer it now' : 'Answer them now',
  };
}

/** The line after "Skip this one". `kept`: it had an answer, and the change to it was refused. */
export const skippedLine = (maybe, kept) => (maybe ? 'Skipped. Your answer may be saved.'
  : kept ? 'Skipped. Your change is not saved.' : 'Skipped. It stays open.');

/** Does the list hold the answer that was sent? `sent`: { choice, revs, refused }. A slab answer is told by the floors' revision
 * numbers, which every save raises: a typed thickness is no option of the list. */
export function holdsAnswer(q, sent) {
  if (isSizeQuestion(q)) return q.picked === sent.choice;
  if ((isWallQuestion(q) || isPickQuestion(q)) && q.choices) return (q.answer === 'yes' ? `type:${q.choice}` : q.answer) === sent.choice;
  if (!isDeckQuestion(q)) return q.answer === sent.choice;
  if (q.answer === 'yes' && !!q.picked_option && q.picked_option === sent.choice) return true;
  const revs = (r) => JSON.stringify(Object.entries(r || {}).sort());
  return !sent.refused && revs(q.floor_revs) !== revs(sent.revs);
}

/** The questions that still hold an EARLIER answer than the last one the person gave: a change that did not arrive. `sent`: a Map of
 * pictureKey to what holdsAnswer takes. (With no answer at all, a question is simply open.) */
export const changesNotSaved = (questions, sent) => (Array.isArray(questions) ? questions : [])
  .filter((q) => !!q.answer && sent.has(pictureKey(q)) && !holdsAnswer(q, sent.get(pictureKey(q))));

/** The end screen for them. `maybe`: no reply yet, so the app cannot say it was not saved. */
export function changeWords(n, maybe) {
  const one = n === 1;
  return {
    title: maybe ? `Your change to ${one ? '1 question' : `${n} questions`} may not be saved.`
      : one ? 'Your change to 1 question was not saved.' : `Your changes to ${n} questions were not saved.`,
    body: `${maybe ? 'No reply came yet.' : `${one ? 'It still has its' : 'They still have their'} earlier answer.`} You can change ${one ? 'it' : 'them'} now.`,
    button: one ? 'Change it now' : 'Change them now',
  };
}

/** In the picture's place when it did not load. `what`: what cannot be given without it. */
export const pictureFailedWords = (deck) => (deck
  ? 'The picture did not load. You cannot confirm a thickness without it.'
  : 'The picture did not load. You need it to answer Yes or No.');

/** In the place of the help, which says what to look at in the picture. */
export const NO_PICTURE_HELP = `Tap "Try again". If the picture still does not come, tap "${SKIP}".`;

export const NO_PICTURE = 'There is no picture for this question.';

/** Beside the buttons when an answer was not taken: what happened, and the way on that always works. */
export function notTakenWords(error) {
  const status = error && error.response && error.response.status;
  const on = `Tap "${SKIP}" to go on.`;
  if (status === 409 || status === 403) return `${failWords(error)} ${on}`;
  if (status) return `Your answer was not saved. The app could not take it. Try again, or tap "${SKIP}".`;
  // no reply at all: it may have arrived. Answering again is safe, the latest answer counts
  return `Your answer may not be saved. The internet may be off. Try again, or tap "${SKIP}".`;
}

/** The same on a screen too short for it: the words must not cover the drawing. '' when the long ones carry a reason of their own. */
export function notTakenBrief(error) {
  const status = error && error.response && error.response.status;
  if (status === 409 || status === 403) return '';
  return `${status ? 'Not saved' : 'Maybe not saved'}. Try again, or tap "${SKIP}".`;
}
