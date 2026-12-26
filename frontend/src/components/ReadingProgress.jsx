import React from 'react';
import { View, Text, StyleSheet, ActivityIndicator } from 'react-native';
import { AlertTriangle, Check } from 'lucide-react-native';
import { GlassCard } from './GlassCard';
import { IconTile, PlanButton } from './PlanUI';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { LONGEST_WORD, wordColumn } from '../styles/wordWidth';
import { progressView } from '../utils/readingProgress';

// THE progress of a set of drawings, the same on every screen that shows it (Files, Takeoff & Model): what is done
// now in plain words, how much of the work is behind, how long is left as a RANGE with the time on the clock, what
// moved it and why, the steps, and when each result can be opened. It draws what readingProgress.progressView says
// and nothing else. Every word is 16 points or more. `onOpen` (Files) leads to the results; `sending`: this screen is sending files.
export default function ReadingProgress({ run, job, onOpen, sending }) {
  const { colors } = useTheme();
  const view = progressView(run, job, sending);
  const ink = { color: colors.text.primary };
  const soft = { color: colors.text.secondary };
  const stopped = view.state === 'stopped' || view.gaps;
  const openable = view.state === 'done' || view.parts.some((p) => p.ready);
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

      {view.live ? (
        <View style={styles.barRow}>
          <View
            accessibilityRole="progressbar"
            accessibilityLabel="How much of the work is done"
            accessibilityValue={view.pct == null ? { text: 'Working' } : { min: 0, max: 100, now: view.pct }}
            style={[styles.track, { backgroundColor: colors.border.medium }]}
          >
            {view.pct == null ? null : <View style={[styles.fill, { width: `${Math.max(view.pct, 2)}%`, backgroundColor: colors.primary }]} />}
          </View>
          {view.pct == null ? null : <Text style={[styles.pct, ink]}>{`${view.pct}%`}</Text>}
        </View>
      ) : null}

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
          {view.roughLine ? <Text style={[styles.body, soft]}>{view.roughLine}</Text> : null}
          {view.asleepLine ? <Text style={[styles.body, ink]}>{view.asleepLine}</Text> : null}
        </View>
      ) : null}

      {view.live && view.notes.length ? (
        <View style={styles.timeBlock}>
          {view.notes.map((n) => (
            <Text key={`${n.at}${n.words}`} style={[styles.body, soft]}>{n.at ? `${n.at}: ${n.words}` : n.words}</Text>
          ))}
        </View>
      ) : null}

      {view.live && view.steps.length ? (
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

      {view.live && view.parts.length ? (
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

      {view.leaveLine ? <Text style={[styles.leave, ink]}>{view.leaveLine}</Text> : null}
      {onOpen && (openable || !view.live) ? (
        <PlanButton title="Open Takeoff & Model" variant={view.state === 'done' ? 'primary' : 'plain'} onPress={onOpen} />
      ) : null}
    </GlassCard>
  );
}

const styles = StyleSheet.create({
  gap: { marginBottom: spacing.md },
  card: { padding: spacing.lg, gap: spacing.md },
  top: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.md },
  grow: wordColumn(150),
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
