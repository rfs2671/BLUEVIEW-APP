import React, { useEffect, useRef, useState } from 'react';
import { View, TextInput, StyleSheet } from 'react-native';
import { AlertTriangle, ArrowDownToLine, BrickWall, CircleHelp, HardHat, Undo2, X } from 'lucide-react-native';
import Text from './PlanText';
import { PlanButton, StatusPill, useWash } from './PlanUI';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { CHOICES, LATER_LINE, NOTE_ASK, OFFLINE_LINE, STILL, askWords, progressWords, saidLine, whoLine } from '../utils/problemAnswers';
import { afterWords } from '../utils/hatchQuestions';

// "What is it?" under a place of the problems list, for somebody who has never used an app: three big buttons, one tap is enough. After it a line to say
// why, which may stay empty, and Undo. The rules and the words are in src/utils/problemAnswers.js. Every word 16 points or more, every tap 48 or more.

const ICONS = { real_problem: AlertTriangle, not_a_problem: X, ask_engineer: HardHat, below: ArrowDownToLine, here: BrickWall, not: X, not_sure: CircleHelp };

/** The answers, one under the other. `value`: the one given, when it is being changed. */
function Choices({ value, about, onPick, list = CHOICES }) {
  return (
    <View style={styles.choices} accessibilityRole="radiogroup" accessibilityLabel={list === CHOICES ? `What is it? ${about}` : about}>
      {list.map((c) => {
        const Icon = ICONS[c.key];
        return (
          <PlanButton key={c.key} big title={c.label} hint={`${c.label}. ${about}`} selected={value === c.key} onPress={() => onPick(c.key)}
                      icon={(col) => <Icon size={22} color={col} />} style={styles.choice} />
        );
      })}
    </View>
  );
}

/** One line to say why. Kept when the person is done with it, whatever he does next: a tap elsewhere, Enter, or leaving. */
export function NoteLine({ note, onNote, about }) {
  const { colors } = useTheme();
  const wash = useWash();
  const [words, setWords] = useState(note || '');
  const saved = useRef(note || '');
  const now = useRef(words);
  now.current = words;
  const tell = useRef(onNote);
  tell.current = onNote;
  const save = () => {
    const w = now.current.trim();
    if (w === saved.current) return;
    saved.current = w;
    tell.current(w);
  };
  useEffect(() => () => save(), []); // eslint-disable-line react-hooks/exhaustive-deps
  const changed = words.trim() !== saved.current;
  return (
    <View style={styles.gap4}>
      <Text style={[styles.small, { color: colors.text.primary }]}>{NOTE_ASK}</Text>
      <View style={styles.noteRow}>
        <TextInput value={words} onChangeText={setWords} onBlur={save} onSubmitEditing={save} maxLength={500} returnKeyType="done" accessibilityLabel={`${NOTE_ASK} ${about}`}
                   style={[styles.note, { color: colors.text.primary, backgroundColor: wash, borderColor: colors.border.medium }]} />
        {changed ? <PlanButton title="Save" hint="Save what you wrote" onPress={save} /> : null}
      </View>
    </View>
  );
}

/**
 * The question of one place, or of all the places of a line together (`many`), or what was answered.
 * `onSay(answer)`: a tap; `onNote(words)`; `onBack()`: put it back on the list.
 */
export function AnswerBox({ a, many = 1, about, onSay, onNote, onBack }) {
  const { colors } = useTheme();
  const [change, setChange] = useState(false);
  const text = { color: colors.text.primary };
  if (!a || !a.answer) {
    return (
      <View style={styles.gap}>
        {a && a.before ? <StatusPill tone="info">{`${a.before.said}.${a.before.note ? ` "${a.before.note}"` : ''}`}</StatusPill> : null}
        <Text style={[styles.ask, text]}>{askWords(many)}</Text>
        {many > 1 ? <Text style={[styles.small, { color: colors.text.secondary }]}>One tap answers all of them. You can also open them one by one.</Text> : null}
        <Choices about={about} onPick={onSay} />
      </View>
    );
  }
  return (
    <View style={styles.gap}>
      <View>
        <Text style={[styles.ask, text]}>{saidLine(a)}</Text>
        {whoLine(a) ? <Text style={[styles.small, { color: colors.text.secondary }]}>{whoLine(a)}</Text> : null}
        {a.answer === 'not_a_problem' && a.engineer ? <Text style={[styles.small, styles.strong, text]}>{STILL}</Text> : null}
      </View>
      {a.mine ? <NoteLine note={a.note} onNote={onNote} about={about} /> : a.note ? <Text selectable style={[styles.small, text]}>{`"${a.note}"`}</Text> : null}
      {change ? <Choices value={a.answer} about={about} onPick={(k) => { setChange(false); onSay(k); }} /> : null}
      <View style={styles.row}>
        <PlanButton title={change ? 'Keep it as it is' : 'Change the answer'} hint={`${change ? 'Keep' : 'Change'} the answer. ${about}`} onPress={() => setChange((c) => !c)} />
        <PlanButton title="Put it back on the list" hint={`Put it back on the list. ${about}`} variant="plain" onPress={onBack} />
      </View>
    </View>
  );
}

/** The question about a hatching, or what was answered and from when it counts. `item`: the question as a line of the list. */
export function HatchBox({ item, a, onSay }) {
  const { colors } = useTheme();
  const [change, setChange] = useState(false);
  const text = { color: colors.text.primary };
  const about = `${item.title} ${item.place}`;
  if (!a || !a.answer) {
    return (
      <View style={styles.gap}>
        <Text style={[styles.ask, text]}>{item.title}</Text>
        {item.count > 1 ? <Text style={[styles.small, text]}>{`One tap answers all ${item.count} places.`}</Text> : null}
        <Choices list={item.choices} value={a && a.unsure ? 'not_sure' : undefined} about={about} onPick={onSay} />
      </View>
    );
  }
  return (
    <View style={styles.gap}>
      <View>
        <Text style={[styles.ask, text]}>{saidLine(a)}</Text>
        {whoLine(a) ? <Text style={[styles.small, { color: colors.text.secondary }]}>{whoLine(a)}</Text> : null}
        <Text style={[styles.small, styles.strong, text]}>{afterWords(a.answer)}</Text>
      </View>
      {change ? <Choices list={item.choices} value={a.answer} about={about} onPick={(k) => { setChange(false); onSay(k); }} /> : null}
      <View style={styles.row}>
        <PlanButton title={change ? 'Keep it as it is' : 'Change the answer'} hint={`${change ? 'Keep' : 'Change'} the answer. ${about}`} onPress={() => setChange((c) => !c)} />
      </View>
    </View>
  );
}

/** Right after a tap, over the place that opened next: what was said, Undo, and the line to say why (`onNote`). */
export function SaidStrip({ last, trouble, onUndo, onNote }) {
  const { colors } = useTheme();
  const wash = useWash();
  const text = { color: colors.text.primary };
  const n = last.items.length;
  const about = last.items[0].title || '';
  return (
    <View accessibilityLiveRegion="polite" style={[styles.strip, { backgroundColor: wash, borderColor: colors.primary }]}>
      <View style={styles.stripTop}>
        <Text style={[styles.said, styles.grow, text]}>{`You said: ${last.words}${n > 1 ? `, for all ${n} places` : ''}`}</Text>
        <PlanButton title="Undo" hint={`Undo: ${last.words}`} onPress={onUndo} icon={(c) => <Undo2 size={20} color={c} />} />
      </View>
      {last.after ? <Text style={[styles.small, styles.strong, text]}>{last.after}</Text> : null}
      {last.still ? <Text style={[styles.small, styles.strong, text]}>{STILL}</Text> : null}
      {trouble ? <StatusPill tone="warn">{trouble === 'offline' ? OFFLINE_LINE : LATER_LINE}</StatusPill> : null}
      {last.after || !onNote ? null : <NoteLine key={last.key} note="" onNote={onNote} about={about} />}
    </View>
  );
}

/** Somebody else was first, or the drawings changed: said where the person is looking, with a way to the place. */
export function ToldLine({ told, onLook, onHeard }) {
  const { colors } = useTheme();
  const wash = useWash();
  return (
    <View accessibilityLiveRegion="assertive" style={[styles.strip, { backgroundColor: wash, borderColor: colors.state.attention }]}>
      <Text style={[styles.said, { color: colors.text.primary }]}>{told.words}</Text>
      <View style={styles.row}>
        {onLook ? <PlanButton title="Look at it" onPress={onLook} /> : null}
        <PlanButton title="OK" variant="plain" onPress={onHeard} />
      </View>
    </View>
  );
}

/** "3 of 15 answered", as a line and as a bar, and the one button that leads to the next one. */
// `more`: something under the list that it is not counted by is still to be answered.
export function AnswerProgress({ tally, waiting, trouble, unread, onNext, more }) {
  const { colors } = useTheme();
  const wash = useWash();
  const text = { color: colors.text.primary };
  const all = tally.total > 0 && tally.open === 0 && !more;
  return (
    <View style={styles.gap}>
      <Text style={[styles.said, text]}>{progressWords(tally)}</Text>
      <View style={[styles.track, { backgroundColor: wash }]} accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: tally.total, now: tally.answered }} accessibilityLabel={progressWords(tally)}>
        <View style={{ height: 8, width: `${Math.round((100 * tally.answered) / Math.max(1, tally.total))}%`, backgroundColor: colors.primary }} />
      </View>
      {unread ? <StatusPill tone="warn">The answers given before did not load. The list itself is complete.</StatusPill> : null}
      {waiting ? <StatusPill tone="warn">{`${waiting === 1 ? '1 answer waits' : `${waiting} answers wait`} to be sent. ${trouble === 'offline' ? 'You are offline.' : 'The app tries again by itself.'}`}</StatusPill> : null}
      {all ? <Text style={[styles.small, text]}>All of them are answered. The engineer still decides what carries the building.</Text> : null}
      {onNext ? <PlanButton big variant="primary" title={tally.answered ? 'Answer the next one' : 'Answer them one by one'} onPress={onNext} style={styles.next} /> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  gap: { gap: spacing.sm },
  gap4: { gap: 4 },
  grow: { flex: 1 },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm, alignItems: 'center' },
  small: { fontSize: 16, lineHeight: 24 },
  strong: { fontWeight: '700' },
  ask: { fontSize: 20, lineHeight: 28, fontWeight: '800' },
  said: { fontSize: 18, lineHeight: 26, fontWeight: '700' },
  choices: { gap: spacing.sm, alignSelf: 'stretch', maxWidth: 520 },
  choice: { alignSelf: 'stretch' },                 // one under the other: the words stay on one line on the smallest phone
  noteRow: { flexDirection: 'row', gap: spacing.sm, alignItems: 'center' },
  note: { flex: 1, minWidth: 0, minHeight: 52, borderWidth: 1, borderRadius: 12, paddingHorizontal: spacing.md, fontSize: 17 },
  strip: { borderRadius: 14, borderLeftWidth: 5, padding: spacing.md, gap: spacing.sm, marginBottom: spacing.sm },
  stripTop: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  track: { height: 8, borderRadius: 4, overflow: 'hidden' },
  next: { alignSelf: 'stretch', maxWidth: 420 },
});
