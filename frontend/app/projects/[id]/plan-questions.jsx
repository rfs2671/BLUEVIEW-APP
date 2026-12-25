import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  View, StyleSheet, ScrollView, Pressable, ActivityIndicator, Platform, useWindowDimensions,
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
import TapPicture from '../../../src/components/TapPicture';
import ZoomPicture from '../../../src/components/ZoomPicture';
import HeaderBrand from '../../../src/components/HeaderBrand';
import { useWordBackRoom } from '../../../src/components/CornerInset';
import { planToolsAPI, isRefusal } from '../../../src/utils/api';
import { StaleNotice } from '../../../src/components/DrawingFiles';
import { useAuth } from '../../../src/context/AuthContext';
import { useTheme } from '../../../src/context/ThemeContext';
import { useIsDesktop } from '../../../src/hooks/useIsDesktop';
import { spacing } from '../../../src/styles/theme';
import { withAlpha } from '../../../src/styles/semanticColors';
import { canUsePlanTools, canRunPlanReading } from '../../../src/utils/planTools';
import {
  progressWords, progressShare, nextOpen, inOrder, unsureCount, preparingWords, preparingShare, doneWords, withAnswer, isFloorQuestion,
  NOTHING_TO_ASK, SAVE_NOTE, failWords, isDeckQuestion, sameAsFor, newQuestionWords, noSlabRows, NO_SLAB_TITLE, allAnswered,
  isWallQuestion, wallProgressWords, wallProgressShare, WALL_ANSWER_NOTES,
  TAP_TITLE, TAP_HELP, toggleTap, tapWords,
  pictureKey, SKIP, SETTLE_MS, skippedOpen, skippedWords, skippedLine, pictureFailedWords, NO_PICTURE, NO_PICTURE_HELP, notTakenWords,
  notTakenBrief, mergeLists, wasRead, isWaiting, notAllWords, LOOKING, openWords, openFailWords, prepareFailWords, goneWords, goneDone, placesFailWords,
  changesNotSaved, changeWords, LAST_NOT_SAVED, lowWindow,
} from '../../../src/utils/planQuestions';
import { feetInches } from '../../../src/utils/slabPicker';
import { listsAhead, pictureAhead, askPicture, forgetAhead, sendAnswer } from '../../../src/utils/questionsAhead';
import { lastKey, readLast, keepLast, dropLast } from '../../../src/utils/lastKnown';
import { readingSeen } from '../../../src/utils/readingWatch';
import { afterPaint } from '../../../src/utils/afterPaint';
import { useReadingWatch } from '../../../src/hooks/useReadingWatch';
import { backOr } from '../../../src/utils/goBack';

// Project -> Takeoff & Model -> "quick questions". For somebody who has never used an app:
// ONE picture, ONE question, big buttons. The picture is the exact spot on the drawing with
// the printed tag in a yellow box. "Not sure" is always allowed and leaves that count unconfirmed.
// The server (lib/plan_spot_questions.py) chooses the few questions and keeps each answer with who
// gave it, their role and the date. Words 16 points or more; every tap 48 or taller.
//
// ON A PHONE (under 768 wide) a person may answer dozens in one sitting, so the screen never scrolls to reach an answer:
//   top    Back, "Question 5 of 72", Help, the bar
//   middle the question and the picture, made as big as the screen allows (the page scrolls only for the extras)
//   bottom the answers, pinned: Yes and No side by side and the same in every way, then "Go back one question", "Skip this one"
//          and "Not sure"
// ON ITS SIDE, or in a zoomed laptop window (low: under 600 tall), the picture stands on the left at the full height, the question and
// its answers on the right.
// An answer moves on by itself to the next question (its picture is already fetched), a line says it was saved, and
// "Go back one question" opens the one before so it can be changed (the server keeps the latest answer).
//
// NOBODY GETS STUCK (live, 2026-12-23: a picture and every answer to it failed, and there was no way past it):
//   the picture   Yes, No and a thickness can be pressed only while its picture is on the screen; "Try again" sits where it goes
//   an answer     that was not taken is said beside the buttons
//   Skip this one always works: it sends nothing. The question stays open, and the end screen says so
//   the end       comes after every question was seen once: answered, "Not sure" or skipped. It says what is left, a change that did
//                 not arrive too, and "All done" only over a list read after the last answer (the server may have more to ask)
//   a list        that does not come never hides the questions of the others
//
// NOBODY WAITS (2026-12-24). The question of the last visit is on the screen at once (look, do not answer yet), the tag questions
// open before the other lists are here, and a Yes, No or Not sure moves on at once and is sent behind it (goOnAtOnce). "Saved" is said
// only when the server has it; if it was not saved, its question comes back and says so.

const POLL_MS = 5000;
const PAD = 12;                      // the page's side padding on a phone: the picture gets everything else
const PHONE_MAX = 768;
const SAY_SAVING_MS = 300;           // an answer that is not in by then is said to be on its way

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
function AnswerButton({ text, onPress, busy, disabled, selected, minHeight = 56, grow = 1, small, tight }) {
  const { colors, isDark } = useTheme();
  const off = !!disabled && !busy;
  const bg = selected ? withAlpha(colors.primary, isDark ? 0.30 : 0.18) : colors.glass.backgroundHover;
  const fg = off ? colors.text.muted : colors.text.primary;
  return (
    <Pressable
      onPress={onPress}
      delayPressIn={0}      /* the web waits 50 ms before a button looks pressed, in case the finger is scrolling */
      disabled={!!disabled || !!busy}
      accessibilityRole="button"
      accessibilityLabel={selected ? `${text}. This is your saved answer.` : text}
      accessibilityState={{ disabled: !!disabled || !!busy, busy: !!busy, selected: !!selected }}
      style={({ pressed }) => [styles.ans, tight && styles.ansTight, { minHeight, flexGrow: grow, backgroundColor: bg,
        borderColor: selected ? colors.primary : colors.glass.border, borderWidth: selected ? 3 : 1.5 },
      pressed && !off ? { opacity: 0.8, transform: [{ scale: 0.98 }] } : null, off ? { opacity: 0.5 } : null]}
    >
      {busy ? <ActivityIndicator color={fg} />
        : (
          <View style={styles.ansRow}>
            {selected ? <Check size={22} color={colors.primary} strokeWidth={3} /> : null}
            {small ? <Text style={[styles.btnWord, { color: fg, fontSize: tight ? 16 : 17 }]}>{text}</Text> : <AnswerWords text={text} color={fg} />}
          </View>
        )}
    </Pressable>
  );
}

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

// Which list this is: the questions in it, and whether the app is still getting more ready.
const listKey = (d) => `${d && (d.state === 'preparing' || d.state === 'needs_prepare') ? 'waiting:' : ''}${((d && d.questions) || []).map((x) => x.spot_id).join(',')}`;

// The one name every kind of question has (a tag question has no `id`), the same when its drawing is read again.
const nameOf = (q) => `${q.group_id}/${q.spot_id}`;

// true once `what` has been on the screen for SETTLE_MS
function useSettled(what) {
  const [there, setThere] = useState(null);
  useEffect(() => {
    const t = setTimeout(() => setThere(what), SETTLE_MS);
    return () => clearTimeout(t);
  }, [what]);
  return there === what;
}

const WORD = { yes: 'Yes', no: 'No', not_sure: 'Not sure' };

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
  const [note, setNote] = useState({ text: '', id: '' });   // an error: for one question, or '*' for the screen; `at`: the button it is about, `brief`: for a short screen
  const [saved, setSaved] = useState(null);         // { text, n, skipped }: the line after an answer or a skip, gone in a moment
  // this visit, by pictureKey: skipped (still open), seen (what was answered just now), and the answers sent that got no reply
  // (its number while it is on its way, then 'lost', then 'asked': the list is being read to find out). Read and changed as things happen; redraw() shows it.
  // `want`: the last answer given to a question until the server took it (holdsAnswer); `gone`: refused, for the question left the list
  const visit = useRef({ skipped: new Set(), seen: new Map(), sent: new Map(), want: new Map(), gone: new Set() }).current;
  const [drawn, redrawn] = useState(0);
  const redraw = useCallback(() => redrawn((n) => n + 1), []);
  const queue = useRef(new Map()).current;          // the calls on their way, one after the other for each question (inOrder)
  const sending = useRef(0);                        // the answer on its way; a skip does not wait for it
  const [helpOpen, setHelpOpen] = useState(false);
  const [notesFor, setNotesFor] = useState('');     // a question whose "other slab notes" are open
  const [alsoFor, setAlsoFor] = useState('');       // a question whose text list of notes with no thickness is open
  const notesOpen = useRef('');                     // the question whose note pictures are still being fetched
  const [noteImgs, setNoteImgs] = useState({});     // their pictures, by "question:note"
  const [whyFor, setWhyFor] = useState('');         // a slab question whose "Why is the app asking?" is open
  const [picking, setPicking] = useState('');       // a slab question whose thickness picker is open
  const [finished, setFinished] = useState(false);  // the screen after the last question
  const [failSaid, setFailSaid] = useState('');     // why a list did not open
  const [aside, setAside] = useState(false);        // the tags are not ready: the other questions are answered meanwhile
  const [notLooked, setNotLooked] = useState(-1);   // the end: how many answers there were when looking for more questions failed
  const [changedWords, setChangedWords] = useState('');   // a save there was refused and there are questions again
  const [dockH, setDockH] = useState(90);           // phone: the height of the bottom bar, kept clear under the last button
  const [picW, setPicW] = useState(0);              // low: the width the picture has on the left
  const [vp, setVp] = useState(0);                  // phone: the height of the middle part (between the top and the answers)
  const [askH, setAskH] = useState(150);            // phone: the measured height of the question's words
  const seq = useRef(0);
  const sideSeq = useRef(0);   // the pictures a button opens: their own count, so opening one never drops the question's picture
  const keepId = useRef('');                        // after a refresh stay on this question (its drawing was read again)
  const zoomRef = useRef(null);                     // the big view of the picture on screen (a phone opens it from beside the question)
  const crops = useRef(new Map());                  // pictures already fetched (the next question's is fetched ahead)

  const setNoteFor = (t, forId = '*', more = {}) => setNote({ text: t, id: forId, ...more });

  // The list as it is NOW: what comes back late is put into this one, never into the list that was on screen when it left.
  const listNow = useRef(null);
  const put = useCallback((d) => { listNow.current = d; setData(d); }, []);
  const changes = useRef([]);                       // every answer taken, so a list whose reading began before it does not undo it
  const change = useCallback((fn) => {
    changes.current.push(fn);
    if (listNow.current) put({ ...listNow.current, questions: fn(listNow.current.questions || []) });
  }, [put]);
  // `known`: how many of those answers the list on the screen was read after; `going`: the newest reading under way
  const reads = useRef({ begun: 0, shown: 0, known: 0, going: null }).current;
  const atEnd = useRef(false);
  atEnd.current = finished;
  const onScreen = useRef('');                      // the question being shown (nameOf)

  const who = allowed ? String((user && (user.id || user._id)) || '') : '';
  const lastAt = lastKey(who, projectId, 'questions');
  const onItsWay = useRef(null);                    // the answer sent behind the next question: a promise of whether it was saved, or null
  const early = useRef(null);                       // and what it is, { key, value, before }: a list read meanwhile does not know it
  const [sendingNow, setSendingNow] = useState(false);
  const [saySaving, setSaySaving] = useState(false);
  const stateNow = useRef('loading');
  stateNow.current = loadState;

  // Reads the three lists. `quiet`: a failure is the caller's to say. `turn`: the caller will decide what is shown next, unless the
  // person has moved on since (then the question on screen stays). null only when none of them came.
  // `first`: the page opens. What Takeoff & Model asked for already is used, and the tag questions go on the screen before the other
  // lists are here; `more` says that those are still coming, so no total is said yet ("Question 1", not "Question 1 of 8").
  const read = useCallback(async ({ quiet = false, turn = null, first = false } = {}) => {
    const mine = (reads.begun += 1);
    const known = changes.current.length;
    const noReply = [...visit.sent.keys()].filter((k) => typeof visit.sent.get(k) !== 'number');   // this list says if they were saved
    const errors = [];
    if (!first) forgetAhead();
    const asked = listsAhead(who, projectId);
    if (first && see !== 'floors') {
      let whole = false;
      Promise.allSettled([asked.spot, asked.deck, asked.walls]).then(() => { whole = true; });
      const tags = await asked.spot.catch(() => null);
      await new Promise((done) => { setTimeout(done, 0); });      // everything already here: go straight to the whole list
      if (!whole && mine === reads.begun && tags && tags.state === 'ready' && (tags.questions || []).some((x) => !x.answer)) {
        const seenThere = listNow.current && (tags.questions || []).find((x) => nameOf(x) === onScreen.current);
        if (seenThere && !seenThere.answer && !visit.skipped.has(pictureKey(seenThere))) keepId.current = onScreen.current;
        put({ ...tags, spot_state: tags.state, came: { spot: true }, more: true });
        setLoadState('ok');
      }
    }
    const [spot, deck, walls] = await Promise.all([asked.spot, asked.deck, asked.walls]
      .map((p) => p.catch((e) => { errors.push(e); return null; })));
    if (mine < reads.shown) return listNow.current;    // a list read later is on screen already
    if (errors.some(isRefusal)) dropLast(lastAt);      // not this person's to see any more: not on the next visit either
    setFailSaid(errors.length ? openFailWords(errors) : '');
    if (!spot && !deck && !walls) {
      if (quiet) return null;
      if (listNow.current && listNow.current.checking) put(null);
      // nothing stays finished over a list that was not read: the next good one decides again
      setFinished(false);
      startedFor.current = '';
      setLoadState('failed');
      return null;
    }
    const was = listNow.current;
    reads.shown = mine;
    reads.known = known;
    const d = mergeLists(was, { spot, deck, walls });
    d.questions = changes.current.slice(known).reduce((qs, fn) => fn(qs), d.questions || [])
      .map((x) => (!x.answer && visit.seen.get(pictureKey(x)) === 'not_sure' ? { ...x, answer: 'not_sure' } : x))
      .map((x) => { const e = early.current; if (!e || pictureKey(x) !== e.key) return x; e.before = x.answer; return { ...x, answer: e.value }; });
    if (first && was) {
      // Stay on the question somebody is looking at, unless the one of the last visit turns out to be answered or was skipped.
      const on = d.questions.find((x) => nameOf(x) === onScreen.current);
      if (on && !visit.skipped.has(pictureKey(on)) && !(was.checking && on.answer)) keepId.current = onScreen.current;
      if (atEnd.current) setFinished(false);           // the end of the tags alone: the whole list decides again
    }
    if (turn !== null) {
      if (turn === sending.current || atEnd.current) startedFor.current = listKey(d); else keepId.current = onScreen.current;
    }
    noReply.forEach((k) => {
      const q = ((was && was.questions) || []).find((x) => pictureKey(x) === k);
      if (typeof visit.sent.get(k) !== 'number' && (!q || wasRead(q, { spot, deck, walls }))) visit.sent.delete(k);
    });
    put(d);
    setLoadState('ok');
    return d;
  }, [projectId, who, see, lastAt, put, reads, visit]);
  const load = useCallback((how) => {
    const known = changes.current.length;
    const promise = read(how);
    reads.going = { known, promise };
    return promise;
  }, [read, reads]);

  // The question that was on screen last time, with its picture, so there is something to look at right away. It cannot
  // be answered until the server has said that it is still open (`checking`).
  useEffect(() => {
    if (!lastAt) return undefined;
    let live = true;
    readLast(lastAt).then((l) => {
      if (!live || !l || !l.data.q || !l.data.picture || listNow.current || stateNow.current !== 'loading') return;
      put({ state: 'ready', questions: [l.data.q], more: true, checking: true });
      setImage({ key: pictureKey(l.data.q), uri: l.data.picture.image, state: 'ok', old: true, width: l.data.picture.width, height: l.data.picture.height });
      setLoadState('ok');
    });
    return () => { live = false; };
  }, [lastAt, put]);

  // THE DRAWINGS WERE READ AGAIN while this screen is open: its questions and pictures are about the old ones. The
  // question stays to look at, cannot be answered, and everything is asked for again. How the reading stands is asked
  // first and the lists right behind it: one that ends in between is then an end, not a list that is old for good.
  const ends = useReadingWatch(projectId, allowed, async () => readingSeen(projectId, await planToolsAPI.planReadingStatus(projectId)), { now: true });
  useEffect(() => { if (allowed) load({ first: true }); }, [allowed, load]);
  useEffect(() => {
    if (!ends) return;
    crops.current.clear();
    setFollow(null);
    sending.current += 1; setSaving(false); setSavingKey('');
    reads.shown = reads.begun + 1;                     // a list that was on its way is about the old drawings
    if (listNow.current) put({ ...listNow.current, checking: true, came: {} });      // and none of the old ones is kept for one that does not come
    load({ turn: -1 });
  }, [ends, load, put, reads]);

  // The app is finding the places on the drawings: ask again every few seconds, say what is happening.
  useEffect(() => {
    if (!data || data.state !== 'preparing') return undefined;
    const t = setInterval(() => load(aside ? { quiet: true, turn: -1 } : {}), POLL_MS);   // aside: the question on the screen stays
    return () => clearInterval(t);
  }, [data, load, aside]);

  const prepare = useCallback(async () => {
    setNoteFor('');
    try { await planToolsAPI.spotPrepare(projectId); } catch (e) { setNoteFor(prepareFailWords(e)); return; }
    await load();
  }, [projectId, load]);

  const questions = (data && data.questions) || [];
  const q = questions[index] || null;
  onScreen.current = q ? nameOf(q) : '';
  // From the last visit: look, do not answer yet. The picture is asked for again too, the drawing may have changed.
  const checking = !!(data && (data.checking || image.old));

  // Two quick taps are one answer: what came on the screen a moment ago cannot be pressed yet (the second tap was meant for the one
  // before). Yes, No and a thickness wait for their picture too, and are grey until then.
  const view = finished ? 'end' : !q ? '' : follow && follow.id === q.id ? `follow:${q.id}` : pictureKey(q);
  const settled = useSettled(view);
  const looked = useSettled(`${view}|${image.key}|${image.state}`);
  // "Skip this one" is never grey, so it goes by the clock: only the tail of a double tap is dropped, and nothing on the first screen
  const came = useRef({ view: '', at: 0 }).current;
  useEffect(() => { came.at = came.view ? Date.now() : 0; came.view = view; }, [view, came]);
  const tooSoon = useCallback(() => Date.now() - came.at < SETTLE_MS, [came]);

  // What to show from a list: the next question to answer, or the end screen when each was seen once.
  const place = useCallback((d, from) => {
    const list = (d && d.questions) || [];
    const to = nextOpen(list, from, visit.skipped, visit.seen);
    setIndex(Math.max(0, to));
    if (to < 0 && isWaiting(d && d.state)) setAside(false); else if (to < 0 && list.length) setFinished(true);
    return to;
  }, [visit]);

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
      await sendAnswer(() => planToolsAPI.deckAnswer(projectId, row.question_id, choice, undefined, row.evidence, row.floor_revs));
      // its line goes at once, also when the list does not come now
      put({ ...listNow.current, deck_no_slab: noSlabRows(listNow.current).filter((r) => r.question_id !== row.question_id) });
      const d = await load();
      if (!d) return;
      startedFor.current = listKey(d);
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
        if (words) { startedFor.current = listKey(d); setChangedWords(words); setNoteFor(''); }
      }
    } finally {
      setSaving(false);
    }
  }, [projectId, load, put, questions]);
  const scrollRef = useRef(null);
  const win = useWindowDimensions();
  const low = lowWindow(win.width, win.height);
  const phone = low || win.width < PHONE_MAX;
  // a new question starts at the top: the picture first (the buttons are far below it, so the page was left scrolled down). One that comes
  // back because its answer was not saved stands where it was: what happened is said beside its buttons, not out of sight below.
  const scrolledTo = useRef(0);
  const backAt = useRef(0);
  const onScroll = (e) => { scrolledTo.current = e.nativeEvent.contentOffset.y; };
  // where the page stands at this moment. In a browser the list tells it a tenth of a second late, and a quick tap is sooner.
  const standsAt = () => {
    const list = scrollRef.current;
    const box = Platform.OS === 'web' && list && list.getScrollableNode ? list.getScrollableNode() : null;
    return box && typeof box.scrollTop === 'number' ? box.scrollTop : scrolledTo.current;
  };
  useEffect(() => {
    const y = backAt.current;
    backAt.current = 0; scrolledTo.current = y;
    if (scrollRef.current && scrollRef.current.scrollTo) scrollRef.current.scrollTo({ y, animated: false });
  }, [q && nameOf(q)]);
  // a refusal over the answers takes room: a phone brings the foot of the picture back into sight above it
  const picFoot = useRef(0);
  useEffect(() => {
    if (!phone || low || !note.text || !picFoot.current || !vp || !scrollRef.current || !scrollRef.current.scrollTo) return;
    if (picFoot.current > vp) scrollRef.current.scrollTo({ y: picFoot.current - vp, animated: false });
  }, [phone, low, note, vp]);
  // the line after an answer goes by itself
  useEffect(() => {
    if (!saved) return undefined;
    const t = setTimeout(() => setSaved(null), 2400);
    return () => clearTimeout(t);
  }, [saved]);

  // An answer that takes a moment is said to be on its way, and closing the page then asks first (on the web).
  useEffect(() => {
    setSaySaving(false);
    if (!sendingNow) return undefined;
    const t = setTimeout(() => setSaySaving(true), SAY_SAVING_MS);
    return () => clearTimeout(t);
  }, [sendingNow]);
  useEffect(() => {
    if (!(sendingNow || saving) || typeof window === 'undefined' || !window.addEventListener) return undefined;
    const ask = (e) => { e.preventDefault(); e.returnValue = ''; };
    window.addEventListener('beforeunload', ask);
    return () => window.removeEventListener('beforeunload', ask);
  }, [sendingNow, saving]);

  // Start at the first question nobody has answered, once per list (or on the question that was on screen, after a refresh).
  const startedFor = useRef('');
  useEffect(() => {
    const key = listKey(data);
    const keep = keepId.current;
    keepId.current = '';                             // for this list only
    if (key && startedFor.current !== key) {
      startedFor.current = key;
      const kept = keep ? questions.findIndex((x) => nameOf(x) === keep) : -1;
      if (kept >= 0) { setIndex(kept); return; }
      place(data, 0);
      // everything has an answer and some floors have no slab question: the finished screen, where they are listed
      if (allAnswered(questions) && noSlabRows(data).length) setFinished(true);
    }
  }, [data]); // eslint-disable-line react-hooks/exhaustive-deps

  // One picture per question, per set of walls and per evidence: a drawing that was read again is fetched again.
  const fetchCrop = useCallback((q) => {
    const k = pictureKey(q);
    let p = crops.current.get(k);
    if (!p) {
      p = (pictureAhead(who, projectId, k) || askPicture(projectId, q)).then((r) => { if (!r || !r.image) throw new Error('no picture came back'); return r; });
      const mine = p;
      crops.current.set(k, p);
      p.then((r) => { mine.got = r; }, () => { if (crops.current.get(k) === mine) crops.current.delete(k); });
      while (crops.current.size > 6) crops.current.delete(crops.current.keys().next().value);
    }
    return p;
  }, [projectId, who]);

  // The picture as it goes on the screen, when it is already here: then it comes up WITH its question, in one drawing.
  // Only from what is kept for this list: after a reading that is empty (see `ends`), so an old picture cannot come back.
  const pictureHere = (x) => {
    const got = x && (crops.current.get(pictureKey(x)) || {}).got;
    return got ? { key: pictureKey(x), uri: got.image, state: 'ok', width: got.width, height: got.height } : null;
  };

  const showPicture = useCallback((q) => {
    const key = pictureKey(q);
    const n = (seq.current += 1);
    if (isDeckQuestion(q) && !(q.pictures && q.pictures.length)) { setImage({ key, uri: '', state: 'none', width: 0, height: 0 }); return; }   // it never had one
    const here = pictureHere(q);
    if (here) { setImage((was) => (was.key === key && was.uri === here.uri && was.state === 'ok' && !was.old ? was : here)); return; }
    setImage((was) => (was.old && was.key === key ? was : { key, uri: '', state: 'loading', width: 0, height: 0 }));
    fetchCrop(q)
      .then((r) => { if (n === seq.current) setImage({ key, uri: r.image, state: 'ok', width: r.width, height: r.height }); })
      .catch(() => { if (n === seq.current) setImage({ key, uri: '', state: 'failed', width: 0, height: 0 }); });
  }, [fetchCrop]);

  // The picture of the question on screen.
  useEffect(() => {
    if (!q || !allowed) return undefined;
    if (data && data.checking) { seq.current += 1; return undefined; }         // last visit's picture stays up until the list has answered
    sideSeq.current += 1;
    setSlab((was) => (was.state === 'idle' ? was : { key: '', uri: '', state: 'idle', option: '' })); setNotesFor(''); notesOpen.current = ''; setAlsoFor('');
    showPicture(q);
    return undefined;
  }, [q && q.group_id, q && q.spot_id, q && q.geometry_hash, q && q.evidence, !!(data && data.checking), projectId, allowed]); // eslint-disable-line react-hooks/exhaustive-deps

  // Once this picture is up, fetch the next question's, then the one after it: tapping an answer then shows the next
  // picture at once, also for somebody who answers quickly.
  useEffect(() => {
    if (!q || !allowed || image.state !== 'ok' || checking) return;
    const to = nextOpen(questions, index + 1, visit.skipped, visit.seen);
    if (to < 0 || to === index) return;
    fetchCrop(questions[to]).then(() => {
      const then = nextOpen(questions, to + 1, visit.skipped, visit.seen);
      if (then >= 0 && then !== index && then !== to) return fetchCrop(questions[then]);
      return null;
    }).catch(() => null);
  }, [image.state, index, questions.length, checking]); // eslint-disable-line react-hooks/exhaustive-deps

  // Keep the open question and its picture for the next visit. Nothing left to answer: keep nothing.
  useEffect(() => {
    if (!data || checking) return undefined;
    if (data.state !== 'ready') { dropLast(lastAt); return undefined; }
    if (!q || q.answer || image.state !== 'ok' || image.key !== pictureKey(q)) return undefined;
    const t = setTimeout(() => keepLast(lastAt, { q, picture: { image: image.uri, width: image.width, height: image.height } }), 1000);
    return () => clearTimeout(t);
  }, [data, q, image, checking, lastAt]);

  // Every question of the list was seen: ask the server for what comes next. New questions are shown; with none, the end screen.
  const afterLast = useCallback(async () => {
    const turn = sending.current;
    const d = await load({ quiet: true, turn });
    if (turn !== sending.current) return;              // skipped meanwhile
    if (d) { place(d, 0); return; }
    setNotLooked(changes.current.length); setFinished(true);
  }, [load, place]);

  // On from the question `key` was: the next one, or what the server has after the last.
  const goOn = useCallback(async (key) => {
    const list = (listNow.current && listNow.current.questions) || [];
    const to = nextOpen(list, list.findIndex((x) => pictureKey(x) === key) + 1, visit.skipped, visit.seen);
    if (to < 0) await afterLast(); else setIndex(to);
  }, [afterLast, visit]);

  // One answer on its way to the server. `now`: the question as it is when its turn comes (an answer to it may still be on its way).
  // What is on the glass comes first: making the request took part of the time a tap has.
  const deliver = useCallback((q, value, sameAs, now) => {
    const send = (q) => (isWallQuestion(q) ? planToolsAPI.wallAnswer(projectId, q.id, value, q.geometry_hash)
      : isDeckQuestion(q) ? planToolsAPI.deckAnswer(projectId, q.id, value, sameAs, q.evidence, q.floor_revs)
        : planToolsAPI.spotAnswer(projectId, q.group_id, q.spot_id, value));
    return sendAnswer(() => inOrder(queue, nameOf(q), () => afterPaint().then(() => send(now()))));
  }, [projectId, queue]);

  // It is taken: from here on every list says so, also when the person has gone on and also one that was being read meanwhile.
  const taken = useCallback((q, value, choice, res) => {
    const key = pictureKey(q);
    const reset = !!(res && res.reset_completeness);
    visit.seen.set(key, value);
    change((qs) => {
      const i = qs.findIndex((x) => pictureKey(x) === key);
      if (i < 0) return qs;
      if (reset) qs.forEach((x) => { if (x.group_id === q.group_id && isFloorQuestion(x)) visit.seen.delete(pictureKey(x)); });
      return withAnswer(qs, i, value, reset).map((x, k) => (k === i && isDeckQuestion(x)
        ? { ...x, floor_revs: (res && res.floor_revs) || x.floor_revs, picked_option: x.options.some((o) => o.id === choice) ? choice : null } : x));
    });
  }, [change, visit]);

  // It was not taken, and its question is on the screen: what happened is said beside the buttons.
  const refused = useCallback(async (e, q, choice, turn) => {
    const passed = () => turn !== sending.current;
    const status = e && e.response && e.response.status;
    if (status !== 409) { setNoteFor(notTakenWords(e), nameOf(q), { at: String(choice), brief: notTakenBrief(e) }); return; }
    // The drawings were read again: this question's walls changed since its picture. Refresh the list, stay on this
    // question (its new picture is fetched) and say so, in words that tell what to do.
    setNoteFor(isWallQuestion(q)
      ? `The walls of ${q.title} changed. Look at the new picture and answer again, or tap "${SKIP}".`
      : notTakenWords(e));                         // for the screen, not the question: it may have left the list
    keepId.current = nameOf(q);                         // also when this read fails and "Try again" brings the list
    const d = await load({ turn });
    if (passed()) return;
    if (!d) { setNoteFor(LAST_NOT_SAVED); return; }   // it is not known yet over which question this will stand
    keepId.current = '';
    const to = d.questions.findIndex((x) => nameOf(x) === nameOf(q));
    if (to >= 0) setIndex(to);
    else {                                              // it is gone: another question, or the end, is on the screen
      visit.gone.add(nameOf(q));
      setNoteFor(place(d, 0) < 0 ? '' : goneWords(e));
    }
    if (scrollRef.current && scrollRef.current.scrollTo) scrollRef.current.scrollTo({ y: 0, animated: false });
  }, [load, place, visit]);

  // THE TAP DOES NOT WAIT FOR THE SERVER. A yes, no or not sure moves on at once and is sent behind it. An answer whose reply decides
  // what is shown next (a thickness, a No about walls, the last question) still waits.
  // ONE AT A TIME. An answer given while the one before it is still on its way waits for that one: on a slow line a person
  // never gets several answers ahead of what is saved, and a page that is closed can lose one answer at most.
  const goOnAtOnce = useCallback((was, value, turn, at, to) => {
    const key = pictureKey(was);
    const list = listNow.current.questions;
    const seenBefore = visit.seen.get(key);
    const want = { choice: value };
    const mine = { key, value, before: list[at].answer, y: standsAt() };
    early.current = mine;
    visit.sent.set(key, turn); visit.want.set(key, want); visit.seen.set(key, value);
    setSaved(null); setSaving(false); setSavingKey('');
    put({ ...listNow.current, questions: withAnswer(list, at, value, false) });
    setIndex(to);
    const picture = pictureHere(list[to]);
    if (picture) setImage(picture);
    setSendingNow(true);
    const now = () => ((listNow.current && listNow.current.questions) || []).find((x) => pictureKey(x) === key) || was;
    const done = () => { early.current = null; onItsWay.current = null; setSendingNow(false); if (visit.sent.get(key) === turn) visit.sent.delete(key); };
    onItsWay.current = deliver(was, value, undefined, now).then((res) => {
      done();
      if (visit.want.get(key) === want) visit.want.delete(key);
      taken(was, value, value, res);
      setSaved({ text: `Saved: ${WORD[value] || ''}.`, n: Date.now() });
      return true;
    }, (e) => {
      done();
      const status = e && e.response && e.response.status;
      want.refused = !!status;
      if (!status) visit.sent.set(key, 'lost');        // no reply: it may have arrived, only the list can say
      if (seenBefore === undefined) visit.seen.delete(key); else visit.seen.set(key, seenBefore);
      const qs = ((listNow.current && listNow.current.questions) || []).map((x) => (pictureKey(x) === key ? { ...x, answer: mine.before } : x));
      if (listNow.current) put({ ...listNow.current, questions: qs });
      // the end says what is open and what was lost; else its question comes back
      if (atEnd.current) { if (status) setNoteFor('One of your answers was not saved.'); redraw(); return false; }
      const back = (sending.current += 1);
      setSaving(false); setSavingKey(''); setPicking(''); setFollow(null); setSaved(null);
      const i = qs.findIndex((x) => nameOf(x) === nameOf(was));
      if (i >= 0) {
        if (nameOf(was) !== onScreen.current) backAt.current = mine.y;
        setIndex(i);
        const its = pictureHere(qs[i]);
        if (its) setImage(its);                        // with its question, in one drawing: a page without it is too short to stand there
      }
      refused(e, was, value, back);
      return false;
    });
  }, [deliver, taken, refused, put, redraw, visit]);

  const answer = useCallback(async (value, sameAs) => {
    if (!q || saving || checking || !settled) return;
    const choice = value;
    const key = pictureKey(q);
    const turn = (sending.current += 1);              // a skip takes the next number: what comes back later moves nothing
    const passed = () => turn !== sending.current;
    setNoteFor('');
    if (onItsWay.current) {
      setSaving(true); setSavingKey(String(value));
      await onItsWay.current;
      if (passed()) return;                            // skipped meanwhile, or the one before was not saved and is back on the screen
    }
    const list = (listNow.current && listNow.current.questions) || [];
    const at = list.findIndex((x) => pictureKey(x) === key);
    if (at >= 0 && !isDeckQuestion(q) && !(isWallQuestion(q) && value === 'no')) {
      const to = nextOpen(withAnswer(list, at, value, false), at + 1, visit.skipped, new Map(visit.seen).set(key, value));
      if (to >= 0 && to !== at) { goOnAtOnce(q, value, turn, at, to); return; }
    }
    setSaving(true);
    setSavingKey(String(value));
    visit.sent.set(key, turn);
    const want = { choice, revs: q.floor_revs };
    if (choice !== 'split') visit.want.set(key, want);
    const heard = (then) => { if (visit.sent.get(key) !== turn) return; if (then) visit.sent.set(key, then); else visit.sent.delete(key); };   // unless it was answered again
    const now = () => { const x = ((listNow.current && listNow.current.questions) || []).find((y) => pictureKey(y) === key) || q; want.revs = x.floor_revs; return x; };
    try {
      const res = await deliver(q, value, sameAs, now);
      heard();
      if (visit.want.get(key) === want) visit.want.delete(key);
      if (isDeckQuestion(q)) value = res && res.answer === 'yes' ? 'yes' : 'not_sure';
      if (choice !== 'split') taken(q, value, choice, res);
      if (passed()) return;                            // skipped while it was on its way
      if (choice === 'split' || (isDeckQuestion(q) && q.one_figure && choice === 'not_sure')) {   // the No button; "Not sure" sends 'unsure'
        // A No to the app's reading: those floors are now ASKED (with what the app read shown). "These floors are different": nothing
        // is answered, now one floor each. The list is read again, and the next thing shown is that ask, not question 1.
        const d = await load({ turn });
        if (!d || passed()) return;
        const mine = q.floor_keys || [];
        const to = (d.questions || []).findIndex((x) => isDeckQuestion(x) && (choice === 'split' || (x.slab_ask && x.rejected)) && (x.floor_keys || []).some((k) => mine.includes(k)));
        if (to >= 0) setIndex(to); else place(d, 0);
        setSaved({ text: to < 0 ? 'Saved.' : choice === 'split' ? 'Now one floor at a time.' : 'Saved. Now: how thick is it?', n: Date.now() });
        return;
      }
      setSaved({ text: isDeckQuestion(q) ? 'Saved.' : `Saved: ${WORD[value] || ''}.`, n: Date.now() });
      if (isWallQuestion(q) && value === 'no') {
        // The No is saved. One optional follow-up before moving on: where is a wall missing?
        setFollow({ id: q.id, name: nameOf(q), key, hash: q.geometry_hash, taps: [] });
        return;
      }
      await goOn(key);
    } catch (e) {
      const status = e && e.response && e.response.status;
      // refused: it is as it was. No reply: it may have arrived, and nobody says it is open before the list was read
      heard(status ? '' : 'lost');
      want.refused = !!status;
      if (passed()) { redraw(); return; }              // skipped meanwhile: another question, or the end screen, is up
      await refused(e, q, choice, turn);
    } finally {
      if (!passed()) { setSaving(false); setSavingKey(''); }
    }
  }, [q, saving, checking, load, visit, deliver, taken, refused, goOnAtOnce, place, goOn, redraw, settled]);

  // "Skip this one": on to the next open question. Nothing is sent, so it works when the server refuses, when the line is
  // lost and while an answer is still on its way. The question stays open; the end screen says so.
  const skip = useCallback(() => {
    if (!q || tooSoon()) return;
    sending.current += 1; keepId.current = '';
    setSaving(false); setSavingKey(''); setNoteFor(''); setPicking('');
    const key = pictureKey(q);
    if (!q.answer) visit.skipped.add(key);
    if (data.checking && data.more) { setSaved({ text: skippedLine(false), n: Date.now(), skipped: true }); return; }   // the last visit's: the list on its way brings the next
    if (q.answer === 'not_sure') visit.seen.set(key, q.answer);
    const kept = changesNotSaved([q], visit.want).length > 0;
    if (!q.answer || kept || visit.sent.has(key)) setSaved({ text: skippedLine(visit.sent.has(key), kept), n: Date.now(), skipped: true });
    place(data, index + 1);
  }, [q, data, index, visit, place, tooSoon]);

  // The end stands on a list read after the last answer: the server may have more to ask (tags come about ten at a time, a No to a slab
  // brings a new question), and only the list can say if an answer that got no reply was saved. New questions are shown.
  useEffect(() => {
    if (!finished || sendingNow || (data && data.more)) return;     // an answer, or the rest of the first list, is still on its way
    const lost = [...visit.sent.keys()].filter((k) => visit.sent.get(k) === 'lost');
    const n = changes.current.length;
    if (!lost.length && (reads.known === n || notLooked === n)) return;
    lost.forEach((k) => visit.sent.set(k, 'asked'));
    const turn = sending.current;
    const going = !lost.length && reads.going && reads.going.known === n ? reads.going.promise : load({ quiet: true, turn });
    going.then((d) => {
      if (turn !== sending.current || !atEnd.current) return;     // on a question again
      if (!d) { setNotLooked(n); return; }
      if (changes.current.length !== n) return;                   // one more answer was taken meanwhile: it is read once more
      if (isWaiting(d.state)) { setAside(false); setFinished(false); return; }
      if (nextOpen(d.questions, 0, visit.skipped, visit.seen) < 0) return;
      place(d, 0); setFinished(false);
      setSaved({ text: 'There are more questions.', n: Date.now(), skipped: true });
    });
  }, [finished, drawn, data, notLooked, load, place, reads, visit, sendingNow]);
  const lookAgain = useCallback(() => { reads.known = -1; reads.going = null; setNotLooked(-1); setNoteFor(''); setFinished(true); redraw(); }, [reads, redraw]);

  // After a No: send the places tapped (optional), then go on to the next question.
  const finishFollow = useCallback(async (send) => {
    const f = follow;
    if (!f || (saving && send) || tooSoon()) return;   // "Skip" works while the places are still on their way
    const turn = (sending.current += 1);
    setSaving(true);
    setNoteFor('');
    try {
      if (send && f.taps.length) await sendAnswer(() => inOrder(queue, f.name, () => planToolsAPI.wallAnswer(projectId, f.id, 'no', f.hash, f.taps)));
    } catch (e) {
      // the places are a bonus: the No itself is already saved. Said here, beside "Skip", never over the next question.
      if (turn === sending.current) { setSaving(false); setNoteFor(placesFailWords(e), f.name); }
      return;
    }
    if (turn !== sending.current) return;
    try {
      setFollow(null);
      await goOn(f.key);
    } finally {
      if (turn === sending.current) setSaving(false);
    }
  }, [follow, saving, projectId, goOn, queue, tooSoon]);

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

  const brandRoom = useWordBackRoom(160);
  const header = (
    <View style={styles.header}>
      <SoftPebble onPress={() => backOr(router, `/projects/${projectId}/plan-tools`)} accessibilityLabel="Back" hitSlop={10}>
        <ArrowLeft size={20} strokeWidth={1.5} color={text.color} />
      </SoftPebble>
      <Pressable onPress={() => backOr(router, `/projects/${projectId}/plan-tools`)} accessibilityRole="button" accessibilityLabel="Back" style={styles.backWord}>
        <Text style={[styles.label, text]}>Back</Text>
      </Pressable>
      <HeaderBrand style={brandRoom} />
    </View>
  );
  const pageWidth = { maxWidth: isDesktop ? 1180 : 640, alignSelf: 'center', width: '100%' };
  // a drawing added, replaced or deleted after the reading these questions came from
  const stale = <StaleNotice projectId={projectId} allowed={allowed} mayRun={canRunPlanReading(user)} onUpdate={() => router.push(`/projects/${projectId}/plan-tools`)} />;
  const wrap = (children) => (
    <AnimatedBackground>
      <SafeAreaView style={styles.flex} edges={['top']}>
        {header}
        <ScrollView ref={scrollRef} onScroll={onScroll} scrollEventThrottle={100} contentContainerStyle={styles.body}><View style={pageWidth}>{stale}{children}</View></ScrollView>
      </SafeAreaView>
    </AnimatedBackground>
  );

  // The shape of a question while it is coming, not a spinner on an empty page.
  const block = (h, extra) => <View style={[styles.waitBlock, { height: h, backgroundColor: colors.border.subtle }, extra]} />;
  const opening = (
    <View accessibilityLabel="Opening the questions">
      <Text style={[styles.body2, sub]}>Opening the questions...</Text>
      {block(12)}
      {block(30, { width: '85%' })}
      {block(phone ? Math.round(win.height * 0.42) : 420)}
      <View style={styles.pairRow}>{block(64, styles.grow)}{block(64, styles.grow)}</View>
    </View>);
  if (!allowed && authLoading) return wrap(opening);
  if (!allowed) {
    return wrap(
      <GlassCard style={styles.cardGap} contentStyle={styles.pad} hoverEffect={false}>
        <Text style={[styles.h1, text]}>This is for company admins and project managers</Text>
      </GlassCard>);
  }
  if (loadState === 'loading') {
    return wrap(opening);
  }
  if (loadState === 'failed' || !data) {
    return wrap(
      <GlassCard style={styles.cardGap} contentStyle={styles.pad} hoverEffect={false}>
        <Text style={[styles.h1, text]}>The questions did not open</Text>
        <Text style={[styles.body2, sub]}>{failSaid}</Text>
        <PlanButton big variant="primary" title="Try again" onPress={() => { setLoadState('loading'); load(); }} />
      </GlassCard>);
  }

  // ── no question on the screen: the tags are not ready, nothing to ask, or every question was seen ─────────────
  const waiting = isWaiting(data.state);
  if (finished || data.state === 'none' || data.state === 'done' || !q || (waiting && !aside)) {
    const open = questions.findIndex((x) => !x.answer);          // -1: every question has some answer
    // never "All done" over an open question, however this screen was reached
    const pending = open >= 0;
    const calm = (fn) => () => { if (!tooSoon()) fn(); };         // this screen came up under the finger
    // to question `i`: whatever is still being read moves nothing then
    const goTo = (i) => { sending.current += 1; setNoteFor(''); setChangedWords(''); setAside(true); setFinished(false); setIndex(i); };
    const unsureN = unsureCount(questions);
    const unsureAt = questions.findIndex((x) => x.answer === 'not_sure');
    // to an open one, else the first left "Not sure" (each of them once more), else the last, to change it
    const toQuestions = () => { visit.seen.clear(); goTo(open >= 0 ? open : unsureAt >= 0 ? unsureAt : questions.length - 1); };
    const cards = [];                                             // { title, body, extra, buttons: [title, onPress, quiet] }
    const looking = finished && (sendingNow || !!data.more || (reads.known !== changes.current.length && notLooked !== changes.current.length));
    if (looking) cards.push(sendingNow ? { title: 'Saving your answer...', busy: true } : { ...LOOKING, busy: true });
    // a change that did not arrive: the question still holds its earlier answer
    const kept = changesNotSaved(questions, visit.want);
    const late = kept.filter((x) => visit.sent.has(pictureKey(x)));
    [[kept.filter((x) => !late.includes(x)), false], [late, true]].forEach(([qs, maybe]) => {
      if (!qs.length) return;
      const w = changeWords(qs.length, maybe);
      cards.push({ ...w, buttons: [[w.button, () => goTo(questions.indexOf(qs[0]))]] });
    });
    const left = skippedOpen(questions, visit.skipped);          // said to be open, never "All done"
    if (left.length && !changedWords && nextOpen(questions, 0, visit.skipped, visit.seen) < 0) {
      const w = skippedWords(left.length, left.filter((x) => visit.sent.has(pictureKey(x))).length);
      cards.push({ ...w, buttons: [[w.button, () => { visit.skipped.clear(); goTo(questions.indexOf(left[0])); }]] });
    } else if (pending) {
      cards.push({ title: changedWords || openWords(questions.filter((x) => !x.answer).length),
        buttons: [[changedWords ? 'Answer it' : 'Go to the questions', toQuestions]] });
    }
    const gone = [...visit.gone].filter((n) => !questions.some((x) => nameOf(x) === n)).length;
    if (gone) cards.push(goneDone(gone, questions.some((x) => x.answer)));
    if (!looking && (data.lost || data.unchecked || (finished && notLooked === changes.current.length))) {
      cards.push({ ...notAllWords(data.lost, failSaid), buttons: [['Try again', lookAgain]] });
    }
    if (!cards.length && !waiting) {
      const words = data.state === 'none' ? NOTHING_TO_ASK : doneWords(data);
      cards.push({ ...words, done: true });
    }
    const last = cards[cards.length - 1];
    if (last && !pending && !looking) {
      if (unsureN) last.extra = [last.extra, `${unsureN} left as Not sure. Nothing is counted for ${unsureN === 1 ? 'it' : 'them'}.`].filter(Boolean).join(' ');
      if (finished && questions.length && !kept.length) last.buttons = [...(last.buttons || []), ['Go back to the questions', toQuestions, true]];
    }
    const leads = (c) => (c.buttons || []).some((b) => !b[2]);     // the first card with something to do has the dark button
    const lead = waiting ? -1 : cards.findIndex(leads);
    const preparing = data.state === 'preparing';
    return wrap(
      <View>
        {waiting ? (
          <GlassCard style={styles.cardGap} contentStyle={styles.pad} hoverEffect={false}>
            <Text style={[styles.h1, text]}>{preparing ? 'Getting the pictures ready' : 'A few counts need your eyes'}</Text>
            <Text style={[styles.body2, sub]}>
              {preparing ? preparingWords(data.progress)
                : 'The app could not read some tags on the drawings. It will find them and show you each one, so you can say what it is. It takes a few minutes.'}
            </Text>
            {preparing ? <Bar share={preparingShare(data.progress)} colors={colors} /> : null}
            {preparing ? <Text style={[styles.small, sub]}>You can leave this page. The questions will be here when you come back.</Text> : null}
            {!preparing ? <PlanButton big variant="primary" title="Get the questions ready" onPress={prepare} /> : null}
            {!preparing && data.problem ? <Text style={[styles.small, { color: colors.status.error }]}>{data.problem}</Text> : null}
            {note.text ? <Text style={[styles.small, { color: colors.status.error }]}>{note.text}</Text> : null}
          </GlassCard>) : null}
        {cards.map((c, i) => (
          <GlassCard key={c.title} style={styles.cardGap} contentStyle={styles.pad} hoverEffect={false}>
            <View style={styles.row}>
              {c.done ? <CheckCircle2 size={34} color={colors.status.success} /> : c.busy ? <ActivityIndicator color={colors.primary} /> : null}
              <Text style={[styles.h1, styles.grow, text]} accessibilityRole="header">{c.title}</Text>
            </View>
            {c.body ? <Text style={[styles.body2, sub]}>{c.body}</Text> : null}
            {c.extra ? <Text style={[styles.body2, sub]}>{c.extra}</Text> : null}
            {(c.buttons || []).map(([title, go, quiet]) => (
              <PlanButton key={title} big title={title} disabled={saving} onPress={calm(go)} variant={quiet ? 'plain' : i === lead ? 'primary' : 'tonal'} />))}
          </GlassCard>))}
        {waiting && !finished ? null : (
          <PlanButton big variant={lead >= 0 ? 'plain' : 'primary'} title="Back to Takeoff & Model" onPress={calm(() => backOr(router, `/projects/${projectId}/plan-tools`))} style={styles.cardGap} />)}
        <NoSlabFloors projectId={projectId} rows={waiting && !finished ? [] : noSlabRows(data)} saving={saving} onUse={enterSlab} text={text} sub={sub} />
        {note.text && !waiting ? <Notice tone="error">{note.text}</Notice> : null}
      </View>);
  }

  // ── ONE QUESTION ───────────────────────────────────────────────────────────
  const unsure = unsureCount(questions);
  const deck = isDeckQuestion(q);
  const wall = isWallQuestion(q);
  const others = questions.filter((x) => !isWallQuestion(x));     // the wall questions count on their own ("12 of 64 answered")
  const walls = questions.filter(isWallQuestion);
  const sameAs = deck ? (sameAsFor(questions, index) || q.same_as) : null;
  const side = wall && isDesktop;       // a wall question on a laptop: the picture beside the question, both on the first screen
  const following = wall && follow && follow.id === q.id && image.state === 'ok';
  // "Question 5 of 72": the walls count among themselves, the other questions among themselves (as before)
  const heading = data.checking ? 'Your next question' : data.more ? `Question ${index + 1}` : wall ? `Question ${Math.max(1, walls.findIndex((x) => x.id === q.id) + 1)} of ${walls.length}` : progressWords(index, others.length);
  const answeredWords = checking ? 'Checking for changes...' : wall ? wallProgressWords(questions) : '';
  const share = data.more ? 0 : wall ? wallProgressShare(questions) : progressShare(others);
  const here = image.key === pictureKey(q);
  // a person says Yes or No only to a picture on the screen (or to a slab question that never had one: its words are the whole question)
  const blind = checking || !(here && looked && (image.state === 'ok' || image.state === 'none'));
  const noPic = here && image.state === 'failed';                 // q.help says what to look at in the picture: not said without one
  const short = phone && win.height < 600;                        // a small phone, or one on its side
  const myNote = note.text && (note.id === '*' || note.id === nameOf(q)) ? (short && note.brief) || note.text : '';
  // A laptop's slab question is a long column of buttons: a refusal is said under the one that was pressed. What is about the whole
  // screen (the list was read again) is said at the top.
  const pressed = !deck || !note.at ? '' : note.at === 'unsure' || note.at === 'not_sure' || note.at === 'split' || q.options.some((o) => o.id === note.at) ? note.at : 'other';
  const said = (...at) => (!phone && myNote && at.includes(pressed) ? <Notice tone="error" style={styles.noticeFlow}>{myNote}</Notice> : null);
  const onTop = !phone && myNote && note.id === '*' && !wall;
  const picAlt = wall ? `The walls of ${q.title}: blue lines are the walls the app counts for this apartment. A name beside a grey wall is the apartment asked about it.`
    : deck && q.pictures && q.pictures.length ? `Sheet ${q.pictures[0].sheet}. The yellow box is the slab thickness note.`
    : deck ? 'No picture of the slab note.'
      : isFloorQuestion(q) ? `The whole floor, sheet ${q.sheet}. Every counted ${q.tag} has a green box.` : `The drawing at the mark ${q.tag}. The yellow box is the place asked about.`;
  const bigName = isFloorQuestion(q) ? 'Make the floor bigger and look around' : 'Make the picture bigger';
  const yesNo = !deck;                  // a wall, tag or whole-floor question: Yes / No / Not sure. A deck question picks a height.

  // The picture's height on a phone: what is left of the middle part under the question's words, never less than 28% of the
  // screen (20% while a refusal is said over the answers: the whole picture stays in sight). A deck question has its choices
  // under the picture, so it takes a third of the screen and the page scrolls.
  const avail = vp > 0 ? vp - askH - 2 * 8 - 6 : win.height * 0.4;
  const slabQ = deck && (q.one_figure || q.slab_ask);
  const extraLines = !deck ? 0 : (q.changed ? 0.09 : 0) + (q.one_figure ? 0.14 : 0.07);   // one figure: Yes, No and Not sure all show
  const phoneH = deck ? Math.round(win.height * Math.max(0.24, (q.one_figure || q.slab_ask ? 0.43 : 0.36) - extraLines - (q.slab_ask && q.options.length > 1 ? 0.08 : 0))) : Math.round(Math.max(win.height * (myNote ? 0.2 : 0.28), avail));
  const fitW = low ? (picW || Math.round(win.width / 2)) - PAD : win.width - 2 * PAD;
  const picHeight = low ? Math.max(120, (vp || win.height - 70) - PAD) : phone ? phoneH : !wall ? undefined : Math.round(win.height * (side ? 0.66 : 0.5));
  const answeredNote = q.answer && yesNo ? (wall ? `${WALL_ANSWER_NOTES[q.answer]}${q.provenance ? ` (${q.provenance})` : ''}` : `You answered: ${WORD[q.answer] || q.answer}.`) : '';
  const prevThere = index > 0;
  const hold = saving || checking;      // nothing on a slab question can be pressed while it is being saved, or checked
  const savingWords = saySaving ? 'Saving your answer...' : '';

  const picture = (
    <ZoomPicture ref={zoomRef} maxHeight={picHeight} fitWidth={phone ? fitW : undefined} title={q.question}
      uri={here ? image.uri : ''}
      state={here ? image.state : 'loading'}
      width={image.width} height={image.height}
      failWords={image.state === 'none' ? NO_PICTURE : pictureFailedWords(deck)}
      onRetry={image.state === 'none' ? undefined : () => showPicture(q)}
      onBroken={() => { crops.current.delete(pictureKey(q)); setImage({ key: pictureKey(q), uri: '', state: 'failed', width: 0, height: 0 }); }}
      startZoom={isFloorQuestion(q) ? 2 : 1}
      bigName={bigName}
      label={picAlt}
    />);
  const pictureCard = phone ? picture : (
    <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>{picture}</GlassCard>);

  const answerRow = (
    <View style={styles.answers}>
      <View style={styles.pairRow}>
        <AnswerButton text={q.buttons.yes} minHeight={low ? 60 : phone ? 84 : 76} selected={q.answer === 'yes'} busy={saving && savingKey === 'yes'}
                      disabled={saving || blind} onPress={() => answer('yes')} />
        <AnswerButton text={q.buttons.no} minHeight={low ? 60 : phone ? 84 : 76} selected={q.answer === 'no'} busy={saving && savingKey === 'no'}
                      disabled={saving || blind} onPress={() => answer('no')} />
      </View>
      <View style={styles.pairRow}>
        {phone ? (
          <AnswerButton small tight text="Go back one question" disabled={saving || !prevThere} onPress={goBack} grow={1.3} />
        ) : null}
        <AnswerButton small tight={phone} text={SKIP} onPress={skip} />
        <AnswerButton small tight={phone} text={q.buttons.not_sure} selected={q.answer === 'not_sure'} busy={saving && savingKey === 'not_sure'}
                      disabled={hold || !settled} onPress={() => answer('not_sure')} grow={phone ? 0.9 : 1} />
      </View>
    </View>);

  // one slab note's picture
  const fetchNote = (nt) => {
    const k = `${q.id}:${q.evidence}:${nt.n}`;
    setNoteImgs((m) => ({ ...m, [k]: { uri: '', state: 'loading' } }));
    return planToolsAPI.deckCrop(projectId, q.id, 'note', nt.n, 0)
      .then((r) => setNoteImgs((m) => ({ ...m, [k]: { uri: r.image, state: 'ok', width: r.width, height: r.height } })))
      .catch(() => setNoteImgs((m) => ({ ...m, [k]: { uri: '', state: 'failed' } })));
  };
  // one tap: the other slab notes and their pictures
  const openNotes = () => {
    if (notesFor === q.id) { notesOpen.current = ''; setNotesFor(''); setAlsoFor(''); return; }
    setNotesFor(q.id);
    const pictured = [...(q.notes || []), ...(q.general_notes || [])];
    // one picture at a time: a sheet set can list dozens of notes, and each picture is drawn by the server
    const fetchOne = (i) => {
      const nt = pictured[i];
      if (!nt) return;
      fetchNote(nt)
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
          <ZoomPicture uri={noteImgs[`${q.id}:${q.evidence}:${nt.n}`].uri} state={noteImgs[`${q.id}:${q.evidence}:${nt.n}`].state} onRetry={() => fetchNote(nt)}
                       width={noteImgs[`${q.id}:${q.evidence}:${nt.n}`].width || 0} height={noteImgs[`${q.id}:${q.evidence}:${nt.n}`].height || 0}
                       startZoom={1} bigName="Make the picture bigger" label={`Sheet ${nt.sheet}. The note: ${nt.quote}`} />
        </GlassCard>) : null}
    </View>);
  // the notes with a thickness in them open with their pictures; the rest are a plain text list at the end
  const opened = !!q && notesFor === q.id;
  const counted = !!q && !!(q.notes_line || q.general_line);
  const alsoBlock = q && q.also_line && (opened || !counted) ? (
    <View>
      <PlanButton variant="plain" title={q.also_line} disabled={hold} onPress={() => setAlsoFor(alsoFor === q.id ? '' : q.id)} />
      {alsoFor === q.id ? (q.also_notes || []).map((nt) => (
        <Text key={`also:${nt.n}`} style={[styles.small, sub]}>{nt.sheet}: {nt.quote}</Text>)) : null}
    </View>) : null;
  const notesBlock = q && (counted || q.also_line) ? (
    <View>
      {opened && q.read_note ? <Text style={[styles.small, sub]}>{q.read_note}</Text> : null}
      {counted ? (
        <PlanButton variant="plain" title={opened ? 'Hide the other slab notes' : (q.notes_line || q.general_line)} disabled={hold}
                    onPress={() => openNotes()} />) : null}
      {opened ? (q.notes || []).map(noteRow) : null}
      {q.general_line && q.notes_line ? (opened ? <Text style={[styles.small, text]}>{q.general_line}</Text> : (
        <PlanButton variant="plain" title={q.general_line} disabled={hold} onPress={() => openNotes()} />)) : null}
      {opened ? (q.general_notes || []).map(noteRow) : null}
      {alsoBlock}
    </View>
  ) : null;
  // the question's words (and what else the page says about it)
  const words = (
    <View onLayout={phone ? (e) => { const h = Math.round(e.nativeEvent.layout.height); if (h && Math.abs(h - askH) > 2) setAskH(h); } : undefined}>
      <Text style={[phone ? styles.questionPhone : styles.question, text]}>{q.question}</Text>
      {phone ? (
        <View style={styles.whereRow}>
          <Text style={[styles.wherePhone, styles.grow, sub]}>{q.where}</Text>
          {here && image.state === 'ok' ? (
            <Pressable onPress={() => zoomRef.current && zoomRef.current.open()} accessibilityRole="button" accessibilityLabel={bigName}
                       style={({ pressed }) => [styles.zoomBtn, { backgroundColor: colors.glass.backgroundHover, borderColor: colors.glass.border }, pressed && { opacity: 0.8 }]}>
              <Search size={22} color={colors.text.primary} strokeWidth={2.4} />
              <Text style={[styles.zoomText, text]} numberOfLines={1}>Bigger</Text>
            </Pressable>) : null}
        </View>
      ) : <Text style={[styles.where, sub]}>{q.where}</Text>}
      {q.changed ? <Text style={[phone ? styles.wherePhone : styles.where, text]}>{q.changed}</Text> : null}
      {phone && deck ? null : notesBlock}
      {q.callout ? <Text style={[styles.body2, text, styles.callout]}>{q.callout}</Text> : null}
      {phone && answeredNote ? <Text style={[styles.small, sub]}>{answeredNote}</Text> : null}
    </View>);

  const extras = (
    <View style={styles.extras}>
      {q.stale ? <Text style={[styles.small, sub]}>The drawings were read again and these walls changed since the last answer, so you are asked again.</Text> : null}
      {q.finishes ? <Text style={[styles.small, sub]}>{q.finishes} {SAVE_NOTE}</Text> : <Text style={[styles.small, sub]}>{SAVE_NOTE}</Text>}
      {unsure ? <Text style={[styles.small, sub]}>"Not sure" leaves that count unconfirmed. It is asked again later.</Text> : null}
    </View>);

  // ── the deck-height choices (a height is picked, not yes or no) ───────────
  // A SLAB QUESTION (one figure to confirm, or an ask for the thickness): the answers come first, right under the picture, the
  // sheets it was read from after them (structural first), and the long reasons behind "Why is the app asking?".
  const whyText = q.slab_ask ? q.why : q.read_note && !counted ? q.read_note : '';
  const pics = (slabQ && q.pictures) || [];
  // the last choice on every slab question: any thickness
  const anotherButton = deck && q.other ? (
    <View><PlanButton big variant="tonal" title={q.other.label} disabled={saving || blind} onPress={() => setPicking(q.id)} />{said('other')}</View>) : null;
  // one question that stands for several floors can always be taken apart
  const splitButton = deck && q.split ? (
    <View><PlanButton big variant="plain" title={q.split.label} busy={saving && savingKey === 'split'} disabled={hold || !settled} onPress={() => answer('split')} />{said('split')}</View>) : null;
  const picker = deck && q.other ? (
    <ThicknessPicker visible={picking === q.id} floor={q.floor ? `${q.floor[0].toUpperCase()}${q.floor.slice(1)}` : ''}
                     floorToFloorIn={q.other.floor_to_floor_in} floorToFloor={feetInches(q.other.floor_to_floor_in)}
                     prefill={q.other.prefill} note={q.other.note} saving={saving} onClose={() => setPicking('')}
                     onUse={(choice) => { setPicking(''); answer(choice); }} />) : null;

  // a laptop: "Skip this one" beside "Not sure" (a phone has it in the bar at the bottom)
  const withSkip = (notSure, ...at) => (phone ? notSure : (
    <View>
      <View style={styles.pairRow}>
        <View style={styles.grow}>{notSure}</View>
        <View style={styles.grow}><PlanButton big variant="tonal" title={SKIP} onPress={skip} /></View>
      </View>
      {said(...at)}
    </View>));

  const proposalBlock = slabQ ? (
    <View style={styles.buttons}>
      {q.one_figure ? (
        <View style={styles.buttons}>
          {q.options.filter((o) => o.proposed).map((o) => (
            <View key={o.id} style={styles.optionBox}>
              {q.earlier_option === o.id ? <Text style={[styles.small, styles.earlier, sub]}>Your earlier answer.</Text> : null}
              <PlanButton big variant="primary" title={o.label} busy={saving && savingKey === o.id} disabled={saving || blind} onPress={() => answer(o.id)} />
              {said(o.id)}
            </View>))}
          {q.options.filter((o) => o.keep).map((o) => (
            <View key={o.id}>
              <PlanButton big variant="tonal" title={o.label} busy={saving && savingKey === o.id} disabled={saving || blind} onPress={() => answer(o.id)} />
              {said(o.id)}
            </View>))}
          {q.buttons.no ? <PlanButton big variant="tonal" title={q.buttons.no} busy={saving && savingKey === 'not_sure'} disabled={saving || blind} onPress={() => answer('not_sure')} /> : null}
          {q.buttons.no ? said('not_sure') : null}
          {withSkip(<PlanButton big variant={phone ? 'plain' : 'tonal'} title={q.buttons.not_sure} busy={saving && savingKey === 'unsure'} disabled={hold || !settled} onPress={() => answer('unsure')} />, 'unsure')}
          {q.options.filter((o) => !o.proposed && !o.keep).map((o) => (
            <View key={o.id} style={styles.optionBox}>
              <PlanButton big variant="tonal" title={`It is ${o.label}`} busy={saving && savingKey === o.id} disabled={saving || blind} onPress={() => answer(o.id)} />
              {said(o.id)}
              {o.detail ? <Text style={[styles.small, sub]}>{o.detail}</Text> : null}
            </View>))}
          {anotherButton}
          {splitButton}
        </View>) : (
        <View style={styles.buttons}>
          {q.options.map((o) => (
            <View key={o.id} style={styles.optionBox}>
              {q.earlier_option === o.id ? <Text style={[styles.small, styles.earlier, sub]}>Your earlier answer.</Text> : null}
              <PlanButton big variant="primary" title={o.label} busy={saving && savingKey === o.id} disabled={saving || blind} onPress={() => answer(o.id)} />
              {said(o.id)}
              {o.detail ? <Text style={[styles.small, sub]}>{o.detail}</Text> : null}
            </View>))}
          {anotherButton}
          {splitButton}
          {withSkip(<PlanButton big variant="tonal" title={q.buttons.not_sure} busy={saving && savingKey === 'not_sure'} disabled={hold || !settled} onPress={() => answer(q.answer === 'yes' ? 'unsure' : 'not_sure')} />, 'unsure', 'not_sure')}
        </View>)}
      {phone ? notesBlock : null}
      {q.unread_note ? <Text style={[styles.small, sub]}>{q.unread_note}</Text> : null}
      {q.one_figure || !pics.length || !q.options.length ? (q.unread || []).map((u, ui) => (
        <View key={`unread:${ui}`}>
          <PlanButton variant="plain" title={u.label} disabled={hold} onPress={() => showUnread(ui)} />
          {slab.option === `unread:${ui}` ? (
            <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>
              <ZoomPicture uri={slab.uri} state={slab.state} onRetry={() => showUnread(ui)} width={slab.width || 0} height={slab.height || 0}
                           startZoom={1} bigName="Make the picture bigger"
                           label={`The plan ${u.sheet}. Its slab note could not be read by the app: look for the slab thickness note in the box on the right.`} />
            </GlassCard>) : null}
        </View>
      )) : null}
      {pics.slice(1).map((p, i) => {
        const key = `pic:${i + 1}`;
        return (
          <View key={key}>
            <PlanButton variant="plain" title={`See it on sheet ${p.sheet}`} disabled={hold} onPress={() => showPic(p, key)} />
            {slab.option === key ? (
              <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>
                <ZoomPicture uri={slab.uri} state={slab.state} onRetry={() => showPic(p, key)} width={slab.width || 0} height={slab.height || 0}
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
        <PlanButton big variant="primary" title={sameAs.label} busy={saving} disabled={blind}
                    onPress={() => answer(sameAs.option_id, sameAs.floor)} />) : null}
      {q.options.map((o, oi) => (
        <View key={o.id} style={styles.optionBox}>
          <PlanButton big variant={q.picked_option === o.id ? 'primary' : 'primary'} title={o.label} busy={saving} disabled={blind}
                      onPress={() => answer(o.id)} />
          {said(o.id)}
          <Text style={[styles.small, sub]}>{o.detail}</Text>
          {(o.sheets && o.sheets.length ? o.sheets : ['']).map((sh, k) => (
            <View key={`${o.id}:${k}`}>
              <PlanButton variant="plain" title={sh ? `See it on sheet ${sh}` : 'See this on the drawing'} disabled={hold}
                          onPress={() => showSlab(oi, o.id, k)} />
              {slab.option === `${o.id}:${k}` ? (
                <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>
                  <ZoomPicture uri={slab.uri} state={slab.state} onRetry={() => showSlab(oi, o.id, k)} width={slab.width || 0} height={slab.height || 0}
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
          <PlanButton variant="plain" title={u.label} disabled={hold} onPress={() => showUnread(ui)} />
          {slab.option === `unread:${ui}` ? (
            <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>
              <ZoomPicture uri={slab.uri} state={slab.state} onRetry={() => showUnread(ui)} width={slab.width || 0} height={slab.height || 0}
                           startZoom={1} bigName="Make the picture bigger"
                           label={`The structural plan ${u.sheet}. Its slab note could not be read by the app: look for the slab thickness note in the box on the right.`} />
            </GlassCard>) : null}
        </View>
      ))}
      {phone ? null : withSkip(<PlanButton big variant="tonal" title={q.buttons.not_sure} disabled={hold || !settled} onPress={() => answer('not_sure')} />, 'unsure', 'not_sure')}
      {phone ? notesBlock : null}
      {q.types ? <Text style={[styles.small, sub]}>Walls this is about: {q.types}.{q.layers ? ` Board: ${q.layers}.` : ''}</Text> : null}
      {q.provenance ? <Text style={[styles.small, sub]}>Answered: {q.provenance}.</Text> : null}
    </View>) : null;


  // ── after a No: tap where a wall is missing ───────────────────────────────
  const tapWordsBlock = following ? (
    <View>
      <Text style={[phone ? styles.questionPhone : styles.question, text]}>{TAP_TITLE}</Text>
      <Text style={[phone ? styles.helpPhone : styles.body2, sub]}>{TAP_HELP}</Text>
      <Text style={[styles.where, phone && styles.wherePhone, text]}>{tapWords(follow.taps.length)}</Text>
    </View>) : null;
  const tapButtons = following ? (
    <View style={phone ? styles.pairRow : styles.buttons}>
      {phone ? <AnswerButton small text="Skip" onPress={() => finishFollow(false)} /> : null}
      <PlanButton big variant="primary" title={follow.taps.length ? 'Send these places and go on' : 'Go on'} busy={saving}
                  onPress={() => finishFollow(true)} style={phone ? styles.sendBtn : null} />
      {phone ? null : <PlanButton big variant="plain" title="Skip" onPress={() => finishFollow(false)} />}
    </View>) : null;

  // ── a PHONE: top, the question and its picture, and the answers pinned at the bottom ───────────────────
  if (phone) {
    const soFar = saved ? (
      <View style={styles.savedRow} accessibilityLiveRegion="polite">
        {saved.skipped ? null : <Check size={20} color={colors.status.success} strokeWidth={3} />}
        <Text style={[styles.small, styles.savedText, text]}>{saved.text}</Text>
      </View>
    ) : savingWords || answeredWords ? <Text style={[styles.small, sub]} accessibilityLiveRegion="polite">{savingWords || answeredWords}</Text> : null;
    const topBar = (
      <View style={[styles.topBar, low && styles.lowTop]}>
        <View style={styles.topRow}>
          <Pressable onPress={() => backOr(router, `/projects/${projectId}/plan-tools`)} accessibilityRole="button" accessibilityLabel="Back to Takeoff & Model" style={styles.topBack}>
            <ArrowLeft size={24} color={text.color} strokeWidth={2.2} />
            <Text style={[styles.label, text]}>Back</Text>
          </Pressable>
          <Text style={[styles.topStep, text]} accessibilityRole="header">{heading}</Text>
          {low ? <View style={[styles.grow, styles.lowBar]}><Bar share={share} colors={colors} thin /></View> : null}
          {low ? soFar : null}
          {following ? <View style={styles.topBack} /> : (
            <Pressable onPress={() => { const o = !helpOpen; setHelpOpen(o); if (o) setTimeout(() => scrollRef.current && scrollRef.current.scrollToEnd && scrollRef.current.scrollToEnd({ animated: true }), 60); }}
                       accessibilityRole="button" accessibilityLabel="How do I decide? Show or hide the help" accessibilityState={{ expanded: helpOpen }}
                       style={[styles.topBack, styles.topHelp, helpOpen && { backgroundColor: withAlpha(colors.primary, 0.22) }]}>
              <CircleHelp size={24} color={text.color} strokeWidth={2.2} />
              <Text style={[styles.label, text]}>Help</Text>
            </Pressable>)}
        </View>
        {low ? null : (
          <View style={styles.topRow2}>
            <View style={styles.grow}><Bar share={share} colors={colors} thin /></View>
            {soFar}
          </View>)}
      </View>);
    const pic = following ? (
      <TapPicture uri={image.uri} width={image.width} height={image.height} taps={follow.taps}
        maxHeight={low ? picHeight : Math.round(Math.max(win.height * 0.28, vp - 190 - 2 * PAD))} fitWidth={fitW}
        label="The drawing. Tap on a wall the blue lines miss."
        onTap={(t) => setFollow((f) => (f ? { ...f, taps: toggleTap(f.taps, t) } : f))} />) : picture;
    const under = following ? null : (
      <View>
        {deckBlock}{proposalBlock}
        {helpOpen || (deck && !noPic) ? <Text style={[styles.helpPhone, sub]}>{noPic ? NO_PICTURE_HELP : q.help}</Text> : null}
        {extras}
      </View>);
    const answerBar = (
      <View onLayout={(e) => setDockH(Math.round(e.nativeEvent.layout.height))} style={[styles.dock, low && styles.lowDock, { backgroundColor: colors.glass.background, borderTopColor: colors.glass.border }]}>
        {myNote ? <Notice tone="error" style={styles.noticeDock}>{myNote}</Notice> : null}
        {following ? tapButtons : yesNo ? answerRow : (
          <View style={styles.pairRow}>
            <AnswerButton small tight text="Go back one question" disabled={saving || !prevThere} onPress={goBack} grow={1.3} />
            <AnswerButton small tight text={SKIP} onPress={skip} />
            {q.one_figure || q.slab_ask ? null : <AnswerButton small tight text={q.buttons.not_sure} disabled={hold || !settled} onPress={() => answer('not_sure')} grow={0.9} busy={saving && savingKey === 'not_sure'} />}
          </View>)}
      </View>);
    const middle = (e) => { const h = Math.round(e.nativeEvent.layout.height); if (h && Math.abs(h - vp) > 2) setVp(h); };
    if (low) return (
      <AnimatedBackground>
        <SafeAreaView style={styles.flex} edges={['top', 'bottom', 'left', 'right']}>
          {topBar}
          <View style={[styles.flex, styles.lowRow]} onLayout={middle}>
            <View style={styles.lowPic} onLayout={(e) => { const w = Math.round(e.nativeEvent.layout.width); if (w && Math.abs(w - picW) > 2) setPicW(w); }}>{pic}</View>
            <View style={styles.lowAsk}>
              <ScrollView ref={scrollRef} onScroll={onScroll} scrollEventThrottle={100} style={styles.flex} contentContainerStyle={styles.lowBody}>
                {stale}
                {following ? tapWordsBlock : words}
                {under}
              </ScrollView>
              {answerBar}
            </View>
          </View>
          {picker}
        </SafeAreaView>
      </AnimatedBackground>);
    return (
      <AnimatedBackground>
        <SafeAreaView style={styles.flex} edges={['top', 'bottom']}>
          {topBar}
          <View style={styles.flex} onLayout={middle}>
            <ScrollView ref={scrollRef} onScroll={onScroll} scrollEventThrottle={100} style={styles.flex} contentContainerStyle={[styles.phoneBody, { paddingBottom: dockH + 24 }]} showsVerticalScrollIndicator={false}>
              {stale}
              {following ? (
                <View>
                  {pic}
                  <View style={styles.afterPic}>{tapWordsBlock}</View>
                </View>
              ) : (
                <View>
                  {words}
                  <View style={styles.picGap} onLayout={(e) => { const l = e.nativeEvent.layout; picFoot.current = Math.round(l.y + l.height) + 12; }}>{pic}</View>
                  {under}
                </View>
              )}
            </ScrollView>
          </View>
          {answerBar}
          {picker}
        </SafeAreaView>
      </AnimatedBackground>);
  }

  // ── a laptop or a tablet ───────────────────────────────────────────────────
  if (following) {
    const tapPic = (
      <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>
        <TapPicture uri={image.uri} width={image.width} height={image.height} taps={follow.taps} maxHeight={picHeight}
          label="The drawing. Tap on a wall the blue lines miss."
          onTap={(t) => setFollow((f) => (f ? { ...f, taps: toggleTap(f.taps, t) } : f))} />
      </GlassCard>);
    const tapping = (<View>{tapWordsBlock}{tapButtons}{myNote ? <Notice tone="error" style={styles.noticeFlow}>{myNote}</Notice> : null}</View>);
    return wrap(
      <View>
        <Text style={[styles.step, text]}>{heading}  ·  No. Thank you. Your No is saved.</Text>
        {side ? (
          <View style={styles.sideBySide}><View style={styles.sidePic}>{tapPic}</View><View style={styles.sideAsk}>{tapping}</View></View>
        ) : (<View>{tapPic}{tapping}</View>)}
      </View>);
  }
  const asking = (
    <View>
      {words}
      <Text style={[styles.body2, sub]}>{noPic ? NO_PICTURE_HELP : q.help}</Text>
      {myNote && !onTop && !pressed ? <Notice tone="error" style={styles.noticeFlow}>{myNote}</Notice> : null}
      {yesNo ? <View style={styles.buttons}>{answerRow}</View> : <View>{deckBlock}{proposalBlock}</View>}
      {picker}
      {answeredNote && !wall ? <Text style={[styles.small, sub]}>{answeredNote}</Text> : null}
      {wall && answeredNote ? <Text style={[styles.small, sub]}>{answeredNote}</Text> : null}
      {extras}
      {index > 0 ? (
        <PlanButton variant="plain" title="Go back one question" disabled={saving} onPress={goBack} />
      ) : null}
    </View>);
  return wrap(
    <View>
      {onTop ? <Notice tone="error" style={styles.noticeTop}>{myNote}</Notice> : null}
      <Text style={[styles.step, text]}>{heading}{answeredWords ? `  ·  ${answeredWords}` : ''}
        {saved ? <Text accessibilityLiveRegion="polite" style={saved.skipped ? sub : { color: colors.status.success }}>{`  ·  ${saved.text}`}</Text>
          : savingWords ? <Text accessibilityLiveRegion="polite" style={sub}>{`  ·  ${savingWords}`}</Text> : null}
      </Text>
      <Bar share={share} colors={colors} />
      {side ? (
        <View style={styles.sideBySide}>
          <View style={styles.sidePic}>{pictureCard}</View>
          <View style={styles.sideAsk}>{asking}</View>
        </View>
      ) : (<View>{pictureCard}{asking}</View>)}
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
                <ZoomPicture uri={pic.uri} state={pic.state} onRetry={() => show(r, p)} width={pic.width || 0} height={pic.height || 0}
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
  flex: { flex: 1 },
  grow: { flex: 1 },
  waitBlock: { borderRadius: 14, marginTop: spacing.md },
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
  // answers
  answers: { gap: spacing.sm },
  pairRow: { flexDirection: 'row', gap: spacing.sm },
  ans: { flexBasis: 0, borderRadius: 16, paddingHorizontal: 10, paddingVertical: 8, alignItems: 'center', justifyContent: 'center' },
  ansTight: { paddingHorizontal: 5, paddingVertical: 4 },      // three small buttons in one row of a narrow phone
  ansRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6 },
  btnWord: { fontWeight: '800', textAlign: 'center' },
  btnRest: { fontSize: 17, lineHeight: 22, fontWeight: '600', textAlign: 'center', flexShrink: 1 },
  btnHead: { fontSize: 26, lineHeight: 30, fontWeight: '800' },
  sendBtn: { flexGrow: 2, flexBasis: 0, minHeight: 56 },
  // the phone's frame
  topBar: { paddingHorizontal: PAD, paddingTop: 4, paddingBottom: spacing.sm, gap: 6 },
  topRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  topBack: { minHeight: 48, minWidth: 48, flexDirection: 'row', alignItems: 'center', gap: 4, paddingRight: 8 },
  topHelp: { paddingHorizontal: 10, borderRadius: 14 },
  topStep: { fontSize: 20, lineHeight: 26, fontWeight: '800', textAlign: 'center', flexShrink: 1 },
  topRow2: { minHeight: 28, flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  phoneBody: { paddingHorizontal: PAD, paddingTop: 8, paddingBottom: 8 },
  // low: the picture beside the question
  lowTop: { paddingBottom: 4 },
  lowBar: { marginHorizontal: spacing.md },
  lowRow: { flexDirection: 'row' },
  lowPic: { flex: 1.1, paddingLeft: PAD, paddingBottom: PAD },
  lowAsk: { flex: 1 },
  lowBody: { paddingHorizontal: PAD, paddingBottom: PAD },
  lowDock: { paddingTop: 8, paddingBottom: 8 },
  picGap: { marginTop: 6 },
  afterPic: { marginTop: 8 },
  dock: { paddingHorizontal: PAD, paddingTop: PAD, paddingBottom: PAD, borderTopWidth: 1 },
  notice: { flexDirection: 'row', alignItems: 'center', gap: 10, borderWidth: 2, borderRadius: 14, paddingVertical: 10, paddingHorizontal: 14 },
  noticeFlow: { marginTop: spacing.sm },
  noticeTop: { marginBottom: spacing.md },
  noticeDock: { marginBottom: spacing.sm, paddingVertical: 8, paddingHorizontal: 12 },   // right over the answers
  savedRow: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  savedText: { fontWeight: '700' },
  noticeText: { flex: 1, fontSize: 17, lineHeight: 24, fontWeight: '700' },
});
