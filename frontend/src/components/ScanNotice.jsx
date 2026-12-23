import React, { useEffect, useState } from 'react';
import { View, StyleSheet } from 'react-native';
import Text from './PlanText';
import { planToolsAPI } from '../utils/api';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { scanNotice } from '../utils/planWords';
import { PlanButton } from './PlanUI';

// Says, up front, how many pages the app could not read the text on. Silent when all were read, and when it cannot ask.
// `version` changes when the file list does, so it is asked again after an upload.
export default function ScanNotice({ projectId, version, style }) {
  const { colors } = useTheme();
  const [notice, setNotice] = useState(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    let live = true;
    setNotice(null);
    setOpen(false);
    if (projectId) planToolsAPI.scanCheck(projectId).then((r) => { if (live) setNotice(scanNotice(r)); }).catch(() => {});
    return () => { live = false; };
  }, [projectId, version]);
  if (!notice) return null;
  return (
    <View accessibilityRole="alert" style={[styles.box, { backgroundColor: colors.status.warningBg }, style]}>
      <Text style={[styles.text, { color: colors.text.primary }]}>{notice.words}</Text>
      {notice.ask ? <Text style={[styles.text, { color: colors.text.primary }]}>{notice.ask}</Text> : null}
      {notice.rows.length ? (
        <PlanButton variant="plain" title={open ? 'Hide the pages' : 'Show which pages'} onPress={() => setOpen((v) => !v)} />
      ) : null}
      {open ? notice.rows.map((row) => (
        <Text key={row.file} style={[styles.list, { color: colors.text.primary }]}>{`${row.file}: ${row.words}`}</Text>
      )) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { borderRadius: 14, paddingHorizontal: spacing.md, paddingVertical: spacing.sm, marginBottom: spacing.md },
  text: { fontSize: 16, lineHeight: 23, fontWeight: '700' },
  list: { fontSize: 15, lineHeight: 22, marginBottom: spacing.xs },
});
