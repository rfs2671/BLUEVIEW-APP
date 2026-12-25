import React, { useEffect, useState } from 'react';
import { View, StyleSheet } from 'react-native';
import Text from './PlanText';
import { planToolsAPI } from '../utils/api';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { scanNotice } from '../utils/planWords';
import { PlanButton } from './PlanUI';

// Says, up front, which files and pages have no text of their own. Silent when all have, and when it cannot ask.
// `version` changes when the file list does, so it is asked again after an upload. `listed`: the names of the files this
// page already says are not in the numbers, each with why (the list of files): they are not said a second time.
export default function ScanNotice({ projectId, version, listed, style }) {
  const { colors } = useTheme();
  const [found, setFound] = useState(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    let live = true;
    setFound(null);
    setOpen(false);
    if (projectId) planToolsAPI.scanCheck(projectId).then((r) => { if (live) setFound(r); }).catch(() => {});
    return () => { live = false; };
  }, [projectId, version]);
  const notice = scanNotice(found, listed);
  if (!notice) return null;
  return (
    <View accessibilityRole="alert" style={[styles.box, { backgroundColor: colors.status.warningBg }, style]}>
      {notice.lines.map((line) => (
        <View key={line.first} style={styles.line}>
          <Text style={[styles.text, { color: colors.text.primary }]}>
            <Text style={styles.first}>{line.first}</Text>
            {` ${line.rest}`}
          </Text>
          {open ? line.rows.map((row, n) => (
            <Text key={`${n} ${row}`} style={[styles.list, { color: colors.text.primary }]}>{row}</Text>
          )) : null}
        </View>
      ))}
      {notice.show ? <PlanButton variant="plain" title={open ? notice.hide : notice.show} onPress={() => setOpen((v) => !v)} /> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { borderRadius: 14, paddingHorizontal: spacing.md, paddingVertical: spacing.sm, marginBottom: spacing.md },
  text: { fontSize: 16, lineHeight: 23 },
  first: { fontWeight: '700' },
  line: { marginBottom: spacing.sm },
  list: { fontSize: 16, lineHeight: 23, marginTop: spacing.xs },
});
