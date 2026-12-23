/**
 * "Which size will you order?" (backend lib/plan_size_questions.py): the schedule gives a door or window type one width and
 * the floor plan prints another. Pure: no React, no network, so the same words are tested in node. The server writes every
 * word and picks the suggested size; this file only lays the answers out in rows.
 */

export const isSizeQuestion = (q) => !!q && q.kind === 'size' && Array.isArray(q.choices);

/** The answers in rows: the sizes first (two across), then the rest, "Not sure" always alone at the end. */
export function sizeRows(q) {
  if (!isSizeQuestion(q)) return [];
  const isSize = (c) => c.value === 'schedule' || /^plan/.test(c.value);
  const shown = q.choices.map((c) => ({ ...c, size: isSize(c), note: [c.suggested ? 'Suggested:' : '', c.small || ''].filter(Boolean).join(' ') }));
  const two = (list) => list.reduce((rows, c, i) => (i % 2 ? [...rows.slice(0, -1), [...rows[rows.length - 1], c]] : [...rows, [c]]), []);
  return [...two(shown.filter((c) => c.size)), ...two(shown.filter((c) => !c.size && c.value !== 'not_sure')),
    ...shown.filter((c) => c.value === 'not_sure').map((c) => [c])];
}

/** The words of the button that was tapped. */
export function sizeWords(q, value) {
  const c = isSizeQuestion(q) ? q.choices.find((x) => x.value === value) : null;
  return c ? c.text : '';
}

/** The list with the tapped button kept on its question, so it is marked when the person goes back to it. */
export const withPicked = (questions, index, value) => questions.map((x, i) => (i === index ? { ...x, picked: value } : x));
