/**
 * "Which size will you order?" (backend lib/plan_size_questions.py): the schedule gives a door or window type one width and
 * the floor plan prints another. Pure: no React, no network, so the same words are tested in node. The server writes every
 * word and picks the suggested size; this file only lays the answers out in rows.
 */
import { feetInches } from './slabPicker';

export const isSizeQuestion = (q) => !!q && q.kind === 'size' && Array.isArray(q.choices);

/** The button that opens the place to give a size neither sheet prints. Only while the architect is asked. */
export const ANOTHER = 'another';

/** The answers in rows: the sizes first (two across), then the rest, "Not sure" always alone at the end. `stacked` (large
 * letters, or a long size such as 965 mm (about 3'-2")): every button has the whole width. "Each door as the plan prints it"
 * is said with every size and has a row of its own. `pinned`: what stays on a phone's screen while the picture scrolls. */
export function sizeRows(q, stacked = false) {
  if (!isSizeQuestion(q)) return [];
  const isSize = (c) => c.value === 'schedule' || /^(plan|other):/.test(c.value);
  const shown = q.choices.map((c) => ({ ...c, size: isSize(c), note: [c.suggested ? 'Suggested:' : '', c.small || ''].filter(Boolean).join(' ') }));
  const two = (list) => list.reduce((rows, c, i) => (!stacked && i % 2 ? [...rows.slice(0, -1), [...rows[rows.length - 1], c]] : [...rows, [c]]), []);
  const rest = shown.filter((c) => !c.size && c.value !== 'not_sure' && c.value !== 'each');
  return [...two(shown.filter((c) => c.size).map((c) => ({ ...c, pinned: true }))), ...(isWaiting(q) ? [[{ value: ANOTHER, text: 'Another size', size: false, pinned: true, note: '' }]] : []),
    ...shown.filter((c) => c.value === 'each').map((c) => [c]), ...two(rest),
    ...shown.filter((c) => c.value === 'not_sure').map((c) => [c])];
}

/** The words of the button that was tapped. */
export function sizeWords(q, value) {
  const c = isSizeQuestion(q) ? q.choices.find((x) => x.value === value) : null;
  return c ? c.text : '';
}

/** Above the buttons of a question that has an answer: what is saved, and by whom when that came from the server. */
export function savedNote(q) {
  const said = sizeWords(q, q.picked);
  return said ? `Saved: ${said}${q.chosen_by ? `, by ${q.chosen_by}` : ''}.` : '';
}

/** The reply was lost on the way: a server that failed, or none at all. The answer may be saved, or not. */
export const isLostReply = (error) => {
  const status = error && error.response && error.response.status;
  return !status || status >= 500 || status === 408;
};

/** One size question as the server has it now, among those to answer and those that were chosen. null: it is not there. */
export const storedSize = (data, groupId) => [...((data && data.questions) || []), ...((data && data.answered_sizes) || [])]
  .find((x) => isSizeQuestion(x) && x.group_id === groupId) || null;

/** After a lost reply: the question with what is really saved for it; when that could not be read either, with nothing marked
 * as saved, because the screen does not know. */
export const afterLost = (questions, groupId, stored) => (questions || []).map((x) => (x.group_id !== groupId ? x
  : stored ? { ...x, ...stored, unknown: false } : { ...x, picked: null, chosen_by: '', unknown: true }));

/** What is said after a lost reply. `stored` is the question as read again, null when that failed too. */
export function lostWords(q, stored) {
  const type = q.name || `${/^window/i.test(q.kind_of || '') ? 'Window' : 'Door'} type ${q.tag}`;
  if (!stored) return `${type}: the app could not confirm that your answer was saved. Check the internet and tap the size again.`;
  const said = sizeWords(stored, stored.picked);
  return `${type}: your answer was not saved. ${said ? `What is saved now: ${said}${stored.chosen_by ? `, by ${stored.chosen_by}` : ''}.` : 'Nothing is saved yet.'} Tap your answer again.`;
}

/** The buttons as the server words them for a question that is, or is no longer, with the architect; a size that was given
 * is a button of its own. */
const reworded = (choices, value) => {
  const waits = value === 'architect';
  const said = { architect: waits ? 'Ask the architect again' : 'Ask the architect', not_sure: waits ? 'No answer yet' : 'Not sure' };
  const list = choices.map((c) => (said[c.value] ? { ...c, text: said[c.value] } : c));
  if (!givenInches(value) || list.some((c) => c.value === value)) return list;
  const at = list.findIndex((c) => c.value !== 'schedule' && !/^plan:/.test(c.value));
  return [...list.slice(0, at), { value, text: feetInches(givenInches(value)), small: 'the size that was given', suggested: false }, ...list.slice(at)];
};

/** The list with the tapped button kept on its question, so it is marked when the person goes back to it. */
export const withPicked = (questions, index, value) => questions.map((x, i) => (i === index
  ? { ...x, picked: value, ...(isSizeQuestion(x) ? { choices: reworded(x.choices, value), waiting: value === 'architect', chosen_by: '', mine: true, waiting_words: '', unknown: false } : {}) } : x));

/** "No answer yet" on a question that is with the architect: nothing was saved over it, and who asked stays said. */
export const staysAsked = (q, res, value) => isWaiting(q) && value === 'not_sure' && !!res && res.picked === 'architect';

/** What is said for a moment after a size was saved. The server's own words when somebody else had given the same answer. */
export const savedWords = (q, res, value) => (res && res.words) || (staysAsked(q, res, value) ? 'Still with the architect.'
  : `Saved: ${sizeWords(q, value) || feetInches(givenInches(value))}.`);

const NARROWEST = 12, WIDEST = 144;                        // the server refuses what is not between the two
export const givenInches = (value) => { const m = /^other:(\d+(?:\.\d+)?)$/.exec(String(value || '')); return m ? Number(m[1]) : 0; };
/** The size a person tapped together: { value, text }, or null while it is not one. */
export function givenSize(feet, inches, part = 0) {
  if (feet === null || inches === null) return null;
  const v = feet * 12 + inches + part;
  return v < NARROWEST || v > WIDEST ? null : { value: `other:${v}`, text: feetInches(v) };
}

/** A size that is a button already is that button's answer, not "a size neither sheet prints". */
export const asPrinted = (q, value) => (q.choices.find((c) => c.width_in && c.width_in === givenInches(value)) || { value }).value;

/** A question put to the architect stays on the list, and says so, until somebody gives what the architect said. */
export const isWaiting = (q) => isSizeQuestion(q) && q.picked === 'architect';
export const WAITING_TITLE = 'You asked the architect. What did the architect say?';
/** Over a question that waits: who asked, as the server says it. After the reader's own tap there are no such words yet. */
export const waitingTitle = (q) => q.waiting_words || (q.mine ? WAITING_TITLE : 'The architect was asked. What did the architect say?');
export const waitingOf = (questions) => (questions || []).filter(isWaiting);

export const SIZE_NOT_SURE = 'The doors are counted. The size stays "to settle" on the order list.';

/** The sizes left as "Not sure" (the ones waiting for the architect are said on their own). '' for none. */
export function sizeUnsureWords(questions) {
  const left = (questions || []).filter((q) => isSizeQuestion(q) && q.answer === 'not_sure' && !isWaiting(q));
  if (!left.length) return '';
  const what = left.every((q) => /^window/i.test(q.question || '')) ? 'windows' : 'doors';
  return `${left.length} size${left.length === 1 ? '' : 's'} left as Not sure. ${SIZE_NOT_SURE.replace('doors', what)}`;
}

/** The sizes a person has chosen, newest list from the server: [{ ...question }]. */
export const answeredSizes = (data) => ((data && data.answered_sizes) || []).filter((q) => isSizeQuestion(q) && q.chosen);

/** The finished screen's words when sizes were asked: what it says about counts is not true of a size. null: no size here.
 * "All done" only when every size is settled: not over one that waits, one left as "Not sure", or a type nobody was asked about
 * (the server names those in `sizes_left_out`). */
export function sizeDoneWords(data) {
  const questions = (data && data.questions) || [];
  const waiting = waitingOf(questions).length, left = (data && data.sizes_left_out) || '';
  const asked = waiting || answeredSizes(data).length || questions.some(isSizeQuestion);
  if (!asked && !left) return null;
  const others = Number(data && data.summary && data.summary.groups) || 0;
  if (!asked && !others) return { title: 'No questions now. Some sizes are not settled.', body: left };
  return {
    title: waiting ? `Saved. ${waiting === 1 ? 'One size is' : `${waiting} sizes are`} waiting for the architect.`
      : left || sizeUnsureWords(questions) ? 'Saved. Some sizes are not settled yet.' : 'All done. Thank you.',
    body: `Your answers are saved with your name and the date.${others || !answeredSizes(data).length ? '' : ' The sizes you chose are on the order list.'}${left ? ` ${left}` : ''}`,
  };
}

/** Under a chosen size: who chose it, or who saved what the architect answered. */
export const byWords = (q) => (q.chosen_by ? `${q.from_architect ? 'Saved' : 'Chosen'} by ${q.chosen_by}` : '');

/** The list with an answered size put back on it, so its saved answer can be changed. */
export const reopened = (data, q) => ({ ...data, state: 'ready',
  questions: [...((data && data.questions) || []).filter((x) => x.group_id !== q.group_id), q] });

/** The question is on screen to be looked at again: it already has an answer that settles it. */
export const isAnsweredSize = (q) => isSizeQuestion(q) && q.answer === 'yes';

/** Above a question whose last answer may be saved or not (short: Back and Help stand beside it on a phone). */
export const UNCONFIRMED = 'Not confirmed';

/** Above a question whose saved answer is being looked at again (short: Back and Help stand beside it on a phone): never "No questions left" over a question. */
export const CHANGING = 'Saved answer';
/** The same over a question that is opened again to give the architect's answer, when it was the last one. */
export const WITH_ARCHITECT = 'With the architect';

/** What is said when an answer to a size question was not saved: it names the type, so it is never read as another question's.
 * A 409 of the server says in its own words who already saved which size. */
export function sizeFailWords(q, error, others) {
  const r = error && error.response;
  const type = q && q.name ? q.name : q && q.tag ? `${/^window/i.test(q.kind_of || q.question || '') ? 'Window' : 'Door'} type ${q.tag}` : 'This question';
  const detail = r && r.data && typeof r.data.detail === 'string' ? r.data.detail : '';
  // a reply that is lost on the way may be of an answer that was saved: the screen does not say that it was not
  if (!r || (r.status !== 409 && r.status !== 403)) return `${type}: the app could not confirm that your answer was saved. Check the internet and tap the button again.`;
  if (r.status !== 409) return others(error);
  if (/was already /.test(detail)) return detail;
  if (/someone else answered/i.test(detail)) return `${type}: someone else answered this just now. Your answer was not saved. Look at it again.`;
  if (/no longer open/i.test(detail)) return `${type} is not a question any more: the drawings were read again. Your answer was not saved.`;
  return `${type}: the drawings changed since you opened this. Your answer was not saved. Look at it again, then answer.`;
}

/** After a refused answer: the same question as it now stands, on screen again. { data, index }, or null when it is gone. */
export function sameQuestion(data, groupId, shown) {
  const list = shown((data && data.questions) || [], data && data.summary);
  const at = list.findIndex((x) => x.group_id === groupId);
  if (at >= 0) return { data, index: at };
  const saved = answeredSizes(data).find((x) => x.group_id === groupId);
  if (!saved) return null;
  const again = reopened(data, saved);
  return { data: again, index: shown(again.questions, again.summary).length - 1 };
}

/** The way back in, on Takeoff & Model, when nothing is left to ask. null when no size was ever chosen. */
export function sizesBanner(data) {
  const n = answeredSizes(data).length;
  if (!n) return null;
  return { words: `${n} size${n === 1 ? '' : 's'} chosen by a person`, small: 'See what was chosen and by whom, or change it.',
    button: 'See or change', primary: false };
}
