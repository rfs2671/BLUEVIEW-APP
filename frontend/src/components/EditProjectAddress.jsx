import React, { useRef, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import FormSheet from './FormSheet';
import GlassInput from './GlassInput';
import { PlanButton } from './PlanUI';
import { useToast } from './Toast';
import { useTheme } from '../context/ThemeContext';
import { projectsAPI } from '../utils/api';
import { cacheProject } from '../utils/projectCache';
import { CHECK_WORDS, foundWords, newAddress, startWith, toCheck } from '../utils/projectAddress';

/**
 * THE ADDRESS OF A PROJECT, CORRECTED. It is also what the project is called, so there is no other name to change. Two steps in one window: type it, look at what the city's list found for it (the building number and
 * lot that go with it), and only then save. The server puts away what it kept for the old building.
 * `children(open)`: the button that opens it; `start`: what stands in the field first (the drawings' address, or the project's).
 */
export default function EditProjectAddress({ project, start, onChanged, children }) {
  const { colors } = useTheme();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState('');
  const [found, setFound] = useState(null);
  const [busy, setBusy] = useState(false);
  const [wrong, setWrong] = useState('');
  const field = useRef(null);
  const id = project && (project.id || project._id);
  if (!id) return null;
  const now = project.address || project.location || '';
  const check = toCheck(project);
  const next = newAddress(typed, check ? '' : now);
  const view = foundWords(found);
  const why = (e, other) => (e && e.response && typeof e.response.data?.detail === 'string' && e.response.data.detail) || other;

  const lookUp = async (other) => {
    const what = typeof other === 'string' ? other : next;
    if (!what || busy) return;
    setBusy(true);
    setWrong('');
    try {
      setFound(await projectsAPI.lookUpAddress(id, what));
      setTyped(what);
    } catch (e) {
      setWrong(why(e, 'The address could not be looked up. Check the connection and try again.'));
    } finally {
      setBusy(false);
    }
  };
  const save = async (asTyped) => {
    if (!found || busy) return;
    setBusy(true);
    setWrong('');
    try {
      const saved = await projectsAPI.saveAddress(id, found.typed, asTyped ? { address: found.typed, nyc_bin: null, bbl: null } : { address: found.address, nyc_bin: found.nyc_bin, bbl: found.bbl }, asTyped);
      const p = { ...project, ...saved };
      cacheProject(p);
      onChanged(p);
      setOpen(false);
      toast.success('Address changed', p.address);
    } catch (e) {
      setFound(e && e.response && e.response.status === 409 ? null : found);
      setWrong(why(e, 'The address was not changed. Check the connection and try again.'));
    } finally {
      setBusy(false);
    }
  };
  const text = { color: colors.text.primary };
  const soft = { color: colors.text.secondary };

  return (
    <>
      {children(() => { setTyped(startWith(project, start)); setFound(null); setWrong(''); setOpen(true); })}
      <FormSheet visible={open} title="Change the address" onClose={() => setOpen(false)} initialFocusRef={field}
                 footer={view ? (
                   <View style={styles.buttons}>
                     {view.look ? <PlanButton variant="primary" title={`Look up ${view.look}`} onPress={() => lookUp(view.look)} disabled={busy} /> : null}
                     {view.mineFirst ? <PlanButton variant={view.look ? undefined : 'primary'} title={view.keep} onPress={() => save(true)} busy={busy} /> : null}
                     <PlanButton variant={view.keep || view.look ? undefined : 'primary'} title={view.button} onPress={() => save(false)} busy={busy && !view.mineFirst} disabled={busy} />
                     {view.keep && !view.mineFirst ? <PlanButton title={view.keep} onPress={() => save(true)} disabled={busy} /> : null}
                     <PlanButton title="Go back" onPress={() => { setFound(null); setWrong(''); }} disabled={busy} />
                   </View>
                 ) : <PlanButton variant="primary" title="Look it up" onPress={lookUp} busy={busy} disabled={!next} />}>
        {view ? (
          <View style={styles.found} accessibilityLiveRegion="polite">
            <Text style={[styles.title, text]}>{view.title}</Text>
            {view.warn ? <Text style={[styles.warn, { color: colors.text.primary, borderLeftColor: colors.status.warning }]}>{view.warn}</Text> : null}
            {view.rows.map(([name, was, is]) => (
              <View key={name}>
                <Text style={[styles.note, soft]}>{name}</Text>
                <Text style={[styles.value, text]}>{is}</Text>
                {was !== is ? <Text style={[styles.note, soft]}>{`Now: ${was}`}</Text> : null}
              </View>
            ))}
            <Text style={[styles.note, soft]}>{view.note}</Text>
          </View>
        ) : (
          <>
            {check ? <Text style={[styles.warn, { color: colors.text.primary, borderLeftColor: colors.status.warning }]}>{CHECK_WORDS}</Text> : null}
            <GlassInput ref={field} value={typed} onChangeText={setTyped} placeholder="Number, street, borough" accessibilityLabel="Address" onSubmitEditing={lookUp} maxLength={200} />
            <Text style={[styles.note, soft]}>The project is called by its address, so its name changes too. Write the borough, for example Bronx. You see what the city has for it before it is saved.</Text>
          </>
        )}
        {wrong ? <Text style={[styles.note, { color: colors.status.error }]} accessibilityLiveRegion="polite">{wrong}</Text> : null}
      </FormSheet>
    </>
  );
}

const styles = StyleSheet.create({
  buttons: { gap: 10 },
  found: { gap: 12 },
  title: { fontSize: 20, lineHeight: 27, fontWeight: '800' },
  warn: { fontSize: 17, lineHeight: 25, borderLeftWidth: 4, paddingLeft: 12 },
  value: { fontSize: 18, lineHeight: 25, fontWeight: '700' },
  note: { fontSize: 16, lineHeight: 23, marginTop: 2 },
});
