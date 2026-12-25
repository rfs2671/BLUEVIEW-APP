import React, { useEffect, useState } from 'react';
import { View, StyleSheet } from 'react-native';
import Text from './PlanText';
import { useRouter } from 'expo-router';
import { HelpCircle } from 'lucide-react-native';
import { GlassCard } from './GlassCard';
import { PlanButton, IconTile } from './PlanUI';
import { useAuth } from '../context/AuthContext';
import { lastKey, peekLast, keepLast, dropLast } from '../utils/lastKnown';
import { boxAhead, listsAhead, openAhead, answersIn } from '../utils/questionsAhead';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { wordColumn } from '../styles/wordWidth';
import { bannerFor } from '../utils/planQuestions';
import { classifyFailure } from '../utils/planTools';

// The one line on Takeoff & Model that says "a few questions would finish your counts" and opens them.
// It reads the server's list by itself and says nothing when there is nothing to ask, or when it cannot read it.
// `again` goes up when questions were answered: the lists are asked for once more, and the box says so until they are here.
function PlanQuestionsBanner({ projectId, allowed, onShown, again = 0 }) {
  const router = useRouter();
  const { colors } = useTheme();
  const { user } = useAuth();
  const who = String((user && (user.id || user._id)) || '');
  // The box from the last visit stands in its place while the lists are asked for, so it does not push the page down when
  // it comes. It says that it is being checked, and it goes when every list is here and has nothing.
  const key = lastKey(who, projectId, 'questions-box');
  const [data, setData] = useState({ spot: null, deck: null, more: {}, done: false });
  const [asking, setAsking] = useState('');          // '' | 'again' | 'failed'
  const [last, setLast] = useState(() => (allowed && peekLast(key) ? peekLast(key).data : null));
  useEffect(() => {
    if (!allowed || !projectId) return undefined;
    let live = true;
    const read = async () => {
      if (again) { setAsking('again'); await answersIn(); }
      if (!live) return;
      // The lists the screen already asked for. When there is something to answer, the other lists and the first picture
      // are fetched too, so the questions open at once.
      const { spot, deck } = boxAhead(who, projectId);
      const put = (name) => (d) => { if (live && !again) setData((was) => ({ ...was, [name]: d })); return d; };
      const [s, d] = await Promise.all([spot.then(put('spot')), deck.then(put('deck'))]);
      if (!live) return;
      const more = {};
      let missed = false;
      if (!(bannerFor(s, d) || {}).primary) {        // the other lists are waited for only when these two have no question to lead to
        const { columns, layers, walls } = listsAhead(who, projectId);
        await Promise.all(Object.entries({ columns, layers, walls }).map(([name, p]) => p.then((r) => { more[name] = r; }, () => { missed = true; })));
        if (!live) return;
      }
      const now = bannerFor(s, d, more);
      setData({ spot: s, deck: d, more, done: true });
      setAsking(missed && again ? 'failed' : '');
      if (now && !missed) keepLast(key, now); else if (!missed) dropLast(key);
    };
    read().catch((e) => {                                     // not read: only what was read now is shown
      if (['forbidden', 'unavailable'].includes(classifyFailure(e).state)) dropLast(key);
      if (live) { setLast(null); if (again) setAsking('failed'); }
    });
    return () => { live = false; };
  }, [projectId, allowed, who, key, again]);
  const now = bannerFor(data.spot, data.deck, data.more);
  const old = !now && !data.done && last && last.words ? last : null;
  const box = now || old;
  const ready = !asking && !!(now && now.primary);
  useEffect(() => { if (ready) openAhead(who, projectId); }, [ready, who, projectId]);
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
            {old || asking === 'again' ? 'Checking for new questions...' : asking === 'failed' ? 'We could not check for new questions.' : box.small}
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
  row: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.md },
  grow: wordColumn(150),
  title: { fontSize: 20, lineHeight: 26, fontWeight: '800' },
  small: { fontSize: 16, lineHeight: 24 },
});

// Drawn again when it is given something else, not with every tap on the page around it.
export default React.memo(PlanQuestionsBanner);
