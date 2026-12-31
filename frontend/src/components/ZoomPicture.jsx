import React, { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react';
import { View, Image, Modal, ScrollView, Pressable, StyleSheet, useWindowDimensions, ActivityIndicator, Platform } from 'react-native';
import Text from './PlanText';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useTheme } from '../context/ThemeContext';
import { PlanButton } from './PlanUI';
import { spacing } from '../styles/theme';
import { zoomWidth, nextZoom, firstZoom, ZOOM_LEVELS } from '../utils/planQuestions';

// A drawing picture a person can make BIGGER. A small picture on a phone cannot be judged, so:
// the picture itself is a button, a plain "Make the picture bigger" button goes with it, and the big view has
// Bigger / Smaller buttons (no pinch needed), a double tap that jumps in and out, and it scrolls both ways. 56pt taps.
//
// `fitWidth` (a phone): the picture is drawn WHOLE, as big as the space allows, in a box exactly its own shape, so the
// box is the picture (no grey bands) and the share of the screen's width it takes is what the eye sees. Without it the
// box is the full width with the picture letterboxed to `maxHeight`, as before.
//
// `top`: a picture made of several, one under the other, shows the first of them over the full width; the big view has them all.
//
// A picture that did not come says so (`failWords`) with a "Try again" button (`onRetry`), and it never tells a person to press
// anything this part does not draw itself. state 'none': there never was one. `onBroken`: it came, but could not be drawn; `onShown(uri)`: it is drawn.
const DOUBLE_TAP_MS = 320;

// `bigUri`: a sharper picture for the big view, once it is there (`onOpen` is told when somebody opens it, so it is fetched only then); `bigRatio`: its
// width over its height, where it shows more of the drawing than the small one.
// a mouse has no finger to slide with
const byMouse = () => Platform.OS === 'web' && typeof window !== 'undefined' && !!window.matchMedia && window.matchMedia('(hover: hover) and (pointer: fine)').matches;

// `ref.open()` opens the big view, so a button can sit OUTSIDE the picture (a phone: beside the question, never over the drawing).
const ZoomPicture = forwardRef(function ZoomPicture({ uri, width, height, state, label, startZoom = 1, bigName = 'Make the picture bigger', maxHeight, fitWidth, title, noBigButton, onShown,
  failWords = 'The picture did not load.', onRetry, onBroken,
  bigUri, bigRatio, onOpen, waiting, startMiddle, top }, ref) {
  const { colors } = useTheme();
  const win = useWindowDimensions();
  const [open, setOpen] = useState(false);
  const whole = startZoom === 'whole';               // the smallest view shows ALL of the picture, on a wide screen too
  const [zoom, setZoom] = useState(whole ? 1 : startZoom);
  const lastTap = useRef(0);
  useEffect(() => { if (open && onOpen) onOpen(); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const ratio = width && height ? width / height : 900 / 625;
  const wide = (bigUri && bigRatio) || ratio;        // of the picture in the big view
  const ready = state === 'ok' && !!uri;
  const viewW = Math.max(280, whole ? Math.min(win.width - 8, (win.height - 200) * wide) : win.width - 8);
  const w = zoomWidth(viewW, zoom);
  const side = useRef(null);
  // a picture wider than the screen opens, and grows, round its middle: what it is about is there
  const centre = () => { if (side.current && side.current.scrollTo) side.current.scrollTo({ x: Math.max(0, (w - win.width) / 2), y: 0, animated: false }); };
  useEffect(() => { if (open) centre(); }, [open, w, win.width]); // eslint-disable-line react-hooks/exhaustive-deps
  let fit = null;
  if (fitWidth && maxHeight) {
    const bw = Math.max(1, Math.min(fitWidth, maxHeight * ratio));
    fit = { width: Math.round(bw), height: Math.round(bw / ratio), alignSelf: 'center' };
  }
  // the first look is really bigger than a picture held to a part of a phone's screen; on a laptop the whole of it already is
  const show = () => { if (whole) setZoom(firstZoom(viewW, fit ? fit.width : 0)); setOpen(true); };
  useImperativeHandle(ref, () => ({ open: show }));
  const first = top && maxHeight && ratio < 1.2;
  const boxStyle = first ? { height: maxHeight, justifyContent: ready ? 'flex-start' : 'center' } : fit || [{ aspectRatio: ratio }, maxHeight ? { maxHeight } : null];
  // `startMiddle`: the big view opens on the middle of the drawing from top to bottom too (`centre` does it sideways for every picture).
  const down = useRef(null);
  const placed = useRef(false);
  useEffect(() => { placed.current = false; }, [open]);
  const middle = (e) => {
    const { width: vw, height: vh } = e.nativeEvent.layout;
    if (!startMiddle || placed.current || !vw || !vh) return;
    placed.current = true;
    setTimeout(() => {
      if (down.current) down.current.scrollTo({ y: Math.max(0, (w / wide - vh) / 2), animated: false });
    }, 0);
  };
  // a double tap inside the big view: in (to 3x) and out (to 1x)
  const flip = () => {
    const now = Date.now();
    if (now - lastTap.current < DOUBLE_TAP_MS) { setZoom((z) => (z > 1 ? 1 : 3)); lastTap.current = 0; } else { lastTap.current = now; }
  };
  if (state === 'failed' || state === 'none') {
    return (
      <View style={[styles.pic, styles.failed, { backgroundColor: colors.border.subtle }, fit ? { minHeight: fit.height } : null]}
            accessibilityLiveRegion="polite">
        <Text style={[styles.msg, { color: colors.text.primary }]}>{failWords}</Text>
        {onRetry ? <PlanButton big variant="tonal" title="Try again" onPress={onRetry} /> : null}
      </View>);
  }
  return (
    <View>
      <Pressable
        onPress={() => ready && show()}
        disabled={!ready}
        accessibilityRole="button"
        accessibilityLabel={`${label}. Tap to make it bigger.`}
        style={[styles.pic, { backgroundColor: colors.border.subtle }, boxStyle]}
      >
        {ready
          ? <Image source={{ uri }} style={first ? { width: '100%', aspectRatio: ratio } : styles.img} resizeMode="contain" onError={onBroken} onLoad={onShown ? () => onShown(uri) : undefined} />
          : <View style={styles.wait}><ActivityIndicator color={colors.primary} />
            <Text style={[styles.msg, { color: colors.text.secondary }]}>{waiting || 'Getting the picture...'}</Text></View>}
      </Pressable>
      {ready && !fit && !noBigButton ? <PlanButton big title={bigName} onPress={show} style={styles.bigBtn} /> : null}
      <Modal visible={open} animationType="fade" onRequestClose={() => setOpen(false)}>
        <SafeAreaView style={styles.modal}>
          <View style={styles.bar}>
            <PlanButton big variant="primary" title="Close" onPress={() => setOpen(false)} grow style={styles.barBtn} />
            <PlanButton big title="Bigger" disabled={zoom >= ZOOM_LEVELS[ZOOM_LEVELS.length - 1]} onPress={() => setZoom(nextZoom(zoom, 1))} grow style={styles.barBtn} />
            <PlanButton big title="Smaller" disabled={zoom <= ZOOM_LEVELS[0]} onPress={() => setZoom(nextZoom(zoom, -1))} grow style={styles.barBtn} />
          </View>
          {title ? <Text style={styles.title} numberOfLines={2}>{title}</Text> : null}
          <Text style={styles.hint}>{byMouse() ? 'Use Bigger and Smaller, or click the picture twice. Scroll to look around.'
            : 'Slide the picture with your finger to look around. Tap it twice to zoom in and out.'}</Text>
          <ScrollView ref={down} onLayout={middle} style={styles.flex} bounces={false} nestedScrollEnabled>
            <ScrollView ref={side} horizontal bounces={false} style={{ width: win.width }} onLayout={centre}
                        contentContainerStyle={{ width: Math.max(w, win.width), justifyContent: 'center' }} nestedScrollEnabled>
              <Pressable onPress={flip} accessibilityLabel={label}>
                <Image source={{ uri: bigUri || uri }} style={{ width: w, height: w / wide, backgroundColor: '#ffffff' }} resizeMode="contain" />
              </Pressable>
            </ScrollView>
          </ScrollView>
        </SafeAreaView>
      </Modal>
    </View>
  );
});

export default ZoomPicture;

const styles = StyleSheet.create({
  flex: { flex: 1 },
  pic: { width: '100%', borderRadius: 12, overflow: 'hidden', alignItems: 'center', justifyContent: 'center' },
  img: { width: '100%', height: '100%' },
  wait: { alignItems: 'center', gap: spacing.sm, padding: spacing.lg },
  msg: { fontSize: 18, lineHeight: 26, textAlign: 'center', padding: spacing.md },
  failed: { paddingHorizontal: spacing.sm, paddingVertical: spacing.md, gap: spacing.sm },
  bigBtn: { marginTop: spacing.sm },
  // The big view is always dark (a drawing is white paper), so its words are pinned light and do not follow the theme.
  modal: { flex: 1, paddingTop: spacing.sm, backgroundColor: '#101820' },
  bar: { flexDirection: 'row', gap: spacing.sm, paddingHorizontal: spacing.sm },
  barBtn: { flexBasis: 0, paddingHorizontal: 8 },
  title: { color: '#ECEDE9', fontSize: 18, lineHeight: 24, fontWeight: '700', paddingHorizontal: spacing.md, paddingTop: spacing.sm },
  hint: { color: '#D9DBD6', fontSize: 16, lineHeight: 24, padding: spacing.sm, textAlign: 'center' },
});
