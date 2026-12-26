import React from 'react';
import { View, StyleSheet } from 'react-native';
import { LinearGradient } from 'expo-linear-gradient';
import { colors, outdoor } from '../styles/theme';
import { useTheme } from '../context/ThemeContext';

/**
 * `pinned` PAINTS THE OUTDOOR CANVAS INSTEAD OF THE LIVE THEME.
 *
 * The logbook editors are deliberately pinned to the app's light look (see the
 * `outdoor` block in styles/theme.js): a CP fills a compliance log standing
 * outdoors, often in direct sun, and a dark card is unreadable there whatever
 * theme he has set. That pin was applied to the CONTENT and never to the
 * CANVAS, so every one of those screens drew #0A1929 ink on AnimatedBackground's
 * live #050a12 gradient. The cards survived (they carry their own fill); the
 * step title, "STEP 1 OF 5", the section headers and "Saved automatically" did
 * not, because their containers have no backgroundColor and sit straight on the
 * canvas. `outdoor.backgroundStart/Middle/End` were defined FOR this, commented
 * "the three stops AnimatedBackground paints", and consumed by nothing.
 *
 * PINNING MEANS EVERYTHING `isDark` DRIVES, not just the stops: the gradient
 * AND the two light-only radial overlays. So `pinned` forces the whole
 * component to behave exactly as it does in light mode, which is what makes a
 * pinned screen pixel-equivalent to its light-mode self.
 *
 * NOTHING MOVES HERE. A line used to travel down the page for ever, drawn in a
 * fully transparent colour: nobody could see it, and on the web it redrew part
 * of every page on every frame, which took most of a phone's time and made each
 * tap wait for it.
 *
 * DEFAULT IS UNCHANGED. `pinned` is false everywhere it is not passed, so every
 * correctly-themed screen renders byte-identically to before.
 */
const AnimatedBackground = ({ children, pinned = false }) => {
  // The hook still runs when pinned: it is what re-renders this subtree on a
  // theme toggle, and a pinned screen must keep re-rendering with the rest of
  // the app even though its own colours do not move.
  const { isDark: themeIsDark } = useTheme();
  const isDark = pinned ? false : themeIsDark;
  const stops = pinned
    ? [outdoor.backgroundStart, outdoor.backgroundMiddle, outdoor.backgroundEnd]
    : [colors.background.start, colors.background.middle, colors.background.end];

  return (
    <View style={[styles.container, { backgroundColor: stops[0] }]}>
      {/* Main gradient: linear-gradient(180deg, #e6e8e3 0%, #ECEDE9 50%, #e6e8e3 100%) */}
      <LinearGradient
        colors={stops}
        style={styles.gradient}
        start={{ x: 0.5, y: 0 }}
        end={{ x: 0.5, y: 1 }}
      />

      {/* Light mode: extra radial-like overlay for the blue tint at top */}
      {!isDark && (
        <LinearGradient
          colors={['rgba(36, 55, 70, 0)', 'transparent']}
          style={styles.radialTop}
          start={{ x: 0.5, y: 0 }}
          end={{ x: 0.5, y: 0.5 }}
        />
      )}

      {/* Light mode: extra radial-like overlay for the blue tint at bottom */}
      {!isDark && (
        <LinearGradient
          colors={['transparent', 'rgba(2, 119, 189, 0)']}
          style={styles.radialBottom}
          start={{ x: 0.5, y: 0.5 }}
          end={{ x: 0.5, y: 1 }}
        />
      )}

      <View style={styles.gridOverlay} />
      <View style={styles.content}>{children}</View>
    </View>
  );
};

const styles = StyleSheet.create({
  container:        { flex: 1 },
  gradient:         { ...StyleSheet.absoluteFillObject },
  radialTop:        { ...StyleSheet.absoluteFillObject },
  radialBottom:     { ...StyleSheet.absoluteFillObject },
  gridOverlay:      { ...StyleSheet.absoluteFillObject, opacity: 0.02 },
  content:          { flex: 1 },
});

export default AnimatedBackground;
