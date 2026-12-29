// The places the server does not ask for one by one, because people always said such places are fine (backend/lib/plan_clash_learn.py). They stand in ONE closed line at the
// end of the list, with their pictures and one question for all of them: none leaves the list or its counts, and each can be opened and answered.
export const USUAL_LINE = 'usually-fine';
const text = (v) => (typeof v === 'string' ? v : '');

/** [{ one, many, line, ids }] as the server says; [] from one that says nothing of it. */
export const normalizeUsual = (body) => (Array.isArray(body && body.usual) ? body.usual : [])
  .filter((g) => g && typeof g === 'object' && Array.isArray(g.ids) && text(g.one) && text(g.many) && text(g.line))
  .map((g) => ({ one: g.one, many: g.many, line: g.line, ids: g.ids.map(String) }));

const joined = (parts) => (parts.length > 1 ? `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}` : parts[0] || '');

/**
 * { items, line }: the open list without those places, and the line that holds them (null: none). `keep`: the place that is open on the screen, which stays where
 * it is while a person looks at it.
 */
export function apartUsual(items, groups, keep) {
  const of = new Map();
  (groups || []).forEach((g) => g.ids.forEach((id) => { if (id !== keep) of.set(id, g); }));
  if (!of.size) return { items, line: null };
  const places = [];
  const take = (p) => { if (!of.has(p.id)) return true; places.push(p); return false; };
  const left = (items || []).flatMap((i) => {
    if (!i.places || !i.places.length) return take(i) ? [i] : [];
    const stay = i.places.filter(take);
    const gone = i.places.length - stay.length;
    return !gone ? [i] : stay.length ? [{ ...i, places: stay, ...(i.of ? { of: i.of - gone } : {}), above: `${gone} of these ${gone === 1 ? 'is' : 'are'} at the end of the list, under \u201cUsually fine\u201d.` }] : [];
  });
  if (!places.length) return { items, line: null };
  const count = new Map();
  places.forEach((p) => { const g = of.get(p.id); count.set(g, (count.get(g) || 0) + 1); });
  const words = joined([...count].map(([g, n]) => `${n} ${n === 1 ? g.one : g.many}`));
  const why = [...new Set([...count.keys()].map((g) => g.line))];
  const title = `Usually fine: ${words}`;
  // one place alone is a line like any other, that says why it is down here
  const line = places.length === 1 ? { ...places[0], above: `Usually fine. ${why[0]}`, usual: true }
    : { ...places[0], id: USUAL_LINE, title, place: why.join(' '), where: '', level: null, floorsText: '', story: [], detail: [], perFloor: [], more: false, above: '', places };
  return { items: left, line };
}

/** "3 of them are at the end of the list, under \u201cUsually fine\u201d."; '' without one. */
export const usualWords = (line) => {
  const n = line ? (line.places && line.places.length ? line.places.length : 1) : 0;
  return n ? `${n} of them ${n === 1 ? 'is' : 'are'} at the end of the list, under \u201cUsually fine\u201d.` : '';
};
