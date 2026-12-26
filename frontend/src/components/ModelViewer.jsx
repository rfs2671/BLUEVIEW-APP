import React, { useState } from 'react';
import { View, StyleSheet } from 'react-native';
import Text from './PlanText';
import * as FileSystem from 'expo-file-system/legacy';
import * as Sharing from 'expo-sharing';
import { Monitor } from 'lucide-react-native';
import apiClient, { getToken } from '../utils/api';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { PlanButton, IconTile, useWash } from './PlanUI';

/**
 * THE 3D MODEL, ON A PHONE OR TABLET APP: NOT DRAWN HERE.
 *
 * Drawing a model on the device needs a GL surface (expo-gl) and that is a
 * native module: it cannot arrive over the air, and this change does not touch
 * the binary. So the phone says so, plainly, and offers the file to open
 * somewhere that can (the share sheet: mail it, AirDrop it, save it to Files).
 * The web version (ModelViewer.web.jsx) has the full viewer.
 *
 * The web version has the "Take the tour" button (a guided look at each floor); this one says where to find it.
 *
 * Same props as the web component so the screen does not branch; only `url`
 * and `fileName` are used here (the rest, such as `refused` and `onLevelChange`, are ignored).
 *
 * NEVER A DEAD END: one plain sentence saying what is not available, one
 * sentence saying where it IS available (the same app in a web browser, on any
 * phone, tablet or computer), and one big button that sends the file.
 */
export default function ModelViewer({ url, fileName }) {
  const { colors } = useTheme();
  const wash = useWash();
  const [state, setState] = useState('idle');     // idle | busy | failed | unavailable

  const share = async () => {
    setState('busy');
    try {
      const token = await getToken();
      const base = apiClient.defaults.baseURL || '';
      const name = fileName || 'model.glb';              // already a safe file name (planWords.downloadName)
      const target = `${FileSystem.cacheDirectory}${encodeURIComponent(name)}`;
      const { uri, status } = await FileSystem.downloadAsync(`${base}${url}`, target,
        { headers: { Authorization: `Bearer ${token}` } });
      if (status === 404) { setState('unavailable'); return; }
      if (status !== 200) { setState('failed'); return; }
      if (!(await Sharing.isAvailableAsync())) { setState('failed'); return; }
      await Sharing.shareAsync(uri, { mimeType: 'model/gltf-binary', dialogTitle: 'Send the 3D file' });
      setState('idle');
    } catch (_e) {
      setState('failed');
    }
  };

  return (
    <View style={[styles.box, { backgroundColor: wash }]}>
      <IconTile size={56}>{(c) => <Monitor size={28} color={c} />}</IconTile>
      <Text style={[styles.title, { color: colors.text.primary }]}>The 3D building opens in a web browser</Text>
      <Text style={[styles.body, { color: colors.text.secondary }]}>
        This app cannot show it yet. Open LeveLog in Chrome or Safari to take the tour, turn the building and look at each floor.
        Or send yourself the 3D file.
      </Text>
      <PlanButton variant="primary" big title={state === 'busy' ? 'Getting the file...' : 'Send the 3D file'}
                  onPress={share} disabled={state === 'busy'} style={styles.btn} />
      {state === 'failed' ? (
        <Text style={[styles.body, { color: colors.status.error }]}>The file did not send. Check the internet and tap the button again.</Text>
      ) : null}
      {state === 'unavailable' ? (
        <Text style={[styles.body, { color: colors.text.secondary }]}>The 3D building is not ready yet.</Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { borderRadius: 18, padding: spacing.lg, alignItems: 'center', gap: spacing.md },
  title: { fontSize: 20, fontWeight: '800', textAlign: 'center' },
  body: { fontSize: 16, lineHeight: 23, textAlign: 'center' },
  btn: { minHeight: 52, minWidth: 220 },
});
