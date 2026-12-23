import React, { useEffect, useState } from 'react';
import { View, StyleSheet } from 'react-native';
import Text from './PlanText';
import { planToolsAPI } from '../utils/api';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { SCANS_LINE } from '../utils/planWords';

// Says, up front, that the uploaded drawings are scans. Silent for everything else, and when it cannot ask.
// `version` changes when the file list does, so it is asked again after an upload.
export default function ScanNotice({ projectId, version, style }) {
  const { colors } = useTheme();
  const [scans, setScans] = useState(false);
  useEffect(() => {
    let live = true;
    setScans(false);
    if (projectId) planToolsAPI.scanCheck(projectId).then((r) => { if (live) setScans(!!(r && r.scans)); }).catch(() => {});
    return () => { live = false; };
  }, [projectId, version]);
  if (!scans) return null;
  return (
    <View accessibilityRole="alert" style={[styles.box, { backgroundColor: colors.status.warningBg }, style]}>
      <Text style={[styles.text, { color: colors.text.primary }]}>{SCANS_LINE}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  box: { borderRadius: 14, paddingHorizontal: spacing.md, paddingVertical: spacing.sm, marginBottom: spacing.md },
  text: { fontSize: 16, lineHeight: 23, fontWeight: '700' },
});
