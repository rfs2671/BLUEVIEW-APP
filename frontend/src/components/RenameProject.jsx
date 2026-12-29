import React, { useRef, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { MapPin, Pencil } from 'lucide-react-native';
import EditProjectAddress from './EditProjectAddress';
import FormSheet from './FormSheet';
import GlassInput from './GlassInput';
import GlassButton from './GlassButton';
import { useToast } from './Toast';
import { useTheme } from '../context/ThemeContext';
import { projectsAPI } from '../utils/api';
import { cacheProject } from '../utils/projectCache';
import { newProjectName } from '../utils/projectName';

/**
 * A PROJECT TYPED IN UNDER THE WRONG NAME gets its right one here, beside the name on the project's page.
 * Only the name is sent (the address has a window of its own: EditProjectAddress). The building's levels are saved by a window of their own because that save works the job's class
 * out again, and a new name must never do that. The address stays: the city's records are found by it.
 */
export default function RenameProject({ project, onRenamed }) {
  const { colors } = useTheme();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState('');
  const [saving, setSaving] = useState(false);
  const field = useRef(null);
  const id = project && (project.id || project._id);
  if (!id) return null;
  const next = newProjectName(name, project.name);

  const save = async () => {
    if (!next || saving) return;
    setSaving(true);
    try {
      const saved = await projectsAPI.update(id, { name: next });
      const now = { ...project, ...(saved || {}), name: (saved && saved.name) || next };
      cacheProject(now);
      onRenamed(now);
      setOpen(false);
      toast.success('Name changed', now.name);
    } catch (e) {
      toast.error('The name was not changed', (e && e.response && typeof e.response.data?.detail === 'string' && e.response.data.detail)
        || 'Check the connection and try again.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <View style={styles.row}>
      <Pressable onPress={() => { setName(project.name || ''); setOpen(true); }} accessibilityRole="button" accessibilityLabel="Change the project name"
                 style={({ pressed }) => [styles.tap, { borderColor: colors.border.subtle }, pressed && styles.pressed]}>
        <Pencil size={16} strokeWidth={2} color={colors.text.secondary} />
        <Text style={[styles.word, { color: colors.text.secondary }]}>Rename</Text>
      </Pressable>
      <EditProjectAddress project={project} onChanged={onRenamed}>
        {(openAddress) => (
          <Pressable onPress={openAddress} accessibilityRole="button" accessibilityLabel="Change the address"
                     style={({ pressed }) => [styles.tap, { borderColor: colors.border.subtle }, pressed && styles.pressed]}>
            <MapPin size={16} strokeWidth={2} color={colors.text.secondary} />
            <Text style={[styles.word, { color: colors.text.secondary }]}>Address</Text>
          </Pressable>
        )}
      </EditProjectAddress>
      <FormSheet visible={open} title="Change the project name" onClose={() => setOpen(false)} initialFocusRef={field}
                 footer={<GlassButton title="Save the name" onPress={save} loading={saving} disabled={!next} />}>
        <GlassInput ref={field} value={name} onChangeText={setName} placeholder="Project name" accessibilityLabel="Project name" onSubmitEditing={save} maxLength={120} />
        <Text style={[styles.note, { color: colors.text.secondary }]}>
          {`Only the name changes. The address stays ${project.address || project.location || 'as it is'}.`}
        </Text>
      </FormSheet>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  tap: { flexDirection: 'row', alignItems: 'center', gap: 6, minHeight: 44, paddingHorizontal: 12, borderWidth: 1, borderRadius: 12, alignSelf: 'flex-start' },
  word: { fontSize: 15, fontWeight: '600' },
  pressed: { opacity: 0.6 },
  note: { fontSize: 15, lineHeight: 22, marginTop: 12 },
});
