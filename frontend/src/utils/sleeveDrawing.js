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
    note: [decide ? `${n(decide, 'thing')} an engineer must decide.` : '', when ? `Updated ${when}` : ''].filter(Boolean).join(' '),
    canOpen: true,
  };
}

/** The floors to pick from, and the one that opens first: the lowest with sleeves on it and dimensions, else with sleeves, else the first. */
export function floorOptions(floors) {
  return (floors || []).map((f) => ({ key: f.key, label: cap(f.label), hint: `${cap(f.label)}. ${floorLine(f)}` }));
}
export function firstFloor(floors) {
  const all = floors || [];
  const f = all.find((x) => x.drawn && x.dimensions) || all.find((x) => x.drawn) || all[0];
  return f ? f.key : null;
}
/** The set this card shows: the one picked for the page when the sleeve drawing has it, else its own first. */
export function wantedSet(data, picked) {
  const sets = (data && data.sets) || [];
  return picked && sets.some((s) => s.track === picked) ? picked : null;
}

export function floorLine(f) {
  if (!f) return '';
  if (!f.drawn) return 'No plan could be drawn.';
  return [n(f.placed, 'sleeve'), f.decide ? `${n(f.decide, 'thing')} for the engineer` : 'nothing for the engineer', f.not_placed ? `${f.not_placed} not placed` : ''].filter(Boolean).join(', ') + '.';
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
export const RULE_WHY = 'The drawings do not say. Pick once for the whole job. You can change it later. The engineer still has to agree.';
export function ruleChoices(rule) {
  const own = Number(rule && rule.suggested_add_in) || 2;
  const all = [...new Set([1, 1.5, own, 3])].sort((a, b) => a - b);
  return all.map((v) => ({ add_in: v, suggested: v === own, label: `Pipe + ${inchWords(v)}`, hint: `The hole is ${inchWords(v)} bigger than the pipe${v === own ? ". The app's suggestion, not the engineer's" : ''}` }));
}
export function ruleLine(rule) {
  if (!rule || rule.source === 'none' || !rule.source) return '';
  if (rule.source === 'project_note') return `Hole size: ${rule.words}`;
  const by = rule.by ? ` Picked by ${rule.by}.` : '';
  return `Hole size: the pipe size plus ${inchWords(rule.add_in)}, up to the next standard hole.${by}${Number(rule.add_in) === Number(rule.suggested_add_in) ? " It is the app's suggestion, not the engineer's." : ''}`;
}

// ── the questions ────────────────────────────────────────────────────────────
/** Picked numbers -> what is sent: the ids, or 'all' / 'none'. */
export function endsAnswer(choices, picked) {
  const ids = (choices || []).filter((c) => picked.has(c.id)).map((c) => c.id);
  if (!ids.length) return 'none';
  return ids.length === (choices || []).length ? 'all' : ids;
}
export function answeredLine(a) {
  const v = a.value;
  const said = Array.isArray(v) ? `${v.length}${a.of ? ` of ${a.of}` : ''} picked` : { yes: 'Yes', no: 'No', all: 'All of them', none: 'None of them' }[v] || String(v);
  return `${a.text || 'Question'} ${said}${a.by ? `, said ${a.by}` : ''}.`;
}

export function comparisonLine(c) {
  if (!c) return '';
  return [n(c.same, 'sleeve is', 'sleeves are') + ' in the same place', `${c.moved} moved`, `${c.missing} only on the job's sheet`, `${c.extra} only on this draft`, c.wrong_size ? `${c.wrong_size} with another size` : ''].filter(Boolean).join(', ') + '.';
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
export function saveErrorText(error) {
  const d = error && error.response && error.response.data && error.response.data.detail;
  if (error && error.response && [409, 422].includes(error.response.status) && typeof d === 'string') return d;
  const c = classifyFailure(error);
  return c.state === 'failed' || c.state === 'unavailable' ? 'It was not saved. Try again.' : STATE_WORDS[c.state];
}
