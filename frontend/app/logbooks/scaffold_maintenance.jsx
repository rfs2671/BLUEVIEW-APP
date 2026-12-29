import React, {
  useCallback, useEffect, useMemo, useRef, useState,
} from 'react';
import {
  View, Text, StyleSheet, Pressable, TextInput,
} from 'react-native';
import { useRouter, useLocalSearchParams } from 'expo-router';
import SignaturePad from '../../src/components/SignaturePad';
import { useToast } from '../../src/components/Toast';
import { useAuth } from '../../src/context/AuthContext';
import { logbooksAPI } from '../../src/utils/api';
import { useCpProfile } from '../../src/hooks/useCpProfile';
import { recordSignatureEvent } from '../../src/utils/signatureAudit';
import {
  draftKey, readDraft, writeDraft, setDraftBackendId,
  markPending, clearPending, markFinalized,
} from '../../src/utils/logbookDrafts';
import { compareDraftToServer, submitRefused } from '../../src/utils/draftFreshness';
import { freezeIfImmediate } from '../../src/utils/logbookTiming';
// finalizeErrorCode is the ONE place a FINALIZE_* code is pulled out of an
// axios error (and the one place that guarantees the server's English `detail`
// never reaches a screen); clearFinalizeError removes the drain's persistent
// "NOT LOCKED ON THE SERVER" banner once this screen files for real;
// recordFinalizeError RAISES that same banner, so a refusal taken here in the
// foreground leaves the identical durable trace a background one does.
import { finalizeErrorCode, clearFinalizeError, recordFinalizeError } from '../../src/utils/draftSync';
import { isOfflineError, isRefusal } from '../../src/utils/offlineState';
import LogbookStepper from '../../src/components/logbookStepper/LogbookStepper';
import { buildStepperStyles } from '../../src/components/logbookStepper/styles';
import { Card, ChipBase, StepHeaderBase } from '../../src/components/logbookStepper/primitives';
import DateField from '../../src/components/logbookStepper/DateField';
import {
  GENERAL_INFO_FIELDS, SHED_TYPES, MAINTENANCE_QUESTIONS, ANSWER_OPTIONS,
  EMPTY_GENERAL_INFO, prefillFromScaffoldInfo, scaffoldInfoForSave,
  answeredCount, incompleteSteps as computeIncomplete, draftBody,
} from '../../src/utils/scaffoldMaintenanceModel';
// A DATE THAT IS NOT A DATE MAY NOT BE FILED -- the shared declaration of
// which fields the server reads, and the sentence that names one.
import {
  DATE_STEP, invalidLogDates, preflightDateCopy, serverDateRefusalCopy,
} from '../../src/utils/logbookDateGate';
import { useT } from '../../src/i18n';
import { spacing, borderRadius, typography, outdoor, touchTarget } from '../../src/styles/theme';
import { isAffirmedSignature, affirmationHintKey } from '../../src/utils/signatureAffirmed';
import { adoptAmendment } from '../../src/utils/amendmentAdopt';
import { useEsraConsent } from '../../src/hooks/useEsraConsent';
import { chooseEditableLog } from '../../src/utils/logbookEditable';
import { backOr } from '../../src/utils/goBack';

/**
 * SCAFFOLD MAINTENANCE LOG — the NYC DOB sidewalk-shed daily inspection, on the
 * shared stepper.
 *
 * THREE STEPS, as approved: the scaffold (8 fields + shed type, prefilled from
 * project memory), the 19 checks, then review and sign. The chrome is
 * LogbookStepper's — nothing about the header, pips, lock bar or footer is
 * decided here.
 *
 * WHAT CARRIED FORWARD from the reference (daily_jobsite.jsx), unchanged:
 *   draft lifecycle          readDraft / writeDraft / setDraftBackendId /
 *                            markPending / clearPending / markFinalized
 *   signature client guard   no signature, no file — and it says why
 *   gateCopy                 the server names the condition, the client owns
 *                            the wording; the server's English never renders
 *   recordFinalizeError      a foreground refusal leaves the same durable
 *                            banner a background one does
 *
 * NOT CARRIED, because this form has no camera: persistPhoto and
 * compressUnderCap. There is no photo on the shed inspection. See the PR note.
 *
 * THE PAYLOAD IS UNCHANGED — `{ general_info, answers }`, the same nine info
 * keys and nineteen answer keys backend/server.py:13321 renders.
 *
 * drawings_on_site IS A QUESTION AND NOTHING ELSE. It is not a general_info
 * key, nothing seeds it, and it appears in this screen only as one of the 19.
 * See scaffoldMaintenanceModel for the whole account.
 */
const LOG_TYPE = 'scaffold_maintenance';
const TOTAL_STEPS = 3;

export default function ScaffoldMaintenanceLog() {
  const router = useRouter();
  const consent = useEsraConsent();
  const { projectId, date } = useLocalSearchParams();
  const { user } = useAuth();
  const toast = useToast();
  const t = useT('scaffoldMaintenance');
  const tFinalize = useT('finalize');
  const { cpName, setCpName, cpSignature, setCpSignature, profileLoaded, autoSave } = useCpProfile();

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
  const [generalInfo, setGeneralInfo] = useState(EMPTY_GENERAL_INFO);
  const [answers, setAnswers] = useState({});

  const _key = useMemo(
    () => draftKey({ projectId, logType: LOG_TYPE, date }),
    [projectId, date],
  );

  const bodyRef = useRef({ generalInfo, answers });
  useEffect(() => { bodyRef.current = { generalInfo, answers }; }, [generalInfo, answers]);

  /**
   * The server names the condition, the client owns the wording — the same
   * rule LogbookLockBar's gateCopy follows, over the same `finalize`
   * namespace. `translate` returns the KEY on a miss, which is how an unmapped
   * code is detected; the server's English `detail` is never rendered.
   */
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
      const b = bodyRef.current;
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
        data: draftBody(b.generalInfo, b.answers),
        cp_signature: cpSignature,
        cp_name: cpName,
      })
        .then((_ok) => setAutosaveFailed(!_ok))
        .catch(() => setAutosaveFailed(true));
    }, 800);
    return () => clearTimeout(h);
  }, [loading, locked, _key, generalInfo, answers, cpSignature, cpName]);

  const flushDraft = useCallback(async () => {
    if (locked) return;
    try {
      const b = bodyRef.current;
      const _ok = await writeDraft(_key, {
        data: draftBody(b.generalInfo, b.answers),
        cp_signature: cpSignature,
        cp_name: cpName,
      });
      setAutosaveFailed(!_ok);
    } catch (_e) { setAutosaveFailed(true); }
  }, [locked, _key, cpSignature, cpName]);

  const fetchData = useCallback(async () => {
    setLoading(true);
    // THE LOCK IS RE-DERIVED ON EVERY LOAD — device round 5. `locked` could
    // only ever be set TRUE: no path set it back, so once a log was filed the
    // screen stayed read-only for the life of the mount. After an amendment
    // that is exactly wrong — #143 makes the editable child reachable, and
    // this is what lets the screen show it without the CP backing out and
    // re-entering. Everything below decides locked-ness from what it loads.
    setLocked(false);
    // AND SO IS THE CONFLICT, for the same reason the lock above it is:
    // a verdict reached on the previous load is not evidence about this one.
    setDraftConflict(null);
    try {
      // LOCAL-FIRST. A local draft wins over both the project-memory prefill
      // and the server copy, so an offline CP reopens to what he filled.
      const draft = await readDraft(_key);
      if (draft?.data && Object.keys(draft.data).length) {
        // AN AMENDMENT MUST REACH THIS SCREEN — device round 5, finding 19.
        // Parent and amendment share ONE draft key (project, logType, date), so
        // a finalized local draft used to lock the editor and return before the
        // server was ever asked: the child sat there unlocked and unreachable
        // while the logbook list showed it as a Draft. amendmentAdopt discards
        // the frozen parent ONLY on server confirmation; offline it is a no-op
        // and the log stays locked, which is honest.
        const _amended = draft.finalized && await adoptAmendment({
          key: _key, projectId, logType: LOG_TYPE, date,
        });
        if (_amended) {
          // The frozen parent is discarded; fall through to the server
          // path, which already prefers the unlocked document.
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
        if (draft.data.general_info) setGeneralInfo(draft.data.general_info);
        if (draft.data.answers) setAnswers(draft.data.answers);
        if (draft.cp_signature) setCpSignature(draft.cp_signature);
        if (draft.cp_name) setCpName(draft.cp_name);
        setLoading(false);
        return;
        }
      }

      const [scaffoldInfo, existingLogs] = await Promise.all([
        logbooksAPI.getScaffoldInfo(projectId).catch(() => ({})),
        logbooksAPI.getByProject(projectId, LOG_TYPE, date).catch(() => []),
      ]);

      // PREFILLED FROM PROJECT MEMORY. The shed does not change from day to
      // day; retyping the erector's name and the permit number every morning
      // is how those fields end up blank.
      setGeneralInfo(prefillFromScaffoldInfo(scaffoldInfo));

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
        if (d.general_info) setGeneralInfo(d.general_info);
        if (d.answers) setAnswers(d.answers);
        if (existing.cp_signature) setCpSignature(existing.cp_signature);
        if (existing.cp_name) setCpName(existing.cp_name);
      }
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  }, [_key, projectId, date, setCpName, setCpSignature]);

  useEffect(() => { fetchData(); }, [fetchData]);

  const setField = (key, value) => setGeneralInfo((p) => ({ ...p, [key]: value }));
  const setAnswer = (key, value) => setAnswers((p) => ({ ...p, [key]: value }));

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
    const b = bodyRef.current;
    const data = draftBody(b.generalInfo, b.answers);

    // Project memory, so tomorrow's inspection opens prefilled.
    // update_scaffold_info writes every key it is HANDED, so an undefined key
    // would be stored as null over whatever the project already had. Dropping
    // undefined keys leaves them untouched.
    await logbooksAPI.saveScaffoldInfo(
      projectId, scaffoldInfoForSave(b.generalInfo),
    ).catch(() => {});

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
        data, cp_signature: cpSignature, cp_name: cpName, status: submitStatus,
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

    let created = null;
    let savedId = existingLogId;
    try {
      if (existingLogId) {
        await logbooksAPI.update(existingLogId, {
          data, cp_signature: cpSignature, cp_name: cpName, status: submitStatus,
        });
      } else {
        created = await logbooksAPI.create({
          project_id: projectId, log_type: LOG_TYPE, date, data,
          cp_signature: cpSignature, cp_name: cpName, status: submitStatus,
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
      // REFUSAL IS NOT OFFLINE — see the same note in osha_log.jsx.
      // scaffold_maintenance is an IMMEDIATE type, so a submitted push IS the
      // finalize and a 4xx is the server JUDGING the inspection.
      const offline = isOfflineError(pushErr);
      const status = pushErr?.response?.status;
      const refused = isRefusal(pushErr); // an ended session (401) is no judgement: it waits
      if (refused && submitStatus === 'submitted') {
        const code = finalizeErrorCode(pushErr);
        console.warn('Scaffold inspection REFUSED by the server:', status, code);
        await recordFinalizeError(existingLogId || _key, code, _key, 'editor');
        // THE DATE REFUSAL NAMES THE FIELD AND QUOTES THE VALUE -- see
        // logbookDateGate.js. Every other code keeps the four-line gateCopy.
        toast.error(
          tFinalize('errorTitle'),
          serverDateRefusalCopy(pushErr?.response?.data?.detail, tFinalize)
            || gateCopy(code),
        );
        return undefined;
      }
      if (!offline && !refused) {
        console.warn('Scaffold inspection push FAILED server-side:', status || pushErr?.message);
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
        console.warn('Scaffold inspection push deferred but the LOCAL SAVE FAILED; not queued.');
        await recordFinalizeError(
          existingLogId || _key, 'LOCAL_SAVE_FAILED', _key, 'local');
        toast.error(tFinalize('localSaveFailedTitle'), tFinalize('localSaveFailed'));
        return undefined;
      }
      await markPending(_key);
      console.warn('Scaffold inspection push deferred (will sync on reconnect):', pushErr?.message);
      // ON THIS DEVICE ONLY — the other half of the same banner. The local
      // write landed, so this log IS safe here and IS queued; what is not true
      // is that anyone else can see it. He is about to attest to a legal
      // record, and a toast saying "will sync" is gone before he has
      // finished reading it, so this goes up durably and comes down when the
      // drain succeeds (clearUnsyncedBanner in draftSync).
      await recordFinalizeError(
        existingLogId || _key, 'NOT_ON_SERVER', _key, 'unsynced');
    }

    // Guarded: a CP-PROFILE save failure must never report a failure on a log
    // that was already saved (and, for an immediate type, already FROZEN).
    await autoSave(cpName, cpSignature).catch(() => {});

    if (submitStatus === 'submitted' && cpSignature) {
      const docId = existingLogId || created?.id || created?._id;
      if (docId) {
        recordSignatureEvent({
          documentType: 'logbook', documentId: docId, eventType: 'cp_sign',
          signerName: cpName, signerRole: user?.role || 'cp',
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

  /**
   * scaffold_maintenance is an IMMEDIATE log: THE SIGNATURE IS THE FREEZE.
   * Submitting finalizes the inspection in one action and it is never
   * reopened — a post-alteration re-inspection is a NEW log, and corrections
   * go through the amendment-as-child path.
   */
  const handleSubmitAndSign = async () => {
    if (signing) return;
    // SIGNATURE CLIENT GUARD — see osha_log.jsx.
    if (!cpSignature) {
      setStep(TOTAL_STEPS);
      toast.warning(t('signatureRequiredTitle'), t('signatureRequiredBody'));
      return;
    }
    // ── AN INSTALLATION OR EXPIRY DATE THAT IS NOT A DATE ──────────────
    //
    // Both are read against a DOB permit on the filed sheet. The server
    // refuses this submit (SUBMIT_INVALID_DATE) and the field has been saying
    // so under itself since he typed it; made HERE as well so he is not asked
    // to sign and then told, and because OFFLINE there is no refusal to catch
    // — the push would be queued, announced as filed, and refused forever
    // with only a banner to show for it.
    const badDates = invalidLogDates(LOG_TYPE, draftBody(generalInfo, answers));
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

  // MARKED, NOT BLOCKED — the steppers' own rule. A permit date that is not a
  // date will be refused at filing, so step 1 wears the same mark an
  // unfinished step does and he meets it before he taps Submit.
  const dateStepBad = invalidLogDates(
    LOG_TYPE, draftBody(generalInfo, answers),
  ).length > 0;
  const incomplete = [...new Set([
    ...computeIncomplete({ generalInfo, answers, cpSignature }),
    ...(dateStepBad ? [DATE_STEP] : []),
  ])].filter((n) => n !== step);
  const answered = answeredCount(answers);
  const totalQuestions = MAINTENANCE_QUESTIONS.length;

  // ── STEP 1 — the scaffold ─────────────────────────────────────────────
  const renderStep1 = () => (
    <View>
      <StepHeader title={t('step1Title')} />
      <Text style={s.noteText}>{t('shedHint')}</Text>

      <Card s={s}>
        {GENERAL_INFO_FIELDS.map((f) => (f.kind === 'date' ? (
          <DateField
            key={f.key}
            s={s}
            label={t(f.labelKey)}
            placeholder={t('phDate')}
            value={generalInfo[f.key] || ''}
            today={date}
            clearLabel={t('dateClear')}
            doneLabel={t('dateDone')}
            onChange={(v) => setField(f.key, v)}
          />
        ) : (
          <View key={f.key} style={s.fieldBlock}>
            <Text style={s.reviewLabel}>{t(f.labelKey)}</Text>
            <TextInput
              style={s.input}
              value={generalInfo[f.key] || ''}
              onChangeText={(v) => setField(f.key, v)}
              placeholder={t('phField')}
              placeholderTextColor={outdoor.textDim}
              keyboardType={f.kind === 'phone' ? 'phone-pad'
                : (f.kind === 'number' ? 'number-pad' : 'default')}
            />
          </View>
        )))}

        <View style={s.fieldBlock}>
          <Text style={s.reviewLabel}>{t('fShedType')}</Text>
          <View style={s.chipWrap}>
            {SHED_TYPES.map((type) => (
              <Chip
                key={type}
                label={type}
                selected={generalInfo.shed_type === type}
                onPress={() => setField('shed_type', type)}
              />
            ))}
          </View>
        </View>
      </Card>
    </View>
  );

  // ── STEP 2 — the 19 checks ────────────────────────────────────────────
  //
  // ONE QUESTION PER BLOCK with its three answers beneath it, rather than a
  // dense table. The question text runs long ("Are the guardrails and toe
  // boards secured at all places where required?") and a right-aligned answer
  // strip beside it is unreadable at arm's length outdoors.
  const renderStep2 = () => (
    <View>
      <StepHeader title={t('step2Title')} />
      <Text style={s.noteText}>{t('checksHint')}</Text>
      <Text style={s.noteText}>
        {t('answeredOf').replace('{n}', String(answered)).replace('{m}', String(totalQuestions))}
      </Text>

      {MAINTENANCE_QUESTIONS.map((q, i) => (
        <Card s={s} key={q.key}>
          <Text style={s.reviewLabel}>
            {t('questionOf').replace('{n}', String(i + 1)).replace('{m}', String(totalQuestions))}
          </Text>
          <Text style={s.question}>{q.label}</Text>
          <View style={s.chipWrap}>
            {ANSWER_OPTIONS.map((opt) => (
              <Chip
                key={opt}
                label={opt}
                selected={answers[q.key] === opt}
                // TAPPING THE SELECTED CHIP CLEARS IT.
                //
                // These were set-only, so a mis-tap was uncorrectable except by
                // choosing a different answer -- and on this form "N/A" and
                // "I have not answered this yet" are DIFFERENT facts. The
                // renderers already tell all four states apart (blank -> "Not
                // recorded", N/A -> "N/A", YES, NO); the control was the one
                // place the fourth was unreachable once he had left it.
                //
                // '' RATHER THAN DELETING THE KEY: the renderers' `has()` treats
                // an empty string as absent, so a cleared answer reads exactly
                // like one never given -- which is what it is.
                //
                // NOT THE SAME AS THE SUPERINTENDENT'S "was it corrected?"
                // chips, which siteSuperintendentSign.test.cjs deliberately
                // forbids from untoggling: there a finding EXISTS, so leaving
                // the question open is a gap. Here the question itself may
                // simply not have been reached yet.
                onPress={() => setAnswer(q.key, answers[q.key] === opt ? '' : opt)}
              />
            ))}
          </View>
        </Card>
      ))}
    </View>
  );

  // ── STEP 3 — review and sign ──────────────────────────────────────────
  const renderStep3 = () => {
    const unanswered = totalQuestions - answered;
    return (
      <View>
        <StepHeader title={t('step3Title')} />
        <Text style={s.noteText}>{t('reviewHeading')}</Text>

        <Card s={s}>
          <Text style={s.reviewLabel}>{t('reviewShed')}</Text>
          {GENERAL_INFO_FIELDS.map((f) => (
            <View key={f.key} style={s.reviewRow}>
              <Text style={s.reviewLabel}>{t(f.labelKey)}</Text>
              <Text style={s.reviewValue}>
                {String(generalInfo[f.key] || '').trim() || t('notRecorded')}
              </Text>
            </View>
          ))}
          <View style={s.reviewRow}>
            <Text style={s.reviewLabel}>{t('fShedType')}</Text>
            <Text style={s.reviewValue}>{generalInfo.shed_type || t('notRecorded')}</Text>
          </View>
        </Card>

        <Card s={s} style={unanswered > 0 ? s.cardWarn : undefined}>
          <Text style={s.reviewLabel}>{t('reviewChecks')}</Text>
          <Text style={s.reviewValue}>
            {unanswered > 0
              ? t('reviewUnanswered').replace('{n}', String(unanswered))
              : t('reviewAllAnswered').replace('{m}', String(totalQuestions))}
          </Text>
        </Card>

        <Card s={s}>
          <Text style={s.reviewLabel}>
            {incomplete.length > 0 ? t('stepsIncomplete') : t('stepsAllComplete')}
          </Text>
          <SignaturePad
          pinned
            title="Competent Person Signature"
            signerName={cpName}
            onNameChange={setCpName}
            existingSignature={cpSignature}
            onSignatureCapture={setCpSignature}
          />
        </Card>
      </View>
    );
  };

  const STEPS = [
    { render: renderStep1 },
    { render: renderStep2 },
    { render: renderStep3 },
  ];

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
      /* scaffold_maintenance is IMMEDIATE — the server locks on `submitted`
         alone — so an unsigned submit must be UNREACHABLE, not merely warned
         about. The handler keeps its guard as a backstop. */
      submitDisabled={!isAffirmedSignature(cpSignature)}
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
    reviewRow: {
      gap: spacing.xs / 2,
      paddingVertical: spacing.xs,
    },
    shedBtn: {
      minHeight: touchTarget.min,
      paddingHorizontal: spacing.lg,
      borderRadius: borderRadius.full,
    },
    shedBtnText: { fontSize: typography.sizes.md, color: outdoor.text },
  });
}
