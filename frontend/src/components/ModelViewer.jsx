import React, { useState } from 'react';
import { View, Text, Pressable, StyleSheet } from 'react-native';
import * as FileSystem from 'expo-file-system/legacy';
import * as Sharing from 'expo-sharing';
import { Monitor } from 'lucide-react-native';
import apiClient, { getToken } from '../utils/api';
import { useTheme } from '../context/ThemeContext';
import { spacing, borderRadius } from '../styles/theme';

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
  const [state, setState] = useState('idle');     // idle | busy | failed | unavailable

  const share = async () => {
    setState('busy');
    try {
      const token = await getToken();
      const base = apiClient.defaults.baseURL || '';
      const name = (fileName || 'model.glb').replace(/[^A-Za-z0-9._-]+/g, '_');
      const target = `${FileSystem.cacheDirectory}${name}`;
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
    <View style={[styles.box, { borderColor: colors.glass.border }]}>
      <Monitor size={32} color={colors.text.secondary} />
      <Text style={[styles.title, { color: colors.text.primary }]}>The 3D building opens in a web browser</Text>
      <Text style={[styles.body, { color: colors.text.secondary }]}>
        This app cannot show it yet. Open LeveLog in Chrome or Safari to take the tour, turn the building and look at each floor.
        Or send yourself the 3D file.
      </Text>
      <Pressable onPress={share} disabled={state === 'busy'} accessibilityRole="button"
        accessibilityState={{ disabled: state === 'busy' }}
        style={[styles.btn, { borderColor: colors.primary, backgroundColor: colors.chip, opacity: state === 'busy' ? 0.6 : 1 }]}>
        <Text style={[styles.btnText, { color: colors.text.primary }]}>
          {state === 'busy' ? 'Getting the file...' : 'Send the 3D file'}
        </Text>
      </Pressable>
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
  box: {
    borderWidth: 1, borderRadius: borderRadius.lg, padding: spacing.lg, alignItems: 'center',
    gap: spacing.sm,
  },
  title: { fontSize: 18, fontWeight: '700', textAlign: 'center' },
  body: { fontSize: 16, lineHeight: 23, textAlign: 'center' },
  btn: {
    minHeight: 52, minWidth: 220, paddingHorizontal: spacing.lg, borderRadius: 14, borderWidth: 2,
    alignItems: 'center', justifyContent: 'center',
  },
  btnText: { fontSize: 16, fontWeight: '700', textAlign: 'center' },
});
