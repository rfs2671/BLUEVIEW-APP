import React, { useState, useEffect, useRef } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  Pressable,
  TextInput,
  ActivityIndicator,
  Modal,
} from 'react-native';
import { useRouter, useLocalSearchParams } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import {
  ArrowLeft,
  ShieldCheck,
  CheckCircle,
  Save,
  User,
  Calendar,
  ChevronDown,
  ChevronUp,
  Plus,
  CloudOff,
} from 'lucide-react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import AnimatedBackground from '../../src/components/AnimatedBackground';
import { GlassCard } from '../../src/components/GlassCard';
import GlassButton from '../../src/components/GlassButton';
import SignaturePad from '../../src/components/SignaturePad';
import CompetentPersonPicker, { isSamePerson } from '../../src/components/CompetentPersonPicker';
import LogbookLockBar from '../../src/components/LogbookLockBar';
import OfflineNotice from '../../src/components/OfflineNotice';
import { useToast } from '../../src/components/Toast';
import { useAuth } from '../../src/context/AuthContext';
import { readsLogbooksOnly } from '../../src/utils/pmLogbooks';
import { collapseChains } from '../../src/utils/amendmentChain';
import { logbooksAPI } from '../../src/utils/api';
import { finalizeErrorCode, recordFinalizeError, readFinalizeError, clearFinalizeError, sameDraft, takeOffQueue, sendLater } from '../../src/utils/draftSync';
import { draftKey, readDraft, writeDraft, setDraftBackendId, markPending, clearPending, getPendingKeys, discardFinalizedDraft, discardUnsignedDraft, setAsideOtherRecord, nextStamp } from '../../src/utils/logbookDrafts';
import { freezeIfImmediate } from '../../src/utils/logbookTiming';
import { settleFetch, isOfflineError, isNotNow, isRefusal } from '../../src/utils/offlineState';
import { asking, changePage, readPage } from '../../src/utils/keptPages';
import { unsentOrientations, withUnsent } from '../../src/utils/orientationRows';
import { useCpProfile } from '../../src/hooks/useCpProfile';
import { recordSignatureEvent } from '../../src/utils/signatureAudit';
import { colors, spacing, borderRadius, typography } from '../../src/styles/theme';
import { useTheme } from '../../src/context/ThemeContext';
import { semantic, withAlpha } from '../../src/styles/semanticColors';
import { easternToday } from '../../src/utils/dates';
import { isAffirmedSignature, affirmationHintKey, sameMark } from '../../src/utils/signatureAffirmed';
import { useT } from '../../src/i18n';
import { useEsraConsent } from '../../src/hooks/useEsraConsent';

const LANGUAGE_LABELS = {
  en: 'English',
  es: 'Español',
};

const ORIENTATION_SECTIONS = [
  {
    section: 'General Safety Rules',
    items: [
      { key: 'hard_hats', label: 'Hard hats required at all times on site' },
      { key: 'safety_boots', label: 'Safety boots required (steel toe, ANSI rated)' },
      { key: 'safety_glasses', label: 'Safety glasses / eye protection required' },
      { key: 'high_vis', label: 'High-visibility vest required near traffic' },
      { key: 'no_horseplay', label: 'No horseplay, running, or unsafe behavior' },
      { key: 'report_hazards', label: 'Report all hazards to CP immediately' },
    ],
  },
  {
    section: 'Fall Protection',
    items: [
      { key: 'fall_protection_required', label: 'Fall protection required at 6 ft and above' },
      { key: 'harness_inspection', label: 'Inspect harness before each use' },
      { key: 'ladder_safety', label: 'Three-point contact on ladders at all times' },
      { key: 'scaffold_rules', label: 'Only use scaffold as erected — no modifications' },
    ],
  },
  {
    section: 'Emergency Procedures',
    items: [
      { key: 'emergency_exits', label: 'Emergency exit locations reviewed' },
      { key: 'first_aid', label: 'First aid kit location reviewed' },
      { key: 'emergency_contact', label: 'Emergency contact numbers provided' },
      { key: 'incident_reporting', label: 'All incidents must be reported immediately' },
    ],
  },
  {
    section: 'Site Rules',
    items: [
      { key: 'no_drugs_alcohol', label: 'Zero tolerance for drugs and alcohol on site' },
      { key: 'sign_in_out', label: 'Must sign in and out every day' },
      { key: 'authorized_areas', label: 'Only enter authorized work areas' },
      { key: 'housekeeping', label: 'Keep work area clean at all times' },
    ],
  },
];

const ALL_KEYS = ORIENTATION_SECTIONS.flatMap(s => s.items.map(i => i.key));

/**
 * WHICH CHECKLIST THIS RECORD HOLDS. Two shapes are on file:
 *   - this screen's manual entry: the 18 keys above, `true` when ticked;
 *   - the gate check-in page (backend/checkin.html): its own 12 items, keyed
 *     by the English sentence, each `{checked, checked_at}`.
 * Reading a gate record against the 18 keys found none of them and showed
 * "0/18" over a worker who had ticked every box. The site tablet already
 * reads both shapes (app/site/logbooks.jsx); this is the same rule.
 */
const checkedOf = (v) => (v && typeof v === 'object' ? !!v.checked : !!v);
const checklistSectionsFor = (checklist) => {
  const isMap = !!checklist && typeof checklist === 'object' && !Array.isArray(checklist);
  if (!isMap) return ORIENTATION_SECTIONS;
  if (ALL_KEYS.some((k) => k in checklist)) return ORIENTATION_SECTIONS;
  const keys = Object.keys(checklist);
  if (keys.length === 0) return ORIENTATION_SECTIONS;
  return [{
    section: 'Site Orientation (completed at check-in)',
    items: keys.map((k) => ({ key: k, label: k })),
  }];
};

const LOG_TYPE = 'subcontractor_orientation';

/**
 * Phase A, MULTI-RECORD variant.
 *
 * Every other logbook editor is ONE document per (project, type, date), so the
 * single-doc draft pattern fits. This screen is a MANAGER over N per-worker
 * orientation documents, so it needs two separate offline stores:
 *
 *   1. the LIST cache (below) — so an offline open shows the REAL roster
 *      instead of "No orientations yet", which on a gate screen reads as a
 *      false compliance claim (no one has been oriented).
 *   2. a per-worker DRAFT (logbookDrafts, keyed with draftKey's optional
 *      `workerId` discriminator) — so an unsaved manual entry survives a quit,
 *      and so a sign/create made in a dead zone is durable and gets replayed by
 *      the Phase B reconnect flush.
 *
 * This is the screen where offline matters most: a first-day worker is oriented
 * AT THE GATE, which is exactly where the signal is worst.
 */
const LIST_CACHE_PREFIX = 'bv_orientations:';
const DRAFT_PTR_PREFIX = 'bv_orientation_draft_ptr:';

const todayISO = () => easternToday();

const recordIdOf = (o) => o?.id || o?._id || null;
const workerIdOf = (o) => o?.data?.worker_id || null;
/** Who a row is about: his worker id, or the record's own when it names none. */
const manOf = (o) => workerIdOf(o) || recordIdOf(o);

/** Same underlying orientation? Server id when both have one, else worker id. */
const sameRecord = (a, b) => {
  const ai = recordIdOf(a);
  const bi = recordIdOf(b);
  if (ai && bi) return ai === bi;
  const aw = workerIdOf(a);
  return !!aw && aw === workerIdOf(b);
};

async function readCachedList(projectId) {
  const list = await readPage(LIST_CACHE_PREFIX + projectId);
  return Array.isArray(list) ? list : [];
}

/**
 * A CHANGE, NEVER A LIST. A save can hang for a minute and a half, and he signs
 * the next man meanwhile. Whoever finishes later must not write back the list
 * as it was when he started: that made a signed man look unsigned.
 *
 * ONE PERSON'S (keptPages): `from` is whose session the list on screen was
 * opened in. What comes back after he signed out is not kept for the next one.
 * It never throws: the draft is what is sent, this list is only what is shown.
 */
const changeCachedList = (projectId, change, from) => changePage(LIST_CACHE_PREFIX + projectId, change, from);

/**
 * Pointer to the manual entry currently being typed: { workerId, date }. The
 * draft itself lives under the worker-scoped draftKey; this is just how we find
 * it again after a cold start (AsyncStorage has no "the draft I was on" index).
 */
async function readDraftPointer(projectId) {
  try {
    const raw = await AsyncStorage.getItem(DRAFT_PTR_PREFIX + projectId);
    return raw ? JSON.parse(raw) : null;
  } catch (_e) {
    return null;
  }
}

async function writeDraftPointer(projectId, ptr) {
  try {
    if (ptr) await AsyncStorage.setItem(DRAFT_PTR_PREFIX + projectId, JSON.stringify(ptr));
    else await AsyncStorage.removeItem(DRAFT_PTR_PREFIX + projectId);
  } catch (_e) { /* non-fatal — the draft itself is already safe locally */ }
}

/**
 * A record the server finds only by its own id: an old one that names no
 * worker, or an amendment. Sent without that id it makes a second record or is
 * refused for ever, and two such men on one day would share one draft.
 */
const needsItsId = (o) => !!recordIdOf(o) && (!workerIdOf(o) || !!o.is_amendment);

const draftKeyOf = (projectId, o) => draftKey({
  projectId,
  logType: LOG_TYPE,
  date: o.date || todayISO(),
  workerId: needsItsId(o) ? recordIdOf(o) : workerIdOf(o),
});

const isFiled = (o) => !!o && (o.status === 'submitted' || !!o.is_locked);
const tradeOf = (o) => String((o?.data || {}).worker_trade || '').trim();

/** When a save that is waiting on this phone will go. */
const whenSent = (e) => {
  if (e?.response?.status === 401) return 'Sign in again, and it will be sent.';
  return !e || isOfflineError(e)
    ? 'It will be sent when you have a signal.'
    : 'The office could not take it just now. It will be sent again in a minute or two.';
};

/** The draft holds a signature he was told is kept. No trade and no refusal may undo it. */
const isSignedDraft = (d) => d?.status === 'submitted' && !!d.cp_signature;

/** Why, in words. `t` is the finalize namespace; the server's text is not shown. */
const whyRefused = (t, code, status) => {
  if (code === 'FILED_LOG_DATA_IMMUTABLE' || status === 423) {
    return 'His record is already filed. To change it, open it and tap Amend.';
  }
  if (code === 'LIGHT_COPY_NOT_SAVED') {
    return 'His signature could not be found. Open this list again when you have a signal, and check it.';
  }
  if (status === 404) return 'His record is no longer on this job.';
  const text = code ? t(`code_${code}`) : '';
  return text && text !== `code_${code}` ? text : 'The office did not accept it. Check his record.';
};

/**
 * What this phone still has to send, held against what the server says now.
 *
 * `queued` is the queue as it was BEFORE the server was asked. A row waits only
 * while its draft is in it; the server's copy wins otherwise. A signature never
 * leaves the phone here: a draft that carries one is kept, whatever the answer.
 * THE DRAFT SAYS WHETHER HE SIGNED. The row is what a screen last wrote.
 *
 * Returns the rows still waiting, and `notes`: what to tell him, by record.
 */
async function settleWaiting(projectId, serverRows, cached, queued, t) {
  const waiting = [];
  const notes = {};
  const forget = async (key, id) => {
    await clearPending(key);
    await clearFinalizeError(key);
    if (id) await clearFinalizeError(id);
  };
  const asSigned = (row, draft) => ({
    ...row, data: draft.data, cp_signature: draft.cp_signature, cp_name: draft.cp_name,
    status: 'submitted', is_locked: draft.finalized, _pending: true,
  });
  for (const shown of cached.filter((o) => o?._pending)) {
    const id = recordIdOf(shown);
    const key = draftKeyOf(projectId, shown);
    const draft = await readDraft(key);
    const row = isSignedDraft(draft) && !shown.cp_signature ? asSigned(shown, draft) : shown;
    const srv = serverRows.find((o) => manOf(o) === manOf(row));
    const errors = [await readFinalizeError(key), id ? await readFinalizeError(id) : null];
    const no = errors.find((e) => e && (e.source || 'drain') === 'drain');
    const signed = row.status === 'submitted' && !!row.cp_signature;
    const name = row.data?.worker_name || 'this worker';

    if (!queued.has(key)) {
      // Sent already, or the app was closed before it was queued. In that case
      // the draft is the only copy: queue it now.
      const neverSent = !!draft && !isFiled(srv) && (!draft.backend_id || needsItsId(row))
        && (signed ? isSignedDraft(draft) : !id && !srv);
      if (neverSent && !no) {
        await markPending(key);
        waiting.push(row);
      } else if (no && signed && srv) {
        notes[manOf(srv)] = `The signature for ${name} was not used. ${whyRefused(t, no.code)}`;
        await forget(key, id);
      } else if (no && !signed && srv && tradeOf(srv) !== tradeOf(row)) {
        notes[manOf(srv)] = `The trade ${tradeOf(row)} was not saved. ${whyRefused(t, no.code)}`;
        await forget(key, id);
      }
    } else if (!no) {
      waiting.push(row);
    } else if (isFiled(srv)) {
      // Filed meanwhile: nothing this phone sends can land. The draft, and the
      // signature in it, stays on the phone.
      if (signed && sameMark(srv.cp_signature, row.cp_signature)) {
        // It is this one: the save arrived and only the answer was lost. The
        // ledger is written when the office is asked to finalize.
        try {
          await logbooksAPI.finalize(recordIdOf(srv));
        } catch (_e) {
          continue; // still on the queue, which asks again
        }
      } else {
        notes[manOf(srv)] = `${signed ? `The signature for ${name} was not used.` : `The trade ${tradeOf(row)} was not saved.`} ${whyRefused(t, 'FILED_LOG_DATA_IMMUTABLE')}`;
      }
      await forget(key, id);
    } else if (!signed && (id || srv)) {
      // A trade the server refused: his record is what the server has. He may
      // be signing him this moment, so the draft is asked once more.
      await forget(key, id);
      const kept = await discardUnsignedDraft(key);
      if (isSignedDraft(kept)) {
        await markPending(key);
        waiting.push(asSigned(row, kept));
      } else {
        notes[manOf(srv || row)] = `The trade ${tradeOf(row)} was not saved. ${whyRefused(t, no.code)}`;
      }
    } else if (signed && no.code === 'SUBMIT_MISSING_TRADE') {
      // Signed here with no trade, which the server never takes. Open it again
      // so the trade can be added; nothing was filed.
      await writeDraft(key, { status: 'draft', finalized: false });
      await clearFinalizeError(key);
      const open = { ...row, status: 'draft', is_locked: false };
      waiting.push(open);
      notes[manOf(open)] = 'Not filed: he has no trade. Add his trade, then sign again.';
    } else {
      waiting.push(row);
      notes[manOf(row)] = `Not filed yet. ${whyRefused(t, no.code)}`;
    }
  }
  return { waiting, notes };
}

/** The server's list, with what this phone still has to send laid over it. */
function mergeWithPending(serverList, waiting) {
  const mine = new Map(waiting.map((o) => [manOf(o), o]));
  const merged = serverList.map((srv) => {
    const local = mine.get(manOf(srv));
    if (!local) return srv;
    mine.delete(manOf(srv));
    // A trade waiting here does not reopen a record that is filed.
    if (isFiled(srv) && !isFiled(local)) return srv;
    return { ...srv, ...local, id: recordIdOf(srv), _id: srv._id };
  });
  return [...mine.values(), ...merged];
}

export default function SubcontractorOrientation() {
  // Theme read at RENDER time. A module-scope StyleSheet snapshots colors.*
  // at import (the DARK palette), so on the light theme this screen rendered
  // near-white text on a pale background. Same tokens, live values.
  const { colors, isDark } = useTheme();
  const styles = buildStyles(colors, isDark);
  const router = useRouter();
  const consent = useEsraConsent();
  const { projectId, date } = useLocalSearchParams();
  const { user } = useAuth();
  // A Site Manager / PM (either level) and an admin read these records; they
  // do not add, sign or assign a trade on one (the server refuses all three).
  // Only the superintendent and the CP file (ruling 2026-11-18).
  const readOnly = readsLogbooksOnly(user);
  const toast = useToast();
  const { cpName: newCpName, setCpName: setNewCpName, cpSignature: newCpSignature, setCpSignature: setNewCpSignature, autoSave } = useCpProfile();

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  // The SYNCHRONOUS half of the create guard. `saving` drives what the button
  // looks like; this decides whether the handler runs. setState is async, so
  // between the first tap calling setSaving(true) and React re-rendering the
  // button as disabled there is a window in which a second tap still lands on
  // an enabled button and enters the handler — and `saving` is still false
  // when it reads it. A ref is written and read in the same tick, so the
  // second entry sees it and leaves.
  const savingRef = useRef(false);
  // 'ok' | 'offline' | 'error' — how the LAST roster refresh went. Drives the
  // OfflineNotice; an empty list is only ever presented as "none exist" when
  // the server actually answered.
  const [fetchState, setFetchState] = useState('ok');
  // { workerId, date } for the manual entry in progress, or null.
  const [draftIdent, setDraftIdent] = useState(null);
  // Resume the in-progress draft ONCE per mount — fetchData also runs as the
  // finalize/amend callback, and that must not re-open a form the CP closed.
  const resumedRef = useRef(false);

  // All orientation documents for this project
  const [orientations, setOrientations] = useState([]);
  // Whose session the list on screen was opened in (keptPages).
  const openedBy = useRef(null);
  // Which card is expanded
  const [expandedIndex, setExpandedIndex] = useState(null);
  // Show form to add new manual orientation
  const [showAddForm, setShowAddForm] = useState(false);

  // New manual entry form state
  const [newName, setNewName] = useState('');
  const [newCompany, setNewCompany] = useState('');
  const [newTrade, setNewTrade] = useState('');
  // {orientation, value} — the inline "assign a trade" prompt. A refusal
  // that names no worker and offers no fix is a dead end on a screen that
  // may list a dozen of them.
  const [assigningTrade, setAssigningTrade] = useState(null);
  // What the office did not accept, by man, said on his card. It is kept with
  // the list on the phone (`_note`) until the next save that works.
  const [refusals, setRefusals] = useState({});
  const tFinalize = useT('finalize');
  const [newOsha, setNewOsha] = useState('');
  const [newChecklist, setNewChecklist] = useState({});
  const [newOrientationNum, setNewOrientationNum] = useState('');

  // ── THE TRAINER, WHO IS NOT NECESSARILY THE MAN HOLDING THE PHONE ────────
  //
  // `cp_name` on an orientation is the §3301.2 attestation that a named
  // competent person DELIVERED the training. It is the one log type of eleven
  // where that name is not derived server-side, precisely because the trainer
  // may legitimately differ from the filer — so it was a free-text box, and
  // 219 filed documents carry "michael" for an account that holds "Michael
  // Cespedes", with 25 more carrying the digit "2".
  //
  // It is now a PICK by default. See CompetentPersonPicker for what it lists,
  // why the project-scoped sources did not fit, and why no identity reference
  // is written onto the document.
  const [trainerPickerOpen, setTrainerPickerOpen] = useState(false);
  // TRUE only after the CP takes the picker's explicit second tap. It unlocks
  // the pad's name box; nothing is blocked, it is one tap further in.
  const [trainerManual, setTrainerManual] = useState(false);
  // The account the name came off, when it came off a record. LOCAL STATE
  // ONLY — deliberately never written onto the filed document (the ruling on
  // the pre-shift row: 244 documents already filed could never carry it, so an
  // absent value would be ambiguous). It exists for exactly one purpose, the
  // profile guard at the autoSave below.
  const [trainerPicked, setTrainerPicked] = useState(null);

  const pickTrainer = (person) => {
    setTrainerPickerOpen(false);
    if (!person) return;
    setTrainerManual(false);
    setTrainerPicked(person);
    // FROM THE RECORD, NOT THE KEYBOARD — the whole point. The account's own
    // spelling of its own name is what reaches `cp_name`.
    setNewCpName(person.name || '');
  };

  const enterTrainerByHand = () => {
    setTrainerPickerOpen(false);
    setTrainerManual(true);
    setTrainerPicked(null);
  };

  /**
   * IS THE NAME ON THE PAD THIS DEVICE'S OWN USER?
   *
   * Only matters because of what happens after a successful create: `autoSave`
   * writes cp_name AND the signature credential back into the FILER'S saved
   * profile, and that profile is what pre-fills every logbook he opens next.
   *
   * Before this screen had a picker, naming another man was a thing a CP had
   * to type on purpose. Making it the easy default without this guard would
   * have taken a trainer's name — and, worse, a signature drawn by the
   * trainer's hand — and stored them as the filer's reusable credential.
   * Nothing else on the screen would have said so.
   *
   * So the profile is written only when the trainer IS the filer. An unpicked
   * name (the ordinary case, and every hand-typed one) behaves exactly as it
   * did before.
   */
  // NO PICK MEANS NO CHANGE. The ordinary case — the filer is the trainer, and
  // his name arrived from his own profile — never touched the picker, so it
  // behaves exactly as it did before this screen had one. Every hand-typed
  // name lands here too, which is right: nothing about the picker should alter
  // what typing already did.
  const trainerIsSelf = () => !trainerPicked || isSamePerson(trainerPicked, user);

  useEffect(() => {
    fetchData();
  }, [projectId]);

  // Autosave the in-progress manual entry to its per-worker draft. Debounced,
  // no server call; `status` omitted so an autosave never downgrades a record.
  useEffect(() => {
    if (loading || !showAddForm || !draftIdent) return undefined;
    const t = setTimeout(() => {
      writeDraft(
        draftKey({ projectId, logType: LOG_TYPE, date: draftIdent.date, workerId: draftIdent.workerId }),
        {
          data: {
            worker_id: draftIdent.workerId,
            worker_name: newName,
            worker_company: newCompany,
            worker_trade: newTrade,
            osha_number: newOsha,
            orientation_number: newOrientationNum,
            checklist: newChecklist,
            language_provided: 'en',
          },
          cp_signature: newCpSignature,
          cp_name: newCpName,
        },
      ).catch(() => {});
    }, 600);
    return () => clearTimeout(t);
  }, [
    loading, showAddForm, draftIdent, projectId, newName, newCompany, newTrade,
    newOsha, newOrientationNum, newChecklist, newCpSignature, newCpName,
  ]);

  /** `quiet`: the list stays on screen meanwhile, where he is in it. */
  const fetchData = async (how) => {
    if (how?.quiet !== true) setLoading(true);
    openedBy.current = asking();
    try {
      // Cache-first: paint the locally cached roster before touching the network,
      // so the gate screen is usable immediately and stays truthful offline.
      // WHAT WAITS TO BE SENT COMES FROM THE SEND QUEUE, not from that list: the
      // list goes with the session, the queue does not. The rows are put back in
      // it here, and everything below finds them as if it had never gone.
      const unsent = await unsentOrientations(projectId);
      if (unsent.length) await changeCachedList(projectId, (list) => withUnsent(list, unsent), openedBy.current);
      const cached = withUnsent(await readCachedList(projectId), unsent);
      // COLLAPSED HERE TOO. The offline path set the cached list raw, so a
      // CP with no signal saw the six uncollapsed rows and a header counting
      // documents — the exact bug, reachable by losing signal.
      if (cached.length > 0 && how?.quiet !== true) setOrientations(collapseChains(cached));
      const earlier = Object.fromEntries(cached.filter((o) => o._note).map((o) => [manOf(o), o._note]));
      setRefusals((was) => ({ ...earlier, ...was }));

      // Resume a manual entry that was interrupted (app quit / phone locked).
      if (!resumedRef.current) {
        resumedRef.current = true;
        const ptr = await readDraftPointer(projectId);
        if (ptr?.workerId) {
          setDraftIdent(ptr);
          const d = await readDraft(draftKey({
            projectId, logType: LOG_TYPE, date: ptr.date, workerId: ptr.workerId,
          }));
          const f = d?.data || {};
          if (f.worker_name || f.worker_company || f.worker_trade || f.osha_number
            || f.orientation_number || Object.keys(f.checklist || {}).length > 0) {
            setNewName(f.worker_name || '');
            setNewCompany(f.worker_company || '');
            setNewTrade(f.worker_trade || '');
            setNewOsha(f.osha_number || '');
            setNewOrientationNum(f.orientation_number || '');
            setNewChecklist(f.checklist || {});
            if (d?.cp_signature) setNewCpSignature(d.cp_signature);
            if (d?.cp_name) setNewCpName(d.cp_name);
            setShowAddForm(true);
          }
        }
      }

      // Get ALL orientation docs for this project (no date filter — these are
      // ongoing). Offline-aware: a failed refresh keeps the cache on screen and
      // says so, instead of the old `.catch(() => [])` blank roster.
      const queued = await getPendingKeys();
      const asked = nextStamp();
      const since = (then) => (o) => o._touched > then && o._touched <= nextStamp();
      const r = await settleFetch(() => logbooksAPI.getAllByProject(projectId, LOG_TYPE));
      setFetchState(r.status);
      if (r.status === 'ok') {
        const fromServer = collapseChains(Array.isArray(r.data) ? r.data : []);
        // THE LIST AS IT IS NOW, not as it was when the server was asked: he
        // works on while it answers. A row he changed since is newer than it.
        const read = nextStamp();
        const mine = withUnsent(await readCachedList(projectId), await unsentOrientations(projectId));
        const { waiting, notes } = await settleWaiting(
          projectId, fromServer, mine, new Set([...queued, ...await getPendingKeys()]), tFinalize);
        const landed = mine.filter((o) => !o._pending && since(asked)(o));
        const said = Object.fromEntries(mine.filter((o) => o._note).map((o) => [manOf(o), o._note]));
        Object.assign(said, notes);
        const merged = mergeWithPending(fromServer, [...waiting, ...landed]).map((o) => (
          { ...o, _note: isFiled(o) ? null : said[manOf(o)] || null }
        ));
        setRefusals((was) => ({ ...was, ...notes }));
        await changeList((now) => mergeWithPending(merged, now.filter(since(read))));
      }
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  /** One change to the list, on the screen and on the phone. See changeCachedList. */
  const changeList = async (change) => {
    setOrientations(change);
    await changeCachedList(projectId, change, openedBy.current);
  };
  /** The row of one man, changed. `_touched`: a read already on its way is older. */
  const onRow = (orientation, patch) => {
    const _touched = nextStamp();
    return (list) => list.map((o) => (sameRecord(o, orientation) ? { ...o, ...patch, _touched } : o));
  };
  const noNote = (orientation) => setRefusals(({ [manOf(orientation)]: _gone, ...rest }) => rest);

  // CP signs an existing orientation document — LOCAL FIRST, then best-effort push.
  //
  // FREEZE-ON-SIGN: subcontractor_orientation is an IMMEDIATE log, so THE
  // SIGNATURE IS THE FREEZE — signing finalizes THAT record in one action and it
  // is never reopened. There is no separate Finalize step, and the freeze must
  // hold with no signal (a first-day worker is oriented AT THE GATE), so it is
  // applied to the on-device draft whether or not the push lands. New
  // information later is a NEW orientation record; corrections go through the
  // amendment-as-child path.
  /**
   * Assign the missing trade, in place, on the row that is missing it.
   *
   * Written to the on-device draft FIRST so it survives with no signal, then
   * pushed best-effort as a plain draft update — this does NOT submit. The CP
   * signs afterwards, which is the action that files the record.
   */
  const handleAssignTrade = async () => {
    const a = assigningTrade;
    if (!a) return;
    const trade = String(a.value || '').trim();
    if (!trade) { setAssigningTrade(null); return; }
    const orientation = a.orientation;
    const nextData = { ...(orientation.data || {}), worker_trade: trade };
    const id = recordIdOf(orientation);
    const who = nextData.worker_name || 'Worker';
    const key = draftKeyOf(projectId, orientation);
    try {
      await setAsideOtherRecord(key, id);
      const before = await readDraft(key);
      const wasQueued = (await getPendingKeys()).includes(key);
      // Locked and not waiting: that signature is done with. It is not on this
      // card, which is open, or the office says so.
      if (isSignedDraft(before) && (wasQueued || !before.finalized)) {
        // The card is older than the draft. Read the list again, which shows it.
        toast.error('Trade not saved', `${who} is already signed.`);
        setAssigningTrade(null);
        await fetchData({ quiet: true });
        return;
      }
      const saved = await writeDraft(key, { data: nextData, status: 'draft' });
      if (saved && needsItsId(orientation)) await setDraftBackendId(key, id);
      if (saved) {
        // QUEUED BEFORE IT IS SENT, so a phone that is closed half way sends it
        // on the next start. What an earlier try was told is not about this one.
        await clearFinalizeError(key);
        await clearFinalizeError(id);
        await markPending(key);
        await changeCachedList(projectId, onRow(orientation, { data: nextData, _pending: true, _note: null }), openedBy.current);
      }
      const sent = await readDraft(key);

      let failed = null;
      if (id) {
        try {
          await logbooksAPI.update(id, { data: nextData, status: 'draft' });
        } catch (pushErr) {
          failed = pushErr;
          if (isRefusal(pushErr)) {
            if (saved && !sameDraft(await readDraft(key), sent)) {
              // He was signed meanwhile, with this trade. That goes by itself.
              setAssigningTrade(null);
              return;
            }
            // Not saved, and sending it again would not change that. Put the
            // draft back, say why, and show what the office has.
            if (saved && !wasQueued) await clearPending(key);
            if (saved && before) await writeDraft(key, { data: before.data, status: before.status });
            else if (saved) await discardUnsignedDraft(key);
            const why = whyRefused(tFinalize, finalizeErrorCode(pushErr), pushErr.response.status);
            const note = `The trade ${trade} was not saved. ${why}`;
            setRefusals((was) => ({ ...was, [manOf(orientation)]: note }));
            await changeCachedList(projectId, onRow(orientation, {
              data: orientation.data, _pending: !!orientation._pending, _note: note,
            }), openedBy.current);
            toast.error('Trade not saved', `${who}: ${why}`);
            setAssigningTrade(null);
            await fetchData({ quiet: true });
            return;
          }
          console.warn('Trade assignment deferred (will sync on reconnect):', pushErr?.message);
        }
      }
      const landed = !!id && !failed;
      // A session the office ended empties the queue (clearAuth), so it is asked.
      const kept = saved && (landed || (await getPendingKeys()).includes(key));
      if (!landed && !kept) {
        toast.error('Trade not saved', failed && !isOfflineError(failed)
          ? 'The office could not take it, and this phone could not keep it. Try again.'
          : 'There is no signal, and this phone could not keep it. Try again when you have a signal.');
        setAssigningTrade(null);
        return;
      }

      const waits = !landed || (saved && !(await takeOffQueue(key, sent)));
      await changeList(onRow(orientation, { data: nextData, _pending: waits, _note: null }));
      noNote(orientation);
      if (landed) {
        toast.success('Trade assigned', `${who} — ${trade}`);
      } else {
        if (failed && !isOfflineError(failed)) sendLater(failed);
        toast.success('Saved on this phone', `${who} — ${trade}. ${whenSent(failed)}`);
      }
    } catch (e) {
      toast.error('Could not save', 'The trade was not assigned. Try again.');
    }
    setAssigningTrade(null);
  };

  /** A submitted orientation must name the trade the worker was oriented to do. */
  const orientationTrade = (o) => String((o?.data || {}).worker_trade || '').trim();

  const handleSignExisting = async (orientation, cpSig, cpN) => {
    // PRE-FLIGHT. The server refuses this submit (SUBMIT_MISSING_TRADE), and
    // catching it here means the CP is not asked to sign a record that is about
    // to be rejected — and is offered the fix on the spot instead of a dead end.
    // The server check is still the real gate; this only saves a round trip.
    if (!orientationTrade(orientation)) {
      setAssigningTrade({ orientation, value: '' });
      toast.warning(
        'Trade required',
        `Assign a trade for ${(orientation.data || {}).worker_name || 'this worker'} before signing.`,
      );
      return;
    }
    // ── THE AGREEMENT TO SIGN ELECTRONICALLY ─────────────────────────────
    // BB 2024-007 sec V.5. One consent per person, keyed on his account and
    // not on this log — if he agreed on any other screen, this never asks.
    //
    // AFTER the trade pre-flight, so he is not asked about consent on a submit
    // the server was about to refuse anyway, and BEFORE the local write below,
    // which is the point the signature becomes durable. handleSign delegates
    // here, so both signing entry points are covered by this one line.
    if (!(await consent.ensure())) return;

    const id = recordIdOf(orientation);
    const key = draftKeyOf(projectId, orientation);
    try {
      // 1. The signature is durable on device before any network is attempted
      //    — if the write landed. writeDraft returns false and never throws,
      //    and this call used to discard that, so step 4 froze the record and
      //    step 5 said "Signed & locked on this device" whether or not the
      //    device held anything.
      await setAsideOtherRecord(key, id);
      const before = await readDraft(key);
      const wasQueued = (await getPendingKeys()).includes(key);
      let localSaved = false;
      try {
        localSaved = await writeDraft(key, {
          data: orientation.data || {},
          cp_signature: cpSig,
          cp_name: cpN,
          status: 'submitted',
        });
        if (localSaved && needsItsId(orientation)) await setDraftBackendId(key, id);
      } catch (_e) {
        // A THROW IS A FALSE — see the note at the same guard in hot_work.
        localSaved = false;
      }

      // 2. QUEUED BEFORE IT IS SENT, and kept in the list on the phone as
      //    signed and waiting, so a phone that is closed half way sends it on
      //    the next start. All of it is taken back below if the answer is no.
      //    What an earlier try was told (a trade refused) is not about this one.
      const signed = { cp_signature: cpSig, cp_name: cpN, status: 'submitted', _note: null };
      if (localSaved) {
        await clearFinalizeError(key);
        if (id) await clearFinalizeError(id);
        await markPending(key);
        await changeCachedList(projectId, onRow(orientation, { ...signed, _pending: true }), openedBy.current);
      }
      const sent = await readDraft(key);
      // HE IS TOLD "NOT SUBMITTED", SO IT IS NOT. The draft, the queue and the
      // card go back to what they were: a trade that was waiting still waits,
      // and no signature goes out later behind his back.
      const takeBack = async () => {
        if (!sameDraft(await readDraft(key), sent)) return; // written to since: that one counts
        await writeDraft(key, before || {
          data: orientation.data || {}, cp_signature: null, cp_name: null,
          status: 'draft',
        });
        if (localSaved && !wasQueued) await clearPending(key);
        const { cp_signature, cp_name, status, _pending } = orientation;
        await changeCachedList(projectId, onRow(orientation, { cp_signature, cp_name, status, _pending }), openedBy.current);
      };

      // 3. Best-effort push. A record created offline has no server id yet, so
      //    there is nothing to update — it stays pending and the Phase B
      //    reconnect flush replays the draft.
      let landed = false;
      let failed = null;
      if (id) {
        try {
          await logbooksAPI.update(id, {
            // He signs what he sees, and that is what is filed: a trade still
            // waiting on this phone goes with it, and one typed on another
            // phone since is not put under his name.
            data: orientation.data || {},
            cp_signature: cpSig,
            cp_name: cpN,
            status: 'submitted',
          });
          landed = true;
        } catch (pushErr) {
          // THREE OUTCOMES, NOT TWO — the same split daily_jobsite makes on
          // finalize. Treating a REFUSAL as "deferred" would freeze the record
          // below and tell the CP it was signed, while the server keeps saying
          // no and the drain has nothing queued that would ever fix it.
          // "Not now" (isNotNow) is no refusal: it waits, as with no signal.
          failed = pushErr;
          const offline = isOfflineError(pushErr);
          const status = pushErr?.response?.status;
          if (isRefusal(pushErr)) {
            const code = finalizeErrorCode(pushErr);
            const who = pushErr?.response?.data?.detail?.worker_name
              || (orientation.data || {}).worker_name || 'this worker';
            // Nothing was submitted, nothing is frozen, and the draft stays a
            // draft so it can still be fixed.
            await takeBack();
            if (code === 'SUBMIT_MISSING_TRADE') {
              setAssigningTrade({ orientation, value: '' });
              toast.error('Trade required', `${who} has no trade assigned. Assign one, then sign.`);
            } else {
              toast.error('Not submitted', whyRefused(tFinalize, code, status));
              await fetchData({ quiet: true });
            }
            return;   // NOT frozen, NOT announced as signed
          }
          if (!offline && !isNotNow(pushErr)) {
            // 5xx — the server failed rather than judged. Retryable; nothing is
            // frozen and nothing claims success.
            await takeBack();
            console.warn('Orientation push FAILED server-side:', status);
            toast.error('Not submitted', 'The server could not be reached properly. Try again.');
            return;
          }
          console.warn('Orientation signature push deferred (will sync on reconnect):', pushErr?.message);
        }
      }

      // NEITHER COPY EXISTS. The push did not land and the device did not store
      // the signature, so nothing is queued — the drain reads the DRAFT, not the
      // cached list, and a queued key with no draft is cleared as `no-draft`.
      // Returning here is what stops the freeze and the success toast below; the
      // card was never shown signed, so it stays signable rather than locked over
      // a record that does not exist.
      //
      // A session the office ended (a real 401) empties the queue and its drafts
      // with it (clearAuth), so the queue is asked and not assumed.
      const kept = localSaved && (landed || (await getPendingKeys()).includes(key));
      if (!landed && !kept) {
        console.warn('Orientation signature push deferred but the LOCAL SAVE FAILED; not queued.');
        // A BANNER TOO. The per-worker key IS the handle here: with no server
        // id there is nothing else to record against, and LogbookLockBar
        // already reads `logId || draftKey` for exactly this case.
        await recordFinalizeError(id || key, 'LOCAL_SAVE_FAILED', key, 'local');
        toast.error(
          'Not signed — nothing was saved',
          'This device could not store the signature, and it did not reach the server either. Nothing was filed and nothing is queued to retry. Free up space on the device, then sign again.',
        );
        return;
      }

      if (landed) {
        await setDraftBackendId(key, id);
        await takeOffQueue(key, sent, id);
        // The push landed: take down any banner from an earlier offline sign.
        await clearFinalizeError(key);
        if (id) await clearFinalizeError(id);
      } else {
        if (failed && !isOfflineError(failed)) sendLater(failed);
        // ON THIS DEVICE ONLY — this worker's orientation is signed here and
        // queued, and the card's _pending flag says so while this screen is
        // open. The banner is what survives him leaving it.
        await recordFinalizeError(id || key, 'NOT_ON_SERVER', key, 'unsynced');
      }

      // 4. THE SIGNATURE IS THE FREEZE. Applied after the draft write and after
      //    the push attempt — success OR failure — so a gate-side sign in a dead
      //    zone is locked on device immediately, not only once it syncs. The
      //    row flips to is_locked so the card re-renders read-only (its sign
      //    panel disappears) and LogbookLockBar shows the amend path.
      const froze = await freezeIfImmediate(key, LOG_TYPE);
      await changeList(onRow(orientation, {
        ...signed, _pending: !landed, ...(froze ? { is_locked: true } : {}),
      }));
      noNote(orientation);

      // ── "AN OFFLINE SIGN IS AUDITED WHEN IT SYNCS" — IT NOW IS ────────────
      //
      // This comment used to say that as a statement of fact and it was FALSE
      // for as long as it stood. draftSync pushed the drained orientation with
      // its signature and its `submitted` status and wrote NO ledger event,
      // ever; nothing failed, so nothing was reported, and the signature was
      // filed with no audit row. Thirty-three signatures on the live project
      // are in that state.
      //
      // It is true now, and NOT because of anything on this line. The server
      // DERIVES the row from the accepted document
      // (ensure_signature_ledger_row, called at /finalize, which the drain's
      // applyRemoteFreeze reaches for every locally-finalized draft — which is
      // every signed one). A row derived from the document cannot be lost
      // separately from the document; a queue on this device could.
      //
      // THIS CALL STILL MATTERS AND IS NOT REDUNDANT. It is the only writer
      // that can record the SIGNING device and the SIGNING IP. The derived row
      // marks both as not-recorded, because at derivation time the only ones
      // available belong to whatever had signal later.
      //
      // The `if (landed)` guard therefore stays exactly as it is: with no
      // server id there is nothing to post against, and the durable half is
      // now server-side rather than missing.
      // recordSignatureEvent imported at top level
      if (landed) {
        recordSignatureEvent({
          documentType: 'logbook', documentId: id, eventType: 'cp_sign',
          signerName: cpN, signerRole: user?.role || 'cp',
          signatureData: cpSig,
          contentSnapshot: {
            log_type: LOG_TYPE,
            worker_name: orientation.data?.worker_name,
            worker_company: orientation.data?.worker_company,
            language_provided: orientation.data?.language_provided || 'en',
            project_id: orientation.project_id || projectId,
          },
          user,
        }).catch(e => console.warn('Signature audit failed (non-blocking):', e?.message));
      }

      const who = orientation.data?.worker_name || 'worker';
      if (landed) {
        toast.success(
          'Signed & locked',
          `Orientation for ${who} is signed and locked. Corrections require an amendment.`,
        );
      } else {
        toast.success(
          'Signed & locked on this device',
          !failed || isOfflineError(failed)
            ? `Orientation for ${who} is signed and locked on this device — it syncs when you reconnect.`
            : `Orientation for ${who} is signed and locked on this device. ${whenSent(failed)}`,
        );
      }
    } catch (e) {
      console.error(e);
      toast.error('Error', 'Could not save signature');
    }
  };

  /**
   * Open the manual-entry form, minting the identity the draft is keyed by.
   *
   * Per-worker dedup key for the orientation upsert. A manual entry has no
   * real worker_id (no NFC registration), so mint a stable, non-null one:
   * the server keys the (project, log_type, date) upsert on data.worker_id
   * for orientations, and a null/omitted id is rejected 400 (a null would
   * collide every manual entry onto one row). Unique per entry so two
   * manual entries never overwrite each other — and it doubles as the
   * draftKey discriminator, so each worker gets an independent draft.
   */
  const openAddForm = async () => {
    if (!draftIdent) {
      const ident = {
        workerId: `manual_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`,
        date: todayISO(),
      };
      setDraftIdent(ident);
      await writeDraftPointer(projectId, ident);
    }
    setShowAddForm(true);
  };

  // Create a brand new manual orientation — LOCAL FIRST, then best-effort push.
  //
  // FREEZE-ON-SIGN also applies at creation: a record created WITH a CP
  // signature ('submitted') is signed, so it is frozen in the same action.
  // Created WITHOUT one it is a plain draft and stays open until someone signs
  // it from its card. Creating a SECOND orientation for the same worker on the
  // same day is a NEW DISCRETE RECORD (its own minted workerId, its own draft)
  // and is deliberately never blocked — that is the correct path for new
  // information later in the day.
  const handleCreateNew = async () => {
    // FIRST LINE, BEFORE THE VALIDATION RETURNS. The guard used to sit below
    // them, so a double-tap raced through validation twice before anything was
    // set. Claiming the handler is now the first thing it does, and the
    // validation return releases the claim on its way out.
    if (savingRef.current) return;
    savingRef.current = true;
    setSaving(true);
    if (!newName.trim() || !newCompany.trim()) {
      toast.warning('Required', 'Worker name and company are required');
      savingRef.current = false;
      setSaving(false);
      return;
    }
    // Signed and without a trade is never filed: say so before he is told it is.
    if (isAffirmedSignature(newCpSignature) && !newTrade.trim()) {
      toast.warning('Trade required', `Add the trade for ${newName.trim()}, then sign.`);
      savingRef.current = false;
      setSaving(false);
      return;
    }
    const ident = draftIdent || {
      workerId: `manual_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`,
      date: todayISO(),
    };
    const key = draftKey({ projectId, logType: LOG_TYPE, date: ident.date, workerId: ident.workerId });
    const status = isAffirmedSignature(newCpSignature) ? 'submitted' : 'draft';
    const data = {
      worker_id: ident.workerId,
      worker_name: newName.trim(),
      worker_company: newCompany.trim(),
      worker_trade: newTrade.trim(),
      osha_number: newOsha.trim(),
      orientation_number: newOrientationNum.trim(),
      checklist: newChecklist,
      completed_at: new Date().toISOString(),
      worker_signature: null,
      language_provided: 'en',
    };
    try {
      // 1. The orientation is durable on device before any network is attempted
      //    — this is what makes a gate-side orientation possible with no signal.
      //    Same caveat as the sign path: writeDraft returns false and never
      //    throws. The offline branch below announces "Signed & locked on this
      //    device", and this result is the only thing that makes it true.
      let localSaved = false;
      try {
        localSaved = await writeDraft(key, { data, cp_signature: newCpSignature, cp_name: newCpName, status });
      } catch (_e) {
        // A THROW IS A FALSE — see the note at the same guard in hot_work.
        localSaved = false;
      }

      const localRecord = {
        _local_id: ident.workerId,
        project_id: projectId,
        log_type: LOG_TYPE,
        date: ident.date,
        data,
        cp_signature: newCpSignature,
        cp_name: newCpName,
        status,
        _pending: true,
        _touched: nextStamp(),
      };
      const isIt = (o) => o._local_id === ident.workerId || workerIdOf(o) === ident.workerId;
      const without = (list) => list.filter((o) => !isIt(o));
      await changeList((list) => [localRecord, ...without(list)]);

      // 2. Best-effort push; on failure the key goes in the pending-push list
      //    for the Phase B reconnect flush and the card stays flagged.
      try {
        const created = await logbooksAPI.create({
          project_id: projectId,
          log_type: LOG_TYPE,
          date: ident.date,
          cp_signature: newCpSignature,
          cp_name: newCpName,
          status,
          data,
        });
        await setDraftBackendId(key, created.id || created._id);
        await clearPending(key);
        const _touched = nextStamp();
        await changeList((list) => list.map((o) => (isIt(o) ? { ...created, _pending: false, _touched } : o)));
        if (status === 'submitted') {
          toast.success('Signed & locked', 'Orientation signed and locked. Corrections require an amendment.');
        } else {
          toast.success('Created', 'Orientation record added');
        }
      } catch (pushErr) {
        // REFUSED, NOT DELAYED. Nothing is filed, queued or locked, and the form
        // stays open with everything he typed.
        if (isRefusal(pushErr)) {
          await writeDraft(key, { status: 'draft' });
          await changeList(without);
          toast.error('Not saved', whyRefused(tFinalize, finalizeErrorCode(pushErr), pushErr.response.status));
          return;
        }
        // NEITHER COPY EXISTS. The optimistic row went into the list above, but
        // the reconnect drain reads the DRAFT store and nothing else — so with
        // no draft that row would sit there looking filed, unsyncable, and (once
        // frozen) not even signable. It is rolled back rather than left: the
        // entries are not lost, because the add form is still standing with them
        // in it (this return skips the reset below), and that is now the only
        // copy. Nothing is queued and nothing is frozen.
        if (!localSaved) {
          console.warn('Orientation push deferred but the LOCAL SAVE FAILED; not queued.');
          await recordFinalizeError(key, 'LOCAL_SAVE_FAILED', key, 'local');
          await changeList(without);
          toast.error(
            'Not saved — nothing was filed',
            'This device could not store the orientation, and it did not reach the server either. Nothing was filed and nothing is queued to retry. Free up space on the device, then add it again.',
          );
          return;
        }
        await markPending(key);
        if (!isOfflineError(pushErr)) sendLater(pushErr);
        console.warn('Orientation push deferred (will sync on reconnect):', pushErr?.message);
        // ON THIS DEVICE ONLY, on the CREATE path as well. Both success toasts
        // below say "on this device" and then leave; this is what is still
        // there when he comes back to the worker's card. Recorded against the
        // key: an offline create has no server id yet.
        await recordFinalizeError(key, 'NOT_ON_SERVER', key, 'unsynced');
        if (status === 'submitted') {
          toast.success(
            'Signed & locked on this device',
            'Orientation signed and locked on this device — it syncs when you reconnect.',
          );
        } else {
          toast.success('Saved on this device', 'Orientation recorded — it syncs when you reconnect');
        }
      }

      // Signed at creation => frozen at creation. Runs AFTER the push branch so
      // the success path's setDraftBackendId still lands (writeDraft no-ops once
      // the draft is finalized), and it runs on the failure path too so an
      // offline gate-side orientation is locked on device right away. An unsigned
      // draft is NOT frozen — it is still open for a signature from its card.
      if (status === 'submitted') {
        const froze = await freezeIfImmediate(key, LOG_TYPE);
        if (froze) {
          const _touched = nextStamp();
          await changeList((list) => list.map((o) => (isIt(o) ? { ...o, is_locked: true, _touched } : o)));
        }
      }

      // Reset form and retire the in-progress draft pointer
      setNewName('');
      setNewCompany('');
      setNewTrade('');
      setNewOsha('');
      setNewOrientationNum('');
      setNewChecklist({});
      setShowAddForm(false);
      setDraftIdent(null);
      await writeDraftPointer(projectId, null);
      // THE PROFILE IS THE FILER'S, NOT THE TRAINER'S — see trainerIsSelf.
      if (trainerIsSelf()) {
        await autoSave(newCpName, newCpSignature).catch(() => {});
      }
      // trainerUserId IS DELIBERATELY NOT CLEARED HERE, and the form reset
      // above is exactly why. `newCpName` lives in useCpProfile, not in this
      // form, so it SURVIVES the reset and stands in the pad for the next
      // orientation — as it always has. trainerUserId is the statement of
      // whose name that is, so clearing one without the other would leave a
      // picked trainer's name on screen described as the filer's own, and the
      // next save would write that name into the filer's profile. The two move
      // together or not at all.
    } catch (e) {
      console.error(e);
      toast.error('Error', 'Could not create orientation');
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  };

  const toggleNewChecklistItem = (key) => {
    setNewChecklist(prev => ({ ...prev, [key]: !prev[key] }));
  };

  const getChecklistCompletion = (checklist) => {
    const keys = checklistSectionsFor(checklist).flatMap((sec) => sec.items.map((i) => i.key));
    if (!checklist) return { checked: 0, total: keys.length };
    const checked = keys.filter((k) => checkedOf(checklist[k])).length;
    return { checked, total: keys.length };
  };

  if (loading) {
    return (
      <AnimatedBackground>
        <SafeAreaView style={styles.container} edges={['top']}>
          <View style={styles.loadingCenter}>
            <ActivityIndicator size="large" color={colors.text.primary} />
          </View>
        </SafeAreaView>
      </AnimatedBackground>
    );
  }

  return (
    <AnimatedBackground>
      <SafeAreaView style={styles.container} edges={['top']}>

        <View style={styles.header}>
          <View style={styles.headerLeft}>
            <GlassButton
              variant="icon"
              icon={<ArrowLeft size={20} strokeWidth={1.5} color={colors.text.primary} />}
              onPress={() => router.push('/logbooks')}
            />
            <View>
              <Text style={styles.headerTitle}>Subcontractor Safety Orientation</Text>
              <Text style={styles.headerSub}>
                {orientations.length} worker{orientations.length !== 1 ? 's' : ''} on record
              </Text>
            </View>
          </View>
        </View>

        <ScrollView
          style={styles.scrollView}
          contentContainerStyle={styles.scrollContent}
          showsVerticalScrollIndicator={false}
        >

          {/* The roster refresh failed. Say so — and say whether what is on
              screen is a saved copy. An empty list here must never be presented
              as "nobody has been oriented". */}
          {fetchState !== 'ok' && (
            <OfflineNotice
              mode={fetchState}
              cachedCount={orientations.length}
              detail={fetchState === 'offline' && orientations.length === 0
                ? 'No saved orientations on this device yet. You can still record a new one below — it syncs when you reconnect.'
                : undefined}
            />
          )}

          {/* Add new button */}
          {!readOnly && (
            <GlassButton
              title="+ Add Manual Orientation"
              icon={<Plus size={16} strokeWidth={1.5} color={colors.text.primary} />}
              onPress={() => (showAddForm ? setShowAddForm(false) : openAddForm())}
              style={styles.addBtn}
            />
          )}

          {/* Manual add form */}
          {!readOnly && showAddForm && (
            <GlassCard style={styles.addForm}>
              <Text style={styles.sectionTitle}>New Orientation Record</Text>

              {[
                { label: 'Worker Full Name *', value: newName, setter: setNewName },
                { label: 'Company *', value: newCompany, setter: setNewCompany },
                { label: 'Trade', value: newTrade, setter: setNewTrade },
                { label: 'OSHA Card #', value: newOsha, setter: setNewOsha },
                { label: 'Orientation # (optional)', value: newOrientationNum, setter: setNewOrientationNum },
              ].map((f) => (
                <View key={f.label} style={styles.fieldRow}>
                  <Text style={styles.fieldLabel}>{f.label}</Text>
                  <TextInput
                    style={styles.fieldInput}
                    value={f.value}
                    onChangeText={f.setter}
                    placeholder="—"
                    placeholderTextColor={colors.text.subtle}
                    autoCapitalize="words"
                  />
                </View>
              ))}

              {/* Checklist */}
              <Text style={[styles.sectionTitle, { marginTop: spacing.md }]}>
                Safety Topics Reviewed
              </Text>
              {ORIENTATION_SECTIONS.map((section) => (
                <View key={section.section} style={styles.sectionBlock}>
                  <Text style={styles.sectionLabel}>{section.section}</Text>
                  {section.items.map((item) => (
                    <Pressable
                      key={item.key}
                      onPress={() => toggleNewChecklistItem(item.key)}
                      style={styles.checkRow}
                    >
                      <View style={[
                        styles.checkbox,
                        newChecklist[item.key] && styles.checkboxActive,
                      ]}>
                        {newChecklist[item.key] && (
                          <CheckCircle size={14} strokeWidth={2} color={semantic.verified} />
                        )}
                      </View>
                      <Text style={[
                        styles.checkLabel,
                        newChecklist[item.key] && styles.checkLabelActive,
                      ]}>
                        {item.label}
                      </Text>
                    </Pressable>
                  ))}
                </View>
              ))}

              {/* CP signature */}
              <Text style={[styles.sectionTitle, { marginTop: spacing.md }]}>CP Signature</Text>
              {newCpSignature && (
                <View style={styles.autoSignBadge}>
                  <CheckCircle size={14} strokeWidth={1.5} color={semantic.verified} />
                  <Text style={styles.autoSignText}>Auto-filled from your saved profile</Text>
                </View>
              )}
              {/* WHO DELIVERED THE ORIENTATION. A pick by default; free text
                  one tap further in, inside the picker. */}
              {trainerPickerOpen ? (
                <CompetentPersonPicker
                  onSelect={pickTrainer}
                  onManual={enterTrainerByHand}
                  onCancel={() => setTrainerPickerOpen(false)}
                />
              ) : (
                <GlassButton
                  title={newCpName
                    ? `Trainer: ${newCpName} — change`
                    : 'Choose who delivered this orientation'}
                  icon={<User size={14} strokeWidth={1.5} color={colors.text.primary} />}
                  onPress={() => setTrainerPickerOpen(true)}
                  style={styles.trainerBtn}
                />
              )}

              <SignaturePad
                title="Competent Person Signature"
                signerName={newCpName}
                onNameChange={setNewCpName}
                existingSignature={newCpSignature}
                onSignatureCapture={setNewCpSignature}
                // The name box opens ONLY on the picker's explicit second tap.
                // Left open, free text would be at zero taps and the pick at
                // one, which is the wrong way round and is how "2" was filed
                // 25 times as a competent person's name.
                nameLocked={!trainerManual}
              />

              <View style={styles.formActions}>
                <GlassButton
                  title="Cancel"
                  onPress={() => setShowAddForm(false)}
                  style={styles.cancelBtn}
                />
                {/* `disabled` EXPLICITLY, not left to `loading`. GlassButton
                    happens to pass `disabled || loading` down to the Pressable
                    today, so the loading prop disables it as a side effect —
                    but that is GlassButton's internal choice and nothing here
                    depends on it on purpose. This says what it means, and it
                    keeps meaning it if the spinner ever moves. */}
                <GlassButton
                  title={saving ? 'Saving...' : 'Save Orientation'}
                  onPress={handleCreateNew}
                  loading={saving}
                  disabled={saving}
                  style={styles.saveBtn}
                />
              </View>
            </GlassCard>
          )}

          {/* Existing orientation cards. The "none yet" card is only honest when
              the server actually answered — otherwise the notice above stands in. */}
          {orientations.length === 0 ? (
            fetchState === 'ok' ? (
              <GlassCard style={styles.emptyCard}>
                <ShieldCheck size={40} strokeWidth={1} color={colors.text.subtle} />
                <Text style={styles.emptyTitle}>No orientations yet</Text>
                <Text style={styles.emptySubtitle}>
                  Orientations are automatically created when workers register via NFC.
                  You can also add one manually above.
                </Text>
              </GlassCard>
            ) : null
          ) : (
            <>
              <Text style={styles.listLabel}>ORIENTATION RECORDS</Text>
              {orientations.map((orient, index) => {
                const d = orient.data || {};
                const isExpanded = expandedIndex === index;
                const isSigned = orient.status === 'submitted' && orient.cp_signature;
                const isLocked = !!orient.is_locked;
                const { checked, total } = getChecklistCompletion(d.checklist);

                return (
                  <GlassCard key={orient._id || orient.id || orient._local_id || index} style={styles.orientCard}>

                    {/* Card header — always visible */}
                    <Pressable
                      style={styles.orientHeader}
                      onPress={() => setExpandedIndex(isExpanded ? null : index)}
                    >
                      <View style={styles.orientAvatar}>
                        <User size={18} strokeWidth={1.5} color={colors.text.secondary} />
                      </View>
                      <View style={styles.orientInfo}>
                        <Text style={styles.orientName}>{d.worker_name || 'Unknown Worker'}</Text>
                        <Text style={styles.orientMeta}>
                          {d.worker_company || '—'}
                          {d.worker_trade ? ` · ${d.worker_trade}` : ''}
                        </Text>
                        <Text style={styles.orientDate}>
                          {d.completed_at
                            ? new Date(d.completed_at).toLocaleDateString('en-US', {
                                month: 'short', day: 'numeric', year: 'numeric',
                              })
                            : orient.date}
                        </Text>
                        {/* THE DOCUMENT HAS A HISTORY, AND THE HEAD LOOKS LIKE
                            AN ORIGINAL WITHOUT THIS. A reader cannot tell an
                            amended record from a first draft, which is how six
                            rows read as six duplicates. The count is documents
                            in the chain, so a record corrected four times is
                            five links. */}
                        {orient._chain_length > 1 && (
                          <Text style={styles.orientDate}>
                            {`Corrected ${orient._chain_length - 1} time`}
                            {orient._chain_length - 1 === 1 ? '' : 's'}
                          </Text>
                        )}
                        {/* AN OPEN CORRECTION IS NOT THE RECORD YET, and the row
                            must not imply it is. The card shows the last SIGNED
                            link — that is what stands — and says plainly that
                            something unsigned is waiting. */}
                        {(orient._open_corrections || []).length === 1 && (
                          <Text style={styles.orientDate}>
                            Correction open — not signed yet
                          </Text>
                        )}
                        {/* THE FORK, SHOWN AS A FORK. Two unsigned children of
                            one parent are two competing claims about what the
                            record should say, and neither is the record while
                            both are unsigned. Picking one to display would be
                            choosing a winner silently — so both are counted and
                            the consequence of signing is stated, because
                            "supersedes the other" is the part he cannot work
                            out from the screen. */}
                        {(orient._open_corrections || []).length > 1 && (
                          <Text style={styles.orientDate}>
                            {`${orient._open_corrections.length} competing corrections open — `}
                            signing either supersedes the other
                          </Text>
                        )}
                        {refusals[manOf(orient)] && (
                          <Text style={styles.refusedText}>{refusals[manOf(orient)]}</Text>
                        )}
                        {orient._pending && (
                          <View style={styles.pendingRow}>
                            <CloudOff size={11} strokeWidth={1.8} color={semantic.attention} />
                            <Text style={styles.pendingText}>Saved on this device — syncs when you reconnect</Text>
                          </View>
                        )}
                      </View>
                      <View style={styles.orientRight}>
                        <View style={[styles.statusBadge, isSigned ? styles.statusSigned : styles.statusPending]}>
                          {isSigned
                            ? <CheckCircle size={12} strokeWidth={2} color={semantic.verified} />
                            : null}
                          <Text style={[styles.statusText, isSigned ? styles.statusTextSigned : [styles.statusTextPending, { color: semantic.attention }]]}>
                            {isSigned ? 'Signed' : 'Needs CP sig'}
                          </Text>
                        </View>
                        {isExpanded
                          ? <ChevronUp size={16} strokeWidth={1.5} color={colors.text.muted} />
                          : <ChevronDown size={16} strokeWidth={1.5} color={colors.text.muted} />}
                      </View>
                    </Pressable>

                    {/* Expanded detail */}
                    {isExpanded && (
                      <View style={styles.orientDetail}>
                        <View style={styles.orientDetailDivider} />

                        {/* Worker details */}
                        <View style={styles.detailGrid}>
                          {[
                            { label: 'OSHA #', value: d.osha_number },
                            { label: 'Orientation #', value: d.orientation_number },
                          ].filter(f => f.value).map((f) => (
                            <View key={f.label} style={styles.detailRow}>
                              <Text style={styles.detailLabel}>{f.label}</Text>
                              <Text style={styles.detailValue}>{f.value}</Text>
                            </View>
                          ))}
                        </View>

                        {/* Language provided badge */}
                        {d.language_provided && (
                          <View style={{
                            flexDirection: 'row', alignItems: 'center', gap: 4,
                            marginTop: spacing.xs, marginBottom: spacing.sm,
                            paddingHorizontal: spacing.sm, paddingVertical: 3,
                            backgroundColor: withAlpha(colors.primary, 0.1),
                            borderRadius: borderRadius.full,
                            borderWidth: 1, borderColor: withAlpha(colors.primary, 0.2),
                            alignSelf: 'flex-start',
                          }}>
                            <Text style={{ fontSize: 11, fontWeight: '600', color: colors.primary }}>
                              🌐 Orientation in: {d.language_provided === 'es' ? 'Español' : 'English'}
                            </Text>
                          </View>
                        )}

                        {/* Checklist summary */}
                        <View style={styles.checklistSummary}>
                          <Text style={styles.checklistSummaryLabel}>
                            Checklist: {checked}/{total} items reviewed
                          </Text>
                          <View style={styles.checklistBar}>
                            <View style={[
                              styles.checklistBarFill,
                              { width: `${Math.round((checked / total) * 100)}%` },
                            ]} />
                          </View>
                        </View>

                        {/* Show all checklist items */}
                        {checklistSectionsFor(d.checklist).map((section) => (
                          <View key={section.section} style={styles.sectionBlock}>
                            <Text style={styles.sectionLabel}>{section.section}</Text>
                            {section.items.map((item) => {
                              const isChecked = d.checklist ? checkedOf(d.checklist[item.key]) : false;
                              return (
                                <View key={item.key} style={styles.readonlyCheckRow}>
                                  <View style={[styles.checkbox, isChecked && styles.checkboxActive]}>
                                    {isChecked && <CheckCircle size={12} strokeWidth={2} color={semantic.verified} />}
                                  </View>
                                  <Text style={[styles.checkLabel, isChecked && styles.checkLabelActive]}>
                                    {item.label}
                                  </Text>
                                </View>
                              );
                            })}
                          </View>
                        ))}

                        {/* CP signature — add if not yet signed AND not finalized.
                            A finalized (is_locked) row must never be re-signable. */}
                        {/* NO TRADE, NO SUBMIT. Stated on the row itself, with
                            the fix beside it — a refusal the CP meets only
                            after signing, on a screen listing a dozen workers,
                            names nobody and offers nothing. */}
                        {!readOnly && !isSigned && !isLocked && !String(d.worker_trade || '').trim() && (
                          <View style={styles.tradeMissingBox}>
                            <Text style={styles.tradeMissingTitle}>No trade assigned</Text>
                            <Text style={styles.tradeMissingText}>
                              This orientation cannot be signed until {d.worker_name || 'this worker'} has a trade.
                            </Text>
                            <Pressable
                              style={styles.tradeAssignBtn}
                              accessibilityRole="button"
                              onPress={() => setAssigningTrade({ orientation: orient, value: '' })}
                            >
                              <Text style={styles.tradeAssignBtnText}>Assign trade</Text>
                            </Pressable>
                          </View>
                        )}

                        {!readOnly && !isSigned && !isLocked && (
                          <OrientationSignaturePanel
                          onSign={(sig, name) => handleSignExisting(orient, sig, name)}
                          />
                        )}

                        {isSigned && (
                          <View style={styles.signedBanner}>
                            <CheckCircle size={16} strokeWidth={1.5} color={semantic.verified} />
                            <Text style={styles.signedBannerText}>
                              Signed by {orient.cp_name}
                            </Text>
                          </View>
                        )}

                        {/* Per-card lock / amend. An orientation is an IMMEDIATE
                            log: signing already froze this row, so Finalize is
                            never offered (canFinalize false, and logType makes
                            the bar hide it regardless). A locked row shows the
                            read-only banner + Amend (which mints a new child row).

                            SIGNED COUNTS AS CLOSED, WHICH `is_locked` ALONE DOES
                            NOT SAY. Nine filed orientations carry a status of
                            `submitted` and a cp_signature but no `is_locked`
                            key -- they were signed before the finalize endpoint
                            existed, and nothing retro-locks an immediate type.
                            On those rows this bar rendered as OPEN: no filed
                            banner and, worse, NO AMEND BUTTON, so the one legal
                            way to correct a filed orientation was missing from
                            exactly the records most likely to need it.

                            `isSigned` is the same pair the shared rule asks
                            (`status === 'submitted'` plus a signature); the
                            sign panel above already gates on it, and this line
                            did not. Not `isOpenForEditing` here, deliberately:
                            that rule would also close a SUBMITTED row with no
                            signature, and the panel directly above still offers
                            to sign one. Which of those two is right is a
                            question about a filed record, and it is open. */}
                        <LogbookLockBar
                          locked={isLocked || !!isSigned}
                          logId={orient.id || orient._id}
                          canFinalize={false}
                          logType={LOG_TYPE}
                          onFinalized={fetchData}
                          onAmended={fetchData}
                        />
                      </View>
                    )}

                  </GlassCard>
                );
              })}
            </>
          )}
        </ScrollView>
      </SafeAreaView>

      {/* Assign the missing trade without leaving the screen. */}
      <Modal
        visible={!!assigningTrade}
        transparent
        animationType="fade"
        onRequestClose={() => setAssigningTrade(null)}
      >
        <View style={styles.tradeModalOverlay}>
          <GlassCard style={styles.tradeModalCard}>
            <Text style={styles.sectionTitle}>Assign a trade</Text>
            <Text style={styles.tradeMissingText}>
              {(assigningTrade?.orientation?.data || {}).worker_name || 'This worker'}
              {' — the orientation cannot be signed without one.'}
            </Text>
            <TextInput
              style={styles.fieldInput}
              value={assigningTrade?.value || ''}
              onChangeText={(v) => setAssigningTrade((prev) => ({ ...prev, value: v }))}
              placeholder="Trade"
              placeholderTextColor={colors.text.subtle}
              autoCapitalize="words"
              autoFocus
            />
            <View style={styles.tradeModalActions}>
              <GlassButton title="Cancel" onPress={() => setAssigningTrade(null)} />
              <GlassButton title="Assign" onPress={handleAssignTrade} />
            </View>
          </GlassCard>
        </View>
      </Modal>
    </AnimatedBackground>
  );
}

/**
 * Inline signature panel for adding CP sig to an existing orientation.
 * Separate component so each card can have its own signature state.
 *
 * THE SECOND WAY cp_name IS SET ON THIS SCREEN, and it gets the same picker.
 * Leaving it as free text would have left the defect class alive on the very
 * screen being fixed: this panel writes the same top-level `cp_name` — the
 * same §3301.2 trainer attestation — onto the same document, and it FREEZES
 * the record while doing it.
 */
function OrientationSignaturePanel({ onSign }) {
  const { colors, isDark } = useTheme();
  const s = buildStyles(colors, isDark);
  const { user } = useAuth();
  const { cpName, setCpName, cpSignature, setCpSignature, profileLoaded, autoSave: innerAutoSave } = useCpProfile();
  const tFinalize = useT('finalize');
  const hintKey = affirmationHintKey(cpSignature, profileLoaded);
  const [saving, setSaving] = useState(false);
  // Same three pieces as the create form above, for the same reasons.
  const [pickerOpen, setPickerOpen] = useState(false);
  const [manual, setManual] = useState(false);
  const [picked, setPicked] = useState(null);
  // Same synchronous guard as handleCreateNew, and it matters MORE here.
  // This panel FREEZES the record — the signature is the freeze for an
  // IMMEDIATE type — so a second entry is not a duplicate draft, it is a
  // second finalize against something already locked.
  const savingRef = useRef(false);

  const handleSign = async () => {
    // Claimed before the affirmation check, released if that check turns the
    // tap away — the same order as handleCreateNew, for the same reason.
    if (savingRef.current) return;
    savingRef.current = true;
    setSaving(true);
    if (!isAffirmedSignature(cpSignature)) {
      savingRef.current = false;
      setSaving(false);
      return;
    }
    try {
      // THE PROFILE IS THE SIGNER'S, NOT THE TRAINER'S. Same guard as the
      // create form: innerAutoSave stores cp_name and the signature CREDENTIAL
      // as this device user's reusable profile, and a name picked off another
      // competent person's account must not become his.
      if (!picked || isSamePerson(picked, user)) {
        await innerAutoSave(cpName, cpSignature);
      }
      await onSign(cpSignature, cpName);
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  };

  return (
    <View style={s.signPanel}>
      <Text style={s.sectionTitle}>Add Your CP Signature</Text>
      {pickerOpen ? (
        <CompetentPersonPicker
          onSelect={(person) => {
            setPickerOpen(false);
            if (!person) return;
            setManual(false);
            setPicked(person);
            setCpName(person.name || '');
          }}
          onManual={() => {
            setPickerOpen(false);
            setManual(true);
            setPicked(null);
          }}
          onCancel={() => setPickerOpen(false)}
        />
      ) : (
        <GlassButton
          title={cpName ? `Trainer: ${cpName} — change` : 'Choose who delivered this orientation'}
          icon={<User size={14} strokeWidth={1.5} color={colors.text.primary} />}
          onPress={() => setPickerOpen(true)}
          style={s.trainerBtn}
        />
      )}
      <SignaturePad
        title="Competent Person Signature"
        signerName={cpName}
        onNameChange={setCpName}
        existingSignature={cpSignature}
        onSignatureCapture={setCpSignature}
        nameLocked={!manual}
      />
      <GlassButton
        title={saving ? 'Signing...' : 'Sign This Orientation'}
        icon={<CheckCircle size={16} strokeWidth={1.5} color="#fff" />}
        onPress={handleSign}
        loading={saving}
        // `saving` explicitly, alongside the affirmation gate — the button is
        // dead both while there is nothing to sign and while a sign is in
        // flight, and neither reason is left to GlassButton to infer.
        disabled={saving || !isAffirmedSignature(cpSignature)}
        style={s.signBtn}
      />
      {/* This panel FREEZES the record — status is derived from the signature,
          so there is no draft to come back to. A dead button here with no
          reason is the worst version of the dead button. */}
      {!!hintKey && <Text style={s.signHint}>{tFinalize(hintKey)}</Text>}
    </View>
  );
}

function buildStyles(colors, isDark) {
  return StyleSheet.create({
  container: { flex: 1 },
  loadingCenter: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: spacing.lg,
    paddingVertical: spacing.md,
    borderBottomWidth: 1,
    borderBottomColor: withAlpha('#ffffff', 0.08),
  },
  headerLeft: { flexDirection: 'row', alignItems: 'center', gap: spacing.md, flex: 1 },
  headerTitle: { fontSize: 15, fontWeight: '600', color: colors.text.primary },
  headerSub: { fontSize: 11, color: colors.text.muted },
  scrollView: { flex: 1 },
  scrollContent: {
    padding: spacing.lg,
    paddingBottom: 100,
    maxWidth: 720,
    width: '100%',
    alignSelf: 'center',
  },
  addBtn: { marginBottom: spacing.md },
  addForm: { marginBottom: spacing.md, padding: spacing.lg },
  sectionTitle: {
    fontSize: 15,
    fontWeight: '600',
    color: colors.text.primary,
    marginBottom: spacing.sm,
  },
  fieldRow: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: spacing.sm,
    borderBottomWidth: 1,
    borderBottomColor: withAlpha('#ffffff', 0.05),
    gap: spacing.md,
  },
  fieldLabel: { flex: 1, fontSize: 13, color: colors.text.secondary },
  fieldInput: {
    flex: 1.5,
    fontSize: 14,
    color: colors.text.primary,
    padding: spacing.xs,
    backgroundColor: withAlpha('#ffffff', 0.04),
    borderRadius: borderRadius.sm,
  },
  sectionBlock: { marginBottom: spacing.md },
  sectionLabel: {
    fontSize: 11,
    fontWeight: '700',
    color: colors.text.muted,
    textTransform: 'uppercase',
    letterSpacing: 0.8,
    marginBottom: spacing.sm,
    marginTop: spacing.sm,
  },
  checkRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.sm,
    paddingVertical: spacing.xs,
  },
  readonlyCheckRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.sm,
    paddingVertical: spacing.xs,
    opacity: 0.9,
  },
  checkbox: {
    width: 22,
    height: 22,
    borderRadius: 4,
    borderWidth: 1,
    borderColor: withAlpha('#ffffff', 0.15),
    backgroundColor: withAlpha('#ffffff', 0.04),
    alignItems: 'center',
    justifyContent: 'center',
    marginTop: 1,
    flexShrink: 0,
  },
  checkboxActive: {
    backgroundColor: semantic.verifiedBg,
    borderColor: semantic.verified,
  },
  checkLabel: { flex: 1, fontSize: 13, color: colors.text.muted, lineHeight: 18 },
  checkLabelActive: { color: colors.text.secondary },
  autoSignBadge: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.xs,
    marginBottom: spacing.md,
    padding: spacing.sm,
    backgroundColor: semantic.verifiedBg,
    borderRadius: borderRadius.md,
    borderWidth: 1,
    borderColor: semantic.verifiedBorder,
  },
  autoSignText: { fontSize: 12, color: semantic.verified },
  formActions: { flexDirection: 'row', gap: spacing.sm, marginTop: spacing.md },
  // The trainer field. Both mounters use it — the create form and the inline
  // sign panel — so it lives here with every other style in this screen.
  trainerBtn: { marginTop: spacing.sm, marginBottom: spacing.sm },
  cancelBtn: { flex: 1 },
  saveBtn: {
    flex: 2,
    backgroundColor: withAlpha(colors.primary, 0.2),
    borderColor: withAlpha(colors.primary, 0.4),
  },
  emptyCard: {
    alignItems: 'center',
    padding: spacing.xxl,
    gap: spacing.md,
  },
  emptyTitle: { fontSize: 17, fontWeight: '500', color: colors.text.primary },
  emptySubtitle: {
    fontSize: 13,
    color: colors.text.muted,
    textAlign: 'center',
    lineHeight: 20,
  },
  listLabel: {
    ...typography.label,
    color: colors.text.muted,
    marginBottom: spacing.sm,
    marginTop: spacing.sm,
  },
  orientCard: { marginBottom: spacing.sm, padding: 0, overflow: 'hidden' },
  tradeMissingBox: {
    marginTop: spacing.md, padding: spacing.md,
    borderRadius: borderRadius.md, borderWidth: 1,
    borderColor: semantic.attentionBorder, backgroundColor: semantic.attentionBg,
    gap: spacing.xs,
  },
  tradeMissingTitle: {
    fontSize: typography.sizes.sm, fontWeight: '700', color: colors.text.primary,
  },
  tradeMissingText: { fontSize: typography.sizes.sm, color: colors.text.secondary },
  tradeAssignBtn: {
    marginTop: spacing.sm, minHeight: 44, alignItems: 'center',
    justifyContent: 'center', borderRadius: borderRadius.md,
    borderWidth: 1, borderColor: semantic.attentionBorder,
  },
  tradeAssignBtnText: {
    fontSize: typography.sizes.sm, fontWeight: '700', color: colors.text.primary,
  },
  tradeModalOverlay: {
    flex: 1, alignItems: 'center', justifyContent: 'center',
    padding: spacing.lg, backgroundColor: withAlpha('#000000', 0.6),
  },
  tradeModalCard: { width: '100%', padding: spacing.lg, gap: spacing.sm },
  tradeModalActions: {
    flexDirection: 'row', gap: spacing.sm, marginTop: spacing.sm,
  },
  orientHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
    padding: spacing.md,
  },
  orientAvatar: {
    width: 40,
    height: 40,
    borderRadius: 20,
    backgroundColor: withAlpha(colors.primary, 0.15),
    borderWidth: 1,
    borderColor: withAlpha(colors.primary, 0.3),
    alignItems: 'center',
    justifyContent: 'center',
  },
  orientInfo: { flex: 1 },
  orientName: { fontSize: 15, fontWeight: '500', color: colors.text.primary },
  orientMeta: { fontSize: 12, color: colors.text.muted, marginTop: 1 },
  orientDate: { fontSize: 11, color: colors.text.subtle, marginTop: 2 },
  refusedText: { fontSize: 14, lineHeight: 19, fontWeight: '600', color: semantic.critical, marginTop: 4 },
  pendingRow: { flexDirection: 'row', alignItems: 'center', gap: 4, marginTop: 3 },
  pendingText: { fontSize: 10, color: semantic.attention, fontWeight: '600', flexShrink: 1 },
  orientRight: { alignItems: 'flex-end', gap: spacing.xs },
  statusBadge: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    paddingHorizontal: spacing.sm,
    paddingVertical: 3,
    borderRadius: borderRadius.full,
  },
  statusSigned: { backgroundColor: semantic.verifiedBg },
  statusPending: { backgroundColor: semantic.attentionBg },
  statusText: { fontSize: 11, fontWeight: '600' },
  statusTextSigned: { color: semantic.verified },
  statusTextPending: {},
  orientDetail: { paddingHorizontal: spacing.md, paddingBottom: spacing.md },
  orientDetailDivider: {
    height: 1,
    backgroundColor: withAlpha('#ffffff', 0.08),
    marginBottom: spacing.md,
  },
  detailGrid: { marginBottom: spacing.sm },
  detailRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    paddingVertical: spacing.xs,
    borderBottomWidth: 1,
    borderBottomColor: withAlpha('#ffffff', 0.04),
  },
  detailLabel: { fontSize: 11, color: colors.text.muted, fontWeight: '600', textTransform: 'uppercase', letterSpacing: 0.5 },
  detailValue: { fontSize: 13, color: colors.text.primary },
  checklistSummary: { marginBottom: spacing.md },
  checklistSummaryLabel: { fontSize: 12, color: colors.text.muted, marginBottom: spacing.xs },
  checklistBar: {
    height: 4,
    backgroundColor: withAlpha('#ffffff', 0.08),
    borderRadius: 2,
    overflow: 'hidden',
  },
  checklistBarFill: {
    height: '100%',
    backgroundColor: colors.primary,
    borderRadius: 2,
  },
  signPanel: { marginTop: spacing.md },
  signHint: {
    fontSize: typography.sizes.fine, color: semantic.attention,
    textAlign: 'center', marginTop: spacing.sm,
  },
  signBtn: {
    marginTop: spacing.md,
    backgroundColor: withAlpha(colors.primary, 0.2),
    borderColor: withAlpha(colors.primary, 0.4),
  },
  signedBanner: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
    marginTop: spacing.md,
    padding: spacing.sm,
    backgroundColor: semantic.verifiedBg,
    borderRadius: borderRadius.md,
    borderWidth: 1,
    borderColor: semantic.verifiedBorder,
  },
  signedBannerText: { fontSize: 13, color: semantic.verified, fontWeight: '500' },
  });
}
