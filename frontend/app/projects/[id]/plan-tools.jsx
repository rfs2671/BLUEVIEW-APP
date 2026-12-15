import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  View, Text, StyleSheet, ScrollView, Pressable, ActivityIndicator, Platform, TextInput,
} from 'react-native';
import { useRouter, useLocalSearchParams } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import * as FileSystem from 'expo-file-system/legacy';
import * as Sharing from 'expo-sharing';
import {
  ArrowLeft, FileSpreadsheet, Box, AlertTriangle, CheckCircle2, Clock, Info, ChevronDown, ChevronUp, CloudOff,
} from 'lucide-react-native';
import AnimatedBackground from '../../../src/components/AnimatedBackground';
import { GlassCard } from '../../../src/components/GlassCard';
import ConfirmDialog from '../../../src/components/ConfirmDialog';
import HeaderBrand from '../../../src/components/HeaderBrand';
import ModelViewer from '../../../src/components/ModelViewer';
import { useToast } from '../../../src/components/Toast';
import apiClient, { getToken, planToolsAPI } from '../../../src/utils/api';
import { useAuth } from '../../../src/context/AuthContext';
import { useTheme } from '../../../src/context/ThemeContext';
import { useIsDesktop } from '../../../src/hooks/useIsDesktop';
import { useNetworkStatus } from '../../../src/hooks/useNetworkStatus';
import { spacing, borderRadius, typography } from '../../../src/styles/theme';
import {
  canUsePlanTools, canRunPlanReading, normalizeModel, normalizeClash, classifyFailure, STATE_WORDS,
  clashStatusLabel, filterClash, clashTracks, levelLabel, sortLevels, plainPart, describePlanReading,
  runOutcome, RUN_CONFIRM, downloadErrorText, trackLabel, CLASH_STATUS, describeFloorHeight,
  parseFeetInches, floorHeightConfirm, floorSaveError, FLOOR_HEIGHT_HELP, setOptions, defaultSet,
  quantitiesCard, modelCard, problemsCard, meetsLine, whereWords, itemDetails, groupByFloor, pageGroups,
  plain, shortDate, marginLine,
} from '../../../src/utils/planTools';

// Project -> Takeoff & Model. Three big cards (Quantities, 3D building, Problems to
// check), each with its own plain status; a small Settings part and an
// "Update from drawings" button at the bottom. The words and the rules are in
// src/utils/planTools.js. Each card fills in on its own: nothing waits for the
// 3D library or the model file, which load only when the 3D card is opened.

const PAGE = 30;

// ── one part's fetch: loading | ok | unavailable | forbidden | offline | failed ─
function usePart(load, online) {
  const [part, setPart] = useState({ loadState: 'loading', data: null });
  const loadRef = useRef(load);
  loadRef.current = load;
  const seq = useRef(0);
  const run = useCallback(async () => {
    const n = (seq.current += 1);
    setPart((p) => ({ loadState: 'loading', data: p.data }));
    try {
      const data = await loadRef.current();
      if (n === seq.current) setPart({ loadState: 'ok', data });
    } catch (e) {
      if (n === seq.current) { setPart({ loadState: classifyFailure(e).state, data: null }); }
    }
  }, []);
  // `load` changes when the account arrives (a signed-in user is not known on the first render).
  useEffect(() => { run(); }, [run, load]);
  // Back online: whatever failed for want of a connection tries again.
  const loadStateRef = useRef(part.loadState);
  loadStateRef.current = part.loadState;
  const was = useRef(online);
  useEffect(() => {
    if (online && !was.current && loadStateRef.current === 'offline') run();
    was.current = online;
  }, [online, run]);
  return [part, run];
}

// Saves or hands over a workbook: a download on the web, the share sheet on a phone.
async function deliverWorkbook(projectId, name) {
  if (Platform.OS === 'web') {
    const { blob, fileName } = await planToolsAPI.workbook(projectId, name);
    const url = window.URL.createObjectURL(blob);
    const a = window.document.createElement('a');
    a.href = url;
    a.download = fileName;
    a.click();
    window.setTimeout(() => window.URL.revokeObjectURL(url), 4000);
    return;
  }
  const token = await getToken();
  const base = apiClient.defaults.baseURL || '';
  const target = `${FileSystem.cacheDirectory}${name.replace(/[^A-Za-z0-9._-]+/g, '_')}`;
  const { uri, status } = await FileSystem.downloadAsync(
    `${base}/api/projects/${projectId}/${name}`, target, { headers: { Authorization: `Bearer ${token}` } });
  if (status !== 200) {
    const e = new Error(`status ${status}`);
    e.response = { status };
    throw e;
  }
  if (!(await Sharing.isAvailableAsync())) throw new Error('sharing unavailable');
  await Sharing.shareAsync(uri, {
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    UTI: 'org.openxmlformats.spreadsheetml.sheet', dialogTitle: 'Save the Excel list',
  });
}

function useWorkbook(projectId, name) {
  const [state, setState] = useState({ busy: false, error: null });
  const go = useCallback(async () => {
    setState({ busy: true, error: null });
    try {
      await deliverWorkbook(projectId, name);
      setState({ busy: false, error: null });
    } catch (e) {
      setState({ busy: false, error: downloadErrorText(e) });
    }
  }, [projectId, name]);
  return [state, go];
}

// ── small parts ──────────────────────────────────────────────────────────────

// A big plain button: 52 points tall, a border you can see in light and dark.
function BigButton({ title, onPress, colors, selected, disabled, busy, style, flex }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled || busy}
      accessibilityRole="button"
      accessibilityState={{ selected: !!selected, disabled: !!(disabled || busy) }}
      style={[styles.bigButton, flex && styles.flex,
        { borderColor: selected ? colors.primary : colors.glass.border,
          backgroundColor: selected ? colors.chip : colors.glass.background,
          opacity: disabled ? 0.55 : 1 }, style]}
    >
      {busy ? <ActivityIndicator color={colors.primary} />
        : <Text style={[styles.bigButtonText, { color: colors.text.primary }]}>{title}</Text>}
    </Pressable>
  );
}

function BadgeIcon({ tone, colors }) {
  if (tone === 'ready') return <CheckCircle2 size={20} color={colors.status.success} />;
  if (tone === 'wait') return <Clock size={20} color={colors.text.secondary} />;
  if (tone === 'none') return <CheckCircle2 size={20} color={colors.status.success} />;
  if (tone === 'warn') return <AlertTriangle size={20} color={colors.state.attention} />;
  return <Info size={20} color={colors.state.attention} />;
}

// One of the three big cards: a button, one line of what it is, and a status.
function BigCard({ icon, title, meaning, card, onPress, colors, open, busy }) {
  const tint = card.tone === 'ready' || card.tone === 'none' ? colors.status.successBg
    : card.tone === 'stop' || card.tone === 'warn' ? colors.status.warningBg : 'transparent';
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={`${title}. ${card.badge}${card.note ? `. ${card.note}` : ''}`}
      accessibilityState={{ expanded: open === undefined ? undefined : !!open }}
      style={[styles.bigCard, { borderColor: open ? colors.primary : colors.glass.border,
                                backgroundColor: colors.glass.background }]}
    >
      <View style={styles.cardTop}>
        <View style={styles.cardIcon}>{icon}</View>
        <View style={styles.grow}>
          <Text style={[styles.cardTitle, { color: colors.text.primary }]}>{title}</Text>
          <Text style={[styles.cardMeaning, { color: colors.text.secondary }]}>{meaning}</Text>
        </View>
        {open === undefined ? null
          : (open ? <ChevronUp size={22} color={colors.text.secondary} /> : <ChevronDown size={22} color={colors.text.secondary} />)}
      </View>
      <View style={[styles.badge, { backgroundColor: tint, borderColor: colors.glass.border }]}>
        {card.tone === 'wait' || busy ? <ActivityIndicator size="small" color={colors.primary} />
          : <BadgeIcon tone={card.tone} colors={colors} />}
        <Text style={[styles.badgeText, styles.grow, { color: colors.text.primary }]}>
          {busy ? 'Getting the Excel list...' : card.badge}
        </Text>
      </View>
      {card.note ? <Text style={[styles.note, { color: colors.text.secondary }]}>{card.note}</Text> : null}
    </Pressable>
  );
}

// The full reason behind a short not-ready line, shut until tapped.
function CardDetails({ text, colors }) {
  const [open, setOpen] = useState(false);
  if (!text) return null;
  return (
    <View style={styles.cardDetails}>
      <Pressable onPress={() => setOpen((o) => !o)} accessibilityRole="button" accessibilityState={{ expanded: open }}
                 style={styles.detailsTap}>
        <Text style={[styles.label, { color: colors.primary }]}>{open ? 'Hide details' : 'Details'}</Text>
      </Pressable>
      {open ? <Text style={[styles.small, { color: colors.text.secondary }]}>{text}</Text> : null}
    </View>
  );
}

// A section that stays shut until it is tapped.
function Collapsible({ title, children, colors }) {
  const [open, setOpen] = useState(false);
  return (
    <View style={[styles.collapsible, { borderColor: colors.glass.border }]}>
      <Pressable onPress={() => setOpen((o) => !o)} accessibilityRole="button"
                 accessibilityState={{ expanded: open }} style={styles.collapsibleHead}>
        <Text style={[styles.label, styles.grow, { color: colors.text.primary }]}>{title}</Text>
        {open ? <ChevronUp size={20} color={colors.text.secondary} /> : <ChevronDown size={20} color={colors.text.secondary} />}
      </Pressable>
      {open ? <View style={styles.collapsibleBody}>{children}</View> : null}
    </View>
  );
}

function ReasonRows({ rows, colors }) {
  return rows.map((r, i) => (
    <Text key={`${r.what}-${i}`} style={[styles.small, { color: colors.text.secondary }]}>
      {r.what ? `${plain(r.what)}: ` : ''}{plain(r.why)}
    </Text>
  ));
}

function ProblemRow({ item, colors }) {
  const [open, setOpen] = useState(false);
  const flag = item.status !== CLASH_STATUS.withinTolerance;
  const rows = itemDetails(item);
  return (
    <View style={[styles.problem, { borderColor: colors.glass.border }]}>
      <Text style={[styles.problemLine, { color: colors.text.primary }]}>{meetsLine(item)}</Text>
      <Text style={[styles.small, { color: colors.text.secondary }]}>{whereWords(item)}</Text>
      <View style={styles.rowWrap}>
        <View style={[styles.pill, { borderColor: flag ? colors.state.attention : colors.glass.border }]}>
          {flag ? <AlertTriangle size={16} color={colors.state.attention} /> : <Info size={16} color={colors.text.secondary} />}
          <Text style={[styles.pillText, { color: colors.text.primary }]}>{clashStatusLabel(item.status)}</Text>
        </View>
        {rows.length ? (
          <Pressable onPress={() => setOpen((o) => !o)} accessibilityRole="button"
                     accessibilityState={{ expanded: open }} style={styles.detailsTap}>
            <Text style={[styles.label, { color: colors.primary }]}>{open ? 'Hide details' : 'Details'}</Text>
          </Pressable>
        ) : null}
      </View>
      {open ? (
        <View style={styles.detailRows}>
          {rows.map((r) => (
            <Text key={r.label} style={[styles.small, { color: colors.text.secondary }]}>
              <Text style={styles.strong}>{`${r.label}: `}</Text>{r.value}
            </Text>
          ))}
        </View>
      ) : null}
    </View>
  );
}

function ProblemsPanel({ clash, set, colors, onDownload, sheet, online }) {
  const [shown, setShown] = useState(PAGE);
  useEffect(() => { setShown(PAGE); }, [set]);
  const mine = filterClash(clash.items, { track: set });
  const groups = pageGroups(groupByFloor(mine), shown);
  const disagree = filterClash(clash.inconsistencies, { track: set });
  const sens = clash.summary && clash.summary.sensitivity ? marginLine(clash.summary.sensitivity) : '';
  return (
    <View style={styles.panelBody}>
      {mine.length === 0 ? (
        <Text style={[styles.body2, { color: colors.text.primary }]}>
          {`Nothing found for the ${trackLabel(set).toLowerCase()}.`}
        </Text>
      ) : null}
      {groups.map((g) => (
        <View key={g.label}>
          <Text style={[styles.floorHead, { color: colors.text.primary }]}>{g.label}</Text>
          {g.items.map((i) => <ProblemRow key={i.id} item={i} colors={colors} />)}
        </View>
      ))}
      {mine.length > shown ? (
        <BigButton title={`Show more (${mine.length - shown} left)`} colors={colors}
                   onPress={() => setShown((n) => n + PAGE)} />
      ) : null}
      <BigButton title="Download this list (Excel)" colors={colors} onPress={onDownload}
                 busy={sheet.busy} disabled={!online} />
      {sheet.error ? <Text style={[styles.small, { color: colors.status.error }]}>{sheet.error}</Text> : null}
      {disagree.length ? (
        <Collapsible title={`Drawings disagree with each other (${disagree.length})`} colors={colors}>
          {disagree.map((r) => (
            <View key={r.id} style={styles.gap2}>
              <Text style={[styles.small, { color: colors.text.primary }]}>{whereWords(r)}</Text>
              {r.note ? <Text style={[styles.small, { color: colors.text.secondary }]}>{plain(r.note)}</Text> : null}
            </View>
          ))}
        </Collapsible>
      ) : null}
      {clash.notChecked.length || sens ? (
        <Collapsible title={clash.notChecked.length ? `What we could not check (${clash.notChecked.length})` : 'How sure is this?'}
                     colors={colors}>
          <ReasonRows rows={clash.notChecked} colors={colors} />
          {sens ? <Text style={[styles.small, { color: colors.text.primary }]}>{sens}</Text> : null}
        </Collapsible>
      ) : null}
    </View>
  );
}

function ModelPanel({ track, colors, isDesktop, online, onRetry }) {
  const [levels, setLevels] = useState([]);
  const [level, setLevel] = useState(null);
  const [picked, setPicked] = useState(null);
  const [failed, setFailed] = useState(false);
  const viewerRef = useRef(null);
  const part = picked ? plainPart(picked) : null;
  const web = Platform.OS === 'web';
  const floors = sortLevels(levels);
  return (
    <View style={styles.panelBody}>
      {web && !failed && floors.length > 1 ? (
        <View style={styles.rowWrap}>
          <BigButton title="Whole building" selected={level === null} colors={colors} onPress={() => setLevel(null)} />
          {floors.map((l) => (
            <BigButton key={l} title={levelLabel(l)} selected={level === l} colors={colors} onPress={() => setLevel(l)} />
          ))}
        </View>
      ) : null}
      <ModelViewer
        ref={viewerRef}
        url={track.url}
        fileName={`levelog_${track.track}_3d.glb`}
        level={level}
        height={isDesktop ? 520 : 380}
        onLoaded={({ levels: l }) => setLevels(l)}
        onPick={setPicked}
        onFail={() => setFailed(true)}
      />
      {web && !failed ? (
        <View style={styles.panelBody}>
          {part ? (
            <View style={[styles.partCard, { borderColor: colors.primary }]} accessibilityLiveRegion="polite">
              <Text style={[styles.cardTitle, { color: colors.text.primary }]}>{part.name}</Text>
              {part.where ? <Text style={[styles.small, { color: colors.text.secondary }]}>{part.where}</Text> : null}
            </View>
          ) : (
            <Text style={[styles.small, { color: colors.text.secondary }]}>Drag to turn. Pinch to zoom.</Text>
          )}
          <BigButton title="Start over" colors={colors}
                     onPress={() => { setLevel(null); setPicked(null); if (viewerRef.current) viewerRef.current.resetView(); }} />
        </View>
      ) : null}
      {web && failed ? <BigButton title="Try again" colors={colors} disabled={!online} onPress={onRetry} /> : null}
      {track.refused.length ? (
        <Collapsible title={`What is not shown (${track.refused.length})`} colors={colors}>
          <ReasonRows rows={track.refused} colors={colors} />
        </Collapsible>
      ) : null}
    </View>
  );
}

export default function ProjectPlanToolsScreen() {
  const router = useRouter();
  const { id: projectId } = useLocalSearchParams();
  const { colors } = useTheme();
  const { user, isLoading: authLoading } = useAuth();
  const toast = useToast();
  const isDesktop = useIsDesktop();
  const { isOnline } = useNetworkStatus();
  const allowed = canUsePlanTools(user);
  const text = { color: colors.text.primary };
  const scrollRef = useRef(null);
  const settingsY = useRef(0);

  // ── the parts: each loads and shows by itself ────────────────────────────
  const [modelPart, reloadModel] = usePart(
    useCallback(async () => (allowed ? normalizeModel(await planToolsAPI.model(projectId)) : null),
      [projectId, allowed]), isOnline);
  const [clashPart, reloadClash] = usePart(
    useCallback(async () => (allowed ? normalizeClash(await planToolsAPI.clash(projectId)) : null),
      [projectId, allowed]), isOnline);
  const [readingPart, reloadReading] = usePart(
    useCallback(async () => (allowed ? planToolsAPI.planReadingStatus(projectId) : null),
      [projectId, allowed]), isOnline);
  const [heightPart, reloadHeight] = usePart(
    useCallback(async () => (allowed ? planToolsAPI.planSettings(projectId) : null), [projectId, allowed]), isOnline);
  const [takeoff, downloadTakeoff] = useWorkbook(projectId, 'takeoff.xlsx');
  const [clashSheet, downloadClashSheet] = useWorkbook(projectId, 'plan-clash.xlsx');

  // ── the floor height (Settings) ──────────────────────────────────────────
  const [heightText, setHeightText] = useState('');
  const [heightMsg, setHeightMsg] = useState(null);
  const [heightAsk, setHeightAsk] = useState(undefined);     // inches | null (clear) | undefined (not asking)
  const [heightSaving, setHeightSaving] = useState(false);
  const heightNow = describeFloorHeight(heightPart.data);
  useEffect(() => { setHeightText(heightNow.value); }, [heightNow.value]);
  const askHeight = () => {
    const r = parseFeetInches(heightText);
    if (r.error) { setHeightMsg(r.error); return; }
    setHeightMsg(null);
    setHeightAsk(r.inches);
  };
  const saveHeight = async () => {
    const inches = heightAsk;
    setHeightAsk(undefined);
    setHeightSaving(true);
    try {
      await planToolsAPI.savePlanSettings(projectId, inches);
      setHeightMsg(null);
      toast?.success?.('Floor height', inches == null ? 'Cleared.' : 'Saved.');
      await reloadHeight();
    } catch (e) {
      setHeightMsg(floorSaveError(e));
    }
    setHeightSaving(false);
  };

  // A reading in progress is looked at again every half minute.
  const running = !!(readingPart.data && readingPart.data.running);
  useEffect(() => {
    if (!running) return undefined;
    const t = setInterval(() => { reloadReading(); }, 30000);
    return () => clearInterval(t);
  }, [running, reloadReading]);

  // ── which drawings: the latest unless somebody switches; one set at a time ─
  const model = modelPart.data;
  const clash = clashPart.data;
  const known = new Set();
  if (model && model.status === 'ready') model.tracks.forEach((t) => known.add(t.track));
  if (clash && clash.status === 'ready') clashTracks(clash.items).forEach((t) => known.add(t));
  const sets = [...known];
  const [setKey, setSetKey] = useState(null);
  const activeSet = sets.includes(setKey) ? setKey : defaultSet(sets);
  const choices = setOptions(sets);

  // ── the three cards ──────────────────────────────────────────────────────
  const reading = describePlanReading(readingPart.data);
  const heightKnown = heightPart.loadState === 'ok' ? heightNow : null;
  const cardQ = quantitiesCard({ load: readingPart.loadState, reading, height: heightKnown, heightLoad: heightPart.loadState });
  const cardM = modelCard({ load: modelPart.loadState, model });
  const cardP = problemsCard({ load: clashPart.loadState, clash, set: activeSet });
  const track = model && model.status === 'ready' ? (model.tracks.find((t) => t.track === activeSet) || null) : null;

  // Which card is open. Until somebody taps one, the list of problems opens by itself when there are some.
  const [picked, setPicked] = useState(undefined);       // undefined = nobody chose yet
  const openCard = picked !== undefined ? picked : (cardP.canOpen && cardP.count > 0 ? 'problems' : null);
  const [seen3d, setSeen3d] = useState(false);
  useEffect(() => { if (openCard === '3d') setSeen3d(true); }, [openCard]);
  const toggle = (name) => setPicked(openCard === name ? null : name);

  const tapQuantities = () => {
    if (readingPart.loadState === 'failed' || readingPart.loadState === 'offline') { reloadReading(); return; }
    if (cardQ.canOpen && isOnline) downloadTakeoff();
  };
  const tapModel = () => {
    if (modelPart.loadState === 'failed' || modelPart.loadState === 'offline') { reloadModel(); return; }
    if (cardM.canOpen) toggle('3d');
  };
  const tapProblems = () => {
    if (clashPart.loadState === 'failed' || clashPart.loadState === 'offline') { reloadClash(); return; }
    if (cardP.canOpen) toggle('problems');
  };

  // ── Update from drawings ─────────────────────────────────────────────────
  const mayRun = canRunPlanReading(user);
  const [confirmRun, setConfirmRun] = useState(false);
  const [starting, setStarting] = useState(false);
  const startReading = async () => {
    setConfirmRun(false);
    setStarting(true);
    let outcome;
    try {
      outcome = runOutcome(await planToolsAPI.runPlanReading(projectId), null);
    } catch (e) {
      outcome = runOutcome(null, e);
    }
    setStarting(false);
    if (outcome.started) toast?.success?.('Update', outcome.text);
    else toast?.error?.('Update', outcome.text);
    reloadReading();
  };
  const canStart = mayRun && readingPart.loadState === 'ok' && reading.known && !reading.running
    && !reading.busyReindex && !starting;
  const lastUpdated = shortDate(reading.updatedAt);

  const pageWidth = isDesktop ? { maxWidth: 760, alignSelf: 'center', width: '100%' } : null;

  const header = (
    <View style={styles.header}>
      <Pressable onPress={() => router.back()} hitSlop={12} accessibilityRole="button" accessibilityLabel="Back"
                 style={styles.backTap}>
        <ArrowLeft size={24} color={text.color} />
      </Pressable>
      <HeaderBrand />
    </View>
  );

  if (!allowed && authLoading) {
    return (
      <AnimatedBackground>
        <SafeAreaView style={styles.flex} edges={['top']}>
          {header}
          <ActivityIndicator style={styles.spinner} color={colors.primary} />
        </SafeAreaView>
      </AnimatedBackground>
    );
  }

  if (!allowed) {
    return (
      <AnimatedBackground>
        <SafeAreaView style={styles.flex} edges={['top']}>
          {header}
          <ScrollView contentContainerStyle={styles.body}>
            <Text style={[styles.title, text]}>Takeoff &amp; Model</Text>
            <GlassCard style={styles.card}>
              <Text style={[styles.body2, text]}>
                This is for company admins and project managers.
              </Text>
            </GlassCard>
          </ScrollView>
        </SafeAreaView>
      </AnimatedBackground>
    );
  }

  return (
    <AnimatedBackground>
      <SafeAreaView style={styles.flex} edges={['top']}>
        {header}
        <ScrollView ref={scrollRef} contentContainerStyle={styles.body}>
          <View style={pageWidth}>
            <Text style={[styles.title, text]}>Takeoff &amp; Model</Text>
            {!isOnline ? (
              <View style={[styles.row, styles.offlineBar, { borderColor: colors.glass.border }]}>
                <CloudOff size={18} color={colors.text.secondary} />
                <Text style={[styles.body2, { color: colors.text.secondary }]}>You are offline.</Text>
              </View>
            ) : null}

            {/* ── which drawings (only when there are two) ─────────────── */}
            {choices.length > 1 ? (
              <View style={styles.switchBlock}>
                <Text style={[styles.label, text]}>Which drawings?</Text>
                <View style={styles.rowWrap}>
                  {choices.map((c) => (
                    <BigButton key={c.track} title={c.label} selected={activeSet === c.track} flex colors={colors}
                               onPress={() => setSetKey(c.track)} />
                  ))}
                </View>
              </View>
            ) : null}

            {/* ── 1. QUANTITIES ───────────────────────────────────────── */}
            <BigCard
              icon={<FileSpreadsheet size={28} color={colors.primary} />}
              title="Quantities"
              meaning="Download the Excel list of what to order."
              card={cardQ}
              busy={takeoff.busy}
              onPress={tapQuantities}
              colors={colors}
            />
            {takeoff.error ? <Text style={[styles.small, styles.errLine, { color: colors.status.error }]}>{takeoff.error}</Text> : null}
            {cardQ.needsHeight ? (
              <Pressable onPress={() => scrollRef.current && scrollRef.current.scrollTo({ y: settingsY.current, animated: true })}
                         accessibilityRole="button" style={[styles.hintTap, { borderColor: colors.state.attention }]}>
                <Text style={[styles.label, text]}>Set the floor height to get square feet</Text>
              </Pressable>
            ) : null}

            {/* ── 2. 3D BUILDING ──────────────────────────────────────── */}
            <BigCard
              icon={<Box size={28} color={colors.primary} />}
              title="3D building"
              meaning="See the building floor by floor."
              card={cardM}
              open={cardM.canOpen && modelPart.loadState === 'ok' ? openCard === '3d' : undefined}
              onPress={tapModel}
              colors={colors}
            />
            <CardDetails text={cardM.detail} colors={colors} />
            {seen3d && cardM.canOpen ? (
              <View style={openCard === '3d' ? styles.panel : styles.hidden}>
                {track ? (
                  <ModelPanel key={track.track} track={track} colors={colors} isDesktop={isDesktop}
                              online={isOnline} onRetry={reloadModel} />
                ) : (
                  <Text style={[styles.body2, text]}>{`No 3D building for the ${trackLabel(activeSet).toLowerCase()} yet.`}</Text>
                )}
              </View>
            ) : null}

            {/* ── 3. PROBLEMS TO CHECK ────────────────────────────────── */}
            <BigCard
              icon={<AlertTriangle size={28} color={colors.state.attention} />}
              title="Problems to check"
              meaning="Places where pipes run through a steel brace or wall."
              card={cardP}
              open={cardP.canOpen && clashPart.loadState === 'ok' ? openCard === 'problems' : undefined}
              onPress={tapProblems}
              colors={colors}
            />
            <CardDetails text={cardP.detail} colors={colors} />
            {openCard === 'problems' && cardP.canOpen && clash ? (
              <View style={styles.panel}>
                <ProblemsPanel clash={clash} set={activeSet} colors={colors}
                               onDownload={downloadClashSheet} sheet={clashSheet} online={isOnline} />
              </View>
            ) : null}
            {clashPart.loadState === 'ok' && clash && clash.status !== 'ready' && clash.notChecked.length ? (
              <View style={styles.panel}>
                <Collapsible title={`What we could not check (${clash.notChecked.length})`} colors={colors}>
                  <ReasonRows rows={clash.notChecked} colors={colors} />
                </Collapsible>
              </View>
            ) : null}

            {/* ── SETTINGS ────────────────────────────────────────────── */}
            {heightPart.loadState !== 'unavailable' ? (
              <View style={styles.settings}
                    onLayout={(e) => { settingsY.current = e.nativeEvent.layout.y + spacing.lg; }}>
                <Text style={[styles.sectionTitle, text]}>Settings</Text>
                <GlassCard style={styles.card}>
                  <Text style={[styles.label, text]}>Floor height</Text>
                  {heightPart.loadState === 'loading' ? (
                    <ActivityIndicator color={colors.primary} />
                  ) : heightPart.loadState !== 'ok' ? (
                    <BigButton title={STATE_WORDS[heightPart.loadState] || STATE_WORDS.failed} colors={colors}
                               onPress={reloadHeight} />
                  ) : (
                    <View style={styles.gap}>
                      <Text style={[styles.small, { color: colors.text.secondary }]}>{FLOOR_HEIGHT_HELP}</Text>
                      <Text style={[styles.body2, text]}>{heightNow.line}</Text>
                      <TextInput
                        value={heightText}
                        onChangeText={(v) => { setHeightText(v); setHeightMsg(null); }}
                        placeholder={"10'-0\""}
                        placeholderTextColor={colors.text.muted}
                        accessibilityLabel="Floor height"
                        autoCapitalize="none"
                        style={[styles.input, { color: colors.text.primary, borderColor: colors.glass.border }]}
                      />
                      {heightMsg ? <Text style={[styles.small, { color: colors.status.error }]}>{heightMsg}</Text> : null}
                      <BigButton title={heightText.trim() ? 'Save' : 'Clear'} colors={colors} onPress={askHeight}
                                 busy={heightSaving}
                                 disabled={!isOnline || (!heightText.trim() && heightNow.inches == null)} />
                    </View>
                  )}
                </GlassCard>
              </View>
            ) : null}

            {/* ── UPDATE FROM DRAWINGS ────────────────────────────────── */}
            {readingPart.loadState === 'ok' ? (
              <View style={styles.updateBlock}>
                <Text style={[styles.small, { color: colors.text.secondary }]}>
                  {reading.running ? reading.progressLine
                    : (lastUpdated ? `Last updated ${lastUpdated}` : 'Not updated yet')}
                </Text>
                {mayRun ? (
                  <BigButton title={reading.running ? 'Updating now' : 'Update from drawings'} colors={colors}
                             onPress={() => setConfirmRun(true)} disabled={!canStart || !isOnline} busy={starting}
                             style={styles.updateButton} />
                ) : null}
              </View>
            ) : null}
          </View>
        </ScrollView>
      </SafeAreaView>
      <ConfirmDialog
        visible={heightAsk !== undefined}
        destructive={false}
        title={floorHeightConfirm(heightAsk === undefined ? null : heightAsk).title}
        message={floorHeightConfirm(heightAsk === undefined ? null : heightAsk).message}
        confirmLabel={floorHeightConfirm(heightAsk === undefined ? null : heightAsk).confirmLabel}
        cancelLabel="Not now"
        onConfirm={saveHeight}
        onCancel={() => setHeightAsk(undefined)}
      />
      <ConfirmDialog
        visible={confirmRun}
        destructive={false}
        title={RUN_CONFIRM.title}
        message={RUN_CONFIRM.message}
        details={RUN_CONFIRM.details}
        confirmLabel={RUN_CONFIRM.confirmLabel}
        cancelLabel={RUN_CONFIRM.cancelLabel}
        onConfirm={startReading}
        onCancel={() => setConfirmRun(false)}
      />
    </AnimatedBackground>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  grow: { flex: 1 },
  spinner: { marginTop: spacing.xl },
  header: { flexDirection: 'row', alignItems: 'center', gap: spacing.md,
            paddingHorizontal: spacing.lg, paddingVertical: spacing.sm },
  backTap: { minWidth: 48, minHeight: 48, justifyContent: 'center' },
  body: { padding: spacing.lg, paddingBottom: spacing.xl * 2 },
  title: { ...(typography?.h2 || { fontSize: 22, fontWeight: '700' }), marginBottom: spacing.sm },
  card: { padding: spacing.md, marginBottom: spacing.md, borderRadius: borderRadius.lg, gap: spacing.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  rowWrap: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.sm },
  body2: { fontSize: 16, lineHeight: 22 },
  small: { fontSize: 14, lineHeight: 20 },
  strong: { fontWeight: '700' },
  label: { fontSize: 16, fontWeight: '700' },
  gap: { gap: spacing.sm },
  gap2: { gap: 2, marginBottom: spacing.sm },
  offlineBar: { borderWidth: 1, borderRadius: 12, padding: spacing.sm, marginBottom: spacing.sm, minHeight: 48 },
  switchBlock: { marginBottom: spacing.md, gap: spacing.xs },
  bigButton: {
    minHeight: 52, minWidth: 120, paddingHorizontal: spacing.lg, borderRadius: 14, borderWidth: 2,
    alignItems: 'center', justifyContent: 'center',
  },
  bigButtonText: { fontSize: 16, fontWeight: '700', textAlign: 'center' },
  bigCard: { borderWidth: 2, borderRadius: 18, padding: spacing.md, gap: spacing.sm, marginBottom: spacing.sm, minHeight: 96 },
  cardTop: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  cardIcon: { width: 40, alignItems: 'center' },
  cardTitle: { fontSize: 20, fontWeight: '800' },
  cardMeaning: { fontSize: 15, lineHeight: 21, marginTop: 2 },
  badge: {
    flexDirection: 'row', alignItems: 'center', gap: spacing.sm, borderWidth: 1, borderRadius: 12,
    paddingHorizontal: spacing.md, paddingVertical: spacing.sm, minHeight: 48,
  },
  badgeText: { fontSize: 15, fontWeight: '700', lineHeight: 20 },
  note: { fontSize: 14, lineHeight: 20 },
  hintTap: { minHeight: 48, borderWidth: 2, borderRadius: 12, justifyContent: 'center', paddingHorizontal: spacing.md,
             marginBottom: spacing.sm },
  errLine: { marginBottom: spacing.sm },
  panel: { marginBottom: spacing.md, paddingLeft: spacing.xs },
  hidden: { display: 'none' },
  panelBody: { gap: spacing.sm },
  floorHead: { fontSize: 18, fontWeight: '800', marginTop: spacing.md, marginBottom: 2 },
  problem: { borderTopWidth: 1, paddingTop: spacing.sm, paddingBottom: spacing.xs, gap: 4 },
  problemLine: { fontSize: 16, fontWeight: '700', lineHeight: 22 },
  pill: { flexDirection: 'row', alignItems: 'center', gap: 6, borderWidth: 2, borderRadius: 999,
          paddingHorizontal: 12, minHeight: 36 },
  pillText: { fontSize: 14, fontWeight: '700' },
  cardDetails: { marginBottom: spacing.sm, paddingLeft: spacing.sm },
  detailsTap: { minHeight: 48, minWidth: 80, justifyContent: 'center', paddingHorizontal: spacing.sm },
  detailRows: { gap: 4, paddingBottom: spacing.sm },
  collapsible: { borderTopWidth: 1, marginTop: spacing.sm },
  collapsibleHead: { minHeight: 52, flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  collapsibleBody: { gap: spacing.xs, paddingBottom: spacing.sm },
  partCard: { borderWidth: 2, borderRadius: 12, padding: spacing.sm, gap: 2, minHeight: 56, justifyContent: 'center' },
  settings: { marginTop: spacing.lg },
  sectionTitle: { fontSize: 20, fontWeight: '800', marginBottom: spacing.sm },
  input: { minHeight: 52, borderWidth: 2, borderRadius: 12, paddingHorizontal: 12, fontSize: 18, maxWidth: 240 },
  updateBlock: { marginTop: spacing.md, gap: spacing.sm, alignItems: 'flex-start' },
  updateButton: { minWidth: 0, alignSelf: 'flex-start' },
});
