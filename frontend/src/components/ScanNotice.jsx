import React, { useEffect, useState } from 'react';
import { View, StyleSheet } from 'react-native';
import Text from './PlanText';
import { planToolsAPI } from '../utils/api';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { scanNotice } from '../utils/planWords';
import { PlanButton } from './PlanUI';

// Says, up front, which files and pages have no text of their own. Silent when all have, and when it cannot ask.
// `version` changes when the file list does, so it is asked again after an upload.
export default function ScanNotice({ projectId, version, style }) {
  const { colors } = useTheme();
  const [notice, setNotice] = useState(null);
  const [open, setOpen] = useState({});
  useEffect(() => {
    let live = true;
    setNotice(null);
    setOpen({});
    if (projectId) planToolsAPI.scanCheck(projectId).then((r) => { if (live) setNotice(scanNotice(r)); }).catch(() => {});
    return () => { live = false; };
  }, [projectId, version]);
  if (!notice) return null;
  return (
    <View accessibilityRole="alert" style={[styles.box, { backgroundColor: colors.status.warningBg }, style]}>
      {notice.lines.map((line, at) => (
        <View key={line.words} style={styles.line}>
          <Text style={[styles.text, { color: colors.text.primary }]}>{line.words}</Text>
          {line.more ? (
            <PlanButton variant="plain" title={open[at] ? line.more.hide : line.more.show} onPress={() => setOpen((v) => ({ ...v, [at]: !v[at] }))} />
          ) : null}
          {line.more && open[at] ? line.more.rows.map((row, n) => (
            <Text key={`${n} ${row}`} style={[styles.list, { color: colors.text.primary }]}>{row}</Text>
          )) : null}
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { borderRadius: 14, paddingHorizontal: spacing.md, paddingVertical: spacing.sm, marginBottom: spacing.md },
  text: { fontSize: 16, lineHeight: 23, fontWeight: '700' },
  line: { marginBottom: spacing.xs },
  list: { fontSize: 16, lineHeight: 23, marginBottom: spacing.xs },
});
