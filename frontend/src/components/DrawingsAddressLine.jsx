import React, { useEffect, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { PlanButton } from './PlanUI';
import EditProjectAddress from './EditProjectAddress';
import { useTheme } from '../context/ThemeContext';
import { projectsAPI } from '../utils/api';
import { drawingsSay } from '../utils/projectAddress';

/** One quiet line when the drawings clearly print another address than the project's, and the way to correct it. It never changes anything itself. */
export default function DrawingsAddressLine({ project, onChanged }) {
  const { colors } = useTheme();
  const [got, setGot] = useState(null);
  const id = project && (project.id || project._id);
  const now = project && project.address;
  useEffect(() => {
    if (!id) return undefined;
    let on = true;
    setGot(null);
    projectsAPI.drawingsAddress(id).then((d) => { if (on) setGot(d); }, () => {});      // not known: nothing is said
    return () => { on = false; };
  }, [id, now]);
  const line = drawingsSay(got);
  if (!line) return null;
  return (
    <View style={styles.box}>
      <Text style={[styles.words, { color: colors.text.secondary }]}>{line}</Text>
      {got.may_edit ? (
        <EditProjectAddress project={project} start={got.drawings} onChanged={onChanged}>
          {(open) => <PlanButton variant="plain" title="Change the address" onPress={open} />}
        </EditProjectAddress>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { marginBottom: 12, alignItems: 'flex-start' },
  words: { fontSize: 16, lineHeight: 24 },
});
