import React, { useEffect, useState } from 'react';
import { View, Text, StyleSheet } from 'react-native';
import { AlertTriangle } from 'lucide-react-native';
import { PlanButton } from './PlanUI';
import { planToolsAPI } from '../utils/api';
import { changedSentence } from '../utils/drawingFiles';
import { useTheme } from '../context/ThemeContext';
import { spacing, borderRadius } from '../styles/theme';

// "The drawings changed on Dec 22, after these numbers were read." - the server's sentence, in a box nobody can
// take for a footnote, with the button to press, or who can press it.
export function DrawingsChanged({ sentence, buttonLabel, onPress, disabled, busy, why }) {
  const { colors } = useTheme();
  if (!sentence) return null;
  return (
    <View accessibilityRole="alert" style={[styles.changed, { backgroundColor: colors.status.warningBg, borderColor: colors.state.attention }]}>
      <View style={styles.row}>
        <AlertTriangle size={26} color={colors.state.attention} />
        <Text style={[styles.changedText, { color: colors.text.primary }]}>{sentence}</Text>
      </View>
      {buttonLabel ? (
        <PlanButton big title={buttonLabel} onPress={onPress} disabled={disabled} busy={busy} style={styles.button} />
      ) : null}
      {why ? <Text style={[styles.text, { color: colors.text.primary }]}>{why}</Text> : null}
    </View>
  );
}

// The same sentence on a screen that does not carry the update button itself: it says where the button is, or, to
// somebody who has none (`mayRun`), who has it.
export function StaleNotice({ projectId, allowed, mayRun, onUpdate }) {
  const [sentence, setSentence] = useState('');
  useEffect(() => {
    let live = true;
    if (allowed && projectId) {
      planToolsAPI.drawingFiles(projectId).then((d) => { if (live) setSentence(changedSentence(d)); }).catch(() => {});
    }
    return () => { live = false; };
  }, [projectId, allowed]);
  return (
    <DrawingsChanged sentence={sentence} buttonLabel={mayRun ? 'Go to Update from drawings' : ''} onPress={onUpdate}
      why={mayRun ? '' : 'Ask a company admin to update from drawings.'} />
  );
}

// What one file says about itself: "Reading", "Read, 42 pages" or "Could not be read: ..." with what to do next,
// and "... is not used: ..." when another file stands in for it, or "This one is used, not ..." when it is that other file.
export function DrawingFileState({ file }) {
  const { colors } = useTheme();
  if (!file) return null;
  const bad = file.state === 'failed' || file.state === 'partial';
  return (
    <View style={styles.state}>
      <Text style={[styles.label, { color: bad ? colors.status.error : colors.text.primary }]}>{file.label}</Text>
      {file.next_step ? <Text style={[styles.text, { color: colors.text.secondary }]}>{file.next_step}</Text> : null}
      {file.in_use ? <Text style={[styles.text, { color: colors.text.primary }]}>{file.in_use}</Text> : null}
      {file.not_used ? (
        <Text style={[styles.text, styles.notUsed, { color: colors.text.primary, backgroundColor: colors.status.warningBg }]}>
          {file.not_used}
        </Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  changed: { borderWidth: 2, borderRadius: borderRadius.lg, padding: spacing.md, gap: spacing.sm, marginBottom: spacing.md },
  row: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.sm },
  changedText: { flex: 1, fontSize: 18, lineHeight: 26, fontWeight: '700' },
  button: { alignSelf: 'stretch' },
  state: { gap: 4, alignSelf: 'stretch', width: '100%' },
  label: { fontSize: 16, lineHeight: 22, fontWeight: '700' },
  text: { fontSize: 16, lineHeight: 23 },
  notUsed: { padding: spacing.sm, borderRadius: borderRadius.md },
});
