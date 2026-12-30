import React from 'react';
import { Pressable, StyleSheet, Text } from 'react-native';
import { MapPin } from 'lucide-react-native';
import EditProjectAddress from './EditProjectAddress';
import { useTheme } from '../context/ThemeContext';
import { toCheck } from '../utils/projectAddress';

/** Beside the title of a project's page. A project is called by its address: this is the one thing to change when either is wrong. */
export default function ChangeAddressButton({ project, onChanged }) {
  const { colors } = useTheme();
  const check = toCheck(project);
  const color = check ? colors.text.primary : colors.text.secondary;
  return (
    <EditProjectAddress project={project} onChanged={onChanged}>
      {(open) => (
        <Pressable onPress={open} accessibilityRole="button" accessibilityLabel={check ? 'Check the address. The job has no building number yet' : 'Change the address'}
                   style={({ pressed }) => [styles.tap, { borderColor: check ? colors.status.warning : colors.border.subtle }, pressed && styles.pressed]}>
          <MapPin size={16} strokeWidth={2} color={check ? colors.status.warning : color} />
          <Text style={[styles.word, { color }]}>{check ? 'Check the address' : 'Change address'}</Text>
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
