import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { View, StyleSheet, ActivityIndicator, BackHandler, Linking } from 'react-native';
import { WebView } from 'react-native-webview';
import { Box } from 'lucide-react-native';
import Text from './PlanText';
import { getStoredUser, getToken } from '../utils/api';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { PlanButton, IconTile, useWash } from './PlanUI';
import { NEEDS_SIGN_IN, WALKING, WEB_ORIGIN, buildingUrl, isOurs, isSignIn, startScript } from '../utils/buildingInApp';

/**
 * THE 3D BUILDING IN THE PHONE APP. A phone draws it in the web view the app already ships for its drawings: the page is LeveLog's
 * own Takeoff & Model screen with nothing but the building on it (`?only=3d`), so the phone has the same floors, walk and buttons as
 * the laptop, and it reaches phones over the air.
 *
 * The sign-in is handed to the page in memory before it starts (startScript): never in an address, and never kept by the page. Only
 * LeveLog's own address may open in here; anything else opens in the phone's browser.
 *
 * NEVER A DEAD END: when the page does not come up within SLOW_MS, or fails, it says so, with "Try again" and the browser.
 */
const SLOW_MS = 30000;

export default function ModelViewer({ projectId, set, level }) {
  const { colors, isDark } = useTheme();
  const wash = useWash();
  const [who, setWho] = useState(null);               // { token, user }, once read
  const [state, setState] = useState('opening');      // opening | up | failed | signedout
  const [turn, setTurn] = useState(0);
  const up = useRef(false);
  const web = useRef(null);
  const [walking, setWalking] = useState(false);      // somebody is inside the building
  // The phone's Back leaves the walk first; the building's own page is closed by the next one (plan-tools.jsx). Asked last, answered first.
  useEffect(() => {
    if (!walking) return undefined;
    const sub = BackHandler.addEventListener('hardwareBackPress', () => { if (!web.current) return false; web.current.goBack(); return true; });
    return () => sub.remove();
  }, [walking]);
  useEffect(() => {
    let live = true;
    up.current = false;
    setWalking(false);
    setState('opening');
    Promise.all([getToken(), getStoredUser()]).then(([token, user]) => {
      if (!live) return;
      if (token && user) setWho({ token, user });
      else { setWho(null); setState('signedout'); }
    });
    const t = setTimeout(() => { if (live && !up.current) setState('failed'); }, SLOW_MS);
    return () => { live = false; clearTimeout(t); };
  }, [turn]);

  // The floor it opens on; after that the floor buttons in the page are the person's own.
  const url = useMemo(() => buildingUrl(projectId, { set, level }), [projectId, set, level]);
  const before = useMemo(() => (who ? startScript({ ...who, dark: isDark }) : ''), [who, isDark]);
  const fail = useCallback(() => { setWalking(false); setState('failed'); }, []);
  const onMessage = useCallback((e) => {
    let m = null;
    try { m = JSON.parse(e.nativeEvent.data); } catch (_e) { return; }
    if (!m || !isOurs(e.nativeEvent.url)) return;
    if (m.type === 'building-page') { up.current = true; setState('up'); }
    if (m.type === WALKING) setWalking(!!m.on);
    if (m.type === NEEDS_SIGN_IN && web.current) web.current.injectJavaScript(before);      // startScript looks at the address itself
  }, [before]);
  const may = useCallback((r) => {
    if (r.isTopFrame === false || isOurs(r.url)) return true;
    if (/^https?:/i.test(r.url)) Linking.openURL(r.url).catch(() => {});
    return false;
  }, []);
  const onNav = useCallback((n) => { if (isSignIn(n.url)) setState('signedout'); }, []);

  if (state === 'failed' || state === 'signedout') {
    const out = state === 'signedout';
    return (
      <View style={[styles.box, { backgroundColor: wash }]}>
        <IconTile size={56}>{(c) => <Box size={28} color={c} />}</IconTile>
        <Text style={[styles.title, { color: colors.text.primary }]}>
          {out ? 'Please sign in again' : 'The 3D building did not open'}
        </Text>
        <Text style={[styles.body, { color: colors.text.secondary }]}>
          {out ? 'Sign out in Settings and sign in again. Then open the building.' : 'Check the internet and try again. Or open it in the phone\'s browser.'}
        </Text>
        <PlanButton big variant="primary" title="Try again" onPress={() => setTurn((n) => n + 1)} style={styles.btn} />
        <PlanButton big title="Open in the browser" onPress={() => Linking.openURL(`${WEB_ORIGIN}/projects/${projectId}/plan-tools`).catch(() => {})} style={styles.btn} />
      </View>
    );
  }
  return (
    <View style={styles.fill}>
      {who ? (
        <WebView
          key={turn}
          ref={web}
          source={{ uri: url }}
          originWhitelist={['https://*', 'http://*', 'about:*', 'blob:*', 'data:*']}
          injectedJavaScriptBeforeContentLoaded={before}
          onMessage={onMessage}
          onShouldStartLoadWithRequest={may}
          onNavigationStateChange={onNav}
          javaScriptEnabled
          domStorageEnabled
          allowsBackForwardNavigationGestures={false}
          setSupportMultipleWindows={false}
          bounces={false}
          overScrollMode="never"
          androidLayerType="hardware"
          style={styles.clear}
          containerStyle={styles.fill}
          onError={fail}
          onRenderProcessGone={fail}
          onContentProcessDidTerminate={fail}
        />
      ) : null}
      {state === 'opening' ? (
        <View style={[StyleSheet.absoluteFill, styles.wait, { backgroundColor: colors.background.start }]}>
          <ActivityIndicator size="large" color={colors.primary} />
          <Text style={[styles.title, { color: colors.text.primary }]}>Opening the 3D building...</Text>
          <Text style={[styles.body, { color: colors.text.secondary }]}>The first time takes a little longer.</Text>
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  clear: { flex: 1, backgroundColor: 'transparent' },
  wait: { alignItems: 'center', justifyContent: 'center', gap: spacing.md, padding: spacing.lg },
  box: { margin: spacing.lg, borderRadius: 18, padding: spacing.lg, alignItems: 'center', gap: spacing.md },
  title: { fontSize: 20, lineHeight: 26, fontWeight: '800', textAlign: 'center' },
  body: { fontSize: 17, lineHeight: 25, textAlign: 'center' },
  btn: { alignSelf: 'stretch' },
});
