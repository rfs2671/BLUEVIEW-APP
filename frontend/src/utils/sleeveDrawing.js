// Takeoff & Model -> "Sleeve drawing": the words and the small rules of the card (src/components/SleeveDrawing.jsx).
// Backend: lib/plan_sleeve_store.py (list_payload, floor_payload). Every drawing is a DRAFT FOR ENGINEER REVIEW: nothing here
// says a sheet is ready to build from, and the app's own hole size is called the app's, never the engineer's.

import { classifyFailure, shortDate, STATE_WORDS } from './planTools';

export const DRAFT_LINE = 'DRAFT FOR ENGINEER REVIEW. Do not build from this drawing until an engineer has checked it.';
export const LIST_COMING = 'Getting the list for this floor...';

const n = (k, one, many = `${one}s`) => `${k} ${k === 1 ? one : many}`;
export const cap = (t) => { const s = String(t || ''); return s.charAt(0).toUpperCase() + s.slice(1); };

/** The card among the results: { tone, badge, note, canOpen }. */
export function sleeveCard({ load, data, running, now }) {
  if (load === 'failed') return { tone: 'stop', badge: 'Could not load. Tap to try again.', note: '', canOpen: false };
  if (load === 'offline') return { tone: 'stop', badge: 'You are offline', note: '', canOpen: false };
  if (load === 'forbidden') return { tone: 'stop', badge: 'Your account cannot open this', note: '', canOpen: false };
  if (load === 'unavailable') return { tone: 'stop', badge: 'Not ready yet: coming soon', note: '', canOpen: false };
  if (load !== 'ok' || !data) return { tone: 'wait', badge: 'Checking...', note: '', canOpen: false };
  if (data.status === 'not_asked') {
    return { tone: 'info', badge: ownSheets(data).length ? 'This job already has a sleeve drawing' : 'Made when you ask for it', note: '', canOpen: true };
  }
  if (data.status === 'failed') return { tone: 'stop', badge: 'The sleeve drawing could not be made in the last reading', note: '', canOpen: false };
  if (data.status !== 'ready') {
    return { tone: running ? 'wait' : 'idle', badge: running ? 'Being made now. It is ready when the reading is done.' : 'Ready after the drawings are read again', note: '', canOpen: false };
  }
  const drawn = (data.floors || []).filter((f) => f.drawn);
  if (!drawn.length) return { tone: 'warn', badge: 'No floor could be drawn. Tap to see why.', note: '', canOpen: true };
  const decide = drawn.reduce((k, f) => k + (Number(f.decide) || 0), 0);
  const when = shortDate(data.made_at, now);
  return {
    tone: data.rule && data.rule.needed ? 'warn' : 'info',
    badge: data.rule && data.rule.needed ? `Draft of ${n(drawn.length, 'floor')}. Pick the hole size.` : `Draft of ${n(drawn.length, 'floor')} for the engineer`,
    note: [ductNote(drawn), electricNote(data), decide ? `${n(decide, 'thing')} an engineer must decide.` : '', when ? `Updated ${when}` : ''].filter(Boolean).join(' '),
    canOpen: true,
  };
}

// ── nobody asked for the drawing yet ─────────────────────────────────────────
export const HOLE_WORDS = 'Each hole is sized from the pipe that goes through it: the pipe size plus 2 inches, unless the drawings say otherwise. You can change it after.';
export const PLACE_WORDS = "The holes are measured from the building's grid lines, on every floor where the drawings show them.";
/** The job's own sleeve sheets, in words: ["Sleeves.pdf: floors 2, 3 and roof"]. */
export function ownSheets(data) {
  return ((data && data.own) || []).filter((o) => o && o.name).map((o) => {
    const f = (o.floors || []).map((x) => String(x).replace(/_/g, ' ').toLowerCase());
    const numbers = f.filter((x) => /^\d+$/.test(x));
    const words = f.length > 1 ? `${f.slice(0, -1).join(', ')} and ${f[f.length - 1]}` : f.join('');
    return `${o.name}${words ? `: ${numbers.length > 1 ? 'floors ' : numbers.length ? 'floor ' : ''}${words}` : ''}`;
  });
}

/** The outlets of fixtures and the holes of ducts, sprinkler and standpipe risers have counts of their own: they are never counted as sleeves. */
export function ductNote(floors) {
  const outlets = (floors || []).reduce((k, f) => k + (Number(f.outlets) || 0), 0);
  const read = (floors || []).filter((f) => f.ducts);
  const pipes = outlets ? `Pipes, ${n(outlets, 'fixture outlet')}` : 'Pipes';
  if (!read.length) return outlets ? `${pipes}. No ducts, no sprinkler.` : 'Plumbing only: no ducts, no sprinkler.';
  const holes = read.reduce((k, f) => k + (Number(f.ducts.placed) || 0), 0);
  return `${pipes}${holes ? `, and ${n(holes, 'hole')} for ducts and sprinkler risers` : '. No hole for a duct or a sprinkler riser could be placed'}.`;
}
export function ductLine(c) {
  if (!c) return '';
  // the size of the duct and the size of its hole are two things: a duct with its size printed may wait for the rule alone
  return [c.placed ? n(c.placed, 'duct or riser hole', 'duct and riser holes') : '', c.no_size ? `${c.no_size} of them with no duct or pipe size on the plans` : '', c.no_hole ? `${c.no_hole} with the size known and the size of the hole not yet` : '', c.not_placed ? `${n(c.not_placed, 'duct or riser', 'ducts and risers')} not placed` : ''].filter(Boolean).join(', ');
}

/** The holes people put in, on one floor: "1 electric riser and 2 other holes put in by a person". */
export function addedLine(f) {
  const electric = Number(f.electric) || 0;
  const other = (Number(f.added) || 0) - electric;
  const said = [electric ? n(electric, 'electric riser') : '', other > 0 ? n(other, electric ? 'other hole' : 'hole') : ''].filter(Boolean).join(' and ');
  const lost = Number(f.added_open) || 0;
  return [said ? `${said} put in by a person` : '', lost ? `${n(lost, 'added riser')} to show again` : ''].filter(Boolean).join(', ');
}
/** On the card: electric is never taken to be in the drawing. */
export function electricNote(data) {
  if (!data || !data.electric) return '';
  const put = (data.floors || []).some((f) => Number(f.electric) > 0);
  return put ? 'Electric risers: only those put in by a person.' : 'Electric risers are not in it.';
}

/** The holes numbered D-1, D-2 by trade: [{ title, rows }], none for a trade that has no hole. */
export function ductTables(rows) {
  const all = rows || [];
  return [['Mechanical: ducts', all.filter((r) => r.kind === 'duct')], ['Sprinkler and standpipe', all.filter((r) => r.kind !== 'duct')]].filter(([, l]) => l.length).map(([t, l]) => ({ title: `${t} (${l.length})`, rows: l }));
}

/** The floors to pick from, and the one that opens first: of those with dimensions and a framing plan to check against (else with sleeves), the one with
 *  the largest part of its pipes placed, the lowest of them; none drawn: the first. */
export function floorOptions(floors) {
  return (floors || []).map((f) => ({ key: f.key, label: cap(f.label), hint: `${cap(f.label)}. ${floorLine(f)}` }));
}
export function firstFloor(floors) {
  const all = floors || [];
  const drawn = all.filter((x) => x.drawn);
  const good = [(x) => x.dimensions && x.checked !== false, (x) => x.dimensions, () => true].map((ok) => drawn.filter(ok)).find((l) => l.length) || [];
  const share = (x) => { const p = Number(x.placed) || 0; return p / Math.max(1, p + (Number(x.not_placed) || 0)); };
  const f = good.reduce((a, b) => (a && share(a) >= share(b) ? a : b), null) || all[0];
  return f ? f.key : null;
}
/** The plumbing plans no floor could be made of, each with its own reason (the server's words); '' when there are none. */
export function noFloorSheets(data) {
  const s = (data && data.sheets_not_used) || [];
  if (s.length) return `Not used: ${s.join('. ')}.`;
  const old = (data && !data.sheets_not_used && data.sheets_without_a_floor) || [];      // a server of before: the sheets by name, all for one reason
  return old.length ? `Not used: ${old.join('; ')}. ${old.length === 1 ? 'Its title names' : 'Their titles name'} no floor that could be read.` : '';
}
/** The set this card shows: the one picked for the page when the sleeve drawing has it, else its own first. */
export function wantedSet(data, picked) {
  const sets = (data && data.sets) || [];
  return picked && sets.some((s) => s.track === picked) ? picked : null;
}

/** One line for a floor. What its drawing lacks comes first, in the server's words: a floor without one of its plans must not look better than a whole one. */
export function floorLine(f) {
  if (!f) return '';
  return [f.lacks, holesLine(f)].filter(Boolean).join(' ');
}
function holesLine(f) {
  if (!f.drawn) return ['No plan could be drawn', addedLine(f)].filter(Boolean).join(', ') + '.';
  return [f.placed || !((f.ducts && f.ducts.placed) || f.outlets) ? n(f.placed, 'sleeve') : 'No sleeve', f.no_size ? `${f.no_size} without a size` : '', f.no_service ? `${f.no_service} not known which pipe` : '', f.outlets ? n(f.outlets, 'fixture outlet') : '', f.outlets_not_placed ? `${n(f.outlets_not_placed, 'fixture')} with no place for the outlet` : '', f.decide ? `${n(f.decide, 'thing')} for the engineer` : '', f.confirm ? `${f.confirm} to confirm` : '', f.drops ? `${n(f.drops, 'drop')} without a hole` : '', f.not_placed ? `${f.not_placed} not placed` : '',
    ductLine(f.ducts), addedLine(f), f.checked === false ? 'not checked against columns and walls' : ''].filter(Boolean).join(', ') + '.';
}

// ── toilets, tubs, showers, floor drains ─────────────────────────────────────
export const OUTLETS_LINE = 'Drawn with a broken ring and numbered F-1, F-2. The plumber confirms the place and the size of each one.';
/** One outlet in the list. */
export function outletLine(o) {
  return `${[o.hole === 'size to confirm' ? o.hole : `hole ${o.hole}`, o.x, o.y, `known from: ${o.known}`].filter(Boolean).join(', ')}${o.doubt ? ' (?)' : ''}.`;
}

// ── the size of the holes ────────────────────────────────────────────────────
const FRACTIONS = { 0.25: '1/4', 0.5: '1/2', 0.75: '3/4' };
export function inchWords(v) {
  const x = Number(v);
  if (!Number.isFinite(x) || x <= 0) return '';
  const whole = Math.floor(x);
  const part = FRACTIONS[Math.round((x - whole) * 100) / 100] || '';
  return `${whole || ''}${whole && part ? ' ' : ''}${part} ${x <= 1 ? 'inch' : 'inches'}`;
}
export const RULE_TITLE = 'How big should the holes be?';
const PICK_ONCE = 'Pick once for the whole job. You can change it later. The engineer still has to agree.';
/** What the drawings themselves say, before anybody picks: their own rule, a note that is no rule for every pipe, or that none was read. */
export function ruleWhy(rule) {
  const own = rule && rule.project_note;
  if (own) return `The drawings have their own rule (${own.sheet}): "${own.quote}" You can use it, or pick another. The engineer still has to agree.`;
  const some = ((rule && rule.notes) || [])[0];
  if (some) return `A note on ${some.sheet || 'a sheet'} speaks of it, but gives no size for every pipe: "${some.quote}" ${PICK_ONCE}`;
  return `No note that could be read says it. ${PICK_ONCE}`;
}
export function ruleChoices(rule) {
  const own = Number(rule && rule.suggested_add_in) || 2;
  const all = [...new Set([1, 1.5, own, 3])].sort((a, b) => a - b);
  const note = rule && rule.project_note;
  const first = note ? [{ add_in: null, suggested: false, label: 'As the drawings say', hint: `${cap(note.text)}, from ${note.sheet}` }] : [];
  return first.concat(all.map((v) => ({ add_in: v, suggested: v === own, label: `Pipe + ${inchWords(v)}`, hint: `The hole is ${inchWords(v)} bigger than the pipe${v === own ? ". The app's suggestion, not the engineer's" : ''}` })));
}
/** Whether a choice is the rule in use. */
export function ruleIs(rule, addIn) {
  return addIn == null ? rule.source === 'project_note' : rule.source === 'user_choice' && Number(rule.add_in) === addIn;
}
export function ruleLine(rule) {
  if (!rule || rule.source === 'none' || !rule.source) return '';
  if (rule.source === 'project_note') return `Hole size: ${String(rule.words).replace(/^Hole = /, '')}`;
  const by = rule.by ? ` Picked by ${rule.by}.` : '';
  return `Hole size: the pipe size plus ${inchWords(rule.add_in)}, up to the next standard hole.${by}${Number(rule.add_in) === Number(rule.suggested_add_in) ? " It is the app's suggestion, not the engineer's." : ''}`;
}

// ── the pipes of a riser that stand too near one another ─────────────────────
export const SPREAD_MARK = 'SUGGESTED, NOT ON THE PLANS';
/** What a question about the whole set is about, for the line that says which answers are waited for. */
const HELPS = {
  hole_rule: 'how much larger than the pipe the hole is',
  riser_corner: 'the size in the corner between a riser and its branch',
  row_order: 'whether the pipes stand in the order of the note',
  row_pattern: 'whether the pipes of the other risers stand the same way',
};
/** "Answer this first: ..." : the open questions that can give the missing sizes, each with the floor that asks it; '' when there is none. */
export function helpsLine(helps) {
  const w = (helps || []).filter((h) => HELPS[h.id]).map((h) => `${HELPS[h.id]}${h.floor ? ` (asked on the ${h.floor})` : ''}`);
  if (!w.length) return '';
  return `${w.length === 1 ? 'The answer to this question' : 'The answers to these questions'} can give the missing sizes, and then the app can try: ${w.join('; ')}.`;
}
/** The box with the button: null when there is nothing to spread, or no hole has a size yet. { title, text, button, on } */
export function spreadBox(data) {
  const s = data && data.spread;
  if (!s || !s.risers || (data.rule && data.rule.needed && !s.on)) return null;
  const gap = inchWords(s.gap_in);
  const at = `${n(s.risers, 'riser')} on ${n(s.floors, 'floor')}`;
  if (!s.on && !s.sleeves) {
    return { on: false, title: 'Pipes drawn too close together', button: '',
      text: `At ${at} the plans draw the pipes closer than their holes fit. The app cannot show them moved apart yet: at each of them a pipe has no size, or there is no room. ${helpsLine(s.helps)}`.trim() };
  }
  if (!s.on) {
    return { on: false, title: 'Pipes drawn too close together', button: 'Show a suggested spread',
      text: `At ${at} the plans draw the pipes closer than their holes fit. The app can show them moved apart along their row, with ${gap} between the holes${s.left ? `, at ${s.risers - s.left} of them` : ''}. That is a suggestion for the engineer, not what the plans say. You can turn it off again.` };
  }
  const left = s.left ? ` ${s.left === 1 ? '1 riser is' : `${s.left} risers are`} left as the plans draw them, because they do not fit: the list for the engineer says why.` : '';
  return { on: true, title: SPREAD_MARK, button: 'Go back to the places on the plans',
    text: `${s.sleeves ? `${s.sleeves === 1 ? '1 sleeve is' : `${s.sleeves} sleeves are`} moved apart along their row, with ${gap} between the holes. The grey broken rings are where the plans draw them.` : 'No riser could be moved apart.'}${left} An engineer still decides.` };
}

// ── the questions ────────────────────────────────────────────────────────────
/** Picked numbers -> what is sent: the ids, or 'all' / 'none'. */
export function endsAnswer(choices, picked) {
  const ids = (choices || []).filter((c) => picked.has(c.id)).map((c) => c.id);
  if (!ids.length) return 'none';
  return ids.length === (choices || []).length ? 'all' : ids;
}
export const DROPS_LINE = 'Pipes the plans mark DROP that end on this floor. No hole: they are drawn with a thin broken ring, so a mistake can be seen.';
/** Whether a question comes with pieces of the drawing itself to page through. */
export const shownOnPlan = (q) => !!(q && q.pages && q.pages.length);
/** The pictures of a question, each with the choices whose numbers are on it: [{ sheet, floor, name, choices }]. */
export function questionPages(q) {
  const by = {};
  (q.choices || []).forEach((c) => { by[c.n] = c; });
  return (q.pages || []).map((p) => ({ ...p, choices: (p.n || []).map((n) => by[n]).filter(Boolean) }));
}
/** "2 of 15. Riser P-2, 2nd floor, P-302.00" under a picture. */
export const pageWords = (p, i, of) => `${of > 1 ? `${i + 1} of ${of}. ` : ''}${[p.name ? `Riser ${p.name}` : '', p.floor, p.sheet].filter(Boolean).join(', ')}`;
/** The pictures of a question as utils/lookedAt knows them. `made`: when the drawings were read; after another reading each is looked at again. */
export const pagesToLook = (q, made) => ({ plans: questionPages(q).map((_p, i) => ({ key: `${q.id}|${q.shown || ''}|${i}`, picture: String(made || 'now') })) });
/** The choices whose picture was up. */
export const lookedChoices = (q, plans, looked) => questionPages(q).flatMap((p, i) => (looked[plans[i].key] === plans[i].picture ? p.choices.map((c) => c.id) : []));
/** What is said beside the numbers while some of the places were not opened. */
export const leftOpen = (n) => (n ? ` ${n === 1 ? 'The place you did not open stays open and is asked again.' : `The ${n} places you did not open stay open and are asked again.`}` : '');
/** What is sent when some go through: their ids, in the order of the question. */
export const dropsThrough = (choices, picked) => (choices || []).filter((c) => picked.has(c.id)).map((c) => c.id);
/** One drop in the list. */
export const dropLine = (d) => `${d.note} on ${d.sheet}. No hole: ${d.why}.${d.check ? ' (?)' : ''}`;
/** What the open floor and its pictures were made of: they are fetched again when the drawings were read again, or when something was saved here. */
export function revisionOf(data, saved) {
  return `${(data && data.made_at) || ''}|${saved || 0}`;
}
/** The server's word that the screen was older than the drawing (409). */
export function isStale(error) {
  return !!(error && error.response && error.response.status === 409);
}
/** The questions still to answer: `given` = { id: the mark of what was shown } of those answered on this screen a moment ago. */
export const stillAsked = (questions, given) => (questions || []).filter((q) => !(given && given[q.id] !== undefined && given[q.id] === (q.shown || '')));

/**
 * SAVES STAND IN ONE LINE: each is sent when the one before it is in, so two quick taps never meet at the server. A second tap on what is being saved is the
 * same tap. `onBusy([what])`; `onDone()`: all of them are in, or the screen was older than the drawing: fetch what is there now.
 */
export function saveLine({ onBusy, onDone }) {
  let turn = Promise.resolve();
  let busy = [];
  let left = 0;
  let fetchIt = false;
  const save = (what, call, onWrong) => {
    if (busy.includes(what)) return turn;
    busy = [...busy, what];
    left += 1;
    onBusy(busy);
    turn = turn.then(async () => {
      try { await call(); fetchIt = true; } catch (e) {
        if (isStale(e)) fetchIt = true;
        if (onWrong) onWrong(e);
      }
      left -= 1;
      if (!left && fetchIt) { fetchIt = false; try { await onDone(); } catch (_e) { /* the floor says itself that it did not come */ } }
      busy = busy.filter((b) => b !== what);
      onBusy(busy);
    });
    return turn;
  };
  return { save };
}
export function answeredLine(a) {
  const v = a.value;
  const said = Array.isArray(v) && /^drops(:|$)/.test(a.id || '') ? `Not all: ${v.length}${a.of ? ` of ${a.of}` : ''} ${v.length === 1 ? 'goes' : 'go'} through${a.open ? `, ${a.open} not looked at and still open` : ''}` : Array.isArray(v) ? `${v.length}${a.of ? ` of ${a.of}` : ''} picked` : { yes: 'Yes', no: 'No', all: 'All of them', none: 'None of them', not_sure: 'Not sure, left to confirm' }[v] || String(v);
  return `${a.text || 'Question'} ${said}${a.by ? `, said ${a.by}` : ''}.${(a.aside || []).map((w) => ` ${w}`).join('')}`;
}

export function comparisonLine(c) {
  if (!c) return '';
  return [n(c.same, 'sleeve is', 'sleeves are') + ' in the same place', c.place_only ? `${c.place_only} at a place where we could not tell which pipe it is` : '', `${c.moved} moved`, c.outlets ? `${n(c.outlets, 'hole')} where this draft has the outlet of a fixture` : '', c.perhaps ? `${n(c.perhaps, 'hole')} near sleeves that could not be compared` : '', `${c.missing} only on the job's sheet`, `${c.extra} only on this draft`, c.not_compared ? `${c.not_compared} could not be compared (the service or the size is not known)` : '', c.other_trades ? `${n(c.other_trades, 'hole')} for ducts and other trades left aside${c.ducts ? `, ${c.ducts} of them where this draft has a duct or a sprinkler riser` : ''}` : '', c.wrong_size ? `${c.wrong_size} with another size` : ''].filter(Boolean).join(', ') + '.';
}

// ── the files ────────────────────────────────────────────────────────────────
/** The address of a file: floor null = every floor in one file. */
export function filePath(floor, file, set) {
  return `sleeve-drawings/${floor == null ? 'all' : encodeURIComponent(floor)}/${floor == null && file === 'sheet.pdf' ? 'sheets.pdf' : file}${set ? `?set=${encodeURIComponent(set)}` : ''}`;
}
/** The name a downloaded file gets. DRAFT is part of it. */
export function fileNameOf(path, day) {
  const [, floor, file] = String(path).split('?')[0].split('/');
  const where = floor === 'all' ? 'all_floors' : `floor_${decodeURIComponent(floor).replace(/[^A-Za-z0-9]+/g, '_')}`;
  return `Levelog_sleeves_DRAFT_${where}_${day}.${file.split('.').pop()}`;
}
export function fileErrorText(error) {
  const c = classifyFailure(error);
  if (c.state === 'unavailable') return 'This file could not be made. Read the drawings again, then try once more.';
  return c.state === 'failed' ? 'The file did not come. Try again.' : STATE_WORDS[c.state];
}
/** The save went out and nothing came back: it may have come through. Sent again, it is the same one (backend lib/plan_sleeve_added.py with_added). */
export const NO_ANSWER = 'No answer came back, so we do not know if it was saved. Check your internet, then save again. It is saved only once.';
export function saveErrorText(error) {
  const d = error && error.response && error.response.data && error.response.data.detail;
  if (error && error.response && [409, 422].includes(error.response.status) && typeof d === 'string') return d;
  const c = classifyFailure(error);
  if (c.state === 'offline' || c.slow) return NO_ANSWER;
  return c.state === 'failed' || c.state === 'unavailable' ? 'It was not saved. Try again.' : STATE_WORDS[c.state];
}
