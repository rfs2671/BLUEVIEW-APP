// "Another thickness": any slab a person reads off the drawing. Two taps: the inches, then "Use 10" slab". The wall height
// it gives is shown before anything is saved.
import React, { useEffect, useState } from 'react';
import { View, Pressable, Modal, ScrollView, StyleSheet } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import Text from './PlanText';
import { PlanButton } from './PlanUI';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { WHOLE_INCHES, PARTS, slabWords, slabChoice, wallHeight, wallWords, prefillParts } from '../utils/slabPicker';

export default function ThicknessPicker({ visible, floor, floorToFloorIn, heights, prefill, note, saving, onUse, onClose }) {
  const { colors } = useTheme();
  const [whole, setWhole] = useState(null);
  const [frac, setFrac] = useState(0);
  useEffect(() => {                                   // each opening starts from the figure it was given, else from nothing
    if (!visible) return;
    const start = prefillParts(prefill);
    setWhole(start.whole);
    setFrac(start.frac);
    // `prefill` is a new object each time the list is asked for, and the list is asked for while a person is choosing: only
    // an opening, or another floor, starts it again
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visible, floor]);
  const text = { color: colors.text.primary };
  const sub = { color: colors.text.secondary };
  const wall = whole === null ? null : wallWords(floorToFloorIn, heights, whole, frac);
  const chip = (key, label, on, off, press, a11y, wide) => (
    <Pressable key={key} onPress={press} disabled={off} accessibilityRole="button" accessibilityLabel={a11y}
               accessibilityState={{ selected: on, disabled: off }}
               style={[styles.chip, wide && styles.chipWide, { borderColor: colors.glass.border }, on && { backgroundColor: colors.primary, borderColor: colors.primary }, off && styles.off]}>
      <Text style={[styles.chipText, on ? styles.onText : text]}>{label}</Text>
    </Pressable>
  );
  return (
    <Modal visible={visible} animationType="slide" onRequestClose={onClose}>
      <SafeAreaView style={[styles.page, { backgroundColor: colors.background.start }]}>
        <ScrollView contentContainerStyle={styles.body}>
          <Text style={[styles.title, text]}>How thick is the slab?</Text>
          {floor ? <Text style={[styles.small, sub]}>{floor}</Text> : null}
          {note ? <Text style={[styles.small, sub]}>{note}</Text> : null}
          <Text style={[styles.step, text]}>1. Tap the inches</Text>
          <View style={styles.grid}>
            {WHOLE_INCHES.map((n) => chip(n, `${n}`, whole === n, wallHeight(floorToFloorIn, n, 0) === null, () => setWhole(n), `${n} inches`))}
          </View>
          <Text style={[styles.step, text]}>2. Part of an inch, if the drawing shows one</Text>
          <View style={styles.grid}>
            {PARTS.map((p) => chip(p.label, p.label, frac === p.v, false, () => setFrac(p.v), p.v ? `and ${p.label} of an inch` : 'no part of an inch', true))}
          </View>
        </ScrollView>
        <View style={[styles.dock, { borderTopColor: colors.glass.border }]}>
          <Text style={[styles.result, text]}>
            {whole === null ? 'Tap a number above.' : wall || 'That is as tall as the floor. Pick a thinner slab.'}
          </Text>
          <PlanButton big variant="primary" title={whole === null ? 'Use this slab' : `Use ${slabWords(whole, frac)} slab`} disabled={!wall || saving} busy={saving}
                      onPress={() => onUse(slabChoice(whole, frac))} />
          <PlanButton big variant="plain" title="Cancel" disabled={saving} onPress={onClose} />
        </View>
      </SafeAreaView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  page: { flex: 1 },
  body: { padding: spacing.md, gap: spacing.sm },
  title: { fontSize: 24, lineHeight: 30, fontWeight: '800' },
  small: { fontSize: 16, lineHeight: 22 },
  step: { fontSize: 18, lineHeight: 24, fontWeight: '800', marginTop: spacing.xs },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { width: 52, height: 48, borderRadius: 12, borderWidth: 1.5, alignItems: 'center', justifyContent: 'center' },
  chipWide: { width: 80 },
  chipText: { fontSize: 20, fontWeight: '800' },
  onText: { color: '#fff' },
  off: { opacity: 0.3 },
  dock: { padding: spacing.md, gap: spacing.sm, borderTopWidth: 1 },
  result: { fontSize: 17, lineHeight: 23, textAlign: 'center' },
});
