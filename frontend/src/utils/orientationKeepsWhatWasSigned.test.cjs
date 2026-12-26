/**
 * An orientation: what was signed is never lost, and what was refused says so.
 *
 * RUNS THE SCREEN'S OWN FUNCTIONS, cut out of subcontractor_orientation.jsx,
 * with the real drafts and the real reconnect drain, against a small server
 * made here. A phone here can lose its signal, and can be closed half way.
 *
 * Run:  node src/utils/orientationKeepsWhatWasSigned.test.cjs
 */
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');

const src = fs.readFileSync(path.join(__dirname, '..', '..', 'app', 'logbooks', 'subcontractor_orientation.jsx'), 'utf8').replace(/\r\n/g, '\n');
const cut = (from, to) => {
  const at = src.indexOf(from);
  const end = src.indexOf(to, at);
  if (at < 0 || end < 0) throw new Error(`not found: ${at < 0 ? from : to}`);
  return src.slice(at, end);
};
const CODE = `${cut("const LOG_TYPE = 'subcontractor_orientation';", 'export default function')}
${cut('  const fetchData = async', '  const toggleNewChecklistItem')}
return { fetchData, handleAssignTrade, handleSignExisting, handleCreateNew, openAddForm };`;

let passed = 0;
let failed = 0;
const ok = (c, name) => { if (c) { passed += 1; } else { failed += 1; console.log(`  FAIL ${name}`); } };
const quiet = { log() {}, warn() {}, error() {} };
const copy = (v) => (v === undefined ? v : JSON.parse(JSON.stringify(v)));
const DAY = '2026-01-02';
// What the pad gives: strokes, and no `data`. The office stamps it when it stores it.
const ink = (n) => ({ affirmed: true, affirmedAt: `2026-01-02T10:00:0${n}Z`, signerName: 'Casey Smith', paths: [[{ x: n, y: 1 }]] });
const nameOf = (sig) => (sig ? `ink-${sig.affirmedAt.slice(-2, -1)}` : undefined);
/** What axios 0.27.2 rejects with when there is no signal: the request stands in for a response. */
const noSignal = () => Object.assign(new Error('Network Error'), { code: 'ERR_NETWORK', request: { status: 0 }, response: { status: 0 } });
const man = (id, name, extra = {}) => ({
  id, log_type: 'subcontractor_orientation', date: DAY, status: 'draft', cp_signature: null, ...extra,
  data: { worker_id: `w-${id}`, worker_name: name, worker_trade: 'Paint', ...(extra.data || {}) },
});

/** The records, and the server's answers that matter here. */
function office(rows) {
  const O = { rows: copy(rows), calls: [], refuse: null, status: 0 };
  const no = (status, code) => { throw Object.assign(new Error(String(status)), { response: { status, data: { detail: code ? { code } : 'no' } } }); };
  const write = (row, body) => {
    if (O.refuse) no(...O.refuse);
    if (row && row.is_locked) no(423);
    if (body.status === 'submitted' && !String((body.data || row.data).worker_trade || '')) no(400, 'SUBMIT_MISSING_TRADE');
    const r = row || { id: `new-${O.rows.length}`, log_type: body.log_type, date: body.date };
    if (!row) O.rows.push(r);
    for (const k of ['data', 'cp_signature', 'cp_name', 'status']) if (body[k] !== undefined) r[k] = copy(body[k]);
    if (r.cp_signature) r.cp_signature.affirmed_received_at = '2026-01-02T11:00:00Z';
    r.is_locked = r.status === 'submitted';
    return copy(r);
  };
  O.api = {
    getAllByProject: async () => copy(O.rows).map((r) => (r.cp_signature?.paths
      ? { ...r, cp_signature: { ...r.cp_signature, paths: undefined, paths_deferred: true } } : r)),
    update: async (id, b) => { O.calls.push(['PUT', id, copy(b)]); const r = O.rows.find((x) => x.id === id); if (!r) no(404); return write(r, b); },
    create: async (b) => { O.calls.push(['POST', b.data.worker_id, copy(b)]); return write(O.rows.find((x) => x.data.worker_id && x.data.worker_id === b.data.worker_id), b); },
    finalize: async (id) => { O.calls.push(['FINALIZE', id]); return {}; },
  };
  return O;
}

const tokenOf = (sub) => ['x', Buffer.from(JSON.stringify({ sub, company_id: 'c', exp: 4102444800 })).toString('base64url'), 'x'].join('.');

function phone(O) {
  const disk = new Map([['blueview_token', tokenOf('casey')]]);
  const P = { disk, net: 'on', told: [], during: null, reading: null, line: [], timers: [], full: false };
  const store = {
    getItem: async (k) => (disk.has(k) ? disk.get(k) : null),
    setItem: async (k, v) => { if (P.full && k.startsWith('logbook_draft:')) throw new Error('full'); disk.set(k, v); },
    removeItem: async (k) => { disk.delete(k); }, getAllKeys: async () => [...disk.keys()],
  };
  const api = {};
  for (const k of Object.keys(O.api)) {
    api[k] = async (...a) => {
      if (P.net === 'off') throw noSignal();
      if (P.net === 'closed') return new Promise(() => {});
      if (P.net === 'slow' && k !== 'getAllByProject') await new Promise((go) => { P.line.push(go); });
      const answer = await O.api[k](...a);
      if (P.net === 'lost' && k !== 'getAllByProject') throw noSignal();   // it arrived; the answer did not
      if (P.reading && k === 'getAllByProject') { const f = P.reading; P.reading = null; await f(); }
      if (P.during && k !== 'getAllByProject') { const f = P.during; P.during = null; await f(); }
      return answer;
    };
  }
  P.open = async () => {
    const stubs = {
      '@react-native-async-storage/async-storage': { __esModule: true, default: store },
      'react-native': { Platform: { OS: 'web' } },
      'expo-file-system/legacy': { documentDirectory: null, getInfoAsync() {}, copyAsync() {}, makeDirectoryAsync() {} },
      '@react-native-community/netinfo': { __esModule: true, default: { addEventListener: () => () => {} } },
      './api': { __esModule: true, default: {}, logbooksAPI: api },
    };
    const load = (name) => loadEsm(`src/utils/${name}.js`, { stubs, globals: { console: quiet, setTimeout: (go, ms) => { P.timers.push({ go, ms }); return 0; } } });
    const drafts = load('logbookDrafts');
    stubs['./logbookDrafts'] = drafts;
    P.sync = load('draftSync');
    P.state = { rows: [], notes: {}, assigning: null, form: {}, open: true };
    // The kept list is one person's (keptPages), and what waits to be sent is read from the queue (orientationRows).
    P.pages = load('keptPages');
    const rowsOf = load('orientationRows');
    const set = (k) => (v) => { P.state[k] = typeof v === 'function' ? v(P.state[k]) : v; };
    const refs = { savingRef: { current: false }, resumedRef: { current: false }, openedBy: { current: null } };
    const en = load('../i18n/en');
    const words = (en.default || en.en || en).finalize;
    P.screen = () => {
      const S = P.state;
      const env = {
        AsyncStorage: store, ...drafts, ...P.sync, ...P.pages, ...rowsOf, ...load('logbookTiming'), ...load('amendmentChain'),
        ...load('offlineState'), ...load('signatureAffirmed'), logbooksAPI: api, console: quiet, projectId: 'p',
        user: { id: 'u', role: 'cp' }, easternToday: () => DAY, consent: { ensure: async () => true },
        recordSignatureEvent: async () => {}, autoSave: async () => {}, trainerIsSelf: () => true,
        tFinalize: (k) => words[k] || k,
        toast: Object.fromEntries(['success', 'error', 'warning'].map((k) => [k, (...a) => P.told.push([k, ...a].join(' | '))])),
        orientations: S.rows, setOrientations: set('rows'), setRefusals: set('notes'), refusals: S.notes,
        setLoading() {}, setSaving() {}, setFetchState() {}, assigningTrade: S.assigning, setAssigningTrade: set('assigning'),
        draftIdent: S.ident, setDraftIdent: set('ident'), setShowAddForm: set('open'), ...refs,
        newName: S.form.name || '', newCompany: 'Sub', newTrade: S.form.trade || '', newOsha: '', newOrientationNum: '',
        newChecklist: {}, newCpSignature: S.form.sig || null, newCpName: 'Casey Smith',
      };
      for (const k of ['Name', 'Company', 'Trade', 'Osha', 'OrientationNum', 'Checklist', 'CpSignature', 'CpName']) env[`setNew${k}`] = () => {};
      delete env.default;
      // eslint-disable-next-line no-new-func
      return new Function(...Object.keys(env), CODE)(...Object.values(env));
    };
    await P.screen().fetchData();
  };
  P.row = (name) => P.state.rows.find((r) => r.data.worker_name === name);
  P.trade = async (name, value) => { P.state.assigning = { orientation: P.row(name), value }; await P.screen().handleAssignTrade(); };
  P.sign = (name, n) => P.screen().handleSignExisting(P.row(name), ink(n), 'Casey Smith');
  P.create = async (form) => { P.state.form = form; await P.screen().handleCreateNew(); };
  /** The signature this phone still holds for him, whatever his card says. */
  P.held = (name) => [...disk].filter(([k]) => k.startsWith('logbook_draft:')).map(([, v]) => JSON.parse(v))
    .filter((d) => d.data.worker_name === name && d.status === 'submitted').map((d) => nameOf(d.cp_signature)).join();
  /** The session ends by itself: the kept lists go, the send queue stays. Then somebody signs in. */
  P.signedInAgain = async (who = 'casey') => {
    await P.pages.clearKeptPages();
    disk.set('blueview_token', tokenOf(who));
    P.state.rows = [];
    await P.open();
  };
  P.pending = () => JSON.parse(disk.get('logbook_pending_push') || '[]');
  P.last = () => P.told[P.told.length - 1] || '';
  P.note = (name) => Object.entries(P.state.notes || {}).filter(([k]) => { const r = P.row(name); return r && (k === r.data.worker_id || k === r.id); }).map(([, v]) => v).join('');
  return P;
}
const start = async (rows) => { const O = office(rows); const P = phone(O); await P.open(); return [O, P]; };
const inkOf = (O, name) => O.rows.filter((r) => r.data.worker_name === name).map((r) => nameOf(r.cp_signature)).join();

(async () => {
  // ── a trade ──────────────────────────────────────────────────────────────
  let [O, P] = await start([man('a', 'Ana')]);
  await P.trade('Ana', 'Steel');
  ok(/^success \| Trade assigned/.test(P.last()) && O.rows[0].data.worker_trade === 'Steel', `saved: ${P.last()}`);

  for (const [refuse, words] of [[[409, 'LIGHT_COPY_NOT_SAVED'], /signature could not be found/], [[423], /already filed/], [[409, 'FILED_LOG_DATA_IMMUTABLE'], /already filed/]]) {
    [O, P] = await start([man('a', 'Ana')]);
    O.refuse = refuse;
    await P.trade('Ana', 'Steel');
    ok(!/success/.test(P.told.join()) && words.test(P.last()), `refused ${refuse}: he is told why: ${P.told}`);
    ok(P.row('Ana').data.worker_trade === 'Paint' && P.pending().length === 0, 'the card shows what the office has, and it is not sent again');
    ok(/Steel was not saved/.test(P.note('Ana')), `and his card says so: ${P.note('Ana')}`);
    O.refuse = null;
    await P.trade('Ana', 'Steel');
    ok(P.note('Ana') === '' && O.rows[0].data.worker_trade === 'Steel', 'saved later: the line goes');
  }

  [O, P] = await start([man('a', 'Ana')]);
  P.net = 'off';
  await P.trade('Ana', 'Steel');
  ok(!/Trade assigned/.test(P.last()) && /this phone/.test(P.last()), `no signal: ${P.last()}`);
  ok(P.row('Ana')._pending === true && P.pending().length === 1, 'the card says it waits, and it does');
  await P.open();
  ok(P.row('Ana').data.worker_trade === 'Steel', 'still there after the app was closed');
  P.net = 'on';
  await P.open();
  ok(P.row('Ana').data.worker_trade === 'Steel' && P.row('Ana')._pending, 'and with a signal, before it is sent');
  O.refuse = [409, 'LIGHT_COPY_NOT_SAVED'];
  await P.sync.syncPendingDrafts();
  await P.open();
  ok(P.row('Ana').data.worker_trade === 'Paint' && !P.row('Ana')._pending && /Steel was not saved/.test(P.note('Ana')), `refused when it was sent: ${P.note('Ana')}`);
  ok(P.pending().length === 0, 'and it does not go out again');
  await P.open();
  ok(/Steel was not saved/.test(P.note('Ana')), 'still said the next time he looks');
  O.refuse = null;
  await P.trade('Ana', 'Steel');
  await P.open();
  ok(P.note('Ana') === '', 'and gone once a trade is saved');

  [O, P] = await start([man('a', 'Ana')]);
  P.net = 'off'; P.full = true;
  await P.trade('Ana', 'Steel');
  ok(/^error/.test(P.last()) && P.row('Ana').data.worker_trade === 'Paint', `not kept anywhere: ${P.last()}`);

  // The trade he sees is the trade that is filed.
  [O, P] = await start([man('a', 'Ana')]);
  P.net = 'off'; await P.trade('Ana', 'Steel');
  P.net = 'on'; await P.sign('Ana', 1);
  ok(O.rows[0].data.worker_trade === 'Steel' && inkOf(O, 'Ana') === 'ink-1', 'a waiting trade goes with the signature');

  // Filed by another phone while a trade waited here.
  [O, P] = await start([man('a', 'Ana')]);
  P.net = 'off'; await P.trade('Ana', 'Steel'); P.net = 'on';
  Object.assign(O.rows[0], { status: 'submitted', is_locked: true, cp_signature: ink(7) });
  await P.open();
  ok(P.row('Ana').is_locked && nameOf(P.row('Ana').cp_signature) === 'ink-7', 'a filed record is not shown open');

  // ── two men whose records name no worker id ──────────────────────────────
  const old = (id, name) => man(id, name, { data: { worker_id: undefined } });
  [O, P] = await start([old('a', 'Ana'), old('b', 'Bo')]);
  P.net = 'off';
  await P.sign('Ana', 1);
  await P.sign('Bo', 2);
  ok(P.pending().length === 2, `both wait: ${P.pending()}`);
  P.net = 'on';
  await P.sync.syncPendingDrafts();
  ok(inkOf(O, 'Ana') === 'ink-1' && inkOf(O, 'Bo') === 'ink-2', `each on his own record: ${inkOf(O, 'Ana')} ${inkOf(O, 'Bo')}`);
  ok(O.rows.length === 2, 'and no second record of either');

  // ── signed while the drain was sending his trade ─────────────────────────
  [O, P] = await start([man('a', 'Ana')]);
  P.net = 'off'; await P.trade('Ana', 'Steel'); P.net = 'on';
  P.during = async () => { P.net = 'off'; await P.sign('Ana', 1); P.net = 'on'; };
  await P.sync.syncPendingDrafts();
  await P.sync.syncPendingDrafts();
  ok(inkOf(O, 'Ana') === 'ink-1', `the signature is sent too: ${inkOf(O, 'Ana')}`);

  // ── the app is closed half way ───────────────────────────────────────────
  [O, P] = await start([man('a', 'Ana')]);
  P.state.form = { name: 'Cy', trade: 'Paint', sig: ink(3) };
  P.net = 'closed';
  P.screen().handleCreateNew();
  await new Promise((r) => { setTimeout(r, 20); });
  P.net = 'on';
  await P.open();
  ok(!!P.row('Cy') && P.pending().length === 1, 'a new man signed as the app closed is still here, and will be sent');
  await P.sync.syncPendingDrafts();
  await P.open();
  ok(inkOf(O, 'Cy') === 'ink-3' && !P.row('Cy')._pending, 'and he is');

  [O, P] = await start([man('a', 'Ana')]);
  P.net = 'closed';
  P.sign('Ana', 8);
  await new Promise((r) => { setTimeout(r, 20); });
  P.net = 'on';
  await P.open();
  ok(nameOf(P.row('Ana').cp_signature) === 'ink-8' && P.row('Ana')._pending, 'signed as the app closed: his card says signed');
  await P.sync.syncPendingDrafts();
  ok(inkOf(O, 'Ana') === 'ink-8', `signed as the app closed: it is sent: ${inkOf(O, 'Ana')}`);
  [O, P] = await start([man('a', 'Ana')]);
  O.refuse = [400, 'SUBMIT_INVALID_CP_NAME'];
  await P.sign('Ana', 9);
  ok(/^error/.test(P.last()) && P.pending().length === 0 && !P.row('Ana')._pending && !P.row('Ana').cp_signature, `a refused signature does not wait: ${P.last()}`);

  // ── a new man ────────────────────────────────────────────────────────────
  [O, P] = await start([]);
  await P.create({ name: 'Cy', trade: '', sig: ink(4) });
  ok(!/success/.test(P.told.join()) && /Trade required/.test(P.last()) && P.state.open, `signed with no trade: ${P.last()}`);
  O.refuse = [400, 'SUBMIT_INVALID_CP_NAME'];
  await P.create({ name: 'Cy', trade: 'Paint', sig: ink(4) });
  ok(/^error \| Not saved/.test(P.last()) && P.state.open === true, `refused: the form stays: ${P.last()}`);
  ok(P.state.rows.length === 0 && P.pending().length === 0, 'no card that looks filed, and nothing waits');
  O.refuse = null;
  await P.create({ name: 'Cy', trade: 'Paint', sig: ink(4) });
  ok(/Signed & locked \|/.test(P.last()) && inkOf(O, 'Cy') === 'ink-4', `corrected and sent: ${P.last()}`);

  // His record is deleted at the office while he is signed here.
  [O, P] = await start([]);
  await P.create({ name: 'Cy', trade: 'Paint', sig: null });
  P.net = 'off';
  await P.sign('Cy', 5);
  O.rows = [];
  P.net = 'on';
  await P.sync.syncPendingDrafts();
  ok(inkOf(O, 'Cy') === 'ink-5' && P.pending().length === 0, `deleted meanwhile: the signed record is made again: ${inkOf(O, 'Cy')}`);

  // ── two men signed one after the other on a line that hangs ──────────────
  const settle = () => new Promise((r) => { setTimeout(r, 5); });
  const noTrade = (id, name) => man(id, name, { data: { worker_trade: '' } });
  for (const code of [429, 400]) {
    [O, P] = await start([noTrade('a', 'Ana'), noTrade('b', 'Bo')]);
    P.net = 'off'; await P.trade('Ana', 'Steel'); await P.trade('Bo', 'Steel');
    P.net = 'slow';
    const first = P.sign('Ana', 1); await settle();
    const second = P.sign('Bo', 2); await settle();
    const { update } = O.api;
    O.api.update = async () => { throw Object.assign(new Error('timeout of 90000ms exceeded'), { code: 'ECONNABORTED', request: {} }); };
    P.line.forEach((go) => go()); await first; await second;
    O.api.update = update;
    ok(P.row('Ana').status === 'submitted' && P.row('Bo').status === 'submitted', `${code}: both cards say signed`);
    ok(JSON.parse(P.disk.get('bv_orientations:p')).every((r) => r.status === 'submitted' && r._pending), `${code}: and both are kept so on the phone`);
    P.net = 'on'; O.refuse = [code];
    await P.sync.syncPendingDrafts();
    await P.open();
    ok(P.held('Ana') === 'ink-1' && P.held('Bo') === 'ink-2' && P.pending().length === 2, `${code}: both signatures are still here and still queued: ${P.held('Ana')} ${P.held('Bo')} ${P.pending().length}`);
    O.refuse = null;
    await P.sync.syncPendingDrafts();
    ok(inkOf(O, 'Ana') === 'ink-1' && inkOf(O, 'Bo') === 'ink-2', `${code}: and both are filed: ${inkOf(O, 'Ana')} ${inkOf(O, 'Bo')}`);
  }

  // A phone that already has the mix-up: the card says unsigned, the draft is signed.
  [O, P] = await start([noTrade('a', 'Ana')]);
  P.net = 'off'; await P.trade('Ana', 'Steel');
  const unsigned = P.disk.get('bv_orientations:p');
  await P.sign('Ana', 3);
  P.disk.set('bv_orientations:p', unsigned);
  P.net = 'on'; O.refuse = [400];
  await P.sync.syncPendingDrafts();
  await P.open();
  ok(P.held('Ana') === 'ink-3' && P.pending().length === 1, `the draft is asked, not the card: ${P.held('Ana')}`);
  ok(P.row('Ana').status === 'submitted' && nameOf(P.row('Ana').cp_signature) === 'ink-3', 'and the card is put right');

  // He signs while the list is being read again.
  [O, P] = await start([man('a', 'Ana'), man('b', 'Bo')]);
  P.reading = async () => { P.net = 'off'; await P.sign('Ana', 4); P.net = 'on'; await P.sign('Bo', 5); };
  await P.screen().fetchData({ quiet: true });
  ok(nameOf(P.row('Ana').cp_signature) === 'ink-4' && P.row('Ana')._pending, 'signed during a refresh, with no signal: his card says so');
  ok(nameOf(P.row('Bo').cp_signature) === 'ink-5' && !P.row('Bo')._pending, 'signed during a refresh, and sent: so does his');
  await P.open();
  ok(nameOf(P.row('Ana').cp_signature) === 'ink-4' && nameOf(P.row('Bo').cp_signature) === 'ink-5', 'and after the app was closed');

  // ── the save arrived, the answer did not ─────────────────────────────────
  [O, P] = await start([man('a', 'Ana')]);
  P.net = 'lost'; await P.sign('Ana', 1);
  P.net = 'on';
  await P.sync.syncPendingDrafts();
  await P.open();
  ok(inkOf(O, 'Ana') === 'ink-1' && P.note('Ana') === '' && !P.row('Ana')._pending, `his own signature is on file, and nothing else is said: ${P.note('Ana')}`);
  ok(O.calls.some(([verb, id]) => verb === 'FINALIZE' && id === 'a') && P.pending().length === 0, 'the office is asked to write it in the ledger, and nothing waits');
  // Filed under another man's signature: that is said.
  [O, P] = await start([man('a', 'Ana')]);
  P.net = 'off'; await P.sign('Ana', 1); P.net = 'on';
  Object.assign(O.rows[0], { status: 'submitted', is_locked: true, cp_signature: ink(7) });
  await P.sync.syncPendingDrafts();
  await P.open();
  ok(/was not used/.test(P.note('Ana')) && P.held('Ana') === 'ink-1', `another signature is on file: ${P.note('Ana')}`);

  // ── not now is not no ────────────────────────────────────────────────────
  for (const status of [401, 408, 429]) {
    [O, P] = await start([man('a', 'Ana')]);
    O.refuse = [status];
    await P.trade('Ana', 'Steel');
    ok(P.pending().length === 1 && /Saved on this phone/.test(P.last()) && P.note('Ana') === '', `${status}: the trade waits: ${P.last()}`);
    ok(status === 401 ? /Sign in again/.test(P.last()) : /minute/.test(P.last()), `${status}: and he is told when it goes: ${P.last()}`);
    await P.sync.syncPendingDrafts();
    await P.open();
    ok(P.row('Ana').data.worker_trade === 'Steel' && P.pending().length === 1 && P.note('Ana') === '', `${status}: still there, and nobody is said to have refused it: ${P.note('Ana')}`);
    await P.sign('Ana', 2);
    ok(P.held('Ana') === 'ink-2' && P.row('Ana')._pending && /this device/.test(P.last()), `${status}: a signature waits too: ${P.last()}`);
    ok(status === 401 ? !P.timers.length : P.timers.length > 0, `${status}: asked again in a minute, but never without a session: ${P.timers.length}`);
    O.refuse = null;
    await P.sync.syncPendingDrafts();
    await P.open();
    ok(O.rows[0].data.worker_trade === 'Steel' && inkOf(O, 'Ana') === 'ink-2' && !P.row('Ana')._pending, `${status}: and both are filed`);
  }
  // Too many at once: it stops asking, and goes on by itself later.
  [O, P] = await start(['a', 'b', 'c'].map((x) => man(x, x)));
  P.net = 'off'; for (const x of ['a', 'b', 'c']) await P.sign(x, 1);
  P.net = 'on'; O.refuse = [429]; O.calls = [];
  await P.sync.syncPendingDrafts();
  ok(O.calls.length === 1 && P.pending().length === 3, `one refusal for the rate is enough: ${O.calls.length} asked`);
  ok(P.timers.length === 1 && P.timers[0].ms >= 60000 && P.timers[0].ms <= 120000, 'and it is sent again when the minute is over');
  O.refuse = null; await P.timers[0].go(); await settle();
  ok(O.rows.every((r) => r.is_locked) && P.pending().length === 0, 'all three filed');

  // ── a trade is on its way, and he signs that man before it is answered ───
  for (const answer of [400, null]) {
    [O, P] = await start([man('a', 'Ana')]);
    P.net = 'slow';
    const trade = P.trade('Ana', 'Steel');
    await settle();
    P.net = 'on'; await P.screen().fetchData(); // the list is read again, and the trade is on the card
    P.net = 'off'; await P.sign('Ana', 1);
    O.refuse = answer && [answer]; P.net = 'on'; P.line[0](); await trade;
    ok(P.row('Ana').status === 'submitted' && P.row('Ana')._pending && P.note('Ana') === '', `${answer}: his card says signed: ${P.note('Ana')}`);
    ok(P.held('Ana') === 'ink-1' && P.pending().length === 1, `${answer}: the signature stays, and is still to be sent: ${P.held('Ana')} ${P.pending().length}`);
    O.refuse = null; await P.sync.syncPendingDrafts(); await P.open();
    ok(inkOf(O, 'Ana') === 'ink-1' && O.rows[0].data.worker_trade === 'Steel', `${answer}: and it is filed: ${inkOf(O, 'Ana')}`);
  }
  // An old card still offers him a man who is signed on this phone.
  [O, P] = await start([man('a', 'Ana')]);
  const card = P.state.rows;
  P.net = 'off'; await P.sign('Ana', 1); P.state.rows = card;
  await P.trade('Ana', 'Steel');
  ok(P.held('Ana') === 'ink-1' && /already signed/.test(P.last()), `a trade does not undo a signature: ${P.held('Ana')} ${P.last()}`);

  // ── filed in error, deleted at the office, and registered again that day ──
  // `before`: signed on the version before this one, whose draft names no record.
  for (const before of [false, true]) {
    for (const net of ['on', 'off']) {
      const at = `registered again, ${before ? 'old draft, ' : ''}signal ${net}`;
      [O, P] = await start([man('a', 'Ana')]);
      await P.sign('Ana', 1);
      const k = [...P.disk.keys()].find((x) => x.startsWith('logbook_draft:'));
      if (before) P.disk.set(k, JSON.stringify({ ...JSON.parse(P.disk.get(k)), backend_id: null }));
      O.rows = [man('b', 'Ana', { data: { worker_id: 'w-a', worker_trade: '' } })];
      await P.open();
      ok(P.row('Ana').status === 'draft', `${at}: a new, open record`);
      P.net = before ? 'on' : net;
      await P.trade('Ana', 'Steel');
      ok(/^success/.test(P.last()) && P.row('Ana').data.worker_trade === 'Steel', `${at}: he can be given a trade: ${P.last()}`);
      await P.sign('Ana', 2);
      ok(/^success/.test(P.last()) && P.row('Ana').status === 'submitted', `${at}: and signed: ${P.last()}`);
      P.net = 'on';
      await P.sync.syncPendingDrafts();
      await P.open();
      ok(inkOf(O, 'Ana') === 'ink-2' && O.rows.length === 1 && O.rows[0].data.worker_trade === 'Steel', `${at}: his new record is filed: ${inkOf(O, 'Ana')}`);
      ok(P.pending().length === 0 && P.note('Ana') === '' && /ink-1/.test(P.held('Ana')), `${at}: nothing waits, and the first signature is still kept: ${P.held('Ana')}`);
    }
  }
  // Signed here with no signal, deleted at the office meanwhile, registered
  // again: that signature still waits, and a trade does not undo it.
  [O, P] = await start([man('a', 'Ana')]);
  P.net = 'off'; await P.sign('Ana', 1);
  O.rows = [man('b', 'Ana', { data: { worker_id: 'w-a', worker_trade: '' } })];
  const again = copy(O.rows);
  P.state.rows = again; await P.trade('Ana', 'Steel');
  ok(P.held('Ana') === 'ink-1' && P.pending().length === 1 && /already signed/.test(P.last()), `a waiting signature stays: ${P.held('Ana')} ${P.last()}`);
  P.net = 'on'; await P.sync.syncPendingDrafts();
  ok(inkOf(O, 'Ana') === 'ink-1', 'and is filed');

  // ── he signs what he sees ────────────────────────────────────────────────
  [O, P] = await start([man('a', 'Ana')]);
  O.rows[0].data.worker_trade = 'Steel'; // on another phone, after he opened the list
  await P.sign('Ana', 1);
  ok(O.rows[0].data.worker_trade === 'Paint' && inkOf(O, 'Ana') === 'ink-1', `his mark is filed with the trade on his screen: ${O.rows[0].data.worker_trade}`);

  // ── told "Not submitted": then it is not ─────────────────────────────────
  [O, P] = await start([noTrade('a', 'Ana')]);
  P.net = 'off'; await P.trade('Ana', 'Steel'); P.net = 'on';
  O.refuse = [500];
  await P.sign('Ana', 1);
  ok(/^error \| Not submitted/.test(P.last()) && P.held('Ana') === '' && P.pending().length === 1, `the server failed: ${P.last()} ${P.held('Ana')}`);
  O.refuse = null;
  await P.sync.syncPendingDrafts();
  ok(O.rows[0].status === 'draft' && !O.rows[0].cp_signature && O.rows[0].data.worker_trade === 'Steel', 'only his trade goes, not a signature he was told was not submitted');

  // ── the session ran out while something waited to be sent ─────────────────
  const waits = (name) => { const r = P.row(name); return !!r && r.status === 'submitted' && !!r.cp_signature && r._pending === true; };
  for (const what of ['signed', 'recorded', 'a correction signed', 'an old record that names no worker']) {
    const rec = what === 'an old record that names no worker' ? man('a', 'Ana', { data: { worker_id: null } }) : man('a', 'Ana');
    [O, P] = await start(what === 'recorded' ? [] : what === 'a correction signed'
      ? [{ ...rec, is_amendment: true, parent_logbook_id: 'not in this list' }] : [rec]);
    P.net = 'off';
    if (what === 'recorded') await P.create({ name: 'Ana', trade: 'Paint', sig: ink(2) }); else await P.sign('Ana', 2);
    ok(waits('Ana') && P.pending().length === 1, `${what} with no signal: it waits`);
    await P.signedInAgain();
    ok(waits('Ana'), `${what}: still there after the session ran out, with no signal`);
    P.net = 'on';
    await P.open();
    ok(waits('Ana') && P.state.rows.filter((r) => r.data.worker_name === 'Ana').length === 1, `${what}: and with one, once, before it is sent: ${JSON.stringify(P.state.rows.map((r) => [r.id, r.status, !!r._pending]))}`);
    await P.sync.syncPendingDrafts();
    await P.open();
    ok(P.row('Ana').status === 'submitted' && !P.row('Ana')._pending && P.pending().length === 0 && /ink-2/.test(inkOf(O, 'Ana')), `${what}: sent, and the note is gone: ${inkOf(O, 'Ana')}`);
  }

  [O, P] = await start([noTrade('a', 'Ana')]);
  P.net = 'off'; await P.trade('Ana', 'Steel'); await P.signedInAgain(); P.net = 'on'; await P.open();
  ok(P.row('Ana').data.worker_trade === 'Steel' && P.row('Ana')._pending, 'a trade given with no signal is still on his card after the session ran out');
  O.refuse = [409, 'LIGHT_COPY_NOT_SAVED'];
  P.net = 'off'; await P.signedInAgain(); P.net = 'on';
  await P.sync.syncPendingDrafts(); await P.open();
  ok(!P.row('Ana')._pending && /Steel was not saved/.test(P.note('Ana')), `and refused when it was sent, he is told: ${P.note('Ana')}`);

  [O, P] = await start([]);
  P.net = 'off'; await P.create({ name: 'Ana', trade: 'Paint', sig: ink(3) });
  await P.signedInAgain('somebody');
  ok(!P.row('Ana'), 'somebody else signs in on the same phone: he is not shown him');

  // A save that hangs over a change of person is not kept in the next one's list.
  [O, P] = await start([man('a', 'Ana')]);
  P.during = async () => { await P.pages.clearKeptPages(); P.disk.set('blueview_token', tokenOf('somebody')); };
  await P.sign('Ana', 4);
  ok(!/Ana/.test(P.disk.get('bv_orientations:p') || ''), 'his save came back after somebody else had signed in: it is not in their list');

  // Signed with no trade on the version before this one: locked, never filed.
  [O, P] = await start([]);
  const key = 'logbook_draft:p:subcontractor_orientation:2026-01-02:m1';
  const stuck = { data: { worker_id: 'm1', worker_name: 'Di', worker_trade: '' }, cp_signature: ink(5), cp_name: 'Casey Smith', status: 'submitted' };
  P.disk.set(key, JSON.stringify({ ...stuck, finalized: true }));
  P.disk.set('logbook_pending_push', JSON.stringify([key]));
  P.disk.set('bv_orientations:p', JSON.stringify([{ ...stuck, date: DAY, _local_id: 'm1', is_locked: true, _pending: true }]));
  await P.sync.syncPendingDrafts();
  await P.open();
  ok(P.row('Di').status === 'draft' && !P.row('Di').is_locked && /no trade/.test(P.note('Di')), `opened again, with the reason: ${P.note('Di')}`);
  await P.trade('Di', 'Paint');
  await P.sign('Di', 6);
  await P.sync.syncPendingDrafts();
  ok(inkOf(O, 'Di') === 'ink-6', `and it can be filed: ${inkOf(O, 'Di')}`);

  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
})();
