import React, { useEffect, useState } from 'react';
import { View, Text, StyleSheet, ActivityIndicator, Platform } from 'react-native';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { AlertTriangle, Check, Upload } from 'lucide-react-native';
import { GlassCard } from './GlassCard';
import { IconTile, PlanButton } from './PlanUI';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import FilesLeftOut from './FilesLeftOut';
import { LONGEST_WORD, wordColumn } from '../styles/wordWidth';
import { isLive, notArrived, progressView, sendingView } from '../utils/readingProgress';
import { forgetLost } from '../utils/setSending';
import useSendingHere from '../hooks/useSendingHere';
import { useIsDesktop } from '../hooks/useIsDesktop';

// THE progress of a set of drawings, the same on every screen that shows it (Files, Takeoff & Model): what is done
// now in plain words, how much of the work is behind, how long is left as a RANGE with the time on the clock, what
// moved it and why, the steps, and when each result can be opened. It draws what readingProgress.progressView says
// and nothing else. Every word is 16 points or more. `onOpen` (Files) leads to the results; `sending`: this screen is sending files.
// While THIS phone sends, the bar is the bytes sent. When files did not arrive and nobody sends them there is no bar at all: what is
// missing, and one button. On a phone the card is short: the step of now, the bar and the time; the rest is behind "See the steps".
// `onUpload`: the file picker (Files); null = this person may not upload; not given = the button leads to Files.
export default function ReadingProgress({ run, job: jobName, onOpen, sending, onUpload, mayRead, mayLeaveOut, onChanged }) {
  const { colors } = useTheme();
  const router = useRouter();
  const { id } = useLocalSearchParams();
  const here = useSendingHere(id);
  const going = sendingView(here, Platform.OS === 'web');
  const lost = sending ? null : notArrived(run, here);
  const seen = isLive(run) && !run.sending;                  // the server has looked: from here on it says what is missing
  useEffect(() => { if (seen) forgetLost(id); }, [seen, id]);
  const phone = !useIsDesktop();
  const leftOut = <FilesLeftOut projectId={id} run={run} may={!!mayLeaveOut} onChanged={onChanged} />;
  const [open, setOpen] = useState(false);
  // on Takeoff & Model (no `onOpen`) the job's name stands right above the card
  const job = phone && !onOpen ? '' : jobName;
  const view = progressView(run, job, sending);
  const all = !phone || open;
  const more = phone && view.live && (view.steps.length || view.parts.length || view.notes.length);
  const ink = { color: colors.text.primary };
  const soft = { color: colors.text.secondary };
  const stopped = view.state === 'stopped' || view.gaps;
  const openable = view.state === 'done' || view.parts.some((p) => p.ready);
  const bar = (pct, what) => (
    <View style={styles.barRow}>
      <View
        accessibilityRole="progressbar"
        accessibilityLabel={what}
        accessibilityValue={pct == null ? { text: 'Working' } : { min: 0, max: 100, now: pct }}
        style={[styles.track, { backgroundColor: colors.border.medium }]}
      >
        {pct == null ? null : <View style={[styles.fill, { width: `${Math.max(pct, 2)}%`, backgroundColor: colors.primary }]} />}
      </View>
      {pct == null ? null : <Text style={[styles.pct, ink]}>{`${pct}%`}</Text>}
    </View>
  );
  if (going) {
    return (
      <GlassCard style={styles.gap} contentStyle={styles.card} hoverEffect={false}>
        <View style={styles.top}>
          <IconTile size={56}>{(c) => <Upload size={28} color={c} />}</IconTile>
          <View style={styles.grow} accessibilityLiveRegion="polite">
            <Text style={[styles.title, ink]}>{going.title}</Text>
          </View>
        </View>
        {bar(going.pct, 'How much of the files is sent')}
        {going.line ? <Text style={[styles.body, ink]}>{going.line}</Text> : null}
        <Text style={[styles.leave, ink]}>{going.keep}</Text>
      </GlassCard>
    );
  }
  if (lost) {
    return (
      <GlassCard style={styles.gap} contentStyle={styles.card} hoverEffect={false}>
        <View style={styles.top}>
          <IconTile size={56} tone="warn">{(c) => <AlertTriangle size={28} color={c} />}</IconTile>
          <View style={styles.grow} accessibilityLiveRegion="polite">
            <Text style={[styles.title, ink]}>{lost.title}</Text>
          </View>
        </View>
        <Text style={[styles.body, ink]}>{lost.line}</Text>
        <View>
          {lost.names.map((n, i) => <Text key={`${i}${n}`} style={[styles.body, soft]}>{n}</Text>)}
          {lost.more ? <Text style={[styles.body, soft]}>{lost.more}</Text> : null}
        </View>
        {onUpload === null ? <Text style={[styles.leave, ink]}>Ask a company admin to upload again.</Text>
          : <PlanButton big variant="primary" title={lost.again} onPress={onUpload || (() => router.push(`/projects/${id}/files`))} />}
        {lost.someHere && mayRead && onOpen ? <PlanButton variant="plain" title="Read only what is here" onPress={onOpen} /> : null}
        {leftOut}
      </GlassCard>
    );
  }
  return (
    <GlassCard style={styles.gap} contentStyle={styles.card} hoverEffect={false}>
      <View style={styles.top}>
        <IconTile size={56} tone={stopped || view.state === 'waiting' ? 'warn' : undefined}>
          {(c) => (view.state === 'done' && !view.gaps ? <Check size={28} color={c} />
            : stopped || view.state === 'waiting' ? <AlertTriangle size={28} color={c} /> : <ActivityIndicator color={c} />)}
        </IconTile>
        <View style={styles.grow} accessibilityLiveRegion="polite">
          <Text style={[styles.title, ink]}>{view.title}</Text>
          {view.state === 'done' ? null : <Text style={[styles.step, ink]}>{view.words}</Text>}
          {view.detail ? <Text style={[styles.body, soft]}>{view.detail}</Text> : null}
        </View>
      </View>

      {view.live ? bar(view.pct, 'How much of the work is done') : null}

      {view.needsLine ? (
        <View style={styles.needs} accessibilityLiveRegion="polite">
          <AlertTriangle size={28} color={colors.status.warning} />
          <Text style={[styles.needsText, ink]}>{view.needsLine}</Text>
        </View>
      ) : null}

      {view.timeLine || view.asleepLine ? (
        <View style={styles.timeBlock} accessibilityLiveRegion="polite">
          {view.timeLine ? <Text style={[styles.time, ink]}>{view.timeLine}</Text> : null}
          {view.clockLine ? <Text style={[styles.body, ink]}>{view.clockLine}</Text> : null}
          {all && view.roughLine ? <Text style={[styles.body, soft]}>{view.roughLine}</Text> : null}
          {view.asleepLine ? <Text style={[styles.body, ink]}>{view.asleepLine}</Text> : null}
        </View>
      ) : null}

      {more ? <PlanButton variant="plain" title={open ? 'Hide the steps' : 'See the steps'} onPress={() => setOpen(!open)} /> : null}

      {all && view.live && view.notes.length ? (
        <View style={styles.timeBlock}>
          {view.notes.map((n) => (
            <Text key={`${n.at}${n.words}`} style={[styles.body, soft]}>{n.at ? `${n.at}: ${n.words}` : n.words}</Text>
          ))}
        </View>
      ) : null}

      {all && view.live && view.steps.length ? (
        <View style={styles.steps}>
          {view.steps.map((s) => (
            <View key={s.key} style={styles.stepRow} accessibilityLabel={`${s.title}. ${s.state === 'done' ? 'Done' : s.state === 'now' ? 'Working on it now' : 'Still to come'}`}>
              <View style={styles.mark}>
                {s.state === 'done' ? <Check size={22} color={colors.primary} />
                  : s.state === 'now' ? <ActivityIndicator size="small" color={colors.primary} />
                    : <View style={[styles.dot, { borderColor: colors.border.medium }]} />}
              </View>
              <Text style={[styles.stepText, s.state === 'next' ? soft : ink, { fontWeight: s.state === 'now' ? '800' : '500' }]}>{s.title}</Text>
            </View>
          ))}
        </View>
      ) : null}

      {all && view.live && view.parts.length ? (
        <View style={styles.steps}>
          <Text style={[styles.step, ink]}>What you get</Text>
          {view.parts.map((p) => (
            <View key={p.key} style={styles.partRow}>
              <Text style={[styles.partText, ink]}>{p.words}</Text>
              <Text style={[styles.body, p.ready ? ink : soft]}>{p.line}</Text>
            </View>
          ))}
        </View>
      ) : null}

      {view.leaveLine && (all || !view.mayLeave) ? <Text style={[styles.leave, ink]}>{view.leaveLine}</Text> : null}
      {onOpen && (openable || !view.live) ? (
        <PlanButton title="Open Takeoff & Model" variant={view.state === 'done' ? 'primary' : 'plain'} onPress={onOpen} />
      ) : null}
      {leftOut}
    </GlassCard>
  );
}

const styles = StyleSheet.create({
  gap: { marginBottom: spacing.md },
  card: { padding: spacing.lg, gap: spacing.md },
  top: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.md },
  // a phone does not know the width of a word: 140 fits beside the icon at 320 points and goes under it where it does not
  grow: { ...wordColumn(140), ...(Platform.OS === 'web' ? null : { minWidth: 140 }) },
  title: { fontSize: 24, lineHeight: 30, fontWeight: '800', letterSpacing: -0.3 },
  step: { fontSize: 20, lineHeight: 28, fontWeight: '700', marginTop: 4 },
  body: { fontSize: 18, lineHeight: 27, marginTop: 2 },
  barRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  track: { flex: 1, height: 18, borderRadius: 9, overflow: 'hidden' },
  fill: { height: 18, borderRadius: 9 },
  pct: { fontSize: 22, fontWeight: '800', minWidth: 60, textAlign: 'right' },
  timeBlock: { gap: 2 },
  needs: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.md },
  needsText: { flex: 1, ...LONGEST_WORD, fontSize: 18, lineHeight: 27, fontWeight: '700' },
  time: { fontSize: 22, lineHeight: 30, fontWeight: '800' },
  steps: { gap: spacing.sm },
  stepRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, minHeight: 32 },
  partRow: { gap: 0 },
  mark: { width: 28, alignItems: 'center', justifyContent: 'center' },
  dot: { width: 14, height: 14, borderRadius: 7, borderWidth: 2 },
  stepText: { flex: 1, ...LONGEST_WORD, fontSize: 18, lineHeight: 26 },
  partText: { fontSize: 18, lineHeight: 26, fontWeight: '700' },
  leave: { fontSize: 18, lineHeight: 27, fontWeight: '700' },
});
