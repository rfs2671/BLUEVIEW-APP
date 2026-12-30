import React, { useEffect, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { PlanButton } from './PlanUI';
import EditProjectAddress from './EditProjectAddress';
import { useTheme } from '../context/ThemeContext';
import { projectsAPI } from '../utils/api';
import { drawingsSay } from '../utils/projectAddress';

/** One quiet line when the drawings clearly print another address than the project's, and the two ways to settle it: correct the address, or say that
 *  both are one building (a corner has two addresses). It never changes the address itself. */
export default function DrawingsAddressLine({ project, onChanged }) {
  const { colors } = useTheme();
  const [got, setGot] = useState(null);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  const id = project && (project.id || project._id);
  const now = project && project.address;
  useEffect(() => {
    if (!id) return undefined;
    let on = true;
    setGot(null);
    setFailed(false);
    projectsAPI.drawingsAddress(id).then((d) => { if (on) setGot(d); }, () => {});      // not known: nothing is said
    return () => { on = false; };
  }, [id, now]);
  const line = drawingsSay(got);
  if (!line) return null;
  const same = async () => {
    setSaving(true);
    setFailed(false);
    try {
      await projectsAPI.sameBuilding(id, got);
      setGot(null);
    } catch (e) {
      setFailed(true);
    } finally {
      setSaving(false);
    }
  };
  return (
    <View style={styles.box}>
      <Text style={[styles.words, { color: colors.text.secondary }]}>{line}</Text>
      {got.may_edit ? (
        <View style={styles.ways}>
          <EditProjectAddress project={project} start={got.drawings} onChanged={onChanged}>
            {(open) => <PlanButton title="Change the address" onPress={open} />}
          </EditProjectAddress>
          <PlanButton title="Same building" hint="Same building. Keep the address." busy={saving} onPress={same} />
        </View>
      ) : null}
      {failed ? <Text style={[styles.words, { color: colors.text.primary }]}>That was not saved. Please try again.</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { marginBottom: 12, alignItems: 'flex-start' },
  ways: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 8 },
  words: { fontSize: 16, lineHeight: 24 },
});
