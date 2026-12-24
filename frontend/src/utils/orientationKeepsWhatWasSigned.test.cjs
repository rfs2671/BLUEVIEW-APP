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
const ink = (n) => ({ affirmed: true, affirmedAt: '2026-01-02T10:00:00Z', signerName: 'Casey Smith', data: `ink-${n}` });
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
    r.is_locked = r.status === 'submitted';
    return copy(r);
  };
  O.api = {
    getAllByProject: async () => copy(O.rows),
    update: async (id, b) => { O.calls.push(['PUT', id, copy(b)]); const r = O.rows.find((x) => x.id === id); if (!r) no(404); return write(r, b); },
    create: async (b) => { O.calls.push(['POST', b.data.worker_id, copy(b)]); return write(O.rows.find((x) => x.data.worker_id && x.data.worker_id === b.data.worker_id), b); },
    finalize: async () => ({}),
  };
  return O;
}

function phone(O) {
  const disk = new Map();
  const P = { disk, net: 'on', told: [], during: null, full: false };
  const store = {
    getItem: async (k) => (disk.has(k) ? disk.get(k) : null),
    setItem: async (k, v) => { if (P.full && k.startsWith('logbook_draft:')) throw new Error('full'); disk.set(k, v); },
    removeItem: async (k) => { disk.delete(k); }, getAllKeys: async () => [...disk.keys()],
  };
  const api = {};
  for (const k of Object.keys(O.api)) {
    api[k] = async (...a) => {
      if (P.net === 'off') throw Object.assign(new Error('Network Error'), { code: 'ERR_NETWORK', request: {} });
      if (P.net === 'closed') return new Promise(() => {});
      const answer = await O.api[k](...a);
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
    const load = (name) => loadEsm(`src/utils/${name}.js`, { stubs, globals: { console: quiet } });
    const drafts = load('logbookDrafts');
    stubs['./logbookDrafts'] = drafts;
    P.sync = load('draftSync');
    P.state = { rows: [], notes: {}, assigning: null, form: {}, open: true };
    const set = (k) => (v) => { P.state[k] = typeof v === 'function' ? v(P.state[k]) : v; };
    const refs = { savingRef: { current: false }, resumedRef: { current: false } };
    const en = load('../i18n/en');
    const words = (en.default || en.en || en).finalize;
    P.screen = () => {
      const S = P.state;
      const env = {
        AsyncStorage: store, ...drafts, ...P.sync, ...load('logbookTiming'), ...load('amendmentChain'),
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
  P.pending = () => JSON.parse(disk.get('logbook_pending_push') || '[]');
  P.last = () => P.told[P.told.length - 1] || '';
  P.note = (name) => Object.entries(P.state.notes || {}).filter(([k]) => { const r = P.row(name); return r && (k === r.data.worker_id || k === r.id); }).map(([, v]) => v).join('');
  return P;
}
const start = async (rows) => { const O = office(rows); const P = phone(O); await P.open(); return [O, P]; };
const inkOf = (O, name) => O.rows.filter((r) => r.data.worker_name === name).map((r) => r.cp_signature?.data).join();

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
  ok(P.row('Ana').is_locked && P.row('Ana').cp_signature.data === 'ink-7', 'a filed record is not shown open');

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
  ok(P.row('Ana').cp_signature?.data === 'ink-8' && P.row('Ana')._pending, 'signed as the app closed: his card says signed');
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
