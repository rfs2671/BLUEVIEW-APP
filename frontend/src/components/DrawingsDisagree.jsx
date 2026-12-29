import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { View, Text, StyleSheet, useWindowDimensions } from 'react-native';
import { FileWarning } from 'lucide-react-native';
import { GlassCard } from './GlassCard';
import { PlanButton, IconTile, SectionHeading, useWash } from './PlanUI';
import ZoomPicture from './ZoomPicture';
import { AnswerBox, AnswerProgress, SaidStrip, ToldLine } from './ProblemAnswers';
import useProblemAnswers from '../hooks/useProblemAnswers';
import useAnswersInTurn, { usePictureRoom } from '../hooks/useAnswersInTurn';
import { isAnswered, normalizeSaid, saidLine, toldTogether } from '../utils/problemAnswers';
import { planToolsAPI } from '../utils/api';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { wordColumn } from '../styles/wordWidth';
import {
  orderedFindings, sectionTitle, sectionIntro, comparedLine, pictureButton, placeCaption, isGroup,
} from '../utils/drawingsDisagree';

// Takeoff & Model -> "Drawings that disagree (N)": the places where the drawings contradict themselves,
// each in one plain sentence that names both sheets and both printed figures, with a picture of each
// place on the drawing. The server writes the sentences (backend lib/plan_disagree.py); this only shows them.
// For somebody who has never used an app: every word 16 points or more, every tap 48 or more.

// A figure and its unit (15.00 SF) never break across two lines.
const glueUnits = (t) => String(t || '').replace(/(\d) (LF|SF)\b/g, '$1\u00A0$2');

function Picture({ projectId, findingKey, place, maxHeight }) {
  const { colors } = useTheme();
  const [img, setImg] = useState({ state: 'loading', uri: '', width: 0, height: 0 });
  useEffect(() => {
    let live = true;
    planToolsAPI.drawingDisagreementCrop(projectId, findingKey, place.n)
      .then((r) => { if (live) setImg({ state: 'ok', uri: r.image, width: r.width, height: r.height }); })
      .catch(() => { if (live) setImg({ state: 'failed', uri: '', width: 0, height: 0 }); });
    return () => { live = false; };
  }, [projectId, findingKey, place.n]);
  return (
    <View style={styles.pic}>
      <Text style={[styles.caption, { color: colors.text.primary }]}>{placeCaption(place)}</Text>
      {img.state === 'failed' ? (
        <Text style={[styles.small, { color: colors.text.secondary }]}>
          The picture did not load. Look at {place.sheet || 'the sheet'} on the drawing instead.
        </Text>
      ) : (
        <ZoomPicture uri={img.uri} state={img.state} width={img.width} height={img.height} maxHeight={maxHeight} noBigButton
                     label={`${placeCaption(place)}. The box marks the place.`} bigName="Make the picture bigger" />
      )}
    </View>
  );
}

const FIRST = 2;                    // of the pictures of a finding: the rest is under the answers

// One place where the drawings disagree: closed, its sentence, what was said of it and one button; open, the pictures and the three answers on one screen.
function Finding({ projectId, f, a, open, turn, strip, wide }) {
  const { colors } = useTheme();
  const wash = useWash();
  const [more, setMore] = useState(false);
  const places = f.places || [];
  const shown = more || wide ? places : places.slice(0, FIRST);
  const [room, onWords] = usePictureRoom(Math.min(places.length, FIRST));
  const line = { id: f.key, shown: f.shown, engineer: f.engineer, title: f.sentence };
  const answered = !!(a && a.answer);
  const seen = pictureButton(open, places.length);
  const box = f.shown ? <AnswerBox a={a} about={f.sentence} onSay={(k) => turn.say(line, k)} onNote={(w) => turn.note(line, w)} onBack={() => turn.back(line)} /> : null;
  const pics = shown.length ? (
    <View style={styles.pics}>
      {shown.map((p) => <Picture key={`${f.key}-${p.n}`} projectId={projectId} findingKey={f.key} place={p} maxHeight={wide ? 300 : room} />)}
    </View>
  ) : null;
  return (
    <View ref={open ? turn.boxRef : null} style={[styles.finding, { backgroundColor: wash }]}>
      <View onLayout={onWords} style={styles.gapIn}>
        {open ? strip : null}
        <Text selectable style={[styles.sentence, { color: colors.text.primary }]}>{glueUnits(f.sentence)}</Text>
      </View>
      {answered && !open ? <Text style={[styles.small, styles.strong, { color: colors.text.primary }]}>{`${saidLine(a)}${a.waiting ? ' (being saved)' : ''}`}</Text> : null}
      {!open ? null : wide && pics ? (
        <View style={styles.cols}>
          <View style={styles.colPics}>{pics}</View>
          <View style={styles.colWords}>{box}</View>
        </View>
      ) : <>{pics}{box}</>}
      {open && places.length > shown.length ? <PlanButton title={`See ${places.length - shown.length} more on the drawing`} onPress={() => setMore(true)} /> : null}
      {open && f.more ? (
        <Text selectable style={[styles.small, { color: colors.text.secondary }]}>{f.more}</Text>
      ) : null}
      {places.length || f.shown ? (
        <PlanButton title={places.length ? seen : open ? 'Close' : 'Say what it is'} onPress={() => turn.flip(f.key)}
                    hint={`${places.length ? seen : open ? 'Close' : 'Say what it is'}: ${f.sentence}`} />
      ) : null}
    </View>
  );
}

// `again` goes up when the drawings were read again, or something was answered: the list is asked for once more.
// `onCount`: how many there are, for a page that shows this behind a line of its menu (-1: they could not be compared).
// `onCount(places, answered)`. `who`: whose answers wait on this device; `onShow(node)`: brings what was opened into view.
function DrawingsDisagree({ projectId, allowed, again = 0, onCount, who = '', online = true, onShow }) {
  const { colors } = useTheme();
  const [data, setData] = useState(null);
  const [unread, setUnread] = useState('');       // the server could not compare just now: said, never shown as nothing
  const load = useCallback(() => {
    if (!allowed || !projectId) return undefined;
    let live = true;
    planToolsAPI.drawingDisagreements(projectId).then((d) => { if (live) { setData(d); setUnread(''); } }).catch((e) => {
      const r = e && e.response;
      if (live && r && r.status === 503 && r.data && r.data.detail) setUnread(String(r.data.detail));
    });
    return () => { live = false; };
  }, [projectId, allowed]);
  useEffect(() => load(), [load, again]);
  const part = (data && data.slab_unread) || '';  // only the slab comparison could not be made
  const list = unread ? [] : orderedFindings(data);
  const alone = unread || (list.length ? '' : part);
  const intro = alone || sectionIntro(data);
  const count = !intro ? 0 : list.length || -1;
  const given = useMemo(() => ({ answers: normalizeSaid(data) }), [data]);
  const answers = useProblemAnswers({ who: allowed ? who : '', projectId, list: data ? given : null, online, scope: 'disagree', send: (p) => planToolsAPI.placeAnswer(projectId, 'drawing-disagreements/answers', p), onSettled: load });
  const { said } = answers;
  const turn = useAnswersInTurn({ lines: list.map((f) => ({ id: f.key, shown: f.shown, engineer: f.engineer })), answers, onShow });
  const { tally } = turn;
  useEffect(() => { if (onCount) onCount(count, tally.answered); }, [onCount, count, tally.answered]);
  const wide = useWindowDimensions().width >= 1000;
  const lost = !!turn.last && turn.last.items.every((i) => answers.told.some((t) => t.id === i.id));      // it came second: told, not repeated as if it stood
  const told = toldTogether(answers.told).map((t) => <ToldLine key={t.id} told={t} onHeard={() => t.ids.forEach(answers.hear)}
    onLook={() => { t.ids.forEach(answers.hear); if (turn.at !== t.id) turn.flip(t.id); }} />);
  const strip = (turn.last && !lost) || told.length ? (
    <View>
      {told}
      {turn.last && !lost ? <SaidStrip last={turn.last} trouble={answers.trouble} onUndo={turn.undo} /> : null}
    </View>
  ) : null;
  const next = list.find((f) => f.shown && !isAnswered(said, { id: f.key }));
  if (!intro) return null;
  return (
    <View>
      {onCount ? null : <SectionHeading label={alone ? 'Drawings that disagree' : sectionTitle(data)} />}
      <GlassCard style={styles.gap} contentStyle={styles.pad} hoverEffect={false}>
        <View style={styles.head}>
          {onCount ? null : <IconTile size={52}>{(c) => <FileWarning size={26} color={c} />}</IconTile>}
          <Text style={[styles.intro, { color: colors.text.primary }]}>{intro}</Text>
        </View>
        {tally.total ? (
          <AnswerProgress tally={tally} waiting={answers.waiting} trouble={answers.trouble} unread={answers.unread} onNext={!turn.at && next ? () => turn.flip(next.key) : null} />
        ) : null}
        {turn.at ? null : strip}
        <View style={styles.list} pointerEvents={turn.still ? 'none' : 'auto'}>
          {list.map((f) => (
            <Finding key={f.key || f.sentence} projectId={projectId} f={f} a={said[f.key]} open={turn.at === f.key} turn={turn} strip={strip} wide={wide} />
          ))}
        </View>
        {!alone && part ? <Text style={[styles.small, { color: colors.text.primary }]}>{part}</Text> : null}
        {!alone && comparedLine(data) ? <Text style={[styles.small, { color: colors.text.secondary }]}>{comparedLine(data)}</Text> : null}
      </GlassCard>
    </View>
  );
}

const styles = StyleSheet.create({
  gap: { marginBottom: spacing.md },
  pad: { padding: spacing.md, gap: spacing.md },
  head: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.md },
  intro: { ...wordColumn(150), fontSize: 18, lineHeight: 26, fontWeight: '600' },
  finding: { borderRadius: 14, padding: spacing.md, gap: spacing.md },
  sentence: { fontSize: 18, lineHeight: 27 },
  list: { gap: spacing.md },
  gapIn: { gap: spacing.sm },
  strong: { fontWeight: '700' },
  cols: { flexDirection: 'row', gap: spacing.lg, alignItems: 'flex-start' },
  colPics: { flex: 3, minWidth: 0 },
  colWords: { flex: 2, minWidth: 0 },
  pics: { gap: spacing.sm },
  pic: { gap: 4 },
  caption: { fontSize: 16, lineHeight: 24, fontWeight: '700' },
  small: { fontSize: 16, lineHeight: 24 },
});

// Drawn again when it is given something else, not with every tap on the page around it.
export default React.memo(DrawingsDisagree);
