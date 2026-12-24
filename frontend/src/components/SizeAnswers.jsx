import React, { useState } from 'react';
import { View, StyleSheet } from 'react-native';
import Text from './PlanText';
import { PlanButton } from './PlanUI';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { answeredSizes, isWaiting, waitingTitle } from '../utils/planSizeQuestion';

// The parts of "Which size will you order?" that are not the question itself (backend lib/plan_size_questions.py).

/** The words to send the architect, whole: they can be selected, and copied with one tap where the browser lets us. */
export function ArchitectLine({ line, asked = false }) {
  const { colors } = useTheme();
  const [said, setSaid] = useState('');
  if (!line) return null;
  const clip = typeof navigator !== 'undefined' && navigator.clipboard && navigator.clipboard.writeText ? navigator.clipboard : null;
  const copy = () => clip.writeText(line).then(() => setSaid('Copied'), () => setSaid('Not copied: press on the words and copy them'));
  return (
    <View style={[styles.line, { backgroundColor: colors.glass.backgroundHover, borderColor: colors.glass.border }]}>
      <Text style={[styles.head, { color: colors.text.primary }]}>{asked ? 'What the architect was asked' : 'Send this to the architect'}</Text>
      <Text selectable style={[styles.words, { color: colors.text.primary }]}>{line}</Text>
      {clip ? <PlanButton title={said || 'Copy the words'} onPress={copy} /> : null}
    </View>);
}

/** Above a question that was put to the architect. */
export function WaitingWords({ q }) {
  const { colors } = useTheme();
  return isWaiting(q) ? <Text style={[styles.waiting, { color: colors.text.primary }]}>{waitingTitle(q)}</Text> : null;
}

/** After "Ask the architect": the line to send, and on. */
export function AskedArchitect({ q, onGo, busy }) {
  const { colors } = useTheme();
  return (
    <View style={styles.gap}>
      <Text style={[styles.title, { color: colors.text.primary }]} accessibilityRole="header">Saved. Now ask the architect.</Text>
      <ArchitectLine line={q.architect_line} />
      <Text style={[styles.words, { color: colors.text.secondary }]}>
        This question stays on your list. When the architect answers, open it and tap the size.
      </Text>
      <PlanButton big variant="primary" title="Go on" busy={busy} onPress={onGo} />
    </View>);
}

/** Every size a person chose, with who chose it, and the way to change it; then the ones waiting for the architect. */
export function AnsweredSizes({ data, waiting, onOpen, disabled }) {
  const { colors } = useTheme();
  const rows = answeredSizes(data);
  if (!rows.length && !(waiting || []).length) return null;
  const strong = { color: colors.text.primary }, soft = { color: colors.text.secondary };
  return (
    <View style={styles.gap}>
      {(waiting || []).map((q) => (
        <View key={q.group_id} style={styles.row}>
          {q.mine ? null : <Text style={[styles.words, styles.strong, strong]}>{waitingTitle(q)}</Text>}
          <ArchitectLine line={q.architect_line} asked={!q.mine} />
          <PlanButton title="Say what the architect said" disabled={disabled} onPress={() => onOpen(q)} />
        </View>))}
      {rows.length ? <Text style={[styles.head, strong]} accessibilityRole="header">Sizes that were chosen</Text> : null}
      {rows.map((q) => (
        <View key={q.group_id} style={styles.row}>
          <Text style={[styles.words, styles.strong, strong]}>{q.chosen}</Text>
          {q.chosen_by ? <Text style={[styles.words, soft]}>{`Chosen by ${q.chosen_by}`}</Text> : null}
          <PlanButton title="Change my answer" hint={`Change my answer. ${q.chosen}`} disabled={disabled} onPress={() => onOpen(q)} />
        </View>))}
    </View>);
}

const styles = StyleSheet.create({
  gap: { gap: spacing.md },
  row: { gap: spacing.xs },
  line: { borderWidth: 1.5, borderRadius: 14, padding: spacing.md, gap: spacing.sm },
  title: { fontSize: 26, lineHeight: 32, fontWeight: '800' },
  waiting: { fontSize: 20, lineHeight: 26, fontWeight: '800', marginBottom: spacing.xs },
  head: { fontSize: 18, lineHeight: 24, fontWeight: '800' },
  words: { fontSize: 17, lineHeight: 25 },
  strong: { fontWeight: '700' },
});
