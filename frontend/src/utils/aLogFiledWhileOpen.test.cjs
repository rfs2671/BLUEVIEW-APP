/**
 * A log is open on the phone while the reconnect drain sends it.
 *
 * The daily log is not frozen when it is signed, so its screen goes on writing
 * the draft. Once the save has filed the log, what an autosave wrote meanwhile
 * can only be refused, and the man read "NOT LOCKED ON THE SERVER" on a log
 * that was filed. What must still go: a signature, a freeze, a correction.
 *
 * The REAL drafts and the REAL drain, against a small server made here.
 *
 * Run:  node src/utils/aLogFiledWhileOpen.test.cjs
 */
const { loadEsm } = require('./esmHarness.cjs');

let passed = 0;
let failed = 0;
const ok = (c, name) => { if (c) { passed += 1; } else { failed += 1; console.log(`  FAIL ${name}`); } };
const copy = (v) => (v === undefined ? v : JSON.parse(JSON.stringify(v)));
const ink = (n) => ({ affirmed: true, affirmedAt: `2026-01-02T10:00:0${n}Z`, signerName: 'Casey Smith', paths: [[{ x: n, y: 1 }]] });
const day = (men) => ({ general_description: 'Framing', activities: [{ company: 'Sub A', num_workers: men, photos: [] }] });
const KEY = 'logbook_draft:p:daily_jobsite:2026-01-02';

function phone(rows = []) {
  const disk = new Map();
  const P = { disk, rows: copy(rows), calls: [], during: null };
  const no = (status, code) => { throw Object.assign(new Error(String(status)), { response: { status, data: { detail: { code } } } }); };
  const meanwhile = async () => { if (P.during) { const f = P.during; P.during = null; await f(); } };
  const write = (row, body) => {
    const again = row.status === 'submitted' && body.status === 'submitted'
      && body.cp_signature?.affirmedAt === row.cp_signature?.affirmedAt
      && JSON.stringify(body.data) === JSON.stringify(row.data);
    if (again) return copy(row);
    if (row.is_locked) no(423);
    if (row.status === 'submitted') no(409, 'FILED_LOG_DATA_IMMUTABLE');
    Object.assign(row, copy({ data: body.data, cp_signature: body.cp_signature, status: body.status }));
    return copy(row);
  };
  const logbooksAPI = {
    create: async (b) => {
      P.calls.push('POST');
      const row = { id: `new-${P.rows.length}` };
      P.rows.push(row);
      const answer = write(row, b);
      await meanwhile();
      return answer;
    },
    update: async (id, b) => { P.calls.push(`PUT ${id}`); const answer = write(P.rows.find((r) => r.id === id), b); await meanwhile(); return answer; },
    finalize: async (id) => { P.calls.push(`FINALIZE ${id}`); P.rows.find((r) => r.id === id).is_locked = true; return {}; },
  };
  const stubs = {
    '@react-native-async-storage/async-storage': {
      __esModule: true,
      default: {
        getItem: async (k) => (disk.has(k) ? disk.get(k) : null),
        setItem: async (k, v) => { disk.set(k, v); },
        removeItem: async (k) => { disk.delete(k); },
        getAllKeys: async () => [...disk.keys()],
      },
    },
    'react-native': { Platform: { OS: 'web' } },
    'expo-file-system/legacy': { documentDirectory: null, getInfoAsync() {}, copyAsync() {}, makeDirectoryAsync() {} },
    '@react-native-community/netinfo': { __esModule: true, default: { addEventListener: () => () => {} } },
    './api': { __esModule: true, default: {}, logbooksAPI },
  };
  const globals = { console: { log() {}, warn() {}, error() {} } };
  Object.assign(P, loadEsm('src/utils/logbookDrafts.js', { stubs, globals }));
  stubs['./logbookDrafts'] = P;
  Object.assign(P, loadEsm('src/utils/draftSync.js', { stubs, globals }));
  P.pending = () => JSON.parse(disk.get('logbook_pending_push') || '[]').length;
  P.banner = async () => (await P.readFinalizeError(P.rows[0]?.id)) || P.readFinalizeError(KEY);
  /** Signed with no signal: on the queue, with the "on this device only" line. */
  P.waiting = async (patch) => {
    await P.writeDraft(KEY, { data: day(1), cp_signature: ink(1), cp_name: 'Casey Smith', status: 'submitted', ...patch });
    await P.markPending(KEY);
    await P.recordFinalizeError(KEY, 'NOT_ON_SERVER', KEY, 'unsynced');
  };
  return P;
}
const filed = (P, men, n) => P.rows[0].status === 'submitted' && P.rows[0].data.activities[0].num_workers === men
  && P.rows[0].cp_signature.affirmedAt === ink(n).affirmedAt;

(async () => {
  // ── one more man came in, and the screen wrote it ────────────────────────
  const unsigned = { 'the crew count alone': {}, 'and the pad emptied': { cp_signature: null }, 'and the pad drawn on, not affirmed': { cp_signature: { paths: [[{ x: 9, y: 9 }]] } } };
  for (const [how, more] of Object.entries(unsigned)) {
    for (const known of [false, true]) {
      const P = phone(known ? [{ id: 'a', status: 'draft', data: day(1) }] : []);
      await P.waiting(known ? { backend_id: 'a' } : {});
      P.during = () => P.writeDraft(KEY, { data: day(2), ...more });
      const r = await P.syncPendingDrafts();
      const at = `${how}, ${known ? 'saved before' : 'new'}`;
      ok(filed(P, 1, 1), `${at}: filed as he signed it`);
      ok(P.pending() === 0 && r.synced === 1, `${at}: off the queue: ${P.pending()} ${JSON.stringify(r)}`);
      ok(await P.banner() === null, `${at}: nothing says it is not on the server: ${JSON.stringify(await P.banner())}`);
      await P.syncPendingDrafts();
      ok(P.calls.length === 1, `${at}: sent once: ${P.calls}`);
      ok((await P.readDraft(KEY)).data.activities[0].num_workers === 2, `${at}: what the screen wrote stays on the phone`);
    }
  }
  // The office puts its own time on a mark. It is the same mark.
  {
    const P = phone();
    await P.waiting();
    P.during = () => P.writeDraft(KEY, { data: day(2), cp_signature: { ...ink(1), affirmed_received_at: 'x' } });
    await P.syncPendingDrafts();
    ok(P.pending() === 0 && await P.banner() === null, 'the same mark with the office\'s time on it is not a new one');
  }

  // ── what must still go ───────────────────────────────────────────────────
  {
    const P = phone();
    await P.waiting({ cp_signature: null, status: 'draft' });
    P.during = () => P.writeDraft(KEY, { data: day(2), cp_signature: ink(2), status: 'submitted' });
    await P.syncPendingDrafts();
    ok(filed(P, 2, 2) && P.pending() === 0, `signed while his draft was on its way: filed: ${JSON.stringify(P.rows)}`);
  }
  {
    const P = phone();
    await P.waiting({ cp_signature: null, status: 'draft' });
    P.during = () => P.writeDraft(KEY, { data: day(2) });
    await P.syncPendingDrafts();
    ok(P.rows[0].data.activities[0].num_workers === 2 && P.pending() === 0, 'an open draft changed on its way is sent again');
  }
  {
    const P = phone();
    await P.waiting();
    P.during = () => P.writeDraft(KEY, { data: day(2), cp_signature: ink(2), status: 'submitted' });
    await P.syncPendingDrafts();
    ok(filed(P, 1, 1) && P.pending() === 1, 'signed a second time: that signature is not dropped in silence');
    ok((await P.banner())?.code === 'FILED_LOG_DATA_IMMUTABLE', 'and he is told the day is already filed');
  }
  {
    const P = phone();
    await P.waiting();
    P.during = () => P.markFinalized(KEY);
    await P.syncPendingDrafts();
    ok(P.calls.some((c) => c.startsWith('FINALIZE')) && P.rows[0].is_locked && P.pending() === 0, `frozen on the phone meanwhile: the office is asked to lock it: ${P.calls}`);
  }
  // He tapped Amend while it was on its way: the draft is another record now.
  for (const more of [{}, { data: day(3) }]) {
    const P = phone([{ id: 'a', status: 'draft', data: day(1) }]);
    await P.waiting({ backend_id: 'a' });
    P.during = async () => {
      P.rows.push({ id: 'child', status: 'draft', data: day(1) });
      await P.discardFinalizedDraft(KEY);
      await P.setDraftBackendId(KEY, 'child');
      await P.markPending(KEY);
      if (more.data) await P.writeDraft(KEY, more);
    };
    await P.syncPendingDrafts();
    ok(more.data ? P.rows[1].data.activities[0].num_workers === 3 : P.pending() === 1, `a correction is not taken off with the log it corrects: ${P.pending()} ${JSON.stringify(P.rows[1])}`);
    ok(filed(P, 1, 1), 'and the log he signed is as he signed it');
  }

  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
})();
