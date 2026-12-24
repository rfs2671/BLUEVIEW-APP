// Run: node src/utils/readingProgress.test.cjs
// While the drawings are read: the step in plain words, a bar that only moves forward, a time-left RANGE the
// server measured, "taking longer than usual" instead of a countdown that ends early, and a reading that
// STOPPED with the server being said so (never a bar that spins). Control on main: the module is missing.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}

const R = loadEsm('src/utils/readingProgress.js');
const P = loadEsm('src/utils/planTools.js');

// ── the time, as a range, in words ───────────────────────────────────────────
ok(R.rangeWords(1200, 1800) === 'about 20 to 30 minutes', 'a range of minutes');
ok(R.rangeWords(1230, 1790) === 'about 20 to 30 minutes', 'the low end rounds down, the high end up: the words never leave out the range');
ok(R.rangeWords(185, 400) === 'about 3 to 7 minutes', 'under ten minutes it is to the minute');
ok(R.rangeWords(30, 80) === 'about a minute', 'a minute or less is "about a minute", never "0 minutes"');
ok(R.rangeWords(600, 600) === 'about 10 minutes', 'a range that rounds to one number says one number');
ok(R.rangeWords(3600, 5400) === 'about 1 to 1 and a half hours', 'hours, in halves');
ok(R.rangeWords(5400, 9000) === 'about 1 and a half to 2 and a half hours', 'hours, both ends in halves');
ok(R.rangeWords(7200, 7200) === 'about 2 hours' && R.rangeWords(1800, 3700) === 'about 30 to 65 minutes', 'two hours; an hour and a bit stays in minutes');
ok(R.rangeWords(878, 4572) === 'about 10 minutes to 1 and a half hours', 'a low end under an hour stays in minutes, never "1 minutes"');
ok(R.rangeWords(1200, 5400) === 'about 20 minutes to 1 and a half hours', 'minutes to hours reads naturally');
ok(R.rangeWords(1200, 4600) !== '' && !/\b1 minutes\b/.test(R.rangeWords(60, 7200)) && R.rangeWords(60, 7200) === 'about 1 minute to 2 hours' && R.rangeWords(150, 7200) === 'about 2 minutes to 2 hours', 'plural unit, and a 1 minute low end is never shown as hours of nothing');
ok(R.rangeWords(1800, 3600 * 4.4) === 'about 30 minutes to 4 and a half hours' && R.rangeWords(3700, 9000) === 'about 1 to 2 and a half hours', 'low end at an hour or more is in hours');
ok(R.rangeWords(5400, 5400) === 'about 1 and a half hours' && R.rangeWords(3000, 3900) === 'about 50 to 65 minutes', 'collapsed and minute boundaries');
ok(R.rangeWords(null, 100) === '' && R.rangeWords(100, 50) === '' && R.rangeWords(NaN, NaN) === '' && R.rangeWords(-1, 5) === '', 'no range, no words');
const t0 = R.timeLeftWords({ low_s: 1200, high_s: 1800, basis: 'this_project', overrun: false });
ok(t0.line === 'About 20 to 30 minutes left' && t0.overrunLine === '' && /last time this job was read/.test(t0.caveat), 'with history: the range and where it comes from');
ok(/First time for this job, so this is a rough guess/.test(R.timeLeftWords({ low_s: 600, high_s: 2400, basis: 'other_projects' }).caveat)
  && /First time for this job, so this is a rough guess/.test(R.timeLeftWords({ low_s: 600, high_s: 2400, basis: 'built_in' }).caveat),
  'with no history of this job the guess says it is a guess');
const tOver = R.timeLeftWords({ low_s: 300, high_s: 900, basis: 'this_project', overrun: true });
ok(/taking longer than usual/.test(tOver.overrunLine) && /maybe more/.test(tOver.line) && !/^About/.test(tOver.line),
  'a step past its usual time says so and does not count down');
const tNone = R.timeLeftWords(null);
ok(/will tell you how long/.test(tNone.line) && tNone.caveat === '' && !/\d/.test(tNone.line), 'no estimate: it says it does not know yet, with no number');
ok(!/\b0 minutes?\b/.test(R.timeLeftWords({ low_s: 30, high_s: 60, basis: 'this_project' }).line), 'never "0 minutes left"');

// ── the step ─────────────────────────────────────────────────────────────────
ok(R.stepWords('floors', null, { done: 3, total: 14 }).title === 'Reading the floor plans'
  && R.stepWords('floors', null, { done: 3, total: 14 }).detail === '3 of 14 sheets done', 'sheet stages: reading the floor plans, sheets done of total');
ok(R.stepWords('stacks', { stage: 'stacks', done: 120, total: 400 }).title === 'Finding pipes that run through floors'
  && R.stepWords('stacks', { stage: 'stacks', done: 120, total: 400 }).detail === 'Pipe tags read: 120 of 400', 'pipes: the tags read out of the total');
ok(R.stepWords('set_health', { stage: 'set_health', done: 40, total: 110 }).detail === 'Drawings checked: 40 of 110', 'checking: drawings checked of total');
ok(R.stepWords('model3d').title === 'Building the 3D model' && R.stepWords('writing').title === 'Saving the results'
  && R.stepWords(null).title === 'Getting started' && R.stepWords('structure').title === 'Reading the structure', 'the other steps, and the start');
ok(R.stepWords('stacks', { stage: 'set_health', done: 1, total: 2 }).detail === '', 'a count that belongs to another step is not shown');
ok(R.stepWords('stacks', { stage: 'stacks', done: 900, total: 400 }).detail === 'Pipe tags read: 400 of 400', 'a count never says more than the total');
ok(R.stepWords('floors', null, { done: 6, total: 5 }).detail === '5 of 5 sheets done', 'sheets done never exceed the sheets planned');
const sl = R.stepList('stacks').map((s) => s.state).join();
ok(sl === 'done,done,now,next,next,next', 'the list: what is done, what is now, what is to come');
ok(R.stepList(null).every((s) => s.state === 'next') && R.stepList('door')[0].state === 'now', 'before any stage nothing is done; the early stages are the first step');

// ── the view and the bar ─────────────────────────────────────────────────────
const status = (o) => ({ running: true, progress: { started_at: '2026-12-17T22:16:00Z', stage: 'stacks', sheets_done: 12, sheets_total: 14,
  sub: { stage: 'stacks', done: 100, total: 400 } }, estimate: { low_s: 1200, high_s: 1800, basis: 'this_project', overrun: false, fraction: 0.42 }, ...o });
const v = R.runningView(status());
ok(v.pct === 42 && v.fraction === 0.42 && v.timeLine === 'About 20 to 30 minutes left' && v.step.detail === 'Pipe tags read: 100 of 400'
  && v.leaveLine === 'You can leave this screen. We will keep going.', 'the view: bar from the server\'s time-based fraction, the range, the step, and that you can leave');
ok(R.runningView(status({ estimate: null })).pct === 86, 'with no estimate the bar falls back to sheets done of total');
ok(R.runningView({ running: true, progress: { started_at: 'x' } }).pct === null && R.runningView({ running: true }).step.title === 'Getting started',
  'with nothing to go on the bar is unknown (not 0 percent) and the step is "Getting started"');
ok(R.runningView(status({ estimate: { low_s: 10, high_s: 20, fraction: 1.7 } })).pct === 99, 'the bar is never full while the reading runs');
ok(R.runningView(status({ estimate: { low_s: 10, high_s: 20, fraction: -3 } })).pct === 0, 'nor below zero');
let kept = R.keepForward(null, 'a', 0.30);
kept = R.keepForward(kept, 'a', 0.50);
kept = R.keepForward(kept, 'a', 0.40);
ok(kept.fraction === 0.5, 'the bar never goes back inside one reading, even when the estimate is revised up');
ok(R.keepForward(kept, 'b', 0.05).fraction === 0.05, 'a new reading starts the bar again');
ok(R.keepForward(kept, 'a', null).fraction === 0.5, 'an estimate that disappears does not empty the bar');

// ── a reading that stopped ───────────────────────────────────────────────────
const stoppedStatus = { running: false, rows: 5, last_written_at: '2026-12-15T10:00:00Z',
  last_result: { result: 'unknown', interrupted: true, stopped_at: '2026-12-17T22:31:30Z', started_at: '2026-12-17T22:16:00Z' }, reindex_in_flight: [] };
const d = P.describePlanReading(stoppedStatus);
ok(d.interrupted === true && d.running === false && d.failedLast === true, 'the reading reports itself stopped, and not running');
const h = P.readingHero({ load: 'ok', reading: d, mayRun: true, online: true });
ok(h.kind === 'failed' && h.title === 'The reading stopped' && h.button.label === 'Start again' && h.button.action === 'run' && !h.button.disabled,
  'stopped: a plain title and a button to start again');
ok(/server was restarted/.test(h.body) && /\d:\d\d/.test(h.body) && /from the reading before/.test(h.body) && /read the drawings again/.test(h.body),
  'stopped: says why, when it was last seen, that the old lists stand, and what to do');
const hNone = P.readingHero({ load: 'ok', reading: P.describePlanReading({ ...stoppedStatus, rows: 0, last_written_at: null }), mayRun: true, online: true });
ok(hNone.kind === 'failed' && !/from the reading before/.test(hNone.body), 'stopped with nothing read before: no claim of old lists');
ok(P.readingHero({ load: 'ok', reading: d, mayRun: false, online: true }).button === null, 'stopped, and the person may not run it: no button, who to ask');
ok(P.describePlanReading({ running: true, last_result: { result: 'running' } }).interrupted === false
  && P.describePlanReading({ running: false, last_result: { result: 'ok', ended_at: '2026-12-15T10:40:00Z' } }).interrupted === false
  && P.describePlanReading(null).interrupted === false, 'a running reading, a finished one and none are not "stopped"');
ok(P.describePlanReading({ running: true, last_result: { result: 'unknown', interrupted: true } }).interrupted === false,
  'a reading that is running again is not shown as stopped');

// ── the screen: one mount, and the words are big and plain ───────────────────
const screen = read('app/projects/[id]/plan-tools.jsx');
const comp = read('src/components/ReadingProgress.jsx');
ok((screen.match(/<ReadingProgress /g) || []).length === 1 && /hero\.kind === 'reading' \? <ReadingProgress status=\{readingPart\.data\}/.test(screen),
  'the screen mounts the progress block once, for the reading state, with the status it already loads');
ok(/useReadingWatch\(projectId, allowed, \(\) => reloadReading\(\{ quiet: true \}\)\)/.test(screen) && /TICK_MS = 10000;/.test(read('src/hooks/useReadingWatch.js')), 'a running reading is looked at again every ten seconds');
ok(/useFollow\(readingPart, waiting \|\| answerLost, useCallback\(\(\) => \{ reloadReading\(\{ quiet: true \}\); \}/.test(screen) && /setInterval\(look, 10000\)/.test(screen), 'and so is one that waits its turn, or whose start got no answer');
const sizes = [...comp.matchAll(/fontSize: (\d+)/g)].map((m) => Number(m[1]));
ok(sizes.length >= 6 && Math.min(...sizes) >= 16, `no word in the progress block is under 16 points (smallest: ${Math.min(...sizes)})`);
ok(/accessibilityRole="progressbar"/.test(comp) && /accessibilityLiveRegion="polite"/.test(comp), 'the bar is a progress bar for a screen reader, and the words are announced politely');
ok(/useTheme\(\)/.test(comp) && !/#[0-9a-fA-F]{3,8}\b/.test(comp), 'it takes its colours from the theme (light and dark), none pinned');
const BANNED = /\b(track|registration|residual|sigma|sensitivity|refused|verified|modelled|inconsisten\w*|glyphs?|stage|tolerance|post-CO|filed set)\b|\bpass(ed|es)?\b|\bfail(ed|s|ure)?\b|accurate|guarantee|\bETA\b/i;
const everyWord = [...R.STEPS.map((s) => s.title), v.timeLine, v.caveat, v.leaveLine, t0.line, t0.caveat, tOver.line, tOver.overrunLine, tNone.line,
  R.timeLeftWords({ low_s: 600, high_s: 2400, basis: 'built_in' }).caveat, R.timeLeftWords({ low_s: 600, high_s: 2400, basis: 'other_projects' }).caveat,
  h.title, h.body, h.button.label, hNone.body].join('\n');
ok(!BANNED.test(everyWord), `none of its words is jargon: ${(everyWord.match(BANNED) || ['clean'])[0]}`);

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
