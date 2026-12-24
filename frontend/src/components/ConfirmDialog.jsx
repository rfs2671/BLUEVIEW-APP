import React from 'react';
import { Modal, View, Text, ScrollView, Pressable, StyleSheet, Platform, useWindowDimensions } from 'react-native';
import { AlertTriangle } from 'lucide-react-native';
import { useTheme } from '../context/ThemeContext';
import { spacing, borderRadius, typography } from '../styles/theme';
import { semantic, withAlpha } from '../styles/semanticColors';

/**
 * Themed confirm dialog for destructive actions. It never grows past the screen: the words scroll, the two buttons
 * stay below them, and a long word breaks.
 *
 * Props:
 *   visible          — bool, whether the dialog is showing
 *   title            — header text (e.g. "Delete file?")
 *   message          — body text describing what will happen
 *   details          — optional bullet list of specific consequences (array of strings)
 *   confirmLabel     — text on the destructive button (default "Delete")
 *   cancelLabel      — text on the cancel button (default "Cancel")
 *   destructive      — bool, renders the confirm button in red (default true)
 *   onConfirm        — () => void
 *   onCancel         — () => void
 */
export default function ConfirmDialog({
  visible,
  title = 'Are you sure?',
  message = '',
  details = [],
  confirmLabel = 'Delete',
  cancelLabel = 'Cancel',
  destructive = true,
  onConfirm,
  onCancel,
}) {
  const { colors, isDark } = useTheme();
  // On a phone the two buttons stack (the main one on top), so neither label is squeezed or sticks out of the card.
  const { width, height } = useWindowDimensions();
  const stacked = width < STACK_BELOW;

  return (
    <Modal
      visible={visible}
      transparent
      animationType="fade"
      onRequestClose={onCancel}
    >
      <View style={styles.backdrop}>
        <View style={[styles.card, { maxHeight: height - 2 * EDGE, backgroundColor: isDark ? '#0f172a' : '#ffffff', borderColor: isDark ? '#1e293b' : '#e2e8f0' }]}>
          <ScrollView style={styles.words}>
          <View style={styles.header}>
            <View style={[styles.iconWrap, { backgroundColor: destructive ? semantic.criticalBg : withAlpha(colors.primary, 0.15) }]}>
              <AlertTriangle size={22} strokeWidth={2} color={destructive ? semantic.critical : colors.primary} />
            </View>
            <Text style={[styles.title, { color: colors.text.primary }]}>{title}</Text>
          </View>

          {!!message && (
            <Text style={[styles.message, { color: colors.text.secondary }]}>{message}</Text>
          )}

          {details && details.length > 0 && (
            <View style={styles.details}>
              {details.map((line, i) => (
                <View key={i} style={styles.detailRow}>
                  <Text style={[styles.detailBullet, { color: destructive ? semantic.criticalText : colors.primary }]}>•</Text>
                  <Text style={[styles.detailText, { color: colors.text.secondary }]}>{line}</Text>
                </View>
              ))}
            </View>
          )}
          </ScrollView>

          <View style={[styles.actions, stacked && styles.actionsStacked]}>
            <Pressable
              onPress={onCancel}
              style={({ pressed }) => [
                styles.btn,
                stacked && styles.btnStacked,
                styles.btnCancel,
                { borderColor: isDark ? '#334155' : '#cbd5e1', opacity: pressed ? 0.7 : 1 },
              ]}
            >
              <Text style={[styles.btnCancelText, { color: colors.text.primary }]}>{cancelLabel}</Text>
            </Pressable>
            <Pressable
              onPress={onConfirm}
              style={({ pressed }) => [
                styles.btn,
                stacked && styles.btnStacked,
                styles.btnConfirm,
                { backgroundColor: destructive ? semantic.criticalFill : colors.primary, opacity: pressed ? 0.85 : 1 },
              ]}
            >
              <Text style={[styles.btnConfirmText, !destructive && { color: colors.onPrimary }]}>{confirmLabel}</Text>
            </Pressable>
          </View>
        </View>
      </View>
    </Modal>
  );
}

// Narrower than this (in points), the dialog's two buttons stack.
const STACK_BELOW = 520;
const EDGE = spacing.lg;
// A word longer than its line breaks instead of running out of the box (a phone does this by itself).
const breaks = Platform.select({ web: { overflowWrap: 'anywhere', wordBreak: 'break-word' }, default: {} });

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: withAlpha('#020617', 0.65),
    alignItems: 'center',
    justifyContent: 'center',
    padding: EDGE,
  },
  card: {
    width: '100%',
    maxWidth: 440,
    borderRadius: borderRadius.lg,
    borderWidth: 1,
    padding: spacing.xl,
    ...Platform.select({
      web: { boxShadow: '0 20px 40px rgba(0,0,0,0.45)' },
      default: { elevation: 12, shadowColor: '#000', shadowOpacity: 0.4, shadowRadius: 16, shadowOffset: { width: 0, height: 8 } },
    }),
  },
  words: {
    flexGrow: 0,
    flexShrink: 1,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    marginBottom: spacing.md,
  },
  iconWrap: {
    width: 40, height: 40, borderRadius: 20,
    alignItems: 'center', justifyContent: 'center',
    marginRight: spacing.md,
  },
  title: {
    fontSize: 18,
    fontWeight: '700',
    flex: 1,
    minWidth: 0,
    ...breaks,
  },
  message: {
    fontSize: 14,
    lineHeight: 20,
    ...breaks,
    marginBottom: spacing.md,
  },
  details: {
    marginBottom: spacing.md,
    paddingLeft: spacing.xs,
  },
  detailRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    marginBottom: 4,
  },
  detailBullet: {
    fontSize: 16,
    lineHeight: 20,
    marginRight: 8,
    fontWeight: '700',
  },
  detailText: {
    flex: 1,
    minWidth: 0,
    ...breaks,
    fontSize: 13,
    lineHeight: 19,
  },
  actions: {
    flexDirection: 'row',
    justifyContent: 'flex-end',
    alignItems: 'stretch',
    gap: spacing.sm,
    marginTop: spacing.sm,
    flexShrink: 0,
  },
  actionsStacked: {
    flexDirection: 'column-reverse',
    justifyContent: 'flex-start',
  },
  btnStacked: {
    flexGrow: 0,
    flexBasis: 'auto',
    width: '100%',
  },
  btn: {
    paddingHorizontal: spacing.lg,
    paddingVertical: spacing.sm + 2,
    borderRadius: borderRadius.md,
    flexGrow: 1,
    flexShrink: 1,
    flexBasis: 0,
    minWidth: 0,
    minHeight: 44,
    alignItems: 'center',
    justifyContent: 'center',
  },
  btnCancel: {
    backgroundColor: 'transparent',
    borderWidth: 1,
  },
  btnCancelText: {
    textAlign: 'center',
    fontSize: 14,
    fontWeight: '600',
  },
  btnConfirm: {},
  btnConfirmText: {
    textAlign: 'center',
    maxWidth: '100%',
    ...breaks,
    color: '#ffffff',
    fontSize: 14,
    fontWeight: '700',
  },
});
