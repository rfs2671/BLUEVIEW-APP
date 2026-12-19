import React, { useState } from 'react';
import { View, Text, Image, Modal, ScrollView, Pressable, StyleSheet, useWindowDimensions, ActivityIndicator } from 'react-native';
import { useTheme } from '../context/ThemeContext';
import { PlanButton } from './PlanUI';
import { spacing } from '../styles/theme';
import { zoomWidth, nextZoom, ZOOM_LEVELS } from '../utils/planQuestions';

// A drawing picture a person can make BIGGER. A small picture on a phone cannot be judged, so:
// the picture itself is a button, there is also a plain "Make the picture bigger" button, and the
// big view has Bigger / Smaller buttons (no pinch needed) and scrolls both ways. 56pt taps.
export default function ZoomPicture({ uri, width, height, state, label, startZoom = 1, bigName = 'Make the picture bigger', maxHeight }) {
  const { colors } = useTheme();
  const win = useWindowDimensions();
  const [open, setOpen] = useState(false);
  const [zoom, setZoom] = useState(startZoom);
  const ratio = width && height ? width / height : 900 / 625;
  const ready = state === 'ok' && !!uri;
  const viewW = Math.max(280, win.width - 8);
  const w = zoomWidth(viewW, zoom);
  return (
    <View>
      <Pressable
        onPress={() => ready && setOpen(true)}
        disabled={!ready}
        accessibilityRole="button"
        accessibilityLabel={`${label}. Tap to make it bigger.`}
        style={[styles.pic, { aspectRatio: ratio, backgroundColor: colors.border.subtle }, maxHeight ? { maxHeight } : null]}
      >
        {ready
          ? <Image source={{ uri }} style={styles.img} resizeMode="contain" />
          : state === 'failed'
            ? <Text style={[styles.msg, { color: colors.text.secondary }]}>The picture did not load. Tap "Not sure", or try again later.</Text>
            : <View style={styles.wait}><ActivityIndicator color={colors.primary} />
              <Text style={[styles.msg, { color: colors.text.secondary }]}>Getting the picture...</Text></View>}
      </Pressable>
      {ready ? <PlanButton big title={bigName} onPress={() => setOpen(true)} style={styles.bigBtn} /> : null}
      <Modal visible={open} animationType="fade" onRequestClose={() => setOpen(false)}>
        <View style={[styles.modal, { backgroundColor: colors.background.primary || '#101820' }]}>
          <View style={styles.bar}>
            <PlanButton big variant="primary" title="Close" onPress={() => setOpen(false)} grow />
            <PlanButton big title="Bigger" disabled={zoom >= ZOOM_LEVELS[ZOOM_LEVELS.length - 1]} onPress={() => setZoom(nextZoom(zoom, 1))} grow />
            <PlanButton big title="Smaller" disabled={zoom <= ZOOM_LEVELS[0]} onPress={() => setZoom(nextZoom(zoom, -1))} grow />
          </View>
          <Text style={[styles.hint, { color: colors.text.secondary }]}>Slide the picture with your finger to look around.</Text>
          <ScrollView style={styles.flex} contentContainerStyle={{ width: w }} bounces={false}>
            <ScrollView horizontal bounces={false} contentContainerStyle={{ width: w }}>
              <Image source={{ uri }} style={{ width: w, height: w / ratio, backgroundColor: '#ffffff' }} resizeMode="contain" />
            </ScrollView>
          </ScrollView>
        </View>
      </Modal>
    </View>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  pic: { width: '100%', borderRadius: 12, overflow: 'hidden', alignItems: 'center', justifyContent: 'center' },
  img: { width: '100%', height: '100%' },
  wait: { alignItems: 'center', gap: spacing.sm, padding: spacing.lg },
  msg: { fontSize: 18, lineHeight: 26, textAlign: 'center', padding: spacing.md },
  bigBtn: { marginTop: spacing.sm },
  modal: { flex: 1, paddingTop: spacing.lg },
  bar: { flexDirection: 'row', gap: spacing.sm, paddingHorizontal: spacing.sm },
  hint: { fontSize: 16, lineHeight: 24, padding: spacing.sm, textAlign: 'center' },
});
