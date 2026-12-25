/**
 * Plain words and small rules for the few questions a person is asked about the drawings
 * (backend lib/plan_spot_questions.py). Pure: no React, no network, so the same words are tested in node.
 *
 * The server decides WHAT is asked (only places on the drawings the app could not read) and in what order
 * (what the answers finish). This file decides how it is said: one question at a time, a number such as
 * "3 of 8", and the sentence a person reads when they are done. Every word is for somebody who has never
 * used an app.
 */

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

/** Index of the next question still to answer, starting at `from`, going round once; -1 when none is left. */
export function nextToAnswer(questions, from = 0) {
  const qs = Array.isArray(questions) ? questions : [];
  const open = (q) => q.answer !== 'yes' && q.answer !== 'no';
  for (let k = 0; k < qs.length; k += 1) {
    const i = (from + k) % qs.length;
    if (open(qs[i]) && qs[i].answer !== 'not_sure') return i;
  }
  for (let k = 0; k < qs.length; k += 1) {
    const i = (from + k) % qs.length;
    if (open(qs[i])) return i;
  }
  return -1;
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
  const state = (base.state === 'none' || base.state === 'done') ? 'ready' : base.state;
  return { ...base, state, questions: numbered, ...extra };
}

/** The floors with full-height walls that have no slab question: each with its reason, ready to enter a thickness. */
export function noSlabRows(data) {
  const s = data && Array.isArray(data.deck_no_slab) ? data.deck_no_slab : [];
  return s.filter((x) => x && x.line && x.question_id && x.other);
}

export const NO_SLAB_TITLE = 'Wall square feet can\'t be worked out for these floors';

/** Every question has been given some answer (yes, no or not sure). */
export const allAnswered = (questions) => (Array.isArray(questions) ? questions : []).every((q) => !!q.answer);

/** The box on Takeoff & Model that leads to the questions screen: { words, small, button, primary }, or null. The
 * earlier questions word it (bannerWords); with none, the wall-height ones do; with nothing to ask at all, floors that
 * have no slab question still get their way in. */
export function bannerFor(spot, deck) {
  const small = 'Each one is a picture and a yes or no. It takes a few seconds.';
  const words = bannerWords(spot);
  if (words) return { words, small, button: 'Answer the questions', primary: true };
  const open = ((deck && deck.questions) || []).filter((q) => !q.answer).length;
  if (open) {
    return { words: `${open} quick question${open === 1 ? '' : 's'} about wall heights`, small, button: 'Answer the questions', primary: true };
  }
  const n = noSlabRows(mergeDeck(null, deck)).length;
  if (!n) return null;
  return { words: `Wall square feet can\'t be worked out for ${n} floor${n === 1 ? '' : 's'}`,
    small: 'Open this to see why. If you know a slab thickness, you can enter it.', button: 'See why', primary: false, see: 'floors' };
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

/** How many questions this person will still be shown before the done screen: tags, floors, heights and walls together,
 * as the person sees them (a group of places that look the same is ONE question). A question already answered yes or no
 * is not shown again and is not counted. A "Not sure" IS shown again (the flow comes back to it after the others), so it
 * stays counted: the number goes down with every answer and never up, except when "No, let me look one by one" splits a
 * group into its places (then it says the new number). */
export function openCount(questions) {
  return (Array.isArray(questions) ? questions : []).filter((x) => x.answer !== 'yes' && x.answer !== 'no').length;
}

/** The ONE number a person sees at the top, on every kind of question of this flow: "4 questions left". There is no
 * "Question 1 of 6" and no "12 of 64 answered" beside it. */
export function leftWords(questions) {
  const open = openCount(questions);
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

/** The list with the wall questions (biggest first, as the server sent them) after it. The earlier questions keep their
 * own "Question 1 of 5": the walls count on their own ("12 of 64 answered"). A wall list that failed or is empty
 * changes nothing. */
export function mergeWalls(spot, walls) {
  const w = walls && Array.isArray(walls.questions) ? walls.questions : [];
  if (!w.length) return spot;
  const base = spot || { state: 'none', questions: [], summary: {} };
  const state = (base.state === 'none' || base.state === 'done') ? 'ready' : base.state;
  return { ...base, state, questions: [...(base.questions || []), ...w] };
}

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
  yes: 'Yes: these walls are counted as confirmed by you.',
  no: 'No: these walls are not counted. The takeoff says a person said walls are missing.',
  not_sure: 'Not sure: these walls are not counted. The takeoff says they are not confirmed.',
};

/** Zoom steps for the big picture: times the width of the screen. */
export const ZOOM_LEVELS = [1, 1.5, 2, 3, 4, 6, 8];
export const zoomWidth = (viewWidth, zoom) => Math.round((Number(viewWidth) || 0) * (Number(zoom) || 1));
export function nextZoom(zoom, dir) {
  const i = ZOOM_LEVELS.indexOf(zoom);
  const j = Math.min(ZOOM_LEVELS.length - 1, Math.max(0, (i < 0 ? 0 : i) + (dir > 0 ? 1 : -1)));
  return ZOOM_LEVELS[j];
}

/** What to tell somebody while the app finds the places on the drawings. Honest: the server's own page count
 * and the time the pages already read took. Nothing is invented before one page is done. */
export function preparingWords(progress) {
  const p = progress || {};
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
  return {
    title: 'All done. Thank you.',
    body: 'Your answers are saved with your name and the date. The counts they finish now say '
      + '"confirmed by a person from the drawing".',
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

/** What a button does to the count, in one plain sentence under the buttons. */
export const SAVE_NOTE = 'Your answer is saved with your name and today\'s date.';

export const DRAWINGS_CHANGED = 'The drawings changed since this question was shown, so your answer was not saved. '
  + 'Look at the question again, then answer.';

export function failWords(error) {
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
  if (status === 409) return 'This question is no longer open. The drawings may have changed. Going back to the list.';
  if (status === 403) return 'Only a company admin or a project manager can answer these questions.';
  return 'The answer was not saved. Check the internet and tap the button again.';
}

// ── "Tap where a wall is missing": the optional follow-up after a No on a wall question ──────────────────────────────────
// A tap is stored as a fraction (0 to 1) of the picture's width and height, from its top left. It counts nothing: it tells
// us where the tracing fails (backend lib/plan_wall_confirm.make_answer, `missing_taps`).
export const MAX_TAPS = 24;
export const TAP_TITLE = 'Tap where a wall is missing';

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
export const TAP_HELP = 'Tap the picture on each wall the blue lines miss. This is optional: you can skip it. '
  + 'It does not change any count; it only tells us where the app missed a wall.';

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
