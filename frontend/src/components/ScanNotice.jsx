import React, { useEffect, useState } from 'react';
import { View, StyleSheet } from 'react-native';
import Text from './PlanText';
import { planToolsAPI } from '../utils/api';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { scanNotice } from '../utils/planWords';
import { PlanButton } from './PlanUI';

// Says, up front, which pages have no text of their own. Silent when all have, and when it cannot ask.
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
      {notice.lines.map((line) => (
        <Text key={line.words} style={[styles.text, { color: colors.text.primary }]}>{line.words}</Text>
      ))}
      {notice.ask ? <Text style={[styles.text, { color: colors.text.primary }]}>{notice.ask}</Text> : null}
      {notice.lines.some((line) => line.rows.length) ? (
        <PlanButton variant="plain" title={open ? 'Hide the pages' : 'Show which pages'} onPress={() => setOpen((v) => !v)} />
      ) : null}
      {open ? notice.lines.filter((line) => line.rows.length).map((line) => (
        <View key={line.words}>
          {notice.lines.length > 1 ? <Text style={[styles.list, styles.head, { color: colors.text.primary }]}>{line.words.split('.')[0]}</Text> : null}
          {line.rows.map((row) => (
            <Text key={row.file} style={[styles.list, { color: colors.text.primary }]}>{`${row.file}: ${row.words}`}</Text>
          ))}
        </View>
      )) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { borderRadius: 14, paddingHorizontal: spacing.md, paddingVertical: spacing.sm, marginBottom: spacing.md },
  text: { fontSize: 16, lineHeight: 23, fontWeight: '700' },
  list: { fontSize: 15, lineHeight: 22, marginBottom: spacing.xs },
  head: { fontWeight: '700' },
});
