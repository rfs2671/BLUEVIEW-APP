import React, { useRef, useState } from 'react';
import { View, Text, Image, Modal, ScrollView, Pressable, StyleSheet, useWindowDimensions, ActivityIndicator } from 'react-native';
import { Search } from 'lucide-react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useTheme } from '../context/ThemeContext';
import { PlanButton } from './PlanUI';
import { spacing } from '../styles/theme';
import { zoomWidth, nextZoom, ZOOM_LEVELS } from '../utils/planQuestions';

// A drawing picture a person can make BIGGER. A small picture on a phone cannot be judged, so:
// the picture itself is a button, a plain "Make the picture bigger" button goes with it, and the big view has
// Bigger / Smaller buttons (no pinch needed), a double tap that jumps in and out, and it scrolls both ways. 56pt taps.
//
// `fitWidth` (a phone): the picture is drawn WHOLE, as big as the space allows, in a box exactly its own shape, so the
// box is the picture (no grey bands) and the share of the screen's width it takes is what the eye sees. Without it the
// box is the full width with the picture letterboxed to `maxHeight`, as before.
const DOUBLE_TAP_MS = 320;

export default function ZoomPicture({ uri, width, height, state, label, startZoom = 1, bigName = 'Make the picture bigger', maxHeight, fitWidth, title }) {
  const { colors } = useTheme();
  const win = useWindowDimensions();
  const [open, setOpen] = useState(false);
  const [zoom, setZoom] = useState(startZoom);
  const lastTap = useRef(0);
  const ratio = width && height ? width / height : 900 / 625;
  const ready = state === 'ok' && !!uri;
  const viewW = Math.max(280, win.width - 8);
  const w = zoomWidth(viewW, zoom);
  let fit = null;
  if (fitWidth && maxHeight) {
    const bw = Math.max(1, Math.min(fitWidth, maxHeight * ratio));
    fit = { width: Math.round(bw), height: Math.round(bw / ratio), alignSelf: 'center' };
  }
  const boxStyle = fit || [{ aspectRatio: ratio }, maxHeight ? { maxHeight } : null];
  // a double tap inside the big view: in (to 3x) and out (to 1x)
  const flip = () => {
    const now = Date.now();
    if (now - lastTap.current < DOUBLE_TAP_MS) { setZoom((z) => (z > 1 ? 1 : 3)); lastTap.current = 0; } else { lastTap.current = now; }
  };
  return (
    <View>
      <Pressable
        onPress={() => ready && setOpen(true)}
        disabled={!ready}
        accessibilityRole="button"
        accessibilityLabel={`${label}. Tap to make it bigger.`}
        style={[styles.pic, { backgroundColor: colors.border.subtle }, boxStyle]}
      >
        {ready
          ? <Image source={{ uri }} style={styles.img} resizeMode="contain" />
          : state === 'failed'
            ? <Text style={[styles.msg, { color: colors.text.secondary }]}>The picture did not load. Tap "Not sure", or try again later.</Text>
            : <View style={styles.wait}><ActivityIndicator color={colors.primary} />
              <Text style={[styles.msg, { color: colors.text.secondary }]}>Getting the picture...</Text></View>}
        {ready && fit ? (
          // a phone: the button rides on the picture (a dark pill, white words: readable on any drawing), so no strip
          // under it takes room from the picture. It sits in a corner, where a plan shows its neighbours rather than the walls
          // asked about. The whole picture is a button too.
          <Pressable onPress={() => setOpen(true)} accessibilityRole="button" accessibilityLabel={bigName} style={styles.chip}>
            <Search size={20} color="#ffffff" strokeWidth={2.4} />
            <Text style={styles.chipText}>{bigName}</Text>
          </Pressable>
        ) : null}
      </Pressable>
      {ready && !fit ? <PlanButton big title={bigName} onPress={() => setOpen(true)} style={styles.bigBtn} /> : null}
      <Modal visible={open} animationType="fade" onRequestClose={() => setOpen(false)}>
        <SafeAreaView style={styles.modal}>
          <View style={styles.bar}>
            <PlanButton big variant="primary" title="Close" onPress={() => setOpen(false)} grow style={styles.barBtn} />
            <PlanButton big title="Bigger" disabled={zoom >= ZOOM_LEVELS[ZOOM_LEVELS.length - 1]} onPress={() => setZoom(nextZoom(zoom, 1))} grow style={styles.barBtn} />
            <PlanButton big title="Smaller" disabled={zoom <= ZOOM_LEVELS[0]} onPress={() => setZoom(nextZoom(zoom, -1))} grow style={styles.barBtn} />
          </View>
          {title ? <Text style={styles.title} numberOfLines={2}>{title}</Text> : null}
          <Text style={styles.hint}>Slide the picture with your finger to look around. Tap it twice to zoom in and out.</Text>
          <ScrollView style={styles.flex} contentContainerStyle={{ width: w }} bounces={false} nestedScrollEnabled>
            <ScrollView horizontal bounces={false} contentContainerStyle={{ width: w }} nestedScrollEnabled>
              <Pressable onPress={flip} accessibilityLabel={label}>
                <Image source={{ uri }} style={{ width: w, height: w / ratio, backgroundColor: '#ffffff' }} resizeMode="contain" />
              </Pressable>
            </ScrollView>
          </ScrollView>
        </SafeAreaView>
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
  chip: {
    position: 'absolute', bottom: 8, left: 8, maxWidth: 168, minHeight: 52, borderRadius: 16, paddingHorizontal: 12, paddingVertical: 6,
    flexDirection: 'row', alignItems: 'center', gap: 8, backgroundColor: 'rgba(20, 26, 31, 0.88)',
  },
  chipText: { color: '#ffffff', fontSize: 16, lineHeight: 20, fontWeight: '800', flexShrink: 1 },
  // The big view is always dark (a drawing is white paper), so its words are pinned light and do not follow the theme.
  modal: { flex: 1, paddingTop: spacing.sm, backgroundColor: '#101820' },
  bar: { flexDirection: 'row', gap: spacing.sm, paddingHorizontal: spacing.sm },
  barBtn: { flexBasis: 0, paddingHorizontal: 8 },
  title: { color: '#ECEDE9', fontSize: 18, lineHeight: 24, fontWeight: '700', paddingHorizontal: spacing.md, paddingTop: spacing.sm },
  hint: { color: '#D9DBD6', fontSize: 16, lineHeight: 24, padding: spacing.sm, textAlign: 'center' },
});
