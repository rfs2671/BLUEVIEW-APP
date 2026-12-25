// "Another size": the architect gave a width that neither the schedule nor the plan prints. Feet, inches, then "Use 2'-9"".
import React, { useEffect, useState } from 'react';
import { View, Pressable, Modal, ScrollView, StyleSheet } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import Text from './PlanText';
import { PlanButton } from './PlanUI';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { givenSize } from '../utils/planSizeQuestion';
import { PARTS } from '../utils/slabPicker';

const FEET = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12];
const INCHES = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11];

export default function OtherSizePicker({ visible, name, about, saving, onUse, onClose }) {
  const { colors } = useTheme();
  const [feet, setFeet] = useState(null);
  const [inches, setInches] = useState(null);
  const [part, setPart] = useState(0);
  useEffect(() => { if (visible) { setFeet(null); setInches(null); setPart(0); } }, [visible]);
  const text = { color: colors.text.primary }, sub = { color: colors.text.secondary };
  const size = givenSize(feet, inches, part);
  const chip = (key, label, on, press, a11y, wide) => (
    <Pressable key={key} onPress={press} accessibilityRole="button" accessibilityLabel={a11y} accessibilityState={{ selected: on }}
               style={[styles.chip, wide && styles.chipWide, { borderColor: colors.glass.border }, on && { backgroundColor: colors.primary, borderColor: colors.primary }]}>
      <Text style={[styles.chipText, on ? { color: colors.onPrimary } : text]}>{label}</Text>
    </Pressable>);
  return (
    <Modal visible={visible} animationType="slide" onRequestClose={onClose}>
      <SafeAreaView style={[styles.page, { backgroundColor: colors.background.start }]}>
        <ScrollView contentContainerStyle={styles.body}>
          <Text style={[styles.title, text]}>What width did the architect say?</Text>
          <Text style={[styles.small, sub]}>{name}</Text>
          {about ? <Text style={[styles.small, text]}>{about}</Text> : null}
          <Text style={[styles.step, text]}>1. Tap the feet</Text>
          <View style={styles.grid}>{FEET.map((n) => chip(n, `${n}'`, feet === n, () => setFeet(n), `${n} feet`))}</View>
          <Text style={[styles.step, text]}>2. Tap the inches</Text>
          <View style={styles.grid}>{INCHES.map((n) => chip(n, `${n}"`, inches === n, () => setInches(n), `${n} inches`))}</View>
          <Text style={[styles.step, text]}>3. Part of an inch, if there is one</Text>
          <View style={styles.grid}>{PARTS.map((p) => chip(p.label, p.label, part === p.v, () => setPart(p.v), p.v ? `and ${p.label} of an inch` : 'no part of an inch', true))}</View>
        </ScrollView>
        <View style={[styles.dock, { borderTopColor: colors.glass.border }]}>
          {size ? null : <Text style={[styles.result, text]}>{feet === null || inches === null ? 'Tap the feet and the inches.' : "That is wider than 12'-0\"."}</Text>}
          <PlanButton big variant="primary" title={size ? `Use ${size.text}` : 'Use this size'} disabled={!size || saving} busy={saving} onPress={() => onUse(size.value)} />
          <PlanButton big variant="plain" title="Cancel" disabled={saving} onPress={onClose} />
        </View>
      </SafeAreaView>
    </Modal>);
}

const styles = StyleSheet.create({
  page: { flex: 1 },
  body: { padding: spacing.md, gap: spacing.sm, width: '100%', maxWidth: 640, alignSelf: 'center' },
  title: { fontSize: 24, lineHeight: 30, fontWeight: '800' },
  small: { fontSize: 17, lineHeight: 24 },
  step: { fontSize: 18, lineHeight: 24, fontWeight: '800', marginTop: spacing.xs },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { width: 52, height: 48, borderRadius: 12, borderWidth: 1.5, alignItems: 'center', justifyContent: 'center' },
  chipWide: { width: 74 },
  chipText: { fontSize: 20, fontWeight: '800' },
  dock: { padding: spacing.md, gap: spacing.sm, borderTopWidth: 1, width: '100%', maxWidth: 640, alignSelf: 'center' },
  result: { fontSize: 17, lineHeight: 23, textAlign: 'center' },
});
