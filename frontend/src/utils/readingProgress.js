// While the drawings are being read: the step in plain words, a bar, and how long is left.
//
// Everything here is a pure function of what GET .../plan-glyphs/status says (progress, estimate,
// last_result), so it is tested without a screen (readingProgress.test.cjs) and the screen only
// draws it. The server measures the time: `estimate.low_s` .. `estimate.high_s` is a RANGE of seconds
// made from the stage times of earlier readings (lib/plan_eta.py). This file never makes a number up:
//   - no estimate  -> it says we do not know yet, never a guess;
//   - a stage past its usual time (`estimate.overrun`) -> "taking longer than usual", never a countdown
//     that reaches zero while the work goes on;
//   - the bar only ever moves forward inside one reading (see `keepForward`).

/** The steps a person sees, in the order the reading does them. */
export const STEPS = [
  { key: 'plans', title: 'Reading the floor plans' },
  { key: 'agree', title: 'Checking that the drawings agree with each other' },
  { key: 'pipes', title: 'Finding pipes that run through floors' },
  { key: 'structure', title: 'Reading the structure' },
  { key: 'model', title: 'Building the 3D model' },
  { key: 'saving', title: 'Saving the results' },
];

/** The server's stage name -> the step it belongs to (every sheet stage is part of reading the floor plans). */
const STAGE_STEP = {
  set_health: 'agree', stacks: 'pipes', structure: 'structure', model3d: 'model', writing: 'saving',
};

export function stepKey(stage) {
  if (!stage) return null;
  return STAGE_STEP[stage] || 'plans';
}

const sheetsWord = (n) => (n === 1 ? 'sheet' : 'sheets');

/**
 * { key, title, detail } for the stage the reading is in. `detail` is a count where the server knows one:
 * pipe tags read out of the total, drawings checked out of the total, or sheets done.
 */
export function stepWords(stage, sub, sheets) {
  const key = stepKey(stage);
  if (!key) return { key: null, title: 'Getting started', detail: '' };
  const title = STEPS.find((s) => s.key === key).title;
  const total = Number(sub && sub.total) || 0;
  const done = Math.min(Number(sub && sub.done) || 0, total);
  let detail = '';
  if (sub && total > 0 && sub.stage === stage) {
    if (stage === 'stacks') detail = `Pipe tags read: ${done} of ${total}`;
    else if (stage === 'set_health') detail = `Drawings checked: ${done} of ${total}`;
  } else if (key === 'plans' && sheets && Number(sheets.total) > 0) {
    detail = `${Math.min(Number(sheets.done) || 0, Number(sheets.total))} of ${sheets.total} ${sheetsWord(sheets.total)} done`; // the server can count a step its plan did not list
  }
  return { key, title, detail };
}

/** Each step as done / now / next, from the step the reading is in. */
export function stepList(stage) {
  const here = stepKey(stage);
  const at = here ? STEPS.findIndex((s) => s.key === here) : -1;
  return STEPS.map((s, i) => ({ key: s.key, title: s.title, state: at < 0 ? 'next' : i < at ? 'done' : i === at ? 'now' : 'next' }));
}

const halves = (h) => {
  const whole = Math.floor(h);
  if (h % 1 === 0) return String(h);
  return whole === 0 ? 'half' : `${whole} and a half`;
};

/**
 * "about 20 to 30 minutes" from a range of seconds. The low end is rounded DOWN and the high end UP, so the
 * words never leave out the real range; to the minute up to 10 minutes, to 5 minutes up to 75, to the half hour
 * after that. '' when there is no range.
 */
export function rangeWords(lowS, highS) {
  const lo = Number(lowS);
  const hi = Number(highS);
  if (lowS == null || highS == null || !Number.isFinite(lo) || !Number.isFinite(hi) || lo < 0 || hi < lo) return '';
  const hm = hi / 60;
  if (hm <= 1.5) return 'about a minute';
  if (hm <= 75) {
    const g = hm <= 10 ? 1 : 5;
    const a = Math.max(1, Math.floor(lo / 60 / g) * g);
    const b = Math.max(a, Math.ceil(hm / g) * g);
    if (a === b) return `about ${a} ${a === 1 ? 'minute' : 'minutes'}`;
    return `about ${a} to ${b} minutes`;
  }
  const b = Math.max(1, Math.ceil(hi / 1800) / 2);
  if (lo < 3600) {                       // the low end stays in minutes (to the minute under 10, else to 5), never 0
    const g = lo < 600 ? 1 : 5;
    const m = Math.max(1, Math.floor(lo / 60 / g) * g);
    return `about ${m} ${m === 1 ? 'minute' : 'minutes'} to ${halves(b)} ${b === 1 ? 'hour' : 'hours'}`;
  }
  const a = Math.floor(lo / 1800) / 2;
  if (a === b) return `about ${halves(b)} ${b === 1 ? 'hour' : 'hours'}`;
  return `about ${halves(a)} to ${halves(b)} ${b === 1 ? 'hour' : 'hours'}`;
}

const CAVEAT = {
  this_project: 'Worked out from the last time this job was read.',
  other_projects: 'First time for this job, so this is a rough guess. It gets better as we go.',
  built_in: 'First time for this job, so this is a rough guess. It gets better as we go.',
};

/**
 * What the time-left area says. { line, overrunLine, caveat } - each '' when it has nothing true to say.
 * `estimate` is the status route's { low_s, high_s, basis, overrun, partial }.
 */
export function timeLeftWords(estimate) {
  const e = estimate && typeof estimate === 'object' ? estimate : null;
  const range = e ? rangeWords(e.low_s, e.high_s) : '';
  if (!range) {
    return { line: 'We will tell you how long it takes after the first steps are done.', overrunLine: '', caveat: '' };
  }
  const caveat = e.basis === 'this_project' && !e.partial ? CAVEAT.this_project
    : e.basis === 'other_projects' ? CAVEAT.other_projects : (e.basis === 'built_in' || e.partial ? CAVEAT.built_in : CAVEAT.this_project);
  if (e.overrun) {
    return { line: `Still ${range} left, maybe more.`, overrunLine: 'This step is taking longer than usual. We are still working on it.', caveat };
  }
  return { line: `${range.charAt(0).toUpperCase()}${range.slice(1)} left`, overrunLine: '', caveat };
}

/** "4:31 PM" for an ISO time; '' when it is not one. */
export function clockWords(iso) {
  const d = new Date(iso);
  if (!iso || Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });
}

/**
 * The reading is running: everything the progress block draws.
 *   { key, pct, fraction, step, steps, timeLine, overrunLine, caveat, leaveLine, startedAt }
 * `key` changes with each new reading (its start time): the bar may move back only then.
 * fraction comes from the server's time-based estimate; when there is none it falls back to sheets done of total,
 * and with neither the bar is "unknown" (fraction null) and the screen draws it as waiting, not as 0 percent.
 */
export function runningView(status) {
  const s = status && typeof status === 'object' ? status : {};
  const p = s.progress && typeof s.progress === 'object' ? s.progress : {};
  const est = s.estimate && typeof s.estimate === 'object' ? s.estimate : null;
  const total = Number(p.sheets_total) || 0;
  const done = Number(p.sheets_done) || 0;
  let fraction = est && est.fraction != null && Number.isFinite(Number(est.fraction)) ? Number(est.fraction) : null;
  if (fraction == null && total > 0) fraction = done / total;
  if (fraction != null) fraction = Math.max(0, Math.min(0.99, fraction));
  const t = timeLeftWords(est);
  return {
    key: p.started_at || (s.last_result && s.last_result.started_at) || 'reading',
    fraction,
    pct: fraction == null ? null : Math.round(fraction * 100),
    step: stepWords(p.stage, p.sub, { done, total }),
    steps: stepList(p.stage),
    timeLine: t.line,
    overrunLine: t.overrunLine,
    caveat: t.caveat,
    leaveLine: 'You can leave this screen. We will keep going.',
    startedAt: p.started_at || null,
  };
}

/** The bar never goes back inside one reading: a new estimate may be lower, the bar stays where it got to. */
export function keepForward(prev, key, fraction) {
  if (fraction == null) return prev && prev.key === key ? prev : { key, fraction: null };
  const best = prev && prev.key === key && prev.fraction != null ? Math.max(prev.fraction, fraction) : fraction;
  return { key, fraction: best };
}

/**
 * The reading stopped because the server that ran it ended (a restart or a crash). `lastResult.interrupted` is the
 * server's own word for it. { title, body, startLabel }.
 */
export function stoppedWords(lastResult, hasData) {
  const at = clockWords(lastResult && lastResult.stopped_at);
  // The server started it again twice and then gave up (lib.run_queue).
  if (lastResult && lastResult.gave_up) {
    return {
      title: 'The reading stopped',
      body: `The LeveLog server restarted every time this reading ran, so it was stopped. The LeveLog office has been told. ${hasData ? 'The lists below are from the reading before. ' : ''}You can tap the button to try again.`,
      startLabel: 'Start again',
    };
  }
  return {
    title: 'The reading stopped',
    body: `The LeveLog server was restarted${at ? `, and the last sign of the reading was at ${at}` : ''}. `
      + `${hasData ? 'The lists below are from the reading before. ' : ''}Tap the button to read the drawings again.`,
    startLabel: 'Start again',
  };
}
