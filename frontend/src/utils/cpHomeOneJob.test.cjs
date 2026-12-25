/**
 * The CP's home shows the job he picked, and asks for it once.
 *
 * TWO JOBS, ONE SLOW ANSWER. He switches while the first job's logs are still
 * on their way; that answer lands last and used to paint the first job's Done
 * and Draft under the second job's name, until he left the screen.
 *
 * RUNS THE SCREEN'S OWN FUNCTIONS, cut out of index.jsx, with fake setters and
 * answers released by hand. The focus effect is stood in for by hand too: it
 * calls fetchProjectData when the selected project changes.
 *
 * Run:  node src/utils/cpHomeOneJob.test.cjs
 */
const fs = require('fs');
const path = require('path');

const src = fs.readFileSync(path.join(__dirname, '..', '..', 'app', 'logbooks', 'index.jsx'), 'utf8').replace(/\r\n/g, '\n');
const cut = (from, to) => {
  const at = src.indexOf(from);
  const end = src.indexOf(to, at);
  if (at < 0 || end < 0) throw new Error(`not found: ${at < 0 ? from : to}`);
  return src.slice(at, end);
};
const refAt = src.indexOf('  const shown = useRef(');
const reads = src.slice(refAt < 0 ? src.indexOf('  const fetchProjectData = async') : refAt,
  src.indexOf('  // ── WHOSE LOG IS THIS'));
const code = `${reads}\n${cut('  const sameSwitch = ', '  const getVisibleLogTypes')}
return { fetchProjectData, handleProjectSelect, handleToggleLogbook,
  readAgain: typeof readAgain === 'undefined' ? () => {} : readAgain };`;

let passed = 0;
let failed = 0;
const ok = (c, name) => { if (c) { passed += 1; } else { failed += 1; console.log(`  FAIL ${name}`); } };
const settle = async () => { for (let i = 0; i < 20; i += 1) await Promise.resolve(); };

const A = { id: 'A', name: 'First' };
const B = { id: 'B', name: 'Second' };

function home() {
  const state = {};
  const calls = [];
  const waiting = [];
  // Every request waits here until the test lets it through.
  const ask = (what) => (...args) => new Promise((resolve, reject) => {
    calls.push(`${what} ${args[0]}`);
    waiting.push({ what, job: args[0], resolve, reject });
  });
  const answers = (job) => ({
    logs: [{ id: job, log_type: 'daily_jobsite', status: job === 'A' ? 'submitted' : 'draft' }],
    alerts: { job }, scaffold: { scaffold_erected: job === 'A' },
    required: { required_logbooks: [job], activations: [{ log_type: 'hot_work', active: false }] },
    late: { late_workers: [{ company: job }], created: job === 'A' }, types: [],
    toggle: { required_logbooks: [`${job} switched`] },
  });
  const set = (k) => (v) => { state[k] = typeof v === 'function' ? v(state[k]) : v; };
  let screen;
  const env = {
    useRef: (v) => ({ current: v }),
    logbooksAPI: {
      getDayStatus: ask('logs'), getByProject: ask('logs'), getNotifications: ask('alerts'),
      getScaffoldInfo: ask('scaffold'), syncLateArrivals: ask('late'),
    },
    projectsAPI: { getRequiredLogbooks: ask('required') },
    logbookTypesAPI: { getAll: ask('types') },
    logbookActivationAPI: { set: ask('toggle') },
    logTypeStatus: (rows) => (rows && rows[0] ? rows[0].status : null),
    toast: { success() {}, error() {} },
    useAskAgain() {}, readOnly: false, today: '2026-01-02', console: { error() {} }, NO_ALERTS: { none: true }, NOT_READ: 'not read',
    setNotChecked: set('notChecked'),
    setLateArrivals: set('late'), setTodayLogs: set('logs'), setNotifications: set('alerts'),
    setRequiredLogbooks: set('required'), setLogTypeCatalog: set('types'), setLogsRead: set('read'),
    setScaffoldActive: set('scaffold'), setToolboxDoneThisWeek: set('toolbox'), setShowProjectPicker: set('picker'),
    setSelectedProject: (p) => {
      const changed = state.project !== p;
      state.project = p;
      if (changed) Promise.resolve().then(() => screen().fetchProjectData(p.id));   // the focus effect
    },
  };
  // eslint-disable-next-line no-new-func
  const make = () => new Function(...Object.keys(env), 'selectedProject', 'notChecked', code)(...Object.values(env), state.project, state.notChecked);
  // The ref outlives a render, as React's does.
  const kept = {};
  env.useRef = (v) => { if (!kept.ref) kept.ref = { current: v }; return kept.ref; };
  screen = make;
  const release = async (job, only) => {
    for (const w of waiting.splice(0)) {
      if ((w.job === job || (w.what === 'types' && job === 'types')) && (!only || only === w.what)) w.resolve(answers(w.job)[w.what]);
      else waiting.push(w);
    }
    await settle();
  };
  // Everything waiting is answered, but for the named reads, which fail.
  const answer = async (...failing) => {
    while (waiting.length) {
      for (const w of waiting.splice(0)) {
        const job = w.job || state.project.id;
        if (failing.includes(w.what) || failing.includes('all')) w.reject(new Error('no signal'));
        else w.resolve(answers(job)[w.what]);
      }
      // eslint-disable-next-line no-await-in-loop
      await settle();
    }
  };
  return { state, calls, release, answer, waiting, screen: () => screen(), pick: async (p) => { screen().handleProjectSelect(p); await settle(); } };
}
const all = async (h, job) => { await h.release(undefined); await h.release('types'); await h.release(job); await h.release(undefined); await h.release(job); await h.release(undefined); };
const shows = (h) => JSON.stringify([Object.values(h.state.logs || {})[0]?.[0]?.id, h.state.alerts?.job,
  h.state.required?.required_logbooks?.[0], h.state.late?.late_workers?.[0]?.company, h.state.scaffold]);
const isJob = (j) => JSON.stringify([j, j, j, j, j === 'A']);

(async () => {
  // ── picked once, asked once ───────────────────────────────────────────────
  let h = home();
  await h.pick(B);
  const twice = h.calls.filter((c, i) => h.calls.indexOf(c) !== i);
  ok(h.calls.length === 6 && twice.length === 0, `each read goes out once: ${h.calls}`);
  await all(h, 'B');
  ok(shows(h) === isJob('B'), `the job he picked: ${shows(h)}`);
  ok(h.state.read === true, 'its logs are read');

  // ── the first job answers last ────────────────────────────────────────────
  h = home();
  await h.pick(A);
  await h.pick(B);
  await all(h, 'B');
  ok(shows(h) === isJob('B'), `second job shown: ${shows(h)}`);
  const before = h.calls.length;
  await all(h, 'A');
  ok(shows(h) === isJob('B'), `a late answer changes nothing: ${shows(h)}`);
  ok(h.calls.length === before, 'and it does not read the first job again');

  // ── before the second job answers, nothing of the first is left ───────────
  h = home();
  await h.pick(A);
  await all(h, 'A');
  ok(shows(h) === isJob('A'), `first job shown: ${shows(h)}`);
  await h.pick(B);
  ok(!/"A"/.test(shows(h)) && h.state.scaffold === false, `cleared at once: ${shows(h)}`);
  ok(h.state.read === false, 'and it does not claim to know yet');

  // ── picking the job already shown ─────────────────────────────────────────
  h = home();
  await h.pick(A);
  await all(h, 'A');
  const n = h.calls.length;
  await h.pick(A);
  ok(shows(h) === isJob('A') && h.state.picker === false, `it stays on screen: ${shows(h)}`);
  ok(h.calls.length === n + 6, `and is read again, once: ${h.calls.length - n}`);

  // ── there and back: the older list of the same job does not win ───────────
  h = home();
  await h.pick(A);
  const [old] = h.waiting.filter((w) => w.what === 'logs');
  const rest = h.waiting.splice(0).filter((w) => w !== old);
  await h.pick(B);
  await h.pick(A);
  await all(h, 'A');
  rest.forEach((w) => w.resolve(w.what === 'types' ? [] : null));
  old.resolve([{ id: 'old', log_type: 'daily_jobsite', status: 'draft' }]);
  await settle();
  ok(shows(h) === isJob('A'), `the newer answer stays: ${shows(h)}`);

  // ── a switch flipped on one job, answered on another ──────────────────────
  for (const fails of [false, true]) {
    h = home();
    await h.pick(A);
    await all(h, 'A');
    h.screen().handleToggleLogbook({ log_type: 'hot_work', active: false, label: 'Hot work' });
    await settle();
    const [flip] = h.waiting.filter((w) => w.what === 'toggle');
    h.waiting.splice(h.waiting.indexOf(flip), 1);
    await h.pick(B);
    await all(h, 'B');
    if (fails) flip.reject(new Error('no')); else flip.resolve({ required_logbooks: ['A switched'] });
    await settle();
    ok(shows(h) === isJob('B'), `a switch on the other job (${fails ? 'refused' : 'saved'}): ${shows(h)}`);
  }

  // ── a read that fails is not an empty answer ──────────────────────────────
  // Known: what is filed AND what is due. Until then no Pending, no "0 of 6".
  for (const failing of ['logs', 'required', 'all']) {
    h = home();
    await h.pick(A);
    await h.answer(failing);
    ok(!h.state.read && h.state.notChecked === true, `first read, ${failing} failed: not known, and it says so`);
    h.screen().readAgain();
    await settle();
    ok(h.state.notChecked === 'trying', 'a tap tries again');
    const n2 = h.calls.length;
    h.screen().readAgain();
    await settle();
    ok(h.calls.length === n2, 'a second tap meanwhile does not ask twice');
    await h.answer();
    ok(h.state.read === true && h.state.notChecked === false && shows(h) === isJob('A'), `and it is all there: ${shows(h)}`);
  }
  for (const failing of ['logs', 'alerts', 'required', 'all', 'scaffold', 'types', 'late']) {
    h = home();
    await h.pick(A);
    await h.answer();
    await h.pick(A);
    await h.answer(failing);
    ok(shows(h) === isJob('A') && h.state.read === true, `${failing} failed later: what was shown stays: ${shows(h)}`);
    ok(h.state.notChecked === ['logs', 'alerts', 'required', 'all'].includes(failing), `${failing}: the line shows only for what he acts on`);
    await h.pick(B);
    ok(h.state.notChecked === false && h.state.read === false, 'another job starts clean');
  }
  // An older read failing while a newer one is on its way says nothing.
  h = home();
  await h.pick(A);
  const older = h.waiting.splice(0);
  await h.pick(A);
  older.forEach((w) => w.reject(new Error('no signal')));
  await settle();
  ok(!h.state.notChecked, 'the newer read decides');
  await h.answer();
  ok(h.state.notChecked === false && shows(h) === isJob('A'), 'and it answered');

  // ── the first open does not ask twice either ──────────────────────────────
  const first = cut('  const fetchInitial = async', '  const fetchProjectData = async').replace(/^\s*\/\/.*$/gm, '');
  ok(!/fetchProjectData\(/.test(first), 'the first open leaves the reading to the focus effect');
  ok(/logsRead/.test(cut('const StatusBadge', 'return (\n    <AnimatedBackground>')), 'a log not read yet is not called Pending');

  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
})();
