import React, {
  useCallback, useEffect, useMemo, useRef, useState,
} from 'react';
import {
  View, Text, StyleSheet, Pressable, TextInput,
} from 'react-native';
import { useRouter, useLocalSearchParams } from 'expo-router';
import { Check, Plus, Trash2 } from 'lucide-react-native';
import SignaturePad from '../../src/components/SignaturePad';
import { useToast } from '../../src/components/Toast';
import { useAuth } from '../../src/context/AuthContext';
import { logbooksAPI, projectsAPI } from '../../src/utils/api';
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
import { chooseEditableLog } from '../../src/utils/logbookEditable';
import { isOfflineError, isRefusal } from '../../src/utils/offlineState';
import LogbookStepper from '../../src/components/logbookStepper/LogbookStepper';
import { buildStepperStyles } from '../../src/components/logbookStepper/styles';
import { Card, ChipBase, StepHeaderBase } from '../../src/components/logbookStepper/primitives';
import TimeField from '../../src/components/logbookStepper/TimeField';
import {
  TOPICS, TOPIC_GROUPS, EMPTY_ATTENDEE, formatClock, buildAttendees,
  ATTENDEE_SOURCES, missingStepOneFields, weeklyGapWorkers, weeklyGapAttendee,
  reconcileAttendees, topicCount, namedAttendees, unnamedAttendees,
  emptyTopicGroups, hasStoredKey,
  incompleteSteps as computeIncomplete, draftBody,
} from '../../src/utils/toolboxTalkModel';
import { useT } from '../../src/i18n';
import { spacing, borderRadius, outdoor, touchTarget } from '../../src/styles/theme';
import { isAffirmedSignature, affirmationHintKey } from '../../src/utils/signatureAffirmed';
import { adoptAmendment } from '../../src/utils/amendmentAdopt';
import { useEsraConsent } from '../../src/hooks/useEsraConsent';
import { backOr } from '../../src/utils/goBack';

/**
 * TOOL BOX TALK — NYC DOB §3301.12.3 / OSHA 29 CFR 1926.21 — on the shared
 * stepper.
 *
 * FOUR STEPS, as approved: the talk, the topics, who attended, review and sign.
 * The chrome is LogbookStepper's — header, pips, scroll, lock bar, autosave
 * note and footer — so a port cannot quietly lose the 56pt target or the
 * single primary action.
 *
 * WHAT CARRIED FORWARD, unchanged:
 *   draft lifecycle          readDraft / writeDraft / setDraftBackendId /
 *                            markPending / clearPending / markFinalized
 *   signature client guard   toolbox_talk is IMMEDIATE — the server locks on
 *                            `status: submitted` alone — so an unsigned submit
 *                            must be UNREACHABLE, not merely warned about
 *   gateCopy                 the server names the condition, the client owns
 *                            the wording; the server's English never renders
 *   recordFinalizeError      a foreground refusal leaves the same durable
 *                            banner a background one does
 *   THE #130 RECONCILE       both load paths re-check the stored roster against
 *                            today's check-ins. This is the piece most at risk
 *                            in a rewrite: without it a man who never checked
 *                            in stays on a signed sheet. It is asserted in
 *                            rosterReconcile.test.cjs and toolboxTalk.test.cjs.
 *
 * NOT CARRIED, because this form has no camera: persistPhoto and
 * compressUnderCap. There is no photo on a toolbox talk.
 *
 * THE PAYLOAD IS UNCHANGED — the same seven keys both PDF renderers and the
 * kiosk read. See toolboxTalkModel.
 *
 * A WORKER DOES NOT SIGN A TOOLBOX TALK. The CP's signature over the roster is
 * the legal attestation; `signed` is his presence tick and `gate_confirmed` is
 * the worker's voluntary tap. Neither is a signature and the copy says so.
 */
const LOG_TYPE = 'toolbox_talk';
const TOTAL_STEPS = 4;

export default function ToolboxTalkLog() {
  const router = useRouter();
  const consent = useEsraConsent();
  const { projectId, date } = useLocalSearchParams();
  const { user } = useAuth();
  const toast = useToast();
  const t = useT('toolboxTalk');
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

  const [location, setLocation] = useState('');
  const [companyName, setCompanyName] = useState('');
  const [typeOfWork, setTypeOfWork] = useState('');
  // EMPTY, NOT now(). This seeded from the clock, and because hydrate skipped a
  // stored EMPTY value the field kept the moment the screen mounted — so
  // re-opening a talk whose `meeting_time` was blank and saving wrote a
  // FABRICATED meeting time onto a filed §3301.12.3 record. Nobody typed it and
  // nobody read it.
  //
  // A prefilled time the CP never looked at is the fabrication; an empty field
  // he must fill is the record. Step 1 is the one gated step in the app, so
  // empty is not merely marked — `missingStepOneFields` puts it in
  // `missingStep1`, which disables Next, and he answers before he can leave.
  //
  // NOT EVERY CLOCK SEED IS WRONG. The superintendent log prefills ARRIVED from
  // nowHHMM() and keeps it, because he IS present when he opens it. The test is
  // whether the value is a claim the app is making on the user's behalf about
  // something it cannot observe, and the app was not at the talk.
  const [meetingTime, setMeetingTime] = useState('');
  const [performedBy, setPerformedBy] = useState('');
  const [checkedTopics, setCheckedTopics] = useState({});
  const [attendees, setAttendees] = useState([]);
  // Men who worked THIS WEEK and have not had a talk. Ruling C: today's
  // check-ins stay the default roster; these are offered beneath it.
  const [weeklyMissing, setWeeklyMissing] = useState([]);

  const _key = useMemo(
    () => draftKey({ projectId, logType: LOG_TYPE, date }),
    [projectId, date],
  );

  // The form as of RIGHT NOW, for the debounced autosave and the save path.
  // State read inside a timer is the value captured when the timer was set.
  const bodyRef = useRef({});
  useEffect(() => {
    bodyRef.current = {
      location, companyName, typeOfWork, meetingTime, performedBy,
      checkedTopics, attendees,
    };
  }, [location, companyName, typeOfWork, meetingTime, performedBy, checkedTopics, attendees]);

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
  // `status` is deliberately omitted so an autosave never downgrades a filed
  // log back to draft.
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
        data: draftBody(bodyRef.current),
        cp_signature: cpSignature,
        cp_name: cpName,
      })
        .then((_ok) => setAutosaveFailed(!_ok))
        .catch(() => setAutosaveFailed(true));
    }, 800);
    return () => clearTimeout(h);
  }, [loading, locked, _key, location, companyName, typeOfWork, meetingTime,
    performedBy, checkedTopics, attendees, cpSignature, cpName]);

  const flushDraft = useCallback(async () => {
    if (locked) return;
    try {
      const _ok = await writeDraft(_key, {
        data: draftBody(bodyRef.current),
        cp_signature: cpSignature,
        cp_name: cpName,
      });
      setAutosaveFailed(!_ok);
    } catch (_e) { setAutosaveFailed(true); }
  }, [locked, _key, cpSignature, cpName]);

  /**
   * ABSENT IS NOT EMPTY — `hasStoredKey`, not truthiness.
   *
   * `if (d.meeting_time)` asked one question and answered a different one. A
   * key that is NOT ON THE DOCUMENT and a key that is on the document HOLDING
   * NOTHING are different facts about a filed record, and this is the read side
   * of the same line server.py's renderer `has()` draws.
   *
   * WHAT IT COST. Paired with a clock-seeded `meetingTime`, the collapse meant
   * a stored empty time left the seed standing and the record was written with
   * a time the app invented. The seed above is empty now, so for THAT field the
   * two tests happen to agree today; the presence test is what stops the next
   * non-empty seed re-opening the hole silently.
   *
   * AND IT IS NOT ONLY THE SEED. `fetchData` re-runs on `onAmended`, so hydrate
   * runs over state that already holds the PARENT's values. Under truthiness an
   * amendment that CLEARS a field left the parent's value on screen — and the
   * autosave then wrote it back, so a correction that removed something could
   * not be filed. Presence clears it, which is what the amendment says.
   *
   * `checked_topics` is guarded the same way for the same reason: a talk
   * amended to tick nothing must show nothing ticked.
   */
  const hydrate = (d) => {
    if (hasStoredKey(d, 'location')) setLocation(String(d.location));
    if (hasStoredKey(d, 'company_name')) setCompanyName(String(d.company_name));
    if (hasStoredKey(d, 'type_of_work')) setTypeOfWork(String(d.type_of_work));
    if (hasStoredKey(d, 'meeting_time')) setMeetingTime(String(d.meeting_time));
    if (hasStoredKey(d, 'performed_by')) setPerformedBy(String(d.performed_by));
    // NOT String()'d — this one is an object, and the renderers read its keys.
    if (hasStoredKey(d, 'checked_topics')) setCheckedTopics(d.checked_topics);
  };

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
      // LOCAL-FIRST. A local draft wins over the server copy, so an offline CP
      // reopens to exactly what he filled.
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
        hydrate(draft.data);
        // RE-CHECK AGAINST TODAY, even on the draft path (#130). This early
        // return used to skip /checkins-today entirely, so a stored roster
        // persisted unchecked — six men on a sheet on a day five checked in,
        // the sixth having been refused at the gate. Offline the fetch fails,
        // `fresh` is null, and reconcileAttendees keeps everything.
        // AN EMPTY STORED ROSTER MUST STILL REBUILD.
        //
        // The `length > 0` guard came in with #130 and was the bug: it only
        // reconciled when there was something stored to reconcile against, and
        // an empty roster is precisely the case that needs building. The
        // autosave writes `attendees: []` 800ms after load, so merely OPENING
        // this form before anyone had tapped in wrote a permanent empty roster
        // for that project and date — men arrived, the CP reopened, and the
        // list could never rebuild because the branch that would rebuild it
        // never ran. Production: 13 checked in, step 3 listed nobody, and four
        // men were added by hand to work around it.
        //
        // The fetch is unconditional now; what differs is what to do with it.
        const [fresh, notif] = await Promise.all([
          logbooksAPI.getCheckinsForDate(projectId, date, { marks: false }).catch(() => null),
          logbooksAPI.getNotifications(projectId).catch(() => null),
        ]);
        setWeeklyMissing(notif?.missing_toolbox_talk || []);
        const storedRoster = Array.isArray(draft.data.attendees)
          ? draft.data.attendees : [];
        setAttendees(
          storedRoster.length > 0
            // Something stored: RECONCILE, so a man refused at the gate does
            // not stay on the sheet and a man who arrived later is added.
            ? reconcileAttendees(storedRoster, fresh)
            // Nothing stored: BUILD. Offline (`fresh` null) there is nothing
            // to build from and an empty list is the honest answer — it is
            // also what was already on screen.
            : buildAttendees(Array.isArray(fresh) ? fresh : []),
        );
        if (draft.cp_signature) setCpSignature(draft.cp_signature);
        if (draft.cp_name) setCpName(draft.cp_name);
        setLoading(false);
        return;
        }
      }

      const [projectData, checkins, existingLogs, notif] = await Promise.all([
        projectsAPI.getById(projectId).catch(() => null),
        logbooksAPI.getCheckinsForDate(projectId, date, { marks: false }).catch(() => []),
        logbooksAPI.getByProject(projectId, LOG_TYPE, date).catch(() => []),
        logbooksAPI.getNotifications(projectId).catch(() => null),
      ]);
      const checkinList = Array.isArray(checkins) ? checkins : [];
      setWeeklyMissing(notif?.missing_toolbox_talk || []);

      // Prefer the EDITABLE (non-locked) doc — an amendment child — over a
      // locked original that shares (project, type, date).
      const arr = Array.isArray(existingLogs) ? existingLogs : [];
      const { log: existing, readOnly } = chooseEditableLog(arr);

      if (existing) {
        if (readOnly) { setLocked(true); markFinalized(_key); }
        setExistingLogId(existing.id || existing._id);
        const d = existing.data || {};
        hydrate(d);
        setAttendees(
          Array.isArray(d.attendees) && d.attendees.length > 0
            ? reconcileAttendees(d.attendees, checkinList)   // #130
            : buildAttendees(checkinList),
        );
        if (existing.cp_signature) setCpSignature(existing.cp_signature);
        if (existing.cp_name) setCpName(existing.cp_name);
      } else {
        setAttendees(buildAttendees(checkinList));
      }

      // Company falls back through the same chain it always did.
      if (!existing?.data?.company_name) {
        if (projectData?.company) setCompanyName(projectData.company);
        else if (user?.company_name) setCompanyName(user.company_name);
        else if (user?.name) setCompanyName(user.name.split(' ')[0]);
      }

      // LOCATION AND PERFORMED BY AUTOFILL — device round 4, finding 7. Both
      // are known and nobody should be typing either: the location is the
      // project the CP is standing on, and the man performing the talk is the
      // man holding the phone. Same fallback chain shape the company already
      // used, and the same rule — a value already on the record WINS, so this
      // can never overwrite what a CP typed or what was filed.
      if (!existing?.data?.location) {
        const _loc = projectData?.address || projectData?.location || projectData?.name;
        if (_loc) setLocation(_loc);
      }
      if (!existing?.data?.performed_by) {
        // `user`, not cpName: cpName arrives asynchronously from useCpProfile
        // and reading it here would either capture '' in a stale closure or
        // force fetchData to re-run when the profile lands, re-fetching the
        // whole screen. The logged-in user is the same man and is already a
        // dependency.
        const _by = user?.full_name || user?.name;
        if (_by) setPerformedBy(_by);
      }
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  }, [_key, projectId, date, user, setCpName, setCpSignature]);

  useEffect(() => { fetchData(); }, [fetchData]);

  // ── Edits ─────────────────────────────────────────────────────────────
  const toggleTopic = (key) => setCheckedTopics((p) => ({ ...p, [key]: !p[key] }));
  const updateAttendee = (i, field, value) => setAttendees(
    (p) => p.map((a, n) => (n === i ? { ...a, [field]: value } : a)),
  );
  const addAttendee = () => setAttendees((p) => [...p, EMPTY_ATTENDEE()]);
  const removeAttendee = (i) => setAttendees((p) => p.filter((_, n) => n !== i));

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
    // `forFiling` drops the nameless rows on a SUBMIT and keeps them on a
    // draft. What he signed is what he sees: the trimmed roster is written
    // back to state, so the screen never shows a row the filed sheet lacks.
    const filing = submitStatus === 'submitted';
    const data = draftBody({ ...bodyRef.current, forFiling: filing });
    if (filing && data.attendees.length !== (bodyRef.current.attendees || []).length) {
      setAttendees(data.attendees);
    }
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
      // REFUSAL IS NOT OFFLINE. toolbox_talk is an IMMEDIATE type, so a
      // submitted push IS the finalize — a 4xx is the server judging the
      // record, not failing to reach it. Freezing on a judgement would tell
      // the CP it was filed, make the draft immutable so he could not fix what
      // was refused, and leave nothing pending for the drain to retry.
      const offline = isOfflineError(pushErr);
      const status = pushErr?.response?.status;
      const refused = isRefusal(pushErr); // an ended session (401) is no judgement: it waits
      if (refused && submitStatus === 'submitted') {
        const code = finalizeErrorCode(pushErr);
        console.warn('Toolbox talk REFUSED by the server:', status, code);
        await recordFinalizeError(existingLogId || _key, code, _key, 'editor');
        toast.error(tFinalize('errorTitle'), gateCopy(code));
        return undefined;
      }
      if (!offline && !refused) {
        console.warn('Toolbox talk push FAILED server-side:', status || pushErr?.message);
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
        console.warn('Toolbox talk push deferred but the LOCAL SAVE FAILED; not queued.');
        await recordFinalizeError(
          existingLogId || _key, 'LOCAL_SAVE_FAILED', _key, 'local');
        toast.error(tFinalize('localSaveFailedTitle'), tFinalize('localSaveFailed'));
        return undefined;
      }
      await markPending(_key);
      console.warn('Toolbox talk push deferred (will sync on reconnect):', pushErr?.message);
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
   * toolbox_talk is an IMMEDIATE log: THE SIGNATURE IS THE FREEZE. There is no
   * separate Finalize step and the record is never reopened — a later talk that
   * day is a NEW log, and corrections go through Amend.
   */
  const handleSubmitAndSign = async () => {
    if (signing) return;
    // SIGNATURE CLIENT GUARD, backing up the disabled button below.
    if (!cpSignature) {
      setStep(TOTAL_STEPS);
      toast.warning(t('signatureRequiredTitle'), t('signatureRequiredBody'));
      return;
    }
    // AN ATTENDEE WITH NO NAME IS NOT AN ATTENDEE. Both renderers already
    // refuse to print one, so the row could only ever reach the STORED record
    // — and it carried the CP's Present mark and the worker's own gate tap
    // against a man nobody can identify. It is dropped at filing either way;
    // this is what stops the dropping being silent.
    //
    // BLOCKING AT SUBMIT, NOT ON NEXT — a half-typed row is ordinary work
    // while the talk is happening.
    // EVERY TAB, NOT FIVE TICKS IN ONE. The gate used to ask for a total, so a
    // CP who ticked all five PPE boxes filed a talk that said nothing about
    // working at height, the site's hazards, the equipment running or the
    // public — and it read as complete. Each tab is a subject the talk has to
    // touch; one he never opened is one he never discussed.
    //
    // BLOCKING AT SUBMIT, NOT ON NEXT — same as the nameless attendee below. He
    // works down the tabs while the talk is happening and should not be pinned
    // to step 2 until he has finished speaking.
    const bareGroups = emptyTopicGroups(checkedTopics);
    if (bareGroups.length > 0) {
      setStep(2);
      toast.warning(
        t('topicGroupMissingTitle'),
        t('topicGroupMissingBody').replace('{groups}', bareGroups.join(', ')),
      );
      return;
    }
    const unnamed = unnamedAttendees(attendees);
    if (unnamed.length > 0) {
      setStep(3);
      toast.warning(
        t('unnamedAttendeeTitle'),
        t('unnamedAttendeeBody').replace(
          '{rows}',
          unnamed.map((u) => {
            const bits = [u.held, u.marked ? t('unnamedAttendeeMarked') : '']
              .filter(Boolean).join(', ');
            return bits ? `${u.row} (${bits})` : String(u.row);
          }).join('; '),
        ),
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
      // `undefined` = refused or failed, already reported. Nothing may be
      // frozen or announced on a record the server would not take. `null` is
      // the offline path and DOES freeze — a talk given at the muster point
      // with no signal must still hold.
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

  const incomplete = computeIncomplete({
    location, companyName, typeOfWork, meetingTime, performedBy,
    checkedTopics, attendees, cpSignature,
  }).filter((n) => n !== step);
  // Which of step 1's five are still empty. Drives both the per-control marking
  // and the Next gate, so the button and the fields can never disagree.
  const missingStep1 = missingStepOneFields({
    location, companyName, typeOfWork, meetingTime, performedBy,
  });
  const nTopics = topicCount(checkedTopics);
  const named = namedAttendees(attendees);
  // RULING C. Today's check-ins are the default roster; these are the men who
  // worked this WEEK without a talk and are not already on the sheet. A toolbox
  // talk is a weekly obligation built from a daily roster, so without this the
  // CP was never offered the men who worked Monday-Wednesday and not today —
  // production had 26 on the week against 13 on the day.
  const weeklyGap = useMemo(
    () => weeklyGapWorkers(weeklyMissing, attendees),
    [weeklyMissing, attendees],
  );

  // Adding him is the CP ASSERTING he attended — `added_from` records that, and
  // `signed` starts false so adding is still not the same as marking present.
  const addFromWeeklyGap = (w) => setAttendees((prev) => [...prev, weeklyGapAttendee(w)]);
  const addAllFromWeeklyGap = () => setAttendees(
    (prev) => [...prev, ...weeklyGap.map(weeklyGapAttendee)],
  );

  const plural = (n, base) => t(`${base}_${n === 1 ? 'one' : 'other'}`).replace('{n}', String(n));

  // `field` names the STEP 1 key this row edits; passing it turns on the
  // required marking. A row with no field name is not a gated control.
  const textRow = (labelKey, value, onChangeText, phKey = 'phField', field = null) => {
    const missing = !!field && missingStep1.includes(field);
    return (
      <View style={s.fieldBlock}>
        <Text style={s.reviewLabel}>{t(labelKey)}</Text>
        <TextInput
          style={[s.input, missing && s.inputRequired]}
          value={value}
          onChangeText={onChangeText}
          placeholder={t(phKey)}
          placeholderTextColor={outdoor.textDim}
        />
        {missing && <Text style={s.requiredText}>{t('requiredField')}</Text>}
      </View>
    );
  };

  // ── STEP 1 — the talk ─────────────────────────────────────────────────
  const renderStep1 = () => (
    <View>
      <StepHeader title={t('step1Title')} />
      <Card s={s}>
        {textRow('fLocation', location, setLocation, 'phField', 'location')}
        {textRow('fCompany', companyName, setCompanyName, 'phField', 'companyName')}
        {textRow('fTypeOfWork', typeOfWork, setTypeOfWork, 'phField', 'typeOfWork')}
        <TimeField
          s={s}
          label={t('fMeetingTime')}
          placeholder={t('phTime')}
          value={meetingTime}
          clearLabel={t('dateClear')}
          doneLabel={t('dateDone')}
          onChange={setMeetingTime}
          required={missingStep1.includes('meetingTime')}
          requiredLabel={t('requiredField')}
        />
        {textRow('fPerformedBy', performedBy, setPerformedBy, 'phField', 'performedBy')}
      </Card>
    </View>
  );

  // ── STEP 2 — the topics ───────────────────────────────────────────────
  const renderStep2 = () => (
    <View>
      <StepHeader title={t('step2Title')} />
      <Text style={s.noteText}>{t('topicsHint')}</Text>
      <Text style={s.noteText}>{t('topicsCount').replace('{n}', String(nTopics))}</Text>
      {TOPIC_GROUPS.map((group) => (
        <Card s={s} key={group}>
          <Text style={s.question}>{group}</Text>
          <View style={s.chipWrap}>
            {TOPICS[group].map((topic) => (
              <Chip
                key={topic.key}
                label={topic.label}
                selected={checkedTopics[topic.key] === true}
                onPress={() => toggleTopic(topic.key)}
              />
            ))}
          </View>
        </Card>
      ))}
    </View>
  );

  // ── STEP 3 — who attended ─────────────────────────────────────────────
  const renderStep3 = () => (
    <View>
      <StepHeader title={t('step3Title')} />
      <Text style={s.noteText}>{t('rosterHint')}</Text>
      {attendees.length === 0 && <Text style={s.emptyText}>{t('noAttendees')}</Text>}

      {attendees.map((a, i) => (
        <Card s={s} key={`${a.worker_id || 'row'}-${i}`}>
          <View style={s.rowHead}>
            <Text style={s.reviewLabel}>
              {t('attendeeOf').replace('{n}', String(i + 1)).replace('{m}', String(attendees.length))}
            </Text>
            <Pressable
              style={s.rowRemove}
              accessibilityRole="button"
              accessibilityLabel={t('removeAttendee')}
              onPress={() => removeAttendee(i)}
            >
              <Trash2 size={20} strokeWidth={2} color={outdoor.danger} />
            </Pressable>
          </View>

          <View style={s.fieldBlock}>
            <Text style={s.reviewLabel}>{t('colName')}</Text>
            <TextInput
              style={s.input}
              value={a.name}
              onChangeText={(v) => updateAttendee(i, 'name', v)}
              placeholder={t('phName')}
              placeholderTextColor={outdoor.textDim}
            />
          </View>
          <View style={s.fieldBlock}>
            <Text style={s.reviewLabel}>{t('colTitle')}</Text>
            <TextInput
              style={s.input}
              value={a.title}
              onChangeText={(v) => updateAttendee(i, 'title', v)}
              placeholder={t('phTitle')}
              placeholderTextColor={outdoor.textDim}
            />
          </View>
          <View style={s.fieldBlock}>
            <Text style={s.reviewLabel}>{t('colCompany')}</Text>
            <TextInput
              style={s.input}
              value={a.company}
              onChangeText={(v) => updateAttendee(i, 'company', v)}
              placeholder={t('phCompany')}
              placeholderTextColor={outdoor.textDim}
            />
          </View>

          {!!formatClock(a.time) && (
            <Text style={s.noteText}>
              {`${t('colTime')}: ${formatClock(a.time)}`}
            </Text>
          )}
          {a.gate_confirmed && (
            <Text style={s.noteText}>{t('gateConfirmed')}</Text>
          )}
          {/* WHOSE CLAIM THIS ROW IS. The gate saying a man was on site and the
              CP saying a man attended are different assertions, and a signed
              sheet that shows them identically is the stronger one borrowing
              the weaker one's authority. */}
          {a.added_from === ATTENDEE_SOURCES.WEEKLY_GAP && (
            <Text style={s.noteText}>{t('addedFromWeek')}</Text>
          )}

          {/* The CP's presence tick. NOT a signature — a worker is not required
              to sign a toolbox talk, and the copy must not imply he did. */}
          <Pressable
            style={[s.toggleRow, a.signed && s.toggleRowOn]}
            accessibilityRole="button"
            accessibilityState={{ selected: !!a.signed }}
            onPress={() => updateAttendee(i, 'signed', !a.signed)}
          >
            <View style={[s.toggleBox, a.signed && s.toggleBoxOn]}>
              {a.signed && <Check size={18} strokeWidth={3} color={outdoor.ok} />}
            </View>
            <Text style={s.toggleText}>{a.signed ? t('presentOn') : t('presentMark')}</Text>
          </Pressable>
        </Card>
      ))}

      {/* THE WEEKLY GAP. Named, not silently absent: the CP home screen counts
          these men against him and until now the form gave him no way to put
          any of them on a sheet. Each row is one tap; a man added this way is
          marked in the payload as the CP's assertion, never the gate's. */}
      {weeklyGap.length > 0 && (
        <Card s={s}>
          <Text style={s.question}>
            {plural(weeklyGap.length, 'weeklyGapCount')}
          </Text>
          <Text style={s.noteText}>{t('weeklyGapHint')}</Text>
          {weeklyGap.map((w, i) => (
            <Pressable
              key={`${w.worker_id || w.worker_name}-${i}`}
              style={s.secondaryBtn}
              accessibilityRole="button"
              accessibilityLabel={t('weeklyGapAdd').replace('{name}', w.worker_name || '')}
              onPress={() => addFromWeeklyGap(w)}
            >
              <Plus size={20} strokeWidth={2.5} color={outdoor.text} />
              <Text style={s.secondaryBtnText}>
                {w.company ? `${w.worker_name} — ${w.company}` : w.worker_name}
              </Text>
            </Pressable>
          ))}
          {weeklyGap.length > 1 && (
            <Pressable
              style={s.secondaryBtn}
              accessibilityRole="button"
              onPress={addAllFromWeeklyGap}
            >
              <Plus size={20} strokeWidth={2.5} color={outdoor.text} />
              <Text style={s.secondaryBtnText}>
                {t('weeklyGapAddAll').replace('{n}', String(weeklyGap.length))}
              </Text>
            </Pressable>
          )}
        </Card>
      )}

      <Text style={s.noteText}>{t('gateNote')}</Text>
      <Pressable style={s.secondaryBtn} accessibilityRole="button" onPress={addAttendee}>
        <Plus size={22} strokeWidth={2.5} color={outdoor.text} />
        <Text style={s.secondaryBtnText}>{t('addAttendee')}</Text>
      </Pressable>
    </View>
  );

  // ── STEP 4 — review and sign ──────────────────────────────────────────
  const renderStep4 = () => (
    <View>
      <StepHeader title={t('step4Title')} />
      <Text style={s.noteText}>{t('reviewHeading')}</Text>

      <Card s={s}>
        <Text style={s.reviewLabel}>{t('reviewTopics')}</Text>
        <Text style={s.reviewValue}>
          {nTopics > 0 ? t('topicsCount').replace('{n}', String(nTopics)) : t('reviewNothingYet')}
        </Text>
      </Card>

      <Card s={s}>
        <Text style={s.reviewLabel}>{t('reviewAttendees')}</Text>
        <Text style={s.reviewValue}>
          {named.length > 0 ? plural(named.length, 'attendeesCount') : t('reviewNothingYet')}
        </Text>
      </Card>

      <Card s={s}>
        <Text style={s.reviewLabel}>
          {incomplete.length > 0 ? t('stepsIncomplete') : t('stepsAllComplete')}
        </Text>
        <Text style={s.noteText}>{t('signAttests')}</Text>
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

  const STEPS = [
    { render: renderStep1 },
    { render: renderStep2 },
    { render: renderStep3 },
    { render: renderStep4 },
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
      /* STEP 1 IS THE ONE GATED STEP IN THE APP, and it is the IDENTITY-FIELD
         exception rather than a change of rule — see LogbookStepper's
         nextDisabled. All five identify the talk on a filed §3301.12.3 record,
         two autofill, and none can be "not known yet". Steps 2-4 page freely,
         because the topics covered, who attended and the signature are work,
         and a CP is never trapped on work. */
      nextDisabled={step === 1 && missingStep1.length > 0}
      nextHint={step === 1 && missingStep1.length > 0
        ? t('step1Required').replace('{n}', String(missingStep1.length)) : ''}
      submitLabel={t('submitAndSign')}
      submitting={signing}
      /* toolbox_talk is IMMEDIATE — the server locks on `submitted` alone — so
         an unsigned submit must be UNREACHABLE, not merely warned about. */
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
    rowHead: {
      flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
      gap: spacing.sm,
    },
    rowRemove: {
      minWidth: touchTarget.min, minHeight: touchTarget.min,
      alignItems: 'center', justifyContent: 'center',
      borderRadius: borderRadius.full,
    },
    toggleBoxOn: { borderColor: outdoor.okBorder },
  });
}
