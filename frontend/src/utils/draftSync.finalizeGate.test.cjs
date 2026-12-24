/**
 * The FINALIZE COMPLETENESS GATE, client side.
 *
 * The server refuses to finalize an empty or unsigned log and says so with a
 * machine CODE only — detail: {"code": "FINALIZE_EMPTY_LOG"} — because the
 * convention here is that the server names the condition and the client owns
 * the wording (backend/server.py:14638-14645). Two things had to be true for a
 * CP to ever learn that, and neither was:
 *
 *   1. draftSync's reconnect drain swallowed the finalize outright
 *      (`catch (_e) {}`) and then cleared the pending key anyway, so a refusal
 *      was invisible AND unretried — locked on the device, unlocked on the
 *      server, forever.
 *   2. LogbookLockBar rendered the server's raw English `detail` — which for
 *      the gate is now an object, so it would render nothing useful at all, and
 *      for a Spanish-speaking CP renders English regardless.
 *
 * Everything below runs the REAL shipped source: the modules are read,
 * stripped of their imports and evaluated against stubs (the harness
 * src/i18n/i18n.test.cjs uses), and LogbookLockBar's gateCopy is extracted
 * VERBATIM by brace matching (the harness src/utils/checkinCardGate.test.cjs
 * uses). Nothing here is a hand-copy of the logic under test.
 *
 * Run:  node src/utils/draftSync.finalizeGate.test.cjs
 */
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');

const UTILS = __dirname;
const SRC = path.join(UTILS, '..');
const I18N = path.join(SRC, 'i18n');

let passed = 0, failed = 0;
function ok(cond, label) {
  if (cond) { passed += 1; console.log(`  PASS  ${label}`); }
  else { failed += 1; console.log(`  FAIL  ${label}`); }
}

// ── The two codes the SERVER actually returns ────────────────────────────────
// Read out of server.py so a renamed code fails here instead of silently
// falling back to the generic message in the app.
const serverSrc = fs.readFileSync(
  path.join(SRC, '..', '..', 'backend', 'server.py'), 'utf8');
const SERVER_CODES = [...new Set(
  [...serverSrc.matchAll(/"code":\s*"(FINALIZE_[A-Z_]+)"/g)].map((m) => m[1]),
)].sort();
ok(SERVER_CODES.length === 2
  && SERVER_CODES.includes('FINALIZE_EMPTY_LOG')
  && SERVER_CODES.includes('FINALIZE_MISSING_CP_SIGNATURE'),
  `server.py returns exactly the 2 gate codes (${SERVER_CODES.join(', ')})`);
ok(/detail=\{"code":\s*"FINALIZE_EMPTY_LOG"\}/.test(serverSrc.replace(/\s+/g, ' ')),
  'server.py returns the code inside detail as an object, not as prose');

// ── Load the i18n layer (same technique as src/i18n/i18n.test.cjs) ───────────
function loadI18n() {
  const strip = (f) => fs.readFileSync(path.join(I18N, f), 'utf8')
    .replace(/^import .*$/gm, '')
    .replace(/^export default /m, 'const __default = ');
  const en = strip('en.js');
  const es = strip('es.js');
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
    const en = (() => { ${en} return __default; })();
    const es = (() => { ${es} return __default; })();
    ${idx}
    return { CATALOGUES, LOCALES, translate, setLocale };
  `)();
}
const I = loadI18n();

// ── LogbookLockBar's gateCopy, extracted VERBATIM ────────────────────────────
const barSrc = fs.readFileSync(path.join(SRC, 'components', 'LogbookLockBar.jsx'), 'utf8');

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
function extractBlock(src, anchor, label) {
  const at = src.indexOf(anchor);
  if (at < 0) throw new Error(`${label} not found in LogbookLockBar.jsx`);
  const open = src.indexOf('{', at);
  return src.slice(at, matchBalanced(src, open, '{', '}') + 1);
}
const gateCopySrc = extractBlock(barSrc, 'const gateCopy = (code) =>', 'gateCopy');
const doFinalizeSrc = extractBlock(barSrc, 'const doFinalize = async () =>', 'doFinalize');

// Bind the extracted arrow to a translator for one locale, exactly as useT does.
function gateCopyFor(locale) {
  // eslint-disable-next-line no-new-func
  return new Function('t', `${gateCopySrc};\nreturn gateCopy;`)(
    (key) => I.translate('finalize', key, locale));
}

// ── 1. Both codes map to real, non-empty, DIFFERENT copy in EN and ES ────────
const GENERIC = { en: I.translate('finalize', 'genericError', 'en'), es: I.translate('finalize', 'genericError', 'es') };
for (const code of SERVER_CODES) {
  for (const loc of I.LOCALES) {
    const copy = gateCopyFor(loc)(code);
    ok(typeof copy === 'string' && copy.trim().length > 0,
      `${code}/${loc}: maps to non-empty copy`);
    ok(copy !== GENERIC[loc],
      `${code}/${loc}: maps to its OWN message, not the generic fallback`);
    ok(!copy.includes(code) && copy !== `code_${code}`,
      `${code}/${loc}: renders prose, never the machine code or the catalogue key`);
  }
  // FLIPPED, not dropped. `finalize` is EN-only by ruling: a logbook is a legal
  // record filed with the DOB and these are the CP's lock and refusal prompts.
  // Every guard above still runs under BOTH locales — non-empty, its own
  // message, never the raw code. What changed is that es now resolves to the
  // English string through translate()'s fallback, which is what makes it
  // "deliberately English" rather than "missing".
  ok(gateCopyFor('en')(code) === gateCopyFor('es')(code),
    `${code}: es resolves to the English copy — EN-only namespace`);
}

// ── 2. An unrecognised code falls back to the bilingual generic ──────────────
// This is the BLOCK_LABELS rule from backend/checkin.html:1508-1518: a code the
// client has never heard of must still produce a sentence in the CP's language.
for (const loc of I.LOCALES) {
  ok(gateCopyFor(loc)('FINALIZE_SOMETHING_NEW') === GENERIC[loc],
    `unknown code/${loc}: falls back to the generic message`);
  ok(gateCopyFor(loc)(null) === GENERIC[loc],
    `no code at all/${loc}: falls back to the generic message`);
  ok(GENERIC[loc].trim().length > 0, `generic/${loc}: is non-empty`);
}
ok(GENERIC.en === GENERIC.es,
  'the generic fallback resolves to English under es — finalize is EN-only');

// ── 3. The server's raw English detail is never surfaced ─────────────────────
ok(!/detail/.test(doFinalizeSrc),
  'doFinalize never touches response.data.detail — it maps the code instead');
ok(/finalizeErrorCode\(e\)/.test(doFinalizeSrc) && /gateCopy\(/.test(doFinalizeSrc),
  'doFinalize routes the error through finalizeErrorCode -> gateCopy');
ok(!/e\?\.message/.test(doFinalizeSrc),
  'doFinalize does not fall back to the English axios message either');
ok(/useT\('finalize'\)/.test(barSrc), 'LogbookLockBar pulls its copy from the i18n layer');
ok(/readFinalizeError/.test(barSrc) && /clearFinalizeError/.test(barSrc),
  'LogbookLockBar reads the recorded drain refusal and clears it on success');
ok((barSrc.match(/\{notLockedBanner\}/g) || []).length === 3,
  'the not-locked banner renders on all 3 of LogbookLockBar`s return paths');

// ── Load draftSync FOR REAL, against stubs ───────────────────────────────────
//
// Was: read the source, delete its imports by regex, hand-declare the
// identifiers the exercised path happened to touch. That deleted
// `./signatureAffirmed` too -- it imports nothing and loads cleanly, but the
// strip is line-based -- which is why draftSync carried a hand-copy of
// isAffirmedSignature. It also declared neither writeDraft nor
// uploadPendingActivityPhotos, both of which draftSync imports; that passed
// only because nothing here reaches them.
//
// esmHarness loads relative imports for real and demands an explicit stub for
// what plain node cannot require. Every stub throws on an undeclared key.
// The raw text as well: the assertions further down scan the SOURCE for
// ordering and for absences, which is a different question from executing
// it and stays a string search.
const draftSyncSrc = fs.readFileSync(path.join(UTILS, 'draftSync.js'), 'utf8');

function loadDraftSync(env) {
  return loadEsm('src/utils/draftSync.js', {
    globals: { console: env.console },
    stubs: {
      '@react-native-async-storage/async-storage': env.AsyncStorage,
      '@react-native-community/netinfo': env.NetInfo,
      './api': { logbooksAPI: env.logbooksAPI },
      './logbookDrafts': {
        // draftSync -> logbookTiming (isVisitLog) -> markFinalized.
        markFinalized: async () => {},
        getPendingKeys: env.getPendingKeys,
        readDraft: env.readDraft,
        setDraftBackendId: env.setDraftBackendId,
        clearPending: env.clearPending,
        markPending: async () => {},
        writeDraft: async () => {
          throw new Error('writeDraft reached: this file does not exercise the photo branch');
        },
        uploadPendingActivityPhotos: async () => {
          throw new Error('uploadPendingActivityPhotos reached: see writeDraft above');
        },
      },
      // './signatureAffirmed' is NOT stubbed: the drain gate under test is the
      // real predicate, the same one the PDF renderer asks.
    },
  });
}

const KEY = 'logbook_draft:proj1:hot_work:2026-08-04';
const keyFor = (logType) => `logbook_draft:proj1:${logType}:2026-08-04`;

/**
 * `logType`, `finalized`, `signature` and `createResult` are overridable
 * because the freeze gate is no longer a two-state thing.
 *
 *   finalized: false + a signed body  is the state the END_OF_DAY editors and
 *     LogbookLockBar both leave behind, and it is what applyRemoteFreeze used
 *     to answer with a bare `ok: true`.
 *   logType    decides whether anything ELSE will ever apply that freeze —
 *     the sweep excludes VISIT_LOG_TYPES, so site_superintendent_log is the
 *     one class with no second actor.
 *   createResult covers the 200-that-names-no-record shape.
 */
function makeEnv({
  finalizeError, hasBackendId = true, logType = 'hot_work',
  finalized = true, signature = { affirmed: true }, status = 'submitted',
  createResult = { id: 'newlog9' },
} = {}) {
  const store = {};              // AsyncStorage
  const calls = { cleared: [], finalized: [], updated: [], created: [], boundIds: [] };
  const key = keyFor(logType);
  return {
    calls,
    store,
    key,
    env: {
      console: { log: () => {}, warn: () => {} },
      NetInfo: { addEventListener: () => () => {} },
      AsyncStorage: {
        getItem: async (k) => (k in store ? store[k] : null),
        setItem: async (k, v) => { store[k] = v; },
      },
      getPendingKeys: async () => [key],
      readDraft: async () => ({
        data: { note: 'below-grade pre-work' },
        // AFFIRMED, not a bare string. The drain now asks the same question
        // the PDF renderer asks, so a fixture that merely has *something* in
        // cp_signature is refused before it reaches the transport this file is
        // about. See signatureAffirmed.test.cjs.
        cp_signature: signature,
        cp_name: 'CP',
        status,
        backend_id: hasBackendId ? 'log123' : null,
        finalized,
      }),
      setDraftBackendId: async (k, id) => { calls.boundIds.push(id); },
      clearPending: async (k) => { calls.cleared.push(k); },
      markPending: async () => {},
      logbooksAPI: {
        update: async (id, body) => { calls.updated.push(id); return { id }; },
        create: async (body) => { calls.created.push(body); return createResult; },
        finalize: async (id) => {
          calls.finalized.push(id);
          if (finalizeError) throw finalizeError;
          return { id, is_locked: true };
        },
      },
    },
  };
}
const gateRejection = (code) => ({
  message: 'Request failed with status code 400',
  response: { status: 400, data: { detail: { code } } },
});

(async () => {
  // ── 4. finalizeErrorCode: the code, and NOTHING else, escapes the module ───
  const { finalizeErrorCode } = loadDraftSync(makeEnv().env);
  ok(finalizeErrorCode(gateRejection('FINALIZE_EMPTY_LOG')) === 'FINALIZE_EMPTY_LOG',
    'finalizeErrorCode: pulls the machine code out of detail.code');
  ok(finalizeErrorCode(gateRejection('FINALIZE_MISSING_CP_SIGNATURE')) === 'FINALIZE_MISSING_CP_SIGNATURE',
    'finalizeErrorCode: reads both gate codes');
  ok(finalizeErrorCode({ response: { data: { detail: 'Logbook not found' } } }) === null,
    'finalizeErrorCode: a PROSE detail returns null — English server text can never leak to the UI');
  ok(finalizeErrorCode({ response: { data: { detail: { code: 'SOMETHING_ELSE' } } } }) === null,
    'finalizeErrorCode: a non-FINALIZE code is not treated as a gate code');
  ok(finalizeErrorCode({ message: 'Network Error' }) === null,
    'finalizeErrorCode: an offline error carries no code');
  ok(finalizeErrorCode(undefined) === null, 'finalizeErrorCode: tolerates a missing error');

  // ── 5. A refused finalize is NOT swallowed, and the draft stays pending ────
  for (const code of [...SERVER_CODES, null]) {
    const label = code || 'an unrecognised failure';
    const h = makeEnv({ finalizeError: code ? gateRejection(code) : new Error('Network Error') });
    const mod = loadDraftSync(h.env);
    const res = await mod.syncPendingDrafts();

    ok(res.synced === 0 && res.finalizeRefused === 1,
      `${label}: the drain reports the push as NOT synced`);
    ok(h.calls.cleared.length === 0,
      `${label}: clearPending was NOT called — the draft stays PENDING and retries`);
    ok(h.calls.updated.length === 1 && h.calls.finalized.length === 1,
      `${label}: the content still landed; only the freeze failed`);
    ok(h.store[KEY] === undefined,
      `${label}: the draft itself is untouched — nothing is lost`);

    const rec = await mod.readFinalizeError('log123');
    ok(rec !== null && rec.code === code,
      `${label}: the refusal is recorded against the logbook id for the UI to surface`);
    ok(rec.key === KEY, `${label}: the record carries the draft key it came from`);
    ok(JSON.stringify(h.store).indexOf('Request failed') === -1,
      `${label}: no raw English server/axios text is persisted`);
    ok(await mod.readFinalizeError('some-other-log') === null,
      `${label}: the record is scoped to ITS log — no banner on an unrelated one`);
  }

  // ── 6. The create path is guarded the same way ─────────────────────────────
  {
    const h = makeEnv({ finalizeError: gateRejection('FINALIZE_EMPTY_LOG'), hasBackendId: false });
    const mod = loadDraftSync(h.env);
    const res = await mod.syncPendingDrafts();
    ok(h.calls.created.length === 1 && h.calls.cleared.length === 0 && res.finalizeRefused === 1,
      'create path: a refused freeze also leaves the key pending');
    ok(h.calls.boundIds[0] === 'newlog9',
      'create path: the new server id is still bound to the draft (the push did land)');
    const rec = await mod.readFinalizeError('newlog9');
    ok(rec && rec.code === 'FINALIZE_EMPTY_LOG',
      'create path: the refusal is recorded against the NEW server id');
  }

  // ── 7. A finalize that SUCCEEDS clears everything, as before ──────────────
  {
    const h = makeEnv();
    const mod = loadDraftSync(h.env);
    await mod.clearFinalizeError('log123');           // no-op on an empty store
    h.store.logbook_finalize_errors = JSON.stringify({
      log123: { code: 'FINALIZE_EMPTY_LOG', key: KEY, at: 1 },
    });
    const res = await mod.syncPendingDrafts();
    ok(res.synced === 1 && res.finalizeRefused === 0, 'success: the push is reported as synced');
    ok(h.calls.cleared.length === 1 && h.calls.cleared[0] === KEY,
      'success: the pending key is cleared exactly as before');
    ok(await mod.readFinalizeError('log123') === null,
      'success: a stale refusal record is cleared, so the banner goes away');
  }

  // ── 7b. A FREEZE THAT DID NOT HAPPEN NO LONGER REPORTS THAT IT DID ────────
  //
  // applyRemoteFreeze returned `{ ok: true }` for having sent nothing, and both
  // call sites read `ok` alone. So "the draft is not finalized, there is
  // nothing to lock" cleared the pending key and took the ON THIS DEVICE ONLY
  // banner down with exactly the confidence of "I locked it on the server".
  //
  // The state is REACHED, not hypothetical, and by two routes at once: the two
  // end-of-day editors deliberately do not markFinalized on the sign path
  // (backend/tests/test_end_of_day_sweep.py asserts that absence), and
  // LogbookLockBar calls logbooksAPI.finalize(logId) without ever setting it.
  {
    // (a) THE ORDINARY CASE MUST STAY SILENT. An unsigned autosave owes no
    // freeze at all — a state that fired here would fire on most of the queue.
    const h = makeEnv({ finalized: false, status: 'draft', signature: null });
    const mod = loadDraftSync(h.env);
    const res = await mod.syncPendingDrafts();
    ok(res.synced === 1 && res.finalizeRefused === 0,
      'no freeze owed: an unsigned draft still drains as a plain success');
    ok(h.calls.cleared.length === 1 && h.calls.finalized.length === 0,
      'no freeze owed: the key is cleared and /finalize was never called');
  }
  {
    // (b) SIGNED, UNFINALIZED, AND SOMEBODY ELSE CLOSES IT. daily_jobsite is
    // END_OF_DAY: the CP's Finalize or sweep_stale_end_of_day_logs applies the
    // lock. The push is complete and must not be held pending — holding it
    // would put a permanent banner on every daily narrative in the app.
    const h = makeEnv({ finalized: false, logType: 'daily_jobsite' });
    const mod = loadDraftSync(h.env);
    const res = await mod.syncPendingDrafts();
    ok(res.synced === 1 && res.finalizeRefused === 0,
      'freeze deferred: an end-of-day log still drains as a success — the '
      + 'sweep is a real second actor, not an excuse');
    ok(h.calls.cleared.length === 1 && h.calls.finalized.length === 0,
      'freeze deferred: cleared, and no /finalize was forced on a log the '
      + 'device does not consider frozen');
    ok(await mod.readFinalizeError('log123') === null,
      'freeze deferred: no banner — nothing is wrong with this log');
  }
  {
    // (c) SIGNED, UNFINALIZED, AND NOTHING WILL EVER CLOSE IT. This is the
    // whole defect. sweep_stale_end_of_day_logs excludes VISIT_LOG_TYPES, so
    // for a superintendent's visit log a skipped freeze is a freeze that never
    // happens: editable and unlocked indefinitely, while the screen says
    // signed, and previously with the banner cleared and the key dropped.
    const h = makeEnv({ finalized: false, logType: 'site_superintendent_log' });
    const mod = loadDraftSync(h.env);
    const res = await mod.syncPendingDrafts();
    ok(res.synced === 0 && res.finalizeRefused === 1,
      'freeze unclaimed: a visit log nothing will freeze is NOT reported as '
      + 'synced');
    ok(h.calls.updated.length === 1,
      'freeze unclaimed: the content still landed — the refusal is about the '
      + 'seal, never about the words the CP typed');
    ok(h.calls.cleared.length === 0,
      'freeze unclaimed: the key stays PENDING');
    const rec = await mod.readFinalizeError('log123');
    ok(rec && rec.code === 'FREEZE_NEVER_APPLIED',
      'freeze unclaimed: recorded against the logbook id, so LogbookLockBar '
      + 'surfaces it at the next interaction with this exact log');
    // `rec?.` and not `rec.`: a regression here leaves rec null, and a THROWN
    // test stops the file — every assertion after it silently stops being run,
    // which is the shape of a suite that reports less the more is broken.
    ok(rec?.key === h.key, 'freeze unclaimed: the record carries the draft key');
    // THE BANNER MUST NOT SAY THE DRAIN'S SENTENCE. `notLockedHint` tells the
    // CP the log is frozen on this device and the server keeps refusing it
    // until he fixes something; here the draft was never finalized locally and
    // the server refused nothing, so both halves are false and the remedy it
    // names (wait for the retry) does nothing at all.
    ok(rec?.source === 'unfrozen',
      'freeze unclaimed: recorded with its OWN source, so LogbookLockBar does '
      + 'not assert a retry that cannot help');
    ok(/notLockedHintUnfrozen/.test(barSrc)
      && /refusedSource === 'unfrozen'/.test(barSrc),
      'freeze unclaimed: LogbookLockBar has copy for that source');
    for (const loc of I.LOCALES) {
      const hint = I.translate('finalize', 'notLockedHintUnfrozen', loc);
      ok(typeof hint === 'string' && hint.trim().length > 0
        && hint !== 'notLockedHintUnfrozen',
        `freeze unclaimed/${loc}: the hint is real prose, not the catalogue key`);
    }
    for (const code of ['FREEZE_NEVER_APPLIED', 'LOG_NOT_FILED']) {
      // The two codes the DRAIN mints. Every other code_ here came off a
      // server response, and gateCopy falls back to the generic "could not be
      // finalized. Please try again" for one it does not know — which is the
      // wrong sentence about a log that filed perfectly well.
      ok(gateCopyFor('en')(code) !== GENERIC.en,
        `${code}: has its own copy rather than the generic fallback`);
    }
  }
  {
    // (d) AND THE SAME LOG, ONCE THE CP PRESSES FINALIZE. The banner is not
    // one that cannot come down: the server lock is mirrored onto the draft by
    // fetchData, `finalized` goes true, and the next drain closes it out.
    const h = makeEnv({ finalized: true, logType: 'site_superintendent_log' });
    const mod = loadDraftSync(h.env);
    const res = await mod.syncPendingDrafts();
    ok(res.synced === 1 && h.calls.finalized.length === 1 && h.calls.cleared.length === 1,
      'freeze unclaimed: has an exit — a finalized draft drains and clears');
  }

  // ── 7c. A 200 THAT NAMES NO RECORD IS NOT A FILED RECORD ──────────────────
  //
  // The other half of `if (!draft.finalized || !id)`, and a different defect
  // sharing one early return: a create that resolved with no id fell through
  // as "ok, nothing to freeze", clearPending dropped the only queued copy, the
  // banner came down, and the drain counted a success for a response that
  // never proved a document exists. create_logbook has that path — it returns
  // serialize_id of a re-read that can miss its own write, which FastAPI
  // renders as 200 `null`. site_superintendent_log.jsx throws
  // NO_RECORD_RETURNED for it on the editor path; the drain had nothing.
  for (const [label, createResult] of [
    ['a null body', null],
    ['a body with no id', { ok: true }],
    ['an empty object', {}],
  ]) {
    const h = makeEnv({ hasBackendId: false, createResult });
    const mod = loadDraftSync(h.env);
    const res = await mod.syncPendingDrafts();
    ok(res.synced === 0 && res.finalizeRefused === 1,
      `${label}: the drain REFUSES rather than reporting success`);
    ok(h.calls.cleared.length === 0,
      `${label}: the key stays pending, so the create is retried`);
    ok(h.calls.boundIds.length === 0,
      `${label}: no server id is bound to the draft — there was none to bind`);
    ok(h.calls.finalized.length === 0,
      `${label}: and /finalize is never called on a record that may not exist`);
    const rec = await mod.readFinalizeError(h.key);
    ok(rec?.code === 'LOG_NOT_FILED',
      `${label}: recorded against the DRAFT KEY — a create with no id leaves `
      + 'no other handle, and that is the fallback LogbookLockBar already uses');
  }

  // ── 8. The swallow is gone from the source itself ─────────────────────────
  ok(!/finalize\(id\);\s*\}\s*catch\s*\(_e\)\s*\{/.test(draftSyncSrc),
    'draftSync: the `catch (_e) {}` around finalize is gone');
  ok(/recordFinalizeError\(/.test(draftSyncSrc) && /'finalize-refused'/.test(draftSyncSrc),
    'draftSync: a refusal is recorded and named');
  const pushOneSrc = draftSyncSrc.slice(draftSyncSrc.indexOf('async function pushOne'));
  const guardAt = pushOneSrc.search(/if \(!frozen\.ok\) \{/);
  // NOT ADJACENCY — ORDER. This used to require `clearPending(key);` to be
  // immediately followed by the update-path return, so inserting a statement
  // between them failed the test without changing the ordering it exists to
  // check. The claim is that the refusal guard returns BEFORE the pending key
  // is cleared; the bounded gap keeps the update path distinguishable from the
  // create path's identical clearPending without pinning what sits in between.
  const clearAt = pushOneSrc.search(/if \(!\(await finished\([\w.]*\)\)\) return CHANGED;[\s\S]{0,200}?return \{ key, ok: true, mode: 'update'/);
  ok(guardAt > 0, 'draftSync: located the finalize-refusal guard');
  ok(clearAt > 0, 'draftSync: located clearPending on the update path');
  ok(clearAt > guardAt,
    'draftSync: the refusal returns BEFORE clearPending on the update path');

  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
  console.log('ALL PASSED');
})();
