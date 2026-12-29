import React, { useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { Undo2 } from 'lucide-react-native';
import { PlanButton } from './PlanUI';
import { useTheme } from '../context/ThemeContext';
import { planToolsAPI } from '../utils/api';
import { leftOutView } from '../utils/readingProgress';

/**
 * Files that were sent and never arrived: "Go on without it" for each, and for the ones a person left out who said so and "Put it back".
 * For a company admin or a project manager with full access (`may`); others see only what was left out.
 */
export default function FilesLeftOut({ projectId, run, may, onChanged }) {
  const { colors } = useTheme();
  const [busy, setBusy] = useState('');
  const [wrong, setWrong] = useState('');
  const { waits, out } = leftOutView(run);
  if (!out.length && !(may && waits.length)) return null;
  const say = async (name, undo) => {
    if (busy) return;
    setBusy(name);
    setWrong('');
    try {
      await planToolsAPI.leaveOutFile(projectId, name, undo);
      if (onChanged) onChanged();
    } catch (_e) {
      setWrong('This was not saved. Check the connection and tap once more.');
    } finally {
      setBusy('');
    }
  };
  return (
    <View style={styles.box}>
      {may ? waits.map((n) => (
        <PlanButton key={n} title={waits.length === 1 ? 'Go on without it' : `Go on without ${n}`} hint={`${n} is not waited for any more. You can put it back.`}
                    onPress={() => say(n, false)} busy={busy === n} disabled={!!busy && busy !== n} />
      )) : null}
      {out.map((f) => (
        <View key={f.name} style={styles.row}>
          <Text style={[styles.words, { color: colors.text.primary }]}>{f.line}</Text>
          {may ? <PlanButton variant="plain" title="Put it back" hint={f.name} onPress={() => say(f.name, true)} busy={busy === f.name} disabled={!!busy && busy !== f.name}
                             icon={(c) => <Undo2 size={20} color={c} />} /> : null}
        </View>
      ))}
      {wrong ? <Text accessibilityLiveRegion="polite" style={[styles.words, { color: colors.status.error }]}>{wrong}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { gap: 8 },
  row: { gap: 2, alignItems: 'flex-start' },
  words: { fontSize: 18, lineHeight: 27 },
});
