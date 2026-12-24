import React, { useState, useEffect, useMemo } from 'react';
import { View, Text, StyleSheet, ScrollView, Pressable, Dimensions, Image, Animated } from 'react-native';
import { useRouter } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import {
  Users,
  Building2,
  MapPin,
  UserCog,
  Smartphone,
  Cloud,
  ClipboardList,
  Shield,
  Plus,
  Sparkles,
  X,
  ChevronDown,
  ChevronUp,
  ChevronRight,
} from 'lucide-react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import AnimatedBackground from '../src/components/AnimatedBackground';
import { GlassCard, StatCard, IconPod } from '../src/components/GlassCard';
import GlassButton from '../src/components/GlassButton';
import { DashboardSkeleton, StatCardSkeleton } from '../src/components/GlassSkeleton';
import FloatingNav from '../src/components/FloatingNav';
import OfflineIndicator from '../src/components/OfflineIndicator';
import SyncButton from '../src/components/SyncButton';
import { auraRim, auraShadow } from '../src/styles/aura';
import CardSheen from '../src/components/CardSheen';
import { PanelSurface, PillSurface, usePressAnim, pressShift } from '../src/components/SoftPanel';
import SectionLabel from '../src/components/SectionLabel';
import { useToast } from '../src/components/Toast';
import { useAuth, isCompanyAdmin, isAccountAdmin } from '../src/context/AuthContext';
import { useTheme } from '../src/context/ThemeContext';
import { workersAPI, projectsAPI, checkinsAPI } from '../src/utils/api';
import { cacheProjectList, readCachedProjectList, peekCachedProjectList } from '../src/utils/projectCache';
import { dayName as dayNameOf, longDate } from '../src/utils/plainDates';
import { useCover, coverOfJobs } from '../src/hooks/useCover';
import OfflineNotice from '../src/components/OfflineNotice';
import { settleFetch, isOfflineError } from '../src/utils/offlineState';
import apiClient from '../src/utils/api';
import { spacing, borderRadius, typography } from '../src/styles/theme';
import HeaderBrand from '../src/components/HeaderBrand';
import { useIsDesktop } from '../src/hooks/useIsDesktop';
import { useCheckIns } from '../src/hooks/useCheckIns';
import { semantic, chrome, border, surface, text } from '../src/styles/semanticColors';

// A PM (Site Manager) has one tool here: connecting their own WhatsApp, which
// lives in Integrations. Without this tile the screen is reachable only by
// typing its Expo Router path: A ROUTE WITH NO LINK IS NOT SHIPPED. The
// `levelog://` deep link is registered (app.json `scheme`) but a messaging app
// does not render a custom scheme as tappable, and there is no https App Link
// to fall back on — `android.intentFilters` is null. So the entry point ships
// with the screen or the screen is not reachable.
const pmActions = [
  { title: 'Integrations', subtitle: 'Your WhatsApp', path: '/admin/integrations', icon: Cloud },
];

// A PM with full access gets the admin tools, less User Mgmt: managing users
// and admins stays with an admin.
const adminActionsFor = (user) => (isAccountAdmin(user)
  ? adminActions : adminActions.filter((a) => a.path !== '/admin/users'));

const isPmUser = (user) => String((user || {}).role || '').trim().toLowerCase() === 'pm';

const adminActions = [
  { title: 'User Mgmt', subtitle: 'CPs & workers', path: '/admin/users', icon: UserCog },
  { title: 'Checklists', subtitle: 'Safety & inspection', path: '/admin/checklists', icon: ClipboardList },
  { title: 'Site Devices', subtitle: 'Kiosk credentials', path: '/admin/site-devices', icon: Smartphone },
  { title: 'Integrations', subtitle: 'Dropbox & WhatsApp', path: '/admin/integrations', icon: Cloud },
  // NO 'Outside supers' TILE, and the screen behind it is gone too (operator
  // ruling, 2026-10-08: "DELETE THE TAB. There is no such case. A
  // superintendent with no account cannot file any logbook, so recording one
  // serves nothing"). The tile was already narrowed from 'Superintendents' to
  // the one case User Management could not cover — a super with no account,
  // another company's on a joint site — on the understanding that the tab
  // would retire once the project screen grew an entry for it.
  //
  // THE RULING WITHDREW THE CASE INSTEAD OF WAITING FOR THAT SECTION, and the
  // reading was checked before the deletion: the BC 3301.13.13 filing gate
  // matches a signer by ACCOUNT LINK or by licence number, and the licence
  // side reads `cs_license_number` / `license_number` off the signer while the
  // licence actually lives on the user document as
  // `dob_superintendent_number` — present on 0 user rows under either of the
  // two names it looks for. So an account-less registration admits nobody; it
  // only REFUSES everybody on the project, while still satisfying the
  // activation gate. Platform-wide there is one registration and it is linked.
  //
  // Registration is managed only from User Management — the 'Registration'
  // control on a superintendent's row, which writes the SAME cs_registrations
  // rows through the SAME `_register_cs_on_project`. The collection, the
  // filing gate and the activation gate are untouched. The `HardHat` import
  // goes with the tile: unlike `Smartphone`, which the Device Check removal
  // kept for Site Devices, nothing else on this screen used it.
  { title: 'Safety Staff', subtitle: 'SSC / SSM registry', path: '/admin/safety-staff', icon: Shield },
  // NO 'Device Check' TILE, and the screen behind it is gone too (operator
  // ruling, 2026-10-07: "remove the tile. Nothing depends on it, and it can't
  // run on the device it was built for"). It read six viewer capabilities off
  // a 1x1 WebView and wrote nothing anywhere — the only egress was a share
  // sheet the reader tapped. The reason it gave for existing was the site
  // device, a locked-down tablet that may never take a Play Store update; but
  // a `site_device` session is held inside /site/* by
  // src/utils/inspectorConfinement.js and cannot reach /admin/* at all, so it
  // could never run on the device it named. See the commit for the full note.
];

// 2-column grid tile
const ActionTile = ({ action, onPress, tileWidth }) => {
  const { colors, isDark } = useTheme();
  const s = buildStyles(colors, isDark);
  const [isHovered, setIsHovered] = useState(false);
  const [fingerDown, setFingerDown] = useState(false);
  const anim = usePressAnim(fingerDown);
  const Icon = action.icon;
  return (
    <Pressable
      onPress={onPress}
      onHoverIn={() => setIsHovered(true)}
      onHoverOut={() => setIsHovered(false)}
      onPressIn={() => setFingerDown(true)}
      onPressOut={() => setFingerDown(false)}
      style={[{ width: tileWidth }, isHovered && !fingerDown && { transform: [{ translateY: -2 }] }]}
    >
      {/* a soft raised tile: the surface is a picture behind the content, so it is always as big as the content */}
      <View style={[s.actionTile, { position: 'relative', minHeight: 96 }]}>
        <PanelSurface kind="card" anim={anim} />
        <Animated.View style={[{ alignItems: 'flex-start', gap: spacing.xs, position: 'relative' }, pressShift(anim)]}>
          <IconPod size={40} style={s.actionIcon}>
            <Icon size={18} strokeWidth={1.5} color={colors.text.secondary} />
          </IconPod>
          <Text style={[s.actionTitle, { color: colors.text.primary }]} numberOfLines={1} adjustsFontSizeToFit minimumFontScale={0.7}>{action.title}</Text>
          <Text style={[s.actionSubtitle, { color: colors.text.muted }]} numberOfLines={2} adjustsFontSizeToFit minimumFontScale={0.7}>{action.subtitle}</Text>
        </Animated.View>
      </View>
    </Pressable>
  );
};

// Exposure card key → the matching per-project field on dob-summary's
// by_project map. 'never' is absent: never-synced is derived from the projects
// payload (last_dob_sync_at), which dob-summary does not carry.
const EXPOSURE_FIELD = {
  violations: 'open_violations',
  permits: 'permits_expiring',
  complaints: 'open_complaints',
};

// ── Desktop portfolio-triage surface (RN-Web >=1024). Layout only; colors
//    come from semantic tokens inline so they stay theme-aware. Mobile never
//    renders any of this. ──────────────────────────────────────────────────
const deskStyles = StyleSheet.create({
  rollupRow: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.lg, marginBottom: spacing.lg },
  rollupSlot: { flex: 1, minWidth: 190 },
  rollupCard: { paddingVertical: spacing.lg, paddingHorizontal: spacing.lg, minHeight: 96, position: 'relative' },
  rollupNumber: { fontSize: 40, fontFamily: typography.num, fontWeight: '600', letterSpacing: -1 },
  rollupLabel: { fontSize: typography.sizes.sm, marginTop: spacing.xs },
  // Expand affordance — only rendered on cards that actually have something
  // to expand (count > 0), so a zero card carries no interactive signal.
  rollupFoot: { flexDirection: 'row', alignItems: 'center', gap: 4, marginTop: spacing.sm },
  rollupFootText: { fontSize: 11, fontWeight: '600', letterSpacing: 0.4, textTransform: 'uppercase' },

  // ── Accordion panel: opens BELOW the 4-card row, full width, so the list
  //    gets the whole shelf instead of being crushed into one 190px column.
  //    This is what fills the empty space — no filler widgets.
  expandPanel: {
    // a pressed-in well that grows with the list; the margin keeps its soft edge clear of the cards above and below
    marginTop: spacing.sm, marginBottom: spacing.xl, paddingVertical: spacing.sm, minHeight: 96,
    position: 'relative',
  },
  expandHead: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    paddingHorizontal: spacing.lg, paddingVertical: spacing.sm,
    borderBottomWidth: 1,
  },
  expandHeadText: { fontSize: 11, fontWeight: '600', letterSpacing: 0.5, textTransform: 'uppercase' },
  expandRow: {
    flexDirection: 'row', alignItems: 'center', gap: spacing.md,
    paddingHorizontal: spacing.lg, paddingVertical: spacing.sm + 2,
    borderRadius: borderRadius.sm,
  },
  expandRowAddr: { flex: 1, minWidth: 0, fontSize: typography.sizes.sm, fontWeight: '500' },
  expandRowCount: { fontSize: typography.sizes.sm, fontWeight: '700', minWidth: 24, textAlign: 'right' },
  expandEmpty: { paddingHorizontal: spacing.lg, paddingVertical: spacing.md, fontSize: typography.sizes.sm },

  // ── ACTIVE BY SITE ────────────────────────────────────────────────────
  siteList: { marginBottom: spacing.lg },
  siteWell: { position: 'relative', minHeight: 96, justifyContent: 'center', paddingVertical: spacing.sm, marginBottom: spacing.xl },
  siteEmptyText: { fontSize: typography.sizes.sm, paddingHorizontal: spacing.xl },
  siteRow: {
    flexDirection: 'row', alignItems: 'center', gap: spacing.md,
    paddingHorizontal: spacing.xl, paddingVertical: spacing.sm + 2,
  },
  siteName: { flex: 1, fontSize: typography.sizes.sm, fontWeight: '500' },
  siteCount: { fontSize: typography.sizes.sm, fontWeight: '600' },
  siteEmpty: { fontSize: typography.sizes.sm, marginBottom: spacing.lg },
  adminRow: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  adminRowTile: { flexGrow: 1, flexBasis: 200, maxWidth: 260, height: 44 },
  adminRowInner: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: spacing.sm, height: 44,
    paddingHorizontal: spacing.md, position: 'relative',
  },
  adminRowLabel: { fontSize: typography.sizes.sm, fontWeight: '500' },
});

// One exception count. Zero (or loading) renders neutral — a 0 is good news on
// an exception surface, so it must not be painted with a state color.
// A card with a count of 0 (or still loading) has nothing to expand, so it is
// rendered as a plain View: no press handler, no hover, no chevron, no
// accessibilityRole. The affordance appears only where there is something
// behind it.
function RollupCard({ value, label, token, loading, expanded, onToggle }) {
  const { colors } = useTheme();
  const isZero = !loading && (value == null || value === 0);
  const numberColor = loading || isZero ? semantic.neutral : token;
  const pressable = !loading && !isZero && typeof onToggle === 'function';

  // The card is a soft raised surface behind its content, so it is always as big as what is on it.
  // Pressed in while a finger is on it, and while its list is open; it eases in and back out like silicone.
  const [fingerDown, setFingerDown] = useState(false);
  const anim = usePressAnim(fingerDown, pressable ? !!expanded : undefined);
  const body = (active, pressedNow) => (
    <View style={[deskStyles.rollupCard, active && !pressedNow && !expanded && { transform: [{ translateY: -2 }] }]}>
      <PanelSurface kind="card" anim={anim} />
      <Animated.View style={pressShift(anim)}>
      <Text style={[deskStyles.rollupNumber, { color: numberColor }]}>
        {loading ? '—' : (value ?? 0)}
      </Text>
      <Text style={[deskStyles.rollupLabel, { color: text.secondary }]} numberOfLines={2}>{label}</Text>
      {pressable ? (
        <View style={deskStyles.rollupFoot}>
          <Text style={[deskStyles.rollupFootText, { color: text.secondary }]}>
            {expanded ? 'Hide' : 'Show'}
          </Text>
          {expanded
            ? <ChevronUp size={13} strokeWidth={2} color={text.secondary} />
            : <ChevronDown size={13} strokeWidth={2} color={text.secondary} />}
        </View>
      ) : null}
      </Animated.View>
    </View>
  );

  if (!pressable) {
    return <View style={deskStyles.rollupSlot}>{body(false, false)}</View>;
  }

  return (
    <Pressable
      onPress={onToggle}
      onPressIn={() => setFingerDown(true)}
      onPressOut={() => setFingerDown(false)}
      accessibilityRole="button"
      accessibilityState={{ expanded }}
      accessibilityLabel={`${label}: ${value}. ${expanded ? 'Hide' : 'Show'} contributing projects`}
      style={deskStyles.rollupSlot}
    >
      {({ hovered, pressed }) => body(!!hovered, !!pressed)}
    </Pressable>
  );
}

// Compressed ~40px admin-tool row item: icon left of label (not the 250px
// stacked card the mobile home uses). Destinations are the same adminActions.
function AdminRowTile({ action, onPress }) {
  const { colors } = useTheme();
  const [fingerDown, setFingerDown] = useState(false);
  const anim = usePressAnim(fingerDown);
  const Icon = action.icon;
  return (
    <Pressable
      onPress={onPress}
      onPressIn={() => setFingerDown(true)}
      onPressOut={() => setFingerDown(false)}
      accessibilityRole="link"
      accessibilityLabel={action.title}
      style={deskStyles.adminRowTile}
    >
      {({ hovered, pressed }) => (
        <View style={[deskStyles.adminRowInner, hovered && !pressed && { transform: [{ translateY: -2 }] }]}>
          <PillSurface anim={anim} />
          <Animated.View style={[{ flexDirection: 'row', alignItems: 'center', gap: spacing.sm }, pressShift(anim)]}>
            <View style={{ position: 'relative' }}><Icon size={16} strokeWidth={1.5} color={chrome.icon} /></View>
            <Text style={[deskStyles.adminRowLabel, { color: text.primary }]} numberOfLines={1}>
              {action.title}
            </Text>
          </Animated.View>
        </View>
      )}
    </Pressable>
  );
}

export default function DashboardScreen() {
  const router = useRouter();
  const { user, isAuthenticated, isPending, isLoading: authLoading } = useAuth();
  const { isDark, colors } = useTheme();
  const s = buildStyles(colors, isDark);
  const toast = useToast();
  // Desktop (RN-Web >=1024) renders the portfolio-triage layout below; mobile
  // renders exactly what it does today. Called unconditionally (hooks rule).
  const isDesktop = useIsDesktop();
  // Same hook the project-detail ON SITE tile uses (constraint d).
  const { getActiveCheckIns } = useCheckIns();

  // The saved list, from the first drawing on where it can be read at once: the page is not drawn empty first.
  const [saved0] = useState(peekCachedProjectList);
  const [loading, setLoading] = useState(!saved0.length);
  const [workers, setWorkers] = useState([]);
  const [projects, setProjects] = useState(saved0);
  const [answered, setAnswered] = useState(false);      // the list on show is the server's
  useCover(user && (user.id || user._id), 'all', 'home', answered ? coverOfJobs('Your jobs', projects) : null);
  const [activeCheckIns, setActiveCheckIns] = useState([]);
  // Portfolio exception totals from GET /api/projects/dob-summary (ONE call,
  // no N+1). Desktop-only; the fetch is gated on isDesktop below.
  const [dobTotals, setDobTotals] = useState(null);
  // Per-project breakdown from the SAME dob-summary call — powers the
  // exposure-card accordion (which projects contribute to each count).
  const [dobByProject, setDobByProject] = useState({});
  const [dobLoading, setDobLoading] = useState(true);
  // OFFLINE vs EMPTY — 'ok' | 'offline' | 'error'. dob-summary used to fall back
  // to null, and RollupCard renders `value ?? 0`, so an unreachable server
  // painted "0 open violations" across the portfolio. Treated as unknown now.
  const [dobState, setDobState] = useState('ok');
  // Which exposure card is expanded ('violations' | 'permits' | 'complaints' |
  // 'never'), or null for the calm default state. One at a time.
  const [expandedCard, setExpandedCard] = useState(null);
  // On-site-now count per project, keyed by project id. Desktop only.
  const [onSite, setOnSite] = useState({});
  const [onSiteLoading, setOnSiteLoading] = useState(true);
  // 'ok' when every per-project lookup answered; otherwise the failure kind.
  const [onSiteState, setOnSiteState] = useState('ok');
  // Reads that back the (currently unmounted) totals. Tracked so a failure is
  // never silently rendered as a zero if these are ever surfaced again.
  const [workersState, setWorkersState] = useState('ok');
  const [checkinsState, setCheckinsState] = useState('ok');

  const [layoutReady, setLayoutReady] = useState(false);

  // Phase C1.3 — first-poll banner state (Phase B3) hoisted to the
  // top of the component alongside the rest of the hooks. Pre-C1.3
  // these lived ~150 lines down, AFTER the `if (authLoading) return …`
  // early-return block, which made them conditional. On the first
  // render with authLoading=true, the early return fired before
  // these ran (12 hooks); on the next render with authLoading=false
  // they DID run (14 hooks). Hook count divergence → React error
  // #310 in production. Sentry diagnosed this once C1.2.1 wired
  // source maps. The fix is purely structural: same hooks, same
  // semantics, just declared above the early return so they
  // ALWAYS run on every render.
  const [dismissedBanners, setDismissedBanners] = useState({});

  useEffect(() => {
    const timer = requestAnimationFrame(() => setLayoutReady(true));
    return () => cancelAnimationFrame(timer);
  }, []);

  useEffect(() => {
    if (!layoutReady) return;
    if (!authLoading && !isAuthenticated) {
      router.replace('/login');
    } else if (!authLoading && isPending) {
      // Pending accounts land in the read-only demo, not the real dashboard.
      router.replace('/demo');
    }
  }, [layoutReady, isAuthenticated, isPending, authLoading]);

  useEffect(() => {
    if (isAuthenticated && !isPending) {
      fetchData();
    }
  }, [isAuthenticated, isPending]);

  // Portfolio exception rollup — ONE GET /api/projects/dob-summary, desktop
  // only. Degrades to muted "—" cards on failure; never blocks the page.
  useEffect(() => {
    if (!isDesktop || !isAuthenticated || isPending) return undefined;
    let cancelled = false;
    (async () => {
      try {
        setDobLoading(true);
        const r = await apiClient.get('/api/projects/dob-summary');
        if (!cancelled) {
          setDobTotals(r?.data?.totals || null);
          setDobByProject(r?.data?.by_project || {});
          setDobState('ok');
        }
      } catch (_e) {
        if (!cancelled) {
          setDobTotals(null);
          setDobByProject({});
          // UNKNOWN, not zero — the cards render "—" off this state.
          setDobState(isOfflineError(_e) ? 'offline' : 'error');
        }
      } finally {
        if (!cancelled) setDobLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, [isDesktop, isAuthenticated, isPending]);

  // ── On-site-now per project (ACTIVE BY SITE) ──────────────────────────────
  // Goes through getActiveCheckIns() — the SAME hook the project-detail "ON
  // SITE" tile uses — which hits GET /api/checkins/project/{id}/active. Using
  // the hook rather than the API client directly means the two surfaces share
  // one code path and cannot drift, including the hook's offline fallback.
  // The endpoint scopes to the NYC-local day via get_today_range_est(), so this
  // inherits the check-in timezone fix rather than defining a second "today".
  //
  // N+1: one request per project. Fine at the current 2-3 projects; past ~15
  // this should move to a batch/portfolio rollup (same caveat that killed the
  // per-row risk-score column). Deliberately NOT building that endpoint now —
  // see the dob-summary pattern for the shape it should take.
  useEffect(() => {
    if (!isDesktop || !isAuthenticated || isPending) return undefined;
    if (!Array.isArray(projects) || projects.length === 0) {
      setOnSite({});
      setOnSiteState('ok');
      setOnSiteLoading(false);
      return undefined;
    }
    let cancelled = false;
    (async () => {
      try {
        setOnSiteLoading(true);
        const results = await Promise.all(projects.map(async (p) => {
          const pid = p.id || p._id;
          // One project failing must not blank the whole section; that site
          // reports null and renders "—" rather than a fabricated 0.
          const r = await settleFetch(() => getActiveCheckIns(pid));
          return {
            pid,
            n: r.status === 'ok' ? (Array.isArray(r.data) ? r.data.length : 0) : null,
            status: r.status,
          };
        }));
        if (!cancelled) {
          setOnSite(Object.fromEntries(results.map((x) => [x.pid, x.n])));
          // ANY failed lookup makes the section's totals unknown, so the
          // "No workers checked in today." line below must not speak for them.
          const failed = results.filter((x) => x.status !== 'ok');
          setOnSiteState(
            failed.length === 0
              ? 'ok'
              : (failed.some((f) => f.status === 'error') ? 'error' : 'offline'),
          );
        }
      } catch (_e) {
        if (!cancelled) {
          setOnSite({});
          setOnSiteState(isOfflineError(_e) ? 'offline' : 'error');
        }
      } finally {
        if (!cancelled) setOnSiteLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, [isDesktop, isAuthenticated, isPending, projects]);

  // Phase C1.3 — first-poll banner: AsyncStorage hydration on
  // mount. Hoisted alongside the other useEffects above the early
  // return.
  useEffect(() => {
    (async () => {
      try {
        const raw = await AsyncStorage.getItem('bv_first_poll_dismissed');
        if (raw) setDismissedBanners(JSON.parse(raw));
      } catch (_e) { /* noop */ }
    })();
  }, []);

  // Phase C1.3 — derive the banner project memo above the early
  // return too. Reads `projects` (state) + `dismissedBanners`
  // (state) so it must re-run on either state change.
  const firstPollBannerProject = useMemo(() => {
    if (!Array.isArray(projects) || projects.length === 0) return null;
    const now = Date.now();
    const TWENTY_FOUR_HOURS_MS = 24 * 60 * 60 * 1000;
    for (const p of projects) {
      const pid = p.id || p._id;
      if (!pid) continue;
      if (dismissedBanners[pid]) continue;
      const completedAt = p.first_poll_completed_at;
      if (!completedAt) continue;
      const t = new Date(completedAt).getTime();
      if (Number.isNaN(t)) continue;
      if (now - t > TWENTY_FOUR_HOURS_MS) continue;
      return p;
    }
    return null;
  }, [projects, dismissedBanners]);

  const fetchData = async () => {
    try {
      // CACHE-FIRST: show the cached project list immediately so the dashboard is
      // never empty when a cache exists — robust to the OTA-apply timing race.
      // Then refresh from the server (and re-cache) when online.
      const _cachedProjects = await readCachedProjectList();
      if (_cachedProjects.length > 0) {
        setProjects(_cachedProjects);
        setLoading(false);
      } else {
        setLoading(true);
      }

      // Each read is individually resilient so one offline endpoint doesn't blank
      // the dashboard. The projects read reports whether it came from server or
      // cache so we can show a definitive offline confirmation.
      const [workersResult, projectsResult, checkinsResult] = await Promise.all([
        // Was `.catch(() => [])` — a silent swallow that reported "0 workers"
        // for an unreachable server. settleFetch keeps the failure kind.
        settleFetch(() => workersAPI.getAll()),
        projectsAPI.getAll()
          .then((d) => { cacheProjectList(d); return { list: d, online: true }; })
          .catch((e) => ({ list: _cachedProjects, online: false, offline: isOfflineError(e) })),
        settleFetch(() => checkinsAPI.getByDate(new Date())),
      ]);
      setWorkersState(workersResult.status);
      // Only overwrite on a real answer — a failed read leaves the last known
      // list alone instead of collapsing it to zero.
      if (workersResult.status === 'ok') {
        setWorkers(Array.isArray(workersResult.data) ? workersResult.data : []);
      }
      const _pList = Array.isArray(projectsResult.list) ? projectsResult.list : [];
      setProjects(_pList);
      setAnswered(projectsResult.online);
      // VISIBLE CONFIRM when the server was unreachable — tells you on-device
      // whether the cache was populated (write worked) or empty (need to open
      // online on THIS bundle first). Ends the code-vs-test guessing.
      if (!projectsResult.online) {
        // A 4xx/5xx is not "Offline" — the server answered. Label it honestly.
        const offline = projectsResult.offline;
        if (_pList.length > 0) {
          toast.success(
            offline ? 'Offline' : 'Showing saved copy',
            `Loaded ${_pList.length} cached project${_pList.length === 1 ? '' : 's'}`,
          );
        } else {
          toast.error(
            offline ? 'Offline' : 'Could not load',
            offline
              ? 'No cached projects — open once online on this version first'
              : 'The server could not return your projects.',
          );
        }
      }
      setCheckinsState(checkinsResult.status);
      if (checkinsResult.status === 'ok') {
        const active = Array.isArray(checkinsResult.data)
          ? checkinsResult.data.filter(c => !c.check_out_time && !c.checkout_time)
          : [];
        setActiveCheckIns(active);
      }
    } catch (error) {
      console.error('Failed to fetch dashboard data:', error);
      // Last resort — hydrate projects from cache so selection still works offline.
      setProjects(await readCachedProjectList());
    } finally {
      setLoading(false);
    }
  };

  const dayName = dayNameOf(new Date());
  const fullDate = longDate(new Date());

  const getUserFirstName = () => {
    if (user?.first_name) return user.first_name;
    if (user?.display_name) return user.display_name.split(' ')[0];
    if (user?.name) return user.name.split(' ')[0];
    if (user?.email) return user.email.split('@')[0];
    return 'User';
  };

  const getUserEmail = () => {
    return user?.email || '';
  };

  const stats = {
    totalWorkers: workers.length,
    activeProjects: projects.filter(p => p.status === 'active' || !p.status).length,
    onSiteNow: activeCheckIns.length,
  };

  // ── The dashboard's supporting reads, BY NAME ─────────────────────────
  //
  // LOADED, FAILED and PARTIALLY LOADED ARE THREE STATES. This used to collapse
  // the last two: a worst-of across both reads produced one string -- "some of
  // today's data could not be read" -- which is the same sentence whether one
  // of two reads failed or both did. On a compliance screen that is unusable:
  // a reader who cannot tell WHICH number is untrustworthy has to distrust all
  // of them, which is the opposite of what the banner is for.
  //
  // The information was always here. The condition knew which read failed and
  // threw the name away one line later. It is carried through now, so the next
  // failure names itself instead of starting another round of theories.
  //
  // `affects` MATTERS MORE THAN THE SOURCE NAME. On a first load a failed read
  // leaves its state at the initial [] -- so the count renders 0, not "—". A
  // plausible-looking zero is the dangerous output here, and the banner is the
  // only thing on the page that says it is not a real one.
  const dashboardSources = [
    {
      state: workersState,
      label: 'the worker list',
      affects: 'the Workers total',
    },
    {
      state: checkinsState,
      label: "today's check-ins",
      affects: 'the On Site Now count',
    },
  ];
  const failedSources = dashboardSources.filter((d) => d.state !== 'ok');
  // Worst outcome wins the MODE (an error is not a dead zone), but the mode no
  // longer decides the whole sentence.
  const dashboardFetchState =
    failedSources.some((d) => d.state === 'error')
      ? 'error'
      : failedSources.some((d) => d.state === 'offline')
        ? 'offline'
        : 'ok';
  const dashboardPartial =
    failedSources.length > 0 && failedSources.length < dashboardSources.length;

  if (authLoading) {
    return (
      <View style={s.loadingContainer}>
        <Text style={s.loadingText}>LOADING</Text>
      </View>
    );
  }

  // PR #48 L9 — the 3-metric strip (Workers / Projects / On Site Now)
  // was removed from the dashboard. statItems + renderStats deleted.

  // ── Phase B3: empty state for owners/admins with no projects ────────
  // Surfaces a CTA + welcome copy when the dashboard has nothing to
  // show. Triggers when the user may act as a company admin AND projects
  // length is 0 AND we've finished loading. Skip-onboarding path
  // lands here (so does any authed user with zero projects).
  const showProjectsEmptyState =
    !loading &&
    isCompanyAdmin(user) &&
    Array.isArray(projects) &&
    projects.length === 0;

  const screenWidth = Dimensions.get('window').width;
  const tilePadding = spacing.lg * 2;
  const tileGap = spacing.sm;
  const tileWidth = Math.min((screenWidth - tilePadding - tileGap) / 2, 300);

  // ── Desktop portfolio-triage layout (exceptions above the fold, admin
  //    tools demoted below). No greeting, no date — an admin knows both. ──────
  const renderDesktopDashboard = () => {
    const t = dobTotals || {};
    const ov = t.open_violations;
    const pe = t.permits_expiring;
    const oc = t.open_complaints;
    // "Never synced" is derived from the projects list payload already
    // fetched (no extra call); dob-summary does not carry it.
    // Reads last_dob_sync_at (rolling, stamped on every successful sync), NOT
    // first_poll_completed_at — that one is written once and never refreshed,
    // so it answers "has this ever synced?" rather than "is this project's DOB
    // data current?". The first-poll BANNER above still uses the once-only
    // field on purpose; the two are different questions.
    const neverSyncedProjects = projects.filter(p => !p.last_dob_sync_at);
    const neverSynced = neverSyncedProjects.length;
    const isAdmin = isCompanyAdmin(user);

    const pidOf = (p) => p._id || p.id;
    const addrOf = (p) => p.address || p.name || 'Untitled project';

    // Contributing projects for the open card, from the by_project map that
    // came back on the SAME dob-summary call — no extra request per card.
    const contributors = (key) => {
      if (key === 'never') {
        return neverSyncedProjects.map((p) => ({ p, n: null }));
      }
      const field = EXPOSURE_FIELD[key];
      return projects
        .map((p) => ({ p, n: Number(dobByProject[pidOf(p)]?.[field]) || 0 }))
        .filter((x) => x.n > 0)
        .sort((a, b) => b.n - a.n);
    };

    // Violations/permits/complaints land on the project's Compliance tab
    // (where the records actually are). "Never synced" has no DOB records yet
    // by definition, so it lands on the project itself.
    const rowTarget = (key, p) =>
      key === 'never' ? `/project/${pidOf(p)}` : `/project/${pidOf(p)}/dob-logs`;

    // `loading` on a RollupCard means "no number to show" — it renders "—" and
    // drops the expand affordance. A failed dob-summary is exactly that state:
    // unknown, NOT zero. Without this the cards asserted 0 open violations
    // portfolio-wide whenever the request died.
    const dobUnknown = dobLoading || dobState !== 'ok';
    const cards = [
      { key: 'violations', value: ov, label: 'Open violations', token: semantic.criticalText, loading: dobUnknown },
      { key: 'permits', value: pe, label: 'Permits expiring <30d', token: semantic.attention, loading: dobUnknown },
      { key: 'complaints', value: oc, label: 'Open complaints', token: semantic.attention, loading: dobUnknown },
      { key: 'never', value: neverSynced, label: 'Never synced', token: semantic.attention, loading },
    ];
    const openCard = cards.find((c) => c.key === expandedCard) || null;

    // ACTIVE BY SITE rows, busiest first. A null count means that project's
    // lookup failed — it sorts last and renders "—", never a fabricated 0.
    const siteRows = projects
      .map((p) => ({ p, n: onSite[p.id || p._id] ?? null }))
      .sort((a, b) => (b.n ?? -1) - (a.n ?? -1));
    const totalOnSite = siteRows.reduce((sum, r) => sum + (r.n || 0), 0);
    // If ANY site's count is unknown, "No workers checked in today." is a claim
    // we cannot make — fall through to the per-row list, where unknown reads "—".
    const anyOnSiteUnknown = siteRows.some((r) => r.n == null);
    const openRows = openCard ? contributors(openCard.key) : [];

    return (
      <>
        {renderDataNotice()}
        <SectionLabel label="PORTFOLIO EXPOSURE" />
        {!dobLoading && dobState !== 'ok' && (
          <OfflineNotice
            mode={dobState}
            detail={
              dobState === 'offline'
                ? 'Exposure counts could not be fetched. The cards show "—" because the totals are unknown, not zero.'
                : 'The server could not return exposure counts. The cards show "—" because the totals are unknown, not zero.'
            }
          />
        )}
        <View style={deskStyles.rollupRow}>
          {cards.map((c) => (
            <RollupCard
              key={c.key}
              loading={c.loading}
              value={c.value}
              label={c.label}
              token={c.token}
              expanded={expandedCard === c.key}
              onToggle={() => setExpandedCard((cur) => (cur === c.key ? null : c.key))}
            />
          ))}
        </View>

        {openCard ? (
          <View style={deskStyles.expandPanel}>
            <PanelSurface kind="well" />
            <View style={[deskStyles.expandHead, { borderBottomColor: border.subtle }]}>
              <Text style={[deskStyles.expandHeadText, { color: text.secondary }]}>
                {openCard.label} — by project
              </Text>
              <Pressable
                onPress={() => setExpandedCard(null)}
                hitSlop={8}
                accessibilityRole="button"
                accessibilityLabel="Collapse"
              >
                <X size={14} strokeWidth={2} color={text.secondary} />
              </Pressable>
            </View>

            {openRows.length === 0 ? (
              <Text style={[deskStyles.expandEmpty, { color: text.muted }]}>
                No projects to show.
              </Text>
            ) : openRows.map(({ p, n }) => (
              <Pressable
                key={pidOf(p)}
                onPress={() => router.push(rowTarget(openCard.key, p))}
                accessibilityRole="link"
                accessibilityLabel={`Open ${addrOf(p)}`}
                style={({ hovered }) => [
                  deskStyles.expandRow,
                  hovered && { backgroundColor: surface.glassHover },
                ]}
              >
                <Text numberOfLines={1} style={[deskStyles.expandRowAddr, { color: text.primary }]}>
                  {addrOf(p)}
                </Text>
                {n != null ? (
                  <Text style={[deskStyles.expandRowCount, { color: openCard.token }]}>{n}</Text>
                ) : null}
                <ChevronRight size={15} strokeWidth={1.5} color={text.muted} />
              </Pressable>
            ))}
          </View>
        ) : null}

        {/* ── ACTIVE BY SITE — who is on site right now, per project ──────
            Counts come from the same endpoint as the project's own ON SITE
            tile, so the two always agree. All-zero renders one honest line
            rather than a column of zeros; a project whose lookup failed shows
            "—", never a fabricated 0. */}
        <SectionLabel label="ACTIVE BY SITE" />
        {!onSiteLoading && onSiteState !== 'ok' && siteRows.length > 0 && (
          <OfflineNotice
            mode={onSiteState}
            detail={
              onSiteState === 'offline'
                ? 'Some sites could not be reached. Those rows show "—": their headcount is unknown, not zero.'
                : 'Some sites could not be read from the server. Those rows show "—": their headcount is unknown, not zero.'
            }
          />
        )}
        {onSiteLoading ? (
          <Text style={[deskStyles.siteEmpty, { color: text.muted }]}>Checking sites…</Text>
        ) : siteRows.length === 0 ? (
          <Text style={[deskStyles.siteEmpty, { color: text.muted }]}>No projects yet.</Text>
        ) : totalOnSite === 0 && !anyOnSiteUnknown ? (
          <View style={deskStyles.siteWell}>
            <PanelSurface kind="well" />
            <Text style={[deskStyles.siteEmptyText, { color: text.muted }]}>No workers checked in today.</Text>
          </View>
        ) : (
          <View style={deskStyles.siteWell}>
            <PanelSurface kind="well" />
            {siteRows.map(({ p, n }, i) => (
              <Pressable
                key={p.id || p._id}
                onPress={() => router.push(`/project/${p.id || p._id}`)}
                accessibilityRole="link"
                accessibilityLabel={`Open ${p.name || p.address || 'project'}, ${n == null ? 'count unavailable' : `${n} on site`}`}
                style={({ hovered }) => [
                  deskStyles.siteRow,
                  i > 0 && { borderTopWidth: 1, borderTopColor: colors.ruled.rule },
                  hovered && { backgroundColor: surface.glassHover },
                ]}
              >
                <Text numberOfLines={1} style={[deskStyles.siteName, { color: text.primary }]}>
                  {p.name || p.address || 'Untitled project'}
                </Text>
                <Text style={[deskStyles.siteCount, { color: n ? text.primary : text.muted }]}>
                  {n == null ? '—' : `${n} on site`}
                </Text>
                <ChevronRight size={15} strokeWidth={1.5} color={text.muted} />
              </Pressable>
            ))}
          </View>
        )}

        {isAdmin || isPmUser(user) ? (
          <>
            <SectionLabel label={isAdmin ? 'ADMIN TOOLS' : 'TOOLS'} />
            <View style={deskStyles.adminRow}>
              {(isAdmin ? adminActionsFor(user) : pmActions).map((action) => (
                <AdminRowTile
                  key={action.title}
                  action={action}
                  onPress={() => router.push(action.path)}
                />
              ))}
            </View>
          </>
        ) : null}
      </>
    );
  };

  // ── Shared admin tools block ────────────────────────────────────────────────
  const renderAdminTools = () => {
    const admin = isCompanyAdmin(user);
    if (!admin && !isPmUser(user)) return null;
    return (
      <>
        <SectionLabel label={admin ? 'ADMIN TOOLS' : 'TOOLS'} />
        <View style={s.adminGrid}>
          {(admin ? adminActionsFor(user) : pmActions).map((action) => (
            <ActionTile
              key={action.title}
              action={action}
              onPress={() => router.push(action.path)}
              tileWidth={tileWidth}
            />
          ))}
        </View>
      </>
    );
  };

  /** "a" / "a and b" — Oxford-free because the list is never longer than two. */
  const joinNames = (items) =>
    items.length <= 1 ? (items[0] || '') : items.join(' and ');

  // Honest banner for supporting reads that never landed. Rendered on every
  // layout so the failure is visible wherever the user actually is.
  //
  // NAMES THE SOURCE, THE AFFECTED NUMBER, AND WHAT STILL LOADED. The third
  // part is the one that makes the screen usable: without it, one failed read
  // out of two is indistinguishable from total failure, and an admin who
  // cannot tell the difference stops trusting the rows that are fine.
  const renderDataNotice = () => {
    if (loading || dashboardFetchState === 'ok') return null;

    const failedLabels = joinNames(failedSources.map((d) => d.label));
    const failedAffects = joinNames(failedSources.map((d) => d.affects));
    const okLabels = joinNames(
      dashboardSources.filter((d) => d.state === 'ok').map((d) => d.label),
    );

    // "could not be fetched" is a dead zone; "could not be read from the
    // server" is a server that answered and refused. The distinction is kept
    // because it decides whether waiting or escalating is the right move.
    const verb =
      dashboardFetchState === 'offline'
        ? 'could not be fetched'
        : 'could not be read from the server';

    const plural = failedSources.length > 1;
    const detail =
      `${failedLabels.charAt(0).toUpperCase()}${failedLabels.slice(1)} ${verb}. `
      + `${failedAffects.charAt(0).toUpperCase()}${failedAffects.slice(1)} `
      + `${plural ? 'are' : 'is'} not reliable — a zero there means the read `
      + `failed, not that there are none.`
      + (dashboardPartial ? ` ${okLabels.charAt(0).toUpperCase()}${okLabels.slice(1)} loaded normally.` : '');

    return <OfflineNotice mode={dashboardFetchState} detail={detail} />;
  };

  // ── Phase B3: empty state for fresh customers ──────────────────
  const renderProjectsEmptyState = () => {
    if (!showProjectsEmptyState) return null;
    return (
      <GlassCard style={s.emptyStateCard}>
        <IconPod size={48} style={{ marginBottom: spacing.md }}>
          <Sparkles size={24} strokeWidth={1.5} color={colors.text.primary} />
        </IconPod>
        <Text style={[s.emptyStateTitle, { color: colors.text.primary }]}>
          Welcome to LeveLog
        </Text>
        <Text style={[s.emptyStateBody, { color: colors.text.secondary }]}>
          Add your first project to start monitoring DOB activity. We'll
          pull permits, filings, violations, and inspections every 15
          minutes.
        </Text>
        <GlassButton
          title="Add Project"
          icon={<Plus size={18} strokeWidth={1.5} color={colors.text.primary} />}
          onPress={() => router.push('/projects')}
          style={s.emptyStateCta}
        />
      </GlassCard>
    );
  };

  // ── Phase B3: first-poll banner (24h) ──────────────────────────
  // Hooks for this banner (useState + useEffect + useMemo) live at
  // the top of the component now; the helpers below just consume
  // their values. See the C1.3 comment at the hoisted hooks above.
  const dismissBanner = async (projectId) => {
    const next = { ...dismissedBanners, [projectId]: Date.now() };
    setDismissedBanners(next);
    try {
      await AsyncStorage.setItem(
        'bv_first_poll_dismissed',
        JSON.stringify(next),
      );
    } catch (_e) { /* noop */ }
  };

  // (firstPollBannerProject useMemo lives at the top of the
  // component alongside the other hooks — see the hoisted block
  // above the early `if (authLoading) return` guard.)

  const renderFirstPollBanner = () => {
    if (!firstPollBannerProject) return null;
    const p = firstPollBannerProject;
    const summary = p.first_poll_summary || {};
    const permits = summary.permits || 0;
    const violations = summary.violations || 0;
    const inspections = summary.inspections || 0;
    const pid = p.id || p._id;
    return (
      <GlassCard style={s.firstPollBanner}>
        <View style={s.firstPollBannerRow}>
          <IconPod size={40}>
            <Sparkles size={18} strokeWidth={1.5} color={colors.text.primary} />
          </IconPod>
          <View style={{ flex: 1 }}>
            <Text style={[s.firstPollBannerTitle, { color: colors.text.primary }]}>
              Initial scan complete for {p.name || 'your project'}
            </Text>
            <Text style={[s.firstPollBannerBody, { color: colors.text.secondary }]}>
              Found {permits} permit{permits === 1 ? '' : 's'}, {violations}{' '}
              violation{violations === 1 ? '' : 's'}, {inspections} inspection
              {inspections === 1 ? '' : 's'}.
            </Text>
            <Pressable
              onPress={() => router.push(`/project/${pid}/activity`)}
              style={s.firstPollBannerCta}
            >
              <Text style={[s.firstPollBannerCtaText, { color: colors.primary }]}>
                View activity →
              </Text>
            </Pressable>
          </View>
          <Pressable
            onPress={() => dismissBanner(pid)}
            accessibilityLabel="Dismiss banner"
            style={s.firstPollBannerDismiss}
          >
            <X size={16} color={colors.text.muted} />
          </Pressable>
        </View>
      </GlassCard>
    );
  };

  return (
    <AnimatedBackground>
      <SafeAreaView style={s.container} edges={['top']}>
        {/* ── Header ──────────────────────────────────────────────────────── */}
        <View style={s.header}>
          <View style={s.headerLeft}>
            <HeaderBrand />
          </View>
          <View style={s.headerRight}>
            <OfflineIndicator />
          </View>
        </View>

        {/* ── Scroll content ──────────────────────────────────────────────── */}
        <ScrollView
          style={s.scrollView}
          contentContainerStyle={s.scrollContent}
          showsVerticalScrollIndicator={false}
        >
          {isDesktop ? (
            /* ══════════════════════════════════════════════════════════════
               DESKTOP — portfolio triage (RN-Web >=1024). Mobile unaffected.
               ══════════════════════════════════════════════════════════════ */
            renderDesktopDashboard()
          ) : loading ? (
            <DashboardSkeleton />
          ) : (
            /* ══════════════════════════════════════════════════════════════
               ONE LAYOUT FOR BOTH THEMES — the approved concept draws the
               same flat greeting on paper and on navy. The light theme used
               to render a hero card here instead; every element it showed
               (day, date, name, email) is still shown, and every element
               below the greeting is untouched and in the same order.
               ══════════════════════════════════════════════════════════════ */
            <>
              {/* B3: 24h first-poll banner — above the greeting in light, below it in dark, as before */}
              {!isDark && renderFirstPollBanner()}

              <View style={s.greetingSection}>
                <View style={[s.accentTab, { backgroundColor: colors.accent }]} />
                <Text style={[s.greetingSmall, { color: colors.text.muted }]}>WELCOME BACK</Text>
                <Text style={[s.greetingLarge, { color: colors.text.primary }]}>{getUserFirstName()}</Text>
                <View style={s.dateRow}>
                  <Text style={s.dayName}>{dayName}</Text>
                  <Text style={s.dateDivider}>•</Text>
                  <Text style={s.fullDate}>{fullDate}</Text>
                  <SyncButton onSyncComplete={fetchData} style={s.dateSync} />
                </View>
                {!isDark && getUserEmail() ? (
                  <Text style={[s.heroEmailInline, { color: colors.text.muted, marginTop: spacing.xs }]} numberOfLines={1}>
                    {getUserEmail()}
                  </Text>
                ) : null}
              </View>

              {/* B3: 24h first-poll banner */}
              {isDark && renderFirstPollBanner()}

              {/* Failed supporting reads — visible, not swallowed. */}
              {renderDataNotice()}

              {/* PR #48 L9 — 3-metric strip removed. */}

              {/* B3: empty state when no projects */}
              {renderProjectsEmptyState()}

              {renderAdminTools()}
            </>
          )}
        </ScrollView>

        <FloatingNav />
      </SafeAreaView>
    </AnimatedBackground>
  );
}

/* ═══════════════════════════════════════════════════════════════════════════════
   STYLES
   ═══════════════════════════════════════════════════════════════════════════════ */
function buildStyles(colors, isDark) {
  return StyleSheet.create({
  loadingContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    backgroundColor: colors.background.primary,
  },
  loadingText: {
    fontFamily: typography.medium,
    fontSize: 14,
    color: colors.text.muted,
    letterSpacing: 2,
  },
  container: {
    flex: 1,
  },

  /* ── Header: space-between, logo left / logout right ────────────────────── */
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: spacing.lg,
    paddingVertical: spacing.md,
  },
  headerLeft: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
  },
  headerRight: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
  },
  logoIcon: {
    width: 36,
    height: 36,
    borderRadius: borderRadius.md,
    alignItems: 'center',
    justifyContent: 'center',
    // backgroundColor set inline (isDark conditional)
  },
  logoText: {
    fontFamily: typography.semibold,
    fontSize: 16,
    color: colors.text.primary,
    letterSpacing: 1.5,
  },

  /* ── Scroll ─────────────────────────────────────────────────────────────── */
  scrollView: {
    flex: 1,
  },
  scrollContent: {
    paddingHorizontal: spacing.lg,
    paddingBottom: 140,
    maxWidth: 1200,
    width: '100%',
    alignSelf: 'center',
  },

  /* ── Dark mode: original flat greeting ─────────────────────────────────── */
  greetingSection: {
    marginTop: spacing.md,
    marginBottom: spacing.lg,
  },
  // The concept's 44x4 accent tab above the title.
  accentTab: {
    width: 44,
    height: 4,
    marginBottom: spacing.md,
  },
  greetingSmall: {
    fontFamily: typography.regular,
    fontSize: 11,
    color: colors.text.muted,
    letterSpacing: 1.8,
    marginBottom: spacing.xs,
  },
  greetingLarge: {
    fontFamily: typography.display,
    fontSize: 32,
    fontWeight: '800',
    letterSpacing: -1,
    color: colors.text.primary,
    marginBottom: spacing.sm,
  },
  dateRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
  },
  dateSync: {
    marginLeft: spacing.xs,
  },
  dayName: {
    fontFamily: typography.medium,
    fontSize: 13,
    color: colors.text.secondary,
  },
  dateDivider: {
    fontFamily: typography.regular,
    fontSize: 13,
    color: colors.text.muted,
  },
  fullDate: {
    fontFamily: typography.regular,
    fontSize: 13,
    color: colors.text.muted,
  },

  /* ── Light mode: hero card ─────────────────────────────────────────────── */
  heroCard: {
    marginTop: spacing.md,
    marginBottom: spacing.xl,
    paddingVertical: spacing.xl,
    paddingHorizontal: spacing.xl,
  },
  heroDay: {
    fontFamily: typography.medium,
    fontSize: 11,
    color: colors.text.muted,
    letterSpacing: 1.5,
    marginBottom: spacing.xs,
  },
  heroDate: {
    fontFamily: typography.regular,
    fontSize: 14,
    color: colors.text.secondary,
    marginBottom: spacing.lg,
  },
  heroName: {
    fontFamily: typography.semibold,
    fontSize: 48,
    fontWeight: '200',
    color: colors.text.primary,
    letterSpacing: -1,
    marginBottom: spacing.xs,
  },
  heroEmail: {
    fontFamily: typography.regular,
    fontSize: 14,
    color: colors.text.muted,
    marginBottom: spacing.xl,
  },
  // PR #48 L9 — compressed identity line. Name + email share one row,
  // baseline-aligned; email wraps to its own line on narrow widths.
  heroIdentityRow: {
    flexDirection: 'row',
    alignItems: 'baseline',
    flexWrap: 'wrap',
    columnGap: spacing.sm,
  },
  heroEmailInline: {
    fontFamily: typography.regular,
    fontSize: 14,
    color: colors.text.muted,
    flexShrink: 1,
  },

  /* ── Stats row ─────────────────────────────────────────────────────────── */
  statsGrid: {
    flexDirection: 'row',
    gap: spacing.sm,
    marginBottom: spacing.xl,
  },
  statCard: {
    flex: 1,
    minHeight: 140,
    width: '100%',
    alignItems: 'center',
  },
  statIcon: {
    marginBottom: spacing.xs,
  },
  statValue: {
    fontFamily: typography.semibold,
    fontSize: 44,
    marginBottom: spacing.xs,
  },
  statLabel: {
    fontFamily: typography.medium,
    fontSize: 12,
    letterSpacing: 0.5,
    textAlign: 'center',
    paddingHorizontal: 0,
  },
  darkStatsCard: {
    marginTop: spacing.lg,
    marginBottom: spacing.xl,
    paddingVertical: spacing.xs,
    paddingHorizontal: 0,
  },

  /* ── B3: empty state ──────────────────────────────────────────────────── */
  emptyStateCard: {
    alignItems: 'center',
    paddingVertical: spacing.xl,
    paddingHorizontal: spacing.lg,
    marginBottom: spacing.lg,
  },
  emptyStateTitle: {
    fontFamily: typography.semibold,
    fontSize: 22,
    fontWeight: '600',
    color: colors.text.primary,
    marginBottom: spacing.sm,
    textAlign: 'center',
  },
  emptyStateBody: {
    fontFamily: typography.regular,
    fontSize: 14,
    lineHeight: 20,
    color: colors.text.secondary,
    textAlign: 'center',
    maxWidth: 420,
    marginBottom: spacing.lg,
  },
  emptyStateCta: {
    minWidth: 180,
  },

  /* ── B3: first-poll banner ────────────────────────────────────────────── */
  firstPollBanner: {
    marginBottom: spacing.lg,
  },
  firstPollBannerRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.md,
  },
  firstPollBannerTitle: {
    fontFamily: typography.semibold,
    fontSize: 14,
    fontWeight: '600',
    color: colors.text.primary,
    marginBottom: 2,
  },
  firstPollBannerBody: {
    fontFamily: typography.regular,
    fontSize: 13,
    lineHeight: 18,
    color: colors.text.secondary,
    marginBottom: spacing.xs,
  },
  firstPollBannerCta: {
    paddingVertical: 4,
    alignSelf: 'flex-start',
  },
  firstPollBannerCtaText: {
    fontFamily: typography.medium,
    fontSize: 13,
    fontWeight: '600',
  },
  firstPollBannerDismiss: {
    padding: spacing.xs,
  },

  /* ── Admin grid ────────────────────────────────────────────────────────── */
  adminGrid: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'space-between',
    rowGap: spacing.sm,
  },
  actionTile: {
    padding: spacing.md,
    justifyContent: 'center',
  },
  actionIcon: {
    marginBottom: spacing.xs,
  },
  actionTitle: {
    fontFamily: typography.medium,
    fontSize: 14,
    fontWeight: '700',
    textAlign: 'left',
  },
  actionSubtitle: {
    fontFamily: typography.regular,
    fontSize: 11,
    textAlign: 'left',
  },
  });
}
