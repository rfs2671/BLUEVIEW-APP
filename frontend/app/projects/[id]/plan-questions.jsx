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
import TapPicture from '../../../src/components/TapPicture';
import ZoomPicture from '../../../src/components/ZoomPicture';
import HeaderBrand from '../../../src/components/HeaderBrand';
import { planToolsAPI, isRefusal } from '../../../src/utils/api';
import { useAuth } from '../../../src/context/AuthContext';
import { useTheme } from '../../../src/context/ThemeContext';
import { useIsDesktop } from '../../../src/hooks/useIsDesktop';
import { spacing } from '../../../src/styles/theme';
import { withAlpha } from '../../../src/styles/semanticColors';
import { canUsePlanTools } from '../../../src/utils/planTools';
import {
  progressWords, progressShare, nextToAnswer, unsureCount, preparingWords, preparingShare, doneWords, withAnswer, isFloorQuestion,
  NOTHING_TO_ASK, SAVE_NOTE, failWords, isDeckQuestion, mergeDeck, sameAsFor, newQuestionWords, noSlabRows, NO_SLAB_TITLE, allAnswered,
  isWallQuestion, mergeWalls, wallProgressWords, wallProgressShare, WALL_ANSWER_NOTES,
  TAP_TITLE, TAP_HELP, toggleTap, tapWords,
} from '../../../src/utils/planQuestions';
import { feetInches } from '../../../src/utils/slabPicker';
import { listsAhead, pictureAhead, pictureKey, askPicture, forgetAhead, sendAnswer } from '../../../src/utils/questionsAhead';
import { lastKey, readLast, keepLast, dropLast } from '../../../src/utils/lastKnown';
import { readingSeen } from '../../../src/utils/readingWatch';
import { useReadingWatch } from '../../../src/hooks/useReadingWatch';

// Project -> Takeoff & Model -> "quick questions". For somebody who has never used an app:
// ONE picture, ONE question, big buttons. The picture is the exact spot on the drawing with
// the printed tag in a yellow box. "Not sure" is always allowed and leaves that count unconfirmed.
// The server (lib/plan_spot_questions.py) chooses the few questions and keeps each answer with who
// gave it, their role and the date. Words 16 points or more; every tap 48 or taller.
//
// ON A PHONE (under 768 wide) a person may answer dozens in one sitting, so the screen never scrolls to reach an answer:
//   top    Back, "Question 5 of 72", Help, the bar
//   middle the question and the picture, made as big as the screen allows (the page scrolls only for the extras)
//   bottom the answers, pinned: Yes and No side by side and the same in every way, then "Go back one question" and "Not sure"
// An answer moves on by itself to the next question (its picture is already fetched), a line says it was saved, and
// "Go back one question" opens the one before so it can be changed (the server keeps the latest answer).

const POLL_MS = 5000;
const PAD = 12;                      // the page's side padding on a phone: the picture gets everything else
const PHONE_MAX = 768;
// The next question is on the glass before the answer is sent: making the request took part of the time a tap has. A page
// that is not being looked at draws nothing, so there it is only a short wait.
const afterPaint = () => new Promise((done) => {
  setTimeout(done, 120);
  if (typeof requestAnimationFrame === 'function') requestAnimationFrame(() => setTimeout(done, 0));
});
const DOUBLE_TAP_MS = 350;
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
function AnswerButton({ text, onPress, busy, disabled, selected, minHeight = 56, grow = 1, icon, small }) {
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
      style={({ pressed }) => [styles.ans, { minHeight, flexGrow: grow, backgroundColor: bg,
        borderColor: selected ? colors.primary : colors.glass.border, borderWidth: selected ? 3 : 1.5 },
      pressed && !off ? { opacity: 0.8, transform: [{ scale: 0.98 }] } : null, off ? { opacity: 0.5 } : null]}
    >
      {busy ? <ActivityIndicator color={fg} />
        : (
          <View style={styles.ansRow}>
            {icon ? icon(fg) : null}
            {selected ? <Check size={22} color={colors.primary} strokeWidth={3} /> : null}
            {small ? <Text style={[styles.btnWord, { color: fg, fontSize: 17 }]}>{text}</Text> : <AnswerWords text={text} color={fg} />}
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

const sameQuestion = (a, b) => a.group_id === b.group_id && a.spot_id === b.spot_id;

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
  const seq = useRef(0);
  const sideSeq = useRef(0);   // the pictures a button opens: their own count, so opening one never drops the question's picture
  const keepId = useRef('');                        // after a refresh stay on this question (its drawing was read again)
  const zoomRef = useRef(null);                     // the big view of the picture on screen (a phone opens it from beside the question)
  const crops = useRef(new Map());                  // pictures already fetched (the next question's is fetched ahead)

  const setNoteFor = (t, forId = '*') => setNote({ text: t, id: forId });
  const who = allowed ? String((user && (user.id || user._id)) || '') : '';
  const lastAt = lastKey(who, projectId, 'questions');
  const shownQ = useRef(null);                      // the question on screen: a list that arrives keeps it there
  const fromLast = useRef(false);                   // the question on screen is from the last visit
  const loads = useRef(0);
  // Answers tapped since the lists were last asked for: a list that was already on its way does not know them.
  const since = useRef([]);
  const onItsWay = useRef(null);                    // the answer that is not saved yet: a promise of whether it was, or null
  const [sendingNow, setSendingNow] = useState(false);
  const [saySaving, setSaySaving] = useState(false);
  const live = useRef({ questions: [], index: 0 }); // the list as it is on screen now, for what comes back later
  const asked = useRef({ key: '', at: 0 });         // which question is up, and since when

  const show = useCallback((d) => {
    const qs = since.current.reduce((l, change) => change(l), d.questions || []);
    // Stay on the question somebody is looking at, unless it turns out to be answered already.
    const at = shownQ.current ? qs.findIndex((x) => sameQuestion(x, shownQ.current)) : -1;
    const stay = at >= 0 && (qs[at].answer == null || !fromLast.current);
    const open = nextToAnswer(qs, 0);
    fromLast.current = false;
    startedFor.current = qs.map((x) => x.spot_id).join(',');
    setData({ ...d, questions: qs });
    setIndex(stay ? at : Math.max(0, open));
    // everything has an answer and some floors have no slab question: the finished screen, where they are listed
    if (qs.length && allAnswered(qs) && noSlabRows(d).length) setFinished(true);
    setLoadState('ok');
  }, []);

  // The three lists are asked for at the same time. The first question is on screen as soon as the tag questions are
  // here; `more` = the other lists are still coming, so no total is said yet ("Question 1", not "Question 1 of 8").
  const load = useCallback(async ({ again = true } = {}) => {
    if (again) { forgetAhead(); if (!onItsWay.current) since.current = []; }
    const first = !again;
    const n = (loads.current += 1);
    try {
      const { spot, all } = listsAhead(who, projectId);
      if (first) {
        let whole = false;
        all.then(() => { whole = true; }).catch(() => null);
        const early = await spot;
        await Promise.resolve();                    // everything already here: go straight to the whole list
        if (!whole && n === loads.current && see !== 'floors' && early && early.state === 'ready' && (early.questions || []).some((x) => !x.answer)) show({ ...early, more: true });
      }
      const d = await all;
      if (n !== loads.current) return d;             // asked again since: that answer is the one to show
      if (first) show(d);
      else { setData({ ...d, questions: since.current.reduce((l, change) => change(l), d.questions || []) }); setLoadState('ok'); }
      return d;
    } catch (e) {
      if (n !== loads.current) return null;
      const r = e && e.response;
      if (isRefusal(e)) dropLast(lastAt);            // not this person's to see any more: not on the next visit either
      setFailSaid(r && r.status === 503 && r.data && typeof r.data.detail === 'string' ? r.data.detail : '');
      fromLast.current = false;
      setData(null);
      // nothing stays finished over a list that was not read: the next good one decides again
      setFinished(false);
      startedFor.current = '';
      setLoadState('failed');
      return null;
    }
  }, [projectId, who, show, see, lastAt]);

  // The question that was on screen last time, with its picture, so there is something to look at right away. It cannot
  // be answered until the server has said that it is still open (`checking`).
  useEffect(() => {
    if (!lastAt) return undefined;
    let live = true;
    readLast(lastAt).then((l) => {
      if (!live || !l || !l.data.q || !l.data.picture) return;
      setLoadState((x) => {
        if (x !== 'loading') return x;
        fromLast.current = true;
        setData({ state: 'ready', questions: [l.data.q], more: true, checking: true });
        setImage({ key: pictureKey(l.data.q), uri: l.data.picture.image, state: 'ok', old: true, width: l.data.picture.width, height: l.data.picture.height });
        return 'ok';
      });
    });
    return () => { live = false; };
  }, [lastAt]);

  useEffect(() => { if (allowed) load({ again: false }); }, [allowed, load]);

  // THE DRAWINGS WERE READ AGAIN while this screen is open: its questions and pictures are about the old ones. The
  // question stays to look at, cannot be answered, and everything is asked for again.
  const ends = useReadingWatch(projectId, allowed, async () => readingSeen(projectId, await planToolsAPI.planReadingStatus(projectId)));
  useEffect(() => {
    if (!ends) return;
    crops.current.clear();
    setFollow(null);
    setData((d) => (d ? { ...d, checking: true } : d));
    load();
  }, [ends, load]);

  // The app is finding the places on the drawings: ask again every few seconds, say what is happening.
  useEffect(() => {
    if (!data || data.state !== 'preparing') return undefined;
    const t = setInterval(() => load(), POLL_MS);
    return () => clearInterval(t);
  }, [data, load]);

  const prepare = useCallback(async () => {
    setNoteFor('');
    try { await planToolsAPI.spotPrepare(projectId); } catch (e) { setNoteFor(failWords(e)); return; }
    await load();
  }, [projectId, load]);

  const questions = (data && data.questions) || [];
  const q = questions[index] || null;
  shownQ.current = q;
  live.current = { questions, index };
  if (q && asked.current.key !== pictureKey(q)) asked.current = { key: pictureKey(q), at: Date.now() };
  // From the last visit: look, do not answer yet. The picture is asked for again too, the drawing may have changed.
  const checking = !!(data && (data.checking || image.old));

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
  const win = useWindowDimensions();
  const phone = win.width < PHONE_MAX;
  // a new question starts at the top: the picture first (the buttons are far below it, so the page was left scrolled down)
  useEffect(() => { if (scrollRef.current && scrollRef.current.scrollTo) scrollRef.current.scrollTo({ y: 0, animated: false }); }, [q && q.id]);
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
    const k = pictureKey(q);
    let p = crops.current.get(k) || pictureAhead(who, projectId, k);
    if (p && !crops.current.has(k)) { crops.current.set(k, p); p.catch(() => crops.current.delete(k)); }
    if (!p) {
      p = askPicture(projectId, q);
      crops.current.set(k, p);
      p.catch(() => crops.current.delete(k));
      while (crops.current.size > 6) crops.current.delete(crops.current.keys().next().value);
    }
    p.then((r) => { p.got = r; }, () => null);
    return p;
  }, [projectId, who]);

  // The picture as it goes on the screen, when it is already here: then it comes up WITH its question, in one drawing.
  // Only from what is kept for this list: after a reading that is empty (see `ends`), so an old picture cannot come back.
  const pictureHere = (x) => {
    const got = x && (crops.current.get(pictureKey(x)) || {}).got;
    return got ? { key: pictureKey(x), uri: got.image, state: 'ok', width: got.width, height: got.height } : null;
  };

  // The picture of the question on screen.
  useEffect(() => {
    if (!q || !allowed) return undefined;
    const key = pictureKey(q);
    const n = (seq.current += 1);
    if (data && data.checking) return undefined;         // last visit's picture stays up until the list has answered
    sideSeq.current += 1;
    setSlab((was) => (was.state === 'idle' ? was : { key: '', uri: '', state: 'idle', option: '' })); setNotesFor(''); notesOpen.current = ''; setAlsoFor('');
    const here = pictureHere(q);
    if (here) { setImage((was) => (was.key === key && was.uri === here.uri && was.state === 'ok' && !was.old ? was : here)); return undefined; }
    setImage((was) => (was.old && was.key === key ? was : { key, uri: '', state: 'loading', width: 0, height: 0 }));
    fetchCrop(q)
      .then((r) => { if (n === seq.current) setImage({ key, uri: r.image, state: 'ok', width: r.width, height: r.height }); })
      .catch(() => { if (n === seq.current) setImage({ key, uri: '', state: 'failed', width: 0, height: 0 }); });
    return undefined;
  }, [q && q.group_id, q && q.spot_id, q && q.geometry_hash, q && q.evidence, !!(data && data.checking), projectId, allowed]); // eslint-disable-line react-hooks/exhaustive-deps

  // Once this picture is up, fetch the next question's, then the one after it: tapping an answer then shows the next
  // picture at once, also for somebody who answers quickly.
  useEffect(() => {
    if (!q || !allowed || image.state !== 'ok' || checking) return;
    const to = nextToAnswer(questions, index + 1);
    if (to < 0 || to === index) return;
    fetchCrop(questions[to]).then(() => {
      const then = nextToAnswer(questions, to + 1);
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

  // A saved answer that failed: its question comes back with what went wrong.
  const failed = useCallback((e, asked, at) => {
    const status = e && e.response && e.response.status;
    setSaved(null);
    if (status === 409) {
      // The drawings were read again: this question's walls changed since its picture. Refresh the list, stay on this
      // question (its new picture is fetched) and say so, in words that tell what to do.
      setNoteFor(isWallQuestion(asked)
        ? `The drawings were read again, so the walls of ${asked.title} changed. Look at the new picture, then answer again.`
        : failWords(e), isDeckQuestion(asked) ? '*' : asked.id);     // a deck answer's note stays even if the question left the list
      keepId.current = asked.id; startedFor.current = ''; load();
    } else {
      const now = live.current.questions.findIndex((x) => sameQuestion(x, asked));
      setIndex(now < 0 ? at : now);
      setNoteFor(failWords(e), asked.id);
    }
  }, [load]);

  // THE TAP DOES NOT WAIT FOR THE SERVER. A yes, no or not sure moves on at once and is sent behind it; "Saved" is said
  // only when the server has it. If it was not saved, its question comes back unanswered and says so. An answer whose
  // reply decides what is shown next (a height, a No about walls, the last question) still waits.
  // ONE AT A TIME. A tap made while the answer before it is still on its way waits for that one: on a slow line a person
  // never gets several answers ahead of what is saved, and a page that is closed can lose one answer at most.
  const answerAndGoOn = useCallback((was, at, value, to) => {
    const before = was.answer;
    const change = (qs) => { const i = qs.findIndex((x) => sameQuestion(x, was)); return i < 0 ? qs : withAnswer(qs, i, value, false); };
    since.current.push(change);
    setNoteFor('');
    setSaved(null);
    setData((d) => ({ ...d, questions: change(d.questions) }));
    setIndex(to);
    const picture = pictureHere(live.current.questions[to]);
    if (picture) setImage(picture);
    setSendingNow(true);
    const send = async () => {
      try {
        const res = await sendAnswer(() => afterPaint().then(() => (isWallQuestion(was) ? planToolsAPI.wallAnswer(projectId, was.id, value, was.geometry_hash)
          : planToolsAPI.spotAnswer(projectId, was.group_id, was.spot_id, value))));
        if (res && res.reset_completeness) {
          setData((d) => (d ? { ...d, questions: withAnswer(d.questions, d.questions.findIndex((x) => sameQuestion(x, was)), value, true) } : d));
        }
        setSaved({ text: `Saved: ${WORD[value] || ''}.`, n: Date.now() });
        return true;
      } catch (e) {
        since.current = since.current.filter((c) => c !== change);
        setData((d) => (d ? { ...d, questions: d.questions.map((x) => (sameQuestion(x, was) ? { ...x, answer: before } : x)) } : d));
        failed(e, was, at);
        return false;
      }
    };
    const mine = send().then((ok) => { onItsWay.current = null; setSendingNow(false); return ok; });
    onItsWay.current = mine;
  }, [projectId, failed]);

  const answer = useCallback(async (value, sameAs) => {
    if (!q || saving || checking) return;
    if (Date.now() - asked.current.at < DOUBLE_TAP_MS) return;      // the second half of a double tap is not an answer to the NEXT question
    const choice = value;
    if (onItsWay.current) {
      setSaving(true);
      setSavingKey(String(value));
      const ok = await onItsWay.current;
      setSaving(false);
      setSavingKey('');
      const now = live.current.questions[live.current.index];
      if (!ok || !now || !sameQuestion(now, q)) return;       // the one before was not saved: its question is back on screen
    }
    const { questions, index } = live.current;                // eslint-disable-line no-shadow
    if (!isDeckQuestion(q) && !(isWallQuestion(q) && value === 'no')) {
      const next = withAnswer(questions, index, value, false);
      const on = nextToAnswer(next, index + 1);
      const last = allAnswered(next) && noSlabRows(data).length;      // on to the finished screen
      if (on >= 0 && on !== index && !last) { answerAndGoOn(q, index, value, on); return; }
    }
    setSaving(true);
    setSavingKey(String(value));
    setNoteFor('');
    try {
      const res = await sendAnswer(() => (isWallQuestion(q) ? planToolsAPI.wallAnswer(projectId, q.id, value, q.geometry_hash)
        : isDeckQuestion(q) ? planToolsAPI.deckAnswer(projectId, q.id, value, sameAs, q.evidence, q.floor_revs)
          : planToolsAPI.spotAnswer(projectId, q.group_id, q.spot_id, value)));
      if (isDeckQuestion(q)) value = res && res.answer === 'yes' ? 'yes' : 'not_sure';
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
      let next = withAnswer(questions, index, value, !!(res && res.reset_completeness));
      if (isDeckQuestion(q)) next = next.map((x, i) => (i === index ? { ...x, floor_revs: (res && res.floor_revs) || x.floor_revs, picked_option: x.options.some((o) => o.id === picked) ? picked : null } : x));
      const to = nextToAnswer(next, index + 1);
      setSaved({ text: isDeckQuestion(q) ? 'Saved.' : `Saved: ${WORD[value] || ''}.`, n: Date.now() });
      if (isWallQuestion(q) && value === 'no') {
        // The No is saved. One optional follow-up before moving on: where is a wall missing?
        setData((d) => ({ ...d, questions: next }));
        setFollow({ id: q.id, hash: q.geometry_hash, taps: [], to });
        return;
      }
      // the last answer, with floors that have no slab question: on to the finished screen (read again, it lists them)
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
      failed(e, q, index);
    } finally {
      setSaving(false);
      setSavingKey('');
    }
  }, [q, saving, checking, projectId, load, data, answerAndGoOn, failed]);

  // After a No: send the places tapped (optional), then go on to the next question.
  const finishFollow = useCallback(async (send) => {
    const f = follow;
    if (!f || saving) return;
    setSaving(true);
    setNoteFor('');
    try {
      if (send && f.taps.length) await sendAnswer(() => planToolsAPI.wallAnswer(projectId, f.id, 'no', f.hash, f.taps));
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
  }, [follow, saving, projectId, load]);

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

  // The shape of a question while it is coming, not a spinner on an empty page.
  const block = (h, extra) => <View style={[styles.waitBlock, { height: h, backgroundColor: colors.border.subtle }, extra]} />;
  const waiting = (
    <View accessibilityLabel="Opening the questions">
      <Text style={[styles.body2, sub]}>Opening the questions...</Text>
      {block(12)}
      {block(30, { width: '85%' })}
      {block(phone ? Math.round(win.height * 0.42) : 420)}
      <View style={styles.pairRow}>{block(64, styles.grow)}{block(64, styles.grow)}</View>
    </View>);
  if (!allowed && authLoading) return wrap(waiting);
  if (!allowed) {
    return wrap(
      <GlassCard style={styles.cardGap} contentStyle={styles.pad} hoverEffect={false}>
        <Text style={[styles.h1, text]}>This is for company admins and project managers</Text>
      </GlassCard>);
  }
  if (loadState === 'loading') {
    return wrap(waiting);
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

  // ── nothing to ask / all answered ─────────────────────────────────────────
  if (finished || data.state === 'none' || data.state === 'done' || !q) {
    const words = data.state === 'none' ? { ...NOTHING_TO_ASK, extra: '' } : doneWords(data);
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
        {unsureCount(questions) ? <Text style={[styles.body2, sub]}>{`${unsureCount(questions)} left as Not sure. Nothing is counted for ${unsureCount(questions) === 1 ? 'it' : 'them'}.`}</Text> : null}
        <PlanButton big variant="primary" title="Back to Takeoff & Model" onPress={() => router.back()} />
        {finished && questions.length ? (
          <PlanButton big variant="plain" title="Go back to the questions" disabled={saving} onPress={toQuestions} />) : null}
      </GlassCard>)}
      <NoSlabFloors projectId={projectId} rows={noSlabRows(data)} saving={saving} onUse={enterSlab} text={text} sub={sub} />
      {note.text ? <Notice tone="error">{note.text}</Notice> : null}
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
  const myNote = note.text && (note.id === '*' || note.id === q.id) ? note.text : '';
  const picAlt = wall ? `The walls of ${q.title}: blue lines are the walls the app counts for this apartment. A name beside a grey wall is the apartment asked about it.`
    : deck && q.pictures && q.pictures.length ? `Sheet ${q.pictures[0].sheet}. The yellow box is the slab thickness note.`
    : deck ? 'No picture of the slab note.'
      : isFloorQuestion(q) ? `The whole floor, sheet ${q.sheet}. Every counted ${q.tag} has a green box.` : `The drawing at the mark ${q.tag}. The yellow box is the place asked about.`;
  const bigName = isFloorQuestion(q) ? 'Make the floor bigger and look around' : 'Make the picture bigger';
  const yesNo = !deck;                  // a wall, tag or whole-floor question: Yes / No / Not sure. A deck question picks a height.

  // The picture's height on a phone: what is left of the middle part under the question's words, never less than 28% of the
  // screen. A deck question has its choices under the picture, so it takes a third of the screen and the page scrolls.
  const avail = vp > 0 ? vp - askH - 2 * 8 - 6 : win.height * 0.4;
  const slabQ = deck && (q.one_figure || q.slab_ask);
  const extraLines = !deck ? 0 : (q.changed ? 0.09 : 0) + (q.one_figure ? 0.14 : 0.07);   // one figure: Yes, No and Not sure all show
  const phoneH = deck ? Math.round(win.height * Math.max(0.24, (q.one_figure || q.slab_ask ? 0.43 : 0.36) - extraLines - (q.slab_ask && q.options.length > 1 ? 0.08 : 0))) : Math.round(Math.max(win.height * 0.28, avail));
  const fitW = win.width - 2 * PAD;
  const picHeight = phone ? phoneH : !wall ? undefined : Math.round(win.height * (side ? 0.66 : 0.5));
  const answeredNote = q.answer && yesNo ? (wall ? `${WALL_ANSWER_NOTES[q.answer]}${q.provenance ? ` (${q.provenance})` : ''}` : `You answered: ${WORD[q.answer] || q.answer}.`) : '';
  const prevThere = index > 0;
  const savingWords = saySaving ? 'Saving your answer...' : '';

  // No yes or no to a picture that is not on the screen yet.
  const unseen = checking || !here || image.state === 'loading';
  const picture = (
    <ZoomPicture ref={zoomRef} maxHeight={picHeight} fitWidth={phone ? fitW : undefined} title={q.question}
      uri={here ? image.uri : ''}
      state={here ? image.state : 'loading'}
      width={image.width} height={image.height}
      startZoom={isFloorQuestion(q) ? 2 : 1}
      bigName={bigName}
      label={picAlt}
    />);
  const pictureCard = phone ? picture : (
    <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>{picture}</GlassCard>);

  const answerRow = (
    <View style={styles.answers}>
      <View style={styles.pairRow}>
        <AnswerButton text={q.buttons.yes} minHeight={phone ? 84 : 76} selected={q.answer === 'yes'} busy={saving && savingKey === 'yes'}
                      disabled={saving || unseen} onPress={() => answer('yes')} />
        <AnswerButton text={q.buttons.no} minHeight={phone ? 84 : 76} selected={q.answer === 'no'} busy={saving && savingKey === 'no'}
                      disabled={saving || unseen} onPress={() => answer('no')} />
      </View>
      <View style={styles.pairRow}>
        {phone ? (
          <AnswerButton small text="Go back one question" disabled={saving || !prevThere} onPress={goBack} grow={1.5}
                        icon={(c) => <ArrowLeft size={18} color={c} strokeWidth={2.4} />} />
        ) : null}
        <AnswerButton small text={q.buttons.not_sure} selected={q.answer === 'not_sure'} busy={saving && savingKey === 'not_sure'}
                      disabled={saving || checking} onPress={() => answer('not_sure')} grow={phone ? 1 : 1} />
      </View>
    </View>);

  const hold = saving || checking;      // nothing on a slab question can be pressed while it is being saved, or checked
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
      {phone && myNote ? <Notice tone="error" style={styles.noticeFlow}>{myNote}</Notice> : null}
    </View>);

  const extras = (
    <View style={styles.extras}>
      {myNote && !phone ? <Notice tone="error">{myNote}</Notice> : null}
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
    <PlanButton big variant="tonal" title={q.other.label} disabled={hold} onPress={() => setPicking(q.id)} />) : null;
  // one question that stands for several floors can always be taken apart
  const splitButton = deck && q.split ? (
    <PlanButton big variant="plain" title={q.split.label} busy={saving && savingKey === 'split'} disabled={hold} onPress={() => answer('split')} />) : null;
  const picker = deck && q.other ? (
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
              <PlanButton big variant="primary" title={o.label} busy={saving && savingKey === o.id} disabled={hold} onPress={() => answer(o.id)} />
            </View>))}
          {q.options.filter((o) => o.keep).map((o) => (
            <PlanButton key={o.id} big variant="tonal" title={o.label} busy={saving && savingKey === o.id} disabled={hold} onPress={() => answer(o.id)} />))}
          {q.buttons.no ? <PlanButton big variant="tonal" title={q.buttons.no} busy={saving && savingKey === 'not_sure'} disabled={hold} onPress={() => answer('not_sure')} /> : null}
          <PlanButton big variant="plain" title={q.buttons.not_sure} busy={saving && savingKey === 'unsure'} disabled={hold} onPress={() => answer('unsure')} />
          {q.options.filter((o) => !o.proposed && !o.keep).map((o) => (
            <View key={o.id} style={styles.optionBox}>
              <PlanButton big variant="tonal" title={`It is ${o.label}`} busy={saving && savingKey === o.id} disabled={hold} onPress={() => answer(o.id)} />
              {o.detail ? <Text style={[styles.small, sub]}>{o.detail}</Text> : null}
            </View>))}
          {anotherButton}
          {splitButton}
        </View>) : (
        <View style={styles.buttons}>
          {q.options.map((o) => (
            <View key={o.id} style={styles.optionBox}>
              {q.earlier_option === o.id ? <Text style={[styles.small, styles.earlier, sub]}>Your earlier answer.</Text> : null}
              <PlanButton big variant="primary" title={o.label} busy={saving && savingKey === o.id} disabled={hold} onPress={() => answer(o.id)} />
              {o.detail ? <Text style={[styles.small, sub]}>{o.detail}</Text> : null}
            </View>))}
          {anotherButton}
          {splitButton}
          <PlanButton big variant="tonal" title={q.buttons.not_sure} busy={saving && savingKey === 'not_sure'} disabled={hold} onPress={() => answer(q.answer === 'yes' ? 'unsure' : 'not_sure')} />
        </View>)}
      {phone ? notesBlock : null}
      {q.unread_note ? <Text style={[styles.small, sub]}>{q.unread_note}</Text> : null}
      {q.one_figure || !pics.length || !q.options.length ? (q.unread || []).map((u, ui) => (
        <View key={`unread:${ui}`}>
          <PlanButton variant="plain" title={u.label} disabled={hold} onPress={() => showUnread(ui)} />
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
            <PlanButton variant="plain" title={`See it on sheet ${p.sheet}`} disabled={hold} onPress={() => showPic(p, key)} />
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
        <PlanButton big variant="primary" title={sameAs.label} busy={saving} disabled={checking}
                    onPress={() => answer(sameAs.option_id, sameAs.floor)} />) : null}
      {q.options.map((o, oi) => (
        <View key={o.id} style={styles.optionBox}>
          <PlanButton big variant={q.picked_option === o.id ? 'primary' : 'primary'} title={o.label} busy={saving} disabled={checking}
                      onPress={() => answer(o.id)} />
          <Text style={[styles.small, sub]}>{o.detail}</Text>
          {(o.sheets && o.sheets.length ? o.sheets : ['']).map((sh, k) => (
            <View key={`${o.id}:${k}`}>
              <PlanButton variant="plain" title={sh ? `See it on sheet ${sh}` : 'See this on the drawing'} disabled={hold}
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
          <PlanButton variant="plain" title={u.label} disabled={hold} onPress={() => showUnread(ui)} />
          {slab.option === `unread:${ui}` ? (
            <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>
              <ZoomPicture uri={slab.uri} state={slab.state} width={slab.width || 0} height={slab.height || 0}
                           startZoom={1} bigName="Make the picture bigger"
                           label={`The structural plan ${u.sheet}. Its slab note could not be read by the app: look for the slab thickness note in the box on the right.`} />
            </GlassCard>) : null}
        </View>
      ))}
      {phone ? null : <PlanButton big variant="plain" title={q.buttons.not_sure} disabled={hold} onPress={() => answer('not_sure')} />}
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
            <Pressable onPress={() => { const o = !helpOpen; setHelpOpen(o); if (o) setTimeout(() => scrollRef.current && scrollRef.current.scrollToEnd && scrollRef.current.scrollToEnd({ animated: true }), 60); }}
                       accessibilityRole="button" accessibilityLabel="How do I decide? Show or hide the help" accessibilityState={{ expanded: helpOpen }}
                       style={[styles.topBack, styles.topHelp, helpOpen && { backgroundColor: withAlpha(colors.primary, 0.22) }]}>
              <CircleHelp size={24} color={text.color} strokeWidth={2.2} />
              <Text style={[styles.label, text]}>Help</Text>
            </Pressable>)}
        </View>
        <View style={styles.topRow2}>
          <View style={styles.grow}><Bar share={share} colors={colors} thin /></View>
          {saved ? (
            <View style={styles.savedRow} accessibilityLiveRegion="polite">
              <Check size={20} color={colors.status.success} strokeWidth={3} />
              <Text style={[styles.small, styles.savedText, text]}>{saved.text}</Text>
            </View>
          ) : savingWords || answeredWords ? <Text style={[styles.small, sub]} accessibilityLiveRegion="polite">{savingWords || answeredWords}</Text> : null}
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
                    label="The drawing. Tap on a wall the blue lines miss."
                    onTap={(t) => setFollow((f) => (f ? { ...f, taps: toggleTap(f.taps, t) } : f))} />
                  <View style={styles.afterPic}>{tapWordsBlock}</View>
                </View>
              ) : (
                <View>
                  {words}
                  <View style={styles.picGap}>{picture}</View>
                  {deckBlock}{proposalBlock}
                  {helpOpen || deck ? <Text style={[styles.helpPhone, sub]}>{q.help}</Text> : null}
                  {extras}
                </View>
              )}
            </ScrollView>
          </View>
          <View onLayout={(e) => setDockH(Math.round(e.nativeEvent.layout.height))} style={[styles.dock, { backgroundColor: colors.glass.background, borderTopColor: colors.glass.border }]}>
            {following ? tapButtons : yesNo ? answerRow : (
              <View style={styles.pairRow}>
                <AnswerButton small text="Go back one question" disabled={saving || !prevThere} onPress={goBack} grow={1.5}
                              icon={(c) => <ArrowLeft size={18} color={c} strokeWidth={2.4} />} />
                {q.one_figure || q.slab_ask ? null : <AnswerButton small text={q.buttons.not_sure} disabled={saving || checking} onPress={() => answer('not_sure')} busy={saving && savingKey === 'not_sure'} />}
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
      <Text style={[styles.body2, sub]}>{q.help}</Text>
      {yesNo ? <View style={styles.buttons}>{answerRow}</View> : <View>{deckBlock}{proposalBlock}</View>}
      {picker}
      {answeredNote && !wall ? <Text style={[styles.small, sub]}>{answeredNote}</Text> : null}
      {wall && answeredNote ? <Text style={[styles.small, sub]}>{answeredNote}</Text> : null}
      {saved ? <Text style={[styles.body2, { color: colors.status.success }]}>{saved.text}</Text>
        : savingWords ? <Text style={[styles.body2, sub]}>{savingWords}</Text> : null}
      {extras}
      {index > 0 ? (
        <PlanButton variant="plain" title="Go back one question" disabled={saving} onPress={goBack} />
      ) : null}
    </View>);
  return wrap(
    <View>
      <Text style={[styles.step, text]}>{heading}{answeredWords ? `  ·  ${answeredWords}` : ''}</Text>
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
  picGap: { marginTop: 6 },
  afterPic: { marginTop: 8 },
  dock: { paddingHorizontal: PAD, paddingTop: PAD, paddingBottom: PAD, borderTopWidth: 1 },
  notice: { flexDirection: 'row', alignItems: 'center', gap: 10, borderWidth: 2, borderRadius: 14, paddingVertical: 10, paddingHorizontal: 14 },
  noticeFlow: { marginTop: spacing.sm },
  savedRow: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  savedText: { fontWeight: '700' },
  noticeText: { flex: 1, fontSize: 17, lineHeight: 24, fontWeight: '700' },
});
