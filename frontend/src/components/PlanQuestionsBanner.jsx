import React, { useEffect, useState } from 'react';
import { View, StyleSheet } from 'react-native';
import Text from './PlanText';
import { useRouter } from 'expo-router';
import { HelpCircle } from 'lucide-react-native';
import { GlassCard } from './GlassCard';
import { PlanButton, IconTile } from './PlanUI';
import { planToolsAPI } from '../utils/api';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { bannerFor, QUESTION_LISTS } from '../utils/planQuestions';

// The one line on Takeoff & Model that says "a few questions would finish your counts" and opens them.
// It reads the server's list by itself and says nothing when there is nothing to ask, or when it cannot read it.
// It reads it again when `again` changes, and keeps what it shows until the answer comes.
export default function PlanQuestionsBanner({ projectId, allowed, again, onShown }) {
  const router = useRouter();
  const { colors } = useTheme();
  const [data, setData] = useState({ spot: null, deck: null, more: {} });
  useEffect(() => {
    if (!allowed || !projectId) return undefined;
    let live = true;
    const put = (key) => (d) => { if (live) setData((was) => ({ ...was, [key]: d })); };
    const read = (name) => planToolsAPI[QUESTION_LISTS[name]](projectId).catch(() => null);
    Promise.all(['spot', 'deck'].map((name) => read(name).then((d) => { if (d) put(name)(d); return d; }))).then(async ([spot, deck]) => {
      // the other lists are asked for only when these two have no question to lead to
      if (!live || (bannerFor(spot, deck) || {}).primary) return;
      const [columns, layers, walls] = await Promise.all(['columns', 'layers', 'walls'].map(read));
      put('more')({ columns, layers, walls });
    });
    return () => { live = false; };
  }, [projectId, allowed, again]);
  const box = bannerFor(data.spot, data.deck, data.more);
  // Tell the screen whether this box is showing: it is the dark (next-step) button while it is there.
  const shown = !!(box && box.primary);
  useEffect(() => { if (onShown) onShown(shown); }, [shown, onShown]);
  if (!box) return null;
  const open = (b) => router.push(`/projects/${projectId}/plan-questions${b.see ? `?see=${b.see}` : ''}`);
  return (
    <GlassCard style={styles.gap} contentStyle={styles.pad} hoverEffect={false}>
      <View style={styles.row}>
        <IconTile size={52}>{(c) => <HelpCircle size={26} color={c} />}</IconTile>
        <View style={styles.grow}>
          <Text style={[styles.title, { color: colors.text.primary }]}>{box.words}</Text>
          <Text style={[styles.small, { color: colors.text.secondary }]}>
            {box.small}
          </Text>
        </View>
      </View>
      <PlanButton big variant={box.primary ? 'primary' : 'tonal'} title={box.button}
                  onPress={() => open(box)} />
      {box.also ? (
        <>
          <Text style={[styles.small, { color: colors.text.secondary }]}>{box.also.words}</Text>
          <PlanButton big variant="tonal" title={box.also.button} onPress={() => open(box.also)} />
        </>
      ) : null}
    </GlassCard>
  );
}

const styles = StyleSheet.create({
  gap: { marginBottom: spacing.md },
  pad: { padding: spacing.md, gap: spacing.md },
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  grow: { flex: 1 },
  title: { fontSize: 20, lineHeight: 26, fontWeight: '800' },
  small: { fontSize: 16, lineHeight: 24 },
});
