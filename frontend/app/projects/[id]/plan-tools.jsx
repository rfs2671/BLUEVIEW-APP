import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  View, Text, StyleSheet, ScrollView, Pressable, ActivityIndicator, Platform, TextInput,
} from 'react-native';
import { useRouter, useLocalSearchParams } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import * as FileSystem from 'expo-file-system/legacy';
import * as Sharing from 'expo-sharing';
import { ArrowLeft, Download, CloudOff, Info } from 'lucide-react-native';
import AnimatedBackground from '../../../src/components/AnimatedBackground';
import { GlassCard } from '../../../src/components/GlassCard';
import GlassButton from '../../../src/components/GlassButton';
import SectionLabel from '../../../src/components/SectionLabel';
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
  clashStatusLabel, clashCountsLine, countClash, filterClash, levelsOf, clashTracks, levelLabel,
  sortLevels, elementInfo, elementCounts, describePlanReading, runOutcome, RUN_CONFIRM,
  TAKEOFF_COVERS, downloadErrorText, trackLabel, CLASH_STATUS, madeOnLine, describeFloorHeight,
  parseFeetInches, floorHeightConfirm, floorSaveError, FLOOR_HEIGHT_HELP,
} from '../../../src/utils/planTools';

// Project -> Takeoff & Model. Three parts (the takeoff workbook, the 3D model,
// the clash list) and the plan reading that feeds them. The words and the
// rules are in src/utils/planTools.js; the model and clash routes come from
// other lanes, and a 404 from either means "not available yet".

const CLASH_PAGE = 40;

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

function Chip({ label, selected, onPress, colors }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected: !!selected }}
      style={[styles.chip, { borderColor: selected ? colors.primary : colors.glass.border,
                             backgroundColor: selected ? colors.chip : 'transparent' }]}
    >
      <Text style={[styles.chipText, { color: colors.text.primary }]}>{label}</Text>
    </Pressable>
  );
}

function ChipRow({ chips, value, onChange, colors }) {
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.chips}
                contentContainerStyle={styles.chipsInner}>
      {chips.map((c) => (
        <Chip key={String(c.value)} label={c.label} selected={c.value === value}
              onPress={() => onChange(c.value)} colors={colors} />
      ))}
    </ScrollView>
  );
}

// A part that has no content to show, and why, with a retry where one helps.
function PartNotice({ loadState, reason, onRetry, colors }) {
  if (loadState === 'loading') {
    return (
      <View style={styles.row}>
        <ActivityIndicator color={colors.primary} />
        <Text style={[styles.body2, { color: colors.text.secondary }]}>Loading...</Text>
      </View>
    );
  }
  const text = reason || STATE_WORDS[loadState] || STATE_WORDS.failed;
  const retry = loadState === 'failed' || loadState === 'offline' || loadState === 'unavailable';
  return (
    <View>
      <View style={styles.row}>
        {loadState === 'offline' ? <CloudOff size={18} color={colors.text.secondary} />
          : <Info size={18} color={colors.text.secondary} />}
        <Text style={[styles.body2, styles.grow, { color: colors.text.primary }]}>{text}</Text>
      </View>
      {retry ? (
        <View style={styles.actions}>
          <GlassButton title="Try again" onPress={onRetry} />
        </View>
      ) : null}
    </View>
  );
}

function ReasonList({ title, rows, colors, limit = 6 }) {
  const [all, setAll] = useState(false);
  if (!rows || rows.length === 0) return null;
  const shown = all ? rows : rows.slice(0, limit);
  return (
    <View style={styles.block}>
      <Text style={[styles.label, { color: colors.text.primary }]}>{title}</Text>
      {shown.map((r, i) => (
        <Text key={`${r.what}-${i}`} style={[styles.small, { color: colors.text.secondary }]}>
          {r.what ? `${r.what}: ` : ''}{r.why}
        </Text>
      ))}
      {rows.length > limit && !all ? (
        <Pressable onPress={() => setAll(true)} accessibilityRole="button" style={styles.link}>
          <Text style={[styles.small, { color: colors.primary }]}>{`Show all ${rows.length}`}</Text>
        </Pressable>
      ) : null}
    </View>
  );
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
    UTI: 'org.openxmlformats.spreadsheetml.sheet', dialogTitle: 'Save the workbook',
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
  const muted = { color: colors.text.secondary };

  // ── the parts ────────────────────────────────────────────────────────────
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
      toast?.success?.('Floor to floor height', inches == null ? 'Cleared.' : 'Saved.');
      await reloadHeight();
    } catch (e) {
      setHeightMsg(floorSaveError(e));
    }
    setHeightSaving(false);
  };
  const [takeoff, downloadTakeoff] = useWorkbook(projectId, 'takeoff.xlsx');
  const [clashSheet, downloadClashSheet] = useWorkbook(projectId, 'plan-clash.xlsx');

  // A reading in progress is looked at again every half minute.
  const running = !!(readingPart.data && readingPart.data.running);
  useEffect(() => {
    if (!running) return undefined;
    const t = setInterval(() => { reloadReading(); }, 30000);
    return () => clearInterval(t);
  }, [running, reloadReading]);

  // ── the model ────────────────────────────────────────────────────────────
  const model = modelPart.data;
  const [trackKey, setTrackKey] = useState(null);
  const track = model && model.status === 'ready'
    ? (model.tracks.find((t) => t.track === trackKey) || model.tracks[0]) : null;
  const [modelLevels, setModelLevels] = useState([]);
  const [modelLevel, setModelLevel] = useState(null);
  const [picked, setPicked] = useState(null);
  const [viewerFailed, setViewerFailed] = useState(false);
  const viewerRef = useRef(null);
  useEffect(() => {
    setModelLevels([]); setModelLevel(null); setPicked(null); setViewerFailed(false);
  }, [track && track.track]);
  const levelChips = [{ value: null, label: 'All levels' },
    ...sortLevels(modelLevels).map((l) => ({ value: l, label: levelLabel(l) }))];

  // ── the clash list ───────────────────────────────────────────────────────
  const clash = clashPart.data;
  const [clashTrackKey, setClashTrackKey] = useState(null);
  const [clashLevel, setClashLevel] = useState(null);
  const [shown, setShown] = useState(CLASH_PAGE);
  const clashSets = clash && clash.status === 'ready' ? clashTracks(clash.items) : [];
  const activeSet = clashSets.includes(clashTrackKey) ? clashTrackKey : (clashSets[0] || null);
  const setItems = clash && clash.status === 'ready' ? filterClash(clash.items, { track: activeSet }) : [];
  const clashLevels = levelsOf(setItems);
  const activeLevel = clashLevels.includes(clashLevel) ? clashLevel : null;
  const clashRows = filterClash(setItems, { level: activeLevel });
  useEffect(() => { setShown(CLASH_PAGE); }, [activeSet, activeLevel]);

  // ── the plan reading ─────────────────────────────────────────────────────
  const reading = describePlanReading(readingPart.data);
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
    if (outcome.started) toast?.success?.('Plan reading', outcome.text);
    else toast?.error?.('Plan reading', outcome.text);
    reloadReading();
  };
  const canStart = mayRun && readingPart.loadState === 'ok' && reading.known && !reading.running
    && !reading.busyReindex && !starting;

  const pageWidth = isDesktop ? { maxWidth: 980, alignSelf: 'center', width: '100%' } : null;

  const header = (
    <View style={styles.header}>
      <Pressable onPress={() => router.back()} hitSlop={12} accessibilityRole="button" accessibilityLabel="Back">
        <ArrowLeft size={22} color={text.color} />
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
                This is for company admins and for project managers set to &quot;Same as admin&quot;.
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
        <ScrollView contentContainerStyle={styles.body}>
          <View style={pageWidth}>
            <Text style={[styles.title, text]}>Takeoff &amp; Model</Text>
            <Text style={[styles.sub, muted]}>
              Read from this project&apos;s drawings. The filed set and the owner&apos;s set are
              kept apart and are never added together. A figure is only shown as confirmed
              when the drawing proves it; anything else is listed as not verified, with the reason.
            </Text>
            {!isOnline ? (
              <View style={[styles.row, styles.offlineBar, { borderColor: colors.glass.border }]}>
                <CloudOff size={16} color={colors.text.secondary} />
                <Text style={[styles.small, muted]}>You are offline. Nothing here loads until you reconnect.</Text>
              </View>
            ) : null}

            {/* ── TAKEOFF ─────────────────────────────────────────────── */}
            <SectionLabel label="TAKEOFF" />
            <GlassCard style={styles.card}>
              <Text style={[styles.body2, text]}>A workbook of quantities, per trade. It covers:</Text>
              {TAKEOFF_COVERS.map((line) => (
                <View key={line} style={styles.bulletRow}>
                  <Text style={[styles.body2, muted]}>{'•'}</Text>
                  <Text style={[styles.body2, styles.grow, muted]}>{line}</Text>
                </View>
              ))}
              <View style={styles.actions}>
                <GlassButton title="Download takeoff (.xlsx)" onPress={downloadTakeoff}
                  loading={takeoff.busy} disabled={!isOnline}
                  icon={<Download size={16} color={colors.text.primary} />} />
              </View>
              {takeoff.error ? <Text style={[styles.small, { color: colors.status.error }]}>{takeoff.error}</Text> : null}
            </GlassCard>

            {/* ── FLOOR TO FLOOR HEIGHT (hidden until the server has the setting) ── */}
            {heightPart.loadState !== 'unavailable' ? (
              <View>
                <SectionLabel label="FLOOR TO FLOOR HEIGHT" />
                <GlassCard style={styles.card}>
                  {heightPart.loadState !== 'ok' ? (
                    <PartNotice loadState={heightPart.loadState} onRetry={reloadHeight} colors={colors} />
                  ) : (
                    <View style={styles.block}>
                      <Text style={[styles.label, text]}>Floor to floor height</Text>
                      <Text style={[styles.small, muted]}>{FLOOR_HEIGHT_HELP}</Text>
                      <Text style={[styles.body2, text]}>{heightNow.line}</Text>
                      <TextInput
                        value={heightText}
                        onChangeText={(v) => { setHeightText(v); setHeightMsg(null); }}
                        placeholder={"10'-0\""}
                        placeholderTextColor={colors.text.muted}
                        accessibilityLabel="Floor to floor height"
                        autoCapitalize="none"
                        style={[styles.input, { color: colors.text.primary, borderColor: colors.glass.border }]}
                      />
                      {heightMsg ? <Text style={[styles.small, { color: colors.status.error }]}>{heightMsg}</Text> : null}
                      <View style={styles.actions}>
                        <GlassButton title={heightText.trim() ? 'Save height' : 'Clear height'} onPress={askHeight}
                          loading={heightSaving} disabled={!isOnline || (!heightText.trim() && heightNow.inches == null)} />
                      </View>
                    </View>
                  )}
                </GlassCard>
              </View>
            ) : null}

            {/* ── 3D MODEL ────────────────────────────────────────────── */}
            <SectionLabel label="3D MODEL" />
            <GlassCard style={styles.card}>
              {modelPart.loadState !== 'ok' || !model ? (
                <PartNotice loadState={modelPart.loadState} onRetry={reloadModel} colors={colors} />
              ) : model.status !== 'ready' ? (
                <PartNotice loadState="unavailable"
                  reason={`The 3D model is not ready. ${model.reason || 'No reason was given.'}`}
                  onRetry={reloadModel} colors={colors} />
              ) : (
                <View>
                  {model.tracks.length > 1 ? (
                    <ChipRow colors={colors} value={track.track} onChange={setTrackKey}
                      chips={model.tracks.map((t) => ({ value: t.track, label: t.label }))} />
                  ) : (
                    <Text style={[styles.label, text]}>{track.label}</Text>
                  )}
                  <Text style={[styles.small, muted]}>
                    {`Showing the ${trackLabel(track.track, track.label).toLowerCase()} only. `}
                    {elementCounts(track.elements).slice(0, 6).map((c) => `${c.n} ${c.kind.toLowerCase()}`).join(', ')}
                  </Text>
                  {madeOnLine('Model', track.madeOn || model.madeOn) ? (
                    <Text style={[styles.small, muted]}>{madeOnLine('Model', track.madeOn || model.madeOn)}</Text>
                  ) : null}
                  {track.heightsBasis ? (
                    <Text style={[styles.small, muted]}>{`Heights: ${track.heightsBasis}`}</Text>
                  ) : null}
                  {Platform.OS === 'web' && !viewerFailed && modelLevels.length > 1 ? (
                    <ChipRow colors={colors} value={modelLevel} onChange={setModelLevel} chips={levelChips} />
                  ) : null}
                  <View style={styles.viewer}>
                    <ModelViewer
                      ref={viewerRef}
                      key={track.track}
                      url={track.url}
                      fileName={`levelog_${track.track}_model.glb`}
                      level={modelLevel}
                      height={isDesktop ? 520 : 360}
                      onLoaded={({ levels }) => setModelLevels(levels)}
                      onPick={setPicked}
                      onFail={() => setViewerFailed(true)}
                    />
                  </View>
                  {Platform.OS === 'web' && !viewerFailed ? (
                    picked ? (
                      <ElementCard info={elementInfo(picked)} colors={colors} />
                    ) : (
                      <Text style={[styles.small, muted]}>
                        Drag to turn the model, scroll or pinch to zoom, tap an element to see what it is.
                      </Text>
                    )
                  ) : null}
                  {viewerFailed && Platform.OS === 'web' ? (
                    <View style={styles.actions}>
                      <GlassButton title="Try again" onPress={() => { setViewerFailed(false); reloadModel(); }} />
                    </View>
                  ) : null}
                  <ReasonList title="Not modelled - refused" rows={track.refused} colors={colors} />
                </View>
              )}
            </GlassCard>

            {/* ── CLASH ───────────────────────────────────────────────── */}
            <SectionLabel label="CLASH" />
            <GlassCard style={styles.card}>
              {clashPart.loadState !== 'ok' || !clash ? (
                <PartNotice loadState={clashPart.loadState} onRetry={reloadClash} colors={colors} />
              ) : clash.status !== 'ready' ? (
                <View>
                  <PartNotice loadState="unavailable"
                    reason={`The clash list is not ready. ${clash.reason || 'No reason was given.'}`}
                    onRetry={reloadClash} colors={colors} />
                  <ReasonList title="Not checked" rows={clash.notChecked} colors={colors} />
                </View>
              ) : (
                <View>
                  <Text style={[styles.body2, text]}>
                    Places where two things on the drawings meet or overlap. A flagged item is for an engineer
                    to review. An item within drawing tolerance still has to be verified on site.
                  </Text>
                  {madeOnLine('List', clash.computedAt) ? (
                    <Text style={[styles.label, text]}>{madeOnLine('List', clash.computedAt)}</Text>
                  ) : null}
                  {clash.summary && clash.summary.sensitivity ? (
                    <Text style={[styles.small, muted]}>{clash.summary.sensitivity}</Text>
                  ) : null}
                  {clashSets.length > 1 ? (
                    <ChipRow colors={colors} value={activeSet} onChange={setClashTrackKey}
                      chips={clashSets.map((t) => ({ value: t, label: trackLabel(t) }))} />
                  ) : activeSet ? (
                    <Text style={[styles.label, text]}>{trackLabel(activeSet)}</Text>
                  ) : null}
                  {clashLevels.length > 1 ? (
                    <ChipRow colors={colors} value={activeLevel} onChange={setClashLevel}
                      chips={[{ value: null, label: 'All levels' },
                        ...clashLevels.map((l) => ({ value: l, label: levelLabel(l) }))]} />
                  ) : null}
                  <Text style={[styles.label, text]}>{clashCountsLine(countClash(clashRows))}</Text>
                  {clashRows.length === 0 ? (
                    <Text style={[styles.body2, muted]}>Nothing listed for this selection.</Text>
                  ) : null}
                  {clashRows.slice(0, shown).map((i) => (
                    <ClashRow key={i.id} item={i} colors={colors} />
                  ))}
                  {clashRows.length > shown ? (
                    <View style={styles.actions}>
                      <GlassButton title={`Show more (${clashRows.length - shown} left)`}
                        onPress={() => setShown((n) => n + CLASH_PAGE)} />
                    </View>
                  ) : null}
                  <View style={styles.actions}>
                    <GlassButton title="Download clash list (.xlsx)" onPress={downloadClashSheet}
                      loading={clashSheet.busy} disabled={!isOnline}
                      icon={<Download size={16} color={colors.text.primary} />} />
                  </View>
                  {clashSheet.error ? <Text style={[styles.small, { color: colors.status.error }]}>{clashSheet.error}</Text> : null}
                  <Inconsistencies rows={filterClash(clash.inconsistencies, { track: activeSet })} colors={colors} />
                  <ReasonList title="Not checked" rows={clash.notChecked} colors={colors} />
                </View>
              )}
            </GlassCard>

            {/* ── PLAN READING ────────────────────────────────────────── */}
            <SectionLabel label="PLAN READING" />
            <GlassCard style={styles.card}>
              <Text style={[styles.body2, muted]}>
                The takeoff, the model and the clash list are built from the plan reading. Run it again
                after new drawings are filed.
              </Text>
              {readingPart.loadState !== 'ok' ? (
                <PartNotice loadState={readingPart.loadState} onRetry={reloadReading} colors={colors} />
              ) : (
                reading.lines.map((l) => (
                  <Text key={l} style={[styles.body2, text]}>{l}</Text>
                ))
              )}
              {mayRun && readingPart.loadState === 'ok' ? (
                <View style={styles.actions}>
                  <GlassButton title={reading.running ? 'Reading now' : 'Read the plans'}
                    onPress={() => setConfirmRun(true)} disabled={!canStart || !isOnline} loading={starting} />
                </View>
              ) : null}
            </GlassCard>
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

function ElementCard({ info, colors }) {
  return (
    <View style={[styles.element, { borderColor: colors.primary }]} accessibilityLiveRegion="polite">
      <Text style={[styles.label, { color: colors.text.primary }]}>{info.kind}{info.tag ? ` ${info.tag}` : ''}</Text>
      <Text style={[styles.small, { color: colors.text.secondary }]}>{`Sheet: ${info.sheet}`}</Text>
      <Text style={[styles.small, { color: colors.text.secondary }]}>{`Level: ${info.level}`}</Text>
      <Text style={[styles.small, { color: colors.text.secondary }]}>{`Status: ${info.status}`}</Text>
    </View>
  );
}

function Inconsistencies({ rows, colors }) {
  if (!rows || rows.length === 0) return null;
  return (
    <View style={styles.block}>
      <Text style={[styles.label, { color: colors.text.primary }]}>Drawing inconsistencies (not clashes)</Text>
      <Text style={[styles.small, { color: colors.text.secondary }]}>
        Places where the drawings disagree with each other. For an engineer to review.
      </Text>
      {rows.map((r) => (
        <View key={r.id} style={[styles.clash, { borderColor: colors.glass.border }]}>
          <Text style={[styles.small, { color: colors.text.primary }]}>
            {[levelLabel(r.level), r.where].filter(Boolean).join(' - ')}
          </Text>
          {r.note ? <Text style={[styles.small, { color: colors.text.secondary }]}>{r.note}</Text> : null}
        </View>
      ))}
    </View>
  );
}

function ClashRow({ item, colors }) {
  const flag = item.status !== CLASH_STATUS.withinTolerance;
  return (
    <View style={[styles.clash, { borderColor: colors.glass.border }]}>
      <Text style={[styles.label, { color: colors.text.primary }]}>
        {item.a}{item.b ? ` and ${item.b}` : ''}
      </Text>
      <Text style={[styles.small, { color: colors.text.secondary }]}>
        {[levelLabel(item.level), item.where].filter(Boolean).join(' - ')}
      </Text>
      <Text style={[styles.small, styles.strong, { color: flag ? colors.state.attention : colors.text.secondary }]}>
        {clashStatusLabel(item.status)}
      </Text>
      {item.note ? <Text style={[styles.small, { color: colors.text.secondary }]}>{item.note}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  spinner: { marginTop: spacing.xl },
  header: { flexDirection: 'row', alignItems: 'center', gap: spacing.md,
            paddingHorizontal: spacing.lg, paddingVertical: spacing.sm },
  body: { padding: spacing.lg, paddingBottom: spacing.xl * 2 },
  title: { ...(typography?.h2 || { fontSize: 22, fontWeight: '700' }) },
  sub: { marginTop: spacing.xs, marginBottom: spacing.sm, fontSize: 14, lineHeight: 20 },
  card: { padding: spacing.md, marginBottom: spacing.md, borderRadius: borderRadius.lg, gap: spacing.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  grow: { flex: 1 },
  body2: { fontSize: 15, lineHeight: 21 },
  small: { fontSize: 13, lineHeight: 18 },
  strong: { fontWeight: '700' },
  label: { fontSize: 14, fontWeight: '700' },
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm, marginTop: spacing.xs },
  bulletRow: { flexDirection: 'row', gap: spacing.sm },
  block: { marginTop: spacing.sm, gap: 2 },
  link: { minHeight: 44, justifyContent: 'center' },
  chips: { flexGrow: 0, marginVertical: spacing.xs },
  chipsInner: { gap: spacing.sm, paddingVertical: 2 },
  chip: { minHeight: 44, paddingHorizontal: 14, borderRadius: 10, borderWidth: 1, justifyContent: 'center' },
  chipText: { fontSize: 14, fontWeight: '600' },
  viewer: { marginVertical: spacing.sm },
  element: { borderWidth: 2, borderRadius: borderRadius.md || 10, padding: spacing.sm, gap: 2 },
  clash: { borderTopWidth: 1, paddingTop: spacing.sm, gap: 2 },
  input: { minHeight: 44, borderWidth: 1, borderRadius: 10, paddingHorizontal: 12, fontSize: 15, maxWidth: 220 },
  offlineBar: { borderWidth: 1, borderRadius: 10, padding: spacing.sm, marginBottom: spacing.xs },
});
