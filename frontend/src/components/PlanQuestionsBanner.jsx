import React, { useEffect, useState } from 'react';
import { View, StyleSheet } from 'react-native';
import Text from './PlanText';
import { useRouter } from 'expo-router';
import { HelpCircle } from 'lucide-react-native';
import { GlassCard } from './GlassCard';
import { PlanButton, IconTile } from './PlanUI';
import { useAuth } from '../context/AuthContext';
import { lastKey, peekLast, keepLast, dropLast } from '../utils/lastKnown';
import { boxAhead, openAhead } from '../utils/questionsAhead';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { bannerFor } from '../utils/planQuestions';

// The one line on Takeoff & Model that says "a few questions would finish your counts" and opens them.
// It reads the server's list by itself and says nothing when there is nothing to ask, or when it cannot read it.
export default function PlanQuestionsBanner({ projectId, allowed, onShown }) {
  const router = useRouter();
  const { colors } = useTheme();
  const { user } = useAuth();
  const who = String((user && (user.id || user._id)) || '');
  // The box from the last visit stands in its place while the lists are asked for, so it does not push the page down when
  // it comes. It says that it is being checked, and it goes when both lists are here and have nothing.
  const key = lastKey(who, projectId, 'questions-box');
  const [data, setData] = useState({ spot: null, deck: null, done: false });
  const [last, setLast] = useState(() => (allowed && peekLast(key) ? peekLast(key).data : null));
  useEffect(() => {
    if (!allowed || !projectId) return undefined;
    let live = true;
    // The lists the screen already asked for. When there is something to answer, the wall list and the first picture
    // are fetched too, so the questions open at once.
    const { spot, deck } = boxAhead(who, projectId);
    const put = (name) => (d) => { if (live) setData((was) => ({ ...was, [name]: d })); return d; };
    Promise.all([spot.then(put('spot')), deck.then(put('deck'))]).then(([s, d]) => {
      if (!live) return;
      const now = bannerFor(s, d);
      setData((was) => ({ ...was, done: true }));
      if (now) keepLast(key, now); else dropLast(key);
    }).catch(() => { if (live) setLast(null); });          // not read: only what was read now is shown
    return () => { live = false; };
  }, [projectId, allowed, who, key]);
  const now = bannerFor(data.spot, data.deck);
  const old = !now && !data.done && last && last.words ? last : null;
  const box = now || old;
  const ready = !!(now && now.primary);
  useEffect(() => { if (ready) openAhead(who, projectId); }, [ready, who, projectId]);
  // Tell the screen whether this box is showing: it is the dark (next-step) button while it is there.
  const shown = !!(box && box.primary);
  useEffect(() => { if (onShown) onShown(shown); }, [shown, onShown]);
  if (!box) return null;
  return (
    <GlassCard style={styles.gap} contentStyle={styles.pad} hoverEffect={false}>
      <View style={styles.row}>
        <IconTile size={52}>{(c) => <HelpCircle size={26} color={c} />}</IconTile>
        <View style={styles.grow}>
          <Text style={[styles.title, { color: colors.text.primary }]}>{box.words}</Text>
          <Text style={[styles.small, { color: colors.text.secondary }]}>
            {old ? 'Checking for new questions...' : box.small}
          </Text>
        </View>
      </View>
      <PlanButton big variant={box.primary ? 'primary' : 'tonal'} title={box.button}
                  onPress={() => router.push(`/projects/${projectId}/plan-questions${box.see ? `?see=${box.see}` : ''}`)} />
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
