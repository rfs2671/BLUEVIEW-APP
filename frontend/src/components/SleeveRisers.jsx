import React, { useEffect, useMemo, useRef, useState } from 'react';
import { View, Pressable, Image, TextInput, StyleSheet, useWindowDimensions } from 'react-native';
import Svg, { Circle, G, Line, Polygon, Rect, Text as SvgText } from 'react-native-svg';
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, Minus, Plus, Zap } from 'lucide-react-native';
import Text from './PlanText';
import { PlanButton, StatusPill, Segmented, useWash } from './PlanUI';
import { planToolsAPI } from '../utils/api';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import { NO_ANSWER, cap, saveErrorText } from '../utils/sleeveDrawing';
import {
  MOST, SIZES, ZOOMS, boxesOf, distances, electricTitle, feetWords, fromWords, inWindow, inchesOf, missingWords, newId, nudged, onPlan, placeAt, placeOfTap, riserBody, riserLine, sizeWords, startPlaces, tradeOptions, windowOf,
} from '../utils/sleeveRisers';
import { LETTER, legendOf, marksIn, nearby } from '../utils/sleeveNear';

// The risers no drawing shows: what the drawing says of electric, on every floor and where nobody can miss it; the risers people put in; and the few steps to
// put one in: tap its place, make it exact, say the pipes and the floors. For somebody who has never used an app: words of 16 points, taps of 48.

const MARK = '#D11A2A';           // on the picture of the plan, which is white paper in both themes
const PAPER = '#FFFFFF';
const LINE = '#1D4E89';

/** `line`: the saves of the card, one after another (utils/sleeveDrawing saveLine); `busy`: what is being saved. */
export default function SleeveRisers({ projectId, set, floors, at, doc, online, line, busy, onShow }) {
  const { colors } = useTheme();
  const wash = useWash();
  const text = { color: colors.text.primary };
  const [edit, setEdit] = useState(null);            // what is being put in or changed
  const [sure, setSure] = useState('');              // "take it out" was tapped once
  const [wrong, setWrong] = useState('');            // why the last save was refused
  const onError = (e) => setWrong(e ? saveErrorText(e) : '');
  const floor = at.key;
  const whole = useRef(null); const steps = useRef(null); const opened = useRef(null);
  const turn = useRef(0);                            // which save of a new riser this is: the last one counts when no answer came to the first
  // The steps opened, or done: the page goes to what is new, and never stands where something else moved to.
  useEffect(() => {
    const was = opened.current; opened.current = edit && edit.key;
    if (onShow && was !== opened.current) onShow(edit ? steps.current : whole.current);
  }, [edit, onShow]);
  useEffect(() => { setEdit(null); setSure(''); setWrong(''); }, [floor, set]);
  const e = doc.electric;
  const rows = doc.added || [];
  const lost = doc.added_open || [];
  if (!e && !at.can_place) return null;
  const can = at.can_place && online;
  const begin = (more) => { onError(null); setSure(''); setEdit({ key: newId(Date.now(), Math.random()), trade: 'electric', ...more }); };
  // left after a save without an answer: it may be on the drawing, so the floor is fetched again and shows it
  const stop = () => { setEdit(null); if (wrong === NO_ANSWER) { onError(null); line.save('riser:look', async () => {}); } };
  const change = (r, more) => begin({ key: `${r.id}:${r.at}`, riser: r, trade: r.trade, ...more });
  const takeOut = (r) => {
    onError(null);
    line.save(`riser:${r.id}`, () => planToolsAPI.removeSleeveRiser(projectId, floor, r.id, set, r.at), onError);
    setSure('');
  };
  const buttons = (r, one) => (
    <View style={styles.wrap}>
      {one}
      {sure === r.id ? (
        <>
          <PlanButton variant="primary" title="Yes, take it out" hint={`Yes, take ${r.no} out of every floor`} busy={busy.includes(`riser:${r.id}`)} disabled={!online} onPress={() => takeOut(r)} />
          <PlanButton title="Keep it" onPress={() => setSure('')} />
        </>
      ) : <PlanButton variant="plain" title="Take it out" hint={`Take ${r.no} out of the drawing`} busy={busy.includes(`riser:${r.id}`)} disabled={!online} onPress={() => setSure(r.id)} />}
      {sure === r.id && r.floors.length > 1 ? <Text style={[styles.small, text]}>{`It goes out of ${r.floors.length} floors.`}</Text> : null}
    </View>
  );
  return (
    <View ref={whole} collapsable={false} style={[styles.box, { backgroundColor: wash }]}>
      {e ? (
        <View style={styles.gap}>
          <StatusPill tone="stop">{`${electricTitle(e)}.`}</StatusPill>
          <Text selectable style={[styles.body, text]}>{e.text}</Text>
        </View>
      ) : null}
      {rows.map((r) => (
        <View key={r.id} style={styles.gap}>
          <Text selectable style={[styles.body, text]}><Text style={styles.strong}>{`${r.no}. ${cap(r.service)}. `}</Text>{riserLine(r)}</Text>
          {r.decide.length ? <Text style={[styles.small, { color: colors.status.error }]}>{`An engineer must decide: number ${r.decide.join(', ')} in the list below.`}</Text> : null}
          {edit && edit.riser && edit.riser.id === r.id ? null : buttons(r, <PlanButton title="Move or change" hint={`Move or change ${r.no}`} disabled={!can} onPress={() => change(r, { from: r.at_pt })} />)}
        </View>
      ))}
      {lost.map((r) => (
        <View key={`open-${r.id}`} style={styles.gap}>
          <Text selectable style={[styles.body, text]}><Text style={styles.strong}>{`${r.no}. ${cap(r.service)}${at.can_place ? ': where is it on this floor?' : ''} `}</Text>{`${cap(r.why)}. No hole is drawn for it here${at.can_place ? '' : ', and there is no plan of this floor to show its place on'}.`}</Text>
          {edit && edit.riser && edit.riser.id === r.id ? null : buttons(r, at.can_place ? <PlanButton title="Show its place" hint={`Show the place of ${r.no} on this floor`} disabled={!can} onPress={() => change(r, { from: r.at_pt, again: true })} /> : null)}
        </View>
      ))}
      {edit ? (
        <View ref={steps} collapsable={false}><RiserEditor key={edit.key} projectId={projectId} set={set} floor={floor} floors={floors} edit={edit} electric={e} online={online} onCancel={stop}
                     onSave={(body) => {
                       onError(null);
                       const id = edit.riser ? edit.riser.id : edit.key;
                       if (!edit.riser) { turn.current += 1; body.turn = turn.current; }
                       return line.save(`riser:${id}`, async () => { await planToolsAPI.saveSleeveRiser(projectId, floor, id, body, set, !edit.riser); setEdit(null); }, onError);
                     }}
                     busy={busy.includes(`riser:${edit.riser ? edit.riser.id : edit.key}`)} /></View>
      ) : at.can_place ? (
        <View style={styles.wrap}>
          <PlanButton big variant="primary" title="Add an electric riser" disabled={!online} onPress={() => begin({})} icon={(c) => <Zap size={22} color={c} />} />
          <PlanButton big title="Add another hole" hint="Add another hole that no drawing shows: fire alarm, low voltage, refrigerant pipe or something else" disabled={!online} onPress={() => begin({ trade: 'fire_alarm', pickTrade: true })} />
        </View>
      ) : null}
      {wrong ? <Text accessibilityLiveRegion="polite" style={[styles.body, { color: colors.status.error }]}>{wrong}</Text> : null}
      {!online ? <Text style={[styles.small, text]}>You are offline. Connect to the internet to add a riser.</Text> : null}
    </View>
  );
}

function RiserEditor({ projectId, set, floor, floors, edit, electric, online, onCancel, onSave, busy }) {
  const { colors } = useTheme();
  const text = { color: colors.text.primary };
  const quiet = { color: colors.text.secondary };
  const r = edit.riser;
  const [map, setMap] = useState(null);
  const [failed, setFailed] = useState(false);
  const [tries, setTries] = useState(0);
  const [s, setS] = useState(() => ({
    at: edit.from || null, moved: !!edit.again && !!edit.from, trade: edit.trade, what: (r && r.what) || '', size: r ? r.size_in : null, sized: !!r, count: r ? r.count : 1, way: r ? r.way : 'across',
    many: !!r && r.floors.length > 1, first: r ? r.floors[0] : floor, last: r ? r.floors[r.floors.length - 1] : floor, onlyHere: !!edit.again, seen: r && r.at,
  }));
  const put = (more) => setS((o) => ({ ...o, ...more }));
  useEffect(() => {
    let live = true;
    setFailed(false);
    planToolsAPI.sleevePlaceMap(projectId, floor, set).then((m) => { if (live) setMap(m); }).catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [projectId, floor, set, tries]);
  const move = (at) => put({ at, moved: true });
  const names = floors.map((f) => ({ key: f.key, label: cap(f.label) }));
  const place = (k) => names.findIndex((f) => f.key === k);
  const here = place(floor);
  const [kept, setKept] = useState([]);               // the questions about its place that were answered "yes, keep it"
  const near = map ? nearby(s, map, r && r.id) : { asks: [], notes: [] };
  const asked = near.asks.map((a) => a.key).join('|');
  useEffect(() => { setKept((k) => (k.every((q) => asked.split('|').includes(q)) ? k : k.filter((q) => asked.split('|').includes(q)))); }, [asked]);      // moved out of it and back in: asked again
  const same = r && !s.moved && ['size', 'count', 'way', 'trade'].every((k) => s[k] === { size: r.size_in, count: r.count, way: r.way, trade: r.trade }[k]);
  const open = same ? [] : near.asks.filter((a) => !kept.includes(a.key));             // a riser that stays as it is was asked about when it was put there
  const missing = missingWords(s) || (open.length ? 'Answer the question about its place first.' : '');
  const starts = s.trade === 'electric' && !s.at ? startPlaces(electric) : [];
  const title = r ? `${r.no}: ${edit.again ? 'show its place on this floor' : 'move or change it'}` : s.trade === 'electric' ? 'Add an electric riser' : 'Add a hole that no drawing shows';
  return (
    <View style={styles.gapBig}>
      <Text style={[styles.title, text]}>{title}</Text>
      {edit.pickTrade ? (
        <View style={styles.gap}>
          <Text style={[styles.label, text]}>What goes through the hole?</Text>
          <Segmented label="What goes through the hole?" value={s.trade} onChange={(trade) => put({ trade })} options={tradeOptions()} minWidth={130} />
          {s.trade === 'other' ? <TextInput value={s.what} onChangeText={(what) => put({ what })} maxLength={40} accessibilityLabel="What goes through the hole, in your words" placeholder="For example: gas vent" placeholderTextColor={colors.text.muted}
                                            style={[styles.input, styles.long, { color: colors.text.primary, borderColor: colors.border.medium }]} /> : null}
        </View>
      ) : null}
      <View style={styles.gap}>
        <Text style={[styles.label, text]}>1. Where is it?</Text>
        {starts.map((p) => <PlanButton key={p.text + p.at_pt.join()} title={`Start at the place named ${p.text}`} onPress={() => move(p.at_pt)} disabled={!map} style={styles.left} />)}
        {failed ? (
          <>
            <Text style={[styles.body, text]}>The plan did not come.</Text>
            <PlanButton title="Try again" onPress={() => setTries((t) => t + 1)} style={styles.left} />
          </>
        ) : !map ? <StatusPill tone="wait">Getting the plan of this floor...</StatusPill> : (
          <Where map={map} at={s.at} onMove={move} mine={r && r.id}>
            <NearWords near={near} asks={open} kept={near.asks.filter((a) => !open.includes(a))} unchecked={(map.near && map.near.not_checked) || []} onKeep={(a) => setKept((k) => [...k, a.key])} />
          </Where>
        )}
      </View>
      <View style={styles.gap}>
        <Text style={[styles.label, text]}>2. How big is one pipe?</Text>
        <View style={styles.wrap}>
          {[...new Set([...SIZES, ...(s.size ? [s.size] : [])])].sort((a, b) => a - b).map((v) => (
            <PlanButton key={v} title={sizeWords(v)} selected={s.size === v} variant={s.size === v ? 'primary' : 'tonal'} onPress={() => put({ size: v, sized: true })} />
          ))}
          <PlanButton title="Size to confirm" hint="I do not know the size. The electrician confirms it" selected={!s.size} variant={!s.size ? 'primary' : 'tonal'} onPress={() => put({ size: null, sized: true })} />
        </View>
      </View>
      <View style={styles.gap}>
        <Text style={[styles.label, text]}>3. How many pipes?</Text>
        <View style={styles.row}>
          <PlanButton title="Less" hint="One pipe less" disabled={s.count <= 1} onPress={() => put({ count: s.count - 1 })} icon={(c) => <Minus size={22} color={c} />} />
          <Text accessibilityLiveRegion="polite" style={[styles.count, text]}>{String(s.count)}</Text>
          <PlanButton title="More" hint="One pipe more" disabled={s.count >= MOST} onPress={() => put({ count: s.count + 1 })} icon={(c) => <Plus size={22} color={c} />} />
        </View>
        {s.count > 1 ? (
          <>
            <Text style={[styles.body, text]}>How do they stand on the plan?</Text>
            <Segmented label="How do they stand on the plan?" value={s.way} onChange={(way) => put({ way })} options={[{ key: 'across', label: 'Side by side' }, { key: 'up', label: 'One above the other' }]} minWidth={150} style={styles.left} />
          </>
        ) : null}
      </View>
      {edit.again ? null : (
        <View style={styles.gap}>
          <Text style={[styles.label, text]}>4. Which floors does it go through?</Text>
          <Segmented label="Which floors does it go through?" value={s.many ? 'many' : 'one'} minWidth={150} style={styles.left}
                     onChange={(v) => put(v === 'many' ? { many: true, first: s.first, last: s.last === s.first && here + 1 < names.length ? names[here + 1].key : s.last } : { many: false, first: floor, last: floor })}
                     options={[{ key: 'one', label: 'Only this floor' }, { key: 'many', label: 'More floors' }]} />
          {s.many ? (
            <>
              <Text style={[styles.body, text]}>From</Text>
              <Segmented label="From which floor" value={s.first} onChange={(first) => put({ first })} options={names.slice(0, here + 1).map((f) => ({ ...f, hint: `From ${f.label}` }))} minWidth={104} />
              <Text style={[styles.body, text]}>To</Text>
              <Segmented label="To which floor" value={s.last} onChange={(last) => put({ last })} options={names.slice(here).map((f) => ({ ...f, hint: `To ${f.label}` }))} minWidth={104} />
              <Text style={[styles.small, quiet]}>It goes straight up. Where the drawings do not show how two floors stand over one another, we ask you for its place on that floor.</Text>
            </>
          ) : null}
          {r && s.moved && s.many ? (
            <>
              <Text style={[styles.body, text]}>Move it where?</Text>
              <Segmented label="Move it where?" value={s.onlyHere ? 'here' : 'all'} onChange={(v) => put({ onlyHere: v === 'here' })} options={[{ key: 'all', label: 'On all its floors' }, { key: 'here', label: 'Only on this floor' }]} minWidth={150} style={styles.left} />
            </>
          ) : null}
        </View>
      )}
      <View style={styles.gap}>
        <Text style={[styles.body, text]}>It is drawn as put in by you, and an engineer has to confirm it.</Text>
        {missing ? <Text style={[styles.body, styles.strong, text]}>{missing}</Text> : null}
        <View style={styles.wrap}>
          <PlanButton big variant="primary" title={r ? 'Save it' : 'Put it on the drawing'} busy={busy} disabled={!!missing || !map || !online} onPress={() => onSave(riserBody(s, map, floor))} />
          <PlanButton big title="Cancel" disabled={busy} onPress={onCancel} />
        </View>
      </View>
    </View>
  );
}

/** What the place stands in or near, at once: a question for what no hole belongs in, the distance to what is close, and what could not be looked at. */
function NearWords({ near, asks, kept, unchecked, onKeep }) {
  const { colors } = useTheme();
  const text = { color: colors.text.primary };
  return (
    <View style={styles.gap}>
      {asks.map((a) => (
        <View key={a.key} accessibilityLiveRegion="assertive" style={[styles.ask, { borderColor: colors.status.error }]}>
          <Text style={[styles.body, styles.strong, { color: colors.status.error }]}>{a.text}</Text>
          {a.from ? <Text style={[styles.small, text]}>{`${a.from.replace(/\.$/, '')}.`}</Text> : null}
          <View style={styles.wrap}>
            <PlanButton variant="primary" title="Yes, keep it here" hint={`Yes, keep it here. ${a.text}`} onPress={() => onKeep(a)} />
          </View>
          <Text style={[styles.small, text]}>If not, tap another place on the plan.</Text>
        </View>
      ))}
      {kept.map((a) => <Text key={a.key} style={[styles.body, text]}>{`${a.text.replace(/ Is that right\?$/, '')} It stays here. An engineer must decide.`}</Text>)}
      {near.notes.map((n) => <Text key={n} accessibilityLiveRegion="polite" style={[styles.body, { color: colors.status.error }]}>{n}</Text>)}
      {unchecked.map((n) => <Text key={n} style={[styles.small, text]}>{n}</Text>)}
    </View>
  );
}

/** The plan to tap: all of it first, then close by where it was tapped; the two distances, seen and typed; and the arrows. */
function Where({ map, at, onMove, mine, children }) {
  const { colors } = useTheme();
  const text = { color: colors.text.primary };
  const win = useWindowDimensions();
  const [wide, setWide] = useState(0);
  const [zoom, setZoom] = useState(at ? 1 : 0);       // which of ZOOMS
  const started = useRef(!!at);
  useEffect(() => { if (at && !started.current) { started.current = true; setZoom(1); } }, [at]);
  const high = Math.round(Math.max(260, Math.min(520, win.height * 0.5, wide ? wide * (map.height / map.width) * 1.25 : 520)));
  const box = useMemo(() => (wide ? windowOf(map, ZOOMS[zoom], at, wide, high) : null), [map, zoom, at, wide, high]);
  const d = distances(at, map);
  const tap = (e) => {
    const n = e.nativeEvent;
    const r = e.currentTarget && e.currentTarget.getBoundingClientRect ? e.currentTarget.getBoundingClientRect() : null;
    if (r && n.clientX == null) return;                 // a key was pressed on it: that is no place
    const to = placeOfTap(map, box, r ? n.clientX - r.left : n.locationX, r ? n.clientY - r.top : n.locationY);
    if (to) { started.current = true; onMove(to); if (!zoom) setZoom(1); }
  };
  const dot = box && at ? inWindow(map, box, at) : null;
  const marks = useMemo(() => {
    if (!box) return [];
    const spot = at ? inWindow(map, box, at) : null;
    return marksIn(map, box, wide, high, { numbers: zoom > 0, mine, keep: spot ? [[spot[0] - 13, spot[1] - 13, spot[0] + 13, spot[1] + 13]] : [] });
  }, [map, box, wide, high, zoom, mine, at]);
  const hidden = zoom ? marks.filter((m) => !m.label).length : 0;
  const bar = (one, upright) => {                       // the grid line it is measured from, and the way to it
    const [fx, fy] = inWindow(map, box, one.foot);
    return (
      <React.Fragment key={upright ? 'x' : 'y'}>
        <View style={[styles.over, upright ? { left: fx - 1, top: 0, width: 2, height: high } : { left: 0, top: fy - 1, width: wide, height: 2 }, { backgroundColor: LINE }]} />
        <View style={[styles.over, upright ? { left: Math.min(fx, dot[0]), top: dot[1] - 1, width: Math.abs(fx - dot[0]), height: 2 } : { left: dot[0] - 1, top: Math.min(fy, dot[1]), width: 2, height: Math.abs(fy - dot[1]) }, { backgroundColor: MARK }]} />
      </React.Fragment>
    );
  };
  const step = (right, down, title, Icon, hint) => <PlanButton title={title} hint={hint} onPress={() => onMove(nudged(at, map, right, down))} icon={(c) => <Icon size={22} color={c} />} style={styles.step} />;
  return (
    <View style={styles.gap}>
      <Text style={[styles.body, text]}>{!at ? 'Tap its place on the plan. The plan then comes closer, and you can tap again.' : 'Tap again to make it exact, or use the arrows.'}</Text>
      <View onLayout={(e) => setWide(Math.round(e.nativeEvent.layout.width))} style={[styles.window, { height: high, borderColor: colors.border.medium }]}>
        {box ? (
          <Pressable onPress={tap} accessibilityRole="button" accessibilityLabel={at ? 'The plan, close by. Tap to move the riser' : 'The plan of this floor. Tap the place of the riser'} style={styles.fill}>
            <Image source={{ uri: map.image }} style={[styles.over, { left: box.left, top: box.top, width: box.w, height: box.h }]} resizeMode="stretch" accessible={false} />
            <Svg width={wide} height={high} style={styles.over}>
              {zoom && map.near ? map.near.areas.map((a, i) => <Polygon key={`a${i}`} points={a.ring.map((p) => inWindow(map, box, p).join(',')).join(' ')} fill={MARK} fillOpacity={0.12} stroke={MARK} strokeWidth={1.5} strokeDasharray="6 4" />) : null}
              {marks.map((m) => (m.label && m.label.far ? <Line key={`l${m.no}`} x1={m.x} y1={m.y} x2={m.label.x + m.label.w / 2} y2={m.label.y + m.label.h / 2} stroke={m.colour} strokeWidth={1.2} /> : null))}
              {marks.map((m) => (m.ring ? <Polygon key={`r${m.no}`} points={m.ring.map((p) => p.join(',')).join(' ')} fill={m.colour} fillOpacity={0.3} stroke={m.colour} strokeWidth={1.5} /> : null))}
              {marks.filter((m) => !m.ring || Math.min(m.w, m.h) <= m.r).map((m) => <Circle key={`c${m.no}`} cx={m.x} cy={m.y} r={m.r - 1} fill={m.colour} fillOpacity={m.r > 12 ? 0.35 : 0.85} stroke={PAPER} strokeWidth={1} />)}
              {marks.map((m) => (m.label ? (
                <G key={`n${m.no}`}>
                  <Rect x={m.label.x} y={m.label.y} width={m.label.w} height={m.label.h} rx={3} fill={PAPER} fillOpacity={0.92} stroke={m.colour} strokeWidth={1} />
                  <SvgText x={m.label.x + m.label.w / 2} y={m.label.y + m.label.h - 5} fontSize={LETTER} fontWeight="700" textAnchor="middle" fill={m.colour}>{m.no}</SvgText>
                </G>
              ) : null))}
            </Svg>
            {dot && d && zoom ? [bar(d.x, true), bar(d.y, false)] : null}
            {dot ? <View style={[styles.over, styles.dot, { left: dot[0] - 11, top: dot[1] - 11 }]}><View style={styles.dotMid} /></View> : null}
          </Pressable>
        ) : null}
      </View>
      {at ? children : null}
      {marks.length ? (
        <View style={styles.wrap}>
          {legendOf(map).map((l) => <View key={l.word} style={styles.key}><View style={[styles.keyDot, { backgroundColor: l.colour }]} /><Text style={[styles.small, text]}>{cap(l.word)}</Text></View>)}
        </View>
      ) : null}
      {hidden ? <Text style={[styles.small, text]}>{`${hidden} ${hidden === 1 ? 'number has' : 'numbers have'} no room here. Come closer to read ${hidden === 1 ? 'it' : 'them'}.`}</Text> : null}
      {at ? (
        <>
          <View style={styles.wrap}>
            <PlanButton title="Closer" disabled={zoom >= ZOOMS.length - 1} onPress={() => setZoom(zoom + 1)} />
            <PlanButton title="Further away" disabled={!zoom} onPress={() => setZoom(zoom - 1)} />
          </View>
          {d ? (
            <View style={styles.gap}>
              <Text style={[styles.body, styles.strong, text]}>How far from the grid lines, to the middle of it</Text>
              <Distance one={d.x} map={map} onSet={(inches) => { const to = placeAt({ ...d, x: { ...d.x, inches } }, map); if (onPlan(to, map)) onMove(to); }} />
              <Distance one={d.y} map={map} onSet={(inches) => { const to = placeAt({ ...d, y: { ...d.y, inches } }, map); if (onPlan(to, map)) onMove(to); }} />
            </View>
          ) : <Text style={[styles.body, text]}>No grid lines could be read here, so we cannot show a distance. Put it as near as you can.</Text>}
          <View style={styles.gap}>
            <Text style={[styles.body, text]}>Move it 1 inch</Text>
            <View style={styles.wrap}>
              {step(-1, 0, 'Left', ArrowLeft, 'Move it 1 inch left')}
              {step(1, 0, 'Right', ArrowRight, 'Move it 1 inch right')}
              {step(0, -1, 'Up', ArrowUp, 'Move it 1 inch up')}
              {step(0, 1, 'Down', ArrowDown, 'Move it 1 inch down')}
            </View>
          </View>
        </>
      ) : null}
    </View>
  );
}

/** One distance: read it, or type feet and inches. */
function Distance({ one, map, onSet }) {
  const { colors } = useTheme();
  const text = { color: colors.text.primary };
  const now = boxesOf(one.inches);
  const [typed, setTyped] = useState(null);           // null: as it stands
  useEffect(() => { setTyped(null); }, [one.inches, one.grid, one.side]);
  const v = typed || now;
  const inches = typed ? inchesOf(v.feet, v.inches) : null;
  const use = () => { if (inches != null) onSet(inches); };
  const field = (k, word) => (
    <View style={styles.row}>
      <TextInput value={v[k]} onChangeText={(t) => setTyped({ ...v, [k]: t })} onSubmitEditing={use} keyboardType={k === 'feet' ? 'number-pad' : 'default'} returnKeyType="done" maxLength={8} selectTextOnFocus
                 accessibilityLabel={`${word}, ${fromWords(one, map)}`} style={[styles.input, { color: colors.text.primary, borderColor: colors.border.medium }]} />
      <Text style={[styles.body, text]}>{word}</Text>
    </View>
  );
  return (
    <View style={styles.gapSmall}>
      <Text accessibilityLiveRegion="polite" style={[styles.body, text]}><Text style={styles.strong}>{feetWords(one.inches)}</Text>{` ${fromWords(one, map)}`}</Text>
      <View style={styles.wrap}>
        {field('feet', 'feet')}
        {field('inches', 'inches')}
        {typed ? <PlanButton variant="primary" title="Use this" hint={`Use ${v.feet || 0} feet ${v.inches || 0} inches ${fromWords(one, map)}`} disabled={inches == null} onPress={use} /> : null}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  box: { borderRadius: 16, padding: spacing.md, gap: spacing.md },
  gap: { gap: spacing.sm },
  gapSmall: { gap: 4 },
  gapBig: { gap: spacing.lg },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm, alignItems: 'center' },
  row: { flexDirection: 'row', gap: spacing.sm, alignItems: 'center' },
  left: { alignSelf: 'flex-start', maxWidth: '100%' },
  body: { fontSize: 18, lineHeight: 26 },
  small: { fontSize: 16, lineHeight: 24 },
  strong: { fontWeight: '700' },
  label: { fontSize: 18, lineHeight: 26, fontWeight: '700' },
  title: { fontSize: 21, lineHeight: 28, fontWeight: '800' },
  count: { fontSize: 24, lineHeight: 32, fontWeight: '800', minWidth: 40, textAlign: 'center' },
  input: { minHeight: 52, width: 100, borderWidth: 1, borderRadius: 12, paddingHorizontal: spacing.md, fontSize: 18 },
  long: { width: '100%', maxWidth: 420 },
  step: { minWidth: 104 },
  window: { width: '100%', borderWidth: 1, borderRadius: 12, overflow: 'hidden', backgroundColor: PAPER },
  fill: { flex: 1, overflow: 'hidden' },
  over: { position: 'absolute', pointerEvents: 'none' },
  ask: { borderWidth: 2, borderRadius: 12, padding: spacing.md, gap: spacing.sm },
  key: { flexDirection: 'row', alignItems: 'center', gap: 6, marginRight: spacing.sm },
  keyDot: { width: 14, height: 14, borderRadius: 7, borderWidth: 1, borderColor: PAPER },
  dot: { width: 22, height: 22, borderRadius: 11, borderWidth: 3, borderColor: MARK, alignItems: 'center', justifyContent: 'center' },
  dotMid: { width: 4, height: 4, borderRadius: 2, backgroundColor: MARK },
});
