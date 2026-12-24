/**
 * "Which size will you order?" (backend lib/plan_size_questions.py): the schedule gives a door or window type one width and
 * the floor plan prints another. Pure: no React, no network, so the same words are tested in node. The server writes every
 * word and picks the suggested size; this file only lays the answers out in rows.
 */

export const isSizeQuestion = (q) => !!q && q.kind === 'size' && Array.isArray(q.choices);

/** The answers in rows: the sizes first (two across), then the rest, "Not sure" always alone at the end. `stacked` (large
 * letters, or a long size such as 965 mm (about 3'-2")): every button has the whole width. */
export function sizeRows(q, stacked = false) {
  if (!isSizeQuestion(q)) return [];
  const isSize = (c) => c.value === 'schedule' || /^plan/.test(c.value);
  const shown = q.choices.map((c) => ({ ...c, size: isSize(c), note: [c.suggested ? 'Suggested:' : '', c.small || ''].filter(Boolean).join(' ') }));
  const two = (list) => list.reduce((rows, c, i) => (!stacked && i % 2 ? [...rows.slice(0, -1), [...rows[rows.length - 1], c]] : [...rows, [c]]), []);
  return [...two(shown.filter((c) => c.size)), ...two(shown.filter((c) => !c.size && c.value !== 'not_sure')),
    ...shown.filter((c) => c.value === 'not_sure').map((c) => [c])];
}

/** The words of the button that was tapped. */
export function sizeWords(q, value) {
  const c = isSizeQuestion(q) ? q.choices.find((x) => x.value === value) : null;
  return c ? c.text : '';
}

/** The list with the tapped button kept on its question, so it is marked when the person goes back to it. */
export const withPicked = (questions, index, value) => questions.map((x, i) => (i === index
  ? { ...x, picked: value, ...(isSizeQuestion(x) ? { waiting: value === 'architect' } : {}) } : x));

/** A question put to the architect stays on the list, and says so, until somebody gives what the architect said. */
export const isWaiting = (q) => isSizeQuestion(q) && q.picked === 'architect';
export const WAITING_TITLE = 'You asked the architect. What did they say?';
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

/** The finished screen's words when sizes were asked: what it says about counts is not true of a size. null: no size here. */
export function sizeDoneWords(data) {
  const waiting = waitingOf((data && data.questions) || []).length;
  if (!waiting && !answeredSizes(data).length && !((data && data.questions) || []).some(isSizeQuestion)) return null;
  const others = Number(data && data.summary && data.summary.groups) || 0;
  return {
    title: waiting ? `Saved. ${waiting === 1 ? 'One size is' : `${waiting} sizes are`} waiting for the architect.` : 'All done. Thank you.',
    body: `Your answers are saved with your name and the date.${others || !answeredSizes(data).length ? '' : ' The sizes you chose are on the order list.'}`,
  };
}

/** The list with an answered size put back on it, so its saved answer can be changed. */
export const reopened = (data, q) => ({ ...data, state: 'ready',
  questions: [...((data && data.questions) || []).filter((x) => x.group_id !== q.group_id), q] });

/** The question is on screen to be looked at again: it already has an answer that settles it. */
export const isAnsweredSize = (q) => isSizeQuestion(q) && q.answer === 'yes';

/** The way back in, on Takeoff & Model, when nothing is left to ask. null when no size was ever chosen. */
export function sizesBanner(data) {
  const n = answeredSizes(data).length;
  if (!n) return null;
  return { words: `${n} size${n === 1 ? '' : 's'} chosen by a person`, small: 'See what was chosen and by whom, or change it.',
    button: 'See or change', primary: false };
}
