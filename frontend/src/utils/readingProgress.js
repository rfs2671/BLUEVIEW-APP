// The one progress bar of a set of drawings: from the tap on Upload to the last result, in words.
//
// The SERVER works it out and keeps it (backend/lib/plan_set_run.py, GET .../plan-set-run): the step in plain
// words, the share of the work done, the time the results should be there (two times: a range), what moved it and
// why, and which result is ready when. So a closed app, a second person and every screen show the same. This file
// only turns it into words, as pure functions tested without a screen (readingProgress.test.cjs). It never makes a
// number up and never counts down by itself: between two answers of the server nothing moves.

const min = (m) => `${m} ${m === 1 ? 'minute' : 'minutes'}`;
const long = (m) => {
  if (m < 60) return min(m);
  const h = Math.floor(m / 60);
  return `${h} ${h === 1 ? 'hour' : 'hours'}${m % 60 ? ` ${m % 60}` : ''}`;
};

/**
 * "about 50 minutes to 1 hour 10" from a range of seconds. The low end is rounded DOWN and the high end UP, so the
 * words never leave out the real range: to the minute up to 10 minutes, to 5 minutes up to 3 hours, to the half
 * hour up to 12 hours, to the hour after that. '' when there is no range.
 */
export function rangeWords(lowS, highS) {
  const lo = Number(lowS);
  const hi = Number(highS);
  if (lowS == null || highS == null || !Number.isFinite(lo) || !Number.isFinite(hi) || lo < 0 || hi < lo) return '';
  if (hi <= 90) return 'about a minute';
  const grid = (m) => (m <= 10 ? 1 : m <= 180 ? 5 : m <= 720 ? 30 : 60);
  const b = Math.ceil(hi / 60 / grid(hi / 60)) * grid(hi / 60);
  const g = Math.min(grid(hi / 60), grid(lo / 60));
  const a = Math.min(b, Math.max(1, Math.floor(lo / 60 / g) * g));
  if (a === b) return `about ${long(a)}`;
  if (b < 60) return `about ${a} to ${min(b)}`;
  if (a >= 60 && a % 60 === 0 && b % 60 === 0) return `about ${a / 60} to ${long(b)}`;
  return `about ${long(a)} to ${long(b)}`;
}

/** "4:31 PM" for an ISO time; '' when it is not one. */
export function clockWords(iso) {
  const d = new Date(iso);
  if (!iso || Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });
}

const dayOf = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();

/**
 * "between 3:40 and 4:05 PM", "tomorrow between ...", "on Friday between ...": when a result should be there, by the
 * clock on the wall. Rounded to 5 minutes, outwards. '' without both times.
 */
export function betweenWords(fromIso, toIso, nowIso) {
  const a = new Date(fromIso);
  const b = new Date(toIso);
  const now = nowIso ? new Date(nowIso) : new Date();
  if (!fromIso || !toIso || Number.isNaN(a.getTime()) || Number.isNaN(b.getTime()) || Number.isNaN(now.getTime())) return '';
  const FIVE = 300000;
  const wide = b - a > 10 * 60000;
  const from = wide ? new Date(Math.max(Math.floor(a / FIVE) * FIVE, Math.min(+a, +now))) : a;
  const to = wide ? new Date(Math.ceil(b / FIVE) * FIVE) : b;
  const day = (d) => {
    const days = Math.round((dayOf(d) - dayOf(now)) / 86400000);
    return days <= 0 ? '' : days === 1 ? 'tomorrow' : `on ${d.toLocaleDateString('en-US', { weekday: 'long' })}`;
  };
  const x = clockWords(from);
  const y = clockWords(to);
  if (day(from) !== day(to)) return `between ${x}${day(from) ? ` ${day(from)}` : ''} and ${y} ${day(to)}`;
  const lead = day(to) ? `${day(to)} ` : '';
  if (x === y) return `${lead}at about ${x}`;
  return `${lead}between ${x.slice(-2) === y.slice(-2) ? x.slice(0, -3) : x} and ${y}`;
}

const cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : '');

/** Is there a bar to show: the work goes on, or waits for a file. */
export function isLive(run) {
  return !!run && (run.state === 'working' || run.state === 'waiting');
}

/** A run that ended is told about on the Files screen for a day. */
export function justEnded(run) {
  if (!run || (run.state !== 'done' && run.state !== 'stopped') || !run.ended_at) return false;
  const now = run.server_time ? new Date(run.server_time) : new Date();
  return now - new Date(run.ended_at) < 86400000;
}

/**
 * What stands beside "Read the drawings when all files are uploaded". `known`: the position of the switch means something:
 * somebody chose, or the server said whether the drawings of this job were read before. Until then no switch is drawn.
 */
export function readAfterChoice({ on, choice, readBefore, asked }) {
  if (on) return { known: true, hint: 'The lists, the 3D building, the problems to check and the picture questions are made by themselves.' };
  if (choice === null && readBefore == null) {
    return asked ? { known: true, hint: 'We could not check if the drawings of this job were read before. Turn this on to have them read when all files are in.' }
      : { known: false, hint: 'Checking if the drawings of this job were read before.' };
  }
  if (choice === null && readBefore) return { known: true, hint: 'Off, because the drawings of this job were read already. Turn it on, and they are read again together with the files you send.' };
  return { known: true, hint: 'Off: every sheet is kept and can be searched. You start the reading in Takeoff & Model.' };
}

const NAMES_SHOWN = 3;

/**
 * Files that were sent and are not here, and that nobody is sending now: { title, line, names, more, again, someHere }, else null.
 * There is no bar then: nothing goes on until a person sends them. `here`: setSending.sendingHere, what THIS phone sends or left
 * behind; that counts until the server has looked for itself.
 */
export function notArrived(run, here) {
  if (here && here.files) return null;
  const r = run && typeof run === 'object' ? run : null;
  const missing = r && Array.isArray(r.missing) ? r.missing : [];
  // the server has not looked since: it still thinks that they are coming
  const unseen = !isLive(r) || (r.state === 'working' && (r.sending || (r.step === 'send' && !missing.length)));
  const waits = r && !r.sending && (r.state === 'waiting' || (r.state === 'working' && r.needs_you) || (r.state === 'stopped' && (/not sent/.test(r.words || '') || r.files_here === 0)));
  const left = here && here.lost;
  const names = (unseen && left && left.length ? left : waits && missing) || [];
  if (!names.length) return null;
  const one = names.length === 1;
  const someHere = !!r && Number(r.files_here) > 0;
  return {
    title: one ? '1 file did not arrive' : `${names.length} files did not arrive`,
    line: someHere ? `The upload stopped before it finished. The lists and the 3D building wait for ${one ? 'it' : 'them'}.`
      : 'Nothing is being read yet. The upload stopped before it finished.',
    names: names.slice(0, NAMES_SHOWN),
    more: names.length > NAMES_SHOWN ? `and ${names.length - NAMES_SHOWN} more` : '',
    again: one ? 'Upload it again' : 'Upload them again',
    someHere,
  };
}

/** { waits: names that did not arrive and that nobody left out, out: [{ name, line }] that a person did } (components/FilesLeftOut.jsx). */
export function leftOutView(run) {
  const r = run && typeof run === 'object' ? run : {};
  const list = (x) => (Array.isArray(x) ? x : []);
  const waits = r.sending ? [] : [...new Set([...list(r.missing), ...(isLive(r) ? [] : list(r.never_came))])];
  return { waits, out: list(r.left_out).map((f) => ({ name: f.name, line: `${f.name} did not arrive. ${f.by ? `${f.by} said to go on without it.` : 'It was left out.'}` })) };
}

/** While this phone sends: { title, pct, line, keep }, else null. `page`: in a browser. */
export function sendingView(here, page) {
  if (!here || !here.files) return null;
  return {
    title: here.files === 1 ? 'Sending 1 file' : `Sending ${here.now} of ${here.files} files`,
    pct: here.pct,
    line: here.again ? 'The connection dropped. It is sent again by itself.' : '',
    keep: `Keep ${page ? 'this page' : 'the app'} open until ${here.files === 1 ? 'the file is' : 'all files are'} sent.`,
  };
}

/** "Ready between 3:40 and 4:05 PM" for one result of the run ('sheets' | 'results' | 'questions'), '' when it is there or not known. */
export function partWhen(run, key) {
  const p = isLive(run) && Array.isArray(run.parts) ? run.parts.find((x) => x.key === key) : null;
  if (!p || p.ready || run.asleep) return '';
  return cap(betweenWords(p.ready_from, p.ready_to, run.server_time) && `ready ${betweenWords(p.ready_from, p.ready_to, run.server_time)}`);
}

/**
 * Everything the block draws, from the server's `run`:
 *   { title, words, detail, pct, needsLine, timeLine, clockLine, roughLine, asleepLine, notes, steps, parts, leaveLine, state, live, gaps }
 * `sendingHere`: THIS screen is sending files. Nobody is told they can leave while files are still being sent.
 * `no_end`: the reading service is away and nobody can say how long. The server's `detail` says it, and no time is made up.
 * `gaps`: ready, but something that was sent is not in it. The server's words name it and are the title.
 */
export function progressView(run, job, sendingHere) {
  const r = run && typeof run === 'object' ? run : {};
  const live = isLive(r);
  const share = Number(r.bar);
  const pct = !Number.isFinite(share) ? null : r.state === 'done' ? 100 : Math.max(0, Math.min(99, Math.floor(share * 100)));
  const now = r.server_time ? new Date(r.server_time) : null;
  const left = (iso) => (iso && now ? (new Date(iso) - now) / 1000 : null);
  const range = live && r.ready_from && r.ready_to ? rangeWords(Math.max(0, left(r.ready_from)), left(r.ready_to)) : '';
  const when = range ? betweenWords(r.ready_from, r.ready_to, r.server_time) : '';
  // a file did not arrive, and the floor plans wait for a person: the server names it, and no time is known
  const needs = r.state === 'working' ? String(r.needs_you || '') : '';
  const sending = r.state === 'working' && !needs && (r.sending || r.step === 'send');
  return {
    live,
    state: r.state || 'working',
    gaps: r.state === 'done' && !!r.gaps,
    title: r.state === 'done' && r.gaps ? r.words : r.state === 'done' ? `The drawings${job ? ` for ${job}` : ''} are ready`
      : r.state === 'stopped' ? 'The reading stopped' : `Reading the drawings${job ? ` for ${job}` : ''}`,
    words: r.words || 'Getting started',
    detail: r.detail || '',
    pct: live || r.state === 'done' ? pct : null,
    needsLine: needs,
    timeLine: r.asleep || needs || r.no_end ? '' : range ? `${cap(range)} left` : r.state === 'working' ? 'We will say how long it takes in a moment.' : '',
    clockLine: r.asleep || !when ? '' : `Everything should be ready ${when}.`,
    roughLine: !r.asleep && range && r.rough ? 'This is a first estimate. It gets closer as more is done.' : '',
    asleepLine: r.asleep ? r.asleep_words || '' : '',
    notes: (Array.isArray(r.notes) ? r.notes : []).map((n) => ({ words: String(n.words || ''), at: clockWords(n.at) })).filter((n) => n.words),
    steps: (Array.isArray(r.steps) ? r.steps : []).map((s) => ({ key: s.key, title: s.words, state: r.state === 'waiting' && s.state === 'now' ? 'next' : s.state })),
    parts: (Array.isArray(r.parts) ? r.parts : []).map((p) => ({
      key: p.key, words: p.words, ready: !!p.ready,
      line: p.ready ? 'Ready. You can open it now.' : partWhen(r, p.key) || (live && p.waits ? 'Waits until every file is here.' : live ? 'Not ready yet.' : 'Not ready.'),
    })),
    mayLeave: live && !sendingHere && !sending && r.state !== 'waiting' && !needs,
    leaveLine: !live ? '' : sendingHere ? 'Keep this screen open until all files are sent. After that you can leave.'
      : sending ? 'Files are still being sent. Keep the screen that sends them open until all are in.'
      : r.state === 'waiting' || needs ? '' : 'You can leave this screen. We will keep going and tell you when it is ready.',
  };
}

/**
 * The reading stopped because the server that ran it ended (a restart or a crash). `lastResult.interrupted` is the
 * server's own word for it. { title, body, startLabel }; the screen names the button after the body, when it is there.
 */
export function stoppedWords(lastResult, hasData) {
  const at = clockWords(lastResult && lastResult.stopped_at);
  // The server started it again twice and then gave up (lib.run_queue).
  if (lastResult && lastResult.gave_up) {
    return {
      title: 'The reading stopped',
      body: `The LeveLog server restarted every time this reading ran, so it was stopped. The LeveLog office has been told.${hasData ? ' The lists below are from the reading before.' : ''}`,
      startLabel: 'Start again',
    };
  }
  return {
    title: 'The reading stopped',
    body: `The LeveLog server was restarted${at ? `, and the last sign of the reading was at ${at}` : ''}.`
      + `${hasData ? ' The lists below are from the reading before.' : ''}`,
    startLabel: 'Start again',
  };
}
