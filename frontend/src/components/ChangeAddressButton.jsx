import React from 'react';
import { Pressable, StyleSheet, Text } from 'react-native';
import { MapPin } from 'lucide-react-native';
import EditProjectAddress from './EditProjectAddress';
import { useTheme } from '../context/ThemeContext';

/** Beside the title of a project's page. A project is called by its address: this is the one thing to change when either is wrong. */
export default function ChangeAddressButton({ project, onChanged }) {
  const { colors } = useTheme();
  return (
    <EditProjectAddress project={project} onChanged={onChanged}>
      {(open) => (
        <Pressable onPress={open} accessibilityRole="button" accessibilityLabel="Change the address"
                   style={({ pressed }) => [styles.tap, { borderColor: colors.border.subtle }, pressed && styles.pressed]}>
          <MapPin size={16} strokeWidth={2} color={colors.text.secondary} />
          <Text style={[styles.word, { color: colors.text.secondary }]}>Change address</Text>
        </Pressable>
      )}
    </EditProjectAddress>
  );
}

const styles = StyleSheet.create({
  tap: { flexDirection: 'row', alignItems: 'center', gap: 6, minHeight: 44, paddingHorizontal: 12, borderWidth: 1, borderRadius: 12, alignSelf: 'flex-start' },
  word: { fontSize: 15, fontWeight: '600' },
  pressed: { opacity: 0.6 },
});
