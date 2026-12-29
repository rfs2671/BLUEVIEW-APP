import React, { useEffect, useRef, useState } from 'react';
import { View, Image, Pressable, ScrollView, StyleSheet } from 'react-native';
import Text from './PlanText';
import { useTheme } from '../context/ThemeContext';
import { PlanButton } from './PlanUI';
import { spacing } from '../styles/theme';
import { tapFraction, tapPosition, nextZoom, tapZoom, ZOOM_LEVELS } from '../utils/planQuestions';

// The drawing picture with big round markers where a person tapped "a wall is missing here". A tap on the picture adds a
// marker; a tap on a marker takes it away (the parent's `onTap` decides which, see toggleTap). Markers are 48pt.
// `fitWidth` (a phone): the box is exactly the picture's shape, as big as `fitWidth` x `maxHeight` allow (see ZoomPicture).
// `zoom` (a whole floor): one tag is a speck on it, and a finger covers a room. The picture opens `zoom` times bigger inside
// its box, slides both ways, and has Bigger and Smaller. Two taps are the same place only when their markers would touch, so
// the bigger the picture, the closer together two places can be marked: `onTap(tap, near)`.
export const MARKER = 48;

export default function TapPicture({ zoom, ...rest }) {
  return zoom ? <ZoomTap start={zoom} {...rest} /> : <TapArea {...rest} />;
}

function ZoomTap({ start, ring, uri, width, height, taps, onTap, maxHeight, label }) {
  const { colors } = useTheme();
  const [w, setW] = useState(0);
  const [picked, setZoom] = useState(0);
  const zoom = picked || tapZoom(start, w, ring);        // `ring`: the smallest ring's share of the picture's width
  const ratio = width && height ? width / height : 900 / 625;
  const inner = Math.round(w * zoom);
  const boxH = Math.round(Math.min(maxHeight || 480, inner / ratio || maxHeight || 480));
  // it opens on the middle of the sheet, and Bigger and Smaller keep the part the person is looking at in the middle
  const up = useRef(null);
  const across = useRef(null);
  const mid = useRef({ x: 0.5, y: 0.5 });
  const settled = useRef(false);                       // false while a change of size is moving the picture by itself
  const high = inner / ratio;
  useEffect(() => {
    if (!w) return undefined;
    const { x, y } = mid.current;
    settled.current = false;
    let done = 0;
    const t = setTimeout(() => {
      across.current?.scrollTo?.({ x: Math.max(0, x * inner - w / 2), animated: false });
      up.current?.scrollTo?.({ y: Math.max(0, y * high - boxH / 2), animated: false });
      done = setTimeout(() => { settled.current = true; }, 150);
    }, 60);
    return () => { clearTimeout(t); clearTimeout(done); };
  }, [inner, high, w, boxH]);
  return (
    <View onLayout={(e) => setW(Math.round(e.nativeEvent.layout.width))}>
      <View style={styles.zoomBar}>
        <PlanButton title="Bigger" disabled={zoom >= ZOOM_LEVELS[ZOOM_LEVELS.length - 1]} onPress={() => setZoom(nextZoom(zoom, 1))} grow />
        <PlanButton title="Smaller" disabled={zoom <= ZOOM_LEVELS[0]} onPress={() => setZoom(nextZoom(zoom, -1))} grow />
      </View>
      <View style={[styles.pic, { height: boxH, backgroundColor: colors.border.subtle }]}>
        {w ? (
          <ScrollView ref={up} bounces={false} nestedScrollEnabled scrollEventThrottle={32}
                      onScroll={(e) => { if (settled.current) mid.current.y = (e.nativeEvent.contentOffset.y + boxH / 2) / high; }}>
            <ScrollView ref={across} horizontal bounces={false} nestedScrollEnabled scrollEventThrottle={32}
                        onScroll={(e) => { if (settled.current) mid.current.x = (e.nativeEvent.contentOffset.x + w / 2) / inner; }}>
              <View style={{ width: inner, height: Math.round(inner / ratio) }}>
                <TapArea uri={uri} width={width} height={height} taps={taps} onTap={onTap} label={label} />
              </View>
            </ScrollView>
          </ScrollView>) : null}
      </View>
    </View>
  );
}

function TapArea({ uri, width, height, taps, onTap, maxHeight, label, fitWidth }) {
  const { colors } = useTheme();
  const [box, setBox] = useState({ w: 0, h: 0 });
  const near = box.w ? Math.min(0.03, MARKER / 2 / box.w) : 0.03;
  const ratio = width && height ? width / height : 900 / 625;
  let fit = null;
  if (fitWidth && maxHeight) {
    const bw = Math.max(1, Math.min(fitWidth, maxHeight * ratio));
    fit = { width: Math.round(bw), height: Math.round(bw / ratio), alignSelf: 'center' };
  }
  return (
    <View
      onLayout={(e) => setBox({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}
      style={[styles.pic, { backgroundColor: colors.border.subtle }, fit || [{ aspectRatio: ratio }, maxHeight ? { maxHeight } : null]]}
    >
      <Image source={{ uri }} style={styles.img} resizeMode="contain" />
      <Pressable
        style={StyleSheet.absoluteFill}
        accessibilityRole="button"
        accessibilityLabel={label}
        onPress={(e) => {
          // native gives locationX/Y; on the web the press is a DOM click, whose position inside the overlay is offsetX/Y
          const ne = e.nativeEvent || {};
          const px = Number.isFinite(ne.locationX) ? ne.locationX : ne.offsetX;
          const py = Number.isFinite(ne.locationY) ? ne.locationY : ne.offsetY;
          onTap(tapFraction(px, py, box.w, box.h, ratio), near);
        }}
      />
      {taps.map((t, i) => {
        const p = tapPosition(t, box.w, box.h, ratio);
        return (
          <Pressable
            key={`${t.x}:${t.y}:${i}`}
            accessibilityRole="button"
            accessibilityLabel={`Place ${i + 1}. Tap to take it away.`}
            onPress={() => onTap(t, near)}
            style={[styles.marker, { left: p.left - MARKER / 2, top: p.top - MARKER / 2 }]}
          >
            <Text style={styles.num}>{i + 1}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  pic: { width: '100%', borderRadius: 12, overflow: 'hidden' },
  img: { width: '100%', height: '100%' },
  zoomBar: { flexDirection: 'row', gap: spacing.sm, marginBottom: spacing.sm },
  marker: {
    position: 'absolute', width: MARKER, height: MARKER, borderRadius: MARKER / 2, borderWidth: 4, borderColor: '#ffffff',
    backgroundColor: '#d62828', alignItems: 'center', justifyContent: 'center',
  },
  num: { color: '#ffffff', fontSize: 20, fontWeight: '800' },
});
