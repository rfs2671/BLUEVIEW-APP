import React, { useState } from 'react';
import { View, Image, Pressable, StyleSheet } from 'react-native';
import Text from './PlanText';
import { useTheme } from '../context/ThemeContext';
import { tapFraction, tapPosition } from '../utils/planQuestions';

// The drawing picture with big round markers where a person tapped "a wall is missing here". A tap on the picture adds a
// marker; a tap on a marker takes it away (the parent's `onTap` decides which, see toggleTap). Markers are 48pt.
// `fitWidth` (a phone): the box is exactly the picture's shape, as big as `fitWidth` x `maxHeight` allow (see ZoomPicture).
export const MARKER = 48;

export default function TapPicture({ uri, width, height, taps, onTap, maxHeight, label, fitWidth }) {
  const { colors } = useTheme();
  const [box, setBox] = useState({ w: 0, h: 0 });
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
          onTap(tapFraction(px, py, box.w, box.h, ratio));
        }}
      />
      {taps.map((t, i) => {
        const p = tapPosition(t, box.w, box.h, ratio);
        return (
          <Pressable
            key={`${t.x}:${t.y}:${i}`}
            accessibilityRole="button"
            accessibilityLabel={`Place ${i + 1}. Tap to take it away.`}
            onPress={() => onTap(t)}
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
  marker: {
    position: 'absolute', width: MARKER, height: MARKER, borderRadius: MARKER / 2, borderWidth: 4, borderColor: '#ffffff',
    backgroundColor: '#d62828', alignItems: 'center', justifyContent: 'center',
  },
  num: { color: '#ffffff', fontSize: 20, fontWeight: '800' },
});
