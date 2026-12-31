import React, { useEffect, useRef, useState } from 'react';
import { View, ActivityIndicator, StyleSheet } from 'react-native';
import { Download, FileText } from 'lucide-react-native';
import Text from './PlanText';
import { PlanButton, useWash } from './PlanUI';
import { planToolsAPI } from '../utils/api';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { amount, byTrade, flipped, pickedFile, pickedWords, reasons, rowName } from '../utils/takeoffPick';

// Takeoff & Model -> Quantities -> "Only one trade or floor": tap a trade, tap a floor, and its list is there, with an Excel and a PDF of just that.
// The server cuts the list out of the same takeoff the big files are made of (backend lib/plan_takeoff_pick.py).

const FEW = 12;

function Chips({ label, all, on, onTap, every, onEvery }) {
  const { colors } = useTheme();
  return (
    <View style={styles.gap}>
      <Text style={[styles.label, { color: colors.text.primary }]}>{label}</Text>
      <View style={styles.wrap}>
        {every ? <PlanButton title={every} selected={!on.length} variant={on.length ? 'tonal' : 'primary'} onPress={onEvery} /> : null}
        {all.map((c) => (
          <PlanButton key={c.key} title={c.label} selected={on.includes(c.key)} variant={on.includes(c.key) ? 'primary' : 'tonal'} onPress={() => onTap(c.key)} />
        ))}
      </View>
    </View>
  );
}

function Rows({ list }) {
  const { colors } = useTheme();
  const wash = useWash();
  const [all, setAll] = useState(false);
  const groups = byTrade(list.rows);
  const why = reasons(list.rows);
  let left = all ? Infinity : FEW;
  return (
    <View style={styles.gap}>
      {why.said.length ? (
        <View style={styles.gap}>
          <Text style={[styles.label, { color: colors.text.primary }]}>Why many of these are not finished</Text>
          {why.said.map((t) => <Text key={t} selectable style={[styles.small, { color: colors.text.secondary }]}>{t}</Text>)}
        </View>
      ) : null}
      {why.plans ? <Text selectable style={[styles.small, { color: colors.text.secondary }]}>{why.plans}</Text> : null}
      {groups.map((g) => {
        const rows = g.rows.slice(0, Math.max(0, left));
        left -= rows.length;
        return !rows.length ? null : (
          <View key={g.trade} style={styles.gap}>
            {groups.length > 1 ? <Text style={[styles.label, { color: colors.text.primary }]}>{g.trade}</Text> : null}
            {rows.map((r, i) => (
              <View key={`${r.what}-${i}`} style={[styles.row, { backgroundColor: wash }]}>
                <View style={styles.rowTop}>
                  <Text selectable style={[styles.name, { color: colors.text.primary }]}>{rowName(r)}</Text>
                  <Text selectable style={[styles.amount, { color: colors.text.primary }]}>{amount(r)}</Text>
                </View>
                {r.sum ? <Text style={[styles.small, { color: colors.text.secondary }]}>This adds up the lines above. Do not add it to them.</Text> : null}
                {why.of(r) ? <Text selectable style={[styles.small, { color: colors.text.secondary }]}>{why.of(r)}</Text> : null}
              </View>
            ))}
          </View>
        );
      })}
      {list.rows.length > FEW ? <PlanButton title={all ? 'Show fewer' : `Show all ${list.rows.length}`} onPress={() => setAll((a) => !a)} style={styles.left} /> : null}
    </View>
  );
}

/** `again`: goes up when the numbers may have changed. `deliver(name, words)` saves or shares a file; `errorText(e)` says why it did not come. */
export default function TakeoffPick({ projectId, again, online, deliver, errorText }) {
  const { colors } = useTheme();
  const [choices, setChoices] = useState(null);
  const [jobs, setJobs] = useState([]);
  const [floors, setFloors] = useState([]);
  const [got, setGot] = useState({ state: 'none', list: null });
  const [file, setFile] = useState({ busy: '', error: '' });
  const [tries, setTries] = useState(0);
  const live = useRef(0);
  const asked = jobs.length || floors.length;
  const jobKey = jobs.join(',');
  const floorKey = floors.join(',');
  useEffect(() => {
    const mine = (live.current += 1);
    if (asked) setGot((g) => ({ state: 'loading', list: g.list }));
    planToolsAPI.takeoffList(projectId, jobKey, floorKey)
      .then((d) => { if (mine === live.current) { setChoices(d.choices); setGot({ state: 'ok', list: d.list }); } })
      .catch(() => { if (mine === live.current) setGot({ state: asked ? 'failed' : 'none', list: null }); });
    return () => { live.current += 1; };
  }, [projectId, jobKey, floorKey, again, tries, asked]);

  if (!choices || !choices.jobs.length) return null;
  const text = { color: colors.text.primary };
  const get = async (name) => {
    setFile({ busy: name, error: '' });
    try {
      await deliver(pickedFile(name, jobs, floors), pickedWords(choices, jobs, floors));
      setFile({ busy: '', error: '' });
    } catch (e) { setFile({ busy: '', error: errorText(e) }); }
  };
  const { list } = got;
  return (
    <View style={styles.box}>
      <Text style={[styles.title, text]}>Only one trade or floor</Text>
      <Chips label="Which trade? You can tap more than one." all={choices.jobs} on={jobs} onTap={(k) => setJobs(flipped(choices.jobs, jobs, k))} />
      {choices.floors.length > 1 ? (
        <Chips label="Which floor?" all={choices.floors} on={floors} every="All floors" onEvery={() => setFloors([])} onTap={(k) => setFloors(flipped(choices.floors, floors, k))} />
      ) : null}
      {!asked ? null : got.state === 'failed' ? (
        <View style={styles.gap}>
          <Text style={[styles.body, text]}>This list did not come.</Text>
          <PlanButton title="Try again" onPress={() => setTries((t) => t + 1)} style={styles.left} />
        </View>
      ) : !list ? <ActivityIndicator color={colors.primary} style={styles.left} /> : (
        <View style={[styles.gap, got.state === 'loading' && styles.dim]}>
          <Text accessibilityLiveRegion="polite" style={[styles.title, text]}>{`${list.title}: ${list.where}`}</Text>
          <View style={styles.wrap}>
            <PlanButton title="Excel of this" variant="primary" busy={file.busy === 'takeoff.xlsx'} disabled={!online || !!file.busy} onPress={() => get('takeoff.xlsx')} icon={(c) => <Download size={20} color={c} />} />
            <PlanButton title="PDF of this" busy={file.busy === 'takeoff.pdf'} disabled={!online || !!file.busy} onPress={() => get('takeoff.pdf')} icon={(c) => <FileText size={20} color={c} />} />
          </View>
          {file.error ? <Text style={[styles.small, { color: colors.status.error }]}>{file.error}</Text> : null}
          {list.notes.map((n) => <Text key={n} style={[styles.body, text]}>{n}</Text>)}
          {list.rows.length ? <Rows key={`${jobKey}|${floorKey}`} list={list} /> : list.notes.length ? null : <Text style={[styles.body, text]}>Nothing of this is counted there.</Text>}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { gap: spacing.md, marginTop: spacing.sm },
  gap: { gap: spacing.sm },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  left: { alignSelf: 'flex-start' },
  dim: { opacity: 0.45 },
  title: { fontSize: 20, lineHeight: 27, fontWeight: '800' },
  label: { fontSize: 17, lineHeight: 24, fontWeight: '700' },
  body: { fontSize: 18, lineHeight: 26 },
  small: { fontSize: 16, lineHeight: 23 },
  row: { borderRadius: 12, paddingHorizontal: spacing.md, paddingVertical: spacing.sm, gap: 2 },
  rowTop: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', columnGap: spacing.md },
  name: { fontSize: 17, lineHeight: 24, fontWeight: '600', flexShrink: 1, flexGrow: 1, flexBasis: 190 },
  amount: { fontSize: 18, lineHeight: 25, fontWeight: '800' },
});
