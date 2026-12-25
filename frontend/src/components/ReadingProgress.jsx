import React, { useRef } from 'react';
import { View, Text, StyleSheet, ActivityIndicator } from 'react-native';
import { Check } from 'lucide-react-native';
import { GlassCard } from './GlassCard';
import { IconTile } from './PlanUI';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { LONGEST_WORD, wordColumn } from '../styles/wordWidth';
import { runningView, keepForward } from '../utils/readingProgress';

// The drawings are being read: one big, calm block. What it is doing now in plain words, a bar that only moves
// forward, how long is left as a RANGE ("About 20 to 30 minutes left", worked out from earlier readings by the
// server), a plain line when a step is taking longer than usual, the steps as a short list, and that the person
// can leave. Every word is 16 points or more. It draws what readingProgress.runningView says and nothing else.
export default function ReadingProgress({ status, job }) {
  const { colors } = useTheme();
  const view = runningView(status);
  const kept = useRef(null);
  kept.current = keepForward(kept.current, view.key, view.fraction);
  const fraction = kept.current.fraction;
  const pct = fraction == null ? null : Math.round(fraction * 100);
  return (
    <GlassCard style={styles.gap} contentStyle={styles.card} hoverEffect={false}>
      <View style={styles.top}>
        <IconTile size={56}>{(c) => <ActivityIndicator color={c} />}</IconTile>
        <View style={styles.grow} accessibilityLiveRegion="polite">
          <Text style={[styles.title, { color: colors.text.primary }]}>{job ? `Reading the drawings for ${job}` : 'Reading your drawings'}</Text>
          <Text style={[styles.step, { color: colors.text.primary }]}>{view.step.title}</Text>
          {view.step.detail ? <Text style={[styles.body, { color: colors.text.secondary }]}>{view.step.detail}</Text> : null}
        </View>
      </View>

      <View style={styles.barRow}>
        <View
          accessibilityRole="progressbar"
          accessibilityLabel="How much of the reading is done"
          accessibilityValue={pct == null ? { text: 'Working' } : { min: 0, max: 100, now: pct }}
          style={[styles.track, { backgroundColor: colors.border.medium }]}
        >
          {pct == null ? null : <View style={[styles.fill, { width: `${Math.max(pct, 3)}%`, backgroundColor: colors.primary }]} />}
        </View>
        {pct == null ? null : <Text style={[styles.pct, { color: colors.text.primary }]}>{`${pct}%`}</Text>}
      </View>

      <View style={styles.timeBlock} accessibilityLiveRegion="polite">
        <Text style={[styles.time, { color: colors.text.primary }]}>{view.timeLine}</Text>
        {view.overrunLine ? <Text style={[styles.body, { color: colors.text.primary }]}>{view.overrunLine}</Text> : null}
        {view.caveat ? <Text style={[styles.body, { color: colors.text.secondary }]}>{view.caveat}</Text> : null}
      </View>

      <View style={styles.steps}>
        {view.steps.map((s) => (
          <View key={s.key} style={styles.stepRow} accessibilityLabel={`${s.title}. ${s.state === 'done' ? 'Done' : s.state === 'now' ? 'Working on it now' : 'Still to come'}`}>
            <View style={styles.mark}>
              {s.state === 'done' ? <Check size={22} color={colors.primary} />
                : s.state === 'now' ? <ActivityIndicator size="small" color={colors.primary} />
                  : <View style={[styles.dot, { borderColor: colors.border.medium }]} />}
            </View>
            <Text style={[styles.stepText, { color: s.state === 'next' ? colors.text.secondary : colors.text.primary,
              fontWeight: s.state === 'now' ? '800' : '500' }]}
            >
              {s.title}
            </Text>
          </View>
        ))}
      </View>

      <Text style={[styles.leave, { color: colors.text.primary }]}>{view.leaveLine}</Text>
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
  time: { fontSize: 22, lineHeight: 30, fontWeight: '800' },
  steps: { gap: spacing.sm },
  stepRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, minHeight: 32 },
  mark: { width: 28, alignItems: 'center', justifyContent: 'center' },
  dot: { width: 14, height: 14, borderRadius: 7, borderWidth: 2 },
  stepText: { flex: 1, ...LONGEST_WORD, fontSize: 18, lineHeight: 26 },
  leave: { fontSize: 18, lineHeight: 27, fontWeight: '700' },
});
