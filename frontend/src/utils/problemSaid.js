// What people said of the problems list, as the server tells it: nothing here needs another file, so the list's own words (planTools.js) can use it.
export const CHOICES = [
  { key: 'real_problem', label: 'Real problem' },
  { key: 'not_a_problem', label: 'Not a problem' },
  { key: 'ask_engineer', label: 'Ask the engineer' },
];
export const WORDS = Object.fromEntries(CHOICES.map((c) => [c.key, c.label]));
/** What a hatching is, when one question asks it for many places (hatchQuestions.js). */
export const HATCH_WORDS = { below: 'Concrete wall below', here: 'Concrete wall on this floor', not: 'Not concrete', not_sure: 'Not sure' };
export const text = (v) => (typeof v === 'string' ? v : '');
export const oneSaid = (a) => (a.hatch ? a : {
  rev: Number(a.rev) || 0, answer: WORDS[a.answer] ? a.answer : null, words: WORDS[a.answer] || '', note: text(a.note), by: text(a.by), role: text(a.role), day: text(a.day), mine: a.mine === true,
  engineer: text(a.engineer), before: a.before && typeof a.before === 'object' ? { said: text(a.before.said), note: text(a.before.note) } : null,
});

/** What the server's list says of answers: { said: {id: answer}, kept: [answers whose place left the list], unread } */
export function normalizeSaid(body) {
  const b = body && typeof body === 'object' ? body : {};
  const a = b.answers && typeof b.answers === 'object' ? b.answers : {};
  return { said: Object.fromEntries(Object.entries(a).filter(([, v]) => v && typeof v === 'object').map(([k, v]) => [k, oneSaid(v)])),
    kept: (Array.isArray(b.answers_kept) ? b.answers_kept : []).filter((k) => k && typeof k === 'object')
      .map((k) => ({ ...oneSaid(k), title: text(k.title), where: text(k.where), track: typeof k.track === 'string' ? k.track : null })),
    unread: b.answers_unread === true };
}

/** "12 to check, 3 answered"; '' while nothing is answered. */
export const toCheckWords = (t) => (t && t.answered ? `${t.open} to check, ${t.answered} answered` : '');
