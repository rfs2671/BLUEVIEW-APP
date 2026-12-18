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

/** The line on the Takeoff & Model screen: "8 quick questions would finish your counts", or '' for nothing to say. */
export function bannerWords(data) {
  const d = data || {};
  const open = Number(d.summary && d.summary.open) || 0;
  if (d.state === 'ready' && open > 0) {
    return open === 1 ? '1 quick question would finish your counts'
      : `${open} quick questions would finish your counts`;
  }
  if (d.state === 'needs_prepare') return 'A few counts need a person to look at the drawing';
  if (d.state === 'preparing') return 'Getting the questions ready';
  return '';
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

/** The screen when nothing is left to ask. */
export function doneWords(data) {
  const notAsked = ((data && data.summary && data.summary.not_asked) || []).length;
  return {
    title: 'All done. Thank you.',
    body: 'Your answers are saved with your name and the date. The counts they finish now say '
      + '"confirmed by a person from the drawing".',
    extra: notAsked ? `${notAsked} count${notAsked === 1 ? '' : 's'} could not be turned into a question here, `
      + 'so the app leaves it unconfirmed.' : '',
  };
}

export const NOTHING_TO_ASK = {
  title: 'Nothing to ask right now.',
  body: 'The app read every tag it needed to. If new drawings are read later and something is unclear, '
    + 'the question will show up here.',
};

/** What a button does to the count, in one plain sentence under the buttons. */
export const SAVE_NOTE = 'Your answer is saved with your name and today\'s date.';

export function failWords(error) {
  const status = error && error.response && error.response.status;
  if (status === 409) return 'This question is no longer open. The drawings may have changed. Going back to the list.';
  if (status === 403) return 'Only a company admin or a project manager can answer these questions.';
  return 'The answer was not saved. Check the internet and tap the button again.';
}
