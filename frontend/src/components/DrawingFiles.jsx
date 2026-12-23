import React from 'react';
import { View, Text, StyleSheet } from 'react-native';
import { useTheme } from '../context/ThemeContext';

// What one file says about itself: "Reading", "Read, 42 pages" or "Could not be read: ..." with what to do next.
export function DrawingFileState({ file }) {
  const { colors } = useTheme();
  if (!file) return null;
  const bad = file.state === 'failed';
  return (
    <View style={styles.state}>
      <Text style={[styles.label, { color: bad ? colors.status.error : colors.text.primary }]}>{file.label}</Text>
      {file.next_step ? <Text style={[styles.text, { color: colors.text.secondary }]}>{file.next_step}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  state: { gap: 4, alignSelf: 'stretch', width: '100%' },
  label: { fontSize: 16, lineHeight: 22, fontWeight: '700' },
  text: { fontSize: 16, lineHeight: 23 },
});
