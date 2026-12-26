/**
 * A SERVER REFUSAL IS NOT BEING OFFLINE.
 *
 * daily_jobsite's end-of-day Submit & Sign handled every /finalize failure the
 * same way:
 *
 *     } catch (finalizeErr) { console.warn('Finalize deferred...'); }
 *     await markFinalized(_key); setLocked(true);
 *     toast.success('Submitted & Signed', '...will sync when you are back online.');
 *
 * The server's completeness gate REFUSES an empty or unsigned log with a machine
 * code (FINALIZE_EMPTY_LOG / FINALIZE_MISSING_CP_SIGNATURE). Through that catch,
 * a refusal produced three compounding failures at once:
 *
 *   1. the CP was told the log was signed, locked, and would sync. It never
 *      would — the server had said no and would keep saying no.
 *   2. markFinalized makes the local draft IMMUTABLE (logbookDrafts.js
 *      writeDraft), so he could not fix the very condition being refused.
 *   3. the content push had SUCCEEDED, so there was no pending key, so the
 *      reconnect drain never retried it either. The divergence was silent,
 *      permanent, and the device read FINALIZED.
 *
 * What is asserted here, against the REAL shipped source: on a refusal nothing
 * claims success, markFinalized is never reached, the draft is still writable
 * afterwards (proved by running the real writeDraft over it, not by inferring
 * it), the screen is not navigated away from, and the reason is shown in the
 * CP's language through the SAME mechanism LogbookLockBar uses — as a toast AND
 * as a recorded refusal, since the toast is gone in four seconds and an unlocked
 * compliance record has to still say so afterwards. That record is written by
 * draftSync's real recordFinalizeError into a real store, and LogbookLockBar's
 * real mount effect is then run over it to prove the banner actually appears.
 *
 * THERE ARE THREE OUTCOMES, NOT TWO, and only one may promise a sync:
 *
 *   offline (no response at all) — the draft IS queued and the drain WILL
 *     re-apply /finalize, so the freeze and the promise are both true. Unchanged.
 *   4xx — the server judged this log and said no. A refusal.
 *   5xx — the server FAILED. Nothing locked, nothing queued (the content push
 *     succeeded, so there is no pending key to retry), so "signed and locked, it
 *     will sync when you are back online" is the same lie on a rarer path. It is
 *     a retryable failure and says so, reusing the existing generic copy.
 *
 * Offline is decided by the app-wide isOfflineError, not by a second predicate.
 *
 * Run:  node src/utils/dailyJobsiteFinalizeRefusal.test.cjs
 */
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');

const UTILS = __dirname;
const SRC = path.join(UTILS, '..');
const FRONTEND = path.join(SRC, '..');
const I18N = path.join(SRC, 'i18n');
const screenSrc = fs.readFileSync(path.join(FRONTEND, 'app', 'logbooks', 'daily_jobsite.jsx'), 'utf8');
const barSrc = fs.readFileSync(path.join(SRC, 'components', 'LogbookLockBar.jsx'), 'utf8');
const draftSyncSrc = fs.readFileSync(path.join(UTILS, 'draftSync.js'), 'utf8');
const draftsSrc = fs.readFileSync(path.join(UTILS, 'logbookDrafts.js'), 'utf8');
const offlineSrc = fs.readFileSync(path.join(UTILS, 'offlineState.js'), 'utf8');

let passed = 0, failed = 0;
function ok(cond, label) {
  if (cond) { passed += 1; console.log(`  PASS  ${label}`); }
  else { failed += 1; console.log(`  FAIL  ${label}`); }
}

// ── extraction ───────────────────────────────────────────────────────────────
function matchBalanced(text, openIdx, open, close) {
  let depth = 0;
  for (let i = openIdx; i < text.length; i += 1) {
    if (text[i] === open) depth += 1;
    else if (text[i] === close) {
      depth -= 1;
      if (depth === 0) return i;
    }
  }
  throw new Error('unbalanced region');
}
function decl(text, anchor) {
  const at = text.indexOf(anchor);
  if (at < 0) throw new Error(`anchor not found: ${anchor}`);
  const open = text.indexOf('{', at);
  return text.slice(at, matchBalanced(text, open, '{', '}') + 1);
}

const submitSrc = decl(screenSrc, 'const handleSubmitAndSign = async () => {');
// THE REFUSAL HANDLING MOVED, AND SO DID THIS FILE'S SUBJECT.
//
// End-of-day sign-once removed the /finalize call from handleSubmitAndSign:
// daily_jobsite is END_OF_DAY, the signature is not the freeze, and
// sweep_stale_end_of_day_logs closes the record at 3am ET instead. The three-way
// split lived inside that call's catch — so removing it would have left the
// app's most-filed log with NO refusal handling at all, and every assertion
// below would have gone green while testing a code path that no longer ran.
//
// The split moved to the CONTENT PUSH, where ssc_daily_safety_log has carried
// it since it was ported. Every claim this file makes still holds; they are
// asked of persistAndPush now, and both functions are executed for real.
const pushSrc = decl(screenSrc, 'const persistAndPush = async (submitStatus) => {');
const gateCopySrc = decl(screenSrc, 'const gateCopy = (code) => {');
const barGateCopySrc = decl(barSrc, 'const gateCopy = (code) =>');
// LogbookLockBar's mount effect — the READER of what the editor now writes.
const barEffectSrc = decl(barSrc, 'useEffect(() => {').replace(/^useEffect\(\(\) =>\s*/, '');

// ── the i18n layer (same technique as src/i18n/i18n.test.cjs) ────────────────
function loadI18n() {
  const strip = (f) => fs.readFileSync(path.join(I18N, f), 'utf8')
    .replace(/^import .*$/gm, '')
    .replace(/^export default /m, 'const __default = ');
  const idx = fs.readFileSync(path.join(I18N, 'index.js'), 'utf8')
    .replace(/^import .*$/gm, '')
    .replace(/^export (const|function) /gm, '$1 ')
    .replace(/^export default \{[\s\S]*?\};$/m, '');
  const preamble = `
    const useState = (init) => [typeof init === 'function' ? init() : init, () => {}];
    const useEffect = () => {};
    const useCallback = (fn) => fn;
  `;
  // eslint-disable-next-line no-new-func
  return new Function(`
    ${preamble}
    const en = (() => { ${strip('en.js')} return __default; })();
    const es = (() => { ${strip('es.js')} return __default; })();
    ${idx}
    return { CATALOGUES, LOCALES, translate };
  `)();
}
const I = loadI18n();
const tFor = (locale) => (key) => I.translate('finalize', key, locale);

// The screen's gateCopy, bound to a locale exactly as useT would bind it.
const gateCopyFor = (locale) =>
  // eslint-disable-next-line no-new-func
  new Function('tFinalize', `${gateCopySrc};\nreturn gateCopy;`)(tFor(locale));

// draftSync — the REAL module over an in-memory AsyncStorage, so the refusal the
// editor records and the refusal LogbookLockBar reads are the same bytes in the
// same store rather than two independent beliefs about a key name.
//
// LOADED, NOT RECONSTRUCTED. The regex import-strip this used to do also
// deleted `./signatureAffirmed`, which is why draftSync carried a duplicate
// predicate; esmHarness resolves it for real and stubs only what plain node
// cannot require. Nothing in this file exercises the drain, so the
// logbookDrafts stubs are inert -- but they are DECLARED, and a stub throws on
// any key it does not define, so "inert" is now checkable rather than assumed.
function loadDraftSync() {
  const store = {};
  const mod = loadEsm('src/utils/draftSync.js', {
    globals: { console: { log: () => {}, warn: () => {} } },
    stubs: {
      '@react-native-async-storage/async-storage': {
        getItem: async (k) => (k in store ? store[k] : null),
        setItem: async (k, v) => { store[k] = v; },
      },
      '@react-native-community/netinfo': { addEventListener: () => () => {} },
      './api': { logbooksAPI: {} },
      './logbookDrafts': {
        // draftSync -> logbookTiming (isVisitLog) -> markFinalized.
        markFinalized: async () => {},
        getPendingKeys: async () => [],
        readDraft: async () => null,
        setDraftBackendId: async () => {},
        clearPending: async () => {},
        markPending: async () => {},
        writeDraft: async () => {
          throw new Error('writeDraft reached: this file tests the refusal record, not the drain');
        },
        uploadPendingActivityPhotos: async () => {
          throw new Error('uploadPendingActivityPhotos reached: see writeDraft above');
        },
      },
    },
  });
  return { ...mod, store };
}
// finalizeErrorCode is pure, so one instance serves every caller below.
const { finalizeErrorCode } = loadDraftSync();

// The app-wide OFFLINE predicate — the real one, so "offline" in this test is
// the same thing it is in every other screen.
// The affirmation predicate, executed — not stubbed true. A harness that
// stubbed it would pass whatever the screen asked.
const { isAffirmedSignature, affirmationHintKey } = (() => {
  const body = fs.readFileSync(path.join(UTILS, 'signatureAffirmed.js'), 'utf8')
    .replace(/^import .*$/gm, '')
    .replace(/^export default [\s\S]*$/m, '')
    .replace(/^export (function|const) /gm, '$1 ');
  // eslint-disable-next-line no-new-func
  return new Function(`${body}
return { isAffirmedSignature, affirmationHintKey };`)();
})();

// The REAL crew gate, executed. handleSubmitAndSign calls it before anything
// below, so a stub returning [] would hide a gate that had stopped working.
const { crewsWithoutWork } = (() => {
  const body = fs.readFileSync(path.join(UTILS, 'dailyJobsiteModel.js'), 'utf8')
    .replace(/^export default [\s\S]*$/m, '')
    .replace(/^export (const|function|let) /gm, '$1 ');
  // eslint-disable-next-line no-new-func
  return new Function(`${body}
return { crewsWithoutWork };`)();
})();

const { isOfflineError } = (() => {
  const body = offlineSrc.replace(/^export (async function|function|const) /gm, '$1 ');
  // eslint-disable-next-line no-new-func
  return new Function(`${body}\nreturn { isOfflineError };`)();
})();

// logbookDrafts — the REAL store, over an in-memory AsyncStorage, so "the draft
// is still editable" is demonstrated rather than asserted from the absence of a
// call.
function loadDrafts() {
  const store = {};
  const body = draftsSrc
    .replace(/^import[\s\S]*?;\s*$/gm, '')
    .replace(/^export (async function|function|const) /gm, '$1 ');
  // eslint-disable-next-line no-new-func
  const mod = new Function('__env', `
    const AsyncStorage = __env.AsyncStorage;
    const Platform = __env.Platform;
    const FileSystem = __env.FileSystem;
    const inTurn = __env.inTurn;
    ${body}
    return { draftKey, readDraft, writeDraft, markFinalized, persistActivityPhotos };
  `)({
    inTurn: loadEsm('src/utils/inTurn.js').inTurn,
    AsyncStorage: {
      getItem: async (k) => (k in store ? store[k] : null),
      setItem: async (k, v) => { store[k] = v; },
    },
    Platform: { OS: 'web' },
    FileSystem: { documentDirectory: null },
  });
  return { ...mod, store };
}

// ── the harness ──────────────────────────────────────────────────────────────
const KEY = 'logbook_draft:proj1:daily_jobsite:2026-08-07';
const rejection = (status, code) => ({
  message: 'Request failed with status code ' + status,
  response: { status, data: { detail: code ? { code } : 'Something went wrong' } },
});
const offline = () => ({ message: 'Network Error' });

async function run({ pushError, savedId = 'log123', saveFailed = false, locale = 'en' } = {}) {
  const D = loadDrafts();
  await D.writeDraft(KEY, {
    data: { general_description: 'Shoring.' }, cp_signature: 'sig', cp_name: 'Casey', status: 'submitted',
  });
  // The real recorder/reader/clearer, sharing one store — see loadDraftSync.
  const S = loadDraftSync();

  const calls = {
    toasts: [], finalized: [], cleared: [], recorded: [], locked: [], back: 0, warns: [], pending: [],
    autosaveFailed: [],
  };
  const env = {
    saving: false,
    signing: false,
    // THE ESRA CONSENT GATE, satisfied. This harness EXECUTES the real
    // handleSubmitAndSign, so a dependency added to that handler has to be
    // supplied here or the lift throws — which is exactly what happened when
    // the gate landed, and is the harness doing its job.
    //
    // Stubbed to a plain yes on purpose: these cases are about what the screen
    // does with a FINALIZE REFUSAL, and a consent check that could refuse would
    // put a second reason for the same observable in every one of them.
    // consentGateCensus.test.cjs is what proves the gate is present and
    // correctly placed; this file proves the refusal path behind it.
    consent: { ensure: async () => true },
    // AFFIRMED, not merely present — round 6 finding 15. The screen used to ask
    // `!cpSignature` and production held `cp_signature: {}`: truthy, so it
    // passed, and every section of the filed report printed UNAFFIRMED. The
    // fixture is a real affirmed signature so the finalize paths below stay
    // reachable, and the REAL predicate runs against it.
    cpSignature: { affirmed: true, affirmedAt: '2026-08-07T09:00:00Z', signer_name: 'Casey' },
    isAffirmedSignature,
    affirmationHintKey,
    profileLoaded: true,
    setSigning: () => {},
    projectId: 'proj1',
    date: '2026-08-07',
    draftKey: D.draftKey,
    markFinalized: async (k) => { calls.finalized.push(k); return D.markFinalized(k); },
    // Spied but NOT stubbed: the real draftSync functions run, against the real
    // store, so what the screen writes is what LogbookLockBar will later read.
    clearFinalizeError: async (id) => { calls.cleared.push(id); return S.clearFinalizeError(id); },
    // `source` is the fourth argument and it is the whole point now: the
    // editor records on the OFFLINE path as well, and what keeps that from
    // claiming a refusal that never happened is the source/code pair. A stub
    // that dropped it would make every assertion below unable to tell the two
    // apart.
    recordFinalizeError: async (id, code, k, source) => {
      calls.recorded.push({ id, code, key: k, source });
      return S.recordFinalizeError(id, code, k, source);
    },
    finalizeErrorCode,
    isOfflineError,
    setLocked: (v) => { calls.locked.push(v); },
    // persistAndPush now also reports whether the LOCAL save landed, so the
    // submit gate can warn before the next signature. Stubbed rather than
    // ignored: an absent setter is a ReferenceError inside the function under
    // test, the outer catch swallows it into a generic toast, and every
    // assertion below then measures the harness instead of the screen.
    setAutosaveFailed: (v) => { calls.autosaveFailed.push(v); },
    router: {},
    backOr: (_r, home) => { calls.back += 1; calls.home = home; },
    // .error too: handleSubmitAndSign's outer catch uses it, and a console
    // stub missing a method turns a real assertion into a TypeError.
    console: {
      warn: (...a) => calls.warns.push(a.join(' ')),
      error: (...a) => calls.warns.push(a.join(' ')),
    },
    toast: {
      success: (title, body) => calls.toasts.push({ kind: 'success', title, body }),
      error: (title, body) => calls.toasts.push({ kind: 'error', title, body }),
      warning: (title, body) => calls.toasts.push({ kind: 'warning', title, body }),
    },
    // THE REAL persistAndPush, built below and injected — not a stub that
    // returns a verdict. A stub would decide the very thing under test.
    // `saveFailed` still forces the undefined path, for the one case that is
    // about handleSubmitAndSign's reaction to it rather than about the push.
    persistAndPush: null,
    // The stepper's own additions. `_key` moved out of this function and became
    // a memoized value on the component; the observation gate is new, and runs
    // BEFORE any of the finalize logic below, so it has to be satisfiable here.
    _key: KEY,
    observations: [],
    incompleteObservations: () => [],
    // The inspection gate is the observation gate's twin and runs beside it:
    // a fail with no note sends the CP back to Step 4 rather than refusing at
    // the signature. Satisfied here so the finalize paths below are reachable.
    checklistItems: {},
    incompleteInspections: () => [],
    // The crew gate runs beside the observation and inspection ones and BEFORE
    // the finalize paths below, so it has to be satisfiable here. Real
    // activities with work described, not a stub returning [] — a stub would
    // let the gate rot without this file noticing.
    activities: [{ company: 'Kestrel Electric', work_description: 'branch rough-in', work_locations: 'Floor 3' }],
    activitiesRef: { current: [{ company: 'Kestrel Electric', work_description: 'branch rough-in', work_locations: 'Floor 3' }] },
    crewsWithoutWork,
    // The description backstop runs before the finalize paths below, so the
    // fixture has to satisfy it. A real sentence, not a stub predicate — the
    // gate itself is what must keep working.
    generalDescription: 'Shoring and formwork on the third floor.',
    // The gate's sentence builder. Reached only when a crew is incomplete, and
    // the fixture above is complete — but an undefined identifier would throw
    // before any of that mattered.
    crewGapSentence: (gaps) => gaps.map((c) => `Crew ${c.row} of ${c.total}`).join('; '),
    setStep: () => {},
    // Real English copy, so the success-toast assertions ("back online",
    // "amendment") test the shipped sentence rather than a stub.
    t: (k) => I.translate('dailyJobsite', k, 'en'),
    logbooksAPI: {
      finalize: async () => { if (finalizeError) throw finalizeError; return { is_locked: true }; },
    },
    tFinalize: tFor(locale),
    gateCopy: gateCopyFor(locale),
  };
  // ── the push, built for real ───────────────────────────────────────────
  // Everything it closes over, stubbed at the EDGES only: storage, network,
  // toasts. Every decision inside it is the shipped code's.
  const pushEnv = {
    ...env,
    pendingCompressRef: { current: [] },
    activitiesRef: { current: [{ crew_id: 'C1', company: 'AAZ', photos: [] }] },
    activities: [{ crew_id: 'C1', company: 'AAZ', photos: [] }],
    cpName: 'Casey',
    date: '2026-08-07',
    persistActivityPhotos: async (rows) => rows,
    uploadPendingActivityPhotos: async (_p, rows) => ({
      activities: rows, uploaded: 0, remaining: 0, offline: false,
    }),
    hasPendingPhotoUploads: () => false,
    photoForPayload: (x) => x,
    draftBody: (rows) => ({ activities: rows }),
    writeDraft: D.writeDraft,
    // WHERE EACH PHOTO SITS IN THE DOCUMENT THE SERVER NOW HOLDS. The push
    // rebuilds this from the payload it just sent, because that write is the
    // moment the server's activity order becomes this list's order. The real
    // helper, sliced out of the screen — it is pure, and a stub returning an
    // empty map would let the rebuild rot unnoticed.
    servedCoordsRef: { current: new Map() },
    // One slice, not two: photoServeKey's body carries no brace of its own, so
    // `decl` from its anchor runs to the end of servedPhotoCoords and takes
    // both declarations — which is exactly the pair needed here.
    // eslint-disable-next-line no-new-func
    servedPhotoCoords: new Function(`
      ${decl(screenSrc, 'const photoServeKey = (photo) => String(')}
      return servedPhotoCoords;
    `)(),
    setDraftBackendId: async () => {},
    clearPending: async () => {},
    markPending: async (k) => { calls.pending.push(k); },
    setActivities: () => {},
    setExistingLogId: () => {},
    existingLogId: savedId,
    autoSave: async () => {},
    user: { role: 'cp' },
    // The push is what fails now. A refusal reaches the screen through the
    // content call, not through a finalize that no longer happens.
    logbooksAPI: {
      update: async () => { if (pushError) throw pushError; return { id: savedId }; },
      create: async () => { if (pushError) throw pushError; return { id: savedId }; },
    },
    // persistAndPush pulls the audit recorder in with require(); there is no
    // module loader inside new Function.
    require: () => ({ recordSignatureEvent: async () => {} }),
    // THE SERVER-NEWER GUARD'S INPUT, and null is the case this file is about.
    //
    // persistAndPush now refuses outright when the load found a server document
    // newer than the local draft (src/utils/draftFreshness.js) — pushing from
    // there is the wholesale $set that reverts a correction. Declared here
    // because this harness injects every free name explicitly: without it the
    // guard read an undeclared identifier and the whole function threw before
    // it reached the refusal path, which is precisely what this suite exists to
    // exercise.
    //
    // NULL, deliberately. Every assertion below is about a FINALIZE_* refusal
    // from the server on a log with no conflict; setting a conflict here would
    // stop the push before it was ever attempted and quietly turn this suite
    // into a test of the guard instead. The guard has its own coverage in
    // draftFreshness.test.cjs.
    draftConflict: null,
    // `work_trades` ON EVERY PAYLOAD ROW (the progress report's contract).
    // Declared for the same reason as draftConflict: this harness injects every
    // free name, and an undeclared one throws before the refusal path. Nothing
    // here is about which trade a crew's work belongs to -- the derivation is
    // executed in multiTradeCrewCards.test.cjs and recomputed by the server.
    rowWorkTrades: () => [],
    // AND THE PREDICATE THAT READS IT — THE REAL ONE, NOT A STUB.
    //
    // The guard is `if (submitRefused(draftConflict)) return;`, so the harness
    // owes this name for the same reason it owes `draftConflict` itself. It is
    // the SHIPPED function rather than `() => false`: a stub here would keep
    // this suite green while the real policy changed underneath it, and the
    // whole point of moving the rule into draftFreshness was that thirteen call
    // sites ask ONE predicate. A copy kept in step by hand is the shape this
    // change exists to delete.
    submitRefused: loadEsm('src/utils/draftFreshness.js', {
      stubs: { './api': { logbooksAPI: { getByProject: async () => [] } } },
    }).submitRefused,
  };
  // `persistAndPush` is the thing being BUILT here; leaving it in the env
  // would declare the same name twice inside the generated function.
  delete pushEnv.persistAndPush;
  const pushNames = Object.keys(pushEnv);
  // eslint-disable-next-line no-new-func
  const realPush = new Function(...pushNames, `${pushSrc}\nreturn persistAndPush;`)(
    ...pushNames.map((n) => pushEnv[n]),
  );
  env.persistAndPush = saveFailed ? async () => undefined : realPush;

  const names = Object.keys(env);
  // eslint-disable-next-line no-new-func
  const fn = new Function(...names, `${submitSrc}\nreturn handleSubmitAndSign;`)(
    ...names.map((n) => env[n]),
  );
  await fn();
  return { calls, D, S };
}

/**
 * Run LogbookLockBar's REAL mount effect over a store, and answer the only
 * question that matters: does the banner appear on this log, and saying what?
 *
 * `undefined` = no refusal on record (no banner). The effect is the component's
 * own source, and readFinalizeError is draftSync's own, so this proves the two
 * sides agree about the key and the record shape — not that they each match a
 * literal copied into this file.
 */
// SOURCE IS OBSERVED NOW, not just the code. The bar picks between four
// sentences on `refusedSource`, and the offline case has to land on its own
// one rather than on the two that promise a retry or promise the work is
// safely on the device.
//
// `setRefusedSource` was NOT being passed before. The bar's effect calls it
// right after setRefusedCode, so it threw a ReferenceError straight into the
// effect's own `.catch(() => {})` — invisibly, and only after the code had
// already been captured. Every assertion still passed. Passing it makes the
// harness run the effect the way the app runs it.
async function bannerFor(S, logId) {
  let refusedCode = 'UNSET';
  let refusedSource = 'UNSET';
  // eslint-disable-next-line no-new-func
  await new Function('logId', 'readFinalizeError', 'setRefusedCode', 'setRefusedSource',
    `return (async () => ${barEffectSrc})();`)(
    logId, S.readFinalizeError,
    (v) => { refusedCode = v; }, (v) => { refusedSource = v; },
  );
  await Promise.resolve(); await Promise.resolve(); await Promise.resolve();
  return { refusedCode, refusedSource, shown: refusedCode !== undefined };
}

const GENERIC = { en: I.translate('finalize', 'genericError', 'en'), es: I.translate('finalize', 'genericError', 'es') };
const CODES = ['FINALIZE_EMPTY_LOG', 'FINALIZE_MISSING_CP_SIGNATURE'];

(async () => {
  // ── 1. A FINALIZE_* REFUSAL ────────────────────────────────────────────────
  for (const code of CODES) {
    const { calls, D, S } = await run({ pushError: rejection(400, code) });

    ok(!calls.toasts.some((t) => t.kind === 'success'),
      `${code}: NO success toast — nothing claims the log was signed and locked`);
    ok(!JSON.stringify(calls.toasts).includes('back online'),
      `${code}: the CP is never told it "will sync when you are back online"`);
    ok(calls.finalized.length === 0,
      `${code}: markFinalized is NOT called — the local draft is not frozen`);
    ok(calls.locked.length === 0,
      `${code}: the form is not flipped read-only`);
    ok(calls.back === 0,
      `${code}: the screen is not navigated away from — the CP can fix it here`);

    // THE DRAFT IS ACTUALLY STILL EDITABLE. Proved by writing to it.
    const wrote = await D.writeDraft(KEY, { data: { general_description: 'Shoring and slab prep.' } });
    const after = await D.readDraft(KEY);
    ok(wrote === true && after.data.general_description === 'Shoring and slab prep.',
      `${code}: the draft accepts a content edit afterwards — the CP CAN fix what was refused`);
    ok(after.finalized === false,
      `${code}: and it is not marked finalized`);

    const err = calls.toasts.find((t) => t.kind === 'error');
    ok(!!err, `${code}: an error toast IS shown`);
    ok(err.title === I.translate('finalize', 'errorTitle', 'en'),
      `${code}: titled from the shared finalize namespace`);
    ok(err.body === I.translate('finalize', `code_${code}`, 'en'),
      `${code}: the body is the mapped reason for THIS code, not the generic fallback`);
    ok(err.body !== GENERIC.en, `${code}: ...and it really is its own message`);
    ok(!err.body.includes(code) && !err.body.includes('status code'),
      `${code}: the machine code and the axios message never reach the screen`);
    ok(!JSON.stringify(calls.toasts).includes('Something went wrong'),
      `${code}: the server's raw English detail is never rendered`);

    const es = await run({ pushError: rejection(400, code), locale: 'es' });
    const esErr = es.calls.toasts.find((t) => t.kind === 'error');
    // FLIPPED, not dropped. `finalize` is EN-only by ruling — a logbook is a
    // legal record filed with the DOB and these are the CP's lock/refusal
    // prompts. The guard that matters is unchanged: the CP is shown the MAPPED
    // copy for the code, never the server's raw detail. Under es that copy
    // resolves to English via translate()'s fallback, which is the difference
    // between "deliberately English" and "missing".
    ok(esErr.body === I.translate('finalize', `code_${code}`, 'es'),
      `${code}: an es-locale CP gets the mapped reason`);
    ok(esErr.body === err.body, `${code}: which is the English copy — EN-only namespace`);

    // ── AND IT OUTLIVES THE TOAST ──────────────────────────────────────────
    // The toast above is gone in four seconds. If the CP walks off the screen
    // while it fades, the refusal has to still be somewhere.
    ok(calls.recorded.length === 1 && calls.recorded[0].id === 'log123'
      && calls.recorded[0].code === code,
      `${code}: the refusal is RECORDED against this logbook id, not just toasted`);

    const raw = S.store.logbook_finalize_errors;
    ok(typeof raw === 'string', `${code}: written to the shared logbook_finalize_errors key`);
    const rec = JSON.parse(raw).log123;
    ok(rec && rec.code === code && rec.key === KEY && typeof rec.at === 'number',
      `${code}: in the drain's own { code, key, at } shape — the reader is not given a second format`);

    // THE BANNER ACTUALLY APPEARS. LogbookLockBar's real effect, over the real
    // reader, over the bytes the screen just wrote.
    const banner = await bannerFor(S, 'log123');
    ok(banner.shown, `${code}: LogbookLockBar's mount effect finds it — the persistent banner appears`);
    ok(banner.refusedCode === code, `${code}: carrying THIS code, so the banner names the real reason`);
    ok(gateCopyFor('en')(banner.refusedCode) === err.body,
      `${code}: and the banner reads exactly what the toast said`);

    // Nothing was recorded against a DIFFERENT log — the banner cannot leak.
    const other = await bannerFor(S, 'someOtherLog');
    ok(!other.shown, `${code}: no banner on any other log`);
  }

  // ── 2. A 4xx with NO recognised code is still a refusal ────────────────────
  {
    const { calls, S } = await run({ pushError: rejection(403, null) });
    ok(calls.finalized.length === 0 && !calls.toasts.some((t) => t.kind === 'success'),
      '403: the server answered and said no — not frozen, not announced as success');
    const err = calls.toasts.find((t) => t.kind === 'error');
    ok(err && err.body === GENERIC.en,
      '403: falls back to the bilingual generic message, never to the server prose');
    const banner = await bannerFor(S, 'log123');
    ok(banner.shown && banner.refusedCode === null,
      '403: recorded with no code — the banner still appears, carrying the generic reason');
  }

  // ── 3. A GENUINE OFFLINE PUSH QUEUES, AND FREEZES NOTHING ─────────────────
  //
  // THIS CASE INVERTED, and the inversion is the whole end-of-day change. It
  // used to assert "the log IS frozen on this device — an EOD sign with no
  // signal must still hold", which was right while the signature WAS the
  // freeze. It is not any more: daily_jobsite is END_OF_DAY, he signs once, the
  // record stays open for the rest of the day, and
  // sweep_stale_end_of_day_logs closes it at 3am ET.
  //
  // So nothing freezes here, offline or not — and that is a stronger statement
  // than the old one, because it holds on every path rather than on three of
  // four. What survives untouched is the PROMISE: the draft is queued and the
  // drain sends it, so "it will sync" is still true.
  {
    const { calls, D, S } = await run({ pushError: offline() });
    ok(calls.finalized.length === 0,
      'offline: NOTHING is frozen on the device — the signature is not the freeze '
      + 'on an end-of-day log, and the 3am sweep is what closes it');
    ok(calls.locked.length === 0,
      'offline: the form does NOT go read-only — he can still add the afternoon');
    ok(calls.pending.length === 1,
      'offline: but the draft IS queued, which is what makes the promise true');
    const s = calls.toasts.find((t) => t.kind === 'success');
    ok(!!s && /stays open/.test(s.body),
      'offline: and he is told the log stays open rather than that it was locked');
    ok(calls.back === 1, 'offline: he is still returned to the list');
    ok(!calls.toasts.some((t) => t.kind === 'error'), 'offline: no error is shown');

    const after = await D.readDraft(KEY);
    ok(after.finalized !== true,
      'offline: the draft is NOT frozen locally — it has to stay writable, '
      + 'because the rest of the day still has to go into it');

    // CHANGED BY RULING, 2026-08-19. This used to assert that NOTHING is
    // recorded offline, and its reason was sound: the server never refused
    // anything, and claiming a refusal that did not happen is its own kind of
    // lie. What changed is not that reason — it is that silence was the wrong
    // way to honour it. He is signing a legal record, and a phone holding data
    // the server does not is exactly what he needs to know before he attests.
    //
    // So the protection moves from "nothing is recorded" to "nothing claims a
    // REFUSAL": one record, its own code, its own source, its own sentence.
    ok(calls.recorded.length === 1,
      'offline: the unsynced state IS recorded — he is told before he signs again');
    ok(calls.recorded[0].code === 'NOT_ON_SERVER',
      'offline: under its OWN code, never a finalize/refusal code');
    ok(calls.recorded[0].source === 'unsynced',
      'offline: and its own source, so the bar can pick the right sentence');
    const banner = await bannerFor(S, 'log123');
    ok(banner.shown, 'offline: a banner IS raised');
    ok(banner.refusedSource === 'unsynced',
      'offline: and the bar reads it back as the UNSYNCED case, so it renders '
      + 'ON THIS DEVICE ONLY rather than NOT LOCKED ON THE SERVER');
    ok(banner.refusedCode === 'NOT_ON_SERVER',
      'offline: with the unsynced code, never a refusal code');
  }

  // ── 3b. SIGN ONCE, FREEZE AT END OF DAY — the contract itself ─────────────
  //
  // Asserted on the happy path too, not only the failure paths: a signature
  // that quietly started freezing again would otherwise only be caught by the
  // offline case above, and that is the rarest path of the four.
  {
    const { calls, D } = await run({});
    ok(calls.finalized.length === 0 && calls.locked.length === 0,
      'signed: the log is NOT frozen — no markFinalized, no read-only flip');
    const after = await D.readDraft(KEY);
    ok(after.finalized !== true, 'signed: and the draft stays writable');
    const s = calls.toasts.find((t) => t.kind === 'success');
    ok(!!s && /stays open/.test(s.body) && /closes overnight/.test(s.body),
      'signed: he is told it stays open today and closes overnight — a CP told '
      + 'only "filed" would not add the afternoon\'s photos');
  }
  ok(!/logbooksAPI\.finalize/.test(submitSrc) && !/logbooksAPI\.finalize/.test(pushSrc),
    'the screen never calls /finalize at all — the sweep is what closes the day');
  ok(!/markFinalized/.test(submitSrc),
    'and never marks the local draft finalized on a signature');

  // ── 4. A 5xx IS NOT BEING OFFLINE EITHER ──────────────────────────────────
  // The server FAILED rather than judged. Nothing is locked and nothing is
  // queued — the content push succeeded, so there is no pending key for the
  // drain to retry — so "signed and locked, it will sync when you are back
  // online" is the same lie as the refusal case on a rarer path.
  for (const status of [500, 502, 503]) {
    const { calls, D, S } = await run({ pushError: rejection(status, null) });

    ok(!calls.toasts.some((t) => t.kind === 'success'),
      `${status}: NO success toast — the log is not locked anywhere`);
    ok(!JSON.stringify(calls.toasts).includes('back online'),
      `${status}: the CP is NOT told it will sync when he is back online — nothing is queued`);
    ok(!JSON.stringify(calls.toasts).includes('locked'),
      `${status}: and nothing claims it is locked`);
    ok(calls.finalized.length === 0,
      `${status}: markFinalized is NOT called — the draft must stay retryable`);
    ok(calls.locked.length === 0, `${status}: the form is not flipped read-only`);
    ok(calls.back === 0, `${status}: the CP is left on the screen, where the retry button is`);

    const wrote = await D.writeDraft(KEY, { data: { general_description: 'Shoring, slab prep.' } });
    const after = await D.readDraft(KEY);
    ok(wrote === true && after.finalized === false
      && after.data.general_description === 'Shoring, slab prep.',
      `${status}: the draft is still editable — press Submit & Sign again when the server is well`);

    const err = calls.toasts.find((t) => t.kind === 'error');
    ok(!!err && err.title === I.translate('finalize', 'errorTitle', 'en'),
      `${status}: an error IS shown, from the shared finalize namespace`);
    const body = err ? err.body : '';
    ok(body === GENERIC.en,
      `${status}: reusing the existing generic "could not be finalized, please try again" copy`);
    ok(!/back online|offline/i.test(body),
      `${status}: which does not describe it as an offline condition`);
    ok(!body.includes(String(status)) && !body.includes('status code'),
      `${status}: no HTTP status or axios prose reaches the CP`);

    const es = await run({ pushError: rejection(status, null), locale: 'es' });
    const esErr = es.calls.toasts.find((t) => t.kind === 'error');
    ok(esErr && esErr.body === GENERIC.es && esErr.body === GENERIC.en,
      `${status}: and an es-locale CP gets the same English generic (EN-only)`);

    // CHANGED BY RULING, 2026-08-19. This asserted that NOTHING is recorded on
    // a 5xx, and its reason was about the COPY: "the banner's own copy says the
    // log is frozen on this device and queued. On a 5xx it is neither."
    //
    // Half of that objection was already wrong — a 5xx with a good local write
    // DOES queue the key (markPending runs) — and the other half is answered by
    // there now being a second sentence. `notOnServerHint` says saved here and
    // queued to upload, which is exactly true on a 5xx. What must still never
    // happen is the REFUSAL wording, because the server named no condition.
    ok(calls.recorded.length === 1,
      `${status}: the unsynced state IS recorded — the log is not on the server`);
    ok(calls.recorded[0].code === 'NOT_ON_SERVER'
      && calls.recorded[0].source === 'unsynced',
      `${status}: under the unsynced code and source, never a refusal`);
    const b5 = await bannerFor(S, 'log123');
    ok(b5.shown && b5.refusedSource === 'unsynced',
      `${status}: so the bar renders ON THIS DEVICE ONLY, not "NOT LOCKED ON THE SERVER"`);
  }

  // ── 4b. THE THREE BRANCHES ARE GENUINELY DISTINCT ─────────────────────────
  {
    const off = (await run({ pushError: offline() })).calls;
    const five = (await run({ pushError: rejection(500, null) })).calls;
    const four = (await run({ pushError: rejection(400, 'FINALIZE_EMPTY_LOG') })).calls;

    // NONE of the three freezes anything now — the signature is not the freeze
    // on an end-of-day log. What still separates them is the PROMISE: only the
    // genuinely offline one is queued and told it will sync.
    ok(off.finalized.length === 0 && five.finalized.length === 0 && four.finalized.length === 0,
      '3-way: none of the three freezes the log — that is the sweep\'s job now');
    ok(off.pending.length === 1 && five.pending.length === 1 && four.pending.length === 0,
      '3-way: offline and 5xx are QUEUED; a 4xx is not — the server will keep '
      + 'saying no, so a retry would be refused identically');
    ok(off.toasts.some((t) => t.kind === 'success')
      && !five.toasts.some((t) => t.kind === 'success')
      && !four.toasts.some((t) => t.kind === 'success'),
      '3-way: ONLY a genuine offline claims success');
    // ALL THREE record now, and the CODES are what keep them distinct. The
    // claim being protected is unchanged: only the 4xx may say the server
    // refused. The other two say the log has not reached it, which is true of
    // both and is a different sentence.
    ok(off.recorded.length === 1 && five.recorded.length === 1 && four.recorded.length === 1,
      '3-way: every failed push leaves a durable trace — none of them is silent');
    ok(off.recorded[0].code === 'NOT_ON_SERVER' && five.recorded[0].code === 'NOT_ON_SERVER',
      '3-way: offline and 5xx record NOT_ON_SERVER — the push did not land');
    ok(four.recorded[0].code !== 'NOT_ON_SERVER',
      '3-way: ONLY the 4xx records the condition the SERVER named');
    ok(off.recorded[0].source === 'unsynced' && five.recorded[0].source === 'unsynced'
      && four.recorded[0].source === 'editor',
      '3-way: and the sources differ, so the bar never calls a dead zone a refusal');
    const b5 = (five.toasts.find((t) => t.kind === 'error') || {}).body;
    const b4 = (four.toasts.find((t) => t.kind === 'error') || {}).body;
    ok(!!b5 && !!b4 && b5 !== b4,
      '3-way: a server failure and a refusal do not read the same to the CP');

    // The predicate is the app's, not a second one invented here. Asserted on
    // the SOURCE MODULE rather than the exact named-import list: the screen now
    // also pulls settleFetch from it for the weather fetch, and pinning the
    // list would fail on a file that had become MORE consistent, not less.
    // What matters is that isOfflineError comes from src/utils/offlineState and
    // is not redefined locally.
    ok(/import \{[^}]*\bisOfflineError\b[^}]*\} from '\.\.\/\.\.\/src\/utils\/offlineState'/.test(screenSrc),
      '3-way: offline is decided by the app-wide isOfflineError, the same predicate settleFetch uses');
    ok(!/(const|function)\s+isOfflineError/.test(screenSrc),
      '3-way: ...and the screen does not define a second one of its own');
    ok(/const offline = isOfflineError\(pushErr\);/.test(pushSrc),
      '3-way: ...and it is applied to the PUSH error — the call that can now '
      + 'be refused, since no finalize is attempted');
    ok(!/error\.response|!pushErr\?\.response/.test(pushSrc),
      '3-way: persistAndPush does not re-derive "offline" from the response object');

    // isOfflineError's own contract, so the branch above cannot be read wrong.
    ok([400, 500, 502, 503].every((status) => !isOfflineError({ response: { status }, request: {} })),
      '3-way: isOfflineError is false whenever a server answered — a 5xx can never take the offline branch');
  }

  // ── 5. A SUCCESSFUL push ──────────────────────────────────────────────────
  {
    const { calls, S } = await run({});
    ok(calls.finalized.length === 0 && calls.locked.length === 0 && calls.back === 1,
      'success: signed and dismissed, and NOT frozen — the record stays open');
    const s = calls.toasts.find((t) => t.kind === 'success');
    ok(!!s && /stays open/.test(s.body),
      'success: the CP is told the log stays open, not that it is locked. He is '
      + 'the one who has to put the afternoon into it.');
    ok(calls.cleared.includes('log123'),
      'success: a refusal previously recorded by the drain is CLEARED, so the LockBar banner goes');
    ok(calls.recorded.length === 0, 'success: nothing recorded');

    // And the clear really removes what a refusal wrote: record, then finalize.
    await S.recordFinalizeError('log123', 'FINALIZE_EMPTY_LOG', KEY);
    ok((await bannerFor(S, 'log123')).shown, 'success: (a recorded refusal does raise the banner)');
    await S.clearFinalizeError('log123');
    ok(!(await bannerFor(S, 'log123')).shown,
      'success: ...and the clear on a real finalize takes the banner away again');
  }

  // ── 6. An OFFLINE save (no server id at all) ──────────────────────────────
  {
    const { calls } = await run({ savedId: null, pushError: offline() });
    ok(calls.finalized.length === 0 && calls.back === 1,
      'no server id: nothing is frozen, and he is still returned to the list');
    // RECORDED AGAINST THE DRAFT KEY, because there is no server id to hang it
    // on — and this is the case that most needs the banner: the log exists
    // NOWHERE but this phone. It is also the case a clear-by-id-only would have
    // left up forever, which is why draftSync clears by key as well.
    ok(calls.recorded.length === 1,
      'no server id: the unsynced state is recorded');
    ok(calls.recorded[0].code === 'NOT_ON_SERVER',
      'no server id: under the unsynced code, not a refusal code');
    ok(calls.recorded[0].id === calls.recorded[0].key,
      'no server id: recorded against the DRAFT KEY, the only handle there is');
  }

  // ── 7. A save that FAILED still aborts before anything is frozen ──────────
  {
    const { calls } = await run({ saveFailed: true });
    ok(calls.finalized.length === 0 && calls.toasts.length === 0 && calls.back === 0
      && calls.recorded.length === 0,
      'failed save: returns early — handleSave already reported it, and nothing is frozen or recorded');
  }

  // ── 8. THE MECHANISM IS REUSED, NOT REBUILT ──────────────────────────────
  ok(/from '\.\.\/\.\.\/src\/utils\/draftSync'/.test(screenSrc)
    && /finalizeErrorCode/.test(screenSrc) && /clearFinalizeError/.test(screenSrc),
    'reuse: the screen imports draftSync`s finalize-error helpers rather than parsing the error itself');
  ok(!/response\?\.data\?\.detail/.test(pushSrc) && !/\.data\.detail/.test(pushSrc),
    'reuse: persistAndPush never touches response.data.detail — that stays inside finalizeErrorCode');
  ok(/useT\('finalize'\)/.test(screenSrc),
    'reuse: the copy comes from LogbookLockBar`s own `finalize` namespace, not a second catalogue');

  // ── ONE RECORDER, ONE KEY ────────────────────────────────────────────────
  // The banner only appears if both sides use the same store. They do because
  // there is only one implementation — asserted here so it stays that way.
  ok(/^export async function recordFinalizeError\(/m.test(draftSyncSrc),
    'reuse: recordFinalizeError is EXPORTED from draftSync — the drain is no longer its only writer');
  ok(/import \{[^}]*recordFinalizeError[^}]*\} from '\.\.\/\.\.\/src\/utils\/draftSync'/.test(screenSrc),
    'reuse: the screen imports that same recorder rather than writing storage itself');
  ok(/readFinalizeError/.test(barSrc) && /from '\.\.\/utils\/draftSync'/.test(barSrc),
    'reuse: LogbookLockBar reads through draftSync too — writer and reader share one module');
  ok((draftSyncSrc.match(/'logbook_finalize_errors'/g) || []).length === 1,
    'reuse: the storage key is a single literal in draftSync');
  ok(!/logbook_finalize_errors/.test(screenSrc) && !/logbook_finalize_errors/.test(barSrc),
    'reuse: and neither the screen nor the LockBar restates it — there is nothing to drift');
  ok(!/AsyncStorage/.test(pushSrc),
    'reuse: persistAndPush never touches AsyncStorage directly');

  // The two gateCopy implementations must follow the SAME rule.
  const norm = (s) => s.replace(/\s+/g, ' ').replace(/^const gateCopy = \(code\) =>\s*\{?/, '').trim();
  ok(norm(gateCopySrc).replace(/tFinalize/g, 't') === norm(barGateCopySrc).replace(/;$/, ''),
    'reuse: the screen`s gateCopy is LogbookLockBar`s rule verbatim (only the translator name differs)');
  for (const loc of I.LOCALES) {
    for (const code of [...CODES, 'FINALIZE_SOMETHING_NEW', null]) {
      // eslint-disable-next-line no-new-func
      const barCopy = new Function('t', `${barGateCopySrc};\nreturn gateCopy;`)(tFor(loc))(code);
      ok(gateCopyFor(loc)(code) === barCopy,
        `reuse: ${code || 'no code'}/${loc} reads identically on the screen and on the LockBar banner`);
    }
  }

  ok(/const refused = typeof status === 'number' && status >= 400 && status < 500;/.test(pushSrc),
    'source: the refusal test is the HTTP status the server answered with');
  // THE ORDERING ASSERTION IS GONE BECAUSE THE THING IT ORDERED IS GONE. It
  // pinned "the refusal returns BEFORE markFinalized", which is what kept the
  // draft editable while a signature still froze it. Nothing freezes on a
  // signature now, so the property it protected holds unconditionally — and
  // that is asserted directly, on every path, above and here.
  ok(!/markFinalized/.test(submitSrc) && !/markFinalized/.test(pushSrc),
    'source: neither the signature nor the push freezes the draft — there is no '
    + 'ordering left to get wrong');
  ok(/return undefined;/.test(pushSrc),
    'source: a refused push returns undefined, which is what stops the caller '
    + 'announcing anything at all');
  ok(!/catch \(finalizeErr\) \{\s*\/\/ Offline \/ server refused\./.test(screenSrc),
    'source: the old "offline / server refused" catch-all is gone');

  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
  console.log('ALL PASSED');
})();
