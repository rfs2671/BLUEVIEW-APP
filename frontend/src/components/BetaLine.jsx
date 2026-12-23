import React from 'react';
import { View, StyleSheet } from 'react-native';
import Text from './PlanText';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { BETA_LINE } from '../utils/planWords';

// The one beta line of the plan tools. Gone everywhere when BETA_LINE is emptied.
export default function BetaLine({ style }) {
  const { colors } = useTheme();
  if (!BETA_LINE) return null;
  return (
    <View style={[styles.box, { backgroundColor: colors.status.warningBg }, style]}>
      <Text style={[styles.text, { color: colors.text.primary }]}>{BETA_LINE}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  box: { borderRadius: 14, paddingHorizontal: spacing.md, paddingVertical: spacing.sm },
  text: { fontSize: 16, lineHeight: 23, fontWeight: '700' },
});
