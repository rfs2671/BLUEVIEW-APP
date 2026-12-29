import React, { useState, useEffect } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  Pressable,
  ActivityIndicator,
  Linking,
  RefreshControl,
} from 'react-native';
import { useRouter, useLocalSearchParams } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import * as Clipboard from 'expo-clipboard';
import {
  ArrowLeft,
  Shield,
  ShieldCheck,
  ShieldAlert,
  FileCheck,
  CheckCircle,
  AlertTriangle,
  Clock,
  ExternalLink,
  Copy,
  ChevronDown,
  ChevronUp,
  XCircle,
  Building2,
  BadgeCheck,
  Loader,
} from 'lucide-react-native';
import AnimatedBackground from '../../../src/components/AnimatedBackground';
import { GlassCard, StatCard, IconPod } from '../../../src/components/GlassCard';
import GlassButton from '../../../src/components/GlassButton';
import OfflineNotice from '../../../src/components/OfflineNotice';
import { settleFetch, isOfflineError } from '../../../src/utils/offlineState';
import { useToast } from '../../../src/components/Toast';
import { useAuth } from '../../../src/context/AuthContext';
import { useTheme } from '../../../src/context/ThemeContext';
import { spacing, borderRadius, typography } from '../../../src/styles/theme';
import { semantic } from '../../../src/styles/semanticColors';
import apiClient from '../../../src/utils/api';
import ManualRenewalPanel from '../../../src/components/permit-renewal/ManualRenewalPanel';
import FilingHistorySection from '../../../src/components/permit-renewal/FilingHistorySection';
import { chrome, withAlpha } from '../../../src/styles/semanticColors';

import SheenView from '../../../src/components/SheenView';
import { backOr } from '../../../src/utils/goBack';
// ══════════════════════════════════════════════════════════════════════════════
// INLINE API (mirrors permitRenewalAPI.js)
// ══════════════════════════════════════════════════════════════════════════════

const renewalAPI = {
  list: async (projectId) => {
    // Try the dedicated renewals endpoint first, fall back to dob_logs permits
    try {
      const resp = await apiClient.get(
        `/api/permit-renewals?project_id=${projectId}&limit=50`
      );
      if (resp.data?.renewals?.length > 0) return resp.data;
    } catch (e) {
      console.log('Renewal endpoint unavailable, falling back to dob_logs');
    }
    // Fallback: build renewals from dob_logs permits
    const logsResp = await apiClient.get(
      `/api/projects/${projectId}/dob-logs?record_type=permit&limit=200`
    );
    const logs = logsResp.data?.logs || [];
    const now = new Date();
    const renewals = logs
      .filter(l => {
        if (l.permit_finished) return false;   // signed off or cancelled: nothing to renew
        // Show permits expiring within 30 days or already expired (up to 60 days past)
        if (l.expiration_date) {
          const exp = new Date(l.expiration_date);
          if (!isNaN(exp.getTime())) {
            const daysLeft = Math.ceil((exp - now) / (1000 * 60 * 60 * 24));
            return daysLeft <= 30 && daysLeft >= -60;
          }
        }
        // Also show permits with "expired" in their status even without a parseable date
        const status = (l.permit_status || l.status || '').toLowerCase();
        if (status.includes('expired') || status.includes('revoked')) return true;
        // Also show permits flagged as needing action (severity === "Action")
        if (l.severity === 'Action' && l.record_type === 'permit') return true;
        return false;
      })
      .map(l => {
        let daysLeft = null;
        if (l.expiration_date) {
          const exp = new Date(l.expiration_date);
          if (!isNaN(exp.getTime())) {
            daysLeft = Math.ceil((exp - now) / (1000 * 60 * 60 * 24));
          }
        }
        return {
          id: l.id,
          permit_dob_log_id: l.id,
          project_id: logsResp.data?.project_id,
          project_name: logsResp.data?.project_name,
          job_number: l.job_number,
          permit_type: l.permit_type || l.work_type,
          current_expiration: l.expiration_date,
          days_until_expiry: daysLeft,
          status: 'eligible',
          dob_now_url: null,
          gc_license_number: null,
          gc_license_status: null,
          insurance_gl_expiry: null,
          insurance_wc_expiry: null,
          insurance_db_expiry: null,
          blocking_reasons: [],
        };
      });
    // Deduplicate: group by full job number + work type since sub-permits
    // (e.g. X01180463-S6 Sprinklers vs X01180463-I1 General Construction)
    // are independent scopes of work with their own expiration dates
    const byPermit = {};
    for (const r of renewals) {
      const key = `${r.job_number || r.id}:${r.permit_type || ''}`;
      if (!byPermit[key] || new Date(r.current_expiration) > new Date(byPermit[key].current_expiration)) {
        byPermit[key] = r;
      }
    }
    const dedupedRenewals = Object.values(byPermit);
    return { renewals: dedupedRenewals, project_id: logsResp.data?.project_id, project_name: logsResp.data?.project_name };
  },
  prepare: async (permitDobLogId, projectId) => {
    const resp = await apiClient.post('/api/permit-renewals/prepare', {
      permit_dob_log_id: permitDobLogId,
      project_id: projectId,
    });
    return resp.data;
  },
};

// ══════════════════════════════════════════════════════════════════════════════
// HELPERS
// ══════════════════════════════════════════════════════════════════════════════

const formatDate = (dateStr) => {
  if (!dateStr) return '—';
  const d = new Date(dateStr);
  if (isNaN(d.getTime())) {
    if (typeof dateStr === 'string' && dateStr.includes('/')) return dateStr;
    return String(dateStr).slice(0, 10);
  }
  return d.toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });
};

const STATUS_CONFIG = {
  eligible: {
    label: 'Renewal Ready',
    get color() { return semantic.verified; },
    get bg() { return semantic.verifiedBg; },
    icon: ShieldCheck,
    description: 'This permit is eligible for automated renewal. Tap "Prepare Renewal" to create a draft on DOB NOW.',
  },
  needs_insurance: {
    label: 'Insurance Required',
    get color() { return semantic.attention; },
    get bg() { return semantic.attentionBg; },
    icon: ShieldAlert,
    description: 'Enter your certificate of insurance dates in Settings to enable renewal eligibility.',
  },
  ineligible_insurance: {
    label: 'Insurance Update Required',
    get color() { return semantic.attention; },
    get bg() { return semantic.attentionBg; },
    icon: ShieldAlert,
    description: 'Insurance must be updated before renewal can proceed. See details below.',
  },
  ineligible_license: {
    label: 'License Issue',
    get color() { return semantic.critical; },
    get textColor() { return semantic.criticalText; },
    get bg() { return semantic.criticalBg; },
    icon: XCircle,
    description: 'GC License issue prevents automated renewal.',
  },
  get draft_ready() { return {
    label: 'Draft Ready',
    get color() { return chrome.brand; },
    get bg() { return withAlpha(chrome.brand, 0.08); },
    icon: FileCheck,
    description: 'Renewal draft prepared on DOB NOW. Tap below to sign & pay on the DOB portal.',
  }; },
  awaiting_gc: {
    label: 'Awaiting GC',
    color: '#8b5cf6',
    bg: '#8b5cf615',
    icon: ExternalLink,
    description: 'Renewal draft is on DOB NOW. The GC needs to log in, sign, and pay to complete.',
  },
  completed: {
    label: 'Completed',
    get color() { return semantic.verified; },
    get bg() { return semantic.verifiedBg; },
    icon: BadgeCheck,
    description: 'Permit renewed successfully.',
  },
  failed: {
    label: 'Failed',
    get color() { return semantic.critical; },
    get textColor() { return semantic.criticalText; },
    get bg() { return semantic.criticalBg; },
    icon: XCircle,
    description: 'Renewal failed. Manual action may be required on DOB NOW.',
  },
};

const getStatusConfig = (status) =>
  STATUS_CONFIG[status] || STATUS_CONFIG.eligible;

// MR.1 polish: card-header badge override keyed on action.kind.
// Reason this exists — the writer at permit_renewal.py:1099-1104
// resolves a permit hitting MANUAL_1YR_CEILING (or any other manual
// track) into status=NEEDS_INSURANCE / INELIGIBLE_INSURANCE because
// those are the closest legacy buckets. The persisted status is
// "right" for the legacy framing but misleading for the v2-aware UI:
// the panel says "Manual Renewal Required" while the card-header
// badge says "Insurance Required." This map lets the v2 action.kind
// override the badge's label / color / bg / icon when it's in the
// manual-renewal family. The base STATUS_CONFIG entry is preserved
// for everything else (description, fallback semantics) — the
// override is additive on the four badge-specific fields only.
//
// Permits whose action.kind isn't here fall through to STATUS_CONFIG
// untouched (status=needs_insurance with no v2 action keys, or
// action.kind=enter_insurance, etc., still render the existing
// "Insurance Required" badge — that framing is correct for those).
const ACTION_BADGE_OVERRIDES = {
  manual_renewal_dob_now: {
    label: 'Manual Renewal',
    get color() { return semantic.attention; },
    get bg() { return semantic.attentionBg; },
    icon: AlertTriangle,
  },
  manual_renewal_lapsed: {
    label: 'Permit Lapsed',
    get color() { return semantic.attention; },
    get bg() { return semantic.attentionBg; },
    icon: AlertTriangle,
  },
  shed_renewal: {
    label: 'Shed Renewal',
    get color() { return semantic.attention; },
    get bg() { return semantic.attentionBg; },
    icon: AlertTriangle,
  },
};

const getBadgeConfig = (renewal) => {
  const base = getStatusConfig(renewal?.status);
  const override = ACTION_BADGE_OVERRIDES[renewal?.action?.kind];
  return override ? { ...base, ...override } : base;
};

// Step 6.2.2: v2 enrichment field rendering.
// `renewal_strategy` enum values come from
// `backend/lib/eligibility_v2.py::RENEWAL_STRATEGIES`. The labels here
// are user-facing copy. If the backend adds a new strategy and this
// map doesn't have an entry, the raw enum value is shown as a fallback
// (still informative, not a crash).
const STRATEGY_LABELS = {
  AUTO_EXTEND_DOB_NOW:  'Auto-extend (DOB NOW)',
  AUTO_EXTEND_BIS_31D:  'Auto-extend (BIS 31-day)',
  AWAITING_EXTENSION:   'Awaiting extension',
  MANUAL_1YR_CEILING:   'Manual renewal — 1-yr ceiling',
  MANUAL_FEE_PAID:      'Manual renewal — fee paid',
  MANUAL_INSURANCE:     'Manual — insurance',
};

const formatStrategy = (s) => STRATEGY_LABELS[s] || (s ? String(s) : null);

// Action.kind comes from `backend/lib/eligibility_v2.py::_build_action`
// (snake_case enum-ish). Render as Title Case for the user-facing
// "Next Steps" header.
const formatActionKind = (k) => {
  if (!k) return null;
  return String(k)
    .split('_')
    .map((w) => (w ? w.charAt(0).toUpperCase() + w.slice(1) : w))
    .join(' ');
};

// MR.1.5: action.kind → component dispatch map. Mirrors STATUS_CONFIG's
// shape — keyed on the dispatcher's action.kind enum value, each entry
// is a component that fully replaces the expanded-section render for
// matching renewals. Permits whose action.kind doesn't appear here
// fall through to status-driven rendering (the original expanded
// section: statusDesc, GC license, insurance, Next Steps,
// blocking_reasons, BIS legacy banner, action buttons).
//
// Adding a new action panel = one new entry here + one new component
// file in frontend/src/components/permit-renewal/. No surgery on the
// page's switch logic. Foundation for MR.7+ panel proliferation
// (manual_renewal_lapsed, shed_renewal, awaiting_extension,
// submit_coi_update each get their own component when wired up).
const actionRenderers = {
  manual_renewal_dob_now: ManualRenewalPanel,
};

// ══════════════════════════════════════════════════════════════════════════════
// MAIN COMPONENT
// ══════════════════════════════════════════════════════════════════════════════

export default function PermitRenewalScreen() {
  const { colors, isDark } = useTheme();
  const s = buildStyles(colors, isDark);
  const router = useRouter();
  // permitId is the optional dob_log id passed by deep-links from the
  // Compliance tab's Prepare Renewal handler. When present, the
  // list page auto-expands the matching renewal card on landing so
  // the operator drops directly onto the right permit (vs. hunting
  // through a list of all the project's renewals). MR.1 polish.
  const { id: projectId, permitId: deepLinkPermitId } = useLocalSearchParams();
  const { isAuthenticated, isLoading: authLoading, user } = useAuth();
  const toast = useToast();

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [renewals, setRenewals] = useState([]);
  const [expandedId, setExpandedId] = useState(null);
  const [preparing, setPreparing] = useState(null);
  const [projectName, setProjectName] = useState('');
  const [renewalData, setRenewalData] = useState(null);
  // OFFLINE vs EMPTY — 'ok' | 'offline' | 'error'. "No Renewals Pending" tells
  // a GC no permit needs action; an unreachable server is not entitled to say
  // that, and a missed renewal window is an expired permit.
  const [fetchState, setFetchState] = useState('ok');

  // MR.7: filing_jobs cache, keyed by permit_renewal_id. Populated
  // lazily on expand (we don't pre-fetch jobs for every renewal in
  // the list — that would be N round-trips on page load just for the
  // collapsed cards). The active job (if any) drives ManualRenewalPanel
  // to render FilingStatusCard instead of the File button; the full
  // list drives FilingHistorySection underneath.
  const [filingJobsByRenewalId, setFilingJobsByRenewalId] = useState({});
  // Per-renewal read state for the filing_jobs cache. FilingHistorySection
  // auto-hides when the list is empty, so a failed read used to silently
  // erase a permit's filing history rather than saying it is unknown.
  const [filingJobsStateById, setFilingJobsStateById] = useState({});

  const fetchFilingJobsFor = async (renewalId) => {
    if (!renewalId) return;
    const res = await settleFetch(() =>
      apiClient.get(`/api/permit-renewals/${renewalId}/filing-jobs`)
    );
    setFilingJobsStateById((prev) => ({ ...prev, [renewalId]: res.status }));
    if (res.status === 'ok') {
      setFilingJobsByRenewalId((prev) => ({
        ...prev,
        [renewalId]: res.data?.data?.filing_jobs || [],
      }));
    } else {
      console.warn(
        '[permit-renewal] filing_jobs fetch failed for',
        renewalId,
        res.error?.message || res.error
      );
    }
  };

  // Auth guard
  useEffect(() => {
    if (authLoading) return;
    if (isAuthenticated === false) {
      const timer = setTimeout(() => router.replace('/login'), 0);
      return () => clearTimeout(timer);
    }
  }, [isAuthenticated, authLoading]);

  useEffect(() => {
    if (isAuthenticated && projectId) fetchRenewals();
  }, [isAuthenticated, projectId]);

  // MR.1 deep-link: when the page lands with ?permitId=<dob_log_id>,
  // auto-expand the matching renewal card after renewals load. The
  // match is on renewal.permit_dob_log_id (which is the dob_log id
  // the deep-link carries), not renewal.id (which is the renewal
  // record's own _id). One-shot: fires once renewals are populated;
  // subsequent expand/collapse interactions are user-driven.
  useEffect(() => {
    if (!deepLinkPermitId || renewals.length === 0) return;
    const target = renewals.find(
      (r) => r.permit_dob_log_id === deepLinkPermitId
    );
    if (target) setExpandedId(target.id);
  }, [deepLinkPermitId, renewals]);

  // MR.7: lazy-fetch filing_jobs when a renewal is expanded. This is
  // the only place we fire the /filing-jobs round-trip on initial
  // load — the collapsed list of renewal cards doesn't need them.
  // Re-fetches if the expanded renewal hasn't been fetched yet OR
  // when something downstream (enqueue, cancel, terminal transition)
  // calls the onJobsChange callback we pass to ManualRenewalPanel.
  useEffect(() => {
    if (!expandedId) return;
    if (filingJobsByRenewalId[expandedId] !== undefined) return; // already cached
    fetchFilingJobsFor(expandedId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expandedId]);

  const fetchRenewals = async () => {
    if (!loading) setRefreshing(true);
    const res = await settleFetch(() => renewalAPI.list(projectId));
    setFetchState(res.status);
    if (res.status === 'ok') {
      const data = res.data || {};
      setRenewals(data.renewals || []);
      if (data.renewals?.length > 0 && data.renewals[0].project_name) {
        setProjectName(data.renewals[0].project_name);
      }
    } else {
      console.error('Failed to fetch renewals:', res.error);
      if (res.status === 'offline') {
        toast.warning('Offline', 'Renewals are unavailable offline — this is not "nothing pending".');
      } else {
        toast.error('Error', 'Could not load permit renewals');
      }
    }
    setLoading(false);
    setRefreshing(false);
  };

  // ── Prepare Renewal (triggers RPA) ────────────────────────────────
  const handlePrepare = async (renewal) => {
    setPreparing(renewal.id);
    try {
      const result = await renewalAPI.prepare(
        renewal.permit_dob_log_id,
        renewal.project_id
      );
      setRenewalData(result);
      toast.success(
        'Renewal Prepared',
        'Review the details below and complete the renewal on DOB NOW.'
      );
      await fetchRenewals();
    } catch (error) {
      // Eligibility is decided server-side — an unreachable network is not a
      // "Not Eligible" verdict, and nothing was prepared.
      if (isOfflineError(error)) {
        toast.error('Offline', 'Preparing a renewal needs a connection. Eligibility was not checked and nothing was prepared.');
      } else {
        const detail = error.response?.data?.detail;
        if (typeof detail === 'object' && detail.blocking_reasons) {
          toast.error('Not Eligible', detail.blocking_reasons.join('\n'));
        } else {
          toast.error(
            'Error',
            typeof detail === 'string'
              ? detail
              : 'Could not prepare renewal'
          );
        }
      }
    } finally {
      setPreparing(null);
    }
  };

  // ── Open DOB NOW (deep-link) ──────────────────────────────────────
  const handleOpenDobNow = async (renewal) => {
    const url = renewal.dob_now_url;
    if (!url) {
      toast.error('Error', 'DOB NOW URL not available yet. Prepare the renewal first.');
      return;
    }

    try {
      const supported = await Linking.canOpenURL(url);
      if (supported) {
        await Linking.openURL(url);
        toast.info(
          'Opening DOB NOW',
          'Log in with your NYC.ID, sign the filing, and pay the DOB fee. LeveLog will detect completion automatically.'
        );
      } else {
        toast.error('Error', 'Cannot open DOB NOW URL');
      }
    } catch (error) {
      toast.error('Error', 'Failed to open DOB NOW');
    }
  };

  // ── Stats ─────────────────────────────────────────────────────────
  const eligibleCount = renewals.filter(
    (r) => r.status === 'eligible'
  ).length;
  const awaitingCount = renewals.filter((r) =>
    ['draft_ready', 'awaiting_gc'].includes(r.status)
  ).length;
  const completedCount = renewals.filter(
    (r) => r.status === 'completed'
  ).length;
  const blockedCount = renewals.filter((r) =>
    ['needs_insurance', 'ineligible_insurance', 'ineligible_license', 'failed'].includes(
      r.status
    )
  ).length;

  const renderStats = () => (
    <View style={s.statsRow}>
      <StatCard style={s.statCard}>
        <Text style={s.statValue}>{eligibleCount}</Text>
        <Text style={s.statLabel}>Ready</Text>
      </StatCard>
      <StatCard style={s.statCard}>
        <Text style={[s.statValue, { color: '#8b5cf6' }]}>
          {awaitingCount}
        </Text>
        <Text style={s.statLabel}>Awaiting GC</Text>
      </StatCard>
      <StatCard style={s.statCard}>
        <Text style={[s.statValue, { color: semantic.verified }]}>
          {completedCount}
        </Text>
        <Text style={s.statLabel}>Done</Text>
      </StatCard>
      <StatCard style={s.statCard}>
        <Text style={[s.statValue, { color: semantic.attention }]}>
          {blockedCount}
        </Text>
        <Text style={s.statLabel}>Blocked</Text>
      </StatCard>
    </View>
  );

  // ── Renewal Card ──────────────────────────────────────────────────
  const renderRenewalCard = (renewal) => {
    const isExpanded = expandedId === renewal.id;
    // MR.1 polish: getBadgeConfig overrides the card-header badge
    // when renewal.action.kind is in the manual-renewal family
    // (manual_renewal_dob_now, manual_renewal_lapsed, shed_renewal).
    // Otherwise falls through to STATUS_CONFIG[renewal.status] —
    // identical behavior to the prior getStatusConfig call site.
    const statusCfg = getBadgeConfig(renewal);
    const StatusIcon = statusCfg.icon;
    const daysLeft = renewal.days_until_expiry;
    const isUrgent = daysLeft !== null && daysLeft <= 7;
    const canPrepare = renewal.status === 'eligible';
    const canOpenDob = renewal.status === 'eligible' || (['draft_ready', 'awaiting_gc'].includes(renewal.status) && renewal.dob_now_url);
    const isComplete = renewal.status === 'completed';

    return (
      <Pressable
        key={renewal.id}
        onPress={() =>
          setExpandedId(isExpanded ? null : renewal.id)
        }
      >
        <GlassCard style={s.renewalCard}>
          {/* Header */}
          <View style={s.cardHeader}>
            <View style={s.cardHeaderLeft}>
              <View
                style={[
                  s.statusDot,
                  { backgroundColor: statusCfg.color },
                ]}
              />
              <View
                style={[
                  s.statusBadge,
                  {
                    backgroundColor: statusCfg.bg,
                    borderColor: statusCfg.color + '40',
                  },
                ]}
              >
                <StatusIcon
                  size={14}
                  color={statusCfg.color}
                  strokeWidth={2}
                />
                <Text
                  style={[
                    s.statusLabel,
                    { color: statusCfg.textColor || statusCfg.color },
                  ]}
                >
                  {statusCfg.label}
                </Text>
              </View>
            </View>
            <View style={s.cardHeaderRight}>
              {daysLeft !== null && (
                <View
                  style={[
                    s.daysChip,
                    (isUrgent || daysLeft < 0) && s.daysChipUrgent,
                  ]}
                >
                  <Clock
                    size={12}
                    color={
                      (isUrgent || daysLeft < 0) ? semantic.critical : colors.text.muted
                    }
                  />
                  <Text
                    style={[
                      s.daysText,
                      (isUrgent || daysLeft < 0) && {
                        color: semantic.criticalText,
                        fontWeight: '700',
                      },
                    ]}
                  >
                    {daysLeft < 0 ? `${Math.abs(daysLeft)}d overdue` : `${daysLeft}d`}
                  </Text>
                </View>
              )}
              {isExpanded ? (
                <ChevronUp
                  size={16}
                  color={colors.text.muted}
                />
              ) : (
                <ChevronDown
                  size={16}
                  color={colors.text.muted}
                />
              )}
            </View>
          </View>

          {/* Summary */}
          <View style={s.cardBody}>
            {/* MR.1 polish — Issue 2: a single S1 filing can split
                into multiple work permits (general construction +
                plumbing + sprinklers), all sharing the same
                job_number. Append the work-type/permit-type in
                parentheses so each card is unambiguous in a list of
                related permits.
                The persisted renewal record carries `permit_type`
                (writer source: eligibility.permit_type, derived
                from dob_log.permit_type). `work_type` may also be
                present on records built via the dob_logs fallback
                path (renewalAPI.list lines ~85-95). Prefer
                work_type when set since it's more specific
                ("Plumbing" vs. permit_type's "NB"/"A1"/etc.).
                Schema gap: the canonical full work-permit number
                with a -PL/-SP suffix (e.g. B00736930-S1-PL) is not
                on the renewal record. Backend follow-up needed if
                you want to display that form verbatim; for now
                "Job {job_number} ({work_type})" carries the same
                disambiguation. */}
            <Text style={s.jobNumber}>
              Job {(() => {
                const job = renewal.job_number;
                const wt = renewal.work_type || renewal.permit_type;
                if (!job) return '—';
                if (!wt) return job;
                return `${job} (${wt})`;
              })()}
            </Text>
            {/* v2 enrichment: when limiting_factor.label is present,
                the "why this date" reason becomes the primary expiry
                line. effective_expiry (post §1.1 ceilings) replaces
                the calendar expiration; the calendar date is demoted
                to a small caption when the two differ. Falls back to
                the legacy "Expires {current_expiration}" line when v2
                fields are absent — that's the deploy-window state
                between 6.2.1 ship and the dispatcher flip. */}
            {renewal.limiting_factor?.label ? (
              <>
                <Text style={s.permitType}>
                  {renewal.permit_type || 'Work Permit'} · Expires{' '}
                  {formatDate(renewal.effective_expiry || renewal.current_expiration)}
                  {' — '}
                  {renewal.limiting_factor.label}
                </Text>
                {renewal.effective_expiry &&
                 renewal.current_expiration &&
                 renewal.effective_expiry !== renewal.current_expiration && (
                  <Text style={s.expiryCalendarCaption}>
                    Calendar: {formatDate(renewal.current_expiration)}
                  </Text>
                )}
              </>
            ) : (
              <Text style={s.permitType}>
                {renewal.permit_type || 'Work Permit'} · Expires{' '}
                {formatDate(renewal.current_expiration)}
              </Text>
            )}
            {/* Strategy badge — only when the v2 dispatcher populated
                renewal_strategy. Absent means legacy/shadow mode and
                we render nothing here. */}
            {renewal.renewal_strategy && (
              <View style={s.strategyBadge}>
                <Text style={s.strategyText}>
                  {formatStrategy(renewal.renewal_strategy)}
                </Text>
              </View>
            )}
          </View>

          {/* Expanded Details. MR.1.5: actionRenderers map dispatch.
              When renewal.action.kind matches a registered renderer,
              that component fully replaces the expanded-section
              content. Permits whose action.kind doesn't match fall
              through to the original status-driven default render
              (statusDesc + GC license + insurance + needs_insurance
              CTA + Next Steps + blocking_reasons + BIS legacy banner
              + action buttons). MR.1's three suppression conditionals
              on the Next Steps and Blocking Reasons blocks are
              removed because matching kinds never reach those blocks
              now — the takeover is complete. */}
          {isExpanded && (() => {
            const ActionRenderer = actionRenderers[renewal.action?.kind];
            // MR.14 4c: ManualRenewalPanel no longer needs the
            // filing_jobs cache — its render is driven by fields ON
            // the renewal doc (manual_renewal_started_at, status,
            // new_expiration_date). The cache stays around solely
            // for FilingHistorySection, which auto-hides when empty
            // (so new permits with no historical jobs render nothing
            // there).
            const filingJobsForThisRenewal =
              filingJobsByRenewalId[renewal.id] || [];
            const filingJobsState = filingJobsStateById[renewal.id] || 'ok';
            const refetchRenewals = () => fetchRenewals();
            if (ActionRenderer) {
              return (
                <View style={s.expandedSection}>
                  {filingJobsState !== 'ok' && (
                    <OfflineNotice
                      mode={filingJobsState}
                      detail={filingJobsState === 'offline'
                        ? 'Filing history could not be loaded for this permit, so nothing below reflects past filings. Filing itself needs a connection.'
                        : 'Filing history could not be loaded for this permit.'}
                    />
                  )}
                  <ActionRenderer
                    renewal={renewal}
                    onRenewalChange={refetchRenewals}
                  />
                  {/* Read-only history of every filing_job (terminal +
                      non-terminal) for this permit. Auto-hides when
                      the list is empty — and after MR.14 4a removed
                      the worker, no new filing_jobs land, so this
                      section only renders for permits with pre-4a
                      historical attempts. */}
                  <FilingHistorySection filingJobs={filingJobsForThisRenewal} />
                </View>
              );
            }
            return (
              <View style={s.expandedSection}>
                <Text style={s.statusDesc}>
                  {statusCfg.description}
                </Text>

              {/* GC License */}
              {renewal.gc_license_number && (
                <View style={s.infoRow}>
                  <Building2
                    size={14}
                    color={colors.text.muted}
                  />
                  <Text style={s.infoText}>
                    License: {renewal.gc_license_number} —{' '}
                    {renewal.gc_license_status || 'Unknown'}
                  </Text>
                </View>
              )}

              {/* Insurance */}
              {(renewal.insurance_gl_expiry ||
                renewal.insurance_wc_expiry ||
                renewal.insurance_db_expiry) && (
                <SheenView style={s.insuranceBlock}>
                  <Text style={s.insuranceTitle}>
                    Insurance Coverage
                  </Text>
                  {renewal.insurance_gl_expiry && (
                    <View style={s.insuranceRow}>
                      <Text style={s.insuranceLabel}>
                        General Liability
                      </Text>
                      <Text style={s.insuranceValue}>
                        {formatDate(renewal.insurance_gl_expiry)}
                      </Text>
                    </View>
                  )}
                  {renewal.insurance_wc_expiry && (
                    <View style={s.insuranceRow}>
                      <Text style={s.insuranceLabel}>
                        Workers' Comp
                      </Text>
                      <Text style={s.insuranceValue}>
                        {formatDate(renewal.insurance_wc_expiry)}
                      </Text>
                    </View>
                  )}
                  {renewal.insurance_db_expiry && (
                    <View style={s.insuranceRow}>
                      <Text style={s.insuranceLabel}>
                        Disability
                      </Text>
                      <Text style={s.insuranceValue}>
                        {formatDate(renewal.insurance_db_expiry)}
                      </Text>
                    </View>
                  )}
                </SheenView>
              )}

              {/* needs_insurance: soft-prompt CTA sending the admin to Settings */}
              {renewal.status === 'needs_insurance' && (
                <GlassCard
                  style={{
                    backgroundColor: semantic.attentionBg,
                    borderColor: semantic.attentionBorder,
                    borderWidth: 1,
                    marginBottom: 12,
                    padding: 14,
                  }}
                >
                  <View style={{ flexDirection: 'row', alignItems: 'flex-start', gap: 10 }}>
                    <ShieldAlert size={18} color={semantic.attention} style={{ marginTop: 2 }} />
                    <View style={{ flex: 1 }}>
                      <Text style={{ fontFamily: typography.semibold, fontSize: 14, color: semantic.attention, marginBottom: 4 }}>
                        Insurance Required
                      </Text>
                      <Text style={{ fontFamily: typography.regular, fontSize: 13, color: colors.text.secondary, lineHeight: 18 }}>
                        Your insurance expiry dates haven't been entered yet. This is required to verify renewal eligibility.
                      </Text>
                      <GlassButton
                        title="Go to Settings"
                        icon={<ExternalLink size={14} color={colors.text.primary} />}
                        onPress={() => router.push('/settings')}
                        style={{ marginTop: 12, alignSelf: 'flex-start' }}
                      />
                    </View>
                  </View>
                </GlassCard>
              )}

              {/* v2 Next Steps — populated by `_build_action` in
                  eligibility_v2.py when the dispatcher is in live
                  mode. Absent in shadow / legacy / off mode, in which
                  case this block doesn't render. action.instructions
                  is a string list; we number them for clarity.
                  MR.1.5: suppression conditional for
                  manual_renewal_dob_now removed — that branch is now
                  handled by the actionRenderers map dispatch above
                  and never reaches this fall-through code path. */}
              {renewal.action && (renewal.action.kind || (renewal.action.instructions || []).length > 0) && (
                <View style={s.actionBlock}>
                  {renewal.action.kind && (
                    <Text style={s.actionTitle}>
                      Next Steps · {formatActionKind(renewal.action.kind)}
                      {typeof renewal.action.deadline_days === 'number'
                        ? ` (${renewal.action.deadline_days}d)`
                        : ''}
                    </Text>
                  )}
                  {(renewal.action.instructions || []).map((step, i) => (
                    <View key={i} style={s.actionStepRow}>
                      <Text style={s.actionStepNum}>{i + 1}.</Text>
                      <Text style={s.actionStepText}>{step}</Text>
                    </View>
                  ))}
                </View>
              )}

              {/* Blocking Reasons — hidden for needs_insurance (CTA
                  card above covers it). MR.1.5: suppression
                  conditional for manual_renewal_dob_now removed —
                  that branch is handled by the actionRenderers map
                  dispatch above and never reaches this fall-through
                  code path. */}
              {renewal.status !== 'needs_insurance' &&
               renewal.blocking_reasons?.length > 0 && (
                <View style={s.blockingBlock}>
                  <AlertTriangle size={14} color={semantic.attention} />
                  {renewal.blocking_reasons.map((reason, i) => (
                    <Text key={i} style={s.blockingText}>
                      {reason}
                    </Text>
                  ))}
                </View>
              )}

              {/* BIS Legacy Banner */}
              {(renewalData?.renewal_path === 'bis_legacy' || renewal.renewal_path === 'bis_legacy') && (
                <GlassCard style={{ backgroundColor: semantic.attentionBg, borderColor: semantic.attentionBorder, borderWidth: 1, marginBottom: 12, padding: 14 }}>
                  <View style={{ flexDirection: 'row', alignItems: 'flex-start', gap: 10 }}>
                    <AlertTriangle size={18} color={semantic.attention} style={{ marginTop: 2 }} />
                    <View style={{ flex: 1 }}>
                      <Text style={{ fontFamily: typography.semibold, fontSize: 14, color: semantic.attention, marginBottom: 4 }}>
                        BIS Legacy Permit
                      </Text>
                      <Text style={{ fontFamily: typography.regular, fontSize: 13, color: colors.text.secondary, lineHeight: 18 }}>
                        This permit was filed through the legacy BIS system. Automated renewal is not available. Contact your expediter to file a Post Approval Amendment (PAA) or re-file through DOB NOW.
                      </Text>
                      <Pressable
                        onPress={() => Linking.openURL('https://a810-dobnow.nyc.gov/publish/')}
                        style={{ flexDirection: 'row', alignItems: 'center', gap: 6, marginTop: 10 }}
                      >
                        <ExternalLink size={14} color={colors.primary} />
                        <Text style={{ fontFamily: typography.medium, fontSize: 13, color: colors.primary }}>
                          Open DOB NOW
                        </Text>
                      </Pressable>
                    </View>
                  </View>
                </GlassCard>
              )}

              {/* Copyable Fields */}
              {renewalData?.copyable_fields?.map((field, i) => (
                <Pressable key={i} onPress={async () => {
                  await Clipboard.setStringAsync(field.value);
                  toast.success('Copied', `${field.label} copied to clipboard`);
                }}>
                  <GlassCard style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', padding: 14, marginBottom: 8 }}>
                    <View>
                      <Text style={{ fontSize: 11, color: colors.text.muted, textTransform: 'uppercase', letterSpacing: 0.5 }}>{field.label}</Text>
                      <Text style={{ fontSize: 15, color: colors.text.primary, marginTop: 2 }}>{field.value || '\u2014'}</Text>
                    </View>
                    <Copy size={16} color={colors.text.muted} />
                  </GlassCard>
                </Pressable>
              ))}

              {/* Action Buttons */}
              <View style={s.actionsRow}>
                {canPrepare && !(renewalData?.renewal_path === 'bis_legacy' || renewal.renewal_path === 'bis_legacy') && (
                  <GlassButton
                    title={
                      preparing === renewal.id
                        ? 'Preparing...'
                        : 'Prepare Renewal'
                    }
                    icon={
                      preparing === renewal.id ? (
                        <ActivityIndicator
                          size="small"
                          color={colors.text.primary}
                        />
                      ) : (
                        <FileCheck
                          size={16}
                          color={semantic.verified}
                        />
                      )
                    }
                    onPress={() => handlePrepare(renewal)}
                    disabled={preparing === renewal.id}
                    style={[
                      s.actionBtn,
                      { borderColor: semantic.verifiedBorder },
                    ]}
                  />
                )}

                {canOpenDob && !(renewalData?.renewal_path === 'bis_legacy' || renewal.renewal_path === 'bis_legacy') && (
                  // MR.14 4c: This branch renders ONLY for the
                  // legacy default-path render — the manual_renewal_dob_now
                  // permits hit the actionRenderers takeover above and
                  // never reach here. The "Automated filing" affordance
                  // is permanently disabled in v1: LeveLog never files,
                  // the user files manually at DOB NOW with the values
                  // surfaced by ManualRenewalPanel's StartRenewalPanel.
                  <GlassButton
                    title="Automated filing — coming soon"
                    icon={
                      <ExternalLink
                        size={16}
                        color={colors.text.muted}
                      />
                    }
                    onPress={() => {}}
                    disabled
                    style={[
                      s.actionBtn,
                      { borderColor: colors.glass.border, opacity: 0.6 },
                    ]}
                  />
                )}

                {isComplete && (
                  <View style={s.completedBadge}>
                    <BadgeCheck
                      size={16}
                      color={semantic.verified}
                    />
                    <Text style={s.completedText}>
                      Permit renewed successfully
                    </Text>
                  </View>
                )}

                {renewal.status === 'failed' && (
                  <View style={s.completedBadge}>
                    <XCircle size={16} color={semantic.critical} />
                    <Text
                      style={[
                        s.completedText,
                        { color: semantic.criticalText },
                      ]}
                    >
                      Manual renewal required on DOB NOW
                    </Text>
                  </View>
                )}
              </View>
              </View>
            );
          })()}
        </GlassCard>
      </Pressable>
    );
  };

  // ── Main Render ───────────────────────────────────────────────────
  if (authLoading || loading) {
    return (
      <AnimatedBackground>
        <SafeAreaView style={s.container} edges={['top']}>
          <View style={s.loadingContainer}>
            <ActivityIndicator
              size="large"
              color={colors.text.primary}
            />
            <Text style={s.loadingText}>LOADING RENEWALS</Text>
          </View>
        </SafeAreaView>
      </AnimatedBackground>
    );
  }

  return (
    <AnimatedBackground>
      <SafeAreaView style={s.container} edges={['top']}>
        {/* Header */}
        <View style={s.header}>
          <View style={s.headerLeft}>
            <Pressable
              onPress={() => backOr(router, `/project/${projectId}`)}
              style={s.backBtn}
            >
              <ArrowLeft
                size={20}
                color={colors.text.primary}
              />
            </Pressable>
            <View>
              <Text style={s.headerTitle}>
                Permit Renewals
              </Text>
              {projectName ? (
                <Text style={s.headerSubtitle}>
                  {projectName}
                </Text>
              ) : null}
            </View>
          </View>
        </View>

        <ScrollView
          style={s.scroll}
          contentContainerStyle={s.scrollContent}
          showsVerticalScrollIndicator={false}
          refreshControl={
            <RefreshControl
              refreshing={refreshing}
              onRefresh={fetchRenewals}
              tintColor={colors.text.muted}
            />
          }
        >
          {renderStats()}

          {/* Info Banner */}
          <GlassCard style={s.infoBanner}>
            <View style={s.infoBannerContent}>
              <IconPod size={40}>
                <Shield
                  size={20}
                  color={colors.text.primary}
                  strokeWidth={1.5}
                />
              </IconPod>
              <View style={s.infoBannerText}>
                <Text style={s.infoBannerTitle}>
                  One-Tap Renewal
                </Text>
                <Text style={s.infoBannerDesc}>
                  Expiring permits appear here automatically.
                  LeveLog prepares the draft — you just sign
                  and pay on DOB NOW.
                </Text>
              </View>
            </View>
          </GlassCard>

          {/* Cards */}
          {renewals.length === 0 && fetchState !== 'ok' ? (
            <OfflineNotice
              mode={fetchState}
              detail={fetchState === 'offline'
                ? 'Permit renewals could not be loaded. Do NOT read this as "nothing pending" — a permit may be approaching expiry. Preparing and filing both need a connection.'
                : 'Permit renewals could not be loaded, so pending renewals are unknown.'}
            />
          ) : renewals.length === 0 ? (
            <GlassCard style={s.emptyCard}>
              <ShieldCheck
                size={48}
                strokeWidth={1}
                color={colors.text.subtle}
              />
              <Text style={s.emptyTitle}>
                No Renewals Pending
              </Text>
              <Text style={s.emptyDesc}>
                When permits approach renewal, you'll see them here.
              </Text>
            </GlassCard>
          ) : (
            <View style={s.cardsList}>
              {renewals.map(renderRenewalCard)}
            </View>
          )}

          <View style={{ height: 100 }} />
        </ScrollView>
      </SafeAreaView>
    </AnimatedBackground>
  );
}

// ══════════════════════════════════════════════════════════════════════════════
// STYLES
// ══════════════════════════════════════════════════════════════════════════════

function buildStyles(colors, isDark) {
  return StyleSheet.create({
    container: { flex: 1 },
    loadingContainer: {
      flex: 1,
      justifyContent: 'center',
      alignItems: 'center',
      gap: spacing.md,
    },
    loadingText: {
      fontFamily: typography.medium,
      fontSize: 12,
      color: colors.text.muted,
      letterSpacing: 2,
    },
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
      gap: spacing.md,
    },
    backBtn: {
      width: 40,
      height: 40,
      borderRadius: borderRadius.full,
      backgroundColor: colors.glass.background,
      borderWidth: 1,
      borderColor: colors.glass.border,
      alignItems: 'center',
      justifyContent: 'center',
    },
    headerTitle: {
      fontFamily: typography.semibold,
      fontSize: 18,
      color: colors.text.primary,
    },
    headerSubtitle: {
      fontFamily: typography.regular,
      fontSize: 13,
      color: colors.text.muted,
      marginTop: 1,
    },
    scroll: { flex: 1 },
    scrollContent: {
      paddingHorizontal: spacing.lg,
      paddingTop: spacing.sm,
      paddingBottom: 120,
    },
    statsRow: {
      flexDirection: 'row',
      gap: spacing.sm,
      marginBottom: spacing.lg,
    },
    statCard: {
      flex: 1,
      alignItems: 'center',
      paddingVertical: spacing.md,
    },
    statValue: {
      fontFamily: typography.bold,
      fontSize: 22,
      color: colors.text.primary,
    },
    statLabel: {
      fontFamily: typography.regular,
      fontSize: 11,
      color: colors.text.muted,
      marginTop: 2,
      letterSpacing: 0.5,
    },
    infoBanner: { marginBottom: spacing.lg },
    infoBannerContent: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: spacing.md,
    },
    infoBannerText: { flex: 1 },
    infoBannerTitle: {
      fontFamily: typography.semibold,
      fontSize: 15,
      color: colors.text.primary,
      marginBottom: 3,
    },
    infoBannerDesc: {
      fontFamily: typography.regular,
      fontSize: 13,
      color: colors.text.secondary,
      lineHeight: 18,
    },
    cardsList: { gap: spacing.md },
    renewalCard: { marginBottom: 0 },
    cardHeader: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      marginBottom: spacing.sm,
    },
    cardHeaderLeft: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: spacing.sm,
    },
    cardHeaderRight: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: spacing.sm,
    },
    statusDot: {
      width: 8,
      height: 8,
      borderRadius: 4,
    },
    statusBadge: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 4,
      paddingHorizontal: spacing.sm,
      paddingVertical: 3,
      borderRadius: borderRadius.md,
      borderWidth: 1,
    },
    statusLabel: {
      fontFamily: typography.medium,
      fontSize: 11,
      letterSpacing: 0.3,
    },
    daysChip: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 3,
      paddingHorizontal: spacing.sm,
      paddingVertical: 2,
      borderRadius: borderRadius.sm,
      backgroundColor: colors.glass.background,
    },
    daysChipUrgent: { backgroundColor: semantic.criticalBg },
    daysText: {
      fontFamily: typography.medium,
      fontSize: 12,
      color: colors.text.muted,
    },
    cardBody: { marginBottom: spacing.xs },
    jobNumber: {
      fontFamily: typography.semibold,
      fontSize: 16,
      color: colors.text.primary,
      marginBottom: 2,
    },
    permitType: {
      fontFamily: typography.regular,
      fontSize: 13,
      color: colors.text.secondary,
    },
    expiryCalendarCaption: {
      fontFamily: typography.regular,
      fontSize: 11,
      color: colors.text.muted,
      marginTop: 2,
    },
    strategyBadge: {
      alignSelf: 'flex-start',
      marginTop: 6,
      paddingHorizontal: spacing.sm,
      paddingVertical: 3,
      borderRadius: borderRadius.sm,
      backgroundColor: colors.glass.background,
      borderWidth: 1,
      borderColor: colors.glass.border,
    },
    strategyText: {
      fontFamily: typography.medium,
      fontSize: 11,
      letterSpacing: 0.3,
      color: colors.text.secondary,
    },
    expandedSection: {
      marginTop: spacing.md,
      paddingTop: spacing.md,
      borderTopWidth: 1,
      borderTopColor: colors.glass.border,
    },
    statusDesc: {
      fontFamily: typography.regular,
      fontSize: 13,
      color: colors.text.secondary,
      marginBottom: spacing.md,
      lineHeight: 18,
    },
    infoRow: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: spacing.sm,
      marginBottom: spacing.sm,
    },
    infoText: {
      fontFamily: typography.regular,
      fontSize: 13,
      color: colors.text.secondary,
    },
    insuranceBlock: {
      backgroundColor: colors.glass.background,
      borderRadius: borderRadius.lg,
      padding: spacing.md,
      marginBottom: spacing.md,
      borderWidth: 1,
      borderColor: colors.glass.border,
    },
    insuranceTitle: {
      fontFamily: typography.semibold,
      fontSize: 12,
      color: colors.text.muted,
      letterSpacing: 0.5,
      textTransform: 'uppercase',
      marginBottom: spacing.sm,
    },
    insuranceRow: {
      flexDirection: 'row',
      justifyContent: 'space-between',
      paddingVertical: 4,
    },
    insuranceLabel: {
      fontFamily: typography.regular,
      fontSize: 13,
      color: colors.text.secondary,
    },
    insuranceValue: {
      fontFamily: typography.medium,
      fontSize: 13,
      color: colors.text.primary,
    },
    blockingBlock: {
      backgroundColor: semantic.attentionBg,
      borderRadius: borderRadius.lg,
      padding: spacing.md,
      marginBottom: spacing.md,
      gap: spacing.xs,
      borderWidth: 1,
      borderColor: semantic.attentionBorder,
    },
    actionBlock: {
      backgroundColor: withAlpha(colors.primary, 0.06),
      borderRadius: borderRadius.lg,
      padding: spacing.md,
      marginBottom: spacing.md,
      borderWidth: 1,
      borderColor: withAlpha(colors.primary, 0.19),
    },
    actionTitle: {
      fontFamily: typography.semibold,
      fontSize: 13,
      color: colors.primary,
      marginBottom: spacing.sm,
      letterSpacing: 0.3,
    },
    actionStepRow: {
      flexDirection: 'row',
      gap: spacing.sm,
      marginBottom: 4,
    },
    actionStepNum: {
      fontFamily: typography.semibold,
      fontSize: 13,
      color: colors.primary,
      minWidth: 18,
    },
    actionStepText: {
      fontFamily: typography.regular,
      fontSize: 13,
      color: colors.text.secondary,
      lineHeight: 18,
      flex: 1,
    },
    // MR.1.5: manualRenewal* styles moved to
    // frontend/src/components/permit-renewal/ManualRenewalPanel.jsx
    blockingText: {
      fontFamily: typography.regular,
      fontSize: 13,
      color: semantic.attention,
      lineHeight: 18,
    },
    actionsRow: { gap: spacing.sm },
    actionBtn: { marginBottom: 0 },
    completedBadge: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: spacing.sm,
      paddingVertical: spacing.sm,
    },
    completedText: {
      fontFamily: typography.medium,
      fontSize: 13,
      color: semantic.verified,
    },
    emptyCard: {
      alignItems: 'center',
      paddingVertical: spacing.xxl,
      gap: spacing.md,
    },
    emptyTitle: {
      fontFamily: typography.semibold,
      fontSize: 16,
      color: colors.text.primary,
    },
    emptyDesc: {
      fontFamily: typography.regular,
      fontSize: 13,
      color: colors.text.muted,
      textAlign: 'center',
      lineHeight: 18,
      maxWidth: 280,
    },
  });
}
