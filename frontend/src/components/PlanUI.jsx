import React from 'react';
import { View, Pressable, ActivityIndicator, StyleSheet } from 'react-native';
import Text from './PlanText';
import { CheckCircle2, Clock, AlertTriangle, Info } from 'lucide-react-native';
import { useTheme } from '../context/ThemeContext';
import { useTapFirst } from '../hooks/useTapFirst';
import { spacing } from '../styles/theme';
import { withAlpha } from '../styles/semanticColors';
import { LONGEST_WORD } from '../styles/wordWidth';

/**
 * The small set of parts the Takeoff & Model screen and its 3D viewer are made of, drawn from the app's own palette
 * (useTheme colors) so both themes work with no pinned values. The raised surfaces are the app's SoftBox and GlassCard; these are
 * only what the app has no part for yet: a filled primary action, a tinted secondary one, a status pill, a segmented
 * control and the ruled section heading at a size a person can read.
 *
 * Real buttons look like buttons: filled (the main action), tinted (everything else) or plain text. Nothing is told
 * apart by an outline. Every control is 48 points or taller. Words are 16 points or more.
 */

// A faint wash for a surface that sits INSIDE a card: it is the text colour at a few percent, so it works on any card.
export function useWash() {
  const { isDark } = useTheme();
  return isDark ? 'rgba(236, 237, 233, 0.07)' : 'rgba(36, 55, 70, 0.06)';
}

// ── buttons ──────────────────────────────────────────────────────────────────
// variant: 'primary' (filled, the one main action) | 'tonal' (tinted) | 'plain' (text only).
export function PlanButton({
  title, onPress, variant = 'tonal', icon, busy, disabled, selected, style, hint, grow, big, testID,
}) {
  const { colors, isDark } = useTheme();
  const off = !!disabled;
  const filled = variant === 'primary' && !off;
  // A secondary button is the app's own glass button (the GlassButton secondary): the raised navy fill and its rim,
  // not the gold at 20 percent, which on navy is a muddy olive.
  const bg = filled ? colors.primary
    : variant === 'plain' ? 'transparent'
      : selected ? withAlpha(colors.primary, isDark ? 0.30 : 0.18)
        : off ? colors.glass.background : colors.glass.backgroundHover;
  const rim = filled || variant === 'plain' ? null : { borderWidth: 1, borderColor: off ? colors.border.subtle : colors.glass.border };
  const fg = filled ? colors.onPrimary : off ? colors.text.muted : (variant === 'plain' ? colors.primary : colors.text.primary);
  const lift = filled ? (isDark ? { boxShadow: '0 4px 14px rgba(0, 0, 0, 0.35)' } : { boxShadow: '0 4px 14px rgba(36, 55, 70, 0.28)' }) : null;
  return (
    <Pressable
      onPress={onPress}
      disabled={off || busy}
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel={hint || title}
      accessibilityState={{ disabled: off || !!busy, busy: !!busy, selected: !!selected }}
      style={({ pressed, hovered }) => [
        styles.btn, big && styles.btnBig, grow && styles.grow, { backgroundColor: bg }, rim, lift,
        hovered && !off && !filled ? (variant === 'plain' ? { backgroundColor: withAlpha(colors.primary, isDark ? 0.16 : 0.1) } : { borderColor: colors.glass.borderHover }) : null,
        pressed && !off ? { opacity: 0.82, transform: [{ scale: 0.985 }] } : null,
        off && !busy ? { opacity: 0.5 } : null,                // a button that cannot be pressed must LOOK so, in light mode too
        style,
      ]}
    >
      {busy ? <ActivityIndicator color={fg} />
        : (
          <View style={styles.btnRow}>
            {icon ? <View style={styles.btnIcon}>{icon(fg)}</View> : null}
            <Text style={[styles.btnText, big && styles.btnTextBig, { color: fg }]}>{title}</Text>
          </View>
        )}
    </Pressable>
  );
}

// ── a status, said once, as a compact pill: a small icon and a short sentence ─
// tone: ready | none | wait | idle | warn | stop | info
export function StatusPill({ tone, children, busy, style }) {
  const { colors } = useTheme();
  const wash = useWash();
  const good = tone === 'ready' || tone === 'none';
  const caution = tone === 'warn' || tone === 'stop';
  // The app's own notice look (SiteReadinessNotice): a tinted rim and a light tint of the same hue, so it reads on the navy
  // card instead of going olive. A rounded rectangle, with the icon on the first line of the words.
  const tint = good ? colors.status.success : caution ? colors.state.attention : null;
  const frame = tint ? { backgroundColor: withAlpha(tint, 0.12), borderColor: withAlpha(tint, 0.45) }
    : { backgroundColor: wash, borderColor: colors.border.subtle };
  const icon = busy || tone === 'wait' ? <ActivityIndicator size="small" color={colors.text.secondary} />
    : good ? <CheckCircle2 size={22} color={colors.status.success} />
      : caution ? <AlertTriangle size={22} color={colors.state.attention} />
        : tone === 'idle' ? <Clock size={22} color={colors.text.secondary} />
          : <Info size={22} color={colors.text.secondary} />;
  return (
    <View style={[styles.pill, frame, style]}>
      <View style={styles.pillIcon}>{icon}</View>
      <Text style={[styles.pillText, { color: colors.text.primary }]}>{children}</Text>
    </View>
  );
}

// ── a segmented control: one track, the chosen segment filled ────────────────
// options: [{ key, label, hint? }]. It wraps onto a second line rather than scrolling sideways.
export function Segmented({ options, value, onChange, style, minWidth = 88, label }) {
  const { colors, isDark } = useTheme();
  const wash = useWash();
  const [shown, tap] = useTapFirst(value);
  return (
    <View style={[styles.segTrack, { backgroundColor: isDark ? 'rgba(10, 16, 21, 0.45)' : 'rgba(36, 55, 70, 0.09)' }, style]}
          accessibilityRole="radiogroup" accessibilityLabel={label}>
      {options.map((o) => {
        const on = o.key === shown;
        return (
          <Pressable
            key={String(o.key)}
            onPress={() => tap(o.key, () => onChange(o.key))}
            accessibilityRole="button"
            accessibilityLabel={o.hint || o.label}
            accessibilityState={{ selected: on }}
            style={({ hovered }) => [styles.seg, { minWidth },
              on ? { backgroundColor: colors.primary, boxShadow: '0 2px 8px rgba(0, 0, 0, 0.25)' }
                : hovered ? { backgroundColor: wash } : null]}
          >
            <Text style={[styles.segText, { color: on ? colors.onPrimary : colors.text.primary }]}>{o.label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

// ── the app's ruled section heading (a short tick, the words, a rule), at a readable size ─
export function SectionHeading({ label, right, style }) {
  const { colors } = useTheme();
  const r = colors.ruled;
  return (
    <View style={[styles.heading, style]}>
      <View style={[styles.tick, { backgroundColor: r.tick }]} />
      <Text style={[styles.headingText, { color: r.ink }]}>{label}</Text>
      <View style={[styles.rule, { backgroundColor: r.rule }]} />
      {right || null}
    </View>
  );
}

// ── the square icon tile the app's quick actions use: primary fill, icon on it ─
export function IconTile({ children, size = 48, tone }) {
  const { colors } = useTheme();
  const warn = tone === 'warn';
  return (
    <View style={[styles.tile, { width: size, height: size, backgroundColor: warn ? colors.status.warningBg : colors.primary }]}>
      {children(warn ? colors.state.attention : colors.onPrimary)}
    </View>
  );
}

export const planUiStyles = StyleSheet.create({
  hairline: { height: StyleSheet.hairlineWidth < 1 ? 1 : StyleSheet.hairlineWidth },
});

const styles = StyleSheet.create({
  grow: { flexGrow: 1, flexBasis: 130 },
  btn: { minHeight: 52, borderRadius: 14, paddingHorizontal: spacing.md, alignItems: 'center', justifyContent: 'center' },
  btnBig: { minHeight: 60, borderRadius: 16, paddingHorizontal: spacing.xl },
  btnRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: spacing.sm },
  btnIcon: { flexShrink: 0 },                      // long words beside it never squeeze the picture
  btnText: { fontSize: 17, fontWeight: '700', textAlign: 'center', flexShrink: 1, ...LONGEST_WORD },
  btnTextBig: { fontSize: 20, fontWeight: '800' },
  pill: {
    flexDirection: 'row', alignItems: 'flex-start', gap: spacing.sm, alignSelf: 'flex-start', flexShrink: 1, ...LONGEST_WORD,
    minHeight: 40, paddingHorizontal: spacing.md - 2, paddingVertical: spacing.sm, borderRadius: 12, borderWidth: 1,
  },
  pillIcon: { height: 24, justifyContent: 'center' },
  pillText: { fontSize: 16, lineHeight: 24, fontWeight: '700', flexShrink: 1, ...LONGEST_WORD },
  segTrack: { flexDirection: 'row', flexWrap: 'wrap', gap: 4, padding: 5, borderRadius: 18 },
  seg: { minHeight: 48, paddingHorizontal: spacing.md, borderRadius: 13, alignItems: 'center', justifyContent: 'center', flexGrow: 1 },
  segText: { fontSize: 16, fontWeight: '700', textAlign: 'center', ...LONGEST_WORD },
  heading: { flexDirection: 'row', alignItems: 'center', gap: 12, marginTop: spacing.lg, marginBottom: spacing.md },
  tick: { width: 28, height: 2, borderRadius: 1 },
  headingText: { fontSize: 18, fontWeight: '800', flexShrink: 1, ...LONGEST_WORD },
  rule: { flex: 1, height: 1 },
  tile: { borderRadius: 14, alignItems: 'center', justifyContent: 'center' },
});
