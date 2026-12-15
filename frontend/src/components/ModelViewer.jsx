import React, { useState } from 'react';
import { View, Text, StyleSheet } from 'react-native';
import * as FileSystem from 'expo-file-system/legacy';
import * as Sharing from 'expo-sharing';
import { Monitor } from 'lucide-react-native';
import GlassButton from './GlassButton';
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
 * Same props as the web component so the screen does not branch; only `url`
 * and `fileName` are used here.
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
      await Sharing.shareAsync(uri, { mimeType: 'model/gltf-binary', dialogTitle: 'Share the 3D model' });
      setState('idle');
    } catch (_e) {
      setState('failed');
    }
  };

  return (
    <View style={[styles.box, { borderColor: colors.glass.border }]}>
      <Monitor size={28} color={colors.text.secondary} />
      <Text style={[styles.title, { color: colors.text.primary }]}>Open on a computer</Text>
      <Text style={[styles.body, { color: colors.text.secondary }]}>
        The 3D model opens in a web browser on a computer, signed in to the same account. This
        app cannot draw it on a phone. You can share the model file to open it elsewhere.
      </Text>
      <GlassButton title={state === 'busy' ? 'Preparing the file...' : 'Share the model file'}
        onPress={share} disabled={state === 'busy'} />
      {state === 'failed' ? (
        <Text style={[styles.body, { color: colors.status.error }]}>The file could not be shared. Try again.</Text>
      ) : null}
      {state === 'unavailable' ? (
        <Text style={[styles.body, { color: colors.text.secondary }]}>The model file is not available yet.</Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    borderWidth: 1, borderRadius: borderRadius.lg, padding: spacing.lg, alignItems: 'center',
    gap: spacing.sm,
  },
  title: { fontSize: 16, fontWeight: '700' },
  body: { fontSize: 14, lineHeight: 20, textAlign: 'center' },
});
