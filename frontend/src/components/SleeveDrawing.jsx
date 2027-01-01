import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { View, Pressable, StyleSheet, useWindowDimensions } from 'react-native';
import { ChevronDown, ChevronUp, Download, FileSpreadsheet, FileText, PencilRuler } from 'lucide-react-native';
import Text from './PlanText';
import { PlanButton, StatusPill, Segmented, useWash } from './PlanUI';
import ZoomPicture from './ZoomPicture';
import SleeveRisers from './SleeveRisers';
import { AnswerBox, AnswerProgress, SaidStrip, ToldLine } from './ProblemAnswers';
import useProblemAnswers from '../hooks/useProblemAnswers';
import useAnswersInTurn, { usePictureRoom } from '../hooks/useAnswersInTurn';
import { isAnswered, normalizeSaid, saidLine, toldTogether } from '../utils/problemAnswers';
import { planToolsAPI } from '../utils/api';
import { keepLast, lastKey, readLast } from '../utils/lastKnown';
import { everyPlan, lookedPlan, lookedWords, nextToLook, withLooked } from '../utils/lookedAt';
import { useTheme } from '../context/ThemeContext';
import { spacing } from '../styles/theme';
import {
  DRAFT_LINE, DROPS_LINE, HOLE_WORDS, LIST_COMING, OUTLETS_LINE, PLACE_WORDS, RULE_TITLE, answeredLine, cap, comparisonLine, dropLine, dropsThrough, ductLine, ductTables, endsAnswer, fileErrorText, filePath, firstFloor, floorLine, floorOptions, leftOpen, lookedChoices, noFloorSheets, outletLine, ownSheets, pageWords, pagesToLook, questionPages, revisionOf, ruleChoices, ruleIs, ruleLine, ruleWhy, saveErrorText, saveLine, shownOnPlan, spreadBox, stillAsked,
} from '../utils/sleeveDrawing';

// Takeoff & Model -> "Sleeve drawing": pick a floor and its sheet is there, picture first; under it the one choice to make (how big the holes are),
// what an engineer must decide, what the plans do not say, and the files. The server makes the drawing (backend lib/plan_sleeve_sheet.py) from what the
// reading kept; this only shows it. For somebody who has never used an app: every word 16 points or more, every tap 48 or more.

const FEW = 6;
const EMPTY = { state: 'loading', uri: '', width: 0, height: 0, pages: 1, title: '' };

// `opened`: goes up when a button elsewhere on the page opens this one. `onShow(node)`: brings what is inside to the top of the screen when it opens.
function Fold({ title, children, start = false, opened = 0, onShow }) {
  const { colors } = useTheme();
  const wash = useWash();
  const [open, setOpen] = useState(start);
  useEffect(() => { if (opened) setOpen(true); }, [opened]);
  const body = useRef(null);
  useEffect(() => {
    if (!open || !onShow) return undefined;
    const t = setTimeout(() => { if (body.current) onShow(body.current); }, 80);
    return () => clearTimeout(t);
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <View style={[styles.fold, { backgroundColor: wash }]}>
      <Pressable onPress={() => setOpen((o) => !o)} accessibilityRole="button" accessibilityState={{ expanded: open }} style={styles.foldHead}>
        <Text style={[styles.label, styles.grow, { color: colors.text.primary }]}>{title}</Text>
        {open ? <ChevronUp size={22} color={colors.text.secondary} /> : <ChevronDown size={22} color={colors.text.secondary} />}
      </Pressable>
      {open ? <View ref={body} style={styles.foldBody}>{children}</View> : null}
    </View>
  );
}

// One picture of the floor. The sharp one is fetched only when somebody opens it.
function FloorPicture({ projectId, floor, set, view, page, rev, label, bigName, onPages, maxHeight, line, small, next, onShown }) {
  const { colors } = useTheme();
  const [img, setImg] = useState(small ? { ...EMPTY, width: 270, height: 200 } : EMPTY);       // the room of a question's picture is kept while it comes: the page does not jump
  const [sharp, setSharp] = useState('');
  const [tries, setTries] = useState(0);
  const live = useRef(0);
  const ahead = useRef({});
  useEffect(() => {
    const mine = (live.current += 1);
    setImg((o) => ({ ...EMPTY, width: o.width, height: o.height }));
    setSharp('');
    const get = (n) => { const k = `${floor}:${set}:${view}:${line}:${rev}:${n}`; if (ahead.current.k !== k) ahead.current = { k, r: planToolsAPI.sleevePicture(projectId, floor, { set, view, page: n, line }) }; return ahead.current.r; };
    get(page)
      .then((r) => {
        if (mine !== live.current) return;
        setImg({ state: 'ok', page, uri: r.image, width: r.width, height: r.height, title: r.title });
        if (onPages) onPages(r.pages || 1);
        if (next) get(next).catch(() => { ahead.current = {}; });                        // the next one is there when it is asked for
      })
      .catch(() => { ahead.current = {}; if (mine === live.current) setImg({ ...EMPTY, state: 'failed' }); });
    return () => { live.current += 1; };
  }, [projectId, floor, set, view, page, rev, tries, onPages, line]); // eslint-disable-line react-hooks/exhaustive-deps
  const wanted = useRef('');
  const getSharp = () => {
    const mine = live.current;
    if (sharp || wanted.current === img.uri) return;
    wanted.current = img.uri;
    planToolsAPI.sleevePicture(projectId, floor, { set, view, page, large: true, line })
      .then((r) => { if (mine === live.current) setSharp(r.image); }).catch(() => { wanted.current = ''; });
  };
  if (img.state === 'failed') {
    return small ? <ZoomPicture state="failed" failWords="No picture of this place." onRetry={() => setTries((t) => t + 1)} label="" /> : (
      <View style={styles.gap}>
        <Text style={[styles.body, { color: colors.text.primary }]}>The picture did not come.</Text>
        <PlanButton title="Try again" onPress={() => setTries((t) => t + 1)} style={styles.left} />
      </View>
    );
  }
  return (
    <ZoomPicture uri={img.uri} bigUri={sharp} onOpen={getSharp} state={img.state} width={img.width} height={img.height} maxHeight={maxHeight} startZoom={small ? 1 : 2} startMiddle noBigButton={small}
                 label={label} bigName={bigName} waiting="Drawing the sheet..." title={label}
                 onShown={onShown ? (uri) => { if (img.page === page && uri === img.uri) onShown(); } : undefined} />
  );
}

const ruleKey = (v) => `rule:${v == null ? 'own' : v}`;

function RuleBox({ rule, busy, onPick, onCancel }) {
  const { colors } = useTheme();
  const wash = useWash();
  return (
    <View style={[styles.ask, { backgroundColor: wash }]}>
      <Text style={[styles.askTitle, { color: colors.text.primary }]}>{RULE_TITLE}</Text>
      <Text style={[styles.body, { color: colors.text.primary }]}>{ruleWhy(rule)}</Text>
      <View style={styles.wrap}>
        {ruleChoices(rule).map((c) => (
          <View key={ruleKey(c.add_in)} style={styles.choice}>
            <PlanButton big variant={c.suggested && rule.needed ? 'primary' : 'tonal'} selected={!rule.needed && ruleIs(rule, c.add_in)} title={c.label} hint={c.hint}
                        busy={busy === ruleKey(c.add_in)} disabled={busy != null && busy !== ruleKey(c.add_in)} onPress={() => onPick(c.add_in)} />
            {c.suggested ? <Text style={[styles.small, { color: colors.text.secondary }]}>{"The app's suggestion, not the engineer's"}</Text> : null}
          </View>
        ))}
      </View>
      {onCancel ? <PlanButton title="Keep it as it is" variant="plain" onPress={onCancel} style={styles.left} /> : null}
    </View>
  );
}

// A question about places, with the drawing itself round each of them: one place, one riser or a few pipe ends to a page. The words, the picture and every answer are
// on a phone's screen together. One answer holds for all of its places ("Do they end at the fixtures?"), or the numbers of those it is true for.
const AROUND = 68 + 2 * spacing.md + 5 * spacing.sm;         // Back and the page's name; the edges of the card and the room between its parts
export function PlaceQuestion({ q, picture, busy, onAnswer, made, looked, onLooked }) {
  const { colors } = useTheme();
  const { height } = useWindowDimensions();
  const [at, setAt] = useState(0);
  const [marking, setMarking] = useState(false);
  const [why, setWhy] = useState(false);
  const [picked, setPicked] = useState(() => new Set());
  const [high, setHigh] = useState({});
  useEffect(() => { setPicked(new Set()); setMarking(false); setAt(0); }, [q.shown]);
  const text = { color: colors.text.primary };
  const flip = (id) => setPicked((s) => { const t = new Set(s); if (t.has(id)) t.delete(id); else t.add(id); return t; });
  const measure = (k) => (e) => { const h = Math.round(e.nativeEvent.layout.height); setHigh((o) => (Math.abs((o[k] || 0) - h) > 2 ? { ...o, [k]: h } : o)); };
  const pages = questionPages(q);
  const i = Math.min(at, pages.length - 1);
  const p = pages[i];
  const ends = q.kind === 'ends', drops = q.kind === 'drops';
  const cards = pagesToLook(q, made);
  const seen = lookedChoices(q, cards.plans, looked);
  const say = (value) => onAnswer(q.id, value, q.shown, drops ? seen : undefined);
  // one answer for all of them only when each was on the screen: until then the main button goes to the next one nobody looked at
  const strict = drops || pages.length > 1;
  const unseen = strict ? nextToLook(cards, looked, i) : -1;
  const allSeen = !strict || everyPlan(cards, looked);
  const unopened = q.choices.filter((c) => !seen.includes(c.id) && !picked.has(c.id)).length;
  const guided = unseen >= 0 && !marking;
  const tap = p.choices.length > 0 && (ends || marking);
  const room = Math.max(150, Math.min(420, height - AROUND - (high.over || 80) - (high.under || 260)));
  const third = styles.third;
  return (
    <View style={styles.gap}>
      <View onLayout={measure('over')} style={styles.gap}>
        <Text style={[styles.strong, text]}>{q.text}</Text>
      </View>
      {picture(i + 1, `${p.sheet}, ${p.floor}`, room, i + 1 < pages.length ? i + 2 : null, () => onLooked(cards.plans[i], cards.plans))}
      <View onLayout={measure('under')} style={styles.gap}>
        <View style={styles.pager}>
          {pages.length > 1 ? <PlanButton title="Before" disabled={i <= 0} onPress={() => setAt(i - 1)} hint="The picture before" style={styles.turn} /> : null}
          <Text style={[styles.small, styles.grow, pages.length > 1 && styles.middle, text]}>{pageWords(p, i, pages.length)}</Text>
          {pages.length > 1 && !guided ? <PlanButton title="Next" disabled={i >= pages.length - 1} onPress={() => setAt(i + 1)} hint="The next picture" style={styles.turn} /> : null}
        </View>
        {tap ? (
          <>
            <Text style={[styles.small, text]}>{ends ? 'Tap the numbers that go through the slab.' : 'Tap the numbers that go through the floor. The others end at their fixtures.'}{marking ? leftOpen(unopened) : ''}</Text>
            <View style={styles.chips}>
              {p.choices.map((c) => (
                <PlanButton key={c.id} title={String(c.n)} hint={`Number ${c.n}, ${c.service}${picked.has(c.id) ? (ends ? ', picked' : ', goes through') : ''}`} selected={picked.has(c.id)}
                            variant={picked.has(c.id) ? 'primary' : 'tonal'} onPress={() => flip(c.id)} style={styles.chip} disabled={busy} />
              ))}
            </View>
          </>
        ) : p.choices.length && p.choices[0].note ? <Text selectable style={[styles.small, text]}>{p.choices.map((c) => `${c.n}: ${c.service}`).join(', ')}</Text> : null}
        {guided ? <PlanButton variant="primary" title={`Next place (${lookedWords(cards, looked)})`} disabled={busy} onPress={() => setAt(unseen)} /> : null}
        {!guided && !marking && !allSeen && pages.length > 1 ? <Text style={[styles.small, text]}>{lookedWords(cards, looked)}</Text> : null}
        {ends && guided ? null : ends ? (
          <View style={styles.answers}>
            {picked.size ? <PlanButton variant="primary" title={`Draw these ${picked.size}`} busy={busy} disabled={!allSeen} onPress={() => say(endsAnswer(q.choices, picked))} style={third} />
              : <PlanButton title="All of them" disabled={busy || !allSeen} onPress={() => say('all')} style={third} />}
            <PlanButton title="None of them" disabled={busy || !allSeen} onPress={() => say('none')} style={third} />
          </View>
        ) : marking ? (
          <View style={styles.answers}>
            <PlanButton variant="primary" title={picked.size ? `${picked.size} of ${q.choices.length} ${picked.size === 1 ? 'goes' : 'go'} through` : 'None picked yet'} disabled={!picked.size} busy={busy} onPress={() => say(dropsThrough(q.choices, picked))} style={third} />
            <PlanButton title="Back" disabled={busy} onPress={() => setMarking(false)} style={third} />
          </View>
        ) : drops ? (
          <View style={styles.answers}>
            {guided ? null : <PlanButton title={q.choices.length > 1 ? 'Yes, all' : 'Yes'} busy={busy} disabled={!allSeen} onPress={() => say('yes')} hint={`Yes: no hole. ${q.text}`} style={third} />}
            <PlanButton title={q.choices.length > 1 ? 'Not all' : 'No'} disabled={busy} onPress={() => (q.choices.length > 1 ? setMarking(true) : say([q.choices[0].id]))} hint={`Not all: mark the ones that go through. ${q.text}`} style={third} />
            <PlanButton title="Not sure" disabled={busy} onPress={() => say('not_sure')} hint={`Not sure, leave them to confirm. ${q.text}`} style={third} />
          </View>
        ) : (
          <View style={styles.answers}>
            {guided ? null : <PlanButton title="Yes" disabled={busy || !allSeen} onPress={() => say('yes')} style={third} hint={`Yes. ${q.text}`} />}
            {guided ? null : <PlanButton title="No" disabled={busy || !allSeen} onPress={() => say('no')} style={third} hint={`No. ${q.text}`} />}
            <PlanButton title="Not sure" disabled={busy} onPress={() => say('not_sure')} style={third} hint={`Not sure, leave it to confirm. ${q.text}`} />
          </View>
        )}
      </View>
      {q.why ? <PlanButton variant="plain" title={why ? 'Close' : 'Why we ask'} hint={`Why we ask. ${q.text}`} onPress={() => setWhy((w) => !w)} style={styles.left} /> : null}
      {why ? <Text style={[styles.small, { color: colors.text.secondary }]}>{`${cap(q.why)}.`}</Text> : null}
    </View>
  );
}

// A question with no place on a plan to show (a rule for the whole set, the size on a riser diagram), or one from a server that does not send its pictures.
function Question({ q, picture, busy, onAnswer }) {
  const { colors } = useTheme();
  const [picked, setPicked] = useState(() => new Set());
  useEffect(() => { setPicked(new Set()); }, [q.shown]);      // other places: nothing of them is picked yet
  const say = (value) => onAnswer(q.id, value, q.shown);
  const flip = (id) => setPicked((s) => { const t = new Set(s); if (t.has(id)) t.delete(id); else t.add(id); return t; });
  return (
    <View style={styles.gap}>
      <Text style={[styles.strong, { color: colors.text.primary }]}>{q.n ? `Place ${q.n} on the picture: ${q.text}` : q.text}</Text>
      {q.why ? <Text style={[styles.small, { color: colors.text.secondary }]}>{`Why we ask: ${q.why}.`}</Text> : null}
      {picture}
      {q.kind === 'ends' ? (
        <>
          <Text style={[styles.body, { color: colors.text.primary }]}>Tap the numbers that go through the slab.</Text>
          <View style={styles.chips}>
            {q.choices.map((c) => (
              <PlanButton key={c.id} title={String(c.n)} hint={`Number ${c.n}, ${c.service}${picked.has(c.id) ? ', picked' : ''}`} selected={picked.has(c.id)}
                          variant={picked.has(c.id) ? 'primary' : 'tonal'} onPress={() => flip(c.id)} style={styles.chip} disabled={busy} />
            ))}
          </View>
          <View style={styles.wrap}>
            <PlanButton big variant="primary" title={picked.size ? `Draw these ${picked.size}` : 'Draw the picked ones'} disabled={!picked.size} busy={busy} onPress={() => say(endsAnswer(q.choices, picked))} />
            <PlanButton big title="All of them" disabled={busy} onPress={() => say('all')} />
            <PlanButton big title="None of them" disabled={busy} onPress={() => say('none')} />
          </View>
        </>
      ) : (
        <View style={styles.wrap}>
          <PlanButton big title="Yes" disabled={busy} onPress={() => say('yes')} style={styles.yes} hint={`Yes. ${q.text}`} />
          <PlanButton big title="No" disabled={busy} onPress={() => say('no')} style={styles.yes} hint={`No. ${q.text}`} />
          <PlanButton big title="Not sure" disabled={busy} onPress={() => say('not_sure')} style={styles.yes} hint={`Not sure, leave it to confirm. ${q.text}`} />
        </View>
      )}
    </View>
  );
}

function FileButton({ title, path, deliver, icon, variant, disabled, big = true }) {
  const { colors } = useTheme();
  const [s, setS] = useState({ busy: false, error: '' });
  const go = async () => {
    setS({ busy: true, error: '' });
    try { await deliver(path); setS({ busy: false, error: '' }); } catch (e) { setS({ busy: false, error: fileErrorText(e) }); }
  };
  return (
    <View style={styles.file}>
      <PlanButton big={big} title={title} variant={variant} busy={s.busy} disabled={disabled} onPress={go} icon={icon} />
      {s.error ? <Text style={[styles.small, { color: colors.status.error }]}>{s.error}</Text> : null}
    </View>
  );
}

/** Nobody asked for the drawing yet: what it would be, and the button that asks. A job that has its own is told so first. */
export function SleeveAsk({ projectId, data, online, onAsked }) {
  const { colors } = useTheme();
  const [s, setS] = useState({ busy: false, error: '' });
  const own = ownSheets(data);
  const text = { color: colors.text.primary };
  const ask = async () => {
    setS({ busy: true, error: '' });
    try { await planToolsAPI.askSleeves(projectId); await onAsked(); setS({ busy: false, error: '' }); } catch (e) { setS({ busy: false, error: saveErrorText(e) }); }
  };
  return (
    <View style={styles.gapBig}>
      {own.length ? (
        <View style={styles.gap}>
          <Text style={[styles.askTitle, text]}>This job already has a sleeve drawing</Text>
          {own.map((t) => <Text key={t} selectable style={[styles.body, text]}>{t}</Text>)}
          <Text style={[styles.body, text]}>You do not need a new one. The app compares yours with the plans: see Problems to check.</Text>
        </View>
      ) : <Text style={[styles.askTitle, text]}>No sleeve drawing has been made yet</Text>}
      {data.can === false ? null : (
        <View style={styles.gap}>
          <Text style={[styles.body, text]}>{HOLE_WORDS}</Text>
          <Text style={[styles.body, text]}>{PLACE_WORDS}</Text>
          <Text style={[styles.body, text]}>It is a draft. An engineer has to check it before anybody builds from it.</Text>
          <PlanButton big variant={own.length ? 'tonal' : 'primary'} title={own.length ? 'Make a draft anyway' : 'Make the sleeve drawing'} busy={s.busy} disabled={!online}
                      onPress={ask} style={styles.left} icon={(c) => <PencilRuler size={22} color={c} />} />
          {!online ? <Text style={[styles.small, text]}>You are offline. Connect to the internet to make it.</Text> : null}
          {s.error ? <Text accessibilityLiveRegion="polite" style={[styles.body, { color: colors.status.error }]}>{s.error}</Text> : null}
        </View>
      )}
    </View>
  );
}

/** `data`: the floors (list_payload); `set`: which drawings, or null for the server's first; `deliver(path)`: saves or shares a file;
 *  `onChanged()`: a rule or an answer was saved, the floors are to be fetched again. */
export default function SleeveDrawing({ projectId, data, set, from, online, deliver, onChanged, who = '', onShow }) {
  const { colors } = useTheme();
  const win = useWindowDimensions();
  const wash = useWash();
  const [picked, setPicked] = useState(null);
  const floors = data.floors || [];
  const floor = floors.some((f) => f.key === picked) ? picked : firstFloor(floors);
  const at = floors.find((f) => f.key === floor);
  const [view, setView] = useState('plan');
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(1);
  const [saved, setSaved] = useState(0);
  const rev = revisionOf(data, saved);      // a new reading, or something saved here: the floor and its pictures are fetched again
  const [one, setOne] = useState({ state: 'loading', doc: null });
  const [busy, setBusy] = useState([]);           // what is being saved: ids of questions, or the hole size
  const [asked, setAsked] = useState(0);          // a button over the questions opened them
  const [given, setGiven] = useState({});         // the questions answered here a moment ago: gone at once, back when the save is refused
  const [error, setError] = useState('');
  const [change, setChange] = useState(false);
  const [all, setAll] = useState(false);
  const [tries, setTries] = useState(0);
  // the pictures of questions that were on the screen, also on the last visit
  const [looked, setLooked] = useState({});
  const lookedKey = lastKey(who, projectId, 'sleeve-places-looked-at');
  useEffect(() => {
    let live = true;
    setLooked({});
    readLast(lookedKey).then((l) => { if (live && l && typeof l.data === 'object') setLooked((now) => ({ ...l.data, ...now })); });
    return () => { live = false; };
  }, [lookedKey]);
  const onLooked = useCallback((p, plans) => setLooked((now) => {
    if (lookedPlan(p, now)) return now;
    const next = withLooked(now, p.key, p.picture, plans);
    keepLast(lookedKey, next);
    return next;
  }), [lookedKey]);

  useEffect(() => { setPage(1); setPages(1); setAll(false); setError(''); setGiven({}); setAsked(0); }, [floor, set, data.made_at]);
  useEffect(() => {
    let live = true;
    setOne((o) => (o.doc && o.doc.key === floor ? o : { state: 'loading', doc: null }));
    if (floor != null) {
      planToolsAPI.sleeveFloor(projectId, floor, set).then((doc) => { if (live) { setOne({ state: 'ok', doc, rev }); setGiven({}); } })
        .catch(() => { if (live) setOne({ state: 'failed', doc: null }); });
    }
    return () => { live = false; };
  }, [projectId, floor, set, rev, tries]);
  const gotPages = useCallback((k) => setPages(k), []);

  const changed = useRef(onChanged);
  changed.current = onChanged;
  const [line] = useState(() => saveLine({ onBusy: setBusy, onDone: async () => { setSaved((r) => r + 1); if (changed.current) await changed.current(); } }));
  const pickRule = (v) => {
    setError('');
    return line.save(ruleKey(v), async () => { await planToolsAPI.sleeveRule(projectId, v); setChange(false); }, (e) => setError(saveErrorText(e)));
  };
  const spread = spreadBox(data);
  const pickSpread = (on) => {
    setError('');
    return line.save('spread', () => planToolsAPI.sleeveSpread(projectId, on, set), (e) => setError(saveErrorText(e)));
  };
  const answer = (id, value, shown, seen) => {
    setError('');
    const drop = () => setGiven(({ [id]: _gone, ...rest }) => rest);
    if (value == null) drop(); else setGiven((g) => ({ ...g, [id]: shown || '' }));
    return line.save(`${floor}:${id}`, () => planToolsAPI.sleeveAnswer(projectId, floor, id, value, set, shown, seen), (e) => { drop(); setError(saveErrorText(e)); });
  };

  const text = { color: colors.text.primary };
  const quiet = { color: colors.text.secondary };
  const rule = data.rule || {};
  const doc = one.doc;
  const drawn = !!(at && at.drawn);
  const tall = Math.max(260, Math.min(720, Math.round(win.height * 0.72)));
  const asks = doc ? stillAsked(doc.questions, given) : [];
  const saving = busy.some((k) => !k.startsWith('rule:') && !k.startsWith('riser:') && k !== 'spread');
  const ruleBusy = busy.find((k) => k.startsWith('rule:')) || null;
  const placed = asks.some((q) => q.kind !== 'ends' && q.n && !shownOnPlan(q));
  const name = at ? cap(at.label) : '';

  return (
    <View style={styles.gapBig}>
      <StatusPill tone="warn">{DRAFT_LINE}</StatusPill>
      {from ? <Text style={[styles.body, text]}>{`From: ${from}`}</Text> : null}
      {data.read_again ? <StatusPill tone="warn">{data.read_again}</StatusPill> : null}
      {data.last_reading_failed ? <Text style={[styles.body, text]}>The last reading could not make this drawing. This one is from the reading before it.</Text> : null}
      {ownSheets(data).length ? <Text style={[styles.body, text]}>{`This job also has its own: ${ownSheets(data).join('; ')}.`}</Text> : null}
      {noFloorSheets(data) ? <Text style={[styles.body, text]}>{noFloorSheets(data)}</Text> : null}
      {floors.length ? <View style={styles.gap}>
        <Text style={[styles.label, text]}>Which floor?</Text>
        <Segmented label="Which floor?" value={floor} onChange={setPicked} options={floorOptions(floors)} minWidth={104} />
        <Text style={[styles.body, text]}>{`${name}: ${floorLine(at)}`}</Text>
      </View> : null}
      {(data.lacks || []).map((t) => <Text key={t} style={[styles.small, text]}>{t}</Text>)}
      {doc && at && doc.key === floor ? (doc.lacks || []).map((x) => <Text key={x.text} selectable style={[styles.body, text, x.sure && styles.strong, x.sure && { color: colors.status.error }]}>{x.text}</Text>) : null}

      {drawn ? (
        <View style={styles.gap}>
          <Segmented label="What to look at" value={view} onChange={(v) => { setView(v); setPage(1); }} minWidth={130} style={styles.views}
                     options={[{ key: 'plan', label: 'The plan' }, { key: 'sheet', label: 'The whole sheet' }]} />
          <FloorPicture projectId={projectId} floor={floor} set={set} view={view} page={view === 'sheet' ? page : 1} rev={rev} onPages={gotPages} maxHeight={tall}
                        label={`${name}, sleeve drawing${view === 'sheet' && pages > 1 ? `, sheet ${page} of ${pages}` : ''}`} bigName="Make it bigger" />
          {view === 'sheet' && pages > 1 ? (
            <View style={styles.wrap}>
              <PlanButton title="Sheet before" disabled={page <= 1} onPress={() => setPage(page - 1)} />
              <Text style={[styles.label, styles.pageWord, text]}>{`Sheet ${page} of ${pages}`}</Text>
              <PlanButton title="Next sheet" disabled={page >= pages} onPress={() => setPage(page + 1)} />
            </View>
          ) : null}
        </View>
      ) : doc && doc.reason ? (
        <Text style={[styles.body, text]}>{`No plan of this floor could be drawn. ${cap(doc.reason).replace(/\.+$/, '')}.`}</Text>
      ) : null}
      {doc && drawn && doc.dims_why ? <Text style={[styles.body, text]}>{`No dimensions on this floor: ${doc.dims_why}. The holes are drawn, but cannot be measured from grid lines.`}</Text> : null}

      {doc && at && doc.key === floor ? <SleeveRisers projectId={projectId} set={set} floors={floors} at={at} doc={doc} online={online} line={line} busy={busy} onShow={onShow} /> : null}

      {rule.needed || change ? <RuleBox rule={rule} busy={ruleBusy} onPick={pickRule} onCancel={change ? () => setChange(false) : null} />
        : ruleLine(rule) ? (
          <View style={styles.ruleRow}>
            <Text style={[styles.body, styles.grow, text]}>{ruleLine(rule)}</Text>
            <PlanButton title="Change" hint="Change the hole size" onPress={() => setChange(true)} />
          </View>
        ) : null}
      {spread ? (
        <View style={[styles.ask, { backgroundColor: wash }]}>
          {spread.on ? <StatusPill tone="warn">{spread.title}</StatusPill> : <Text style={[styles.askTitle, text]}>{spread.title}</Text>}
          <Text style={[styles.body, text]}>{spread.text}</Text>
          {spread.button ? <PlanButton big variant="tonal" title={spread.button} busy={busy.includes('spread')} disabled={!online} onPress={() => pickSpread(!spread.on)} style={styles.left} /> : null}
        </View>
      ) : null}
      {error ? <Text accessibilityLiveRegion="polite" style={[styles.body, { color: colors.status.error }]}>{error}</Text> : null}

      {floors.length ? <View style={styles.gap}>
        <Text style={[styles.label, text]}>{`Download ${name}`}</Text>
        <View style={styles.wrap}>
          <FileButton title="PDF drawing" variant={rule.needed ? 'tonal' : 'primary'} path={filePath(floor, 'sheet.pdf', set)} deliver={deliver} disabled={!online} icon={(c) => <FileText size={20} color={c} />} />
          <FileButton title="Excel list" path={filePath(floor, 'schedule.xlsx', set)} deliver={deliver} disabled={!online} icon={(c) => <FileSpreadsheet size={20} color={c} />} />
          <FileButton title="CAD file (DXF)" path={filePath(floor, 'drawing.dxf', set)} deliver={deliver} disabled={!online || !drawn} icon={(c) => <PencilRuler size={20} color={c} />} />
        </View>
        {floors.length > 1 ? (
          <View style={styles.wrap}>
            <FileButton big={false} title="All floors, PDF" path={filePath(null, 'sheet.pdf', set)} deliver={deliver} disabled={!online} icon={(c) => <Download size={20} color={c} />} />
            <FileButton big={false} title="All floors, Excel" path={filePath(null, 'schedule.xlsx', set)} deliver={deliver} disabled={!online} icon={(c) => <Download size={20} color={c} />} />
          </View>
        ) : null}
        {!online ? <Text style={[styles.small, quiet]}>You are offline. Connect to the internet to download.</Text> : null}
      </View> : null}

      {one.state === 'failed' ? (
        <View style={styles.gap}>
          <Text style={[styles.body, text]}>The list for this floor did not come.</Text>
          <PlanButton title="Try again" onPress={() => setTries((t) => t + 1)} style={styles.left} />
        </View>
      ) : floors.length && one.state === 'loading' ? <StatusPill tone="wait">{LIST_COMING}</StatusPill> : null}

      {doc ? (
        <>
          {doc.decide.length ? (
            <Decide key={`${set || ''}:${floor}`} projectId={projectId} floor={floor} set={set || data.set || null} doc={doc} name={name} drawn={drawn} rev={one.rev} who={who} online={online}
                    all={all} onAll={() => setAll((x) => !x)} onShow={onShow} onSettled={() => setTries((t) => t + 1)} />
          ) : null}
          {drawn && doc.checked ? (
            doc.checked.framing ? <Text style={[styles.body, text]}>{`${doc.checked.text} The engineer still has to check the whole drawing.`}</Text>
              : <StatusPill tone="stop">{doc.checked.text}</StatusPill>
          ) : null}
          {doc.opening_notes && doc.opening_notes.length ? (
            <View style={styles.gap}>
              <Text style={[styles.label, text]}>What the structural plan says about openings</Text>
              {doc.opening_notes.map((o) => <Text key={o.sheet + o.text} selectable style={[styles.body, text]}>{`${o.sheet}: "${o.text}"`}</Text>)}
            </View>
          ) : null}
          {doc.confirm && doc.confirm.length ? (
            <Fold title={`To confirm (${at ? at.confirm : doc.confirm.length})`} start>
              <Text style={[styles.small, quiet]}>These sleeves have (?) on the drawing.</Text>
              {asks.length && !asked ? <PlanButton title={`Answer ${asks.length} ${asks.length === 1 ? 'question' : 'questions'} about this floor`} onPress={() => setAsked((n) => n + 1)} style={styles.left} /> : null}
              {doc.confirm.map((c) => (
                <Text key={c.sleeves.join('-') + c.text} selectable style={[styles.small, text]}>
                  <Text style={styles.strong}>{`${c.sleeves.length > 1 ? 'Sleeves' : 'Sleeve'} ${c.sleeves.join(', ')}: `}</Text>{`${cap(c.text)}.`}
                </Text>
              ))}
            </Fold>
          ) : null}

          {saving ? <StatusPill tone="wait">Saving your answer...</StatusPill> : null}
          {asks.length ? (
            <Fold title={`You can help: ${asks.length} ${asks.length === 1 ? 'question' : 'questions'} about this floor`} opened={asked} onShow={onShow}>
              {placed ? <FloorPicture projectId={projectId} floor={floor} set={set} view="yes_no" page={1} rev={one.rev} label={`${name}, the places we ask about`} bigName="Make it bigger" maxHeight={tall} /> : null}
              {asks.map((q) => (shownOnPlan(q) ? (
                <PlaceQuestion key={`${floor}:${q.id}`} q={q} busy={busy.includes(`${floor}:${q.id}`)} onAnswer={answer} made={data.made_at} looked={looked} onLooked={onLooked}
                               picture={(page, where, room, next, onShown) => <FloorPicture onShown={onShown} projectId={projectId} floor={floor} set={set} view={q.kind} line={q.id} page={page} next={next} rev={one.rev} small maxHeight={room} label={`${where}: ${q.text}`} />} />
              ) : (
                <Question key={`${floor}:${q.id}`} q={q} busy={busy.includes(`${floor}:${q.id}`)} onAnswer={answer}
                          picture={q.picture === 'riser' ? <FloorPicture projectId={projectId} floor={floor} set={set} view="riser" page={1} rev={one.rev} label={`${name}, the size we ask about on the riser diagram`} bigName="Make it bigger" maxHeight={tall} />
                            : q.kind === 'ends' ? <FloorPicture projectId={projectId} floor={floor} set={set} view="ends" page={1} rev={one.rev} label={`${name}, the numbered pipe ends`} bigName="Make it bigger" maxHeight={tall} /> : null} />
              )))}
            </Fold>
          ) : null}
          {doc.answered.length ? (
            <Fold title={`Answered (${doc.answered.length})`}>
              {doc.answered.map((a) => (
                <View key={a.id} style={styles.ruleRow}>
                  <Text style={[styles.small, styles.grow, text]}>{answeredLine(a)}</Text>
                  <PlanButton title="Ask me again" busy={busy.includes(`${floor}:${a.id}`)} onPress={() => answer(a.id, null)} />
                </View>
              ))}
            </Fold>
          ) : null}
          {doc.not_placed.length ? (
            <Fold title={`Not placed, and why (${at ? at.not_placed : doc.not_placed.length})`}>
              {doc.not_placed.map((g, i) => (
                <Text key={`${g.sheet}-${i}`} selectable style={[styles.small, text]}>
                  <Text style={styles.strong}>{`${g.count > 1 ? `${g.count} pipes, ` : ''}${g.names.join(', ')}: `}</Text>{`${cap(g.reason)}.`}
                </Text>
              ))}
            </Fold>
          ) : null}
          {doc.settled && doc.settled.length ? (
            <Fold title={`Not through this slab (${doc.settled.reduce((k, g) => k + g.count, 0)})`}>
              <Text style={[styles.small, quiet]}>Other ends of pipes, and pipes that start on this floor. They need no hole here.</Text>
              {doc.settled.map((g, i) => (
                <Text key={`${g.sheet}-${i}`} selectable style={[styles.small, text]}>
                  <Text style={styles.strong}>{`${g.names.join(', ') || 'Pipe'}: `}</Text>{`${cap(g.reason)}.`}
                </Text>
              ))}
            </Fold>
          ) : null}
          {doc.not_in && doc.not_in.length ? (
            <Fold title="What is not in this drawing">
              {doc.not_in.map((t) => <Text key={t} selectable style={[styles.small, text]}>{t}</Text>)}
            </Fold>
          ) : null}
          {doc.sleeves.length ? (
            <Fold title={`Plumbing: the list of sleeves (${doc.sleeves.length})`}>
              {doc.spread ? <Text selectable style={[styles.small, text]}>{doc.spread}</Text> : null}
              {doc.tolerance ? <Text style={[styles.small, quiet]}>{doc.tolerance}</Text> : null}
              {doc.sleeves.map((s) => (
                <Text key={s.no} selectable style={[styles.small, text]}>
                  <Text style={styles.strong}>{`${s.no}. ${s.riser ? `${s.riser}, ` : ''}${s.service}. `}</Text>
                  {[`Pipe ${s.pipe}${s.pipe_from ? ` (${s.pipe_from})` : ''}`, `hole ${s.hole}`, s.x, s.y].filter(Boolean).join(', ')}.{s.moved ? ` Moved ${s.moved} from the plan: suggested, not on the plans.` : ''}{s.beside ? ` Second look: ${s.beside}.` : ''}
                </Text>
              ))}
            </Fold>
          ) : null}
          {doc.drops && doc.drops.length ? (
            <Fold title={`Drops that end on this floor: no hole (${doc.drops.length})`}>
              <Text style={[styles.small, quiet]}>{DROPS_LINE}</Text>
              {doc.drops.map((d) => (
                <Text key={d.no} selectable style={[styles.small, text]}>
                  <Text style={styles.strong}>{`${d.no}. ${d.riser ? `${d.riser}, ` : ''}${d.service}. `}</Text>{dropLine(d)}
                </Text>
              ))}
            </Fold>
          ) : null}
          {doc.outlets && doc.outlets.length ? (
            <Fold title={`Plumbing: toilets, tubs and drains (${doc.outlets.length})`}>
              <Text style={[styles.small, quiet]}>{OUTLETS_LINE}</Text>
              {doc.outlet_groups.map((g) => <Text key={g.text} selectable style={[styles.small, text]}>{g.text}</Text>)}
              {doc.outlets.map((o) => (
                <Text key={o.no} selectable style={[styles.small, text]}>
                  <Text style={styles.strong}>{`${o.no}. ${cap(o.kind)}${o.tag ? `, ${o.tag}` : ''}. `}</Text>{outletLine(o)}
                </Text>
              ))}
            </Fold>
          ) : null}
          {doc.outlets_not_placed && doc.outlets_not_placed.length ? (
            <Fold title={`Fixtures with no place for the outlet (${doc.outlets_not_placed_count})`}>
              {doc.outlets_not_placed.map((t) => <Text key={t} selectable style={[styles.small, text]}>{t}</Text>)}
            </Fold>
          ) : null}
          {doc.outlet_notes && doc.outlet_notes.length ? (
            <Fold title="About the fixtures of this floor">
              {doc.outlet_notes.map((t) => <Text key={t} selectable style={[styles.small, text]}>{t}</Text>)}
            </Fold>
          ) : null}
          {doc.ducts ? <Ducts d={doc.ducts} /> : null}
          {doc.comparison ? (
            <Fold title="Next to the job's own sleeve sheet">
              <Text style={[styles.body, text]}>{comparisonLine(doc.comparison)}</Text>
              {doc.comparison.older ? <Text selectable style={[styles.body, text]}>{`${doc.comparison.older}.`}</Text> : null}
              {(doc.comparison.disagree || []).map((t) => <Text key={t} selectable style={[styles.small, text]}>{`${t}.`}</Text>)}
              <Text style={[styles.small, quiet]}>This draft was made without looking at that sheet. The comparison stays on this screen: it is in none of the files.</Text>
              <FloorPicture projectId={projectId} floor={floor} set={set} view="beside" page={1} rev={rev} label={`${name}, this draft over the job's own sleeve sheet`} bigName="Make it bigger" maxHeight={tall} />
            </Fold>
          ) : null}
        </>
      ) : null}
    </View>
  );
}

/** What an engineer must decide, line by line: each with its place on the drawing and the three answers once it is tapped. An answer stands beside its line:
 *  the line, its number and the count stay, here and in the files. */
function Decide({ projectId, floor, set, doc, name, drawn, rev, who, online, all, onAll, onShow, onSettled }) {
  const { colors } = useTheme();
  const wash = useWash();
  const text = { color: colors.text.primary };
  const given = useMemo(() => ({ answers: normalizeSaid(doc) }), [doc]);
  const answers = useProblemAnswers({ who, projectId, list: given, online, scope: `decide:${set || ''}:${floor}`, onSettled,
    send: (p) => planToolsAPI.placeAnswer(projectId, `sleeve-drawings/${encodeURIComponent(floor)}/decide-answers`, p, set ? { set } : {}) });
  const { said } = answers;
  const turn = useAnswersInTurn({ lines: doc.decide, answers, onShow });
  const [room, onWords] = usePictureRoom(1);
  const wide = useWindowDimensions().width >= 1000;
  const lost = !!turn.last && turn.last.items.every((i) => answers.told.some((t) => t.id === i.id));
  const told = toldTogether(answers.told).map((t) => <ToldLine key={t.id} told={t} onHeard={() => t.ids.forEach(answers.hear)}
    onLook={() => { t.ids.forEach(answers.hear); if (turn.at !== t.id) turn.flip(t.id); }} />);
  const strip = (turn.last && !lost) || told.length ? (
    <View>
      {told}
      {turn.last && !lost ? <SaidStrip last={turn.last} trouble={answers.trouble} onUndo={turn.undo} /> : null}
    </View>
  ) : null;
  const next = doc.decide.find((t) => t.shown && !isAnswered(said, t));
  const few = doc.decide.slice(0, FEW);
  const far = turn.at && !few.some((t) => t.id === turn.at);                // the next one to answer is further down: the whole list is shown
  const shown = all || far ? doc.decide : few;
  return (
    <View style={styles.gap}>
      <Text style={[styles.askTitle, text]}>{`An engineer must decide (${doc.decide.length})`}</Text>
      <Text style={[styles.small, { color: colors.text.secondary }]}>The numbers are the red triangles on the drawing.</Text>
      {turn.tally.total ? (
        <AnswerProgress tally={turn.tally} waiting={answers.waiting} trouble={answers.trouble} unread={answers.unread} onNext={!turn.at && next ? () => turn.flip(next.id) : null} />
      ) : null}
      {turn.at ? null : strip}
      <View style={styles.gap} pointerEvents={turn.still ? 'none' : 'auto'}>
        {shown.map((t) => {
          const a = said[t.id];
          const open = !!t.id && turn.at === t.id;
          const pic = open && drawn ? <FloorPicture projectId={projectId} floor={floor} set={set} view="decide" line={t.id} page={1} rev={rev} small maxHeight={wide ? 380 : room} label={`${name}, number ${t.no}: ${t.text}`} /> : null;
          const box = open ? <AnswerBox a={a} about={t.text} onSay={(k) => turn.say({ ...t, title: t.text, engineer: true }, k)} onNote={(w) => turn.note(t, w)} onBack={() => turn.back(t)} /> : null;
          return (
            <View key={t.id || t.no} ref={open ? turn.boxRef : null} style={[styles.decideBox, { backgroundColor: wash }]}>
              <View onLayout={open ? onWords : undefined} style={styles.gap}>
                {open ? strip : null}
                <View style={styles.decide}>
                  <View style={[styles.no, { borderColor: colors.status.error }]}><Text style={[styles.noText, { color: colors.status.error }]}>{t.no}</Text></View>
                  <Text selectable style={[styles.body, styles.grow, text]}>{t.text}</Text>
                </View>
              </View>
              {a && a.answer && !open ? <Text style={[styles.small, styles.strong, text]}>{`${saidLine(a)}${a.waiting ? ' (being saved)' : ''}`}</Text> : null}
              {wide && pic ? <View style={styles.cols}><View style={styles.colPic}>{pic}</View><View style={styles.colWords}>{box}</View></View> : <>{pic}{box}</>}
              {t.shown ? <PlanButton title={open ? 'Close' : a && a.answer ? 'Look at it again' : 'Say what it is'} hint={`${open ? 'Close' : 'Say what it is'}. Number ${t.no}: ${t.text}`} onPress={() => turn.flip(t.id)} style={styles.left} /> : null}
            </View>
          );
        })}
      </View>
      {doc.decide.length > FEW && !far ? <PlanButton title={all ? 'Show fewer' : `Show all ${doc.decide.length}`} onPress={onAll} style={styles.left} /> : null}
    </View>
  );
}

/** The holes of ducts, sprinkler and standpipe risers: their own list and count, and what is not placed with its reason. */
function Ducts({ d }) {
  const { colors } = useTheme();
  const text = { color: colors.text.primary };
  const quiet = { color: colors.text.secondary };
  return (
    <Fold title={`Mechanical ducts, sprinkler and standpipe risers (${ductLine(d.counts) || 'none'})`}>
      <Text style={[styles.small, quiet]}>They are numbered D-1, D-2 and are not counted with the sleeves.</Text>
      {d.sheets.map((s) => <Text key={s.text} selectable style={[styles.small, s.used ? text : { color: colors.status.error }]}>{`${s.text}.`}</Text>)}
      {ductTables(d.rows).map((t) => (
        <React.Fragment key={t.title}>
          <Text style={[styles.label, text]}>{t.title}</Text>
          {t.rows.map((r) => (
            <Text key={r.no} selectable style={[styles.small, text]}>
              <Text style={styles.strong}>{`${r.no}. ${r.riser ? `${r.riser}, ` : ''}${r.service}. `}</Text>
              {[`Size ${r.size}`, `hole ${r.hole}`, r.x, r.y].filter(Boolean).join(', ')}{`. ${cap(r.how)}.`}
            </Text>
          ))}
        </React.Fragment>
      ))}
      {d.confirm.length ? <Text style={[styles.label, text]}>To confirm</Text> : null}
      {d.confirm.map((c) => <Text key={c.rows + c.text} selectable style={[styles.small, text]}><Text style={styles.strong}>{`${c.rows}: `}</Text>{`${cap(c.text)}.`}</Text>)}
      {d.not_placed.length ? <Text style={[styles.label, text]}>Not placed, and why</Text> : null}
      {d.not_placed.map((g, i) => (
        <Text key={`${g.sheet}-${i}`} selectable style={[styles.small, text]}><Text style={styles.strong}>{`${g.count > 1 ? `${g.count} of them, ` : ''}${g.names.join(', ')}: `}</Text>{`${cap(g.reason)}.`}</Text>
      ))}
      {d.settled.length ? <Text style={[styles.label, text]}>Not through this slab</Text> : null}
      {d.settled.map((g, i) => (
        <Text key={`${g.sheet}-s${i}`} selectable style={[styles.small, quiet]}>{`${g.names.join(', ')}: ${g.reason}.`}</Text>
      ))}
    </Fold>
  );
}

const styles = StyleSheet.create({
  grow: { flex: 1 },
  left: { alignSelf: 'flex-start' },
  gap: { gap: spacing.sm },
  gapBig: { gap: spacing.lg },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm, alignItems: 'flex-start' },
  body: { fontSize: 18, lineHeight: 26 },
  small: { fontSize: 16, lineHeight: 24 },
  strong: { fontSize: 18, lineHeight: 26, fontWeight: '700' },
  label: { fontSize: 18, lineHeight: 26, fontWeight: '700' },
  views: { alignSelf: 'flex-start', maxWidth: '100%' },
  pageWord: { alignSelf: 'center' },
  ask: { borderRadius: 16, padding: spacing.md, gap: spacing.sm },
  askTitle: { fontSize: 21, lineHeight: 28, fontWeight: '800' },
  choice: { gap: 4, flexGrow: 1, flexBasis: 200, maxWidth: 320 },
  ruleRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  chip: { minWidth: 56, paddingHorizontal: 8 },
  yes: { minWidth: 120 },
  answers: { flexDirection: 'row', gap: spacing.sm },
  third: { flexGrow: 1, flexBasis: 90, minWidth: 0, minHeight: 60, paddingHorizontal: 6, maxWidth: 260 },
  pager: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  turn: { minWidth: 84, paddingHorizontal: 8 },
  middle: { textAlign: 'center' },
  file: { gap: 4, flexGrow: 1, flexBasis: 200, maxWidth: 340 },
  decideBox: { borderRadius: 14, padding: spacing.md, gap: spacing.sm },
  cols: { flexDirection: 'row', gap: spacing.lg, alignItems: 'flex-start' },
  colPic: { flex: 3, minWidth: 0 },
  colWords: { flex: 2, minWidth: 0 },
  decide: { flexDirection: 'row', gap: spacing.md, alignItems: 'flex-start' },
  no: { minWidth: 36, height: 36, borderRadius: 18, borderWidth: 2, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 6 },
  noText: { fontSize: 17, fontWeight: '800' },
  fold: { borderRadius: 14 },
  foldHead: { minHeight: 56, flexDirection: 'row', alignItems: 'center', gap: spacing.sm, paddingHorizontal: spacing.md },
  foldBody: { gap: spacing.md, paddingHorizontal: spacing.md, paddingBottom: spacing.md },
});
