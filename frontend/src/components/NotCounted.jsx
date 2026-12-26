import React, { useEffect, useState } from 'react';
import { View, Pressable, StyleSheet } from 'react-native';
import { ChevronDown, ChevronUp, CheckCircle2 } from 'lucide-react-native';
import Text from './PlanText';
import ZoomPicture from './ZoomPicture';
import { PlanButton } from './PlanUI';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import {
  notCountedTitle, notCountedHead, notCountedSheet, notCountedReason, notCountedButton, notCountedVerdict,
} from '../utils/planQuestions';

/**
 * NOT COUNTED, AND WHY: the places the app left out without asking. It sits under the question as one plain row, closed, so
 * it never competes with the question. Opened, it is one card a place: the picture (left on a laptop, on top on a phone),
 * the floor and mark, the reason, and one outlined button that counts it. A place somebody counted says so, with Undo.
 *
 * `open` / `onToggle` are the screen's: an answer may change the question above it, and the list must stay open to show
 * what was just done. `onSay(row)` resolves to '' when saved, or to the words that say why it was not.
 */
export default function NotCounted({ rows, loadPic, onSay, disabled, open, onToggle, phone }) {
  const { colors } = useTheme();
  const [pics, setPics] = useState({});
  const [busy, setBusy] = useState('');
  const [failed, setFailed] = useState({ key: '', words: '' });
  const list = rows || [];
  const text = { color: colors.text.primary };
  const sub = { color: colors.text.secondary };

  // a picture is fetched per place, only once the list is opened, a few at a time
  const ids = list.map((r) => `${r.group_id}/${r.spot_id}`).join(',');
  useEffect(() => {
    let live = true;
    if (!open) return undefined;
    const todo = list.filter((r) => (pics[`${r.group_id}/${r.spot_id}`] || {}).state !== 'ok');
    let at = 0;
    const next = () => {
      if (!live || at >= todo.length) return;
      const r = todo[at]; at += 1;
      const k = `${r.group_id}/${r.spot_id}`;
      loadPic(r)
        .then((x) => { if (live) setPics((p) => ({ ...p, [k]: { uri: x.image, w: x.width, h: x.height, state: 'ok' } })); })
        .catch(() => { if (live) setPics((p) => ({ ...p, [k]: { uri: '', w: 0, h: 0, state: 'failed' } })); })
        .then(next);
    };
    for (let k = 0; k < 4; k += 1) next();
    return () => { live = false; };
  }, [open, ids]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!list.length) return null;
  const say = async (r, k) => {
    setBusy(k);
    setFailed({ key: '', words: '' });
    const words = await onSay(r);
    setBusy('');
    if (words) setFailed({ key: k, words });
  };
  const Chevron = open ? ChevronUp : ChevronDown;
  return (
    <View style={[styles.wrap, { borderTopColor: colors.border.subtle }]}>
      <Pressable accessibilityRole="button" accessibilityState={{ expanded: !!open }} onPress={onToggle} style={styles.row}>
        <Text style={[styles.rowText, sub]}>{notCountedTitle(list)}</Text>
        <Chevron size={20} color={colors.text.secondary} strokeWidth={2} />
      </Pressable>
      {open ? <Text style={[styles.small, styles.hint, sub]}>Tap a picture to see it bigger.</Text> : null}
      {open ? list.map((r, i) => {
        const k = `${r.group_id}/${r.spot_id}`;
        // what a person's answer counts is listed after what is left out, under its own words
        const first = !!r.counted && i > 0 && !list[i - 1].counted;
        const pic = pics[k] || { state: 'loading', uri: '', w: 0, h: 0 };
        return (
          <React.Fragment key={k}>
          {first ? <Text style={[styles.head, styles.hint, text]}>Counted, by a person</Text> : null}
          <View style={[styles.card, phone ? null : styles.cardWide,
            { backgroundColor: colors.glass.background, borderColor: colors.glass.border }]}>
            <View style={[styles.pic, { borderColor: colors.glass.border }, phone ? null : styles.picWide]}>
              <ZoomPicture uri={pic.uri} state={pic.state} width={pic.w || 0} height={pic.h || 0} noBigButton
                failWords="The picture did not load. Close this list and open it again."
                label={`${notCountedHead(r)}: the place on the drawing`} />
            </View>
            <View style={[styles.words, phone ? null : styles.grow]}>
              <View>
                <Text style={[styles.head, text]}>{notCountedHead(r)}</Text>
                {notCountedSheet(r) ? <Text style={[styles.small, sub]}>{notCountedSheet(r)}</Text> : null}
              </View>
              <View style={styles.reason} accessibilityLiveRegion="polite">
                {r.counted ? <View style={styles.tick}><CheckCircle2 size={22} color={colors.status.success} /></View> : null}
                <Text style={[styles.why, r.counted ? styles.said : null, text]}>{notCountedReason(r)}</Text>
              </View>
              <PlanButton title={notCountedButton(r)} busy={busy === k} disabled={!!disabled || !!busy} onPress={() => say(r, k)}
                style={[styles.btn, { borderColor: colors.text.secondary }, r.counted || r.person ? styles.btnUndo : phone ? null : styles.btnWide]} />
              {failed.key === k ? <Text accessibilityRole="alert" style={[styles.small, { color: colors.status.error }]}>{failed.words}</Text> : null}
            </View>
          </View>
          </React.Fragment>);
      }) : null}
    </View>);
}

const styles = StyleSheet.create({
  wrap: { marginTop: spacing.lg, borderTopWidth: 1 },
  row: { minHeight: 52, flexDirection: 'row', alignItems: 'center', gap: spacing.sm, alignSelf: 'flex-start', paddingRight: spacing.md },
  rowText: { fontSize: 17, lineHeight: 24, fontWeight: '600' },
  card: { borderWidth: 1, borderRadius: 16, padding: spacing.md, gap: spacing.md, marginBottom: spacing.md },
  cardWide: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.lg },
  pic: { borderWidth: 1, borderRadius: 13, overflow: 'hidden' },
  picWide: { width: 340, maxWidth: '45%' },
  grow: { flex: 1 },
  words: { gap: spacing.sm + 2 },
  head: { fontSize: 20, lineHeight: 26, fontWeight: '800' },
  hint: { marginBottom: spacing.sm },
  small: { fontSize: 16, lineHeight: 24 },
  reason: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.sm },
  tick: { height: 26, justifyContent: 'center' },
  why: { fontSize: 18, lineHeight: 26, flexShrink: 1 },
  said: { fontWeight: '700' },
  btn: { borderWidth: 2, backgroundColor: 'transparent', marginTop: spacing.xs },
  btnWide: { width: 320, maxWidth: '100%', alignSelf: 'flex-start' },
  btnUndo: { minWidth: 140, alignSelf: 'flex-start' },
});
