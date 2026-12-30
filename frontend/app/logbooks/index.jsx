import React, { useState, useEffect, useRef } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  Pressable,
  ActivityIndicator,
  Image,
} from 'react-native';
import { logTypeStatus, amendmentSentence, collapseChains } from '../../src/utils/amendmentChain';
import { typeCarriesActivityPhotos } from '../../src/utils/filedLogSummary';
import { isPhotoWindowOpen } from '../../src/utils/logbookEditable';
import { useRouter, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';
import {
  ClipboardList,
  HardHat,
  ShieldCheck,
  Users,
  BookOpen,
  Building2,
  ChevronRight,
  CheckCircle,
  ChevronDown,
  Calendar,
  Bell,
  ShieldAlert,
  AlertTriangle,
  Camera,
  Lock,
} from 'lucide-react-native';
import AnimatedBackground from '../../src/components/AnimatedBackground';
import { GlassCard, IconPod } from '../../src/components/GlassCard';
import GlassButton from '../../src/components/GlassButton';
import CpNav from '../../src/components/CpNav';
import FloatingNav from '../../src/components/FloatingNav';
import { CP_NAV_CLEARANCE } from '../../src/components/CpNav';
import { useToast } from '../../src/components/Toast';
import { useAskAgain } from '../../src/hooks/useAskAgain';
import { useAuth, isCompanyAdmin } from '../../src/context/AuthContext';
import { useTheme } from '../../src/context/ThemeContext';
import { projectsAPI, logbooksAPI, cpProfileAPI, checkinsAPI, logbookTypesAPI, logbookActivationAPI } from '../../src/utils/api';
import { readCachedProjectList, cacheProjectList } from '../../src/utils/projectCache';
import { useCover } from '../../src/hooks/useCover';
// THE SITE MANAGER / PM READS HERE AND ADDS PHOTOGRAPHS; HE FILES NOTHING.
import {
  readsLogbooksOnly, canOpenLogBooksTile, pmLogbookProjects, pmMayOpen,
  PM_LOGBOOKS_NOTE, PM_NOT_FILED_TITLE, PM_NOT_FILED_BODY,
} from '../../src/utils/pmLogbooks';
// WHOSE LOG IS THIS — the server's answer for THIS caller, from the same read
// the filing gate makes. See the module header for the nine tiles and the
// eight refusals that made it necessary.
import {
  filingRights, mayFile, whoFilesLabel, whoFilesTitle, whoFilesReason,
} from '../../src/utils/csFilingRights';
// A WEEKLY LOG IS NOT DUE EVERY DAY. See the module header: the tile asked
// `todayLogs[type]`, which is a by-DATE question, and 588 Thomas filed 33
// toolbox talks in 35 working days because of it.
import {
  logbookPeriods, cadenceStatus, stillOwed, cadenceLabel, periodSatisfied,
} from '../../src/utils/logbookCadence';
import { useT } from '../../src/i18n';
import { spacing, borderRadius, typography } from '../../src/styles/theme';
import { semantic, withAlpha } from '../../src/styles/semanticColors';
import HeaderBrand from '../../src/components/HeaderBrand';
import BuildMarker from '../../src/components/BuildMarker';
import { chrome } from '../../src/styles/semanticColors';


import SectionLabel from '../../src/components/SectionLabel';
import { SoftBox } from '../../src/components/SoftPanel';
import CardSheen from '../../src/components/CardSheen';
// Icon mapping for dynamic logbook types from API
const ICON_MAP = {
  Building2, Users, HardHat, BookOpen, ShieldCheck, ClipboardList,
};

// Fallback LOG_TYPES for when API hasn't loaded yet
const FALLBACK_LOG_TYPES = [
  // P3: these two are CORE CP logbooks and were never role-gated — the grey was
  // only this hardcoded semantic.neutral, which read as disabled. Give them active
  // accents like the other logbook types so the CP sees them enabled.
  { key: 'daily_jobsite', label: 'Daily Jobsite Log', subtitle: 'NYC DOB 3301-02', icon: 'Building2', get color() { return chrome.brand; }, frequency: 'daily' },
  { key: 'preshift_signin', label: 'Pre-Shift Sign-In', subtitle: 'Daily sign-in', icon: 'Users', get color() { return chrome.brand; }, frequency: 'daily' },
  { key: 'toolbox_talk', label: 'Tool Box Talk', subtitle: 'OSHA — Weekly', icon: 'BookOpen', get color() { return chrome.brand; }, frequency: 'weekly' },
  { key: 'subcontractor_orientation', label: 'Subcontractor Safety Orientation', subtitle: 'First-time workers', icon: 'ShieldCheck', get color() { return chrome.brand; }, frequency: 'as_needed' },
  { key: 'osha_log', label: 'OSHA Log Book', subtitle: 'Worker certifications', icon: 'ClipboardList', get color() { return chrome.brand; }, frequency: 'daily' },
  { key: 'scaffold_maintenance', label: 'Scaffold Maintenance Log', subtitle: 'NYC DOB — Daily', icon: 'HardHat', get color() { return semantic.neutral; }, frequency: 'daily', conditional: 'scaffold_erected' },
];

/**
 * FIX 1 — name the SPECIFIC reasons behind the Check-In Review banner.
 *
 * The banner used to print a fixed "expired SST cards or workers with no trade
 * assigned" whatever the actual mix was, so a CP with one unknown SST card read
 * a sentence about expired cards. Counts come from the flagged endpoint's
 * existing flag_reasons; a check-in can carry more than one, so the parts do
 * not necessarily sum to the check-in count.
 *
 * SOFT surface: it links to the review screen and blocks nothing.
 */
function flaggedReasonSummary({ expired = 0, unknown = 0, needsTrade = 0 } = {}) {
  const parts = [];
  if (expired) parts.push(`${expired} expired SST card${expired > 1 ? 's' : ''}`);
  if (unknown) parts.push(`${unknown} unknown SST card${unknown > 1 ? 's' : ''}`);
  if (needsTrade) {
    parts.push(`${needsTrade} worker${needsTrade > 1 ? 's' : ''} with no trade assigned`);
  }
  // No reasons resolved (older rows, or a shape this build doesn't know) —
  // say that plainly rather than assert a reason that was never reported.
  if (!parts.length) return 'reason not reported';
  if (parts.length === 1) return parts[0];
  return `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}`;
}

// A read that failed. Not an empty answer: nothing is known.
const NOT_READ = 'not read';
const NO_ALERTS = { missing_toolbox_talk: [], unsigned_orientations: 0, unaffirmed_logbooks: 0, unaffirmed_logbook_refs: [], stale_unsigned_logbooks: 0, stale_unsigned_logbook_refs: [], attestation_gaps: [] };

export default function LogBooksScreen() {
  const router = useRouter();
  const { user, isAuthenticated, isLoading: authLoading } = useAuth();
  // Mirrors get_admin_user on the server — now `holds_rank(user,
  // COMPANY_ADMIN_ROLES)`, the same predicate the activation endpoint itself
  // enforces. Asking the same question the server asks is what stops the
  // control and the endpoint disagreeing about who may press it. It USED to
  // read ["admin", "owner"] on both sides; the role is retired and the
  // platform operator now arrives on the flag instead, here and there.
  const isAdminUser = isCompanyAdmin(user);
  // A PM arrives from his project's Log Books tile with ?projectId= and reads;
  // so does an admin (ruling 2026-11-18: only the superintendent and the CP
  // file). Either may add photographs to a filed log.
  const readOnly = readsLogbooksOnly(user);
  const { projectId: requestedProjectId } = useLocalSearchParams();
  const { isDark, colors } = useTheme();
  const toast = useToast();
  // The `finalize` namespace — the one that owns the wording of every refusal
  // the server names by code. Read here so the tile's explanation and the
  // refusal he would have met after signing are the SAME sentence.
  const tFinalize = useT('finalize');
  const tLate = useT('lateArrivals');
  const insets = useSafeAreaInsets();

  const [loading, setLoading] = useState(true);
  const [projects, setProjects] = useState([]);
  const [selectedProject, setSelectedProject] = useState(null);
  const [showProjectPicker, setShowProjectPicker] = useState(false);
  const [todayLogs, setTodayLogs] = useState({});
  // Has the server answered for the job on screen? Until then an empty
  // todayLogs means "not known yet", and a badge must not say Pending.
  const [logsRead, setLogsRead] = useState(false);
  // The last read failed (true), or is being tried again ('trying'). What was
  // on screen stays, and one line says so.
  const [notChecked, setNotChecked] = useState(false);
  const [notifications, setNotifications] = useState(NO_ALERTS);
  const [cpName, setCpName] = useState('');
  const [scaffoldActive, setScaffoldActive] = useState(false);
  const [toolboxDoneThisWeek, setToolboxDoneThisWeek] = useState(false);
  const [requiredLogbooks, setRequiredLogbooks] = useState(null); // dynamic from API
  // The server's logbook registry — labels, icons, colours and frequency for
  // all eleven types. FALLBACK_LOG_TYPES covers six and is what shows until
  // this lands; without it the five conditional forms could only ever render
  // under a key-cased placeholder label.
  const [logTypeCatalog, setLogTypeCatalog] = useState(null);
  // Task A: flagged check-in count across the CP's projects, so the Check-In
  // Review banner only shows when there's genuinely something to review (and
  // taps land on the first project that has items).
  // FIX 1: also tallied PER REASON, so the banner names what is actually
  // wrong instead of the generic "expired SST cards or workers with no trade
  // assigned" it used to print whatever the mix was. The reasons come from the
  // flagged endpoint's existing `flag_reasons` array — nothing new is stored.
  // {late_workers, amendment_id} when workers checked in after today's daily
  // log was signed; null otherwise.
  const [lateArrivals, setLateArrivals] = useState(null);
  const [flagged, setFlagged] = useState({
    count: 0, projectId: null, expired: 0, unknown: 0, needsTrade: 0,
  });

  // The NEW YORK calendar date, not the UTC one. toISOString() rolls over at
  // 20:00 EDT (19:00 EST), so from 8pm every screen this navigates to was asking
  // the backend for TOMORROW: `today` is passed straight through as
  // ?date=... below, and /checkins-today bounds that date to Eastern midnight
  // (server.py get_day_range_est). An evening check-in therefore fell three
  // hours before the window the roster asked for and came back EMPTY, while the
  // CP-home badge — which counts with no day bound at all — still found it. That
  // is the count and the roster disagreeing.
  //
  // Same expression as checkinsAPI.getByDate (src/utils/api.js) and
  // useDailyLogs.js; en-CA formats as YYYY-MM-DD.
  const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York' })
    .format(new Date());
  const todayFormatted = new Date().toLocaleDateString('en-US', {
    weekday: 'long', month: 'long', day: 'numeric', year: 'numeric',
  });

  const styles = buildStyles(colors, isDark);

  useEffect(() => {
    if (!authLoading && !isAuthenticated) {
      router.replace('/login');
    }
  }, [isAuthenticated, authLoading]);

  useEffect(() => {
    if (isAuthenticated) fetchInitial();
  }, [isAuthenticated]);

  // Task A: gate the Check-In Review banner on a real flagged count. The
  // /flagged endpoint already returns a per-project `count`; sum it across the
  // CP's visible projects and remember the first non-empty one to land on.
  // (Perf note: this is one request per project — fine at the small
  // project counts a CP has; a cross-project aggregate endpoint is the future
  // optimization if that grows.)
  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!projects.length) {
        setFlagged({ count: 0, projectId: null, expired: 0, unknown: 0, needsTrade: 0 });
        return;
      }
      const results = await Promise.all(projects.map(async (p) => {
        const pid = p._id || p.id;
        try {
          const d = await checkinsAPI.getFlagged(pid);
          const items = d?.items || [];
          // Per-reason tally. A single check-in can carry more than one reason
          // (e.g. unknown SST AND no trade), so these need not sum to `c`.
          let expired = 0, unknown = 0, needsTrade = 0;
          for (const it of items) {
            const rs = it.flag_reasons || [];
            if (rs.includes('expired_sst')) expired += 1;
            if (rs.includes('unknown_sst')) unknown += 1;
            if (rs.includes('needs_trade')) needsTrade += 1;
          }
          return { pid, c: d?.count ?? items.length, expired, unknown, needsTrade };
        } catch (_e) { return { pid, c: 0, expired: 0, unknown: 0, needsTrade: 0, failed: true }; }
      }));
      if (cancelled) return;
      // Could not ask is not "none to review": leave what is shown.
      if (results.every((r) => r.failed)) return;
      let total = 0, firstPid = null, expired = 0, unknown = 0, needsTrade = 0;
      for (const r of results) {
        if (r.c > 0) { total += r.c; if (!firstPid) firstPid = r.pid; }
        expired += r.expired; unknown += r.unknown; needsTrade += r.needsTrade;
      }
      setFlagged({ count: total, projectId: firstPid, expired, unknown, needsTrade });
    })();
    return () => { cancelled = true; };
  }, [projects]);

  // Refetch the selected project's logbook data whenever the hub regains
  // focus. Without this, returning here after submitting a logbook (e.g.
  // pre-shift calls router.back()) shows the stale pre-submit status —
  // "Draft" where it should now read "Done".
  useFocusEffect(
    React.useCallback(() => {
      if (isAuthenticated && selectedProject) {
        fetchProjectData(selectedProject._id || selectedProject.id);
      }
    }, [isAuthenticated, selectedProject])
  );

  // CP picker scope (defense-in-depth; backend is the real gate): a CP only sees
  // the project(s) they're assigned to, so they can't navigate to an unassigned
  // project's logbook. Other roles (admin/owner/superintendent) see all company
  // projects. Shared by the cache-first read AND the live read below.
  // A PM gets the server's own split: his assigned jobs, or every job when
  // he holds "Same as admin".
  const filterVisibleProjects = (list) => {
    const arr = Array.isArray(list) ? list : [];
    if (readOnly) return pmLogbookProjects(user, arr);
    return user?.role === 'cp'
      ? arr.filter(p => (user?.assigned_projects || []).includes(p.id || p._id))
      : arr;
  };

  // The job he tapped Log Books on, when it is one of his; else the first.
  const initialProject = (list) => (
    list.find((p) => requestedProjectId
      && String(p._id || p.id) === String(requestedProjectId)) || list[0]
  );

  const fetchInitial = async () => {
    // OFFLINE FIX (CP screen): the CP lands here (_layout.jsx routes role 'cp' to
    // /logbooks), NOT on the admin projects screen — so the proven cache-first
    // pattern (admin projects/index.jsx, app/index.jsx) has to live here too, or
    // the CP's picker blanks offline. Mirror it exactly:
    //   1) read the local cache first and paint immediately,
    //   2) write-through on every successful server load,
    //   3) on refresh failure KEEP the cached list (never blank it).
    // The old code did `getAll().catch(() => [])`, which SWALLOWED the offline
    // error into an empty list — the live CP blocker.
    const _cached = await readCachedProjectList();
    const cachedVisible = filterVisibleProjects(_cached);
    let picked = null;
    if (cachedVisible.length > 0) {
      setProjects(cachedVisible);
      picked = initialProject(cachedVisible);
      setSelectedProject(picked);
      // Selecting it is what reads its logs: the focus effect above runs when
      // the selected project changes. Asking here too sent every read twice.
      setLoading(false);
    } else {
      setLoading(true);
    }

    try {
      // No `.catch(() => [])` here — let getAll REJECT offline so the outer catch
      // runs and keeps the cache, instead of silently overwriting it with [].
      const projectsData = await projectsAPI.getAll();
      const projectList = Array.isArray(projectsData) ? projectsData : [];
      cacheProjectList(projectList); // write-through (full list, role-agnostic key)
      const visibleProjects = filterVisibleProjects(projectList);
      setProjects(visibleProjects);

      cpProfileAPI.getProfile()
        .then(p => { if (p?.cp_name) setCpName(p.cp_name); })
        .catch(() => {});

      if (visibleProjects.length > 0 && !picked) {
        // The focus effect reads it, as above.
        setSelectedProject(initialProject(visibleProjects));
      }
    } catch (error) {
      // Offline / refresh failure — KEEP the cached list already painted above.
      // Never setProjects([]) here: that is exactly the blank-offline bug.
      console.error('logbooks fetchInitial failed (keeping cache):', error);
      if (cachedVisible.length > 0) {
        toast.success('Offline', `Loaded ${cachedVisible.length} cached project${cachedVisible.length === 1 ? '' : 's'}`);
      } else {
        toast.error('Offline', 'No cached projects — open once online on this version first');
      }
    } finally {
      setLoading(false);
    }
  };

  // WHICH JOB IS ON SCREEN, for answers that arrive late. A slow line can bring
  // the first job's logs after he has switched to the second, and they used to
  // be painted under the second job's name. Every answer below is dropped
  // unless its job is still the one shown. `logs` is the newest list painted and
  // `visit` the newest visit, so an older answer for the same job cannot
  // replace a newer one either.
  const shown = useRef({ job: null, visit: 0, asked: 0, logs: 0, have: {} });

  const fetchProjectData = async (projectId) => {
    shown.current.job = projectId;
    shown.current.visit += 1;
    const { visit } = shown.current;
    // SIDE BY SIDE, not one after the other: the list used to wait for the late
    // arrivals before it even asked for the logs. A failure costs only the card.
    const reading = readProjectLogs(projectId);
    if (readOnly) {
      setLateArrivals(null);
      await reading;
      return;
    }
    const late = await logbooksAPI.syncLateArrivals(projectId).catch(() => NOT_READ);
    if (shown.current.job !== projectId) return;
    if (late === NOT_READ) {      // the card he has, if any, stays
      await reading;
      return;
    }
    // Either half is worth a card: men waiting on a correction the CP must
    // sign, or men already RECORDED on the signed log (nothing to sign).
    const waiting = late && Array.isArray(late.late_workers) ? late.late_workers.length : 0;
    const recorded = late && Array.isArray(late.recorded_workers) ? late.recorded_workers.length : 0;
    if (visit === shown.current.visit) setLateArrivals(waiting || recorded ? late : null);
    await reading;
    // It opened a correction the first read may have missed. Read again.
    if (late && late.created && shown.current.job === projectId) await readProjectLogs(projectId);
  };

  const readProjectLogs = async (projectId) => {
    shown.current.asked += 1;
    const ask = shown.current.asked;
    try {
      const [logs, notifs, scaffoldInfo, reqLogbooks, catalog] = await Promise.all([
        logbooksAPI.getDayStatus(projectId, today).catch(() => NOT_READ),
        logbooksAPI.getNotifications(projectId).catch(() => NOT_READ),
        logbooksAPI.getScaffoldInfo(projectId).catch(() => NOT_READ),
        projectsAPI.getRequiredLogbooks(projectId).catch(() => NOT_READ),
        logbookTypesAPI.getAll().catch(() => null),
      ]);
      if (shown.current.job !== projectId || ask < shown.current.logs) return;

      // A READ THAT FAILED CHANGES NOTHING ON SCREEN. It used to come back as an
      // empty list, and every filed log turned to Pending. A newer read still on
      // its way decides for itself whether the line is needed.
      const missed = [logs, notifs, reqLogbooks].includes(NOT_READ);
      if (!missed || ask === shown.current.asked) setNotChecked(missed);
      const { have } = shown.current;
      have.logs = have.logs || logs !== NOT_READ;
      have.required = have.required || reqLogbooks !== NOT_READ;
      // Pending and the completion bar need both: what is filed, and what is due.
      setLogsRead(!!(have.logs && have.required));

      // NOT A PM's WORKLIST: every line of the signature card says "yours to
      // sign", so a read-only viewer is handed none of those rows (nor the
      // older server's two counts that stand in for them).
      if (notifs !== NOT_READ) setNotifications(readOnly ? {
        ...notifs, attestation_gaps: [], unaffirmed_logbooks: 0, stale_unsigned_logbooks: 0,
      } : notifs);

      // `required_logbooks`, NOT `logbooks`. The endpoint has always returned
      // `{project_id, project_class, classification_assessed, required_logbooks}`
      // and this read the key `logbooks`, which does not exist — so the state
      // was never set, the dynamic branch in getVisibleLogTypes never ran, and
      // the CP's list was ALWAYS the six hardcoded fallbacks. The resolved
      // required set has never once reached this screen. It also mapped
      // `l.log_type` over what are plain strings, so the branch was broken
      // twice over and neither half could be noticed while the other held.
      if (Array.isArray(reqLogbooks?.required_logbooks)) {
        setRequiredLogbooks(reqLogbooks);
      }
      if (Array.isArray(catalog) && catalog.length > 0) setLogTypeCatalog(catalog);

      if (scaffoldInfo !== NOT_READ) {
        const isScaffoldUp = scaffoldInfo?.scaffold_erected === true
          || (scaffoldInfo?.scaffold_erector && scaffoldInfo?.scaffold_erected !== false)
          || false;
        setScaffoldActive(isScaffoldUp);
      }

      if (logs === NOT_READ) return;
      shown.current.logs = ask;

      // EVERY DOCUMENT PER TYPE, not the last one. This was
      // `logMap[log.log_type] = log`, so subcontractor orientation — which
      // files ONE DOCUMENT PER WORKER — collapsed 34 documents to whichever
      // the array happened to end with. When that was an unsigned amendment
      // the type read "Draft" over 33 signed workers, and since the endpoint
      // sorts by `date` the winner within one date was unspecified.
      const logMap = {};
      (Array.isArray(logs) ? logs : []).forEach((log) => {
        (logMap[log.log_type] = logMap[log.log_type] || []).push(log);
      });
      setTodayLogs(logMap);
      // THROUGH THE SAME RULE. logMap now holds a LIST per type, so reading a
      // status field straight off it would read that field off an ARRAY and be
      // silently always false — the banner would have said the talk was never
      // done. A reader of a shape that changed, which is the thing to look for.
      setToolboxDoneThisWeek(logTypeStatus(logMap['toolbox_talk']) === 'submitted');
    } catch (error) {
      console.error('Failed to fetch project logbooks:', error);
    }
  };

  const readAgain = () => {
    if (!shown.current.job || notChecked === 'trying') return;
    setNotChecked('trying');
    fetchProjectData(shown.current.job);
  };
  useAskAgain(notChecked === true, () => readAgain());

  const handleProjectSelect = (project) => {
    const projectId = project._id || project.id;
    setShowProjectPicker(false);
    // The job already shown: read it again and leave it on screen meanwhile.
    if (projectId === shown.current.job) {
      fetchProjectData(projectId);
      return;
    }
    // Nothing of the last job stays under this one's name, and the focus effect
    // reads this one. Asking here too sent every read twice.
    shown.current.job = projectId;
    shown.current.have = {};
    setTodayLogs({});
    setLogsRead(false);
    setNotChecked(false);
    setLateArrivals(null);
    setNotifications(NO_ALERTS);
    setRequiredLogbooks(null);
    setScaffoldActive(false);
    setToolboxDoneThisWeek(false);
    setSelectedProject(project);
  };

  // ── WHOSE LOG IS THIS ────────────────────────────────────────────────────
  //
  // The server's answer for THIS caller, from the same read its filing gate
  // makes — so a tile that invites a man to fill a log and a gate that refuses
  // his signature cannot disagree. Two reads answering two different questions
  // is exactly what produced nine tiles and eight refusals on 588 Thomas.
  //
  // EMPTY UNTIL IT ANSWERS, AND EMPTY MEANS "HE MAY FILE". This bundle ships by
  // OTA and will meet servers older than itself; defaulting the other way would
  // switch the superintendent's log off for everybody until the deploy caught
  // up. It is also the server's own answer for a project that has registered
  // nobody, which must not become a refusal on the way through the client.
  //
  // DECLARED HERE, above its first reader. handleOpenLog closes over it and
  // runs long after render, so the order is not a correctness question — but a
  // const read from above its declaration is how a later edit acquires a
  // temporal-dead-zone crash that no static sweep sees.
  const rights = filingRights(requiredLogbooks);
  const periods = logbookPeriods(requiredLogbooks);

  const handleOpenLog = (logType) => {
    if (!selectedProject) {
      toast.warning('Select Project', 'Please select a project first');
      return;
    }
    // ── A LOG THAT IS NOT HIS TO FILE IS NAMED, NOT OPENED ─────────────────
    //
    // THE GUARD IS HERE, not on the row, so every way into a fresh editor from
    // this screen gets the same answer — the tile, and the alert buttons that
    // call this with a log type of their own.
    //
    // WHY NOT LET HIM OPEN IT. The server's filing gate runs on create and on
    // PUT ONLY AT SUBMIT: drafts save clean, deliberately, because refusing an
    // autosave would strand work he can still hand over. The consequence is
    // that opening the editor lets him fill the entire log, watch every
    // autosave succeed, and meet the refusal the instant he presses Submit —
    // at the end of his day, on a record BC 3301.13.13 requires completed
    // before he leaves the site. Telling him now costs him nothing; telling
    // him then costs him the day's work and the deadline.
    //
    // IT NAMES THE MAN, in the same words the refusal would have used. A "not
    // yours" with no "whose" leaves him nothing to do about it, and the remedy
    // here is to hand the log over.
    //
    // ANSWERS YES WHEN IT DOES NOT KNOW. No `filing` from the server, no row
    // for this type, or a project that has registered nobody, and he may file
    // — the server itself refuses nobody in that last case, and the client
    // must not invent a refusal the gate does not make.
    //
    // AND A FILED LOG IS NOT A FILING. Once the day's record is submitted,
    // LogbookStepper renders FiledLogView instead of the steps, so this route
    // is READING a statutory document rather than writing one — which the
    // eight who may not file it (an owner, four admins, a second CP) have
    // every reason to do and could do before this guard existed. Withholding
    // that would be a new defect wearing this one's clothes: it is the
    // INVITATION TO FILL A LOG HE CANNOT FILE that is being closed.
    const filed = logTypeStatus(todayLogs[logType]) === 'submitted';
    // A PM READS FILED LOGS ONLY. The editor would let him type into a form
    // the server refuses to save (refuse_if_logbooks_are_read_only).
    if (readOnly && !pmMayOpen(filed ? 'submitted' : null)) {
      if (!logsRead) {
        if (notChecked === true) {
          toast.warning('Could not check', 'Trying again now.');
          readAgain();
        } else {
          toast.warning('Still checking', 'Try again in a moment.');
        }
        return;
      }
      // A weekly talk filed on an earlier day is not missing; today's list
      // just does not hold it.
      if (logType === 'toolbox_talk' && toolboxDoneThisWeek) {
        toast.warning('Filed earlier this week',
          'Open Reports for the day it was given to read it.');
        return;
      }
      toast.warning(PM_NOT_FILED_TITLE, PM_NOT_FILED_BODY);
      return;
    }
    if (!filed && !mayFile(rights, logType)) {
      toast.warning(
        whoFilesTitle(rights, logType),
        whoFilesReason(rights, logType, tFinalize),
      );
      return;
    }
    const projectId = selectedProject._id || selectedProject.id;
    router.push(`/logbooks/${logType}?projectId=${projectId}&date=${today}`);
  };

  // Deep-link the unaffirmed-signature alert to a logbook that needs the CP
  // signature affirmed. Refs come from the notifications payload (log_type +
  // date); we open the most recent one — after it's affirmed, the focus
  // refetch drops the count and the alert clears (or points at the next one).
  /**
   * Open the oldest day still waiting for a signature.
   *
   * OLDEST FIRST, not newest. The refs come back newest-first for the badge, so
   * this walks to the end: the day most likely to be forgotten is the one
   * furthest back, and it is also the one whose record has been sitting open
   * the longest.
   */
  const handleOpenStaleUnsigned = () => {
    const refs = notifications?.stale_unsigned_logbook_refs || [];
    if (!selectedProject || refs.length === 0) return;
    const projectId = selectedProject._id || selectedProject.id;
    const { log_type, date } = refs[refs.length - 1];
    router.push(`/logbooks/${log_type}?projectId=${projectId}&date=${date}`);
  };

  const handleOpenGap = (gap) => {
    if (!selectedProject || !gap) return;
    const projectId = selectedProject._id || selectedProject.id;
    router.push(
      `/logbooks/${gap.log_type}?projectId=${projectId}&date=${gap.date}`);
  };

  /**
   * The human name for a log type, from the same two sources the list above
   * uses — server catalogue first, the six fallbacks second, a titlecased key
   * last. A gap row must never be the only place on this screen that calls a
   * log something different.
   */
  const gapLabel = (key) => {
    const hit = [...(logTypeCatalog || []), ...FALLBACK_LOG_TYPES]
      .find((t) => t && t.key === key);
    return hit?.label
      || String(key || '').replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
  };

  /**
   * "2026-08-11" -> "Aug 11", or "Aug 11, 2025" when it is not this year.
   *
   * BY STRING, NOT BY Date. `new Date('2026-08-11')` is UTC midnight, which
   * renders as the 10th anywhere west of Greenwich — the app is on New York
   * time, so every date on this card would be a day early. The row has to name
   * the same day the log itself is filed under.
   */
  const gapDate = (iso) => {
    const [y, m, d] = String(iso || '').split('-');
    const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
      'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    const name = MON[parseInt(m, 10) - 1];
    if (!name || !d) return iso || '';
    const thisYear = today.slice(0, 4);
    return `${name} ${parseInt(d, 10)}${y === thisYear ? '' : `, ${y}`}`;
  };

  const handleOpenUnaffirmed = () => {
    const refs = notifications?.unaffirmed_logbook_refs || [];
    if (!selectedProject || refs.length === 0) return;
    const projectId = selectedProject._id || selectedProject.id;
    const { log_type, date } = refs[0];
    router.push(`/logbooks/${log_type}?projectId=${projectId}&date=${date}`);
  };

  // ASKS THE SHARED RULE, so the pill and the rows cannot disagree about what
  // is filed. An open correction does NOT drag a signed day back to Draft —
  // the record is filed and the stale-unsigned card is what surfaces the
  // correction; see logTypeStatus.
  const getLogStatus = (logTypeKey) => logTypeStatus(todayLogs[logTypeKey]);

  /**
   * THE FILED DOCUMENT A PHOTOGRAPH COULD BE ADDED TO, or null.
   *
   * TWO CONDITIONS AND BOTH ARE NECESSARY. The TYPE has to be one whose rows
   * carry photographs at all — that is a schema fact, asked of
   * typeCarriesActivityPhotos and never inferred from whether `data.activities`
   * happens to be present — and the day's record has to be FILED, because on
   * an open log the ordinary camera in the editor is the way in and the append
   * route would be overwritten by that editor's own next PUT.
   *
   * CHAIN HEADS, the same rule the pill uses, so the row and its badge cannot
   * disagree about which document is current. An amendment supersedes its
   * parent, and the photograph belongs on the record that is in force.
   */
  const filedPhotoTarget = (logTypeKey) => {
    if (!typeCarriesActivityPhotos(logTypeKey)) return null;
    const heads = collapseChains(todayLogs[logTypeKey]);
    const filed = heads.find((h) => h && (h.is_locked || h.status === 'submitted'));
    if (!filed) return null;
    // AND THE DAY MUST NOT BE OVER — the row disappears rather than leading to
    // a screen that would refuse. This list is today's, so the window is
    // normally open; the case it catches is the APP LEFT RUNNING OVERNIGHT,
    // where `todayLogs` still holds yesterday's fetch after 03:00 and the row
    // would otherwise offer photographs on a log the server has closed.
    if (!isPhotoWindowOpen(filed)) return null;
    const id = filed.id || filed._id;
    return id ? String(id) : null;
  };

  /**
   * Switch one conditional logbook on or off.
   *
   * ONE HANDLER FOR ALL OF THEM. The activations come from the server, which
   * reads LOGBOOK_TYPE_REGISTRY, so a fifth conditional type appears here with
   * no change to this screen. The scaffold toggle used to be the only one and
   * was written against its own endpoint and its own state variable; it now
   * goes through the same path as the other three.
   *
   * OPTIMISTIC, THEN CORRECTED BY THE SERVER'S OWN ANSWER. The response carries
   * the recomputed required set, so the list below cannot disagree with the
   * switch above it even for a frame — and a REFUSAL (hot work, from a CP)
   * puts the switch back rather than leaving it showing a state the server
   * never accepted.
   *
   * ── AND `periods` COMES BACK WITH IT ──────────────────────────────────────
   *
   * Declaring a hot-work day does not change what is REQUIRED — the standing
   * permit already settled that — it changes whether the log is DUE today, and
   * that answer lives on `periods`. Applying only `required_logbooks` would
   * leave the pre-declaration hot-work row in place saying satisfied, and
   * getVisibleLogTypes would go on hiding the tile: a CP declaring a day and
   * watching nothing happen.
   *
   * ── SCOPE, BECAUSE ONE TYPE NOW HAS TWO ROWS ──────────────────────────────
   *
   * `hot_work` appears twice: the admin's standing permit and the dated "today"
   * declaration. Both carry `log_type: 'hot_work'`, so every match below is on
   * (log_type, scope) — matching on the type alone would move both switches on
   * one tap and put the admin's permit wherever the CP's day went.
   */
  const sameSwitch = (a, act) => (
    a.log_type === act.log_type && (a.scope || 'standing') === (act.scope || 'standing')
  );

  const handleToggleLogbook = async (act) => {
    if (!selectedProject || !act) return;
    const projectId = selectedProject._id || selectedProject.id;
    const next = !act.active;
    setRequiredLogbooks((prev) => (prev ? {
      ...prev,
      activations: (prev.activations || []).map(
        (a) => (sameSwitch(a, act) ? { ...a, active: next } : a),
      ),
    } : prev));
    try {
      const res = await logbookActivationAPI.set(
        projectId, act.log_type, next, act.scope,
      );
      if (shown.current.job === projectId) setRequiredLogbooks((prev) => (prev ? {
        ...prev,
        required_logbooks: Array.isArray(res?.required_logbooks)
          ? res.required_logbooks : prev.required_logbooks,
        periods: Array.isArray(res?.periods) ? res.periods : prev.periods,
        // TURNING THE PERMIT ON UNBLOCKS THE DAY ROW IN THE SAME BREATH. Its
        // `available` came off the standing field, and leaving it false until
        // the next fetch would show an admin a dead control one tap after he
        // enabled it.
        activations: (prev.activations || []).map((a) => (
          (act.scope !== 'day' && a.log_type === act.log_type && a.scope === 'day')
            ? { ...a, available: next } : a
        )),
      } : prev));
      toast.success(
        next ? `${act.label} on` : `${act.label} off`,
        // A DAY IS NOT A SETTING, and the sentence has to say so — the whole
        // ruling is that nobody has to remember to switch it back off.
        act.scope === 'day'
          ? (next
            ? 'Today’s hot work log is on your list. It clears itself tomorrow.'
            : 'Taken back. Today’s hot work log is off your list.')
          : (next
            ? 'It is now on your logbook list.'
            : 'Hidden until you switch it back on.'),
      );
    } catch (e) {
      if (shown.current.job === projectId) setRequiredLogbooks((prev) => (prev ? {
        ...prev,
        activations: (prev.activations || []).map(
          (a) => (sameSwitch(a, act) ? { ...a, active: act.active } : a),
        ),
      } : prev));
      // A 403 is the server saying this one is not the CP's to set. That is a
      // different sentence from "it did not save", and telling him the wrong
      // one is how a CP learns to distrust the screen.
      //
      // AND SO IS THE PERMIT REFUSAL, which is a 400 and not a 403: the CP MAY
      // declare hot-work days, on a project whose permit the office has
      // filed. "No permit, no day" — the server's rule, reached whatever this
      // screen rendered.
      const detail = e?.response?.data?.detail;
      // THE CS LOG'S REFUSAL CARRIES ITS OWN SENTENCE, and it is the only one
      // that says what to do: register him, switch his registration back on,
      // or link it to his account -- each in User Management. Falling through
      // to the generic line told an admin to check his signal about a missing
      // statutory designation.
      if (detail?.code === 'ACTIVATION_REQUIRES_CS_REGISTRATION') {
        toast.error(
          'Superintendent registration needed',
          detail.message || 'Register the construction superintendent for this project in User Management first.',
        );
        return;
      }
      const refused = e?.response?.status === 403
        || detail?.code === 'HOT_WORK_DAY_REQUIRES_PERMIT';
      toast.error(
        refused ? 'An admin sets this one' : 'Could not update',
        refused
          ? `${act.label} runs on a permit the office holds. Ask an admin to switch it on.`
          : 'Nothing changed. Check your signal and try again.',
      );
    }
  };

  const getVisibleLogTypes = () => {
    const requiredKeys = requiredLogbooks?.required_logbooks;
    if (Array.isArray(requiredKeys) && requiredKeys.length > 0) {
      // THE SERVER DECIDES WHAT IS REQUIRED. get_required_logbooks resolves it
      // from the project — §3310 class for the major-building pair, the site
      // toggles for the conditional four — and this screen renders that answer
      // rather than re-deriving one. The old local filtering below is what a
      // second model looks like: it decided weekly and as-needed types for
      // itself, and it decided them differently.
      //
      // Order is the server's, which is registry order.
      const byKey = {};
      [...(logTypeCatalog || []), ...FALLBACK_LOG_TYPES].forEach((t) => {
        if (t && t.key && !byKey[t.key]) byKey[t.key] = t;
      });
      return requiredKeys.map((key) => byKey[key] || {
        // A type the server requires and neither the registry nor the fallback
        // describes. It is still rendered — a required log the CP cannot open
        // is worse than an ugly label.
        key,
        label: key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()),
        subtitle: '',
        icon: 'ShieldCheck',
        color: semantic.neutral,
        frequency: 'daily',
      })
        // ── AN AS-NEEDED LOG NOBODY NEEDS IS NOT TODAY'S WORK ─────────────
        //
        // REQUIRED IS NOT DUE, and the two words were the same word here.
        // `subcontractor_orientation` is required on every project — it is in
        // the resolved set for every §3310 class and the server is right to
        // say so — but it is DUE for one reason: a worker checked in and has
        // no orientation on this project. The tile asked `todayLogs[type]`,
        // which is a by-DATE read, so it said Pending on all three live
        // projects every morning while not one worker anywhere was waiting
        // for one, and the count read 4/6 with a sixth item that was not due.
        //
        // ONE PREDICATE, TWO EFFECTS. The row leaves this list, so it leaves
        // the tiles AND the denominator below, which is derived from
        // `visibleLogs`. There is no second edit to keep in step with it.
        //
        // IT KEYS ON THE FREQUENCY, NOT ON THE LOG TYPE. A client-side list of
        // log types is the "second model" this branch's note above exists to
        // refuse; `frequency` is the registry's own word, served with the
        // catalog.
        //
        // AND IT FAILS OPEN. With no period row for a key, periodSatisfied
        // returns null, which is not `true`, so nothing is hidden. Only a type
        // the server has positively said is satisfied disappears. A missing
        // obligation is invisible in the way an extra one is not, so silence
        // must keep the tile.
        //
        // `hot_work` USED TO BE WHAT THAT PROTECTED, and it no longer needs
        // protecting: the operator ruled that a hot-work log is due "only on
        // days hot work happens... dated, not persistent", the server emits a
        // row for it, and on a day nobody declared that row says satisfied and
        // the tile goes. THE GUARD DID NOT MOVE — hot work became an exception
        // by acquiring a rule, not by this predicate weakening. A sixth type
        // added as_needed with no rule is still silent, still null, still
        // visible.
        // ...BUT NEVER WHILE AN ORIENTATION IS WAITING FOR THE CP'S SIGNATURE.
        // A worker counts as oriented once the orientation happened, signed or
        // not, so the period row says satisfied while his entry is still a
        // draft -- and a draft never reaches the site tablet or the filed
        // record. Hiding the row then left nothing on the CP's home telling
        // him there was anything to sign.
        .filter((t) => !(t.frequency === 'as_needed'
          && periodSatisfied(periods, t.key) === true
          && !((notifications?.unsigned_orientations || 0) > 0)));
    }

    // Nothing from the server yet (first paint, or offline). Local filtering,
    // unchanged — it is a placeholder, not a second opinion.
    return FALLBACK_LOG_TYPES.filter((lt) => {
      if (lt.conditional === 'scaffold_erected') return scaffoldActive;
      if (lt.frequency === 'weekly') return !toolboxDoneThisWeek;
      if (lt.frequency === 'as_needed') return (notifications?.unsigned_orientations || 0) > 0;
      return true;
    });
  };

  // The conditional logbooks and their current state. Empty until the server
  // answers, which is why the block that renders them is gated on length —
  // an empty "On site today" heading over nothing is worse than no heading.
  const activations = requiredLogbooks?.activations || [];
  const staleUnsigned = notifications?.stale_unsigned_logbooks || 0;
  // ── ONE CARD FOR ONE PROBLEM ──────────────────────────────────────────────
  // `attestation_gaps` is the server's merged, de-duplicated view: one row per
  // (log_type, date), each naming its own state. The two older counts are still
  // read above so an older SERVER (which does not send the merged list) keeps
  // rendering something rather than nothing.
  const gaps = notifications?.attestation_gaps || [];
  // AN UNSIGNED AMENDMENT IS NOT AN UNFINISHED DAY.
  //
  // "never signed - still open and still yours to finish" is the sentence this
  // card sends for `unsigned`, and it is FALSE for an amendment: the CP signed
  // that log. A correction somebody else filed cleared the signature, and the
  // app was about to tell a man he failed to do a thing he did.
  //
  // Three states now, and the third names who corrected it and why -- he did
  // not create this and cannot act on it until he knows that.
  const gapsUnsigned = gaps.filter((g) => g.state === 'unsigned');
  const gapsUnaffirmed = gaps.filter((g) => g.state === 'unaffirmed');
  const gapsAmended = gaps.filter((g) => g.state === 'amendment_unsigned');

  // ONE RENDERER, in the shared module. This template interpolated the reason
  // raw and produced "…on 2026-08-14. Photo Review it and sign." — "Photo"
  // being the entire stored reason, glued to the next clause.
  const amendmentLine = (g) => amendmentSentence(g && g.amendment);
  // OLDEST FIRST. The server sorts newest-first for the count; the CP reads a
  // worklist, and the day most likely to be asked about — and the one the sweep
  // has had longest to not fix — belongs at the top of it.
  const gapsOldestFirst = [...gaps].reverse();
  const missingToolbox = notifications?.missing_toolbox_talk || [];
  // A WORKER ANSWERED YES TO "Injury / Incident last time?" AND NOTHING READ
  // IT. The pre-shift sheet has asked every worker since it existed; across 53
  // filed sheets on production there are four yes answers and `had_injury`
  // appeared in the server twice, both times inside a comment.
  const injuryReports = notifications?.injury_reports || [];
  const injuryDays = notifications?.injury_lookback_days || 14;
  const unaffirmedLogbooks = notifications?.unaffirmed_logbooks || 0;
  const visibleLogs = getVisibleLogTypes();
  // Which logs this job has, not which are done: that changes during the day.
  const chosen = selectedProject && String(selectedProject._id || selectedProject.id);
  useCover(user && (user.id || user._id), 'all', 'logbooks', !chosen || !requiredLogbooks || String(requiredLogbooks.project_id) !== chosen ? null : {
    title: 'Log Books', page: selectedProject.name || selectedProject.address, cards: visibleLogs.map((t) => ({ h: t.label })),
  });

  const StatusBadge = ({ status }) => {
    // A WEEKLY LOG THAT IS DONE FOR THE WEEK IS NOT "DONE TODAY", and saying
    // Done would claim a filing that did not happen on this date. "This week"
    // is the smallest true statement, and it is the one that stops a CP giving
    // the same talk five times.
    if (status === 'period_done') {
      return (
        <View style={[styles.badge, styles.badgeSubmitted]}>
          <CheckCircle size={12} strokeWidth={2} color={semantic.verified} />
          <Text style={[styles.badgeText, styles.badgeTextSubmitted]}>This week</Text>
        </View>
      );
    }
    if (status === 'submitted') {
      return (
        <View style={[styles.badge, styles.badgeSubmitted]}>
          <CheckCircle size={12} strokeWidth={2} color={semantic.verified} />
          <Text style={[styles.badgeText, styles.badgeTextSubmitted]}>Done</Text>
        </View>
      );
    }
    if (status === 'due') {        // one was filed today, and another worker still waits for his
      return (
        <View style={[styles.badge, styles.badgeDraft]}>
          <Text style={[styles.badgeText, styles.badgeTextDraft]}>Due</Text>
        </View>
      );
    }
    if (status === 'draft') {
      return (
        <View style={[styles.badge, styles.badgeDraft]}>
          <Text style={[styles.badgeText, styles.badgeTextDraft]}>Draft</Text>
        </View>
      );
    }
    if (!logsRead) {
      return (
        <View style={[styles.badge, styles.badgePending]}>
          <Text style={[styles.badgeText, styles.badgeTextPending]}>
            {notChecked === true ? 'Not checked' : 'Checking…'}
          </Text>
        </View>
      );
    }
    return (
      <View style={[styles.badge, styles.badgePending]}>
        <Text style={[styles.badgeText, styles.badgeTextPending]}>Pending</Text>
      </View>
    );
  };

  return (
    <AnimatedBackground>
      <SafeAreaView style={styles.container} edges={['top']}>
        {/* Header */}
        <View style={styles.header}>
          <HeaderBrand />
        </View>

        <ScrollView
          style={styles.scrollView}
          // The clearance this nav actually needs, derived from its own
          // styles rather than a literal sized by hand. The INSET is added
          // here because CpNav cannot see it, and it is the term that was
          // missing: on 3-button navigation it is ~48 rather than ~24, which
          // is where the old hardcoded number went negative and the pill
          // covered the last row.
          contentContainerStyle={[
            styles.scrollContent,
            { paddingBottom: insets.bottom + CP_NAV_CLEARANCE },
          ]}
          showsVerticalScrollIndicator={false}
        >
          {/* ═══ SINGLE HERO CARD: title + CP banner + project + scaffold ═══ */}
          <GlassCard style={styles.heroCard}>
            {/* Title section */}
            <Text style={styles.titleLabel}>COMPLIANCE</Text>
            <Text style={styles.titleText}>Log Books</Text>
            <View style={styles.dateRow}>
              <Calendar size={14} strokeWidth={1.5} color={colors.text.muted} />
              <Text style={styles.dateText}>{todayFormatted}</Text>
            </View>

            {readOnly ? (
              <View style={styles.cpBannerRow}>
                <Lock size={16} strokeWidth={1.5} color={colors.text.muted} />
                <Text style={styles.cpBannerText}>{PM_LOGBOOKS_NOTE}</Text>
              </View>
            ) : null}

            {/* CP name banner */}
            {!readOnly && cpName ? (
              <View style={styles.cpBannerRow}>
                <ShieldCheck size={16} strokeWidth={1.5} color={colors.primary} />
                <Text style={styles.cpBannerText}>
                  Signing as <Text style={styles.cpBannerName}>{cpName}</Text>
                </Text>
              </View>
            ) : null}

            {/* Divider */}
            <View style={styles.heroDivider} />

            {/* Project selector */}
            <Pressable
              style={styles.projectSelector}
              onPress={() => setShowProjectPicker(!showProjectPicker)}
            >
              <View style={styles.projectSelectorLeft}>
                <IconPod size={40}>
                  <Building2 size={18} strokeWidth={1.5} color={colors.text.secondary} />
                </IconPod>
                <View>
                  <Text style={styles.projectSelectorLabel}>PROJECT</Text>
                  <Text style={styles.projectSelectorName}>
                    {selectedProject?.name || 'Select a project'}
                  </Text>
                </View>
              </View>
              <ChevronDown
                size={18}
                strokeWidth={1.5}
                color={colors.text.muted}
                style={{ transform: [{ rotate: showProjectPicker ? '180deg' : '0deg' }] }}
              />
            </Pressable>

            {/* Project dropdown — inside the hero card */}
            {showProjectPicker && (
              <View style={styles.projectDropdown}>
                {projects.map((p) => (
                  <Pressable
                    key={p._id || p.id}
                    style={[
                      styles.projectOption,
                      (p._id || p.id) === (selectedProject?._id || selectedProject?.id) &&
                        styles.projectOptionActive,
                    ]}
                    onPress={() => handleProjectSelect(p)}
                  >
                    <Text style={styles.projectOptionText}>{p.name}</Text>
                    {(p._id || p.id) === (selectedProject?._id || selectedProject?.id) && (
                      <CheckCircle size={16} strokeWidth={1.5} color={semantic.verified} />
                    )}
                  </Pressable>
                ))}
              </View>
            )}

            {/* Under the job's name, where it is seen without scrolling. */}
            {notChecked && (
              <Pressable
                onPress={readAgain}
                style={({ pressed }) => [styles.notChecked, pressed && styles.logCardPressed]}
                accessibilityRole="button"
              >
                <AlertTriangle size={20} strokeWidth={1.75} color={semantic.attention} />
                <View style={{ flex: 1 }}>
                  <Text style={styles.notCheckedText}>
                    {notChecked === true ? 'Could not check. Tap to try again.' : 'Checking…'}
                  </Text>
                  {logsRead && <Text style={styles.notCheckedNote}>What you see here may be old.</Text>}
                </View>
              </Pressable>
            )}

            {/* WHAT IS ON SITE TODAY — one row per conditional logbook.
                Rendered from the server's `activations`, which come off
                LOGBOOK_TYPE_REGISTRY, so a fifth conditional type appears here
                on its own. Was a single hardcoded scaffold row. */}
            {/* The site switches are the CP's and the office's to set; a
                read-only viewer sees what is on through the tiles below.
                AN ADMIN READS LOGS AND STILL SETS THE SWITCHES: turning a log
                type on is configuring the job, not filling a log in, so
                `isAdminUser` (admin, or a "Same as admin" PM) keeps them. */}
            {(!readOnly || isAdminUser) && selectedProject && activations.length > 0 && (
              <>
                <View style={styles.heroDivider} />
                <Text style={styles.toggleGroupTitle}>On site today</Text>
                {activations.map((act) => {
                  // WHO MAY FLIP THIS ONE — a question about the LOG and
                  // the USER, and it used to ask only about the log.
                  //
                  // `act.activated_by !== 'admin'` is a fact about the log, so
                  // for an admin-activated type the control refused EVERY
                  // caller, including an actual admin. There is exactly one
                  // call site of logbookActivationAPI.set in the app, and it is
                  // behind this test — so `superintendent_log_active` and
                  // `hot_work_permitted` could not be switched on from any
                  // screen, on any project, by anybody. The server endpoint was
                  // correct the whole time and simply never reached.
                  //
                  // AND `available` IS THE THIRD FACT, on the dated row only.
                  // The hot-work DAY is the CP's to declare, but only where
                  // the office has filed the site's permit — "no permit, no
                  // day", which the server enforces and this mirrors. An
                  // unavailable day row is therefore not his either, and it
                  // borrows the admin-owned sentence below verbatim because it
                  // is the same message: the log exists, and an admin is who
                  // turns it on.
                  const mine = (act.activated_by !== 'admin' || isAdminUser)
                    && act.available !== false;
                  // DOES THIS STANDING ROW HAVE A DATED ROW BESIDE IT? If it
                  // does, "On" cannot mean "it is on your logbook list" — the
                  // permit being on puts nothing on his list until somebody
                  // declares a day, and that sentence would be false on every
                  // quiet morning. Read off the SERVER's rows, so a second
                  // dated type gets the right sentence with no change here.
                  const datedPeer = act.scope !== 'day' && activations.some(
                    (a) => a.log_type === act.log_type && a.scope === 'day',
                  );
                  return (
                    <View
                      key={`${act.log_type}:${act.scope || 'standing'}`}
                      style={styles.scaffoldToggleRow}
                    >
                      <HardHat size={18} strokeWidth={1.5} color={semantic.neutral} />
                      <View style={{ flex: 1 }}>
                        <Text style={styles.scaffoldToggleTitle}>{act.label}</Text>
                        <Text style={styles.scaffoldToggleDesc}>
                          {/* THREE STATES, not two. "Off, and not yours to
                              switch on" is a different fact from "off" — a CP
                              hunting for the hot-work log needs to know it
                              exists and who turns it on, not to find a dead
                              control.

                              A DATED ROW SAYS SO IN BOTH ITS OWN STATES. "On"
                              has to name the expiry or the CP will go looking
                              for the switch-off that killed the old hot-work
                              flag, and "off" has to say WHEN to switch on — a
                              day, not a condition. The blocked state is shared
                              with the admin-owned rows above, unchanged.

                              AND THE ROW ABOVE IT HAD TO STOP SAYING "it is on
                              your logbook list". For a type with a dated row
                              beside it that sentence is FALSE on every day
                              nobody declared: the permit is on, and the log is
                              not on his list. It says what it actually means
                              and points at the control that does put it
                              there. `dated_peer` is a fact about the SERVER's
                              rows, not a client-side list of log types. */}
                          {act.active
                            ? (act.scope === 'day'
                              ? 'On — on your list for today. It clears itself tomorrow'
                              : (datedPeer
                                ? 'On — allowed on this site. Declare the days below'
                                : 'On — it is on your logbook list'))
                            : (mine
                              ? (act.scope === 'day'
                                ? 'Off — switch on for the day hot work happens'
                                : 'Off — switch on when it starts')
                              : 'Off — an admin switches this one on')}
                        </Text>
                      </View>
                      <Pressable
                        onPress={() => (mine
                          ? handleToggleLogbook(act)
                          : toast.warning(
                            'An admin sets this one',
                            `${act.label} runs on a permit the office holds.`,
                          ))}
                        style={[styles.toggleBtn, act.active && styles.toggleBtnActive,
                          !mine && styles.toggleBtnLocked]}
                      >
                        <Text style={[styles.toggleBtnText, act.active && styles.toggleBtnTextActive]}>
                          {act.active ? 'ON' : 'OFF'}
                        </Text>
                      </Pressable>
                    </View>
                  );
                })}
              </>
            )}
          </GlassCard>

          {/* Missing toolbox talk alert */}
          {/* ── A WORKER SAID HE WAS HURT ──────────────────────────────
              ABOVE the toolbox card, and first of the notification cards,
              because it is the only one on this screen about a person rather
              than about a document.

              IT REPORTS AND DOES NOT INTERPRET. No severity, no "recordable"
              judgement — this is not an OSHA 300 determination and must not
              read like one. It names the man, his company, the day he said it
              and whether he also answered the PPE question. What it means is
              for whoever goes and asks him.

              NO BUTTON. Every other card here ends in "Open <log>", and there
              is no log to open: the sheet is filed and locked, and the action
              is to go and talk to him. A button that opened a read-only
              document would turn the one card that needs a person into another
              piece of paperwork. */}
          {injuryReports.length > 0 && (
            <GlassCard style={styles.notifCard}>
              <View style={styles.notifHeader}>
                <Bell size={16} strokeWidth={1.5} color={semantic.critical} />
                <Text style={styles.notifTitle}>
                  {injuryReports.length} injury or incident reported
                  {' '}on the pre-shift sheet in the last {injuryDays} days
                </Text>
              </View>
              {injuryReports.slice(0, 4).map((r, i) => (
                <Text key={`${r.logbook_id}:${r.worker_id || i}`} style={styles.notifWorker}>
                  • {r.worker_name || 'A worker'}
                  {r.company ? ` (${r.company})` : ''} — {r.date}
                  {r.inspected_ppe === 'no' ? ' · PPE not inspected' : ''}
                </Text>
              ))}
              {injuryReports.length > 4 && (
                <Text style={styles.notifMore}>+{injuryReports.length - 4} more</Text>
              )}
            </GlassCard>
          )}

          {missingToolbox.length > 0 && (
            <GlassCard style={styles.notifCard}>
              <View style={styles.notifHeader}>
                <Bell size={16} strokeWidth={1.5} color={semantic.attention} />
                <Text style={styles.notifTitle}>
                  {missingToolbox.length} worker{missingToolbox.length > 1 ? 's' : ''} missing Tool Box Talk this week
                </Text>
              </View>
              {/* The parentheses are CONDITIONAL. The company is per-project
                  and can legitimately be absent — an unpaired worker — and
                  "Andre Duval ()" reads as a rendering fault rather than as
                  missing data. No company, no brackets. */}
              {missingToolbox.slice(0, 3).map((w, i) => (
                <Text key={i} style={styles.notifWorker}>
                  • {w.worker_name}{w.company ? ` (${w.company})` : ''}
                </Text>
              ))}
              {missingToolbox.length > 3 && (
                <Text style={styles.notifMore}>+{missingToolbox.length - 3} more</Text>
              )}
              {!readOnly && (
                <GlassButton
                  title="Open Tool Box Talk"
                  onPress={() => handleOpenLog('toolbox_talk')}
                  style={styles.notifBtn}
                />
              )}
            </GlassCard>
          )}

          {/* Unaffirmed-signature alert — a filed logbook whose CP signature was
              inherited but never affirmed for that document. Same attention
              channel as the toolbox alert; an honest deficiency, not a block. */}
          {/* ── ONE CARD, TWO STATES ────────────────────────────────────────
              This replaced TWO cards that counted the same rows. A daily log
              carrying `cp_signature: {}` matched both detectors, so three rows
              on 588 Thomas showed as "3 filed without an affirmed signature"
              AND "3 days worked but never signed", tapping to opposite ends of
              the same list. Twice the noise, none of the extra signal — and a
              fifth card would have added to the treatment drift followups.md
              already logs on this screen.

              THE STATE IS NAMED PER ROW because the two need DIFFERENT actions,
              and that is the whole reason to distinguish them:

                never signed  -> he signs it. Ordinary unfinished work.
                not affirmed  -> a signature IS on it; he opens it and affirms
                                 it for that document. Telling him to SIGN would
                                 make him think the app lost the signature he
                                 already gave, and he would sign again — which
                                 is the one thing this copy must not cause. */}
          {/* NO WINDOW ON THIS LIST, DELIBERATELY. `attestation_gaps` is not
              filtered to today, to this week, or to anything else: an unsigned
              log does not stop being unsigned because the calendar moved, and a
              screen that drops it the next morning makes it invisible by
              construction — which is how three of these sat for three weeks at
              588 Thomas. It is capped only by the detector's own 200.

              AND EVERY ROW IS A DOOR. A count that opens the oldest gets the CP
              to one of them; he then has to fix it, wait for a refetch, and tap
              again to discover the second. The list is the worklist. */}
          {gaps.length > 0 && (
            <GlassCard style={styles.notifCard}>
              <View style={styles.notifHeader}>
                <AlertTriangle size={16} strokeWidth={1.5} color={semantic.attention} />
                <Text style={styles.notifTitle}>
                  {gaps.length} filed log{gaps.length > 1 ? 's' : ''}{' '}
                  {gapsAmended.length === gaps.length
                    ? 'with a correction to sign' : 'needing your attention'}
                </Text>
              </View>
              {gapsUnsigned.length > 0 && (
                <Text style={styles.notifWorker}>
                  {gapsUnsigned.length} never signed — still open and still yours
                  to finish.
                </Text>
              )}
              {gapsUnaffirmed.length > 0 && (
                <Text style={styles.notifWorker}>
                  {gapsUnaffirmed.length} signed but not affirmed for that day —
                  open {gapsUnaffirmed.length > 1 ? 'each' : 'it'} and tap your
                  signature to affirm it. You do not need to sign again.
                </Text>
              )}
              {/* NOT "you never signed this". He did. One line per amendment,
                  because each carries its own reason and its own author, and a
                  count would tell him a correction exists without telling him
                  what it was or who made it. */}
              {gapsAmended.map((g) => (
                <Text style={styles.notifWorker} key={`amd:${g.log_type}:${g.date}`}>
                  {gapDate(g.date)} — {amendmentLine(g)}
                </Text>
              ))}
              {gapsOldestFirst.map((g) => (
                <Pressable
                  key={`${g.log_type}:${g.date}`}
                  onPress={() => handleOpenGap(g)}
                  style={({ pressed }) => [styles.gapRow, pressed && styles.gapRowPressed]}
                >
                  <Text style={styles.gapRowDate}>{gapDate(g.date)}</Text>
                  <View style={styles.gapRowName}>
                    <Text style={styles.gapRowLabel}>{gapLabel(g.log_type)}</Text>
                    <Text style={styles.gapRowState}>
                      {g.state === 'amendment_unsigned' ? 'correction to sign'
                        : (g.state === 'unsigned' ? 'never signed' : 'not affirmed')}
                    </Text>
                  </View>
                  <ChevronRight size={14} strokeWidth={1.5} color={colors.text.muted} />
                </Pressable>
              ))}
            </GlassCard>
          )}

          {/* OLDER SERVER FALLBACK. A server that predates `attestation_gaps`
              sends only the two counts; without this its CP would lose the
              cards entirely. Suppressed the moment the merged list arrives, so
              nothing is ever double-counted on a current pair. */}
          {gaps.length === 0 && (unaffirmedLogbooks > 0 || staleUnsigned > 0) && (
            <Pressable onPress={staleUnsigned > 0 ? handleOpenStaleUnsigned : handleOpenUnaffirmed}>
              <GlassCard style={styles.notifCard}>
                <View style={styles.notifHeader}>
                  <AlertTriangle size={16} strokeWidth={1.5} color={semantic.attention} />
                  <Text style={styles.notifTitle}>
                    {Math.max(unaffirmedLogbooks, staleUnsigned)} filed log
                    {Math.max(unaffirmedLogbooks, staleUnsigned) > 1 ? 's' : ''} with no valid signature
                  </Text>
                </View>
                <Text style={styles.notifWorker}>
                  Tap to open and deal with the signature.
                </Text>
              </GlassCard>
            </Pressable>
          )}

          {/* LATE ARRIVALS, two cases (backend/lib/late_arrivals.py).
              A crew the signed Daily Jobsite Log has NO card for opens a
              correction, and this is the one tap left: open it, check it,
              sign it. A man whose crew IS on the log is already RECORDED on the
              signed log as arrived-after-signing, and that card only says so --
              it has nothing to tap because there is nothing to sign. */}
          {lateArrivals && (lateArrivals.late_workers || []).length > 0 && (
            <GlassCard onPress={() => handleOpenLog('daily_jobsite')} style={styles.notifCard}>
              <View style={styles.notifHeader}>
                <AlertTriangle size={16} strokeWidth={1.5} color={semantic.attention} />
                <Text style={styles.notifTitle}>
                  {lateArrivals.late_workers.length === 1
                    ? tLate('correctionTitleOne')
                    : tLate('correctionTitle').replace('{n}', String(lateArrivals.late_workers.length))}
                </Text>
              </View>
              <Text style={styles.notifWorker}>
                {tLate('correctionBody').replace(
                  '{crews}',
                  [...new Set(lateArrivals.late_workers.map((w) => w.company).filter(Boolean))].join(', ') || tLate('newCrews'),
                )}
              </Text>
            </GlassCard>
          )}
          {lateArrivals && (lateArrivals.late_workers || []).length === 0
            && (lateArrivals.recorded_workers || []).length > 0 && (
            <GlassCard style={styles.notifCard}>
              <View style={styles.notifHeader}>
                <Text style={styles.notifTitle}>
                  {lateArrivals.recorded_workers.length === 1
                    ? tLate('recordedTitleOne')
                    : tLate('recordedTitle').replace('{n}', String(lateArrivals.recorded_workers.length))}
                </Text>
              </View>
              <Text style={styles.notifWorker}>{tLate('recordedBody')}</Text>
            </GlassCard>
          )}

          {/* Check-in review entry point. Lives here because /logbooks/* is
              the only area a CP is allowed on (see the guard in _layout.jsx),
              so this is how a CP reaches the approve / send-home decision
              from their own login. */}
          {flagged.count > 0 && (
            <GlassCard onPress={() => router.push(
              flagged.projectId ? `/logbooks/review?projectId=${flagged.projectId}` : '/logbooks/review'
            )}
  style={styles.notifCard}>
                <View style={styles.notifHeader}>
                  <ShieldAlert size={16} strokeWidth={1.5} color={semantic.attention} />
                  <Text style={styles.notifTitle}>Check-In Review</Text>
                </View>
                <Text style={styles.notifWorker}>
                  {flagged.count} check-in{flagged.count > 1 ? 's' : ''} to review — {flaggedReasonSummary(flagged)}
                </Text>
              </GlassCard>
          )}

          {/* Log book cards */}
          {loading ? (
            <View style={styles.loadingCenter}>
              <ActivityIndicator size="large" color={colors.text.primary} />
              <Text style={styles.loadingText}>Loading log books...</Text>
            </View>
          ) : (
            <View style={styles.logList}>
              <SectionLabel label="TODAY'S LOG BOOKS" />

              {visibleLogs.length === 0 ? (
                <GlassCard style={styles.emptyCard}>
                  <CheckCircle size={32} strokeWidth={1.5} color={colors.text.muted} />
                  <Text style={styles.emptyText}>All caught up! No logbooks needed right now.</Text>
                </GlassCard>
              ) : (
                visibleLogs.map((logType) => {
                  const Icon = typeof logType.icon === 'string' ? (ICON_MAP[logType.icon] || ClipboardList) : logType.icon;
                  // BY DATE FIRST, THEN BY PERIOD. A log filed TODAY reads
                  // Done whatever the cadence says -- he did it, and the screen
                  // must not argue. It is only the "nothing today" case the
                  // period is allowed to speak to, which is the case the old
                  // read got wrong six mornings out of seven.
                  const status = cadenceStatus(
                    periods, logType.key, getLogStatus(logType.key));
                  const cadence = cadenceLabel(periods, logType.key);
                  const photoTarget = filedPhotoTarget(logType.key);
                  // ── A THIRD STATE, NOT A HIDDEN ROW ────────────────────
                  //
                  // BC 3301.13.13 is the construction superintendent's OWN
                  // record, and the server refuses a filing from anybody the
                  // project did not register — on create, and on PUT ONLY AT
                  // SUBMIT. So a tile that simply opened the editor let a man
                  // fill the whole log and meet the refusal at the end of his
                  // day, on a document due before he leaves the site. On 588
                  // Thomas that was 8 of the 9 accounts that can see it.
                  //
                  // AND IT IS NOT HIDDEN, for the reason getVisibleLogTypes
                  // already gives about a type it has no label for: "A
                  // required log the CP cannot open is worse than an ugly
                  // label." A CP who cannot see the log cannot see that it
                  // EXISTS or learn who owns it — and on a project with no
                  // registration at all the server withholds it from nobody,
                  // so a hidden tile would be plainly wrong there too.
                  //
                  // SAME SHAPE AS THE ACTIVATION ROWS above, which say "Off —
                  // an admin switches this one on" rather than showing a dead
                  // control: the row names the state, and the tap names the
                  // person.
                  //
                  // TWO FACTS, NOT ONE. Whose log it is stays true after it is
                  // filed, so the LINE is shown either way — but a filed log
                  // opens to FiledLogView, and reading a statutory record is
                  // not filing one. The padlock is about the tap, and the tap
                  // is only refused while there is still a log to fill in.
                  const notHis = !mayFile(rights, logType.key);
                  // A PM's tile opens a FILED log and nothing else; until then
                  // the line says so rather than naming a filer he cannot be.
                  const whoseLine = readOnly
                    ? (status === 'submitted' ? 'Filed — tap to read'
                      : (status === 'period_done' ? 'Filed this week' : (logsRead ? 'Not filed yet' : (notChecked === true ? 'Not checked' : 'Checking…'))))
                    : whoFilesLabel(rights, logType.key);
                  const openable = readOnly
                    ? pmMayOpen(status)
                    : (!notHis || status === 'submitted');
                  return (
                    <React.Fragment key={logType.key}>
                    <SoftBox
                      kind="card"
                      onPress={() => handleOpenLog(logType.key)}
                      accessibilityRole="button"
                      accessibilityLabel={whoseLine
                        ? `${openable ? 'Open ' : ''}${logType.label} — ${whoseLine}`
                        : `Open ${logType.label}`}
                      contentStyle={styles.logCard}
                    >
                      <View style={[styles.logIcon, { backgroundColor: logType.bg || (logType.color + '26') }]}>
                        <Icon size={22} strokeWidth={1.5} color={logType.color} />
                      </View>
                      <View style={styles.logInfo}>
                        <Text style={styles.logLabel}>{logType.label}</Text>
                        {/* The whose-log line REPLACES the subtitle rather than
                            joining it: both describe the same document, and
                            two lines of small print is how a CP stops reading
                            either. The subtitle here is "BC 3301.13.13 — the
                            superintendent's own record", which the line says
                            in words that also name him. */}
                        <Text style={styles.logSubtitle}>
                          {whoseLine || cadence || logType.subtitle}
                        </Text>
                      </View>
                      <View style={styles.logRight}>
                        <StatusBadge status={status === 'submitted' && !readOnly && stillOwed(periods, logType.key) ? 'due' : status} />
                        {openable ? (
                          <ChevronRight size={16} strokeWidth={1.5} color={colors.text.muted} />
                        ) : (
                          <Lock size={16} strokeWidth={1.5} color={colors.text.muted} />
                        )}
                      </View>
                    </SoftBox>
                    {/* A SECOND ROW, NOT A BUTTON INSIDE THE FIRST.
                        Every other route on this screen goes to the editor,
                        and this is the one that does not — so it is its own
                        target rather than a nested Pressable whose press a
                        parent Pressable may swallow. It appears only on a
                        FILED log of a type that carries photographs, which is
                        exactly the population the append route serves. */}
                    {!!photoTarget && (
                      <Pressable
                        onPress={() => router.push(`/logbooks/photos?logbookId=${photoTarget}`)}
                        style={({ pressed }) => [styles.photosLink, pressed && styles.logCardPressed]}
                        accessibilityRole="button"
                        accessibilityLabel={`Add photographs to ${logType.label}`}
                      >
                        <Camera size={16} strokeWidth={1.75} color={colors.text.muted} />
                        <Text style={styles.photosLinkText}>Photographs</Text>
                        <ChevronRight size={14} strokeWidth={1.5} color={colors.text.muted} />
                      </Pressable>
                    )}
                    </React.Fragment>
                  );
                })
              )}

              {toolboxDoneThisWeek && (
                <SoftBox
                  kind="card"
                  onPress={() => handleOpenLog('toolbox_talk')}
                  style={styles.logCardDone}
                  contentStyle={styles.logCard}
                >
                  <View style={[styles.logIcon, { backgroundColor: withAlpha(colors.primary, 0.15) }]}>
                    <BookOpen size={22} strokeWidth={1.5} color={colors.primary} />
                  </View>
                  <View style={styles.logInfo}>
                    <Text style={styles.logLabel}>Tool Box Talk</Text>
                    <Text style={styles.logSubtitle}>Completed this week</Text>
                  </View>
                  <View style={styles.logRight}>
                    <StatusBadge status="submitted" />
                    <ChevronRight size={16} strokeWidth={1.5} color={colors.text.muted} />
                  </View>
                </SoftBox>
              )}
            </View>
          )}

          {/* Completion bar */}
          {!loading && logsRead && selectedProject && (
            <GlassCard style={styles.summaryCard}>
              <Text style={styles.summaryTitle}>Today's Completion</Text>
              <View style={styles.summaryRow}>
                {(() => {
                  // ── HIS DAY, NOT THE PROJECT'S ────────────────────────
                  // "Today's Completion" is the bar on the CP's own screen and
                  // it counts work he can do. A log the server will not let
                  // him file can never leave the numerator, so counting it in
                  // the denominator gives him a bar that is permanently short
                  // through no act of his — and a progress bar that cannot
                  // reach the end is one he stops reading, including on the
                  // days it is telling him something.
                  //
                  // The tile stays on the list above either way; this is only
                  // about arithmetic he is measured by.
                  // AND A WEEKLY LOG LEAVES THE DENOMINATOR ONCE IT IS DONE
                  // FOR ITS WEEK. Counting it every day gave the CP a bar that
                  // could not reach the end through no act of his -- the same
                  // reasoning the whose-log filter above already applies, on
                  // the other axis.
                  const countable = visibleLogs.filter(
                    (lt) => mayFile(rights, lt.key)
                      && periodSatisfied(periods, lt.key) !== true);
                  const submitted = countable.filter(lt => getLogStatus(lt.key) === 'submitted').length;
                  const total = countable.length;
                  const pct = total > 0 ? Math.round((submitted / total) * 100) : 0;
                  return (
                    <>
                      <View style={styles.summaryBar}>
                        <View style={[styles.summaryBarFill, { width: `${pct}%` }]} />
                      </View>
                      <Text style={styles.summaryCount}>{submitted}/{total}</Text>
                    </>
                  );
                })()}
              </View>
            </GlassCard>
          )}

          {/* Running-bundle self-report — lets a CP-role user confirm which JS is
              live on THEIR screen (they can't reach the admin screen's marker). */}
          <BuildMarker />
        </ScrollView>

        {/* CHECK-IN QR MOVED TO CpNav. It lived here as a card in the log-book
            list, which put a tool the CP reaches for AT A GATE inside a screen
            he reads at a desk. The nav carries it now, on every CP screen, and
            the modal resolves its own project rather than borrowing this
            screen's — see CheckinQrModal. Deliberately not left in both
            places: two entry points to one sheet is how they drift. */}
        {/* A PM's way back is his own nav, not the CP's (whose Dashboard
            is this screen) — at either access level. */}
        {canOpenLogBooksTile(user) ? <FloatingNav /> : <CpNav />}
      </SafeAreaView>
    </AnimatedBackground>
  );
}

function buildStyles(colors, isDark) {
  const divider = isDark ? withAlpha('#ffffff', 0.05) : withAlpha('#000000', 0.06);

  return StyleSheet.create({
    container: { flex: 1 },
    header: {
      flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
      paddingHorizontal: spacing.lg, paddingVertical: spacing.md,
    },
    logoText: {
      ...typography.label, fontSize: 18, color: colors.text.primary, letterSpacing: 6,
    },
    scrollView: { flex: 1 },
    // paddingBottom is set INLINE at the ScrollView, from
    // insets.bottom + CP_NAV_CLEARANCE. Nothing here, so there is no
    // second number to drift from the first.
    scrollContent: { padding: spacing.lg },

    // ── Hero card (single merged card) ──
    heroCard: { marginBottom: spacing.md },
    titleLabel: { ...typography.label, color: colors.text.muted, marginBottom: spacing.xs },
    titleText: { fontSize: 28, fontFamily: typography.display, fontWeight: '800', color: colors.text.primary, marginBottom: spacing.xs },
    dateRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.xs },
    dateText: { fontSize: 13, color: colors.text.muted },

    cpBannerRow: {
      flexDirection: 'row', alignItems: 'center', gap: spacing.sm,
      marginTop: spacing.md,
    },
    cpBannerText: { fontSize: 14, color: colors.text.secondary },
    cpBannerName: { color: colors.text.primary, fontWeight: '500' },

    heroDivider: {
      height: 1, backgroundColor: divider,
      marginVertical: spacing.md,
    },

    projectSelector: {
      flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
      paddingVertical: spacing.sm,
    },
    projectSelectorLeft: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
    projectSelectorLabel: { ...typography.label, color: colors.text.muted, marginBottom: 2 },
    projectSelectorName: { fontSize: 15, color: colors.text.primary, fontWeight: '500' },
    projectDropdown: {
      marginTop: spacing.sm, borderRadius: borderRadius.lg, overflow: 'hidden',
      borderWidth: 1, borderColor: divider,
    },
    projectOption: {
      flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
      padding: spacing.md,
      borderBottomWidth: 1, borderBottomColor: divider,
    },
    projectOptionActive: { backgroundColor: withAlpha(colors.primary, 0.1) },
    projectOptionText: { fontSize: 15, color: colors.text.primary },

    notChecked: {
      flexDirection: 'row', alignItems: 'center', gap: spacing.md,
      minHeight: 56, padding: spacing.md, marginTop: spacing.md,
      borderRadius: borderRadius.lg, borderWidth: 1,
      borderColor: semantic.attentionBorder, backgroundColor: semantic.attentionBg,
    },
    notCheckedText: { fontSize: 16, fontWeight: '600', color: colors.text.primary },
    notCheckedNote: { fontSize: 14, color: colors.text.secondary, marginTop: 2 },

    // ── Scaffold toggle (inside hero card) ──
    toggleGroupTitle: {
      fontSize: 12, fontWeight: '600', color: colors.text.muted,
      textTransform: 'uppercase', letterSpacing: 1, marginBottom: spacing.sm,
    },
    scaffoldToggleRow: {
      flexDirection: 'row', alignItems: 'center', gap: spacing.md,
      paddingVertical: spacing.xs,
    },
    scaffoldToggleTitle: { fontSize: 14, fontWeight: '500', color: colors.text.primary },
    scaffoldToggleDesc: { fontSize: 12, color: colors.text.muted, marginTop: 2 },
    toggleBtn: {
      paddingHorizontal: spacing.md, paddingVertical: spacing.xs,
      borderRadius: borderRadius.md,
      borderWidth: 1, borderColor: colors.border.medium,
      backgroundColor: isDark ? withAlpha('#ffffff', 0.05) : withAlpha('#000000', 0.04),
    },
    // A control that is not this user's to press reads as unavailable rather
    // than as OFF — it still responds, and what it says is who owns it.
    toggleBtnLocked: { opacity: 0.5 },
    toggleBtnActive: {
      backgroundColor: semantic.attentionBg,
      borderColor: semantic.attentionBorder,
    },
    toggleBtnText: { fontSize: 12, fontWeight: '600', color: colors.text.muted },
    toggleBtnTextActive: { color: semantic.attention },

    notifCard: {
      marginBottom: spacing.md, padding: spacing.md,
      backgroundColor: semantic.attentionBg, borderColor: semantic.attentionBorder,
    },
    notifHeader: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, marginBottom: spacing.sm },
    notifTitle: { fontSize: 14, fontWeight: '500', color: semantic.attention, flex: 1 },
    notifWorker: { fontSize: 13, color: colors.text.secondary, marginBottom: 2, paddingLeft: spacing.sm },
    // One gap row. The date leads because that is what an inspector asks about.
    gapRow: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: spacing.sm,
      paddingVertical: spacing.sm,
      paddingLeft: spacing.sm,
      borderTopWidth: 1,
      // The screen already has a divider, and it is theme-aware; a hand-written
      // white would be invisible in light mode.
      borderTopColor: divider,
    },
    gapRowPressed: { opacity: 0.8 },  // same press feedback as the log cards
    gapRowDate: { fontSize: 14, fontWeight: '600', color: colors.text.primary, minWidth: 58 },
    gapRowName: { flex: 1 },
    gapRowLabel: { fontSize: 16, color: colors.text.primary },
    gapRowState: { fontSize: 14, color: semantic.attention },
    notifMore: { fontSize: 12, color: colors.text.muted, paddingLeft: spacing.sm, marginBottom: spacing.sm },
    notifBtn: { marginTop: spacing.sm },

    loadingCenter: { alignItems: 'center', paddingVertical: spacing.xxl, gap: spacing.md },
    loadingText: { fontSize: 14, color: colors.text.muted },
    sectionLabel: { ...typography.label, color: colors.text.muted, marginBottom: spacing.md, marginTop: spacing.sm },
    logList: { gap: spacing.sm, marginBottom: spacing.lg },

    logCard: {
      flexDirection: 'row', alignItems: 'center',
      padding: spacing.md, gap: spacing.md,
    },
    logCardDone: { opacity: 0.5 },
    logCardPressed: { opacity: 0.8 },
    logIcon: { width: 48, height: 48, borderRadius: borderRadius.lg, alignItems: 'center', justifyContent: 'center' },
    logInfo: { flex: 1 },
    logLabel: { fontSize: 15, fontWeight: '500', color: colors.text.primary, marginBottom: 2 },
    logSubtitle: { fontSize: 12, color: colors.text.muted },
    logRight: { alignItems: 'flex-end', gap: spacing.xs },
    photosLink: {
      flexDirection: 'row', alignItems: 'center', gap: spacing.sm,
      marginTop: -spacing.xs, marginLeft: spacing.lg,
      paddingVertical: spacing.sm, paddingHorizontal: spacing.md,
      borderRadius: borderRadius.lg,
      borderWidth: 1, borderColor: colors.glass.border,
    },
    photosLinkText: { flex: 1, fontSize: 13, color: colors.text.muted },

    badge: {
      flexDirection: 'row', alignItems: 'center', gap: 4,
      paddingHorizontal: spacing.sm, paddingVertical: 3, borderRadius: borderRadius.full,
    },
    badgeSubmitted: { backgroundColor: semantic.verifiedBg },
    badgeDraft: { backgroundColor: semantic.attentionBg },
    badgePending: { backgroundColor: isDark ? withAlpha('#ffffff', 0.06) : withAlpha('#000000', 0.04) },
    badgeText: { fontSize: 11, fontWeight: '500' },
    badgeTextSubmitted: { color: semantic.verified },
    badgeTextDraft: { color: semantic.attention },
    badgeTextPending: { color: colors.text.muted },

    emptyCard: { alignItems: 'center', padding: spacing.xl, gap: spacing.md },
    emptyText: { fontSize: 14, color: colors.text.muted, textAlign: 'center' },

    summaryCard: { padding: spacing.md },
    summaryTitle: { fontSize: 13, color: colors.text.muted, marginBottom: spacing.sm },
    summaryRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
    summaryBar: {
      flex: 1, height: 6,
      backgroundColor: isDark ? withAlpha('#ffffff', 0.08) : withAlpha('#000000', 0.06),
      borderRadius: 3, overflow: 'hidden',
    },
    summaryBarFill: { height: '100%', backgroundColor: semantic.verified, borderRadius: 3 },
    summaryCount: { fontSize: 14, fontWeight: '500', color: colors.text.secondary },
  });
}
