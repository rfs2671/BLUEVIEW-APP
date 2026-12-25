import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  View, StyleSheet, ScrollView, Pressable, ActivityIndicator, useWindowDimensions,
} from 'react-native';
import { useRouter, useLocalSearchParams } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import { ArrowLeft, CheckCircle2, CircleHelp, Check, AlertTriangle, Search } from 'lucide-react-native';
import AnimatedBackground from '../../../src/components/AnimatedBackground';
import { GlassCard } from '../../../src/components/GlassCard';
import { SoftPebble } from '../../../src/components/SoftPanel';
import { PlanButton } from '../../../src/components/PlanUI';
import Text from '../../../src/components/PlanText';
import ThicknessPicker from '../../../src/components/ThicknessPicker';
import OtherSizePicker from '../../../src/components/OtherSizePicker';
import TapPicture from '../../../src/components/TapPicture';
import ZoomPicture from '../../../src/components/ZoomPicture';
import HeaderBrand from '../../../src/components/HeaderBrand';
import { planToolsAPI } from '../../../src/utils/api';
import { useAuth } from '../../../src/context/AuthContext';
import { useTheme } from '../../../src/context/ThemeContext';
import { useIsDesktop } from '../../../src/hooks/useIsDesktop';
import { spacing } from '../../../src/styles/theme';
import { withAlpha } from '../../../src/styles/semanticColors';
import { canUsePlanTools } from '../../../src/utils/planTools';
import {
  progressShare, nextToAnswer, unsureCount, preparingWords, preparingShare, doneWords, withAnswer, isFloorQuestion,
  NOTHING_TO_ASK, SAVE_NOTE, failWords, isDeckQuestion, mergeDeck, sameAsFor,
  newQuestionWords, noSlabRows, NO_SLAB_TITLE, allAnswered,
  isWallQuestion, mergeWalls, WALL_ANSWER_NOTES,
  TAP_TITLE, TAP_HELP, toggleTap, tapWords,
  TAG_TAP_TITLE, TAG_TAP_HELP, markValue, markOf, answersMany, notCountedTitle, notCountedLine, notCountedButton, notCountedVerdict,
  isGroupQuestion, expandGroup, leftWords, unreadWords, dropReadByApp, readByAppLines,
} from '../../../src/utils/planQuestions';
import { feetInches } from '../../../src/utils/slabPicker';
import {
  isSizeQuestion, sizeRows, savedNote, withPicked, isWaiting, waitingOf, answeredSizes, sizeUnsureWords, sizeDoneWords, reopened,
  isAnsweredSize, SIZE_NOT_SURE, CHANGING, sizeFailWords, sameQuestion,
  isLostReply, storedSize, afterLost, lostWords, UNCONFIRMED, ANOTHER, givenInches, asPrinted, savedWords, staysAsked,
} from '../../../src/utils/planSizeQuestion';
import { AnsweredSizes, ArchitectLine, AskedArchitect, WaitingWords } from '../../../src/components/SizeAnswers';
import { shownSince, tooSoon } from '../../../src/utils/newQuestionWait';

// Project -> Takeoff & Model -> "quick questions". For somebody who has never used an app:
// ONE picture, ONE question, big buttons. The picture is the exact spot on the drawing with
// the printed tag in a yellow box. "Not sure" is always allowed and leaves that count unconfirmed.
// The server (lib/plan_spot_questions.py) chooses the few questions and keeps each answer with who
// gave it, their role and the date. Words 16 points or more; every tap 48 or taller.
//
// ON A PHONE (under 768 wide) a person may answer dozens in one sitting, so the screen never scrolls to reach an answer:
//   top    Back, "5 questions left", Help, the bar
//   middle the question and the picture, made as big as the screen allows (the page scrolls only for the extras)
//   bottom the answers, pinned: Yes and No side by side and the same in every way, then "Go back one question" and "Not sure"
// An answer moves on by itself to the next question (its picture is already fetched), a line says it was saved, and
// "Go back one question" opens the one before so it can be changed (the server keeps the latest answer).

const POLL_MS = 5000;
const PAD = 12;                      // the page's side padding on a phone: the picture gets everything else
const PHONE_MAX = 768;

function Bar({ share, colors, thin }) {
  return (
    <View style={[styles.bar, thin && styles.barThin, { backgroundColor: colors.border.subtle }]} accessibilityRole="progressbar"
          accessibilityValue={{ min: 0, max: 100, now: Math.round(share * 100) }}>
      <View style={[styles.barFill, thin && styles.barThin, { width: `${Math.max(2, Math.round(share * 100))}%`, backgroundColor: colors.primary }]} />
    </View>
  );
}

// "Yes, all walls are there" -> a big "Yes," and the rest in plain words, in ONE line of text (so the whole sentence is
// still what is read out and what is on the button). A label with no short first word is shown as it is.
function AnswerWords({ text, color, size = 20 }) {
  const m = /^([^,]{1,12}),\s+(.+)$/.exec(String(text || ''));
  if (!m) return <Text style={[styles.btnWord, { color, fontSize: size }]}>{text}</Text>;
  return (
    <Text style={[styles.btnRest, { color }]}>
      <Text style={[styles.btnHead, { color }]}>{`${m[1]},`}</Text>{` ${m[2]}`}
    </Text>
  );
}

// An answer button. Yes and No are built from this one part, so they cannot differ in size, weight or colour: nothing
// on the screen leans toward Yes. A button that holds the question's saved answer is marked with a tick and a rim.
function AnswerButton({ text, note, onPress, busy, disabled, selected, minHeight = 56, grow = 1, icon, small, onHeight }) {
  const { colors, isDark } = useTheme();
  const off = !!disabled && !busy;
  const bg = selected ? withAlpha(colors.primary, isDark ? 0.30 : 0.18) : colors.glass.backgroundHover;
  const fg = off ? colors.text.muted : colors.text.primary;
  return (
    <Pressable
      onPress={onPress}
      onLayout={onHeight ? (e) => onHeight(e.nativeEvent.layout.height) : undefined}
      disabled={!!disabled || !!busy}
      accessibilityRole="button"
      accessibilityLabel={`${note ? `${text}, ${note}` : text}${selected ? '. This is your saved answer.' : ''}`}
      accessibilityState={{ disabled: !!disabled || !!busy, busy: !!busy, selected: !!selected }}
      style={({ pressed }) => [styles.ans, { minHeight, flexGrow: grow, backgroundColor: bg,
        borderColor: selected ? colors.primary : colors.glass.border, borderWidth: selected ? 3 : 1.5 },
      pressed && !off ? { opacity: 0.8, transform: [{ scale: 0.98 }] } : null, off ? { opacity: 0.5 } : null]}
    >
      {busy ? <ActivityIndicator color={fg} />
        : (
          <View style={styles.ansRow}>
            {icon ? icon(fg) : null}
            {selected ? <Check size={22} color={colors.primary} strokeWidth={3} /> : null}
            {small ? <Text style={[styles.btnWord, { color: fg, fontSize: 17 }]}>{text}</Text> : <AnswerWords text={text} color={fg} size={note ? 24 : 20} />}
          </View>
        )}
      {note && !busy ? <Text style={[styles.btnNote, { color: off ? colors.text.muted : colors.text.secondary }]}>{note}</Text> : null}
    </Pressable>
  );
}

// A longer line than this is a sentence: on a phone it takes the bar's place
const SHORT_LINE = 34;

// A short line that says what just happened (saved) or what went wrong. It sits over the foot of the page, so the picture
// does not jump when it comes and goes.
function Notice({ tone, children, style }) {
  const { colors } = useTheme();
  const bad = tone === 'error';
  const tint = bad ? colors.status.error : colors.status.success;
  return (
    <View accessibilityLiveRegion="polite" accessibilityRole={bad ? 'alert' : undefined}
          style={[styles.notice, { backgroundColor: colors.glass.background, borderColor: tint }, style]}>
      {bad ? <AlertTriangle size={24} color={tint} /> : <CheckCircle2 size={24} color={tint} />}
      <Text style={[styles.noticeText, { color: colors.text.primary }]}>{children}</Text>
    </View>
  );
}

const WORD = { yes: 'Yes', no: 'No', not_sure: 'Not sure' };

// ASK ONCE: every place of a group question, one picture each with its floor under it. A place is cut CLOSE (the tag, the
// door beside it and the size printed along it, readable on a phone); a tap on a picture opens it large.
// What the app now reads by itself: one short line per tag, the per-floor sentences behind a tap.
function ReadByApp({ summary, sub, colors }) {
  const [open, setOpen] = useState({});
  const lines = readByAppLines(summary);
  if (!lines.length) return null;
  return (
    <View>
      {lines.map((l) => (
        <View key={l.tag}>
          <Text style={[styles.small, sub]}>{l.line}</Text>
          {l.details.length ? (
            <Pressable accessibilityRole="button" accessibilityLabel={`More detail about ${l.tag}`}
              onPress={() => setOpen((o) => ({ ...o, [l.tag]: !o[l.tag] }))}
              style={{ minHeight: 44, justifyContent: 'center' }}>
              <Text style={[styles.small, { color: colors.text.primary, fontWeight: '700' }]}>{open[l.tag] ? 'Less detail' : 'More detail'}</Text>
            </Pressable>) : null}
          {open[l.tag] ? l.details.map((d) => <Text key={d} style={[styles.small, sub]}>{d}</Text>) : null}
        </View>))}
    </View>);
}

// NOT COUNTED, AND WHY: closed until asked for (a picture is fetched per place), one place under another.
function NotCounted({ rows, loadPic, onSay, busy, sub, text }) {
  const [open, setOpen] = useState(false);
  const [pics, setPics] = useState({});
  const list = rows || [];
  useEffect(() => {
    let live = true;
    if (!open) return undefined;
    let at = 0;
    const next = () => {
      if (!live || at >= list.length) return;
      const r = list[at]; at += 1;
      loadPic(r)
        .then((x) => { if (live) setPics((p) => ({ ...p, [r.spot_id]: { uri: x.image, w: x.width, h: x.height, state: 'ok' } })); })
        .catch(() => { if (live) setPics((p) => ({ ...p, [r.spot_id]: { uri: '', w: 0, h: 0, state: 'failed' } })); })
        .then(next);
    };
    for (let k = 0; k < 4; k += 1) next();
    return () => { live = false; };
  }, [open, list.length]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!list.length) return null;
  return (
    <View>
      <Pressable accessibilityRole="button" accessibilityState={{ expanded: open }} onPress={() => setOpen((o) => !o)}
        style={{ minHeight: 44, justifyContent: 'center' }}>
        <Text style={[styles.label, text]}>{notCountedTitle(list)}</Text>
      </Pressable>
      {open ? list.map((r) => {
        const pic = pics[r.spot_id] || { state: 'loading', uri: '', w: 0, h: 0 };
        return (
          <View key={`${r.group_id}/${r.spot_id}`} style={{ marginBottom: 14 }}>
            <Text style={[styles.small, sub]}>{notCountedLine(r)}</Text>
            <View style={{ maxWidth: 320 }}>
              <ZoomPicture uri={pic.uri} state={pic.state} width={pic.w || 0} height={pic.h || 0}
                bigName="Make the picture bigger" noBigButton label={`${r.floor}: the place not counted`} />
            </View>
            <PlanButton variant="plain" title={notCountedButton(r)} disabled={busy} onPress={() => onSay(r)} />
          </View>);
      }) : null}
    </View>);
}

// Many places are small pictures, three across (all of them there by scrolling; a tap opens one large): one tall strip of
// forty is too long to look through on a phone.
function groupCellWidth(n, phone) {
  if (n <= 4) return phone || n === 2 ? '48.5%' : '32%';
  return phone ? '31.5%' : '19%';
}

function GroupPictures({ q, loadPic, phone, colors }) {
  const [pics, setPics] = useState({});
  const members = (q && q.members) || [];
  useEffect(() => {
    let live = true;
    setPics({});
    // a few at a time: a question may hold dozens of places
    let at = 0;
    const next = () => {
      if (!live || at >= members.length) return;
      const m = members[at]; at += 1;
      loadPic(m)
        .then((r) => { if (live) setPics((p) => ({ ...p, [`${m.group_id}/${m.spot_id}`]: { uri: r.image, w: r.width, h: r.height, state: 'ok' } })); })
        .catch(() => { if (live) setPics((p) => ({ ...p, [`${m.group_id}/${m.spot_id}`]: { uri: '', w: 0, h: 0, state: 'failed' } })); })
        .then(next);
    };
    for (let k = 0; k < 4; k += 1) next();
    return () => { live = false; };
  }, [q && q.group_id]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <View>
    <Text style={[styles.groupCap, { color: colors.text.secondary, textAlign: 'left', marginBottom: 6 }]}>Tap a picture to see it bigger.</Text>
    <View style={styles.groupGrid}>
      {members.map((m) => {
        const pic = pics[`${m.group_id}/${m.spot_id}`] || { state: 'loading' };
        return (
          <View key={`${m.group_id}/${m.spot_id}`} style={[styles.groupCell, { width: groupCellWidth(members.length, phone) }]}>
            <ZoomPicture uri={pic.uri} state={pic.state} width={pic.w || 0} height={pic.h || 0}
              startZoom={q.kind === 'complete_group' ? 2 : 1}
              bigName="Make the picture bigger" noBigButton
              label={`${m.floor}: ${q.kind === 'complete_group' ? 'the whole floor' : `the place where the drawing prints ${q.tag}`}`} />
            <Text style={[styles.groupCap, { color: colors.text.primary }]}>{m.label || m.floor}</Text>
          </View>);
      })}
    </View>
    </View>);
}

export default function PlanQuestionsScreen() {
  const router = useRouter();
  const { id, see } = useLocalSearchParams();                // see=floors: "See why" opens the floor list itself
  const projectId = Array.isArray(id) ? id[0] : id;
  const { colors } = useTheme();
  const { user, isLoading: authLoading } = useAuth();
  const isDesktop = useIsDesktop();
  const allowed = canUsePlanTools(user);
  const text = { color: colors.text.primary };
  const sub = { color: colors.text.secondary };

  const [data, setData] = useState(null);       // the server's list
  const [loadState, setLoadState] = useState('loading');
  const [index, setIndex] = useState(0);
  const [image, setImage] = useState({ key: '', uri: '', state: 'idle', width: 0, height: 0 });
  const [saving, setSaving] = useState(false);
  const [savingKey, setSavingKey] = useState('');   // which button was pressed: only that one shows the wait
  const [follow, setFollow] = useState(null);       // after a No on a wall question: { id, hash, taps, to }
  const [slab, setSlab] = useState({ key: '', uri: '', state: 'idle', option: '' });   // a deck question: the drawing of one choice
  const [note, setNote] = useState({ text: '', id: '' });   // an error: for one question, or '*' for the screen
  const [saved, setSaved] = useState(null);         // { text, n }: the line after an answer, gone in a moment
  const [helpOpen, setHelpOpen] = useState(false);
  const [notesFor, setNotesFor] = useState('');     // a question whose "other slab notes" are open
  const [alsoFor, setAlsoFor] = useState('');       // a question whose text list of notes with no thickness is open
  const notesOpen = useRef('');                     // the question whose note pictures are still being fetched
  const [noteImgs, setNoteImgs] = useState({});     // their pictures, by "question:note"
  const [whyFor, setWhyFor] = useState('');         // a slab question whose "Why is the app asking?" is open
  const [picking, setPicking] = useState('');       // a slab question whose thickness picker is open
  const [finished, setFinished] = useState(false);  // the screen after the last question
  const [failSaid, setFailSaid] = useState('');     // why the list did not open, in the server's words
  const [changedWords, setChangedWords] = useState('');   // a save there was refused and there are questions again
  const [dockH, setDockH] = useState(90);           // phone: the height of the bottom bar, kept clear under the last button
  const [vp, setVp] = useState(0);                  // phone: the height of the middle part (between the top and the answers)
  const [askH, setAskH] = useState(150);            // phone: the measured height of the question's words
  const [giving, setGiving] = useState('');         // the question whose "Another size" is open
  const [asked, setAsked] = useState(null);         // a size put to the architect just now: { q, to } while the line to send is shown
  const [stackFor, setStackFor] = useState('');     // a size question whose buttons need the whole width (large letters, a long size)
  const [freeFor, setFreeFor] = useState('');       // a size question whose buttons are too tall to pin on this phone
  const [restH, setRestH] = useState(80);           // phone: the height of its other answers, kept clear under the picture
  const seq = useRef(0);
  const sideSeq = useRef(0);   // the pictures a button opens: their own count, so opening one never drops the question's picture
  const keepId = useRef('');                        // after a refresh stay on this question (its drawing was read again)
  const zoomRef = useRef(null);                     // the big view of the picture on screen (a phone opens it from beside the question)
  const crops = useRef(new Map());                  // pictures already fetched (the next question's is fetched ahead)

  const setNoteFor = (t, forId = '*') => setNote({ text: t, id: forId });

  const load = useCallback(async () => {
    try {
      const spot = await planToolsAPI.spotQuestions(projectId);
      let deck = null;
      try { deck = await planToolsAPI.deckQuestions(projectId); } catch (e) {
        const status = e && e.response && e.response.status;
        if (!status || status === 503) throw e;          // the drawings could not be read: "try again", never a partial list
        deck = null;
      }
      let walls = null;
      try { walls = await planToolsAPI.wallQuestions(projectId); } catch (e) { walls = null; }
      const d = mergeWalls(mergeDeck(spot, deck), walls);
      setData(d);
      setLoadState('ok');
      return d;
    } catch (e) {
      const r = e && e.response;
      setFailSaid(r && r.status === 503 && r.data && typeof r.data.detail === 'string' ? r.data.detail : '');
      // nothing stays finished over a list that was not read: the next good one decides again
      setFinished(false);
      startedFor.current = '';
      setLoadState('failed');
      return null;
    }
  }, [projectId]);

  useEffect(() => { if (allowed) load(); }, [allowed, load]);

  // The app is finding the places on the drawings: ask again every few seconds, say what is happening.
  useEffect(() => {
    if (!data || data.state !== 'preparing') return undefined;
    const t = setInterval(load, POLL_MS);
    return () => clearInterval(t);
  }, [data, load]);

  const prepare = useCallback(async () => {
    setNoteFor('');
    try { await planToolsAPI.spotPrepare(projectId); } catch (e) { setNoteFor(failWords(e)); return; }
    await load();
  }, [projectId, load]);

  const questions = dropReadByApp((data && data.questions) || [], data && data.summary);
  const q = questions[index] || null;

  // "See why" opens the floor list, whatever other questions are open (once: Back to the questions stays there).
  const sawFloors = useRef(false);
  useEffect(() => {
    if (see !== 'floors' || sawFloors.current || !noSlabRows(data).length) return;
    sawFloors.current = true;
    setFinished(true);
  }, [data, see]);

  // A floor with no question: a person who knows its slab enters it. Stored like any entered thickness; the screen stays
  // where it was.
  const enterSlab = useCallback(async (row, choice) => {
    setSaving(true);
    setNoteFor('');
    try {
      await planToolsAPI.deckAnswer(projectId, row.question_id, choice, undefined, row.evidence, row.floor_revs);
      const d = await load();
      if (!d) return;
      startedFor.current = ((d && d.questions) || []).map((x) => x.spot_id).join(',');
      setFinished(true);                     // entered on the finished screen: stay there
      setSaved({ text: 'Saved.', n: Date.now() });
    } catch (e) {
      setNoteFor(failWords(e));
      // refused: the floors are read again, as after any other answer (the note says what happened)
      if (e && e.response && e.response.status === 409) {
        const d = await load();
        if (!d) return;
        setFinished(true);
        const list = d.questions || [];
        const words = newQuestionWords(questions, list);
        if (words) { startedFor.current = list.map((x) => x.spot_id).join(','); setChangedWords(words); setNoteFor(''); }
      }
    } finally {
      setSaving(false);
    }
  }, [projectId, load, questions]);
  const scrollRef = useRef(null);
  const phoneBody = useRef(null);                   // phone: what the page scrolls, to find a line's place in it
  const alsoRef = useRef(null);                     // the button that opens the list of other places
  // a second tap of the same finger never answers the question that has just come up
  const shown = useRef(null);
  shown.current = shownSince(shown.current, [index, q && q.group_id, q && q.spot_id, finished, !!asked, !!follow].join('|'), Date.now());
  const win = useWindowDimensions();
  const phone = win.width < PHONE_MAX;
  // a new question starts at the top: the picture first (the buttons are far below it, so the page was left scrolled down)
  useEffect(() => { if (scrollRef.current && scrollRef.current.scrollTo) scrollRef.current.scrollTo({ y: 0, animated: false }); }, [q && q.id]);
  // and so does a size put back on screen, the words for the architect, and the closing screen
  useEffect(() => { if (scrollRef.current && scrollRef.current.scrollTo) scrollRef.current.scrollTo({ y: 0, animated: false }); }, [q && q.group_id, finished, !!asked]);
  // a phone: the list of other places opens under the pinned buttons, so it is brought up to where it can be read
  useEffect(() => {
    if (!alsoFor || !phone) return undefined;
    const t = setTimeout(() => {
      const [line, body, page] = [alsoRef.current, phoneBody.current, scrollRef.current];
      if (line && line.measureLayout && body && page && page.scrollTo) line.measureLayout(body, (x, y) => page.scrollTo({ y: Math.max(0, y - 8), animated: true }), () => {});
    }, 60);
    return () => clearTimeout(t);
  }, [alsoFor, phone]);
  // the line after an answer goes by itself
  useEffect(() => {
    if (!saved) return undefined;
    const t = setTimeout(() => setSaved(null), saved.text.length > SHORT_LINE ? 8000 : 2400);     // a sentence stays until it can be read
    return () => clearTimeout(t);
  }, [saved]);

  // Start at the first question nobody has answered, once per list (or on the question that was on screen, after a refresh).
  const startedFor = useRef('');
  useEffect(() => {
    const key = questions.map((x) => x.spot_id).join(',');
    if (key && startedFor.current !== key) {
      startedFor.current = key;
      const kept = keepId.current ? questions.findIndex((x) => x.id === keepId.current) : -1;
      keepId.current = '';
      if (kept >= 0) { setIndex(kept); return; }
      const i = nextToAnswer(questions, 0);
      setIndex(i < 0 ? 0 : i);
      // everything has an answer and some floors have no slab question: the finished screen, where they are listed
      if (allAnswered(questions) && noSlabRows(data).length) setFinished(true);
    }
  }, [questions]); // eslint-disable-line react-hooks/exhaustive-deps

  // One picture per question, per set of walls and per evidence: a drawing that was read again is fetched again.
  const fetchCrop = useCallback((q) => {
    // a group question has no picture of its own: its members' pictures are fetched one by one (GroupPictures)
    if (isGroupQuestion(q)) return Promise.resolve({ image: '', width: 0, height: 0 });
    // The whole-floor picture shows the places answered yes so far: it is NEVER kept from before an answer, or fetched ahead
    // (a picture fetched while the last place was still open showed 3 green boxes for 4 places, and "some are missing" was
    // the honest answer to it). Every other picture is a fixed spot and can be kept.
    if (isFloorQuestion(q)) return planToolsAPI.spotCrop(projectId, q.group_id, q.spot_id);
    const k = `${q.group_id}/${q.spot_id}/${q.geometry_hash || ''}/${q.evidence || ''}`;
    let p = crops.current.get(k);
    if (!p) {
      p = isWallQuestion(q) ? planToolsAPI.wallCrop(projectId, q.id)
        : isDeckQuestion(q) ? (q.pictures && q.pictures.length ? planToolsAPI.deckCrop(projectId, q.id, q.pictures[0].part, q.pictures[0].n, q.pictures[0].k) : Promise.reject(new Error('no slab picture')))   // never the wall drawing
          : planToolsAPI.spotCrop(projectId, q.group_id, q.spot_id);
      crops.current.set(k, p);
      p.catch(() => crops.current.delete(k));
      while (crops.current.size > 6) crops.current.delete(crops.current.keys().next().value);
    }
    return p;
  }, [projectId]);

  // The picture of the question on screen; `getPicture` again after one that did not load ("Try again").
  const getPicture = useCallback((x) => {
    const key = `${x.group_id}/${x.spot_id}/${x.geometry_hash || ''}/${x.evidence || ''}`;
    const n = (seq.current += 1);
    setImage({ key, uri: '', state: 'loading', width: 0, height: 0 });
    fetchCrop(x)
      .then((r) => { if (n === seq.current) setImage({ key, uri: r.image, state: 'ok', width: r.width, height: r.height }); })
      .catch(() => { if (n === seq.current) setImage({ key, uri: '', state: 'failed', width: 0, height: 0 }); });
  }, [fetchCrop]);
  useEffect(() => {
    if (!q || !allowed) return undefined;
    sideSeq.current += 1;
    setSlab({ key: '', uri: '', state: 'idle', option: '' }); setNotesFor(''); notesOpen.current = ''; setAlsoFor(''); setHelpOpen(false);
    getPicture(q);
    return undefined;
  }, [q && q.group_id, q && q.spot_id, q && q.geometry_hash, q && q.evidence, projectId, allowed]); // eslint-disable-line react-hooks/exhaustive-deps

  // Once this picture is up, fetch the next question's: tapping an answer then shows the next picture at once.
  useEffect(() => {
    if (!q || !allowed || image.state !== 'ok') return;
    const to = nextToAnswer(questions, index + 1);
    if (to >= 0 && to !== index && !isFloorQuestion(questions[to])) fetchCrop(questions[to]).catch(() => null);
  }, [image.state, index]); // eslint-disable-line react-hooks/exhaustive-deps

  // Every question has an answer: the finished screen, where the sizes that were chosen can be changed. (Questions that came up
  // since are shown instead.)
  const finishSizes = useCallback(async () => {
    startedFor.current = '';
    const d = await load();
    if (!d) return;
    const list = d.questions || [];
    startedFor.current = list.map((x) => x.spot_id).join(',');
    setIndex(Math.max(0, nextToAnswer(list, 0)));
    setFinished(allAnswered(list));
  }, [load]);

  const afterArchitect = useCallback(async () => {
    const a = asked;
    if (!a || saving || tooSoon(shown.current, Date.now())) return;
    setSaving(true);
    try {
      if (a.to < 0) await finishSizes(); else setIndex(a.to);
      setAsked(null);
    } finally {
      setSaving(false);
    }
  }, [asked, saving, finishSizes]);

  // "Change my answer", or what the architect said: the question is put on screen again with its saved answer marked.
  const openSize = useCallback((x) => {
    if (tooSoon(shown.current, Date.now())) return;
    const d = reopened(data, x);
    const list = dropReadByApp(d.questions, d.summary);
    startedFor.current = list.map((y) => y.spot_id).join(',');
    setData(d);
    setIndex(list.length - 1);
    setNoteFor('');
    setChangedWords('');
    setFinished(false);
  }, [data]);

  const toTop = useCallback(() => {
    setTimeout(() => { if (scrollRef.current && scrollRef.current.scrollTo) scrollRef.current.scrollTo({ y: 0, animated: false }); }, 60);
  }, []);

  // Help is read at the top of the page, over the question: on every screen and at every letter size it is the first thing seen.
  const toggleHelp = useCallback(() => { setHelpOpen(!helpOpen); toTop(); }, [helpOpen, toTop]);

  // What the server has for one size question, read without touching the screen. null: it could not be read, or is gone.
  const readSize = useCallback(async (id) => {
    try { return storedSize(await planToolsAPI.spotQuestions(projectId), id); } catch (e) { return null; }
  }, [projectId]);

  // A size answer whose reply is lost may be saved all the same: what is saved is read before anything is said about it.
  const sendSize = useCallback(async (x, verdict) => {
    try {
      return await planToolsAPI.spotAnswer(projectId, x.group_id, x.spot_id, verdict, x.shown, x.seen, undefined);
    } catch (e) {
      if (!isLostReply(e)) throw e;
      const now = await readSize(x.group_id);
      if (now && ((now.mine && now.picked === verdict) || staysAsked(x, now, verdict)) && now.shown === x.shown) return { answer: now.answer, picked: now.picked, seen: now.seen };
      throw Object.assign(new Error('lost'), { lost: true, stored: now });
    }
  }, [projectId, readSize]);

  // "See what is saved": after a lost reply nothing is marked as saved until the server has said what is.
  const checkSaved = useCallback(async () => {
    if (!q || saving || tooSoon(shown.current, Date.now())) return;
    setSaving(true);
    try {
      const now = await readSize(q.group_id);
      setData((d) => ({ ...d, questions: afterLost(d.questions, q.group_id, now) }));
      setNoteFor(!now ? lostWords(q, null) : now.picked ? '' : `${now.name || q.name}: nothing is saved yet. Tap your answer.`, q.group_id);
    } finally {
      setSaving(false);
    }
  }, [q, saving, readSize]);

  const answer = useCallback(async (value, sameAs) => {
    if (!q || saving || tooSoon(shown.current, Date.now())) return;
    // what this button SAYS, as the server wrote it for this question (wall and deck questions carry none)
    const mark = markOf(value);
    const verdict = q.verdicts ? q.verdicts[mark ? 'yes' : value] : undefined;
    if (q.tap && value === 'no') {
      // nothing is saved yet: the person taps the tag with no circle, and each place becomes its own question
      setNoteFor('');
      setFollow({ id: q.group_id, floor: true, taps: [], to: -1 });
      return;
    }
    if (isGroupQuestion(q) && verdict === 'open_one_by_one') {
      // "No, let me look one by one": nothing is saved; the places are asked one at a time instead
      // (a TABLE question's No is "these are table rows", saved for every entry; a set-aside question's Yes is "none is a tag")
      setNoteFor('');
      setData((d) => ({ ...d, questions: expandGroup(d.questions, index) }));
      return;
    }
    const choice = value;
    setSaving(true);
    setSavingKey(String(value));
    setNoteFor('');
    try {
      if (answersMany(q)) {
        // ASK ONCE: one answer, stored on every place of the group with who and when. The list is read again so the
        // floors that now match (their places all answered) become one question too.
        await planToolsAPI.spotAnswerMany(projectId, q.members, verdict, q.shown);
        setSaved({ text: `Saved for all ${q.members.length}: ${WORD[value] || ''}.`, n: Date.now() });
        startedFor.current = '';
        await load();
        setIndex(0);
        return;
      }
      const res = isWallQuestion(q) ? await planToolsAPI.wallAnswer(projectId, q.id, value, q.geometry_hash)
        : isDeckQuestion(q) ? await planToolsAPI.deckAnswer(projectId, q.id, value, sameAs, q.evidence, q.floor_revs)
          : isSizeQuestion(q) ? await sendSize(q, givenInches(value) ? value : verdict)      // a size given in feet and inches
            : await planToolsAPI.spotAnswer(projectId, q.group_id, q.spot_id, verdict, q.shown, q.seen, mark);
      if (isDeckQuestion(q) || isSizeQuestion(q)) value = res && res.answer === 'yes' ? 'yes' : 'not_sure';
      if (isDeckQuestion(q) && q.one_figure && choice === 'not_sure') {   // the No button; "Not sure" sends 'unsure'
        // A No to the app's reading: those floors are now ASKED (with what the app read shown), so the list is read again.
        // ... and the next thing shown is that ask ("then how thick is it?"), not question 1
        const d = await load();
        const list = (d && d.questions) || [];
        startedFor.current = list.map((x) => x.spot_id).join(',');
        const mine = q.floor_keys || [];
        const to = list.findIndex((x) => isDeckQuestion(x) && x.slab_ask && x.rejected && (x.floor_keys || []).some((k) => mine.includes(k)));
        setIndex(to >= 0 ? to : Math.max(0, nextToAnswer(list, 0)));
        setSaved({ text: 'Saved. Now: how thick is it?', n: Date.now() });
        return;
      }
      if (choice === 'split') {                        // "These floors are different": nothing is answered; now one floor each
        const d = await load();
        const list = (d && d.questions) || [];
        startedFor.current = list.map((x) => x.spot_id).join(',');
        const mine = q.floor_keys || [];
        const to = list.findIndex((x) => isDeckQuestion(x) && (x.floor_keys || []).some((k) => mine.includes(k)));
        setIndex(to >= 0 ? to : Math.max(0, nextToAnswer(list, 0)));
        setSaved({ text: 'Now one floor at a time.', n: Date.now() });
        return;
      }
      const picked = choice;
      if (mark) value = 'yes';
      let next = withAnswer(questions, index, value, !!(res && res.reset_completeness), res && res.seen);
      if (isDeckQuestion(q)) next = next.map((x, i) => (i === index ? { ...x, floor_revs: (res && res.floor_revs) || x.floor_revs, picked_option: x.options.some((o) => o.id === picked) ? picked : null } : x));
      if (isSizeQuestion(q) && !staysAsked(q, res, picked)) next = withPicked(next, index, picked);
      const to = nextToAnswer(next, index + 1);
      if (isSizeQuestion(q) && picked === 'architect' && !(res && res.words)) {      // the words to send first, then on
        setData((d) => ({ ...d, questions: next }));
        setAsked({ q: next[index], to: allAnswered(next) ? -1 : to });
        return;
      }
      setSaved({ text: isDeckQuestion(q) ? 'Saved.' : isSizeQuestion(q) ? savedWords(q, res, picked) : `Saved: ${WORD[value] || ''}.`, n: Date.now() });
      if (isWallQuestion(q) && value === 'no') {
        // The No is saved. One optional follow-up before moving on: where is a wall missing?
        setData((d) => ({ ...d, questions: next }));
        setFollow({ id: q.id, hash: q.geometry_hash, taps: [], to });
        return;
      }
      // the last answer, with floors that have no slab question: on to the finished screen (read again, it lists them)
      const sizesDone = isSizeQuestion(q) && allAnswered(next);     // nothing new to show: never round and round the "Not sure" ones
      if (sizesDone) { await finishSizes(); return; }
      if (to < 0 || (allAnswered(next) && noSlabRows(data).length)) {
        // The batch is finished: ask the server for what comes next (or "all done").
        startedFor.current = '';
        const d = await load();
        // floors with no slab question and nothing new to answer: the finished screen lists them
        const seenBefore = new Set(next.map((x) => `${x.group_id}/${x.spot_id}`));
        if (noSlabRows(d).length && ((d && d.questions) || []).every((x) => x.answer || seenBefore.has(`${x.group_id}/${x.spot_id}`))) setFinished(true);
        setIndex(0);
      } else {
        setData((d) => ({ ...d, questions: next }));
        setIndex(to);
      }
    } catch (e) {
      const status = e && e.response && e.response.status;
      if (e && e.lost) {
        setData((d) => ({ ...d, questions: afterLost(d.questions, q.group_id, e.stored) }));
        setNoteFor(lostWords(q, e.stored), q.group_id);
        toTop();
      } else if (isSizeQuestion(q)) {
        // A refused or failed answer stays on its own question, which says so at the top. Refused: the list is read again and the
        // question is put back as it now stands, with the answer that is saved marked and ready to be changed.
        const words = sizeFailWords(q, e, failWords);
        const d = status === 409 ? await load() : null;
        if (status === 409 && !d) return;
        const now = d ? sameQuestion(d, q.group_id, dropReadByApp) : null;
        if (now) {
          startedFor.current = dropReadByApp(now.data.questions, now.data.summary).map((x) => x.spot_id).join(',');
          setData(now.data);
          setIndex(now.index);
          setFinished(false);
        }
        setNoteFor(words, d && !now ? '*' : q.group_id);
        toTop();
      } else if (status === 409) {
        // The drawings were read again: this question's walls changed since its picture. Refresh the list, stay on this
        // question (its new picture is fetched) and say so, in words that tell what to do.
        setNoteFor(isWallQuestion(q)
          ? `The drawings were read again, so the walls of ${q.title} changed. Look at the new picture, then answer again.`
          : failWords(e), isDeckQuestion(q) ? '*' : q.id);     // a deck answer's note stays even if the question left the list
        keepId.current = q.id; startedFor.current = ''; load();
      } else setNoteFor(failWords(e), q.id);
    } finally {
      setSaving(false);
      setSavingKey('');
    }
  }, [q, saving, questions, index, projectId, load, data, finishSizes, toTop, sendSize]);

  // After a No: send the places tapped (optional), then go on to the next question.
  const finishFollow = useCallback(async (send) => {
    const f = follow;
    if (!f || saving || tooSoon(shown.current, Date.now())) return;
    setSaving(true);
    setNoteFor('');
    if (f.floor) {
      try {
        if (send && f.taps.length) await planToolsAPI.spotMissing(projectId, f.id, f.taps);
        else if (answersMany(q)) await planToolsAPI.spotAnswerMany(projectId, q.members, q.verdicts.no, q.shown);
        else await planToolsAPI.spotAnswer(projectId, q.group_id, q.spot_id, q.verdicts.no, q.shown, q.seen);
        setFollow(null);
        startedFor.current = '';
        await load();
        setIndex(0);
      } catch (e) {
        setNoteFor(failWords(e), q.id);
      } finally {
        setSaving(false);
      }
      return;
    }
    try {
      if (send && f.taps.length) await planToolsAPI.wallAnswer(projectId, f.id, 'no', f.hash, f.taps);
    } catch (e) {
      // the places are a bonus: the No itself is already saved. Say so and go on.
      setNoteFor('The places were not saved. Your No is saved.');
    }
    try {
      setFollow(null);
      if (f.to < 0) { startedFor.current = ''; await load(); setIndex(0); } else { setIndex(f.to); }
    } finally {
      setSaving(false);
    }
  }, [follow, saving, projectId, load, q]);

  // The question before this one in the list. Its saved answer is shown on its button, and a new answer replaces it (the
  // server keeps the latest answer of each question; there is no call that takes an answer away).
  const goBack = useCallback(() => {
    if (saving || index < 1) return;
    setFollow(null);
    setNoteFor('');
    setIndex(index - 1);
  }, [saving, index]);

  const showSlab = useCallback(async (optIndex, optId, k) => {
    const n = (sideSeq.current += 1);
    const key = `${optId}:${k}`;
    setSlab({ key, uri: '', state: 'loading', option: key });
    try {
      const r = await planToolsAPI.deckCrop(projectId, q.id, 'slab', optIndex, k);
      if (n === sideSeq.current) setSlab({ key, uri: r.image, state: 'ok', option: key, width: r.width, height: r.height, boxed: r.boxed !== false });
    } catch (e) {
      if (n === sideSeq.current) setSlab({ key, uri: '', state: 'failed', option: key });
    }
  }, [projectId, q]);

  // one of a slab question's pictures (its address: part, n, k) under the button that was tapped
  const showPic = useCallback(async (p, key) => {
    const n = (sideSeq.current += 1);
    setSlab({ key, uri: '', state: 'loading', option: key });
    try {
      const r = await planToolsAPI.deckCrop(projectId, q.id, p.part, p.n, p.k);
      if (n === sideSeq.current) setSlab({ key, uri: r.image, state: 'ok', option: key, width: r.width, height: r.height, boxed: r.boxed !== false });
    } catch (e) {
      if (n === sideSeq.current) setSlab({ key, uri: '', state: 'failed', option: key });
    }
  }, [projectId, q]);

  // a structural plan that covers these floors but whose slab note could not be read: the sheet, zoomed on its notes box
  const showUnread = useCallback(async (n0) => {
    const n = (sideSeq.current += 1);
    const key = `unread:${n0}`;
    setSlab({ key, uri: '', state: 'loading', option: key });
    try {
      const r = await planToolsAPI.deckCrop(projectId, q.id, 'unread', n0, 0);
      if (n === sideSeq.current) setSlab({ key, uri: r.image, state: 'ok', option: key, width: r.width, height: r.height, boxed: r.boxed !== false });
    } catch (e) {
      if (n === sideSeq.current) setSlab({ key, uri: '', state: 'failed', option: key });
    }
  }, [projectId, q]);

  const header = (
    <View style={styles.header}>
      <SoftPebble onPress={() => router.back()} accessibilityLabel="Back" hitSlop={10}>
        <ArrowLeft size={20} strokeWidth={1.5} color={text.color} />
      </SoftPebble>
      <Pressable onPress={() => router.back()} accessibilityRole="button" accessibilityLabel="Back" style={styles.backWord}>
        <Text style={[styles.label, text]}>Back</Text>
      </Pressable>
      <HeaderBrand />
    </View>
  );
  const pageWidth = { maxWidth: isDesktop ? 1180 : 640, alignSelf: 'center', width: '100%' };
  const wrap = (children) => (
    <AnimatedBackground>
      <SafeAreaView style={styles.flex} edges={['top']}>
        {header}
        <ScrollView ref={scrollRef} contentContainerStyle={styles.body}><View style={pageWidth}>{children}</View></ScrollView>
      </SafeAreaView>
    </AnimatedBackground>
  );

  if (!allowed && authLoading) return wrap(<ActivityIndicator style={styles.spinner} color={colors.primary} />);
  if (!allowed) {
    return wrap(
      <GlassCard style={styles.cardGap} contentStyle={styles.pad} hoverEffect={false}>
        <Text style={[styles.h1, text]}>This is for company admins and project managers</Text>
      </GlassCard>);
  }
  if (loadState === 'loading') {
    return wrap(<View style={styles.center}><ActivityIndicator color={colors.primary} />
      <Text style={[styles.body2, sub]}>Opening the questions...</Text></View>);
  }
  if (loadState === 'failed' || !data) {
    return wrap(
      <GlassCard style={styles.cardGap} contentStyle={styles.pad} hoverEffect={false}>
        <Text style={[styles.h1, text]}>The questions did not open</Text>
        <Text style={[styles.body2, sub]}>{failSaid || 'Check the internet, then try again.'}</Text>
        <PlanButton big variant="primary" title="Try again" onPress={() => { setLoadState('loading'); load(); }} />
      </GlassCard>);
  }

  // ── the app is finding the places on the drawings ─────────────────────────
  if (!finished && (data.state === 'needs_prepare' || data.state === 'preparing')) {
    const preparing = data.state === 'preparing';
    return wrap(
      <GlassCard style={styles.cardGap} contentStyle={styles.pad} hoverEffect={false}>
        <Text style={[styles.h1, text]}>{preparing ? 'Getting the pictures ready' : 'A few counts need your eyes'}</Text>
        <Text style={[styles.body2, sub]}>
          {preparing ? preparingWords(data.progress)
            : 'The app could not read some tags on the drawings. It will find them and show you each one, so you can say what it is. It takes a few minutes.'}
        </Text>
        {preparing ? <Bar share={preparingShare(data.progress)} colors={colors} /> : null}
        {preparing ? <Text style={[styles.small, sub]}>You can leave this page. The questions will be here when you come back.</Text> : null}
        {!preparing ? <PlanButton big variant="primary" title="Get the questions ready" onPress={prepare} /> : null}
        {note.text ? <Text style={[styles.small, { color: colors.status.error }]}>{note.text}</Text> : null}
      </GlassCard>);
  }

  const notCounted = (
    <NotCounted rows={data.not_counted} sub={sub} text={text} busy={saving}
      loadPic={(r) => planToolsAPI.spotCrop(projectId, r.group_id, r.spot_id, true)}
      onSay={async (r) => {
        setSaving(true);
        try {
          await planToolsAPI.spotAnswer(projectId, r.group_id, r.spot_id, notCountedVerdict(r), r.shown, r.seen);
          await load();
        } catch (e) {
          setNoteFor('');
          await load();
        } finally {
          setSaving(false);
        }
      }} />);

  // ── nothing to ask / all answered ─────────────────────────────────────────
  if (asked) {
    return wrap(
      <GlassCard style={styles.cardGap} contentStyle={styles.pad} hoverEffect={false}>
        <AskedArchitect q={asked.q} busy={saving} onGo={afterArchitect} />
      </GlassCard>);
  }
  const otherSizes = { answered_sizes: answeredSizes(data).filter((x) => !q || x.group_id !== q.group_id) };    // not the one on screen
  const chosenSizes = answeredSizes(otherSizes).length ? <AnsweredSizes data={otherSizes} onOpen={openSize} disabled={saving} /> : null;
  if (finished || data.state === 'none' || data.state === 'done' || !q) {
    const sizeDone = sizeDoneWords(data);
    const words = sizeDone ? { ...doneWords(data), ...sizeDone } : data.state === 'none' ? { ...NOTHING_TO_ASK, extra: '' } : doneWords(data);
    const unsureTags = unsureCount(questions.filter((x) => !isSizeQuestion(x)));
    const unsureSizes = sizeUnsureWords(questions);
    const open = questions.findIndex((x) => !x.answer);          // -1: every question has some answer
    // never "All done" over an open question, however this screen was reached
    const pending = open >= 0;
    const toQuestions = () => { setChangedWords(''); setNoteFor(''); setFinished(false); setIndex(open < 0 ? questions.length - 1 : open); };
    return wrap(
      <View>
      {pending ? (
        <GlassCard style={styles.cardGap} contentStyle={styles.pad} hoverEffect={false}>
          {changedWords ? <Text style={[styles.h1, text]}>{changedWords}</Text> : null}
          <PlanButton big variant={changedWords ? 'primary' : 'plain'} title={changedWords ? 'Answer it' : 'Go to the questions'} disabled={saving} onPress={toQuestions} />
          <PlanButton big variant="plain" title="Back to Takeoff & Model" onPress={() => router.back()} />
        </GlassCard>) : (
      <GlassCard style={styles.cardGap} contentStyle={styles.pad} hoverEffect={false}>
        <View style={styles.row}>
          <CheckCircle2 size={34} color={colors.status.success} />
          <Text style={[styles.h1, styles.grow, text]}>{words.title}</Text>
        </View>
        <Text style={[styles.body2, sub]}>{words.body}</Text>
        {words.extra ? <Text style={[styles.body2, sub]}>{words.extra}</Text> : null}
        {unsureTags ? <Text style={[styles.body2, sub]}>{`${unsureTags} left as Not sure. Nothing is counted for ${unsureTags === 1 ? 'it' : 'them'}.`}</Text> : null}
        {unsureSizes ? <Text style={[styles.body2, sub]}>{unsureSizes}</Text> : null}
        <AnsweredSizes data={data} waiting={waitingOf(questions)} onOpen={openSize} disabled={saving} />
        <ReadByApp summary={data.summary} sub={sub} colors={colors} />
        {notCounted}
        <PlanButton big variant="primary" title="Back to Takeoff & Model" onPress={() => router.back()} />
        {finished && questions.length ? (
          <PlanButton big variant="plain" title="Go back to the questions" disabled={saving} onPress={toQuestions} />) : null}
      </GlassCard>)}
      <NoSlabFloors projectId={projectId} rows={noSlabRows(data)} saving={saving} onUse={enterSlab} text={text} sub={sub} />
      {note.text ? <Notice tone="error">{note.text}</Notice> : null}
      </View>);
  }

  // ── ONE QUESTION ───────────────────────────────────────────────────────────
  const unsure = unsureCount(questions.filter((x) => !isSizeQuestion(x)));
  const sizeQ = isSizeQuestion(q);
  const deck = isDeckQuestion(q);
  const wall = isWallQuestion(q);
  const sameAs = deck ? (sameAsFor(questions, index) || q.same_as) : null;
  const side = (wall || sizeQ) && isDesktop;   // on a laptop the picture stands beside the question, both on the first screen
  const following = !!follow && image.state === 'ok' && (follow.floor ? follow.id === q.group_id : wall && follow.id === q.id);
  // ONE number for every question of the flow (tags, floors, heights and walls): how many are still to be shown. Never also
  // "Question 1 of 6" or "12 of 64 answered".
  const unknown = !!q.unknown;               // a reply was lost, and what is saved could not be read
  const changing = isAnsweredSize(q);
  const heading = unknown ? UNCONFIRMED : changing ? CHANGING : leftWords(questions);
  const answeredWords = unreadWords(data.summary);
  const share = progressShare(questions);
  const here = image.key === `${q.group_id}/${q.spot_id}/${q.geometry_hash || ''}/${q.evidence || ''}`;
  const myNote = note.text && (note.id === '*' || note.id === (sizeQ ? q.group_id : q.id)) ? note.text : '';
  const picAlt = wall ? `The walls of ${q.title}: blue lines are the walls the app counts for this apartment. A name beside a grey wall is the apartment asked about it.`
    : deck && q.pictures && q.pictures.length ? `Sheet ${q.pictures[0].sheet}. The yellow box is the slab thickness note.`
    : deck ? 'No picture of the slab note.'
    : isSizeQuestion(q) ? q.alt
      : isFloorQuestion(q) ? `The plan, sheet ${q.sheet}. Every counted door tag has a green circle and every window tag a blue one.` : `The drawing at the mark ${q.tag}. The yellow box is the place asked about.`;
  const bigName = isFloorQuestion(q) ? 'Make the floor bigger and look around' : 'Make the picture bigger';
  const yesNo = !deck;                  // a wall, tag or whole-floor question: Yes / No / Not sure. A deck question picks a height.

  // The picture's height on a phone: what is left of the middle part under the question's words, never less than 28% of the
  // screen. A deck question has its choices under the picture, so it takes a third of the screen and the page scrolls.
  const avail = (vp > 0 ? vp - askH - 2 * 8 - 6 : win.height * 0.4) - (sizeQ ? restH + 16 : 0);
  const slabQ = deck && (q.one_figure || q.slab_ask);
  const extraLines = !deck ? 0 : (q.changed ? 0.09 : 0) + (q.one_figure ? 0.14 : 0.07);   // one figure: Yes, No and Not sure all show
  const phoneH = deck ? Math.round(win.height * Math.max(0.24, (q.one_figure || q.slab_ask ? 0.43 : 0.36) - extraLines - (q.slab_ask && q.options.length > 1 ? 0.08 : 0))) : Math.round(Math.max(win.height * 0.28, avail));
  const fitW = win.width - 2 * PAD;
  const picHeight = phone ? phoneH : sizeQ ? Math.round(win.height * (side ? 0.62 : 0.5)) : !wall ? undefined : Math.round(win.height * (side ? 0.66 : 0.5));
  const answeredNote = q.answer && yesNo ? (wall ? `${WALL_ANSWER_NOTES[q.answer]}${q.provenance ? ` (${q.provenance})` : ''}` : isWaiting(q) ? '' : sizeQ ? savedNote(q) : `You answered: ${WORD[q.answer] || q.answer}.`) : '';
  const prevThere = index > 0;

  const group = isGroupQuestion(q);
  const picture = group ? (<GroupPictures q={q} phone={phone} colors={colors}
    loadPic={(m) => planToolsAPI.spotCrop(projectId, m.group_id, m.spot_id, q.kind === 'spot_group')} />) : (
    <ZoomPicture ref={zoomRef} maxHeight={picHeight} fitWidth={phone ? fitW : undefined} title={q.question}
      uri={here ? image.uri : ''}
      state={here ? image.state : 'loading'}
      width={image.width} height={image.height}
      startZoom={isFloorQuestion(q) ? 2 : sizeQ ? 'whole' : 1}
      bigName={bigName}
      label={picAlt}
      onRetry={() => getPicture(q)}
    />);
  const pictureCard = phone ? picture : (
    <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>{picture}</GlassCard>);

  // WHICH SIZE WILL YOU ORDER (lib/plan_size_questions.py): the sizes side by side, the suggested one named in words, then the rest
  const goBackButton = phone ? (
    <AnswerButton small text="Go back one question" disabled={saving || !prevThere} onPress={goBack} grow={1.5}
                  icon={(c) => <ArrowLeft size={18} color={c} strokeWidth={2.4} />} />) : null;
  // On a phone the sizes, "Go back" and "Not sure" are pinned and the other two answers stand under the picture; where the letters
  // are so large that the pinned part would cover the question, nothing but "Go back" and "Not sure" is pinned.
  const sizeKey = `${q.group_id}|${win.width}x${win.height}`;
  const stacked = stackFor === sizeKey;
  const free = freeFor === sizeKey;
  const sizeRow = (row, i, rows) => (
    <View key={`row:${row[0].value}`} style={styles.pairRow}>
      {i === rows.length - 1 && row[0].value === 'not_sure' ? goBackButton : null}
      {row.map((c) => (
        <AnswerButton key={c.value} small={!c.size} text={c.text} note={c.note} minHeight={c.size ? 84 : 56} selected={q.picked === c.value}
                      onHeight={c.size && !stacked ? (h) => { if (h > 118) setStackFor(sizeKey); } : undefined}
                      busy={saving && savingKey === c.value} disabled={saving} onPress={() => (c.value === ANOTHER ? setGiving(q.group_id) : answer(c.value))} />))}
    </View>);
  const sizeAnswers = sizeQ ? sizeRows(q, stacked) : [];
  const sizesOnly = sizeAnswers.filter((r) => r[0].pinned), others = sizeAnswers.filter((r) => !r[0].pinned && r[0].value !== 'not_sure');
  const lastRow = sizeAnswers.slice(-1);
  const answerRow = sizeQ ? (
    <View style={styles.answers}>
      {phone ? (
        <>
          {free ? null : (
            <View style={styles.answers} onLayout={(e) => { const h = e.nativeEvent.layout.height; if (h > win.height * 0.24 || win.height - h < 490) setFreeFor(sizeKey); }}>
              {sizesOnly.map(sizeRow)}
            </View>)}
          {lastRow.map(sizeRow)}
        </>) : sizeAnswers.map(sizeRow)}
    </View>) : (
    <View style={styles.answers}>
      {q.marks ? (
        <View style={styles.markRow}>
          {q.marks.map((m) => (
            <AnswerButton key={m} small text={`It is ${m}`} busy={saving && savingKey === markValue(m)}
                          disabled={saving} onPress={() => answer(markValue(m))} />))}
        </View>) : null}
      <View style={styles.pairRow}>
        {q.marks ? null : <AnswerButton text={q.buttons.yes} minHeight={phone ? 84 : 76} selected={q.answer === 'yes'} busy={saving && savingKey === 'yes'}
                      disabled={saving} onPress={() => answer('yes')} />}
        <AnswerButton text={q.buttons.no} minHeight={phone ? 84 : 76} selected={q.answer === 'no'} busy={saving && savingKey === 'no'}
                      disabled={saving} onPress={() => answer('no')} />
      </View>
      <View style={styles.pairRow}>
        {goBackButton}
        <AnswerButton small text={q.buttons.not_sure} selected={q.answer === 'not_sure'} busy={saving && savingKey === 'not_sure'}
                      disabled={saving} onPress={() => answer('not_sure')} grow={phone ? 1 : 1} />
      </View>
    </View>);

  // one tap: the other slab notes and their pictures
  const openNotes = () => {
    if (notesFor === q.id) { notesOpen.current = ''; setNotesFor(''); setAlsoFor(''); return; }
    setNotesFor(q.id);
    const pictured = [...(q.notes || []), ...(q.general_notes || [])];
    // one picture at a time: a sheet set can list dozens of notes, and each picture is drawn by the server
    const fetchOne = (i) => {
      const nt = pictured[i];
      if (!nt) return;
      const k = `${q.id}:${q.evidence}:${nt.n}`;
      setNoteImgs((m) => ({ ...m, [k]: { uri: '', state: 'loading' } }));
      planToolsAPI.deckCrop(projectId, q.id, 'note', nt.n, 0)
        .then((r) => setNoteImgs((m) => ({ ...m, [k]: { uri: r.image, state: 'ok', width: r.width, height: r.height } })))
        .catch(() => setNoteImgs((m) => ({ ...m, [k]: { uri: '', state: 'failed' } })))
        .then(() => { if (notesOpen.current === q.id) fetchOne(i + 1); });
    };
    notesOpen.current = q.id;
    fetchOne(0);
  };
  const noteRow = (nt) => (
    <View key={`note:${nt.n}`} style={styles.optionBox}>
      <Text style={[styles.small, sub]}>{nt.sheet}: {nt.quote}</Text>
      {noteImgs[`${q.id}:${q.evidence}:${nt.n}`] ? (
        <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>
          <ZoomPicture uri={noteImgs[`${q.id}:${q.evidence}:${nt.n}`].uri} state={noteImgs[`${q.id}:${q.evidence}:${nt.n}`].state}
                       width={noteImgs[`${q.id}:${q.evidence}:${nt.n}`].width || 0} height={noteImgs[`${q.id}:${q.evidence}:${nt.n}`].height || 0}
                       startZoom={1} bigName="Make the picture bigger" label={`Sheet ${nt.sheet}. The note: ${nt.quote}`} />
        </GlassCard>) : null}
    </View>);
  // the notes with a thickness in them open with their pictures; the rest are a plain text list at the end
  const opened = !!q && notesFor === q.id;
  const counted = !!q && !!(q.notes_line || q.general_line);
  const alsoKey = q ? q.id || q.group_id : '';      // a size question has no id of its own: its list never stays open on the next one
  const alsoBlock = q && q.also_line && (opened || !counted) ? (
    <View ref={alsoRef} collapsable={false}>
      <PlanButton variant="plain" title={isSizeQuestion(q) && alsoFor === alsoKey ? 'Hide the places' : q.also_line} disabled={saving} onPress={() => setAlsoFor(alsoFor === alsoKey ? '' : alsoKey)} />
      {alsoFor === alsoKey ? (q.also_notes || []).map((nt) => (
        <Text key={`also:${nt.n}`} style={[styles.small, sub]}>{nt.sheet}: {nt.quote}</Text>)) : null}
    </View>) : null;
  const notesBlock = q && (counted || q.also_line) ? (
    <View>
      {opened && q.read_note ? <Text style={[styles.small, sub]}>{q.read_note}</Text> : null}
      {counted ? (
        <PlanButton variant="plain" title={opened ? 'Hide the other slab notes' : (q.notes_line || q.general_line)} disabled={saving}
                    onPress={() => openNotes()} />) : null}
      {opened ? (q.notes || []).map(noteRow) : null}
      {q.general_line && q.notes_line ? (opened ? <Text style={[styles.small, text]}>{q.general_line}</Text> : (
        <PlanButton variant="plain" title={q.general_line} disabled={saving} onPress={() => openNotes()} />)) : null}
      {opened ? (q.general_notes || []).map(noteRow) : null}
      {alsoBlock}
    </View>
  ) : null;
  // a phone: the answers of a size question that are not pinned
  const sizeRest = phone && sizeQ ? (
    <View style={[styles.answers, styles.afterPic]}>
      {free ? sizesOnly.map(sizeRow) : null}
      <View style={styles.answers} onLayout={(e) => { const h = Math.round(e.nativeEvent.layout.height); if (h && Math.abs(h - restH) > 2) setRestH(h); }}>
        {others.map(sizeRow)}
      </View>
    </View>) : null;
  const sizeOnPhone = phone && sizeQ;   // its other places are listed under the picture, so the picture gets the room
  // the question's words (and what else the page says about it)
  const helpTop = helpOpen ? (
    <View style={[styles.helpBox, { backgroundColor: colors.glass.backgroundHover, borderColor: colors.glass.border }]}>
      <Text style={[phone ? styles.helpPhone : styles.body2, text]}>{q.help}</Text>
      <PlanButton title="Hide the help" onPress={toggleHelp} />
    </View>) : null;
  // what is read first, over everything else of the page
  const topOf = (
    <>
      {helpTop}
      {sizeQ && myNote ? <Notice tone="error" style={styles.noticeTop}>{myNote}</Notice> : null}
    </>);
  const words = (
    <View onLayout={phone ? (e) => { const h = Math.round(e.nativeEvent.layout.height); if (h && Math.abs(h - askH) > 2) setAskH(h); } : undefined}>
      {phone ? topOf : null}
      {isWaiting(q) ? <WaitingWords q={q} /> : null}
      <Text style={[phone ? styles.questionPhone : side && sizeQ ? styles.questionSide : styles.question, text]}>{q.question}</Text>
      {phone ? (
        <View style={styles.whereRow}>
          <Text style={[styles.wherePhone, styles.grow, sub]}>{q.where}</Text>
          {here && image.state === 'ok' && !group ? (
            <Pressable onPress={() => zoomRef.current && zoomRef.current.open()} accessibilityRole="button" accessibilityLabel={bigName}
                       style={({ pressed }) => [styles.zoomBtn, { backgroundColor: colors.glass.backgroundHover, borderColor: colors.glass.border }, pressed && { opacity: 0.8 }]}>
              <Search size={22} color={colors.text.primary} strokeWidth={2.4} />
              <Text style={[styles.zoomText, text]} numberOfLines={1}>Bigger</Text>
            </Pressable>) : null}
        </View>
      ) : <Text style={[styles.where, sub]}>{q.where}</Text>}
      {q.changed ? <Text style={[phone ? styles.wherePhone : styles.where, text]}>{q.changed}</Text> : null}
      {sizeOnPhone ? null : phone && deck ? null : notesBlock}
      {q.callout ? <Text style={[styles.body2, text, styles.callout]}>{q.callout}</Text> : null}
      {phone && answeredNote ? <Text style={[styles.small, sub]}>{answeredNote}</Text> : null}
      {myNote && !sizeQ ? <Notice tone="error" style={styles.noticeFlow}>{myNote}</Notice> : null}
    </View>);

  const extras = (
    <View style={styles.extras}>
      {unknown ? <PlanButton title="See what is saved" disabled={saving} onPress={checkSaved} />
        : changing ? <PlanButton title="Keep this answer" disabled={saving} onPress={finishSizes} /> : null}
      {isWaiting(q) ? <ArchitectLine line={q.architect_line} asked={!q.mine} /> : null}
      {sizeOnPhone ? notesBlock : null}
      {q.stale ? <Text style={[styles.small, sub]}>The drawings were read again and these walls changed since the last answer, so you are asked again.</Text> : null}
      {q.finishes ? <Text style={[styles.small, sub]}>{q.finishes} {SAVE_NOTE}</Text> : <Text style={[styles.small, sub]}>{SAVE_NOTE}</Text>}
      {unsure && !sizeQ ? <Text style={[styles.small, sub]}>"Not sure" leaves that count unconfirmed. It is asked again later.</Text> : null}
      {isWaiting(q) ? <Text style={[styles.small, sub]}>"No answer yet" leaves the question with the architect.</Text>
        : sizeQ ? <Text style={[styles.small, sub]}>{`"Not sure": ${SIZE_NOT_SURE.charAt(0).toLowerCase()}${SIZE_NOT_SURE.slice(1).replace('doors', /^window/i.test(q.question) ? 'windows' : 'doors')}`}</Text> : null}
      {chosenSizes ? <View style={styles.chosen}>{chosenSizes}</View> : null}
      <ReadByApp summary={data.summary} sub={sub} colors={colors} />
    </View>);

  // ── the deck-height choices (a height is picked, not yes or no) ───────────
  // A SLAB QUESTION (one figure to confirm, or an ask for the thickness): the answers come first, right under the picture, the
  // sheets it was read from after them (structural first), and the long reasons behind "Why is the app asking?".
  const whyText = q.slab_ask ? q.why : q.read_note && !counted ? q.read_note : '';
  const pics = (slabQ && q.pictures) || [];
  // the last choice on every slab question: any thickness
  const anotherButton = deck && q.other ? (
    <PlanButton big variant="tonal" title={q.other.label} disabled={saving} onPress={() => setPicking(q.id)} />) : null;
  // one question that stands for several floors can always be taken apart
  const splitButton = deck && q.split ? (
    <PlanButton big variant="plain" title={q.split.label} busy={saving && savingKey === 'split'} disabled={saving} onPress={() => answer('split')} />) : null;
  const picker = isWaiting(q) ? (
    <OtherSizePicker visible={giving === q.group_id} name={q.name || ''} about={q.about || ''} saving={saving} onClose={() => setGiving('')}
                     onUse={(size) => { setGiving(''); answer(asPrinted(q, size)); }} />) : deck && q.other ? (
    <ThicknessPicker visible={picking === q.id} floor={q.floor ? `${q.floor[0].toUpperCase()}${q.floor.slice(1)}` : ''}
                     floorToFloorIn={q.other.floor_to_floor_in} floorToFloor={feetInches(q.other.floor_to_floor_in)}
                     prefill={q.other.prefill} note={q.other.note} saving={saving} onClose={() => setPicking('')}
                     onUse={(choice) => { setPicking(''); answer(choice); }} />) : null;

  const proposalBlock = slabQ ? (
    <View style={styles.buttons}>
      {q.one_figure ? (
        <View style={styles.buttons}>
          {q.options.filter((o) => o.proposed).map((o) => (
            <View key={o.id} style={styles.optionBox}>
              {q.earlier_option === o.id ? <Text style={[styles.small, styles.earlier, sub]}>Your earlier answer.</Text> : null}
              <PlanButton big variant="primary" title={o.label} busy={saving && savingKey === o.id} disabled={saving} onPress={() => answer(o.id)} />
            </View>))}
          {q.options.filter((o) => o.keep).map((o) => (
            <PlanButton key={o.id} big variant="tonal" title={o.label} busy={saving && savingKey === o.id} disabled={saving} onPress={() => answer(o.id)} />))}
          {q.buttons.no ? <PlanButton big variant="tonal" title={q.buttons.no} busy={saving && savingKey === 'not_sure'} disabled={saving} onPress={() => answer('not_sure')} /> : null}
          <PlanButton big variant="plain" title={q.buttons.not_sure} busy={saving && savingKey === 'unsure'} disabled={saving} onPress={() => answer('unsure')} />
          {q.options.filter((o) => !o.proposed && !o.keep).map((o) => (
            <View key={o.id} style={styles.optionBox}>
              <PlanButton big variant="tonal" title={`It is ${o.label}`} busy={saving && savingKey === o.id} disabled={saving} onPress={() => answer(o.id)} />
              {o.detail ? <Text style={[styles.small, sub]}>{o.detail}</Text> : null}
            </View>))}
          {anotherButton}
          {splitButton}
        </View>) : (
        <View style={styles.buttons}>
          {q.options.map((o) => (
            <View key={o.id} style={styles.optionBox}>
              {q.earlier_option === o.id ? <Text style={[styles.small, styles.earlier, sub]}>Your earlier answer.</Text> : null}
              <PlanButton big variant="primary" title={o.label} busy={saving && savingKey === o.id} disabled={saving} onPress={() => answer(o.id)} />
              {o.detail ? <Text style={[styles.small, sub]}>{o.detail}</Text> : null}
            </View>))}
          {anotherButton}
          {splitButton}
          <PlanButton big variant="tonal" title={q.buttons.not_sure} busy={saving && savingKey === 'not_sure'} disabled={saving} onPress={() => answer(q.answer === 'yes' ? 'unsure' : 'not_sure')} />
        </View>)}
      {phone ? notesBlock : null}
      {q.unread_note ? <Text style={[styles.small, sub]}>{q.unread_note}</Text> : null}
      {q.one_figure || !pics.length || !q.options.length ? (q.unread || []).map((u, ui) => (
        <View key={`unread:${ui}`}>
          <PlanButton variant="plain" title={u.label} disabled={saving} onPress={() => showUnread(ui)} />
          {slab.option === `unread:${ui}` ? (
            <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>
              <ZoomPicture uri={slab.uri} state={slab.state} width={slab.width || 0} height={slab.height || 0}
                           startZoom={1} bigName="Make the picture bigger"
                           label={`The plan ${u.sheet}. Its slab note could not be read by the app: look for the slab thickness note in the box on the right.`} />
            </GlassCard>) : null}
        </View>
      )) : null}
      {pics.slice(1).map((p, i) => {
        const key = `pic:${i + 1}`;
        return (
          <View key={key}>
            <PlanButton variant="plain" title={`See it on sheet ${p.sheet}`} disabled={saving} onPress={() => showPic(p, key)} />
            {slab.option === key ? (
              <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>
                <ZoomPicture uri={slab.uri} state={slab.state} width={slab.width || 0} height={slab.height || 0}
                             startZoom={1} bigName="Make the picture bigger"
                             label={`Sheet ${p.sheet}. ${slab.boxed === false ? 'Look for the slab thickness note.' : 'The yellow box is the printed note.'}`} />
              </GlassCard>) : null}
          </View>);
      })}
      {whyText ? (
        <View>
          <PlanButton variant="plain" title={whyFor === q.id ? 'Hide' : 'Why is the app asking?'} onPress={() => setWhyFor(whyFor === q.id ? '' : q.id)} />
          {whyFor === q.id ? <Text style={[styles.small, sub]}>{whyText}</Text> : null}
        </View>) : null}
      {q.one_figure && q.types ? <Text style={[styles.small, sub]}>Walls this is about: {q.types}.{q.layers ? ` Board: ${q.layers}.` : ''}</Text> : null}
      {q.provenance ? <Text style={[styles.small, sub]}>Answered: {q.provenance}.</Text> : null}
    </View>) : null;

  const deckBlock = deck && !slabQ ? (
    <View style={styles.buttons}>
      {sameAs ? (
        <PlanButton big variant="primary" title={sameAs.label} busy={saving}
                    onPress={() => answer(sameAs.option_id, sameAs.floor)} />) : null}
      {q.options.map((o, oi) => (
        <View key={o.id} style={styles.optionBox}>
          <PlanButton big variant={q.picked_option === o.id ? 'primary' : 'primary'} title={o.label} busy={saving}
                      onPress={() => answer(o.id)} />
          <Text style={[styles.small, sub]}>{o.detail}</Text>
          {(o.sheets && o.sheets.length ? o.sheets : ['']).map((sh, k) => (
            <View key={`${o.id}:${k}`}>
              <PlanButton variant="plain" title={sh ? `See it on sheet ${sh}` : 'See this on the drawing'} disabled={saving}
                          onPress={() => showSlab(oi, o.id, k)} />
              {slab.option === `${o.id}:${k}` ? (
                <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>
                  <ZoomPicture uri={slab.uri} state={slab.state} width={slab.width || 0} height={slab.height || 0}
                               startZoom={1} bigName="Make the picture bigger"
                               label={`The drawing${sh ? ` ${sh}` : ''} that prints this choice (${o.label}). ${slab.boxed === false ? 'The whole sheet is shown; look for the slab thickness note.' : 'The yellow box is the printed thickness.'}`} />
                </GlassCard>) : null}
            </View>
          ))}
        </View>
      ))}
      {anotherButton}
      {(q.unread || []).map((u, ui) => (
        <View key={`unread:${ui}`}>
          <PlanButton variant="plain" title={u.label} disabled={saving} onPress={() => showUnread(ui)} />
          {slab.option === `unread:${ui}` ? (
            <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>
              <ZoomPicture uri={slab.uri} state={slab.state} width={slab.width || 0} height={slab.height || 0}
                           startZoom={1} bigName="Make the picture bigger"
                           label={`The structural plan ${u.sheet}. Its slab note could not be read by the app: look for the slab thickness note in the box on the right.`} />
            </GlassCard>) : null}
        </View>
      ))}
      {phone ? null : <PlanButton big variant="plain" title={q.buttons.not_sure} disabled={saving} onPress={() => answer('not_sure')} />}
      {phone ? notesBlock : null}
      {q.types ? <Text style={[styles.small, sub]}>Walls this is about: {q.types}.{q.layers ? ` Board: ${q.layers}.` : ''}</Text> : null}
      {q.provenance ? <Text style={[styles.small, sub]}>Answered: {q.provenance}.</Text> : null}
    </View>) : null;


  // ── after a No: tap where a wall is missing ───────────────────────────────
  const tapWordsBlock = following ? (
    <View>
      <Text style={[phone ? styles.questionPhone : styles.question, text]}>{follow.floor ? TAG_TAP_TITLE : TAP_TITLE}</Text>
      <Text style={[phone ? styles.helpPhone : styles.body2, sub]}>{follow.floor ? TAG_TAP_HELP : TAP_HELP}</Text>
      <Text style={[styles.where, phone && styles.wherePhone, text]}>{tapWords(follow.taps.length)}</Text>
      {phone && myNote ? <Notice tone="error" style={styles.noticeFlow}>{myNote}</Notice> : null}
    </View>) : null;
  const tapButtons = following ? (
    <View style={phone ? styles.pairRow : styles.buttons}>
      {phone ? <AnswerButton small text="Skip" disabled={saving} onPress={() => finishFollow(false)} /> : null}
      <PlanButton big variant="primary" title={follow.taps.length ? 'Send these places and go on' : 'Go on'} busy={saving}
                  onPress={() => finishFollow(true)} style={phone ? styles.sendBtn : null} />
      {phone ? null : <PlanButton big variant="plain" title="Skip" disabled={saving} onPress={() => finishFollow(false)} />}
    </View>) : null;

  // ── a PHONE: top, the question and its picture, and the answers pinned at the bottom ───────────────────
  if (phone) {
    const topBar = (
      <View style={styles.topBar}>
        <View style={styles.topRow}>
          <Pressable onPress={() => router.back()} accessibilityRole="button" accessibilityLabel="Back to Takeoff & Model" style={styles.topBack}>
            <ArrowLeft size={24} color={text.color} strokeWidth={2.2} />
            <Text style={[styles.label, text]}>Back</Text>
          </Pressable>
          <Text style={[styles.topStep, text]} accessibilityRole="header">{heading}</Text>
          {following ? <View style={styles.topBack} /> : (
            <Pressable onPress={toggleHelp}
                       accessibilityRole="button" accessibilityLabel="How do I decide? Show or hide the help" accessibilityState={{ expanded: helpOpen }}
                       style={[styles.topBack, styles.topHelp, helpOpen && { backgroundColor: withAlpha(colors.primary, 0.22) }]}>
              <CircleHelp size={24} color={text.color} strokeWidth={2.2} />
              <Text style={[styles.label, text]}>Help</Text>
            </Pressable>)}
        </View>
        <View style={styles.topRow2}>
          {saved && saved.text.length > SHORT_LINE ? null : <View style={styles.grow}>{changing ? null : <Bar share={share} colors={colors} thin />}</View>}
          {saved ? (
            <View style={styles.savedRow} accessibilityLiveRegion="polite">
              <Check size={20} color={colors.status.success} strokeWidth={3} />
              <Text style={[styles.small, styles.savedText, text]}>{saved.text}</Text>
            </View>
          ) : answeredWords ? <Text style={[styles.small, sub]}>{answeredWords}</Text> : null}
        </View>
      </View>);
    return (
      <AnimatedBackground>
        <SafeAreaView style={styles.flex} edges={['top', 'bottom']}>
          {topBar}
          <View style={styles.flex} onLayout={(e) => { const h = Math.round(e.nativeEvent.layout.height); if (h && Math.abs(h - vp) > 2) setVp(h); }}>
            <ScrollView ref={scrollRef} style={styles.flex} contentContainerStyle={[styles.phoneBody, { paddingBottom: dockH + 24 }]} showsVerticalScrollIndicator={false}>
              {following ? (
                <View>
                  <TapPicture uri={image.uri} width={image.width} height={image.height} taps={follow.taps}
                    maxHeight={Math.round(Math.max(win.height * 0.28, vp - 190 - 2 * PAD))} fitWidth={fitW}
                    label={follow.floor ? 'The floor. Tap each tag with no circle.' : 'The drawing. Tap on a wall the blue lines miss.'}
                    onTap={(t) => setFollow((f) => (f ? { ...f, taps: toggleTap(f.taps, t) } : f))} />
                  <View style={styles.afterPic}>{tapWordsBlock}</View>
                </View>
              ) : (
                <View ref={phoneBody} collapsable={false}>
                  {words}
                  <View style={styles.picGap}>{picture}</View>
                  {sizeRest}
                  {deckBlock}{proposalBlock}
                  {deck && !helpOpen ? <Text style={[styles.helpPhone, sub]}>{q.help}</Text> : null}
                  {extras}
                  {notCounted}
                </View>
              )}
            </ScrollView>
          </View>
          <View onLayout={(e) => setDockH(Math.round(e.nativeEvent.layout.height))} style={[styles.dock, { backgroundColor: colors.glass.background, borderTopColor: colors.glass.border }]}>
            {following ? tapButtons : yesNo ? answerRow : (
              <View style={styles.pairRow}>
                <AnswerButton small text="Go back one question" disabled={saving || !prevThere} onPress={goBack} grow={1.5}
                              icon={(c) => <ArrowLeft size={18} color={c} strokeWidth={2.4} />} />
                {q.one_figure || q.slab_ask ? null : <AnswerButton small text={q.buttons.not_sure} disabled={saving} onPress={() => answer('not_sure')} busy={saving && savingKey === 'not_sure'} />}
              </View>)}
          </View>
          {picker}
        </SafeAreaView>
      </AnimatedBackground>);
  }

  // ── a laptop or a tablet ───────────────────────────────────────────────────
  if (following) {
    const tapPic = (
      <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>
        <TapPicture uri={image.uri} width={image.width} height={image.height} taps={follow.taps} maxHeight={picHeight}
          label={follow.floor ? 'The floor. Tap each tag with no circle.' : 'The drawing. Tap on a wall the blue lines miss.'}
          onTap={(t) => setFollow((f) => (f ? { ...f, taps: toggleTap(f.taps, t) } : f))} />
      </GlassCard>);
    const tapping = (<View>{tapWordsBlock}{tapButtons}{myNote ? <Notice tone="error" style={styles.noticeFlow}>{myNote}</Notice> : null}</View>);
    return wrap(
      <View>
        <Text style={[styles.step, text]}>{heading}{follow.floor ? '' : '  ·  No. Thank you. Your No is saved.'}</Text>
        {side ? (
          <View style={styles.sideBySide}><View style={styles.sidePic}>{tapPic}</View><View style={styles.sideAsk}>{tapping}</View></View>
        ) : (<View>{tapPic}{tapping}</View>)}
      </View>);
  }
  const asking = (
    <View>
      {words}
      {sizeQ || helpOpen ? null : <Text style={[styles.body2, sub]}>{q.help}</Text>}
      {yesNo ? <View style={styles.buttons}>{answerRow}</View> : <View>{deckBlock}{proposalBlock}</View>}
      {picker}
      {answeredNote && !wall ? <Text style={[styles.small, styles.noticeTop, sub]}>{answeredNote}</Text> : null}
      {wall && answeredNote ? <Text style={[styles.small, sub]}>{answeredNote}</Text> : null}
      {sizeQ && !helpOpen ? <Text style={[styles.body2, sub]}>{q.help}</Text> : null}
      {extras}
      {index > 0 ? (
        <PlanButton variant="plain" title="Go back one question" disabled={saving} onPress={goBack} />
      ) : null}
    </View>);
  return wrap(
    <View>
      <View style={styles.stepRow}>
        <Text style={[styles.step, text]}>{heading}{answeredWords ? `  ·  ${answeredWords}` : ''}</Text>
        {saved ? (
          <View style={styles.savedRow} accessibilityLiveRegion="polite">
            <Check size={22} color={colors.status.success} strokeWidth={3} />
            <Text style={[styles.body2, styles.savedText, text]}>{saved.text}</Text>
          </View>) : null}
        <Pressable onPress={toggleHelp} accessibilityRole="button" accessibilityLabel="How do I decide? Show or hide the help"
                   accessibilityState={{ expanded: helpOpen }} style={[styles.topHelp, styles.helpWide, helpOpen && { backgroundColor: withAlpha(colors.primary, 0.22) }]}>
          <CircleHelp size={24} color={text.color} strokeWidth={2.2} />
          <Text style={[styles.label, text]}>Help</Text>
        </Pressable>
      </View>
      {changing ? null : <Bar share={share} colors={colors} />}
      {topOf}
      {side ? (
        <View style={styles.sideBySide}>
          <View style={styles.sidePic}>{pictureCard}</View>
          <View style={styles.sideAsk}>{asking}</View>
        </View>
      ) : group ? (<View>{asking}{pictureCard}</View>) : (<View>{pictureCard}{asking}</View>)}
      {notCounted}
    </View>);
}

const SLAB_NOTES_SHOWN = 6;

/** The floors with no slab question: one line each with the reason, and "Enter the slab thickness" for a person who knows it. */
function NoSlabFloors({ projectId, rows, saving, onUse, text, sub }) {
  const [picking, setPicking] = useState('');
  const [all, setAll] = useState('');          // the floor whose slab notes are all shown
  const [pic, setPic] = useState({ key: '', uri: '', state: 'idle', width: 0, height: 0 });
  if (!rows.length) return null;
  const show = async (r, p) => {
    const key = `${r.question_id}:${p.n}`;
    setPic({ key, uri: '', state: 'loading', width: 0, height: 0 });
    try {
      const got = await planToolsAPI.deckCrop(projectId, r.question_id, p.part, p.n, p.k);
      setPic({ key, uri: got.image, state: 'ok', width: got.width, height: got.height });
    } catch (e) {
      setPic({ key, uri: '', state: 'failed', width: 0, height: 0 });
    }
  };
  const row = rows.find((r) => r.question_id === picking);
  return (
    <GlassCard style={styles.cardGap} contentStyle={styles.pad} hoverEffect={false}>
      <Text style={[styles.label, text]} accessibilityRole="header">{NO_SLAB_TITLE}</Text>
      {rows.map((r) => (
        <View key={r.question_id} style={styles.optionBox}>
          <Text style={[styles.body2, text]}>{r.line}</Text>
          {(all === r.question_id ? r.notes || [] : (r.notes || []).slice(0, SLAB_NOTES_SHOWN)).map((n) => (
            <Text key={`${n.sheet}|${n.quote}`} style={[styles.small, sub]}>{`${n.sheet}: "${n.quote}"`}</Text>
          ))}
          {(r.notes || []).length > SLAB_NOTES_SHOWN && all !== r.question_id ? (
            <PlanButton variant="plain" title={`Show all ${r.notes.length} slab notes`} onPress={() => setAll(r.question_id)} />) : null}
          {(r.pictures || []).map((p) => (
            <View key={p.n}>
              <PlanButton variant="plain" title={`See sheet ${p.sheet}`} disabled={saving} onPress={() => show(r, p)} />
              {pic.key === `${r.question_id}:${p.n}` ? (
                <ZoomPicture uri={pic.uri} state={pic.state} width={pic.width || 0} height={pic.height || 0}
                             startZoom={1} bigName="Make the picture bigger" label={`Sheet ${p.sheet}.`} />) : null}
            </View>
          ))}
          <PlanButton variant="tonal" title={r.other.label} disabled={saving} onPress={() => setPicking(r.question_id)} />
        </View>
      ))}
      <Text style={[styles.small, sub]}>Enter a slab only if you know it. This does not have to be answered.</Text>
      {row ? (
        <ThicknessPicker visible floor={row.floor ? `${row.floor[0].toUpperCase()}${row.floor.slice(1)}` : ''}
                         floorToFloorIn={row.other.floor_to_floor_in} floorToFloor={feetInches(row.other.floor_to_floor_in)}
                         prefill={row.other.prefill} note={row.other.note} saving={saving} onClose={() => setPicking('')}
                         onUse={(choice) => { setPicking(''); onUse(row, choice); }} />) : null}
    </GlassCard>);
}

const styles = StyleSheet.create({
  markRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 8 },
  flex: { flex: 1 },
  grow: { flex: 1 },
  spinner: { marginTop: spacing.xl },
  center: { alignItems: 'center', justifyContent: 'center', gap: spacing.sm, padding: spacing.lg },
  header: { flexDirection: 'row', alignItems: 'center', gap: spacing.md,
            paddingHorizontal: spacing.lg, paddingVertical: spacing.sm },
  backWord: { minHeight: 56, minWidth: 56, paddingHorizontal: spacing.sm, justifyContent: 'center' },
  body: { padding: spacing.lg, paddingBottom: spacing.xl * 2 },
  cardGap: { marginBottom: spacing.md },
  pad: { padding: spacing.lg, gap: spacing.md },
  picCard: { padding: spacing.sm },
  sideBySide: { flexDirection: 'row', gap: spacing.lg, alignItems: 'flex-start' },
  sidePic: { flex: 1.25 },
  sideAsk: { flex: 1 },
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  h1: { fontSize: 28, lineHeight: 34, fontWeight: '800', letterSpacing: -0.4 },
  step: { fontSize: 20, lineHeight: 26, fontWeight: '700', marginBottom: spacing.xs },
  bar: { height: 12, borderRadius: 6, overflow: 'hidden', marginBottom: spacing.md },
  barThin: { height: 10, borderRadius: 5, marginBottom: 0 },
  barFill: { height: 12, borderRadius: 6 },
  question: { fontSize: 32, lineHeight: 38, fontWeight: '800', letterSpacing: -0.5, marginTop: spacing.sm },
  questionPhone: { fontSize: 22, lineHeight: 28, fontWeight: '800', letterSpacing: -0.2 },
  where: { fontSize: 20, lineHeight: 26, fontWeight: '600', marginBottom: spacing.sm },
  whereRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, marginTop: 2 },
  zoomBtn: { minHeight: 48, borderRadius: 14, borderWidth: 1.5, paddingHorizontal: 10, paddingVertical: 4, flexDirection: 'row', alignItems: 'center', gap: 6 },
  zoomText: { fontSize: 16, lineHeight: 19, fontWeight: '800' },
  questionSide: { fontSize: 26, lineHeight: 32, fontWeight: '800', letterSpacing: -0.3 },
  stepRow: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', columnGap: spacing.lg },
  wherePhone: { fontSize: 16, lineHeight: 22, fontWeight: '600', marginTop: 2 },
  helpPhone: { fontSize: 17, lineHeight: 25, marginTop: spacing.sm },
  body2: { fontSize: 18, lineHeight: 26 },
  callout: { fontWeight: '700', marginBottom: 6 },
  small: { fontSize: 16, lineHeight: 24 },
  // tight: it sits between the picture and the Yes button, which stays right under the picture
  earlier: { lineHeight: 18 },
  label: { fontSize: 18, fontWeight: '700' },
  buttons: { gap: spacing.sm, marginVertical: spacing.md },
  optionBox: { gap: spacing.xs, marginBottom: spacing.sm },
  extras: { gap: spacing.sm, marginTop: spacing.md },
  chosen: { marginVertical: spacing.md },
  groupGrid: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'flex-start', gap: 8 },
  groupCell: { marginBottom: 6 },
  groupCap: { fontSize: 16, lineHeight: 22, fontWeight: '700', marginTop: 2 },
  // answers
  answers: { gap: spacing.sm },
  pairRow: { flexDirection: 'row', gap: spacing.sm },
  ans: { flexBasis: 0, borderRadius: 16, paddingHorizontal: 10, paddingVertical: 8, alignItems: 'center', justifyContent: 'center' },
  ansRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6 },
  btnNote: { fontSize: 16, lineHeight: 20, textAlign: 'center' },
  btnWord: { fontWeight: '800', textAlign: 'center' },
  btnRest: { fontSize: 17, lineHeight: 22, fontWeight: '600', textAlign: 'center', flexShrink: 1 },
  btnHead: { fontSize: 26, lineHeight: 30, fontWeight: '800' },
  sendBtn: { flexGrow: 2, flexBasis: 0, minHeight: 56 },
  // the phone's frame
  topBar: { paddingHorizontal: PAD, paddingTop: 4, paddingBottom: spacing.sm, gap: 6 },
  topRow: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' },
  topBack: { minHeight: 48, minWidth: 48, flexDirection: 'row', alignItems: 'center', gap: 4, paddingRight: 8 },
  topHelp: { paddingHorizontal: 10, borderRadius: 14 },
  topStep: { fontSize: 20, lineHeight: 26, fontWeight: '800', textAlign: 'center', flexShrink: 1 },
  topRow2: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  phoneBody: { paddingHorizontal: PAD, paddingTop: 8, paddingBottom: 8 },
  picGap: { marginTop: 6 },
  afterPic: { marginTop: 8 },
  dock: { paddingHorizontal: PAD, paddingTop: PAD, paddingBottom: PAD, borderTopWidth: 1 },
  notice: { flexDirection: 'row', alignItems: 'center', gap: 10, borderWidth: 2, borderRadius: 14, paddingVertical: 10, paddingHorizontal: 14 },
  noticeFlow: { marginTop: spacing.sm },
  noticeTop: { marginBottom: spacing.sm },
  helpBox: { borderWidth: 1.5, borderRadius: 14, padding: spacing.md, gap: spacing.sm, marginBottom: spacing.md },
  helpWide: { minHeight: 48, flexDirection: 'row', alignItems: 'center', gap: 6, marginLeft: 'auto' },
  savedRow: { flexDirection: 'row', alignItems: 'center', gap: 4, flexShrink: 1 },
  savedText: { fontWeight: '700', flexShrink: 1 },
  noticeText: { flex: 1, fontSize: 17, lineHeight: 24, fontWeight: '700' },
});
