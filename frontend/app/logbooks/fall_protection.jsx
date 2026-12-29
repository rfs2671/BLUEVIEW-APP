import React, {
  useCallback, useEffect, useMemo, useRef, useState,
} from 'react';
import {
  View, Text, StyleSheet, Pressable, TextInput, Image,
} from 'react-native';
import { useRouter, useLocalSearchParams } from 'expo-router';
import { Plus, Trash2, Camera } from 'lucide-react-native';
import * as ImagePicker from 'expo-image-picker';
import SignaturePad from '../../src/components/SignaturePad';
import { useToast } from '../../src/components/Toast';
import { useAuth } from '../../src/context/AuthContext';
import { resolveSignerName } from '../../src/utils/signerName';
import { logbooksAPI } from '../../src/utils/api';
import { useCpProfile } from '../../src/hooks/useCpProfile';
import { recordSignatureEvent } from '../../src/utils/signatureAudit';
import {
  draftKey, readDraft, writeDraft, setDraftBackendId,
  markPending, clearPending, markFinalized,
  persistActivityPhotos, uploadPendingActivityPhotos, hasPendingPhotoUploads,
} from '../../src/utils/logbookDrafts';
import { compareDraftToServer, submitRefused } from '../../src/utils/draftFreshness';
import compressUnderCap from '../../src/utils/compressPhoto';
import { freezeIfImmediate } from '../../src/utils/logbookTiming';
import { finalizeErrorCode, clearFinalizeError, recordFinalizeError } from '../../src/utils/draftSync';
import { isOfflineError, isRefusal } from '../../src/utils/offlineState';
import LogbookStepper from '../../src/components/logbookStepper/LogbookStepper';
import { buildStepperStyles } from '../../src/components/logbookStepper/styles';
import { Card, ChipBase, StepHeaderBase } from '../../src/components/logbookStepper/primitives';
import DateField from '../../src/components/logbookStepper/DateField';
import {
  EQUIPMENT_TYPES, RESULTS, EMPTY_ROW, buildRowsFromCheckins, isAdverse,
  applyResult, applyImpactLoaded, rowHasContent, rowsForFiling, unfilableRows,
  rowsMissingAdverseDetail, impactLoadedNotRemoved,
  incompleteSteps as computeIncomplete, draftBody,
} from '../../src/utils/fallProtectionModel';
// A DATE THAT IS NOT A DATE MAY NOT BE FILED — the shared declaration of which
// fields the server reads, and the sentence that names one. See the module.
import {
  DATE_STEP, invalidLogDates, preflightDateCopy, serverDateRefusalCopy,
} from '../../src/utils/logbookDateGate';
import { useT } from '../../src/i18n';
import { spacing, borderRadius, outdoor, touchTarget } from '../../src/styles/theme';
import { isAffirmedSignature, affirmationHintKey } from '../../src/utils/signatureAffirmed';
import { adoptAmendment } from '../../src/utils/amendmentAdopt';
import { useEsraConsent } from '../../src/hooks/useEsraConsent';
import { chooseEditableLog } from '../../src/utils/logbookEditable';
import { backOr } from '../../src/utils/goBack';

/**
 * THE FALL PROTECTION EQUIPMENT LOG — on the shared stepper.
 *
 * WHAT THIS LOG IS. OSHA 1926.502(d)(21) mandates the INSPECTION, not a
 * written record of each one; the documented inspection comes from ANSI Z359,
 * an industry consensus standard. The app says so on the review step and both
 * renderers print it on the document, from ONE string
 * (FALL_PROTECTION_NOTICE, backend/server.py) so it cannot say two things.
 *
 * TWO STEPS: the equipment, then review and sign. Chrome is LogbookStepper's.
 *
 * WHAT THE SUBMIT GATE REFUSES, and it is more than the register's:
 *   a row that names nobody          — the Group 1 rule, reused not rewritten
 *   a row graded with no verdict     — a started row left ungraded
 *   Fail / Removed with no defect,
 *     no action, or no photo         — "failed" with nothing named is the
 *                                      empty record the tick was, and the
 *                                      photo is the part an inspector can
 *                                      actually check
 * All three block at FINAL SUBMIT and never on Next — a half-typed row is
 * ordinary work mid-shift.
 *
 * IMPACT LOADING IS A WARNING, NOT A CORRECTION. 1926.502(d)(19) makes an
 * impact-loaded component mandatory to remove from service. When the record
 * says impact-loaded and the verdict is not Removed, the CP is told; the app
 * never rewrites what he recorded.
 */
const LOG_TYPE = 'fall_protection';
const TOTAL_STEPS = 2;

export default function FallProtectionLog() {
  const router = useRouter();
  const consent = useEsraConsent();
  const { projectId, date } = useLocalSearchParams();
  const { user } = useAuth();
  const toast = useToast();
  const t = useT('fallProtection');
  const tFinalize = useT('finalize');
  const { cpName, setCpName, cpSignature, setCpSignature, profileLoaded, autoSave } = useCpProfile();

  // THE SESSION OUTRANKS THE CACHED PROFILE UNTIL HE TYPES.
  //
  // `cpName` arrives from useCpProfile, whose FIRST source is an AsyncStorage
  // cache — on a shared device that is the PREVIOUS user's name. Showing it
  // under a licensed signature is the fabrication class the departure stamp
  // already cost us, so the authenticated session wins until the signer has
  // actually edited the field.
  //
  // A REF, NOT DERIVED STATE. `cpName` cannot distinguish "loaded from cache"
  // from "typed by this man" — it is one string with two origins. The ref
  // records the origin, which is the fact the precedence needs.
  const nameTouched = useRef(false);
  const signerName = nameTouched.current
    ? cpName
    : resolveSignerName({ user, profileName: cpName });
  const handleNameChange = useCallback((text) => {
    nameTouched.current = true;
    setCpName(text);
  }, [setCpName]);

  const s = useMemo(() => buildStyles(), []);

  const [loading, setLoading] = useState(true);
  const [signing, setSigning] = useState(false);
  const [step, setStep] = useState(1);
  const [locked, setLocked] = useState(false);
  // The last autosave did not land. Sticky: it clears only when a later
  // write succeeds, never on the next keystroke, because a warning that
  // decays is one he can miss by typing.
  const [autosaveFailed, setAutosaveFailed] = useState(false);
  // THE SERVER DISAGREES WITH THIS DRAFT — null when it does not, or when
  // no comparison was possible (offline). Set on the local-first branch
  // below, which until now returned without ever asking the server.
  const [draftConflict, setDraftConflict] = useState(null);
  const [existingLogId, setExistingLogId] = useState(null);
  const [rows, setRows] = useState([]);

  const _key = useMemo(
    () => draftKey({ projectId, logType: LOG_TYPE, date }),
    [projectId, date],
  );

  // The rows as of RIGHT NOW. State read inside a debounced callback is the
  // value captured when the timer was set, which is one keystroke stale.
  const rowsRef = useRef(rows);
  useEffect(() => { rowsRef.current = rows; }, [rows]);

  // Row ids must be unique across a session and stable for the life of a row —
  // they name the photo's folder in R2. A counter plus the mount time is
  // enough and needs no native module.
  const mintRef = useRef(0);
  const mintId = useCallback(() => {
    mintRef.current += 1;
    return `${Date.now().toString(36)}_${mintRef.current}`;
  }, []);

  /** The server names the condition, the client owns the wording. */
  const gateCopy = useCallback((code) => {
    if (!code) return tFinalize('genericError');
    const key = `code_${code}`;
    const copy = tFinalize(key);
    return copy && copy !== key ? copy : tFinalize('genericError');
  }, [tFinalize]);

  // ── Draft ─────────────────────────────────────────────────────────────
  useEffect(() => {
    if (loading || locked) return undefined;
    const h = setTimeout(() => {
      // BOTH FAILURE MODES, because both mean the same thing: the draft
      // was not written. writeDraft returns false for a refused write and
      // this call used to discard it; a throw would have been swallowed by
      // the same `.catch(() => {})`. Handling one and not the other leaves
      // exactly the half nobody exercises.
      //
      // NOT A TOAST. A CP saving every few seconds does not need a message
      // each time, and one that fires constantly is one he stops reading.
      // This drives the SUBMIT GATE instead — he is told once, at the
      // moment before he signs, which is the last moment it can still matter.
      writeDraft(_key, {
        data: draftBody(rowsRef.current),
        cp_signature: cpSignature,
        cp_name: signerName,
      })
        .then((_ok) => setAutosaveFailed(!_ok))
        .catch(() => setAutosaveFailed(true));
    }, 800);
    return () => clearTimeout(h);
  }, [loading, locked, _key, rows, cpSignature, cpName]);

  const flushDraft = useCallback(async () => {
    if (locked) return;
    try {
      const persisted = await persistActivityPhotos(rowsRef.current);
      const _ok = await writeDraft(_key, {
        data: draftBody(persisted), cp_signature: cpSignature, cp_name: signerName,
      });
      setAutosaveFailed(!_ok);
    } catch (_e) { setAutosaveFailed(true); }
  }, [locked, _key, cpSignature, cpName]);

  const fetchData = useCallback(async () => {
    setLoading(true);
    // Re-derived every load, so an amendment can unlock the screen.
    setLocked(false);
    // AND SO IS THE CONFLICT, for the same reason the lock above it is:
    // a verdict reached on the previous load is not evidence about this one.
    setDraftConflict(null);
    try {
      const draft = await readDraft(_key);
      if (draft?.data && Array.isArray(draft.data.activities)) {
        const _amended = draft.finalized && await adoptAmendment({
          key: _key, projectId, logType: LOG_TYPE, date,
        });
        if (_amended) {
          // Fall through to the server path, which prefers the unlocked doc.
        } else {
          // ── ALWAYS ASK THE SERVER, EVEN THOUGH A DRAFT IS IN HAND ──────────
          //
          // Until this line the branch below returned with the server NEVER
          // fetched. Device content and the filed record were pixel-identical
          // on screen, and Submit PUT the whole draft into update_logbook,
          // which applies `data` as a wholesale $set — so a server-side
          // correction was reverted by a CP who did nothing but open his log.
          //
          // OFFLINE IS UNCHANGED, and that is a requirement rather than a
          // side effect: compareDraftToServer never throws, and it reads a
          // failed fetch as "no comparison possible" rather than "the server
          // wins", so a CP with no signal opens exactly the screen he did
          // before. Only a CONFLICT is stored — a clean comparison and an
          // unreachable server are both null, and null blocks nothing.
          //
          // THE DRAFT IS STILL WHAT IS HYDRATED BELOW. Nothing here applies
          // the server document, discards the draft, or chooses between them;
          // choosing is the conflict UI and it is not built.
          const _cmp = await compareDraftToServer({
            draft, projectId, logType: LOG_TYPE, date,
          });
          setDraftConflict(_cmp.conflict ? _cmp : null);
          if (draft.finalized) { setLocked(true); markFinalized(_key); }
          setExistingLogId(draft.backend_id || null);
          // AN EMPTY ROSTER MUST STILL REBUILD — the trap four other forms
          // hit. `Array.isArray` is satisfied by an EMPTY array, so opening
          // this log before anyone checked in stored `activities: []` and
          // every reopen set the list to that and returned.
          const _stored = draft.data.activities;
          if (_stored.length > 0) {
            setRows(_stored);
          } else {
            const _fresh = await logbooksAPI
              .getCheckinsForDate(projectId, date, { marks: false }).catch(() => null);
            const _built = Array.isArray(_fresh)
              ? buildRowsFromCheckins(_fresh, mintId()) : [];
            setRows(_built.length > 0 ? _built : [EMPTY_ROW(mintId())]);
          }
          if (draft.cp_signature) setCpSignature(draft.cp_signature);
          if (draft.cp_name) setCpName(draft.cp_name);
          setLoading(false);
          return;
        }
      }

      const [checkins, existingLogs] = await Promise.all([
        logbooksAPI.getCheckinsForDate(projectId, date, { marks: false }).catch(() => []),
        logbooksAPI.getByProject(projectId, LOG_TYPE, date).catch(() => []),
      ]);

      const arr = Array.isArray(existingLogs) ? existingLogs : [];
      // THE SHARED RULE, not a copy of the server's dedupe filter. What stood
      // here -- `arr.find((l) => !l.is_locked)` -- is the IMMEDIATE-type
      // exclusion lifted without the condition that makes it correct, and it
      // selects a SUBMITTED-but-unlocked record as the editable one. See
      // src/utils/logbookEditable.js: two filed records were overwritten that
      // way, by opening them.
      const { log: existing, readOnly } = chooseEditableLog(arr);
      if (existing) {
        if (readOnly) { setLocked(true); markFinalized(_key); }
        setExistingLogId(existing.id || existing._id);
        const d = existing.data || {};
        if (Array.isArray(d.activities) && d.activities.length > 0) {
          setRows(d.activities);
          if (existing.cp_signature) setCpSignature(existing.cp_signature);
          if (existing.cp_name) setCpName(existing.cp_name);
          setLoading(false);
          return;
        }
      }

      const built = buildRowsFromCheckins(checkins, mintId());
      setRows(built.length > 0 ? built : [EMPTY_ROW(mintId())]);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  }, [_key, projectId, date, mintId, setCpName, setCpSignature]);

  useEffect(() => { fetchData(); }, [fetchData]);

  // ── Rows ──────────────────────────────────────────────────────────────
  const updateRow = (index, field, value) => {
    setRows((prev) => prev.map((r, i) => (i === index ? { ...r, [field]: value } : r)));
  };
  const setResult = (index, value) => {
    setRows((prev) => prev.map((r, i) => (i === index ? applyResult(r, value) : r)));
  };
  const setImpact = (index, value) => {
    setRows((prev) => prev.map((r, i) => (i === index ? applyImpactLoaded(r, value) : r)));
  };
  const addRow = () => setRows((prev) => [...prev, EMPTY_ROW(mintId())]);
  const removeRow = (index) => setRows((prev) => prev.filter((_, i) => i !== index));

  /**
   * Attach a photo to one row.
   *
   * The gallery path is deliberately offered beside the camera: a defect is
   * often photographed the moment it is found, minutes before the log is
   * opened, and telling a CP to retake it is how the photo requirement gets
   * worked around instead of met.
   */
  const addPhoto = async (index, fromCamera) => {
    try {
      const perm = fromCamera
        ? await ImagePicker.requestCameraPermissionsAsync()
        : await ImagePicker.requestMediaLibraryPermissionsAsync();
      if (perm.status !== 'granted') {
        toast.warning(t('photoPermTitle'), t('photoPermBody'));
        return;
      }
      // The library takes SEVERAL at once (operator, 2026-11-11); the camera is
      // one shot.
      const result = fromCamera
        ? await ImagePicker.launchCameraAsync({ quality: 0.6, base64: false })
        : await ImagePicker.launchImageLibraryAsync({
          mediaTypes: ImagePicker.MediaTypeOptions.Images, quality: 0.6, base64: false,
          allowsMultipleSelection: true,
        });
      if (result.canceled || !result.assets?.length) return;
      // Under the cap BEFORE it is stored, so the draft never holds a raw
      // sensor JPEG and the upload never has one to refuse. One after another:
      // a dozen full-size images compressed at once is how a phone runs out of
      // memory.
      const added = [];
      for (const asset of result.assets.filter((a) => a && a.uri)) {
        // eslint-disable-next-line no-await-in-loop
        const uri = await compressUnderCap(asset.uri).catch(() => asset.uri);
        added.push({ id: `ph_${mintId()}`, uri, upload_pending: true });
      }
      setRows((prev) => prev.map((r, i) => (i === index
        ? { ...r, photos: [...(r.photos || []), ...added] }
        : r)));
    } catch (e) {
      toast.error(t('photoFailedTitle'), t('photoFailedBody'));
    }
  };

  const removePhoto = (index, photoId) => {
    setRows((prev) => prev.map((r, i) => (i === index
      ? { ...r, photos: (r.photos || []).filter((p) => p.id !== photoId) }
      : r)));
  };

  // ── Save ──────────────────────────────────────────────────────────────
  const persistAndPush = async (submitStatus) => {
    // NO SILENT OVERWRITE — WHICH IS NOT THE SAME AS NO OVERWRITE.
    //
    // This function PUTs `data` as a wholesale $set, so pushing over a
    // changed server document really does revert it. THE CP'S DRAFT WINS
    // anyway: it is the most recent authorship and he is the one who made
    // it. What `submitRefused` withholds is the SILENT case — it stays true
    // until he has been shown the server change and taken the override in
    // the banner, and then it opens.
    //
    // AND IT NEVER OPENS FOR A FILED OR FINALIZED SERVER DOCUMENT. That is
    // a signed compliance record, not a competing draft; the ruling does not
    // reach it, the server refuses the write (423 / 409), and Amend is the
    // route that corrects one. draftFreshness.OVERRIDABLE_REASONS is the
    // single place that line is drawn.
    //
    // THE WHOLE CALL IS REFUSED, not just the push. A local write here
    // would bind a backend_id and a status against a document this device
    // has been told it is behind, which is a half-state nothing later
    // reads correctly. HIS WORK IS NOT AT RISK: the debounced autosave is a
    // separate effect and keeps writing the draft to this device.
    //
    // THE SAME PREDICATE THE SUBMIT BUTTON ASKS, so a live button and a
    // refusing save path cannot disagree. This is the guard for every other
    // caller, now and later.
    if (submitRefused(draftConflict)) return;
    const current = rowsRef.current?.length ? rowsRef.current : rows;
    // Photos into documentDirectory first, so a row survives an app kill with
    // its evidence attached.
    const persisted = await persistActivityPhotos(current);
    // A ROW THAT NAMES NOBODY, OR CARRIES NO VERDICT, IS NOT FILED. The same
    // split the register uses: a DRAFT keeps everything, because a half-typed
    // row is work in progress; it is only at the moment of FILING that an
    // ungraded row becomes a blank inspection line on a document whose whole
    // subject is inspections.
    const filed = submitStatus === 'submitted' ? rowsForFiling(persisted) : persisted;
    // What he signed is what he sees.
    if (submitStatus === 'submitted' && filed.length !== persisted.length) setRows(filed);

    // THE LOCAL SAVE IS THE OFFLINE RECORD, so its result is not discardable.
    // writeDraft answers with a BOOLEAN and this call used to drop it on the
    // floor; the try below covers a throw, because a caller that handles one
    // failure mode and not the other has fixed half of this.
    //
    // When it fails, what the CP has just signed exists only in React state
    // — and the deferred branches below would still queue the
    // key and report the log as filed, so the drain later reads a stale
    // autosave (unsigned content, filed under this key) or finds nothing and
    // clears the key as `no-draft`. Carried down to the branches that promise
    // a later sync, because that promise is the thing it invalidates.
    let localSaved = false;
    try {
      localSaved = await writeDraft(_key, {
        data: draftBody(filed), cp_signature: cpSignature, cp_name: signerName,
        status: submitStatus,
      });
    } catch (_e) {
      // A THROW IS A FALSE. writeDraft catches its own storage errors today,
      // so this is unreachable from that function as written — and that is
      // exactly why it is here. The next person to make it throw will not
      // come back and audit fourteen call sites, and the branch they would
      // have needed is the one nobody would have tested.
      localSaved = false;
    }
    setAutosaveFailed(!localSaved);

    const uploaded = await uploadPendingActivityPhotos(projectId, filed, existingLogId);
    if (uploaded.uploaded > 0) setRows(uploaded.activities);
    const data = draftBody(uploaded.activities);
    await writeDraft(_key, { data });

    let created = null;
    let savedId = existingLogId;
    try {
      if (existingLogId) {
        await logbooksAPI.update(existingLogId, {
          data, cp_signature: cpSignature, cp_name: signerName, status: submitStatus,
        });
      } else {
        created = await logbooksAPI.create({
          project_id: projectId, log_type: LOG_TYPE, date, data,
          cp_signature: cpSignature, cp_name: signerName, status: submitStatus,
        });
        savedId = created.id || created._id;
        setExistingLogId(savedId);
      }
      if (savedId) await setDraftBackendId(_key, savedId);
      await clearPending(_key);
      // BOTH HANDLES. A banner raised while offline was recorded against
      // the DRAFT KEY, because there was no server id yet — clearing only
      // by savedId left it up permanently.
      await clearFinalizeError(_key);
      if (savedId) await clearFinalizeError(savedId);
    } catch (pushErr) {
      // REFUSAL IS NOT OFFLINE. This is an IMMEDIATE type, so a submitted push
      // IS the finalize — a 4xx is the server judging the log, not failing to
      // reach it.
      const offline = isOfflineError(pushErr);
      const status = pushErr?.response?.status;
      const refused = isRefusal(pushErr); // an ended session (401) is no judgement: it waits
      if (refused && submitStatus === 'submitted') {
        const code = finalizeErrorCode(pushErr);
        console.warn('Fall protection log REFUSED by the server:', status, code);
        await recordFinalizeError(existingLogId || _key, code, _key, 'editor');
        // THE DATE REFUSAL NAMES THE FIELD AND QUOTES THE VALUE. Everything
        // else keeps the four-line gateCopy; this one code carries facts the
        // sentence needs (`field`, `value`) and would otherwise read as a
        // generic "could not finalize" on a register with a dozen rows.
        toast.error(
          tFinalize('errorTitle'),
          serverDateRefusalCopy(pushErr?.response?.data?.detail, tFinalize)
            || gateCopy(code),
        );
        return undefined;
      }
      if (!offline && !refused) {
        console.warn('Fall protection push FAILED server-side:', status || pushErr?.message);
        // Queue only a key whose draft actually holds this content — see the
        // localSaved note at the save above. A key queued over a stale draft
        // is worse than no retry: the drain would file the stale content.
        if (localSaved) await markPending(_key);
        // A BANNER, NOT ONLY A TOAST. He may have walked away by the time
        // this resolves. Recorded against the same handle the drain's
        // refusals use, so LogbookLockBar renders it on his next visit to
        // this exact log.
        // ONE OF THE TWO ALWAYS FIRES. A 5xx is the push not landing, which is
        // the same condition as offline: the work is on this device and not on
        // the server. The error toast says so and then leaves. Recording it
        // means the two reasons are exhaustive on a failed push — either the
        // device does not hold it, or the server does not.
        if (!localSaved) {
          await recordFinalizeError(
            existingLogId || _key, 'LOCAL_SAVE_FAILED', _key, 'local');
        } else {
          await recordFinalizeError(
            existingLogId || _key, 'NOT_ON_SERVER', _key, 'unsynced');
        }
        toast.error(
          tFinalize('errorTitle'),
          localSaved ? gateCopy(null) : tFinalize('localSaveFailed'),
        );
        return undefined;
      }
      // NOTHING TO DEFER TO. Offline is the one failing path that still reports
      // SUCCESS — the log is announced as filed and, for an immediate type,
      // frozen — and it does so on the strength of a local draft the drain will
      // send later. With no such draft there is no record anywhere, so the key
      // is not queued and nothing is announced.
      if (!localSaved) {
        console.warn('Fall protection push deferred but the LOCAL SAVE FAILED; not queued.');
        await recordFinalizeError(
          existingLogId || _key, 'LOCAL_SAVE_FAILED', _key, 'local');
        toast.error(tFinalize('localSaveFailedTitle'), tFinalize('localSaveFailed'));
        return undefined;
      }
      await markPending(_key);
      console.warn('Fall protection push deferred (will sync on reconnect):', pushErr?.message);
      // ON THIS DEVICE ONLY — the other half of the same banner. The local
      // write landed, so this log IS safe here and IS queued; what is not true
      // is that anyone else can see it. He is about to attest to a legal
      // record, and a toast saying "will sync" is gone before he has
      // finished reading it, so this goes up durably and comes down when the
      // drain succeeds (clearUnsyncedBanner in draftSync).
      await recordFinalizeError(
        existingLogId || _key, 'NOT_ON_SERVER', _key, 'unsynced');
    }

    // A photo that has not reached R2 keeps the draft pending even when the
    // content push succeeded — the drain is the only thing that will retry it.
    if (hasPendingPhotoUploads(uploaded.activities)) await markPending(_key);

    await autoSave(cpName, cpSignature).catch(() => {});

    if (submitStatus === 'submitted' && cpSignature) {
      const docId = existingLogId || created?.id || created?._id;
      if (docId) {
        recordSignatureEvent({
          documentType: 'logbook', documentId: docId, eventType: 'cp_sign',
          signerName, signerRole: user?.role || 'cp',
          signatureData: cpSignature,
          contentSnapshot: {
            log_type: LOG_TYPE, date, project_id: projectId, data, status: submitStatus,
          },
          user,
        }).catch((e) => console.warn('Signature audit failed (non-blocking):', e?.message));
      }
    }
    return savedId || null;
  };

  const handleSubmitAndSign = async () => {
    if (signing) return;
    if (!cpSignature) {
      setStep(TOTAL_STEPS);
      toast.warning(t('signatureRequiredTitle'), t('signatureRequiredBody'));
      return;
    }
    const now = rowsRef.current || rows;

    // A FAILED INSPECTION WITH NOTHING NAMED IS THE EMPTY RECORD THE TICK WAS.
    // Checked before the drop rules below, because these rows WILL be filed —
    // they are complete enough to file and incomplete in the way that matters.
    const missing = rowsMissingAdverseDetail(now);
    if (missing.length > 0) {
      setStep(1);
      toast.warning(
        t('adverseIncompleteTitle'),
        t('adverseIncompleteBody').replace(
          '{rows}',
          missing.map((m) => `${m.row}${m.worker_name ? ` (${m.worker_name})` : ''}: `
            + m.missing.map((k) => t(`missing_${k}`)).join(', ')).join('; '),
        ),
      );
      return;
    }

    // Rows he touched that will be DROPPED, named before they go.
    const unfilable = unfilableRows(now);
    if (unfilable.length > 0) {
      setStep(1);
      toast.warning(
        t('notFiledTitle'),
        t('notFiledBody').replace(
          '{rows}',
          unfilable.map((u) => `${u.row}${u.worker_name ? ` (${u.worker_name})` : ''} — `
            + t(u.reason === 'unnamed' ? 'reasonUnnamed' : 'reasonNoResult')).join('; '),
        ),
      );
      return;
    }

    if (rowsForFiling(now).length === 0) {
      setStep(1);
      toast.warning(t('nothingToFileTitle'), t('nothingToFileBody'));
      return;
    }

    // ── A DATE THAT IS NOT A DATE MAY NOT BE FILED ─────────────────────
    //
    // The server refuses this submit (SUBMIT_INVALID_DATE) and the field has
    // been saying so under itself since he typed it. This is the same
    // judgement made HERE, for two reasons: he is not made to sign and then
    // be told, and OFFLINE there is no refusal to catch at all — the push
    // would be queued, announced as filed, and refused forever with only a
    // banner to show for it.
    //
    // ON THE ROWS THAT WILL BE FILED, not on every row: rowsForFiling has
    // just dropped the seeds, and the sheet would drop them too, so a date
    // left in one is not a date on a filed document.
    const badDates = invalidLogDates(LOG_TYPE, draftBody(rowsForFiling(now)));
    if (badDates.length > 0) {
      setStep(DATE_STEP);
      toast.warning(
        tFinalize('invalidDateTitle'),
        preflightDateCopy(badDates[0], tFinalize, t),
      );
      return;
    }

    // ── THE AGREEMENT TO SIGN ELECTRONICALLY ───────────────────────────
    // BB 2024-007 sec V.5. One consent per person, keyed on his account and
    // not on this log — if he agreed on any other screen, this never asks.
    // Offline with a remembered yes, it never asks either; see
    // consentCache.js for why an older version still counts there.
    if (!(await consent.ensure())) return;

    setSigning(true);
    try {
      const savedId = await persistAndPush('submitted');
      if (savedId === undefined) return;
      await freezeIfImmediate(_key, LOG_TYPE);
      setLocked(true);
      toast.success(
        t('submittedTitle'),
        savedId ? t('submittedBody') : t('submittedOfflineBody'),
      );
      backOr(router, '/logbooks');
    } catch (e) {
      console.error(e);
      toast.error(t('saveFailedTitle'), t('saveFailedTitle'));
    } finally {
      setSigning(false);
    }
  };

  // Moving on is never BLOCKED.
  const onStepChange = async (next) => {
    await flushDraft();
    setStep(Math.max(1, Math.min(TOTAL_STEPS, next)));
  };

  const Chip = useCallback((p) => <ChipBase s={s} {...p} />, [s]);
  const StepHeader = useCallback((p) => (
    <StepHeaderBase
      s={s}
      count={t('stepOf').replace('{n}', String(step)).replace('{m}', String(TOTAL_STEPS))}
      {...p}
    />
  ), [s, step, t]);

  const STEPS = [
    { render: () => renderStep1() },
    { render: () => renderStep2() },
  ];

  // MARKED, NOT BLOCKED — the steppers' own rule. A row whose manufacture
  // date is not a date will be refused at filing, so the step that holds it
  // carries the same mark an unfinished step does, and he meets the problem
  // before he taps Submit rather than after he signs.
  const dateStepBad = invalidLogDates(LOG_TYPE, draftBody(rowsForFiling(rows))).length > 0;
  const incomplete = [...new Set([
    ...computeIncomplete({ rows, cpSignature }),
    ...(dateStepBad ? [DATE_STEP] : []),
  ])].filter((n) => n !== step);
  const filedCount = rowsForFiling(rows).length;
  const impactWarnings = impactLoadedNotRemoved(rows);


  // ── STEP 1 — the equipment ────────────────────────────────────────────
  const renderStep1 = () => (
    <View>
      <StepHeader title={t('step1Title')} />
      <Text style={s.noteText}>{t('registerHint')}</Text>

      {rows.map((row, index) => {
        const adverse = isAdverse(row.result);
        return (
          <Card s={s} key={row.activity_id || `row-${index}`}>
            <View style={s.rowHead}>
              <Text style={s.reviewLabel}>
                {t('rowOf').replace('{n}', String(index + 1)).replace('{m}', String(rows.length))}
              </Text>
              <Pressable
                style={s.rowRemove}
                accessibilityRole="button"
                accessibilityLabel={t('removeRow')}
                onPress={() => removeRow(index)}
              >
                <Trash2 size={20} strokeWidth={2} color={outdoor.danger} />
              </Pressable>
            </View>

            {/* PICKED, NOT TYPED — the name and company come off the gate
                check-in. A hand-added row is editable and says so. */}
            <View style={s.fieldBlock}>
              <Text style={s.reviewLabel}>{t('colWorker')}</Text>
              <TextInput
                style={s.input}
                value={row.worker_name}
                onChangeText={(v) => updateRow(index, 'worker_name', v)}
                placeholder={t('phWorker')}
                placeholderTextColor={outdoor.textDim}
              />
            </View>
            {row.worker_id == null && rowHasContent(row) && (
              <Text style={s.noteText}>{t('unlinkedNote')}</Text>
            )}

            <View style={s.fieldBlock}>
              <Text style={s.reviewLabel}>{t('colCompany')}</Text>
              <TextInput
                style={s.input}
                value={row.company}
                onChangeText={(v) => updateRow(index, 'company', v)}
                placeholder={t('phCompany')}
                placeholderTextColor={outdoor.textDim}
              />
            </View>

            <View style={s.fieldBlock}>
              <Text style={s.reviewLabel}>{t('colEquipment')}</Text>
              <View style={s.chipWrap}>
                {EQUIPMENT_TYPES.map((et) => (
                  <Chip
                    key={et}
                    label={et}
                    selected={row.equipment_type === et}
                    onPress={() => updateRow(index, 'equipment_type',
                      row.equipment_type === et ? '' : et)}
                  />
                ))}
              </View>
            </View>

            <View style={s.fieldBlock}>
              <Text style={s.reviewLabel}>{t('colEquipmentId')}</Text>
              <TextInput
                style={s.input}
                value={row.equipment_id}
                onChangeText={(v) => updateRow(index, 'equipment_id', v)}
                placeholder={t('phEquipmentId')}
                placeholderTextColor={outdoor.textDim}
              />
            </View>

            <DateField
              s={s}
              label={t('colMfgDate')}
              value={row.manufacture_date}
              onChange={(v) => updateRow(index, 'manufacture_date', v)}
            />

            {/* THREE STATES. Re-tapping the selected chip returns the row to
                unrecorded — the state it opens in must be reachable, or a CP
                who taps twice files a verdict he believes he cleared (#153). */}
            <View style={s.fieldBlock}>
              <Text style={s.reviewLabel}>{t('colResult')}</Text>
              <View style={s.chipWrap}>
                {RESULTS.map((r) => (
                  <Chip
                    key={r}
                    label={r}
                    selected={row.result === r}
                    onPress={() => setResult(index, r)}
                  />
                ))}
              </View>
            </View>

            <View style={s.fieldBlock}>
              <Text style={s.reviewLabel}>{t('colImpact')}</Text>
              <View style={s.chipWrap}>
                <Chip label={t('yes')} selected={row.impact_loaded === true}
                  onPress={() => setImpact(index, true)} />
                <Chip label={t('no')} selected={row.impact_loaded === false}
                  onPress={() => setImpact(index, false)} />
              </View>
              {/* 1926.502(d)(19) — mandatory removal. Said, never done FOR him:
                  the app does not rewrite a verdict a person recorded. */}
              {row.impact_loaded === true && row.result !== 'Removed from service' && (
                <View style={s.cardWarn}>
                  <Text style={s.warnText}>{t('impactWarning')}</Text>
                </View>
              )}
            </View>

            {/* Only on Fail / Removed. A defect box on a passing row invites a
                note about equipment that is fine. */}
            {adverse && (
              <>
                <View style={s.fieldBlock}>
                  <Text style={s.reviewLabel}>{t('colDefect')}</Text>
                  <TextInput
                    style={[s.input, s.inputMultiline]}
                    value={row.defect_found}
                    onChangeText={(v) => updateRow(index, 'defect_found', v)}
                    placeholder={t('phDefect')}
                    placeholderTextColor={outdoor.textDim}
                    multiline
                  />
                </View>
                <View style={s.fieldBlock}>
                  <Text style={s.reviewLabel}>{t('colAction')}</Text>
                  <TextInput
                    style={[s.input, s.inputMultiline]}
                    value={row.action_taken}
                    onChangeText={(v) => updateRow(index, 'action_taken', v)}
                    placeholder={t('phAction')}
                    placeholderTextColor={outdoor.textDim}
                    multiline
                  />
                </View>
              </>
            )}

            <View style={s.fieldBlock}>
              <Text style={s.reviewLabel}>{t('colAnchor')}</Text>
              <TextInput
                style={s.input}
                value={row.anchor_point}
                onChangeText={(v) => updateRow(index, 'anchor_point', v)}
                placeholder={t('phAnchor')}
                placeholderTextColor={outdoor.textDim}
              />
            </View>

            <View style={s.fieldBlock}>
              <Text style={s.reviewLabel}>
                {adverse ? t('colPhotoRequired') : t('colPhoto')}
              </Text>
              <View style={s.photoStrip}>
                {(row.photos || []).map((p) => (
                  <Pressable
                    key={p.id}
                    onPress={() => removePhoto(index, p.id)}
                    accessibilityRole="button"
                    accessibilityLabel={t('removePhoto')}
                  >
                    <Image source={{ uri: p.uri }} style={s.photoThumb} />
                  </Pressable>
                ))}
                <Pressable
                  style={s.photoAdd}
                  accessibilityRole="button"
                  accessibilityLabel={t('takePhoto')}
                  onPress={() => addPhoto(index, true)}
                >
                  <Camera size={22} strokeWidth={1.75} color={outdoor.textDim} />
                </Pressable>
                <Pressable
                  style={s.photoAdd}
                  accessibilityRole="button"
                  accessibilityLabel={t('choosePhoto')}
                  onPress={() => addPhoto(index, false)}
                >
                  <Plus size={22} strokeWidth={1.75} color={outdoor.textDim} />
                </Pressable>
              </View>
            </View>
          </Card>
        );
      })}

      <Pressable style={s.secondaryBtn} accessibilityRole="button" onPress={addRow}>
        <Plus size={22} strokeWidth={2.5} color={outdoor.text} />
        <Text style={s.secondaryBtnText}>{t('addRow')}</Text>
      </Pressable>
    </View>
  );

  // ── STEP 2 — review and sign ──────────────────────────────────────────
  const renderStep2 = () => (
    <View>
      <StepHeader title={t('step2Title')} />

      <Card s={s}>
        <Text style={s.reviewLabel}>{t('reviewRows')}</Text>
        <Text style={s.reviewValue}>
          {filedCount > 0
            ? t(`rowsCount_${filedCount === 1 ? 'one' : 'other'}`).replace('{n}', String(filedCount))
            : t('reviewNothingYet')}
        </Text>
      </Card>

      {impactWarnings.length > 0 && (
        <View style={s.cardWarn}>
          <Text style={s.warnTitle}>{t('impactWarningTitle')}</Text>
          <Text style={s.warnText}>
            {t('impactWarningBody').replace(
              '{rows}',
              impactWarnings.map((w) => `${w.row}${w.worker_name ? ` (${w.worker_name})` : ''}`).join(', '),
            )}
          </Text>
        </View>
      )}

      {/* WHAT THIS LOG IS, on the screen the CP signs from. He is attesting to
          an inspection record, and he should know what kind of record it is
          before he signs it — the same sentence both renderers print. */}
      <View style={s.noticeBox}>
        <Text style={s.noticeText}>{t('standardNotice')}</Text>
      </View>

      {/* THE SAME DEFECT, AND IT LOOKED HEALTHIER FOR IT. `signerName` is a
          real prop here, so the name DISPLAYED — but `onSignerNameChange` is
          not one (it is `onNameChange`), so typing was a no-op, and `value` /
          `onChange` are not props either, so the signature could never be
          captured. The screen reads as working right up to the moment somebody
          tries to finish, which is why it was never reported.

          BLAST RADIUS, MEASURED: db.logbooks holds ZERO documents of log_type
          "fall_protection". Like the superintendent log, never filed by
          anyone, since launch.

          Found by enumerating all 18 SignaturePad mounts after the
          superintendent log was reported. Sixteen are correct; these were the
          two. See signaturePadProps.test.cjs. */}
      <SignaturePad
        pinned
        signerName={signerName}
        onNameChange={handleNameChange}
        existingSignature={cpSignature}
        onSignatureCapture={setCpSignature}
      />
    </View>
  );

  return (
    <LogbookStepper
      s={s}
      loading={loading}
      title={t('screenTitle')}
      subtitle={t('screenSub')}
      step={step}
      steps={STEPS}
      onStepChange={onStepChange}
      onExit={() => router.push('/logbooks')}
      locked={locked}
      incompleteSteps={incomplete}
      a11yProgressLabel={t('stepOf')
        .replace('{n}', String(step)).replace('{m}', String(TOTAL_STEPS))}
      nextLabel={t('next')}
      submitLabel={t('submitAndSign')}
      submitting={signing}
      /* IMMEDIATE — the server locks on `submitted` alone, so an unsigned
         submit must be unreachable rather than merely warned about. The
         handler keeps its guard as a backstop. */
      submitDisabled={!isAffirmedSignature(cpSignature) || rows.every((r) => !rowHasContent(r))}
      submitHint={affirmationHintKey(cpSignature, profileLoaded)
        ? tFinalize(affirmationHintKey(cpSignature, profileLoaded)) : ''}
      onSubmit={handleSubmitAndSign}
      logType={LOG_TYPE}
      logId={existingLogId}
      draftKey={_key}
      onFinalized={() => setLocked(true)}
      onAmended={fetchData}
      submitWarning={autosaveFailed ? tFinalize('autosaveFailedWarning') : ''}
      draftConflict={draftConflict}
      // HE TOOK THE OVERRIDE. Stored ON the verdict rather than beside it, so
      // the load that clears the verdict clears the acknowledgement with it and
      // a NEW server change is never covered by an answer he gave to an old one.
      onConflictAcknowledge={() => setDraftConflict(
        (c) => (c ? { ...c, acknowledged: true } : c),
      )}
      autosaveNote={t('savedAutomatically')}
    />
  );
}

function buildStyles() {
  return StyleSheet.create({
    ...buildStepperStyles(),
    rowHead: {
      flexDirection: 'row', alignItems: 'center',
      justifyContent: 'space-between', marginBottom: spacing.sm,
    },
    rowRemove: {
      minWidth: touchTarget.min, minHeight: touchTarget.min,
      alignItems: 'center', justifyContent: 'center',
    },
    inputMultiline: { minHeight: 88, textAlignVertical: 'top' },
    photoStrip: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
    photoThumb: {
      width: 72, height: 72, borderRadius: borderRadius.md,
      borderWidth: 1, borderColor: outdoor.border,
    },
    photoAdd: {
      width: 72, height: 72, borderRadius: borderRadius.md,
      borderWidth: 1, borderColor: outdoor.border,
      alignItems: 'center', justifyContent: 'center',
    },
    noticeBox: {
      borderTopWidth: 1, borderTopColor: outdoor.border,
      marginTop: spacing.lg, paddingTop: spacing.md,
    },
    noticeText: { fontSize: 12, lineHeight: 18, color: outdoor.textDim },
  });
}
