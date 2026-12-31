// Takeoff & Model -> Quantities -> "Only one trade or floor": the words and small rules of the list (src/components/TakeoffPick.jsx).
// Backend: lib/plan_takeoff_pick.py. Nothing is counted here: a number is shown as the server sent it, "at least" and all.

/** `takeoff.xlsx` or `takeoff.pdf` with what was picked in its address. */
export function pickedFile(file, jobs, floors) {
  const q = [['jobs', jobs], ['floors', floors]].filter(([, l]) => l.length).map(([k, l]) => `${k}=${l.map(encodeURIComponent).join(',')}`);
  return q.length ? `${file}?${q.join('&')}` : file;
}

/** A tap on a chip: in when it was out, out when it was in; the server's own order is kept. */
export function flipped(all, on, key) {
  return all.map((c) => c.key).filter((k) => (k === key ? !on.includes(k) : on.includes(k)));
}

/** "Sheetrock, Floor 3": what a file of these holds, for its name. */
export function pickedWords(choices, jobs, floors) {
  const say = (all, on) => all.filter((c) => on.includes(c.key)).map((c) => c.label);
  const j = say(choices.jobs, jobs);
  const f = say(choices.floors, floors);
  return [j.length > 3 ? `${j.length} trades` : j.join(', '), f.length > 3 ? `${f.length} floors` : f.join(', ')].filter(Boolean).join(', ');
}

/** The number of one row. A row without one says so, never a zero. */
export function amount(row) {
  if (row.qty === null || row.qty === undefined) return 'Not counted';
  const q = Number(row.qty);
  const n = q.toLocaleString('en-US', { maximumFractionDigits: 1 });
  const unit = row.unit === 'each' ? '' : ` ${row.unit}`;
  return `${row.at_least ? 'At least ' : ''}${n}${unit}${row.so_far ? ' so far, not settled' : ''}`;
}

/** The row's name without the "(at least)" its number already says. */
export function rowName(row) {
  return String(row.what || '').replace(/ \(at least\)$/, '');
}

/** What else is to be known of a number that stands on the plans, before its line. */
function beside(row) {
  const t = String(row.beside || '').trim();
  return t ? `${t.charAt(0).toUpperCase()}${t.slice(1)}${/[.!?]$/.test(t) ? ' ' : '. '}` : '';
}

/** Why a row is not finished, as one short sentence; the long story is in the files. A number that stands on the plans alone is finished:
 *  its line (`on_plans`) is shown whole, and `why` holds the same for the versions of the app that do not know it. */
export function rowWhy(row) {
  if (row.on_plans) return `${beside(row)}${row.on_plans}`;
  const t = String(row.why || '').replace(/^Not finished\.\s*/, '').replace(/^At least [\d,.]+ [a-z ]+ - (?=\S)/i, '')
    .replace(/^[\d,.]+ [a-z ]*counted so far, not settled: (?=\S)/i, '').trim();
  const first = t.split(/(?<=[a-z)\]]{2})[.;] (?=[A-Z0-9])/)[0].trim();
  const short = first.length > 170 ? `${first.slice(0, 160).replace(/\s+\S*$/, '')}...` : first;
  return short ? `${short.charAt(0).toUpperCase()}${short.slice(1)}${/[.!?]$/.test(short) ? '' : '.'}` : '';
}

/** What several rows give as their reason is said once, over the list: { said: [..], plans: the line of the numbers that stand on the
 *  plans or '', of(row): what is left to say under this row }. */
export function reasons(rows) {
  const n = new Map();
  const calm = (rows || []).filter((r) => r.on_plans);
  (rows || []).filter((r) => !r.on_plans).forEach((r) => { const w = rowWhy(r); if (w) n.set(w, (n.get(w) || 0) + 1); });
  const said = [...n].filter(([, k]) => k >= 3).map(([w]) => w);
  const plans = calm.length >= 3 ? calm[0].on_plans : '';
  return { said, plans, of: (r) => {
    const w = rowWhy(r);
    if (plans && r.on_plans) return `${beside(r)}${plans.split('. ')[0]}.`;
    return said.includes(w) ? '' : w;
  } };
}

/** [{ trade, rows }] in the order they came; a row with no number goes after those that have one. */
export function byTrade(rows) {
  const out = new Map();
  (rows || []).forEach((r) => {
    const k = r.set ? `${r.trade}, ${r.set}` : r.trade;
    if (!out.has(k)) out.set(k, []);
    out.get(k).push(r);
  });
  const none = (r) => (r.qty === null || r.qty === undefined ? 1 : 0);
  return [...out].map(([trade, l]) => ({ trade, rows: [...l].sort((a, b) => none(a) - none(b)) }));
}
