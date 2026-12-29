import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, StyleSheet } from 'react-native';
import { FileWarning } from 'lucide-react-native';
import { GlassCard } from './GlassCard';
import { PlanButton, IconTile, SectionHeading, useWash } from './PlanUI';
import ZoomPicture from './ZoomPicture';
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

function Picture({ projectId, findingKey, place }) {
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
        <ZoomPicture uri={img.uri} state={img.state} width={img.width} height={img.height}
                     label={`${placeCaption(place)}. The box marks the place.`} bigName="Make the picture bigger" />
      )}
    </View>
  );
}

function Finding({ projectId, f }) {
  const { colors } = useTheme();
  const wash = useWash();
  const [open, setOpen] = useState(false);
  const places = f.places || [];
  return (
    <View style={[styles.finding, { backgroundColor: wash }]}>
      <Text selectable style={[styles.sentence, { color: colors.text.primary }]}>{glueUnits(f.sentence)}</Text>
      {places.length ? (
        <PlanButton title={pictureButton(open, places.length)} onPress={() => setOpen((o) => !o)}
                    hint={`${pictureButton(open, places.length)}: ${f.sentence}`} />
      ) : null}
      {open && f.more ? (
        <Text selectable style={[styles.small, { color: colors.text.secondary }]}>{f.more}</Text>
      ) : null}
      {open ? (
        <View style={styles.pics}>
          {places.map((p) => <Picture key={`${f.key}-${p.n}`} projectId={projectId} findingKey={f.key} place={p} />)}
        </View>
      ) : null}
    </View>
  );
}

// `again` goes up when the drawings were read again, or something was answered: the list is asked for once more.
// `onCount`: how many there are, for a page that shows this behind a line of its menu (-1: they could not be compared).
function DrawingsDisagree({ projectId, allowed, again = 0, onCount }) {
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
  useEffect(() => { if (onCount) onCount(count); }, [onCount, count]);
  if (!intro) return null;
  return (
    <View>
      {onCount ? null : <SectionHeading label={alone ? 'Drawings that disagree' : sectionTitle(data)} />}
      <GlassCard style={styles.gap} contentStyle={styles.pad} hoverEffect={false}>
        <View style={styles.head}>
          {onCount ? null : <IconTile size={52}>{(c) => <FileWarning size={26} color={c} />}</IconTile>}
          <Text style={[styles.intro, { color: colors.text.primary }]}>{intro}</Text>
        </View>
        {list.map((f) => (
          <Finding key={f.key || f.sentence} projectId={projectId} f={f} />
        ))}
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
  pics: { gap: spacing.md },
  pic: { gap: spacing.sm },
  caption: { fontSize: 16, lineHeight: 24, fontWeight: '700' },
  small: { fontSize: 16, lineHeight: 24 },
});

// Drawn again when it is given something else, not with every tap on the page around it.
export default React.memo(DrawingsDisagree);
