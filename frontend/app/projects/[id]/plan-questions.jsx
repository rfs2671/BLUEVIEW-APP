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
import OtherSizePicker from '../../../src/components/OtherSizePicker';
import { AnsweredSizes, ArchitectLine, AskedArchitect, WaitingWords } from '../../../src/components/SizeAnswers';
import TapPicture from '../../../src/components/TapPicture';
import ZoomPicture from '../../../src/components/ZoomPicture';
import NotCounted from '../../../src/components/NotCounted';
import HeaderBrand from '../../../src/components/HeaderBrand';
import { useWordBackRoom } from '../../../src/components/CornerInset';
import { planToolsAPI, isRefusal } from '../../../src/utils/api';
import { StaleNotice } from '../../../src/components/DrawingFiles';
import ReadingProgress from '../../../src/components/ReadingProgress';
import useSetRun from '../../../src/hooks/useSetRun';
import { useAuth } from '../../../src/context/AuthContext';
import { useTheme } from '../../../src/context/ThemeContext';
import { useIsDesktop } from '../../../src/hooks/useIsDesktop';
import { spacing } from '../../../src/styles/theme';
import { withAlpha } from '../../../src/styles/semanticColors';
import { canUsePlanTools, canRunPlanReading } from '../../../src/utils/planTools';
import {
  progressShare, nextOpen, inOrder, unsureCount, preparingWords, preparingShare, doneWords, withAnswer, isFloorQuestion,
  NOTHING_TO_ASK, NOT_READ_YET, SAVE_NOTE, failWords, isDeckQuestion, sameAsFor, newQuestionWords, noSlabRows, NO_SLAB_TITLE, questionForFloors,
  withSaved, answeredRows, answerWords, sheetWords, picCaption, leftUnsure,
  isWallCard, cardAbout, cardMarks, cardSaveWords, CARD_TAP_TITLE, CARD_TAP_HELP, CARD_NEXT, allLooked, nextToLook, lookedWords,
  SAYS_MISSING, SAYS_NOT_WALL, linesUnder, lineWords, withPick, withLine, markDone, markAt, markWords, cardUndone, sentTaps,
  isWallQuestion, wallNote, wallSend, typeButtons, typeAnswerNote, wallNoAsksWhere,
  isColumnQuestion, COLUMN_ANSWER_NOTES, isCountQuestion, COUNT_ANSWER_NOTES, RINGS_CHANGED, OTHER_PLANS, planKey, answerPlans, stillAsked, isPickQuestion, isLayerQuestion, isRoomQuestion, LAYER_ANSWER_NOTES, withVersion, answeredSince,
  TAP_TITLE, TAP_HELP, toggleTap, tapWords,
  TAG_TAP_TITLE, tagTapHelp, markValue, markOf, answersMany, notCountedVerdict, tappedWords, markColumns, WHICH_MARK, NO_MARK_THERE,
  isGroupQuestion, expandGroup, keepSingles, leftWords, unreadWords, dropReadByApp, readByAppLines,
  pictureKey, SKIP, SETTLE_MS, skippedOpen, skippedWords, skippedLine, pictureFailedWords, NO_PICTURE, NO_PICTURE_HELP, notTakenWords,
  notTakenBrief, mergeLists, missingWhy, wasRead, isWaiting, notAllWords, LOOKING, COMING_MS, COMING_ASKS, openWords, openFailWords, prepareFailWords, goneWords, goneDone, placesFailWords,
  changesNotSaved, changeWords, LAST_NOT_SAVED, openCount, lowWindow, imageKey,
} from '../../../src/utils/planQuestions';
import {
  isSizeQuestion, sizeRows, savedNote, withPicked, isWaiting as withArchitect, waitingOf, answeredSizes, sizeUnsureWords, sizeDoneWords, reopened,
  isAnsweredSize, SIZE_NOT_SURE, CHANGING, WITH_ARCHITECT, sizeFailWords, sameQuestion,
  isLostReply, storedSize, afterLost, lostWords, UNCONFIRMED, ANOTHER, givenInches, asPrinted, savedWords, staysAsked,
} from '../../../src/utils/planSizeQuestion';
import { listsAhead, pictureAhead, askPicture, forgetAhead, sendAnswer } from '../../../src/utils/questionsAhead';
import { lastKey, readLast, keepLast, dropLast } from '../../../src/utils/lastKnown';
import { readingSeen } from '../../../src/utils/readingWatch';
import { lookEvery } from '../../../src/utils/lookEvery';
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
//   top    Back, "5 questions left", Help, the bar
//   middle the question and the picture, made as big as the screen allows (the page scrolls only for the extras)
//   bottom the answers, pinned: Yes and No side by side and the same in every way, then "Go back one question", "Skip this one"
//          and "Not sure"
// ON ITS SIDE, or in a zoomed laptop window (low: under 600 tall), the picture stands on the left at the full height, the question and
// its answers on the right.
// An answer moves on by itself to the next question (its picture is already fetched), a line says it was saved, and
// "Go back one question" opens the one before so it can be changed (the server keeps the latest answer).
//
// NOBODY GETS STUCK (live, 2026-12-23: a picture and every answer to it failed, and there was no way past it):
//   the picture   Yes, No and a thickness can be pressed only while its picture is on the screen (a question about several places:
//                 while every one of its pictures is); "Try again" sits where it goes
//   an answer     that was not taken is said beside the buttons
//   Skip this one always works: it sends nothing. The question stays open, and the end screen says so
//   the end       comes after every question was seen once: answered, "Not sure" or skipped. It says what is left, a change that did
//                 not arrive too, and "All done" only over a list read after the last answer (the server may have more to ask)
//   a list        that does not come never hides the questions of the others
//
// WHICH SIZE WILL YOU ORDER (lib/plan_size_questions.py): the sizes are the buttons. A question put to the architect stays on the
// list; a size that was chosen can be seen and changed, during the questions and on the end screen.
//
// NOBODY WAITS (2026-12-24). The question of the last visit is on the screen at once (look, do not answer yet), the tag questions
// open before the other lists are here, and a Yes, No or Not sure moves on at once and is sent behind it (goOnAtOnce). "Saved" is said
// only when the server has it; if it was not saved, its question comes back and says so.

const POLL_MS = 5000;
const PAD = 12;                      // the page's side padding on a phone: the picture gets everything else
const PHONE_MAX = 768;
/** What a question holds as its answer, to be put back if a new one is not taken. */
const heldBy = (x) => ({ answer: x.answer, ...(x.choices ? { choice: x.choice } : {}) });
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
// on the screen leans toward Yes. A button that holds the question's saved answer is marked with a tick and a rim. One the
// drawings point to (`offered`) has a rim and says so: nothing nobody tapped ever looks answered.
// `note`: a second, smaller line under its words. `onHeight`: how tall it came out.
function AnswerButton({ text, note, onPress, busy, disabled, selected, offered, minHeight = 56, grow = 1, small, tight, name, fill, onHeight }) {
  const { colors, isDark } = useTheme();
  const said = name || (note ? `${text}, ${note}` : text);
  const off = !!disabled && !busy;
  const bg = selected ? withAlpha(colors.primary, isDark ? 0.30 : 0.18) : colors.glass.backgroundHover;
  const fg = off ? colors.text.muted : colors.text.primary;
  return (
    <Pressable
      onPress={onPress}
      delayPressIn={0}      /* the web waits 50 ms before a button looks pressed, in case the finger is scrolling */
      disabled={!!disabled || !!busy}
      accessibilityRole="button"
      onLayout={onHeight ? (e) => onHeight(e.nativeEvent.layout.height) : undefined}
      accessibilityLabel={selected && !offered ? `${said}. This is your saved answer.` : said}
      accessibilityState={{ disabled: !!disabled || !!busy, busy: !!busy, selected: !!selected && !offered }}
      style={({ pressed }) => [styles.ans, tight && styles.ansTight, fill && styles.ansFill, { minHeight, flexGrow: fill ? 0 : grow, backgroundColor: bg,
        borderColor: selected ? colors.primary : colors.glass.border, borderWidth: selected ? 3 : 1.5 },
      pressed && !off ? { opacity: 0.8, transform: [{ scale: 0.98 }] } : null, off ? { opacity: 0.5 } : null]}
    >
      {busy ? <ActivityIndicator color={fg} />
        : (
          <View style={styles.ansRow}>
            {selected && !offered ? <Check size={22} color={colors.primary} strokeWidth={3} /> : null}
            {small ? <Text style={[styles.btnWord, { color: fg, fontSize: tight ? 16 : 17 }]}>{text}</Text> : <AnswerWords text={text} color={fg} size={note ? 24 : 20} />}
          </View>
        )}
      {note && !busy ? <Text style={[styles.btnNote, { color: off ? colors.text.muted : colors.text.secondary }]}>{note}</Text> : null}
    </Pressable>
  );
}

// A longer line than this is a sentence: on a phone it takes the bar's place, and it stays until it can be read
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

// Many places are small pictures, three across (all of them there by scrolling; a tap opens one large): one tall strip of
// forty is too long to look through on a phone.
function groupCellWidth(n, phone) {
  if (n <= 4) return phone || n === 2 ? '48.5%' : '32%';
  return phone ? '31.5%' : '19%';
}

// `onAll(true)` when every picture is on the screen: one Yes is about all of them, so it waits for the last one.
function GroupPictures({ q, loadPic, phone, colors, onAll }) {
  const [pics, setPics] = useState({});
  const there = useRef(true);
  // groups of one floor share that floor's picture
  const members = ((q && q.members) || []).filter((m) => !m.same_picture);
  const at = (m) => `${m.group_id}/${m.spot_id}`;
  const put = (m, pic) => { if (there.current) setPics((p) => ({ ...p, [at(m)]: pic })); };
  const failed = { uri: '', w: 0, h: 0, state: 'failed' };
  const fetchOne = (m) => {
    put(m, { uri: '', w: 0, h: 0, state: 'loading' });
    return loadPic(m).then((r) => put(m, r && r.image ? { uri: r.image, w: r.width, h: r.height, state: 'ok' } : failed)).catch(() => put(m, failed));
  };
  useEffect(() => {
    there.current = true;
    // a few at a time: a question may hold dozens of places
    let n = 0;
    const next = () => {
      if (!there.current || n >= members.length) return;
      const m = members[n]; n += 1;
      fetchOne(m).then(next);
    };
    for (let k = 0; k < 4; k += 1) next();
    return () => { there.current = false; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const all = members.length > 0 && members.every((m) => (pics[at(m)] || {}).state === 'ok');
  useEffect(() => { onAll(all); }, [all]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <View>
      <Text style={[styles.groupCap, { color: colors.text.secondary, textAlign: 'left', marginBottom: 6 }]}>Tap a picture to see it bigger.</Text>
      <View style={styles.groupGrid}>
        {members.map((m) => {
          const pic = pics[at(m)] || { state: 'loading' };
          return (
            <View key={at(m)} style={[styles.groupCell, { width: groupCellWidth(members.length, phone) }]}>
              <ZoomPicture uri={pic.uri} state={pic.state} width={pic.w || 0} height={pic.h || 0}
                startZoom={q.kind === 'complete_group' ? 2 : 1}
                bigName="Make the picture bigger" noBigButton
                onRetry={() => fetchOne(m)} onBroken={() => put(m, failed)}
                label={`${m.floor}: ${q.kind === 'complete_group' ? 'the whole floor' : `the place where the drawing prints ${q.tag}`}`} />
              <Text style={[styles.groupCap, { color: colors.text.primary }]}>{m.label || m.floor}</Text>
            </View>);
        })}
      </View>
    </View>);
}

// The place's answer document as the screen saw it, for the server to compare (lib: one answer document per place).
const versionOf = (q) => ({ rev: q.rev, evidence_hash: q.evidence_hash });
// The picture on the screen: the question, and which of its plans.
// What is saved on a column or layer question, and who saved it.
const versionedNote = (q) => `${(isPickQuestion(q) ? typeAnswerNote(q) : isCountQuestion(q) ? COUNT_ANSWER_NOTES[q.answer] : isColumnQuestion(q) ? COLUMN_ANSWER_NOTES[q.answer] : q.kind === 'layer_confirm' ? LAYER_ANSWER_NOTES[q.answer]
  : `You answered: ${(q.buttons || {})[q.answer] || q.answer}.`) || ''}${q.provenance ? ` (${q.provenance})` : ''}`;

// "See or change your answers": every answered question, what was answered, who answered, and a button to change it.
const ANSWER_PAGE = 20;
function AnsweredList({ rows, onChange, disabled, text, sub }) {
  const [shown, setShown] = useState(ANSWER_PAGE);
  if (!rows.length) return null;
  return (
    <GlassCard style={styles.cardGap} contentStyle={styles.pad} hoverEffect={false}>
      <Text style={[styles.label, text]}>See or change your answers</Text>
      {rows.slice(0, shown).map((q) => (
        <View key={`${q.group_id}/${q.spot_id}`} style={styles.optionBox}>
          <Text style={[styles.body2, text]}>{q.question || q.where}</Text>
          {q.question && q.where ? <Text style={[styles.small, sub]}>{q.where}</Text> : null}
          <Text style={[styles.small, sub]}>{answerWords(q)}</Text>
          <PlanButton variant="tonal" title="Change this answer" disabled={disabled} onPress={() => onChange(q)} />
        </View>
      ))}
      {rows.length > shown ? <PlanButton variant="plain" title={`Show more (${rows.length - shown} left)`} onPress={() => setShown((n) => n + ANSWER_PAGE)} /> : null}
    </GlassCard>
  );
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
  const [groupSeen, setGroupSeen] = useState('');   // the question about several places whose pictures are all on the screen
  const [markW, setMarkW] = useState(0);
  // the plans of a card whose pictures were really on this person's screen: { plan key: picture } (lib/plan_wall_confirm takes a Yes for those
  // only). Kept on the device, so leaving the card or the page does not start it over.
  const plansSeen = useRef({});
  const [upUri, setUpUri] = useState('');            // the picture that is drawn now (Image says so), not one that only came
  const [tapH, setTapH] = useState(110);             // phone: the words over the places of a No
  const [headH, setHeadH] = useState(0);             // the row that turns to the next plan, with what is said of the plan
  const [markFor, setMarkFor] = useState('');       // the question whose marks are shown ("It is a tag" was tapped)
  const [note, setNote] = useState({ text: '', id: '' });   // an error: for one question, or '*' for the screen; `at`: the button it is about, `brief`: for a short screen, `over`: these floors hold somebody else's answer
  const [saved, setSaved] = useState(null);         // { text, n, skipped, long }: the line after an answer or a skip, gone in a moment
  // this visit, by pictureKey: skipped (still open), seen (what was answered just now), and the answers sent that got no reply
  // (its number while it is on its way, then 'lost', then 'asked': the list is being read to find out). Read and changed as things happen; redraw() shows it.
  // `want`: the last answer given to a question until the server took it (holdsAnswer); `gone`: refused, for the question left the list;
  // `unsure`: the floors left "Not sure"; `single`: the places the person asked to see one at a time; `reopened`: the chosen sizes put
  // back on the list to be changed
  const visit = useRef({ skipped: new Set(), seen: new Map(), sent: new Map(), want: new Map(), gone: new Set(), unsure: new Set(), single: new Set(), reopened: new Set(), back: new Set() }).current;
  const [drawn, redrawn] = useState(0);
  const redraw = useCallback(() => redrawn((n) => n + 1), []);
  const queue = useRef(new Map()).current;          // the calls on their way, one after the other for each question (inOrder)
  const sending = useRef(0);                        // the answer on its way; a skip does not wait for it
  const [helpOpen, setHelpOpen] = useState(false);
  const [leftOutOpen, setLeftOutOpen] = useState(false);   // "Not counted, and why"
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
  const [staleH, setStaleH] = useState(0);          // phone: and of the notice that the drawings changed, above them
  const [giving, setGiving] = useState('');         // the question whose "Another size" is open
  const [asked, setAsked] = useState(null);         // a size put to the architect just now: { q, key } while the line to send is shown
  const [stackFor, setStackFor] = useState('');     // a size question whose buttons need the whole width (large letters, a long size)
  const [freeFor, setFreeFor] = useState('');       // a size question whose buttons are too tall to pin on this phone
  const [restH, setRestH] = useState(80);           // phone: the height of its other answers, kept clear under the picture
  const seq = useRef(0);
  const sideSeq = useRef(0);   // the pictures a button opens: their own count, so opening one never drops the question's picture
  const keepId = useRef('');                        // after a refresh stay on this question (its drawing was read again)
  const keepFloors = useRef([]);                    // ... or on the question that is about its floors now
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
  const onScreen = useRef('');                      // the question being shown (nameOf), and the floors it is about
  const onFloors = useRef([]);

  const who = allowed ? String((user && (user.id || user._id)) || '') : '';
  const lastAt = lastKey(who, projectId, 'questions');
  const onItsWay = useRef(null);                    // the answer sent behind the next question: a promise of whether it was saved, or null
  const early = useRef(null);                       // and what it is, { key, value, before }: a list read meanwhile does not know it
  const [sendingNow, setSendingNow] = useState(false);
  const [saySaving, setSaySaving] = useState(false);
  const stateNow = useRef('loading');
  stateNow.current = loadState;

  // Reads every list (QUESTION_LISTS). `quiet`: a failure is the caller's to say. `turn`: the caller will decide what is shown next, unless the
  // person has moved on since (then the question on screen stays). null only when none of them came.
  // `first`: the page opens. What Takeoff & Model asked for already is used, and the tag questions go on the screen before the other
  // lists are here; `more` says that those are still coming, so no total is said yet ("Question 1", not "Question 1 of 8").
  const read = useCallback(async ({ quiet = false, turn = null, first = false } = {}) => {
    const mine = (reads.begun += 1);
    const known = changes.current.length;
    const noReply = [...visit.sent.keys()].filter((k) => typeof visit.sent.get(k) !== 'number');   // this list says if they were saved
    const errors = [];
    if (!first) forgetAhead();
    const lists = listsAhead(who, projectId);          // one promise for each of QUESTION_LISTS
    if (first && see !== 'floors') {
      let whole = false;
      Promise.allSettled(Object.values(lists)).then(() => { whole = true; });
      const tags = await lists.spot.catch(() => null);
      await new Promise((done) => { setTimeout(done, 0); });      // everything already here: go straight to the whole list
      const there = tags ? keepSingles(dropReadByApp(tags.questions || [], tags.summary), visit.single) : [];
      if (!whole && mine === reads.begun && tags && tags.state === 'ready' && there.some((x) => !x.answer)) {
        const seenThere = listNow.current && there.find((x) => nameOf(x) === onScreen.current);
        if (seenThere && !seenThere.answer && !visit.skipped.has(pictureKey(seenThere))) keepId.current = onScreen.current;
        put({ ...tags, questions: there, spot_state: tags.state, came: { spot: true }, more: true });
        setLoadState('ok');
      }
    }
    const got = {};
    await Promise.all(Object.entries(lists).map(([name, p]) => p.then((r) => { got[name] = r; }, (e) => { errors.push(e); got[name] = null; })));
    if (mine < reads.shown) return listNow.current;    // a list read later is on screen already
    if (errors.some(isRefusal)) dropLast(lastAt);      // not this person's to see any more: not on the next visit either
    setFailSaid(errors.length ? openFailWords(errors) : missingWhy(got));
    if (!Object.values(got).some(Boolean)) {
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
    const d = mergeLists(was, got);
    const asked = keepSingles(dropReadByApp(d.questions || [], d.summary), visit.single);
    d.questions = changes.current.slice(known).reduce((qs, fn) => fn(qs), asked)
      .map((x) => (!x.answer && visit.seen.get(pictureKey(x)) === 'not_sure' ? { ...x, answer: 'not_sure' } : x))
      .map((x) => { const e = early.current; if (!e || pictureKey(x) !== e.key) return x; e.before = heldBy(x); return { ...x, ...e.now }; });
    // a chosen size that is being looked at again stays on the list, whatever is read meanwhile
    visit.reopened.forEach((gid) => {
      const x = d.questions.some((y) => y.group_id === gid) ? null : answeredSizes(d).find((y) => y.group_id === gid);
      if (x) { d.questions = [...d.questions, x]; if (!isWaiting(d.state)) d.state = 'ready'; }
    });
    visit.back.forEach((name) => {
      const x = d.questions.some((y) => nameOf(y) === name) ? null : (d.answered || []).find((y) => nameOf(y) === name);
      if (x) { d.questions = [...d.questions, x]; if (!isWaiting(d.state)) d.state = 'ready'; }
    });
    d.questions.forEach((x) => { if (leftUnsure(x, visit.unsure)) visit.seen.set(pictureKey(x), 'not_sure'); });
    if (first && was) {
      // Stay on the question somebody is looking at, unless the one of the last visit turns out to be answered or was skipped.
      const on = d.questions.find((x) => nameOf(x) === onScreen.current);
      if (on && !visit.skipped.has(pictureKey(on)) && !(was.checking && on.answer)) keepId.current = onScreen.current;
      if (atEnd.current) setFinished(false);           // the end of the tags alone: the whole list decides again
    }
    if (turn !== null) {
      if (turn === sending.current || atEnd.current) startedFor.current = listKey(d); else { keepId.current = onScreen.current; keepFloors.current = onFloors.current; }
    }
    noReply.forEach((k) => {
      const q = ((was && was.questions) || []).find((x) => pictureKey(x) === k);
      if (typeof visit.sent.get(k) !== 'number' && (!q || wasRead(q, got))) visit.sent.delete(k);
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
      setImage({ key: imageKey(l.data.q), uri: l.data.picture.image, state: 'ok', old: true, width: l.data.picture.width, height: l.data.picture.height, picture: l.data.picture.picture });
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

  // the reading of the drawings these questions are made by: the same bar as on the other screens
  const setRun = useSetRun(projectId, allowed);
  const making = setRun.live && !!setRun.run.reads_after && !(setRun.run.parts || []).some((p) => p.key === 'questions' && p.ready);
  const wasMaking = useRef(false);
  useEffect(() => {
    if (wasMaking.current && !making) load({ turn: -1 });         // they are there now
    wasMaking.current = making;
  }, [making, load]);

  // The app is finding the places on the drawings: ask again every few seconds, say what is happening.
  useEffect(() => {
    if (!data || data.state !== 'preparing') return undefined;
    return lookEvery(() => load(aside ? { quiet: true, turn: -1 } : {}), POLL_MS);   // aside: the question on the screen stays
  }, [data, load, aside]);

  // The count questions of drawings nobody opened since they were read are still being put together: the others are here, and
  // these are asked for until they come.
  const [asks, setAsks] = useState(0);
  const coming = !!(data && data.coming) && asks < COMING_ASKS;
  useEffect(() => {
    if (!coming) return undefined;
    const t = setTimeout(() => { setAsks((n) => n + 1); load({ quiet: true, turn: -1 }); }, COMING_MS);
    return () => clearTimeout(t);
  }, [coming, asks, load]);

  const prepare = useCallback(async () => {
    setNoteFor('');
    setFinished(false); setAside(false);       // new questions are coming: the finished screen must not hide them
    try { await planToolsAPI.spotPrepare(projectId); } catch (e) { setNoteFor(prepareFailWords(e)); return; }
    await load();
  }, [projectId, load]);

  const questions = (data && data.questions) || [];
  const listed = questions[index] || null;
  // a "these walls have no tag" question is for walls on several floor plans, and a ring question's last look for all the other plans: one picture each, turned by swipe or button. Turning
  // changes the picture only: it is the same question (pictureKey), so nothing that is kept about its answer moves.
  const [planAt, setPlanAt] = useState({ key: '', n: 0 });
  const plans = ((isWallQuestion(listed) || isCountQuestion(listed)) && listed.plans) || [];
  const planN = plans.length > 1 && planAt.key === pictureKey(listed) && planAt.n < plans.length ? planAt.n : 0;
  const q = plans.length > 1 ? { ...listed, plan_n: planN } : listed;
  const turnPlan = (by) => setPlanAt({ key: pictureKey(listed), n: (planN + by + plans.length) % plans.length });
  const swipe = useRef(null);
  onScreen.current = q ? nameOf(q) : '';
  onFloors.current = (q && q.floor_keys) || [];
  // From the last visit: look, do not answer yet. The picture is asked for again too, the drawing may have changed.
  const checking = !!(data && (data.checking || image.old));

  // Two quick taps are one answer: what came on the screen a moment ago cannot be pressed yet (the second tap was meant for the one
  // before). Yes, No and a thickness wait for their picture too, and are grey until then.
  const picks = !!q && !!q.marks && markFor === nameOf(q);        // "It is a tag" was tapped: which mark?
  const view = asked ? `asked:${asked.key}` : finished ? 'end' : !q ? '' : follow && follow.name === nameOf(q) ? `follow:${follow.name}` : `${pictureKey(q)}${picks ? '|marks' : ''}`;
  const settled = useSettled(view);
  const looked = useSettled(`${view}|${image.key}|${image.state}|${groupSeen}`);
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
  }, [q && nameOf(q), finished, !!asked]);
  const toTop = useCallback(() => {
    setTimeout(() => { if (scrollRef.current && scrollRef.current.scrollTo) scrollRef.current.scrollTo({ y: 0, animated: false }); }, 60);
  }, []);
  // Help is read at the top of the page, over the question: on every screen and at every letter size it is the first thing seen.
  const toggleHelp = useCallback(() => { setHelpOpen(!helpOpen); toTop(); }, [helpOpen, toTop]);
  // a phone: the list of other places opens under the pinned buttons, so it is brought up to where it can be read
  const phoneBody = useRef(null);                   // what the page scrolls, to find a line's place in it
  const alsoRef = useRef(null);                     // the button that opens the list of other places
  useEffect(() => {
    if (!alsoFor || !phone) return undefined;
    const t = setTimeout(() => {
      const [line, body, page] = [alsoRef.current, phoneBody.current, scrollRef.current];
      if (line && line.measureLayout && body && page && page.scrollTo) line.measureLayout(body, (x, y) => page.scrollTo({ y: Math.max(0, y - 8), animated: true }), () => {});
    }, 60);
    return () => clearTimeout(t);
  }, [alsoFor, phone]);
  // a refusal over the answers takes room: a phone brings the foot of the picture back into sight above it
  const picFoot = useRef(0);
  useEffect(() => {
    if (!phone || low || !note.text || !picFoot.current || !vp || !scrollRef.current || !scrollRef.current.scrollTo) return;
    const foot = picFoot.current + staleH;
    if (foot > vp) scrollRef.current.scrollTo({ y: foot - vp, animated: false });
  }, [phone, low, note, vp, staleH]);
  // the line after an answer goes by itself
  useEffect(() => {
    if (!saved) return undefined;
    const t = setTimeout(() => setSaved(null), saved.long ? 9000 : saved.text.length > SHORT_LINE ? 8000 : 2400);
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
    if (data !== listNow.current) return;             // a newer list came before this one was drawn: that one decides, not the end of this one
    const key = listKey(data);
    const keep = keepId.current, floors = keepFloors.current;
    keepId.current = ''; keepFloors.current = [];     // for this list only
    if (key && startedFor.current !== key) {
      startedFor.current = key;
      const same = keep ? questions.findIndex((x) => nameOf(x) === keep) : -1;
      // refused because of somebody else's answer: what is saved for these floors is shown, never "All done" over a tap that was lost
      const kept = same >= 0 ? same : questionForFloors(questions, floors);
      if (kept >= 0) { setIndex(kept); return; }
      place(data, 0);          // (everything has an answer: the finished screen, where the answers can be seen and changed)
    }
  }, [data]); // eslint-disable-line react-hooks/exhaustive-deps

  // One picture per question, per set of walls and per evidence: a drawing that was read again is fetched again.
  const fetchCrop = useCallback((q) => {
    // The whole-floor picture shows the places answered yes so far: it is NEVER kept from before an answer, or fetched ahead
    // (a picture fetched while the last place was still open showed 3 green boxes for 4 places, and "some are missing" was
    // the honest answer to it). Every other picture is a fixed spot and can be kept.
    if (isFloorQuestion(q)) return planToolsAPI.spotCrop(projectId, q.group_id, q.spot_id).then((r) => { if (!r || !r.image) throw new Error('no picture came back'); return r; });
    const k = imageKey(q);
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
    const got = x && !isFloorQuestion(x) && !isGroupQuestion(x) ? (crops.current.get(imageKey(x)) || {}).got : null;
    return got ? { key: imageKey(x), uri: got.image, state: 'ok', width: got.width, height: got.height, ring: got.ring, picture: got.picture, reach: got.reach, walls: got.walls } : null;
  };

  const showPicture = useCallback((q) => {
    const key = imageKey(q);
    const n = (seq.current += 1);
    if (isDeckQuestion(q) && !(q.pictures && q.pictures.length)) { setImage({ key, uri: '', state: 'none', width: 0, height: 0 }); return; }   // it never had one
    if (isGroupQuestion(q)) { setImage({ key, uri: '', state: 'ok', width: 0, height: 0 }); return; }   // its places have a picture each (GroupPictures)
    const here = pictureHere(q);
    if (here) { setImage((was) => (was.key === key && was.uri === here.uri && was.state === 'ok' && !was.old ? was : here)); return; }
    setImage((was) => (was.old && was.key === key ? was : { key, uri: '', state: 'loading', width: 0, height: 0 }));
    fetchCrop(q)
      .then((r) => { if (n === seq.current) setImage({ key, uri: r.image, state: 'ok', width: r.width, height: r.height, ring: r.ring, picture: r.picture, reach: r.reach, walls: r.walls }); })
      .catch(() => { if (n === seq.current) setImage({ key, uri: '', state: 'failed', width: 0, height: 0 }); });
  }, [fetchCrop]);

  // The picture of the question on screen.
  useEffect(() => {
    if (!q || !allowed) return undefined;
    if (data && data.checking) { seq.current += 1; return undefined; }         // last visit's picture stays up until the list has answered
    sideSeq.current += 1;
    setSlab((was) => (was.state === 'idle' ? was : { key: '', uri: '', state: 'idle', option: '' })); setNotesFor(''); notesOpen.current = ''; setAlsoFor(''); setMarkFor(''); setHelpOpen(false); setGiving('');
    showPicture(q);
    return undefined;
  }, [q && imageKey(q), !!(data && data.checking), projectId, allowed]); // eslint-disable-line react-hooks/exhaustive-deps

  // The card of the corridor: the picture of the next plan is fetched while this one is looked at, so turning to it does not wait.
  useEffect(() => {
    if (isWallCard(q) && allowed && image.state === 'ok' && !checking && planN + 1 < q.plans.length) fetchCrop({ ...q, plan_n: planN + 1 }).catch(() => null);
  }, [image.state, q && imageKey(q), checking]); // eslint-disable-line react-hooks/exhaustive-deps

  // A plan of the card was looked at once its picture is drawn on the screen (`upUri`), under its own question and as it is now.
  const lookedKey = lastKey(who, projectId, 'plans-looked-at');
  useEffect(() => {
    let live = true;
    plansSeen.current = {};
    readLast(lookedKey).then((l) => { if (live && l && typeof l.data === 'object') { plansSeen.current = { ...l.data, ...plansSeen.current }; redraw(); } });
    return () => { live = false; };
  }, [lookedKey, redraw]);
  useEffect(() => {
    if (!isWallCard(q) || checking || image.old || image.state !== 'ok' || !image.picture || image.key !== imageKey(q) || upUri !== image.uri) return;
    const p = q.plans[planN];
    if (plansSeen.current[p.key] === image.picture) return;
    plansSeen.current = Object.fromEntries([...Object.entries(plansSeen.current).filter(([k]) => k !== p.key), [p.key, image.picture]].slice(-200));
    keepLast(lookedKey, plansSeen.current);
    redraw();
  }, [q && imageKey(q), image, upUri, checking]); // eslint-disable-line react-hooks/exhaustive-deps

  // Once this picture is up, fetch the next question's, then the one after it: tapping an answer then shows the next
  // picture at once, also for somebody who answers quickly.
  useEffect(() => {
    if (!q || !allowed || image.state !== 'ok' || checking) return;
    const to = nextOpen(questions, index + 1, visit.skipped, visit.seen);
    // (the whole floor's picture shows the answers so far, and a question about several places has a picture for each: neither is fetched ahead)
    const ahead = (i) => i >= 0 && i !== index && !isFloorQuestion(questions[i]) && !isGroupQuestion(questions[i]);
    if (to < 0 || to === index) return;
    (ahead(to) ? fetchCrop(questions[to]) : Promise.resolve()).then(() => {
      const then = nextOpen(questions, to + 1, visit.skipped, visit.seen);
      if (ahead(then) && then !== to) return fetchCrop(questions[then]);
      return null;
    }).catch(() => null);
  }, [image.state, index, questions.length, checking]); // eslint-disable-line react-hooks/exhaustive-deps

  // Keep the open question and its picture for the next visit. Nothing left to answer: keep nothing.
  useEffect(() => {
    if (!data || checking) return undefined;
    if (data.state !== 'ready') { dropLast(lastAt); return undefined; }
    if (!q || q.answer || image.state !== 'ok' || !image.uri || image.key !== imageKey(q)) return undefined;
    const t = setTimeout(() => keepLast(lastAt, { q, picture: { image: image.uri, width: image.width, height: image.height, ring: image.ring, picture: image.picture } }), 1000);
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

  // What the server has for one size question, read without touching the screen. null: it could not be read, or is gone.
  const readSize = useCallback(async (gid) => {
    try { return storedSize(await planToolsAPI.spotQuestions(projectId), gid); } catch (e) { return null; }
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
    if (!q || saving || tooSoon()) return;
    const key = pictureKey(q), turn = (sending.current += 1);
    setSaving(true);
    try {
      const now = await readSize(q.group_id);
      if (now) visit.sent.delete(key);
      change((qs) => afterLost(qs, q.group_id, now));
      if (turn === sending.current) setNoteFor(!now ? lostWords(q, null) : now.picked ? '' : `${now.name || q.name}: nothing is saved yet. Tap your answer.`, nameOf(q));
    } finally {
      if (turn === sending.current) setSaving(false);
    }
  }, [q, saving, readSize, change, visit, tooSoon]);

  // On from the words for the architect.
  const afterArchitect = useCallback(async () => {
    if (!asked || saving || tooSoon()) return;
    setSaving(true);
    try { await goOn(asked.key); setAsked(null); } finally { setSaving(false); }
  }, [asked, saving, goOn, tooSoon]);

  // "Change my answer", or what the architect said: the question is put on screen again with its saved answer marked.
  const openSize = useCallback((x) => {
    if (saving || tooSoon()) return;
    sending.current += 1;                             // whatever is still being read moves nothing
    let d = listNow.current;
    if (isAnsweredSize(x)) {
      visit.reopened.add(x.group_id);
      d = reopened(d, x);
      startedFor.current = listKey(d);
      put(d);
    }
    setNoteFor(''); setChangedWords(''); setAside(true); setFinished(false);
    setIndex(Math.max(0, d.questions.findIndex((y) => y.group_id === x.group_id)));
  }, [saving, tooSoon, put, visit]);

  // Open one answered question again. A finished group of tags has left the list: it is put back to be changed, and stays whatever is
  // read meanwhile (visit.back).
  const openAnswered = useCallback((x) => {
    if (saving) return;
    sending.current += 1;
    let d = listNow.current;
    if (!d.questions.some((y) => nameOf(y) === nameOf(x))) {
      visit.back.add(nameOf(x));
      d = { ...d, state: isWaiting(d.state) ? d.state : 'ready', questions: [...d.questions, x] };
      startedFor.current = listKey(d);
      put(d);
    }
    setNoteFor(''); setChangedWords(''); setAside(true); setFinished(false);
    setIndex(d.questions.findIndex((y) => nameOf(y) === nameOf(x)));
  }, [saving, put, visit]);

  // "Keep this answer": the chosen size leaves the list again, and it goes on where it was.
  const keepAnswer = useCallback(() => {
    if (!q || saving || tooSoon()) return;
    sending.current += 1;
    visit.reopened.delete(q.group_id);
    visit.want.delete(pictureKey(q));
    const d = { ...listNow.current, questions: listNow.current.questions.filter((x) => x.group_id !== q.group_id) };
    startedFor.current = listKey(d);
    put(d);
    setNoteFor('');
    if (place(d, index) < 0) setFinished(true);
  }, [q, index, saving, tooSoon, put, place, visit]);

  // One answer on its way to the server. `now`: the question as it is when its turn comes (an answer to it may still be on its way).
  // What is on the glass comes first: making the request took part of the time a tap has.
  // `how`: what the tap says besides its value - { sameAs, sent, verdict, mark } (see answer).
  const deliver = useCallback((q, value, { sameAs, sent, verdict, mark }, now) => {
    // the revision and evidence the screen saw go with it (one answer document per place: a stale one is refused, naming who answered)
    const send = (q) => (isWallCard(q) ? planToolsAPI.wallAnswer(projectId, q.id, value, q.geometry_hash, null, versionOf(q), null, cardAbout(q, value, plansSeen.current))
      : isWallQuestion(q) ? planToolsAPI.wallAnswer(projectId, q.id, sent.answer, q.geometry_hash, null, versionOf(q), sent.choice)
      : isColumnQuestion(q) ? planToolsAPI.columnAnswer(projectId, q.id, value, q.geometry_hash, versionOf(q), null, answerPlans(q))
      : isLayerQuestion(q) ? planToolsAPI.layerAnswer(projectId, q.id, sent.answer, q.geometry_hash, versionOf(q), sent.choice)
      : isDeckQuestion(q) ? planToolsAPI.deckAnswer(projectId, q.id, value, sameAs, q.evidence, q.floor_revs)
        // ASK ONCE: one answer, stored on every place of the group with who and when
        : answersMany(q) ? planToolsAPI.spotAnswerMany(projectId, q.members, verdict, q.shown)
          : isSizeQuestion(q) ? sendSize(q, verdict)
          : planToolsAPI.spotAnswer(projectId, q.group_id, q.spot_id, verdict, q.shown, q.seen, mark));
    return sendAnswer(() => inOrder(queue, nameOf(q), () => afterPaint().then(() => send(now()))));
  }, [projectId, queue, sendSize]);

  // It is taken: from here on every list says so, also when the person has gone on and also one that was being read meanwhile.
  const taken = useCallback((q, value, choice, res, sent) => {
    const key = pictureKey(q), size = isSizeQuestion(q);
    const reset = !!(res && res.reset_completeness);
    visit.seen.set(key, value);
    // floors left "Not sure" just now: asked together with others or one by one, they do not come back in this visit
    const no = q.one_figure && choice === 'not_sure';    // the No button: these floors are asked next
    (q.floor_keys || []).forEach((k) => (value === 'not_sure' && !no ? visit.unsure.add(k) : visit.unsure.delete(k)));
    change((qs) => {
      const i = qs.findIndex((x) => pictureKey(x) === key);
      if (i < 0) return qs;
      const q = qs[i];                 // as it was asked, not the one already marked as answered
      if (reset) qs.forEach((x) => { if (x.group_id === q.group_id && isFloorQuestion(x)) visit.seen.delete(pictureKey(x)); });
      if (size) {
        const next = withAnswer(qs, i, value, false, res && res.seen);
        return staysAsked(q, res, choice) ? next : withPicked(next, i, choice);      // (it keeps who asked)
      }
      return withVersion(withAnswer(qs, i, value, reset, res && res.seen), i, res).map((x, k) => (k === i && (isWallQuestion(x) || isPickQuestion(x)) && x.choices
        ? { ...x, choice: sent.choice } : k === i && isDeckQuestion(x) ? { ...withSaved(q, res), answer: value, picked_option: value === 'yes' && x.options.some((o) => o.id === choice) ? choice : null } : x));
    });
  }, [change, visit]);

  // It was not taken, and its question is on the screen: what happened is said beside the buttons.
  const refused = useCallback(async (e, q, choice, turn) => {
    const passed = () => turn !== sending.current;
    const status = e && e.response && e.response.status;
    const key = pictureKey(q), size = isSizeQuestion(q);
    if (e && e.lost) { setNoteFor(lostWords(q, e.stored), nameOf(q), { at: String(choice) }); return; }
    if (size && status === 409) {
      // The list is read again and the question is put back as it now stands, with the answer that is saved marked and ready to be
      // changed; the server says in its own words who saved which size.
      const words = sizeFailWords(q, e, failWords);
      keepId.current = nameOf(q); keepFloors.current = [];
      const d = await load({ turn });
      if (passed()) return;
      if (!d) { setNoteFor(LAST_NOT_SAVED); return; }
      keepId.current = '';
      const now = sameQuestion(d, q.group_id, (qs) => qs);
      if (now) {
        if (now.data !== d) { visit.reopened.add(q.group_id); startedFor.current = listKey(now.data); put(now.data); }
        setIndex(now.index);
        setNoteFor(words, nameOf(q));
        if (pictureKey(now.data.questions[now.index]) !== key) visit.want.delete(key);
      } else { visit.gone.add(nameOf(q)); setNoteFor(place(d, 0) < 0 ? '' : words); }
      toTop();
      return;
    }
    if (status === 409) {
      // The drawings were read again: this question's walls changed since its picture. Refresh the list, stay on this
      // question (its new picture is fetched) and say so, in words that tell what to do.
      setNoteFor(isWallQuestion(q) && !answeredSince(e)
        ? `The walls of ${q.title} changed. Look at the new picture and answer again, or tap "${SKIP}".`
        : notTakenWords(e));                         // for the screen, not the question: it may have left the list
      keepId.current = nameOf(q); keepFloors.current = q.floor_keys || [];   // also when this read fails and "Try again" brings the list
      const d = await load({ turn });
      if (passed()) return;
      if (!d) { setNoteFor(LAST_NOT_SAVED); return; }   // it is not known yet over which question this will stand
      keepId.current = ''; keepFloors.current = [];
      const same = d.questions.findIndex((x) => nameOf(x) === nameOf(q));
      // a slab question can have another name now: the one about its floors is shown, with what is saved for them
      const to = same >= 0 ? same : questionForFloors(d.questions, q.floor_keys);
      if (to >= 0) {
        const at = d.questions[to];
        setIndex(to);
        if (isDeckQuestion(at) && at.answer) {
          setNoteFor(failWords(e), '*', { over: true });   // the way on is "Leave it as it is", right under these words
          if (pictureKey(at) !== key) { visit.want.delete(key); visit.want.set(pictureKey(at), { choice: null, refused: true }); }
        }
      } else {                                              // it is gone: another question, or the end, is on the screen
        visit.gone.add(nameOf(q));
        setNoteFor(place(d, 0) < 0 ? '' : goneWords(e));
      }
      if (scrollRef.current && scrollRef.current.scrollTo) scrollRef.current.scrollTo({ y: 0, animated: false });
    } else setNoteFor(notTakenWords(e), nameOf(q), { at: String(choice), brief: notTakenBrief(e) });
  }, [load, place, visit, put, toTop]);

  // THE TAP DOES NOT WAIT FOR THE SERVER. A yes, no or not sure moves on at once and is sent behind it. An answer whose reply decides
  // what is shown next (a thickness, a No about walls, the last question) still waits.
  // ONE AT A TIME. An answer given while the one before it is still on its way waits for that one: on a slow line a person
  // never gets several answers ahead of what is saved, and a page that is closed can lose one answer at most.
  const goOnAtOnce = useCallback((was, choice, how, turn, at, to) => {
    const key = pictureKey(was);
    const value = how.sent.answer;                    // a legend type picked for walls with no tag is a Yes with that type
    const list = listNow.current.questions;
    const seenBefore = visit.seen.get(key);
    const want = { choice };
    // `now`: what the question says meanwhile; `before`: what it said (its answer, and the type picked with it)
    const mine = { key, now: { ...heldBy(list[at]), answer: value, ...(list[at].choices ? { choice: how.sent.choice } : {}) }, before: heldBy(list[at]), y: standsAt() };
    early.current = mine;
    visit.sent.set(key, turn); visit.want.set(key, want); visit.seen.set(key, value);
    setSaved(null); setSaving(false); setSavingKey('');
    put({ ...listNow.current, questions: withAnswer(list, at, value, false).map((x, i) => (i === at ? { ...x, ...mine.now } : x)) });
    setIndex(to);
    const picture = pictureHere(list[to]);
    if (picture) setImage(picture);
    setSendingNow(true);
    const now = () => ((listNow.current && listNow.current.questions) || []).find((x) => pictureKey(x) === key) || was;
    const done = () => { early.current = null; onItsWay.current = null; setSendingNow(false); if (visit.sent.get(key) === turn) visit.sent.delete(key); };
    onItsWay.current = deliver(was, choice, how, now).then((res) => {
      done();
      if (visit.want.get(key) === want) visit.want.delete(key);
      taken(was, value, choice, res, how.sent);
      setSaved({ text: how.sent.choice ? 'Saved.' : `Saved: ${WORD[value] || ''}.`, n: Date.now() });
      return true;
    }, (e) => {
      done();
      const status = e && e.response && e.response.status;
      want.refused = !!status;
      if (!status) visit.sent.set(key, 'lost');        // no reply: it may have arrived, only the list can say
      if (seenBefore === undefined) visit.seen.delete(key); else visit.seen.set(key, seenBefore);
      const qs = ((listNow.current && listNow.current.questions) || []).map((x) => (pictureKey(x) === key ? { ...x, ...mine.before } : x));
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
      refused(e, was, choice, back);
      return false;
    });
  }, [deliver, taken, refused, put, redraw, visit]);

  const answer = useCallback(async (value, sameAs) => {
    if (!q || saving || checking || !settled) return;
    if (value === 'which_mark') { setMarkFor(nameOf(q)); return; }   // nothing is saved yet
    const key = pictureKey(q);
    // what this button SAYS, as the server wrote it for this question (wall and deck questions carry none)
    const mark = markOf(value);
    const size = isSizeQuestion(q);
    const verdict = size && givenInches(value) ? value : q.verdicts ? q.verdicts[mark ? 'yes' : value] : undefined;
    if (q.tap && value === 'no') {
      // nothing is saved yet: the person taps the tag with no circle, and each place becomes its own question
      setNoteFor('');
      setFollow({ id: q.group_id, name: nameOf(q), key, seen: q.members && q.members.length ? q.members[0].seen : q.seen, floor: true, taps: [] });
      return;
    }
    if (isWallCard(q) && value === 'no') {
      // nothing is saved yet: the person turns to the plan that isn't right and taps the place on it
      setNoteFor('');
      setFollow({ id: q.id, name: nameOf(q), key, card: true, marks: {}, taps: [] });
      return;
    }
    if (isGroupQuestion(q) && verdict === 'open_one_by_one') {
      // "No, let me look one by one": nothing is saved; the places are asked one at a time instead, also when the list is read again
      // (a TABLE question's No is "these are table rows", saved for every entry; a set-aside question's Yes is "none is a tag")
      setNoteFor('');
      q.members.forEach((m) => visit.single.add(`${m.group_id}/${m.spot_id}`));
      change((qs) => expandGroup(qs, qs.findIndex((x) => pictureKey(x) === key)));
      startedFor.current = listKey(listNow.current);
      return;
    }
    if (value === 'yes' && !allLooked(q, plansSeen.current)) return;      // (the button is "Next plan" until then)
    const choice = mark ? 'yes' : value;
    const sent = wallSend(value);                     // a legend type picked for walls with no tag is a Yes with that type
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
    // This answer closes several places (floors that now match may become one question too), or puts a circle on a floor picture or
    // takes one off while the list also holds the look at that floor: the list is read again before the next question, so the look
    // is answered about the circles as they are now.
    const again = !isWallQuestion(q) && !isColumnQuestion(q) && !isLayerQuestion(q) && !isDeckQuestion(q) && !size && (answersMany(q) || (!isFloorQuestion(q) && questions.some(isFloorQuestion)));
    // a Yes to the first plan of a ring question brings the look at its other plans: that is what is shown next, not another question
    const others = isCountQuestion(q) && value === 'yes' && !!q.more_plans;
    const how = { sameAs, sent, verdict, mark };
    // (a size, a mark and one answer for several places wait too: what the server says of them is shown, or changes the list)
    if (at >= 0 && !isDeckQuestion(q) && !(isWallQuestion(q) && value === 'no') && !size && !mark && !again && !others && !answersMany(q)) {
      const to = nextOpen(withAnswer(list, at, sent.answer, false), at + 1, visit.skipped, new Map(visit.seen).set(key, sent.answer));
      if (to >= 0 && to !== at) { goOnAtOnce(q, choice, how, turn, at, to); return; }
    }
    setSaving(true);
    setSavingKey(String(value));
    visit.sent.set(key, turn);
    const want = { choice, revs: q.floor_revs };
    if (choice !== 'split') visit.want.set(key, want);
    const heard = (then) => { if (visit.sent.get(key) !== turn) return; if (then) visit.sent.set(key, then); else visit.sent.delete(key); };   // unless it was answered again
    const now = () => { const x = ((listNow.current && listNow.current.questions) || []).find((y) => pictureKey(y) === key) || q; want.revs = x.floor_revs; return x; };
    try {
      const res = await deliver(q, value, how, now);
      heard();
      if (visit.want.get(key) === want) visit.want.delete(key);
      if (isDeckQuestion(q) || size) value = res && res.answer === 'yes' ? 'yes' : 'not_sure';
      if (mark) value = 'yes';
      if (isWallQuestion(q) || isPickQuestion(q)) value = sent.answer;
      if (choice !== 'split') taken(q, value, choice, res, sent);
      if (size) visit.reopened.delete(q.group_id);
      if (passed()) { if (again) load({ quiet: true, turn }); return; }   // skipped while it was on its way
      if (size && choice === 'architect' && !(res && res.words)) { setAsked({ q, key }); return; }      // the words to send first, then on
      if (choice === 'split' || (isDeckQuestion(q) && q.one_figure && choice === 'not_sure')) {   // the No button; "Not sure" sends 'unsure'
        // A No to the app's reading: those floors are now ASKED (with what the app read shown). "These floors are different": nothing
        // is answered, now one floor each. The list is read again, and the next thing shown is that ask, not question 1.
        const d = await load({ turn });
        if (!d || passed()) return;
        const mine = q.floor_keys || [];
        const to = choice === 'split' ? questionForFloors(d.questions, mine)
          : (d.questions || []).findIndex((x) => isDeckQuestion(x) && x.slab_ask && x.rejected && (x.floor_keys || []).some((k) => mine.includes(k)));
        if (to >= 0) setIndex(to); else place(d, 0);
        setSaved({ text: to < 0 ? 'Saved.' : choice === 'split' ? 'Now one floor at a time.' : 'Saved. Now: how thick is it?', n: Date.now() });
        return;
      }
      setSaved({ text: isDeckQuestion(q) ? 'Saved.' : size ? savedWords(q, res, choice) : sent.choice ? 'Saved.' : `Saved${answersMany(q) ? ` for all ${q.members.length}` : ''}: ${WORD[value] || ''}.`, n: Date.now() });
      if (value === 'no' && wallNoAsksWhere(q)) {
        // The No is saved. One optional follow-up before moving on: where is a wall missing?
        setFollow({ id: q.id, name: nameOf(q), key, hash: q.geometry_hash, taps: [], rev: res && res.rev, evidence_hash: res && res.evidence_hash });
        return;
      }
      if (others) {
        const d = await load({ quiet: true, turn });
        if (passed()) return;
        const same = stillAsked(d && d.questions, q);
        if (same >= 0) { setIndex(same); toTop(); setSaved({ text: OTHER_PLANS, n: Date.now(), long: true }); return; }
      }
      if (again) { await load({ quiet: true, turn }); if (passed()) return; }
      await goOn(key);
    } catch (e) {
      const status = e && e.response && e.response.status;
      // refused: it is as it was. No reply: it may have arrived, and nobody says it is open before the list was read
      // (after a size answer with no reply the server was asked what is saved: `stored`)
      const known = !!status || !!(e && e.stored);
      heard(known ? '' : 'lost');
      want.refused = known;
      if (e && e.lost) change((qs) => afterLost(qs, q.group_id, e.stored));
      if (passed()) { redraw(); return; }              // skipped meanwhile: another question, or the end screen, is up
      await refused(e, q, choice, turn);
    } finally {
      if (!passed()) { setSaving(false); setSavingKey(''); }
    }
  }, [q, questions, saving, checking, load, visit, change, deliver, taken, refused, goOnAtOnce, place, goOn, redraw, settled, toTop]);

  // "Skip this one": on to the next open question. Nothing is sent, so it works when the server refuses, when the line is
  // lost and while an answer is still on its way. The question stays open; the end screen says so.
  const skip = useCallback(() => {
    if (!q || tooSoon()) return;
    sending.current += 1; keepId.current = ''; keepFloors.current = [];
    setSaving(false); setSavingKey(''); setNoteFor(''); setPicking(''); setGiving(''); setFollow(null);
    const key = pictureKey(q);
    visit.reopened.delete(q.group_id);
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
    if (f.card && !send) { setFollow(null); setNoteFor(''); return; }      // back to the question: nothing was saved
    if (send && f.card && cardUndone(q, f.marks) >= 0) { setPlanAt({ key: pictureKey(q), n: cardUndone(q, f.marks) }); return; }   // a mark there is not finished
    if (send && !f.floor && !f.card && f.taps.some((t) => !markDone(t))) return;
    const turn = (sending.current += 1);
    setSaving(true);
    setNoteFor('');
    if (f.floor || f.card) {
      // the floor question: its No is saved here, with the places tapped or without one. The card of the corridor too: for the plans it
      // was marked on; the others are asked once more
      const taps = f.card || (send && f.taps.length);
      const gone = () => turn !== sending.current;
      try {
        const res = await sendAnswer(() => inOrder(queue, f.name, () => (f.card ? planToolsAPI.wallAnswer(projectId, q.id, 'no', q.geometry_hash, null, versionOf(q), null, cardMarks(q, f.marks, q.plan_n || 0))
          : isCountQuestion(q) ? planToolsAPI.columnAnswer(projectId, q.id, 'no', q.geometry_hash, versionOf(q), taps ? f.taps : null, answerPlans(q))
          : taps ? planToolsAPI.spotMissing(projectId, f.id, f.taps, f.seen)
          : answersMany(q) ? planToolsAPI.spotAnswerMany(projectId, q.members, q.verdicts.no, q.shown)
            : planToolsAPI.spotAnswer(projectId, q.group_id, q.spot_id, q.verdicts.no, q.shown, q.seen))));
        if (!taps) {
          visit.seen.set(f.key, 'no');
          change((qs) => { const i = qs.findIndex((x) => pictureKey(x) === f.key); return withVersion(withAnswer(qs, i, 'no', false, res && res.seen), i, isCountQuestion(q) ? res : null); });
        }
        if (gone()) { load({ quiet: true, turn }); return; }
        setSaved(taps && !f.card ? { text: isCountQuestion(q) ? RINGS_CHANGED : tappedWords(res), n: Date.now(), long: true } : { text: 'Saved: No.', n: Date.now() });
        setFollow(null);
        const d = await load({ quiet: true, turn });
        if (gone()) return;
        const same = taps && d && isCountQuestion(q) ? d.questions.findIndex((x) => nameOf(x) === f.name) : -1;
        if (same >= 0) {                                 // the same plan, with the rings as they are now
          const at = d.questions[same];
          visit.seen.delete(f.key); setIndex(same); setPlanAt({ key: pictureKey(at), n: Math.max(0, (at.plans || []).findIndex((p) => p.key === planKey(q))) });
          return;
        }
        const rest = f.card && d ? d.questions.findIndex((x) => isWallQuestion(x) && x.unit === 'core' && !x.answer) : -1;
        if (rest >= 0) { setSaved({ text: CARD_NEXT, n: Date.now(), long: true }); setIndex(rest); toTop(); return; }
        if (taps && d) { place(d, 0); return; }          // which mark is each one? asked next
        if (taps) visit.skipped.add(f.key);              // no list came: the floor is open until the places are answered
        await goOn(f.key);
      } catch (e) {
        if (gone()) return;
        if (e && e.response && e.response.status === 409) {
          // the picture these places were tapped on is not the floor as it is now: back to the question, read again
          setFollow(null);
          setNoteFor(`${failWords(e)}${taps ? ' The places you tapped were not saved.' : ''}`);
          keepId.current = f.name; keepFloors.current = [];
          const d = await load({ quiet: true, turn });
          if (gone()) return;
          if (!d) { setNoteFor(LAST_NOT_SAVED); return; }
          keepId.current = '';
          const same = d.questions.findIndex((x) => nameOf(x) === f.name);
          if (same >= 0) setIndex(same); else { visit.gone.add(f.name); setNoteFor(place(d, 0) < 0 ? '' : goneWords(e)); }
        } else setNoteFor(notTakenWords(e), f.name, { brief: notTakenBrief(e) });
      } finally {
        if (!gone()) setSaving(false);
      }
      return;
    }
    try {
      if (send && f.taps.length) {
        const res = await sendAnswer(() => inOrder(queue, f.name, () => planToolsAPI.wallAnswer(projectId, f.id, 'no', f.hash, sentTaps(f.taps), { rev: f.rev, evidence_hash: f.evidence_hash })));
        change((qs) => withVersion(qs, qs.findIndex((x) => pictureKey(x) === f.key), res));   // so that this answer can still be changed
      }
    } catch (e) {
      // the places are a bonus: the No itself is already saved. Said here, beside "Skip", never over the next question.
      if (turn === sending.current) { setSaving(false); setNoteFor(placesFailWords(e), f.name); }
      return;
    }
    if (turn !== sending.current) return;
    try {
      setFollow(null);
      await goOn(f.key);
      if (send && f.taps.some((t) => t.wall)) load({ quiet: true, turn });      // a line less: the other questions' lengths and pictures too
    } finally {
      if (turn === sending.current) setSaving(false);
    }
  }, [follow, saving, projectId, goOn, queue, tooSoon, q, load, place, change, visit, toTop]);

  // "Put it back": a line taken out as "not a wall" counts again. The list is read again: its length and its picture change.
  const putBack = useCallback(async (line) => {
    if (!q || saving || checking || tooSoon()) return;
    const name = nameOf(q), turn = (sending.current += 1);
    setSaving(true); setSavingKey(line.key); setNoteFor('');
    try {
      await planToolsAPI.wallPutBack(projectId, line);
      keepId.current = name;
      const d = await load({ quiet: true, turn });
      if (turn === sending.current) { setSaved({ text: 'It counts again.', n: Date.now() }); if (!d) setNoteFor(LAST_NOT_SAVED); }
    } catch (e) {
      const changed = answeredSince(e);
      // the line is gone from the list: the list is read again, and said for the screen when the question itself is gone too
      if (changed) keepId.current = name;
      const d = changed ? await load({ quiet: true, turn }) : null;
      const there = !changed || !d || d.questions.some((x) => nameOf(x) === name);
      if (turn === sending.current) setNoteFor(changed ? (d ? `${changed} Here is the list as it is now.` : changed) : 'It was not put back. Try again.', there ? name : undefined);
    } finally {
      if (turn === sending.current) { setSaving(false); setSavingKey(''); }
    }
  }, [q, saving, checking, tooSoon, projectId, load]);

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

  const notCounted = (
    <NotCounted rows={data.not_counted} phone={phone} disabled={saving || checking} open={leftOutOpen} onToggle={() => setLeftOutOpen((o) => !o)}
      loadPic={(r) => planToolsAPI.spotCrop(projectId, r.group_id, r.spot_id, true)}
      onSay={async (r) => {
        const turn = (sending.current += 1);             // the question above stays on the screen, whatever the new list holds
        const again = () => load({ quiet: true, turn: -1 });
        setSaving(true);
        try {
          await sendAnswer(() => planToolsAPI.spotAnswer(projectId, r.group_id, r.spot_id, notCountedVerdict(r), r.shown, r.seen));
          await again();
          return '';
        } catch (e) {
          await again();
          return failWords(e);
        } finally {
          if (turn === sending.current) setSaving(false);
        }
      }} />);

  // ── a size was put to the architect: the words to send ────────────────────────────────────────────────────────
  if (asked) {
    return wrap(
      <GlassCard style={styles.cardGap} contentStyle={styles.pad} hoverEffect={false}>
        <AskedArchitect q={asked.q} busy={saving} onGo={afterArchitect} />
      </GlassCard>);
  }
  const chosen = { answered_sizes: answeredSizes(data).filter((x) => !q || finished || x.group_id !== q.group_id) };    // not the one on screen

  // ── no question on the screen: the tags are not ready, nothing to ask, or every question was seen ─────────────
  const waiting = isWaiting(data.state);
  if (finished || data.state === 'none' || data.state === 'done' || !q || (waiting && !aside)) {
    const open = questions.findIndex((x) => !x.answer);          // -1: every question has some answer
    // never "All done" over an open question, however this screen was reached
    const pending = open >= 0;
    const calm = (fn) => () => { if (!tooSoon()) fn(); };         // this screen came up under the finger
    // to question `i`: whatever is still being read moves nothing then
    const goTo = (i) => { sending.current += 1; setNoteFor(''); setChangedWords(''); setAside(true); setFinished(false); setIndex(i); };
    const unsureN = unsureCount(questions.filter((x) => !isSizeQuestion(x)));     // what is said of a count is not true of a size
    const sizeDone = sizeDoneWords(data), unsureSizes = sizeUnsureWords(questions);
    const unsureAt = questions.findIndex((x) => x.answer === 'not_sure');
    // to an open one, else the first left "Not sure" (each of them once more), else the last, to change it
    const toQuestions = () => { visit.seen.clear(); visit.unsure.clear(); goTo(open >= 0 ? open : unsureAt >= 0 ? unsureAt : questions.length - 1); };
    const cards = [];                                             // { title, body, extra, buttons: [title, onPress, quiet] }
    const looking = (coming && open < 0) || finished && (sendingNow || !!data.more || (reads.known !== changes.current.length && notLooked !== changes.current.length));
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
    if (!looking && (data.lost || data.unchecked || (data.coming && !coming) || (finished && notLooked === changes.current.length))) {
      cards.push({ ...notAllWords(data.lost, failSaid), buttons: [['Try again', lookAgain]] });
    }
    if (!cards.length && !waiting) {
      // "nothing to ask" is said only when the reading that makes the questions is over
      if (sizeDone || data.state !== 'none') cards.push({ ...doneWords(data), ...(sizeDone || {}), done: true });
      else if (!setRun.asked) cards.push({ title: 'Opening the questions...', busy: true });
      else if (!making) cards.push(setRun.readBefore === false ? NOT_READ_YET : { ...NOTHING_TO_ASK, done: true });
    } else if (cards.length && !pending && !looking && data.sizes_left_out) {
      cards[cards.length - 1].extra = [cards[cards.length - 1].extra, data.sizes_left_out].filter(Boolean).join(' ');
    }
    const last = cards[cards.length - 1];
    if (last && !pending && !looking) {
      if (unsureN) last.extra = [last.extra, `${unsureN} left as Not sure. Nothing is counted for ${unsureN === 1 ? 'it' : 'them'}.`].filter(Boolean).join(' ');
      if (unsureSizes) last.extra = [last.extra, unsureSizes].filter(Boolean).join(' ');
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
        {making && data.state === 'none' ? <ReadingProgress run={setRun.run} /> : null}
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
        {answeredSizes(chosen).length || waitingOf(questions).length ? (
          <GlassCard style={styles.cardGap} contentStyle={styles.pad} hoverEffect={false}>
            <AnsweredSizes data={chosen} waiting={waitingOf(questions)} onOpen={openSize} disabled={saving} />
          </GlassCard>) : null}
        {waiting && !finished ? null : <AnsweredList rows={answeredRows(data)} onChange={(x) => { if (!tooSoon()) openAnswered(x); }} disabled={saving} text={text} sub={sub} />}
        {waiting && !finished ? null : <View><ReadByApp summary={data.summary} sub={sub} colors={colors} />{notCounted}</View>}
        {waiting && !finished ? null : (
          <PlanButton big variant={lead >= 0 ? 'plain' : 'primary'} title="Back to Takeoff & Model" onPress={calm(() => backOr(router, `/projects/${projectId}/plan-tools`))} style={styles.cardGap} />)}
        <NoSlabFloors projectId={projectId} rows={waiting && !finished ? [] : noSlabRows(data)} saving={saving} onUse={enterSlab} text={text} sub={sub} />
        {note.text && !waiting ? <Notice tone="error">{note.text}</Notice> : null}
      </View>);
  }

  // ── ONE QUESTION ───────────────────────────────────────────────────────────
  const unsure = unsureCount(questions.filter((x) => !isSizeQuestion(x)));
  const sizeQ = isSizeQuestion(q);
  const deck = isDeckQuestion(q);
  const wall = isWallQuestion(q);
  const sameAs = deck ? (sameAsFor(questions, index) || q.same_as) : null;
  const outline = (isColumnQuestion(q) && !isCountQuestion(q)) || isLayerQuestion(q);
  const side = (wall || sizeQ || outline || isPickQuestion(q)) && isDesktop;   // on a laptop the picture stands beside the question, both on the first screen
  const group = isGroupQuestion(q);
  const card = isWallCard(q);
  const following = !!follow && (image.state === 'ok' || !!follow.card) && follow.name === nameOf(q);
  const unseen = card && !checking ? nextToLook(q, plansSeen.current, planN) : -1;       // the card: "Next plan" goes there, and stands where Yes will be
  const allSeen = !q || allLooked(q, plansSeen.current);
  const marked = follow && follow.card && card ? follow.marks[q.plans[planN].key] || [] : follow ? follow.taps : [];      // on the plan that is up
  // ONE number for every question of the flow (tags, floors, heights and walls): how many are still to be shown. Never also
  // "Question 1 of 6" or "12 of 64 answered".
  const unknown = !!q.unknown;               // a reply was lost, and what is saved could not be read
  const changing = isAnsweredSize(q);
  // While last visit's question is looked at, or the other lists are still coming, no total is known yet.
  const heading = data.checking ? 'Your next question' : data.more ? `Question ${index + 1}` : unknown ? UNCONFIRMED : changing ? CHANGING
    : withArchitect(q) && !openCount(questions, visit.skipped, visit.seen) ? WITH_ARCHITECT : leftWords(questions, visit.skipped, visit.seen);
  const answeredWords = checking ? 'Checking for changes...' : unreadWords(data.summary);
  const share = data.more ? 0 : progressShare(questions);
  const here = image.key === imageKey(q);
  // a person says Yes or No only to a picture on the screen (or to a slab question that never had one: its words are the whole question)
  const blind = checking || !(here && looked && (group ? groupSeen === pictureKey(q) : image.state === 'ok' || image.state === 'none'));
  const noPic = here && image.state === 'failed';                 // q.help says what to look at in the picture: not said without one
  const short = phone && win.height < 600;                        // a small phone, or one on its side
  const myNote = note.text && (note.id === '*' || note.id === nameOf(q)) ? (short && note.brief) || note.text : '';
  // A laptop's slab question is a long column of buttons: a refusal is said under the one that was pressed. What is about the whole
  // screen (the list was read again) is said at the top.
  const pressed = !deck || !note.at ? '' : note.at === 'unsure' || note.at === 'not_sure' || note.at === 'split' || q.options.some((o) => o.id === note.at) ? note.at : 'other';
  const said = (...at) => (!phone && myNote && at.includes(pressed) ? <Notice tone="error" style={styles.noticeFlow}>{myNote}</Notice> : null);
  // a tap was refused and these floors hold somebody else's answer: said right above the buttons, not under them
  const refusedOver = deck && !!q.answer && !!myNote && !!note.over;
  const onTop = !phone && myNote && note.id === '*' && !wall && !refusedOver;
  const thick = isPickQuestion(q);        // layered walls with no tag, a tag at a junction, a wall between two types: one of its choices is picked
  const typeQ = !!q.choices && (wall || thick);     // a button for each choice; what is sent is a Yes with that choice (wallSend)
  const picAlt = card ? `The plan on ${q.plans[planN].sheet}: blue lines are the walls of the corridor, the stairs and the outside. Light blue walls are counted with an apartment.`
    : wall && q.unit !== 'apartment' && q.unit !== 'core' && (typeQ || q.unit === 'floors') ? `The plan on ${plans.length > 1 ? plans[planN].sheet : q.sheet}, ${typeQ ? 'the walls asked about' : 'its walls'} drawn in blue.`
    : wall ? `The walls of ${q.title}: blue lines are the walls the app counts for this apartment. A name beside a grey wall is the apartment asked about it.`
    : deck && q.pictures && q.pictures.length ? `Sheet ${sheetWords(q.pictures[0])}. The yellow box is the slab thickness note.`
    : deck ? 'No picture of the slab note.'
    : sizeQ ? q.alt
      : isCountQuestion(q) ? `The plan, sheet ${plans.length > 1 ? plans[planN].sheet : q.sheet}. Every ${q.tag} the app counted has a ring with its size or a number.${plans.length > 1 && plans[planN].new ? ' The ones found because of what you showed say NEW.' : ''}`
      : isColumnQuestion(q) ? 'Left: the structural drawing. Right: the architect\'s drawing of the same place. The red box is the outline asked about.'
      : isRoomQuestion(q) ? q.alt
      : thick && q.kind === 'tag_wall' ? `The floor plan ${q.where || ''}: each picture shows in red one wall tag ${q.tag || ''}'s leader reaches, the tag boxed.`
      : thick && q.kind === 'wall_between_types' ? `The floor plan ${q.where || ''}: each wall in red lies between walls of two different tags.`
      : thick ? `The floor plans ${q.where || ''}, one under the other. Every wall in red is drawn ${q.title || ''}: no wall-type tag reaches it.`
      : isLayerQuestion(q) ? (q.kind === 'layer_confirm' ? `The floor plan ${q.where || ''}. Everything in red is drawn on the layer "${q.layer || ''}": are these walls?`
        : `The wall legend ${q.where || ''}: the red box is the entry for wall type ${q.tag || ''}.`)
      : isFloorQuestion(q) ? `The plan, sheet ${q.sheet}. ${q.circles_say || 'Every counted door tag has a green circle and every window tag a blue one.'}` : `The drawing at the mark ${q.tag}. The yellow box is the place asked about.`;
  const bigName = isFloorQuestion(q) ? 'Make the floor bigger and look around' : 'Make the picture bigger';
  const yesNo = !deck;                  // a wall, tag or whole-floor question: Yes / No / Not sure. A deck question picks a height.

  // The picture's height on a phone: what is left of the middle part under the question's words, never less than 28% of the
  // screen (20% while a refusal is said over the answers: the whole picture stays in sight). A deck question has its choices
  // under the picture, so it takes a third of the screen and the page scrolls.
  const avail = (vp > 0 ? vp - staleH - askH - 2 * 8 - 6 : win.height * 0.4) - (sizeQ ? restH + 16 : 0);
  // (a question with something to read first - who said what - keeps a usable picture: the page scrolls instead)
  const slabQ = deck && (q.one_figure || q.slab_ask);
  const extraLines = !deck ? 0 : (q.changed ? 0.09 : 0) + (picCaption(q) ? 0.05 : 0) + (q.one_figure ? 0.14 : 0.07);   // one figure: Yes, No and Not sure all show
  // walls with no tag, on a phone: the whole plan is seen before it is answered, so the picture takes the height left between the
  // question and the answers (no more: none of it is behind them), less the row that turns to the next plan
  const pagerH = plans.length > 1 ? (phone ? (card && headH) || 78 : 56) : 0;
  const phoneH = typeQ || card ? Math.round(Math.max(win.height * 0.3, avail - pagerH - 6)) : deck ? Math.round(win.height * Math.max(0.24, (q.one_figure || q.slab_ask ? 0.43 : 0.36) - extraLines - (q.slab_ask && q.options.length > 1 ? 0.08 : 0))) : Math.round(Math.max(win.height * (wall && q.callout ? 0.52 : myNote ? 0.2 : 0.28), avail));
  const fitW = low ? (picW || Math.round(win.width / 2)) - PAD : win.width - 2 * PAD;
  // (a slab picture on a laptop leaves room for the first answer under it)
  // (the card of the corridor on a laptop: all of a plan is seen under its row, without scrolling)
  const picHeight = card && side && !low ? Math.round(Math.max(win.height * 0.4, win.height - 208 - headH)) : low ? Math.max(120, (vp || win.height - 70) - PAD - (plans.length > 1 ? 78 : 0)) : phone ? phoneH : sizeQ ? Math.round(win.height * (side ? 0.62 : 0.5)) : wall || thick ? Math.round(win.height * (side ? 0.66 : 0.5)) : slabQ || outline ? Math.round(win.height * (side ? 0.62 : 0.4)) : undefined;
  const answeredNote = q.answer && yesNo ? (wall ? `${typeQ ? typeAnswerNote(q) : q.unit === 'floors' && q.answer !== 'not_sure' ? `Saved: counted for ${q.buttons[q.answer]}.` : wallNote(q)}${q.provenance ? ` (${q.provenance})` : ''}` : isColumnQuestion(q) || isLayerQuestion(q) ? versionedNote(q) : withArchitect(q) ? '' : sizeQ ? savedNote(q) : `You answered: ${WORD[q.answer] || q.answer}.`) : '';
  const prevThere = index > 0;
  const savingWords = saySaving ? 'Saving your answer...' : '';

  const picture = group ? (<GroupPictures key={pictureKey(q)} q={q} phone={phone} colors={colors} onAll={(all) => setGroupSeen(all ? pictureKey(q) : '')}
    loadPic={(m) => planToolsAPI.spotCrop(projectId, m.group_id, m.spot_id, q.kind === 'spot_group')} />) : (
    <ZoomPicture ref={zoomRef} maxHeight={picHeight} fitWidth={phone ? fitW : undefined} title={q.question}
      uri={here ? image.uri : ''}
      state={here ? image.state : 'loading'}
      width={image.width} height={image.height}
      failWords={image.state === 'none' ? NO_PICTURE : pictureFailedWords(deck)}
      onRetry={image.state === 'none' ? undefined : () => showPicture(q)}
      onBroken={() => { crops.current.delete(imageKey(q)); setImage({ key: imageKey(q), uri: '', state: 'failed', width: 0, height: 0 }); }}
      onShown={setUpUri}
      startZoom={isFloorQuestion(q) ? 2 : sizeQ ? 'whole' : 1}
      bigName={bigName}
      label={picAlt}
    />);
  // several sheets behind one question: which floors this one is for, and where the others are
  const planWords = plans.length > 1 ? `Plan ${planN + 1} of ${plans.length}: ${plans[planN].sheet}, ${plans[planN].name}` : '';
  const planName = <Text style={[styles.small, styles.planName, phone ? null : styles.grow, text]} numberOfLines={phone ? 1 : undefined} accessibilityLiveRegion="polite">{planWords}</Text>;
  const planSay = plans.length > 1 && plans[planN].say ? <Text style={[styles.small, styles.planName, plans[planN].open_places ? text : sub]}>{plans[planN].say}</Text> : null;
  // A No about walls: what each mark says, and the lines it can mean drawn round (the picked ones of all marks, and the choice of the one asked about)
  const tapWalls = following && wall && !follow.floor;
  const at = tapWalls ? markAt(marked) : -1;
  const hits = at >= 0 && marked[at].says === 'not_wall' ? linesUnder(marked[at], image) : [];
  const several = hits.length > 1;
  const tapFloors = q.plans ? (plans[planN] || {}).floors : q.floors;
  const wholePlan = tapWalls && q.unit === 'core';      // a floor's corridor on its own: a line is a hair on it, so it opens bigger, like the card's
  const drawnLines = !tapWalls ? undefined : marked.flatMap((t, i) => (t.says !== 'not_wall' ? [] : linesUnder(t, image)
    .map((w, k) => ({ ...w, key: `${i}:${w.key}`, on: w.key === t.wall, near: t, name: i === at && several ? 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'[k] : '' })).filter((w) => w.on || w.name)));
  const setMarks = (fn) => setFollow((f) => (!f ? f : f.card ? { ...f, marks: { ...f.marks, [q.plans[planN].key]: fn(f.marks[q.plans[planN].key] || []) } } : { ...f, taps: fn(f.taps) }));
  const tapAt = (t, near) => setFollow((f) => (!f ? f : f.card ? { ...f, marks: { ...f.marks, [q.plans[planN].key]: toggleTap(f.marks[q.plans[planN].key], t, near) } } : { ...f, taps: toggleTap(f.taps, t, near) }));
  // (the marks of the card are made on the plan that is up; the pager stays over it)
  const shownPic = following && follow.card && image.state === 'ok' && here ? (
    <TapPicture zoom={2} uri={image.uri} width={image.width} height={image.height} taps={marked} onTap={tapAt} lines={drawnLines} onShown={setUpUri}
      maxHeight={phone ? Math.round(Math.max(win.height * 0.24, (vp || win.height * 0.6) - (low ? 0 : tapH) - headH - 92)) : picHeight} label="The plan. Tap the place that is wrong." />) : picture;
  // the lines a person took out of this plan, each with its way back
  const takenOut = (lines) => (lines || []).map((l) => (
    <View key={l.key} style={styles.planRow}>
      <Text style={[styles.small, styles.grow, text]}>{l.text}</Text>
      <PlanButton variant="tonal" title="Put it back" busy={saving && savingKey === l.key} disabled={saving || checking} onPress={() => putBack(l)} />
    </View>));
  const captioned = plans.length > 1 ? (
    <View
      onTouchStart={(e) => { const t = e.nativeEvent; swipe.current = { x: t.pageX, y: t.pageY }; }}
      onTouchEnd={(e) => {
        const from = swipe.current;
        swipe.current = null;
        if (!from) return;
        const dx = e.nativeEvent.pageX - from.x;
        if (Math.abs(dx) > 60 && Math.abs(dx) > 2 * Math.abs(e.nativeEvent.pageY - from.y)) turnPlan(dx < 0 ? 1 : -1);
      }}>
      <View onLayout={card ? (e) => { const h = Math.round(e.nativeEvent.layout.height); if (h && Math.abs(h - headH) > 2) setHeadH(h); } : undefined}>
        {card && !following && unseen >= 0 ? (
          <View style={styles.planRow}>
            <PlanButton variant="tonal" title="Previous" onPress={() => turnPlan(-1)} />
            <Text style={[styles.small, styles.planName, styles.grow, text]} numberOfLines={2} accessibilityLiveRegion="polite">{planWords}</Text>
          </View>) : (
          <View>
            <View style={[styles.planRow, phone && styles.planRowPhone]}>
              <PlanButton variant="tonal" title="Previous" onPress={() => turnPlan(-1)} />
              {phone ? null : planName}
              <PlanButton variant="tonal" title="Next plan" onPress={() => turnPlan(1)} />
            </View>
            {phone ? planName : null}
          </View>)}
        {following ? null : planSay}
        {following ? null : takenOut(plans[planN].taken_out)}
      </View>
      {shownPic}
    </View>) : picCaption(q) ? (<View>{picture}<Text style={[styles.small, styles.caption, text]}>{picCaption(q)}</Text></View>) : picture;
  const pictureCard = phone ? captioned : (
    <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>{captioned}</GlassCard>);

  // "It is a tag" first; then one button for each mark of the schedule, each wide enough for a finger
  const markCols = markColumns(q.marks, markW || (phone ? fitW : 520));
  const markCell = Math.floor(((markW || (phone ? fitW : 520)) - 8 * (markCols - 1)) / markCols);
  // (a button that only opens the places one at a time saves nothing: it does not wait for the pictures)
  const opens = (v) => group && !!q.verdicts && q.verdicts[v] === 'open_one_by_one';
  const hold = saving || checking;                    // nothing can be pressed while it is being saved, or before the list has said it is still open
  // On a phone the sizes and the last row are pinned and the other answers stand under the picture; where the letters are so large that
  // the pinned part would cover the question, nothing but the last row is pinned.
  const sizeKey = `${q.group_id}|${win.width}x${win.height}`;
  const stacked = stackFor === sizeKey;
  const free = freeFor === sizeKey;
  // (what goes to the architect, or comes from there, is not read off this picture: it does not wait for it)
  const sizeButton = (c) => (
    <AnswerButton key={c.value} small={!c.size} text={c.text} note={c.note} minHeight={c.size ? 84 : 56} selected={q.picked === c.value}
                  onHeight={c.size && !stacked ? (h) => { if (h > 118) setStackFor(sizeKey); } : undefined}
                  busy={saving && savingKey === c.value} disabled={hold || (c.value === ANOTHER || c.value === 'architect' ? !settled : blind)}
                  onPress={() => (c.value === ANOTHER ? setGiving(q.group_id) : answer(c.value))} />);
  const sizeRow = (row) => <View key={`row:${row[0].value}`} style={styles.pairRow}>{row.map(sizeButton)}</View>;
  const sizeAnswers = sizeQ ? sizeRows(q, stacked).filter((r) => r[0].value !== 'not_sure') : [];
  const sizesOnly = sizeAnswers.filter((r) => r[0].pinned), others = sizeAnswers.filter((r) => !r[0].pinned);
  const notSureWords = sizeQ ? q.choices.find((c) => c.value === 'not_sure').text : yesNo ? q.buttons.not_sure : '';
  // the way back, the way past and the way out of doubt: under every question's answers
  const lastRow = (
    <View style={styles.pairRow}>
      {phone ? (
        <AnswerButton small tight text="Go back one question" disabled={saving || !prevThere} onPress={goBack} grow={1.3} />
      ) : null}
      <AnswerButton small tight={phone} text={SKIP} onPress={skip} />
      <AnswerButton small tight={phone} text={notSureWords} selected={sizeQ ? q.picked === 'not_sure' : q.answer === 'not_sure'} busy={saving && savingKey === 'not_sure'}
                    disabled={hold || !settled} onPress={() => answer('not_sure')} grow={phone ? 0.9 : 1} />
    </View>);
  const pickButtons = typeQ ? typeButtons(q).map((b) => (
    <View key={b.value} style={styles.pairRow}>
      <AnswerButton small={phone} text={b.text} selected={b.selected} offered={b.selected && !b.saved} note={b.selected && !b.saved ? 'The drawings point to this one' : undefined} busy={saving && savingKey === b.value}
                    disabled={saving || blind} onPress={() => answer(b.value)} />
    </View>)) : null;
  // too many or too long for the row at the bottom of a phone: these stand under the picture (pickBlock)
  const under = phone && (thick || (typeQ && low));
  const answerRow = sizeQ ? (
    <View style={styles.answers}>
      {!phone ? sizeAnswers.map(sizeRow) : free ? null : (
        <View style={styles.answers} onLayout={(e) => { const h = e.nativeEvent.layout.height; if (h > win.height * 0.24 || win.height - h < 490) setFreeFor(sizeKey); }}>
          {sizesOnly.map(sizeRow)}
        </View>)}
      {lastRow}
    </View>) : picks ? (
    <View style={styles.answers}>
      <Text style={[styles.label, styles.markAsk, text]} accessibilityRole="header">{WHICH_MARK}</Text>
      <ScrollView style={{ maxHeight: Math.round(win.height * 0.4) }} contentContainerStyle={styles.markRow} nestedScrollEnabled
                  onLayout={(e) => setMarkW(Math.floor(e.nativeEvent.layout.width))}>
        {q.marks.map((m) => (
          <View key={m} style={{ width: markCell }}>
            <AnswerButton text={m} name={`It is ${m}`} fill busy={saving && savingKey === markValue(m)}
                          disabled={saving || blind} onPress={() => answer(markValue(m))} />
          </View>))}
      </ScrollView>
      <AnswerButton small text={NO_MARK_THERE} fill disabled={saving} onPress={() => setMarkFor('')} />
    </View>) : (
    <View style={styles.answers}>
      {under ? null : pickButtons}
      <View style={styles.pairRow}>
        {typeQ ? null : !allSeen ? (unseen >= 0
          ? <PlanButton big variant="primary" title={`Next plan (${lookedWords(q, plansSeen.current)})`} disabled={saving || checking} onPress={() => setPlanAt({ key: pictureKey(q), n: unseen })} style={[styles.nextPlan, { minHeight: low ? 60 : phone ? 84 : 76 }]} />
          : <AnswerButton text={q.buttons.yes} note={lookedWords(q, plansSeen.current)} minHeight={low ? 60 : phone ? 84 : 76} disabled />)
          : <AnswerButton text={q.buttons.yes} minHeight={low ? 60 : phone ? 84 : 76} selected={q.answer === 'yes'} busy={saving && savingKey === 'yes'}
                      disabled={hold || (opens('yes') ? !settled : blind)} onPress={() => answer(q.marks ? 'which_mark' : 'yes')} />}
        <AnswerButton text={q.buttons.no} small={typeQ && phone} minHeight={typeQ && phone ? 48 : low ? 60 : phone ? 84 : 76} selected={q.answer === 'no'} busy={saving && savingKey === 'no'}
                      disabled={hold || (opens('no') ? !settled : blind)} onPress={() => answer('no')} />
      </View>
      {lastRow}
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
  const alsoKey = q ? q.id || q.group_id : '';      // a size question has no id of its own: its list never stays open on the next one
  const alsoBlock = q && q.also_line && (opened || !counted) ? (
    <View ref={alsoRef} collapsable={false}>
      <PlanButton variant="plain" title={sizeQ && alsoFor === alsoKey ? 'Hide the places' : q.also_line} disabled={hold} onPress={() => setAlsoFor(alsoFor === alsoKey ? '' : alsoKey)} />
      {alsoFor === alsoKey ? (q.also_notes || []).map((nt) => (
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
  // a phone: the answers of a size question that are not pinned
  const sizeRest = phone && sizeQ ? (
    <View style={[styles.answers, styles.afterPic]}>
      {free ? sizesOnly.map(sizeRow) : null}
      <View style={styles.answers} onLayout={(e) => { const h = Math.round(e.nativeEvent.layout.height); if (h && Math.abs(h - restH) > 2) setRestH(h); }}>
        {others.map(sizeRow)}
      </View>
    </View>) : null;
  const sizeOnPhone = phone && sizeQ;   // its other places are listed under the picture, so the picture gets the room
  const helpWords = noPic ? NO_PICTURE_HELP : q.help;
  // what is read first, over everything else of the page
  const helpTop = helpOpen ? (
    <View style={[styles.helpBox, { backgroundColor: colors.glass.backgroundHover, borderColor: colors.glass.border }]}>
      <Text style={[phone ? styles.helpPhone : styles.body2, text]}>{helpWords}</Text>
      <PlanButton title="Hide the help" onPress={toggleHelp} />
    </View>) : null;
  // the question's words (and what else the page says about it)
  const words = (
    <View onLayout={phone ? (e) => { const h = Math.round(e.nativeEvent.layout.height); if (h && Math.abs(h - askH) > 2) setAskH(h); } : undefined}>
      {phone ? helpTop : null}
      {sizeQ ? <WaitingWords q={q} /> : null}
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
      {phone && (deck || sizeQ) ? null : notesBlock}
      {q.callout ? <Text style={[styles.body2, text, styles.callout]}>{q.callout}</Text> : null}
      {wall ? takenOut(q.taken_out) : null}
      {phone && answeredNote ? <Text style={[styles.small, sub]}>{answeredNote}</Text> : null}
    </View>);

  const extras = (
    <View style={styles.extras}>
      {unknown ? <PlanButton title="See what is saved" disabled={saving} onPress={checkSaved} />
        : changing ? <PlanButton title="Keep this answer" disabled={saving} onPress={keepAnswer} /> : null}
      {withArchitect(q) ? <ArchitectLine line={q.architect_line} asked={!q.mine} /> : null}
      {sizeOnPhone ? notesBlock : null}
      {q.stale ? <Text style={[styles.small, sub]}>The drawings were read again and these walls changed since the last answer, so you are asked again.</Text> : null}
      {q.finishes ? <Text style={[styles.small, sub]}>{q.finishes} {SAVE_NOTE}</Text> : <Text style={[styles.small, sub]}>{SAVE_NOTE}</Text>}
      {unsure && !sizeQ ? <Text style={[styles.small, sub]}>"Not sure" leaves that count unconfirmed. It is asked again later.</Text> : null}
      {withArchitect(q) ? <Text style={[styles.small, sub]}>"No answer yet" leaves the question with the architect.</Text>
        : sizeQ ? <Text style={[styles.small, sub]}>{`"Not sure": ${SIZE_NOT_SURE.charAt(0).toLowerCase()}${SIZE_NOT_SURE.slice(1).replace('doors', /^window/i.test(q.question) ? 'windows' : 'doors')}`}</Text> : null}
      {answeredSizes(chosen).length ? <View style={styles.chosen}><AnsweredSizes data={chosen} onOpen={openSize} disabled={saving} /></View> : null}
      <ReadByApp summary={data.summary} sub={sub} colors={colors} />
    </View>);

  // ── the deck-height choices (a height is picked, not yes or no) ───────────
  // A SLAB QUESTION (one figure to confirm, or an ask for the thickness): the answers come first, right under the picture, the
  // sheets it was read from after them (structural first), and the long reasons behind "Why is the app asking?".
  const whyText = q.slab_ask ? q.why : q.read_note && !counted ? q.read_note : '';
  const pics = (slabQ && q.pictures) || [];
  // the answer that is saved now has a tick on its button (going back to a question shows what was tapped)
  const tick = (on) => (on ? { selected: true, icon: (c) => <Check size={20} color={c} strokeWidth={3} /> } : null);
  const isPicked = (o) => q.answer === 'yes' && q.picked_option === o.id;
  // the last choice on every slab question: any thickness
  const anotherButton = deck && q.other ? (
    <View><PlanButton big variant="tonal" title={q.other.label} {...tick(q.answer === 'yes' && !q.picked_option)} disabled={saving || blind} onPress={() => setPicking(q.id)} />{said('other')}</View>) : null;
  // one question that stands for several floors can always be taken apart
  const splitButton = deck && q.split ? (
    <View><PlanButton big variant="plain" title={q.split.label} busy={saving && savingKey === 'split'} disabled={hold || !settled} onPress={() => answer('split')} />{said('split')}</View>) : null;
  const picker = withArchitect(q) ? (
    <OtherSizePicker visible={giving === q.group_id} name={q.name || ''} about={q.about || ''} saving={saving} onClose={() => setGiving('')}
                     onUse={(given) => { setGiving(''); answer(asPrinted(q, given)); }} />) : deck && q.other ? (
    <ThicknessPicker visible={picking === q.id} floor={q.floor ? `${q.floor[0].toUpperCase()}${q.floor.slice(1)}` : ''}
                     floorToFloorIn={q.other.floor_to_floor_in} heights={q.other.heights}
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

  // the way on that leaves that answer (else only another answer, or "Skip this one", led on): the change is given up, so the end does
  // not say it is missing
  const leaveIt = () => {
    if (tooSoon()) return;
    const key = pictureKey(q);
    sending.current += 1;
    visit.want.delete(key);
    if (q.answer === 'not_sure') visit.seen.set(key, q.answer);
    setNoteFor('');
    place(data, index + 1);
  };
  const leaveButton = refusedOver ? (
    <View style={styles.leave}>
      {phone ? null : <Notice tone="error" style={styles.noticeFlow}>{myNote}</Notice>}
      <PlanButton big variant="primary" title="Leave it as it is" disabled={saving} onPress={leaveIt} />
    </View>) : null;

  const proposalBlock = slabQ ? (
    <View style={styles.buttons}>
      {q.one_figure ? (
        <View style={styles.buttons}>
          {q.options.filter((o) => o.proposed).map((o) => (
            <View key={o.id} style={styles.optionBox}>
              {q.earlier_option === o.id && !q.changed ? <Text style={[styles.small, styles.earlier, sub]}>An earlier answer.</Text> : null}
              <PlanButton big variant="primary" title={o.label} {...tick(isPicked(o))} busy={saving && savingKey === o.id} disabled={saving || blind} onPress={() => answer(o.id)} />
              {said(o.id)}
            </View>))}
          {q.options.filter((o) => o.keep).map((o) => (
            <View key={o.id}>
              <PlanButton big variant="tonal" title={o.label} {...tick(isPicked(o))} busy={saving && savingKey === o.id} disabled={saving || blind} onPress={() => answer(o.id)} />
              {said(o.id)}
            </View>))}
          {q.buttons.no ? <PlanButton big variant="tonal" title={q.buttons.no} busy={saving && savingKey === 'not_sure'} disabled={saving || blind} onPress={() => answer('not_sure')} /> : null}
          {q.buttons.no ? said('not_sure') : null}
          {withSkip(<PlanButton big variant={phone ? 'plain' : 'tonal'} title={q.buttons.not_sure} {...tick(q.tapped === 'not_sure')} busy={saving && savingKey === 'unsure'} disabled={hold || !settled} onPress={() => answer('unsure')} />, 'unsure')}
          {q.options.filter((o) => !o.proposed && !o.keep).map((o) => (
            <View key={o.id} style={styles.optionBox}>
              <PlanButton big variant="tonal" title={`It is ${o.label}`} {...tick(isPicked(o))} busy={saving && savingKey === o.id} disabled={saving || blind} onPress={() => answer(o.id)} />
              {said(o.id)}
              {o.detail ? <Text style={[styles.small, sub]}>{o.detail}</Text> : null}
            </View>))}
          {anotherButton}
          {splitButton}
        </View>) : (
        <View style={styles.buttons}>
          {q.options.map((o) => (
            <View key={o.id} style={styles.optionBox}>
              {q.earlier_option === o.id ? <Text style={[styles.small, styles.earlier, sub]}>An earlier answer.</Text> : null}
              <PlanButton big variant="primary" title={o.label} {...tick(isPicked(o))} busy={saving && savingKey === o.id} disabled={saving || blind} onPress={() => answer(o.id)} />
              {said(o.id)}
              {o.detail ? <Text style={[styles.small, sub]}>{o.detail}</Text> : null}
            </View>))}
          {anotherButton}
          {splitButton}
          {withSkip(<PlanButton big variant="tonal" title={q.buttons.not_sure} {...tick(q.tapped === 'not_sure')} busy={saving && savingKey === 'not_sure'} disabled={hold || !settled} onPress={() => answer(q.answer === 'yes' ? 'unsure' : 'not_sure')} />, 'unsure', 'not_sure')}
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
            <PlanButton variant="plain" title={`See it on sheet ${sheetWords(p)}`} disabled={hold} onPress={() => showPic(p, key)} />
            {slab.option === key ? (
              <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>
                <ZoomPicture uri={slab.uri} state={slab.state} onRetry={() => showPic(p, key)} width={slab.width || 0} height={slab.height || 0}
                             startZoom={1} bigName="Make the picture bigger"
                             label={`Sheet ${sheetWords(p)}. ${slab.boxed === false ? 'Look for the slab thickness note.' : 'The yellow box is the printed note.'}`} />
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

  // ── a choice that is PICKED (a type for a thickness, a wall for a tag): what other floors' tags say of the same place, then, on
  // a phone, the choices under the picture: their words are the legend's own, too long to stand in the row at the bottom ──
  const pickWhy = thick ? (q.evidence || []).map((e, i) => <Text key={`ev${i}`} style={[styles.body2, text]}>{e}</Text>) : null;
  const pickBlock = under ? (
    <View style={styles.answers}>
      {pickWhy}
      {pickButtons}
      <AnswerButton small fill text={q.buttons.no} selected={q.answer === 'no'} busy={saving && savingKey === 'no'} disabled={saving || blind} onPress={() => answer('no')} />
    </View>) : null;

  // ── after a No: tap the place that is wrong, and say what is wrong there ──
  const pickedAt = at >= 0 ? marked[at] : null;
  const tapWordsBlock = tapWalls && marked.length && phone ? (
    <View key="marked" onLayout={(e) => { const h = Math.round(e.nativeEvent.layout.height); if (h && Math.abs(h - tapH) > 2) setTapH(h); }}>
      <Text style={[styles.questionPhone, text]} accessibilityLiveRegion="polite">{markWords(marked, at, image, tapFloors)}</Text>
      <Text style={[styles.helpPhone, sub]}>{tapWords(marked.length)}</Text>
    </View>) : following ? (
    <View key="unmarked" onLayout={phone ? (e) => { const h = Math.round(e.nativeEvent.layout.height); if (h && Math.abs(h - tapH) > 2) setTapH(h); } : undefined}>
      <Text style={[phone ? styles.questionPhone : styles.question, text]}>{follow.card ? CARD_TAP_TITLE : follow.floor ? q.tap_title || TAG_TAP_TITLE : TAP_TITLE}</Text>
      <Text style={[phone ? styles.helpPhone : styles.body2, sub]}>{follow.card ? CARD_TAP_HELP : follow.floor ? q.tap_help || tagTapHelp(q) : TAP_HELP}</Text>
      <Text style={[styles.where, phone && styles.wherePhone, text]}>{tapWords(marked.length)}</Text>
      {pickedAt ? <Text style={[styles.question, text]} accessibilityLiveRegion="polite">{markWords(marked, at, image, tapFloors)}</Text> : null}
    </View>) : null;
  // the two answers about the mark, the same in every way; then, where a finger covers several lines, one button for each
  const markButtons = pickedAt ? (
    <View style={styles.answers}>
      <View style={styles.pairRow}>
        <AnswerButton text={SAYS_MISSING} small minHeight={phone ? 64 : 76} offered selected={pickedAt.says === 'missing'} disabled={saving} onPress={() => setMarks((t) => withPick(t, at, 'missing', image))} />
        <AnswerButton text={SAYS_NOT_WALL} small minHeight={phone ? 64 : 76} offered selected={pickedAt.says === 'not_wall'} disabled={saving} onPress={() => setMarks((t) => withPick(t, at, 'not_wall', image))} />
      </View>
      {several ? (
        <ScrollView horizontal={phone} style={styles.lineRow} contentContainerStyle={[styles.lineChips, phone ? null : styles.lineWrap]} showsHorizontalScrollIndicator={false}>
          {hits.map((w, k) => (
            <View key={w.key} style={phone ? styles.lineBtn : styles.lineWide}>
              <AnswerButton fill small offered minHeight={52} text={`${'ABCDEFGHIJKLMNOPQRSTUVWXYZ'[k]}: ${lineWords(w)}`} selected={pickedAt.wall === w.key} disabled={saving}
                            onPress={() => setMarks((t) => withLine(t, at, w.key))} />
            </View>))}
        </ScrollView>) : null}
    </View>) : null;
  const undone = !tapWalls ? -1 : follow.card ? cardUndone(q, follow.marks) : follow.taps.some((t) => !markDone(t)) ? 0 : -1;
  const elsewhere = undone >= 0 && follow.card && undone !== planN;       // a mark on another plan is not finished: the button goes there
  const saveTap = follow && follow.card ? (elsewhere ? `Finish the mark on ${q.plans[undone].sheet}` : cardSaveWords(q, follow.marks, planN))
    : follow && follow.taps.length ? (tapWalls ? 'Save and go on' : 'Send these places and go on') : 'Go on';
  const tapButtons = following ? (<View style={styles.answers}>{markButtons}
    <View style={phone ? styles.pairRow : styles.buttons}>
      {phone && follow.card ? <AnswerButton small text="Go back" onPress={() => finishFollow(false)} />
        : phone ? <AnswerButton small text={follow.floor ? SKIP : 'Skip'} onPress={() => (follow.floor ? skip() : finishFollow(false))} /> : null}
      <PlanButton big variant="primary" title={saveTap} busy={saving} disabled={undone >= 0 && !elsewhere}
                  onPress={() => finishFollow(true)} style={phone ? styles.sendBtn : null} />
      {phone ? null : follow.floor ? <PlanButton big variant="plain" title={SKIP} onPress={skip} />
        : follow.card ? <PlanButton big variant="plain" title="Go back to the question" onPress={() => finishFollow(false)} />
          : <PlanButton big variant="plain" title="Skip" onPress={() => finishFollow(false)} />}
    </View></View>) : null;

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
          {low && !changing ? <View style={[styles.grow, styles.lowBar]}><Bar share={share} colors={colors} thin /></View> : null}
          {low ? soFar : null}
          {following ? <View style={styles.topBack} /> : (
            <Pressable onPress={toggleHelp}
                       accessibilityRole="button" accessibilityLabel="How do I decide? Show or hide the help" accessibilityState={{ expanded: helpOpen }}
                       style={[styles.topBack, styles.topHelp, helpOpen && { backgroundColor: withAlpha(colors.primary, 0.22) }]}>
              <CircleHelp size={24} color={text.color} strokeWidth={2.2} />
              <Text style={[styles.label, text]}>Help</Text>
            </Pressable>)}
        </View>
        {low ? null : (
          <View style={styles.topRow2}>
            {saved && saved.text.length > SHORT_LINE ? null : <View style={styles.grow}>{changing ? null : <Bar share={share} colors={colors} thin />}</View>}
            {soFar}
          </View>)}
      </View>);
    const pic = following && !follow.card ? (
      <TapPicture zoom={follow.floor ? 6 : wholePlan ? 2 : 0} ring={image.ring} uri={image.uri} width={image.width} height={image.height} taps={follow.taps} lines={drawnLines}
        maxHeight={low ? picHeight : Math.round(Math.max(win.height * 0.28, vp - (tapWalls ? tapH + (wholePlan ? 60 : 0) + 30 : 190 + 2 * PAD)))} fitWidth={fitW}
        label={follow.floor ? (q.tap_title ? `The plan. ${q.tap_title}.` : 'The floor. Tap each tag with no circle.') : 'The drawing. Tap the place that is wrong.'}
        onTap={(t, near) => setFollow((f) => (f ? { ...f, taps: toggleTap(f.taps, t, near) } : f))} />) : captioned;
    const below = following ? null : (
      <View>
        {sizeRest}
        {leaveButton}{deckBlock}{proposalBlock}{pickBlock}
        {(deck || thick) && !noPic && !helpOpen ? <Text style={[styles.helpPhone, sub]}>{q.help}</Text> : null}
        {extras}
        {notCounted}
      </View>);
    const answerBar = (
      <View onLayout={(e) => setDockH(Math.round(e.nativeEvent.layout.height))} style={[styles.dock, low && styles.lowDock, { backgroundColor: colors.glass.background, borderTopColor: colors.glass.border }]}>
        {myNote ? <Notice tone="error" style={styles.noticeDock}>{myNote}</Notice> : null}
        {following ? tapButtons : thick ? lastRow : yesNo ? answerRow : (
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
                {below}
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
              <View onLayout={(e) => { const h = Math.round(e.nativeEvent.layout.height); if (Math.abs(h - staleH) > 2) setStaleH(h); }}>{stale}</View>
              {/* (a key each: on the web a box that did not ask for its size when it came up is never told it) */}
              {following ? (
                <View key="places">
                  {pic}
                  <View style={styles.afterPic}>{tapWordsBlock}</View>
                </View>
              ) : (
                <View ref={phoneBody} collapsable={false}>
                  {words}
                  <View style={styles.picGap} onLayout={(e) => { const l = e.nativeEvent.layout; picFoot.current = Math.round(l.y + l.height) + 12; }}>{pic}</View>
                  {below}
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
    const tapPic = follow.card ? pictureCard : (
      <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>
        <TapPicture zoom={follow.floor ? (phone ? 6 : 3) : wholePlan ? 2 : 0} ring={image.ring} uri={image.uri} width={image.width} height={image.height} taps={follow.taps} lines={drawnLines} maxHeight={picHeight}
          label={follow.floor ? (q.tap_title ? `The plan. ${q.tap_title}.` : 'The floor. Tap each tag with no circle.') : 'The drawing. Tap the place that is wrong.'}
          onTap={(t, near) => setFollow((f) => (f ? { ...f, taps: toggleTap(f.taps, t, near) } : f))} />
      </GlassCard>);
    const tapping = (<View>{tapWordsBlock}{tapButtons}{myNote ? <Notice tone="error" style={styles.noticeFlow}>{myNote}</Notice> : null}</View>);
    return wrap(
      <View>
        <Text style={[styles.step, text]}>{heading}{follow.floor || follow.card ? '' : '  ·  No. Thank you. Your No is saved.'}</Text>
        {side ? (
          <View style={styles.sideBySide}><View style={styles.sidePic}>{tapPic}</View><View style={styles.sideAsk}>{tapping}</View></View>
        ) : (<View>{tapPic}{tapping}</View>)}
      </View>);
  }
  const asking = (
    <View>
      {words}
      {sizeQ || helpOpen ? null : <Text style={[styles.body2, sub]}>{helpWords}</Text>}
      {myNote && !onTop && !pressed && !refusedOver ? <Notice tone="error" style={styles.noticeFlow}>{myNote}</Notice> : null}
      {pickWhy}
      {yesNo ? <View style={styles.buttons}>{answerRow}</View> : <View>{leaveButton}{deckBlock}{proposalBlock}</View>}
      {picker}
      {answeredNote && !wall ? <Text style={[styles.small, sub]}>{answeredNote}</Text> : null}
      {wall && answeredNote ? <Text style={[styles.small, sub]}>{answeredNote}</Text> : null}
      {sizeQ && !helpOpen ? <Text style={[styles.body2, sub]}>{helpWords}</Text> : null}
      {extras}
      {index > 0 ? (
        <PlanButton variant="plain" title="Go back one question" disabled={saving} onPress={goBack} />
      ) : null}
    </View>);
  return wrap(
    <View>
      {onTop ? <Notice tone="error" style={styles.noticeTop}>{myNote}</Notice> : null}
      <View style={styles.stepRow}>
        <Text style={[styles.step, text]}>{heading}{answeredWords ? `  ·  ${answeredWords}` : ''}</Text>
        {saved ? (
          <View style={styles.savedRow} accessibilityLiveRegion="polite">
            {saved.skipped ? null : <Check size={22} color={colors.status.success} strokeWidth={3} />}
            <Text style={[styles.body2, styles.savedText, saved.skipped ? sub : text]}>{saved.text}</Text>
          </View>) : savingWords ? <Text accessibilityLiveRegion="polite" style={[styles.body2, sub]}>{savingWords}</Text> : null}
        <Pressable onPress={toggleHelp} accessibilityRole="button" accessibilityLabel="How do I decide? Show or hide the help"
                   accessibilityState={{ expanded: helpOpen }} style={[styles.topHelp, styles.helpWide, helpOpen && { backgroundColor: withAlpha(colors.primary, 0.22) }]}>
          <CircleHelp size={24} color={text.color} strokeWidth={2.2} />
          <Text style={[styles.label, text]}>Help</Text>
        </Pressable>
      </View>
      {changing ? null : <Bar share={share} colors={colors} />}
      {helpTop}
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
                         floorToFloorIn={row.other.floor_to_floor_in}
                         prefill={row.other.prefill} note={row.other.note} saving={saving} onClose={() => setPicking('')}
                         onUse={(choice) => { setPicking(''); onUse(row, choice); }} />) : null}
    </GlassCard>);
}

const styles = StyleSheet.create({
  markRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 8 },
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
  questionSide: { fontSize: 26, lineHeight: 32, fontWeight: '800', letterSpacing: -0.3 },
  stepRow: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', columnGap: spacing.lg },
  questionPhone: { fontSize: 22, lineHeight: 28, fontWeight: '800', letterSpacing: -0.2 },
  where: { fontSize: 20, lineHeight: 26, fontWeight: '600', marginBottom: spacing.sm },
  whereRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, marginTop: 2 },
  planRow: { flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 6 },
  planName: { textAlign: 'center' },
  nextPlan: { flexGrow: 1, flexBasis: 0, paddingHorizontal: 8 },
  lineRow: { flexGrow: 0 },
  lineChips: { gap: 8 },
  lineBtn: { width: 160 },       // two beside each other on the narrowest phone, and the edge of a third
  lineWide: { width: '100%' },
  lineWrap: { flexDirection: 'row', flexWrap: 'wrap' },
  planRowPhone: { justifyContent: 'space-between', marginBottom: 2 },
  zoomBtn: { minHeight: 48, borderRadius: 14, borderWidth: 1.5, paddingHorizontal: 10, paddingVertical: 4, flexDirection: 'row', alignItems: 'center', gap: 6 },
  caption: { marginTop: 4 },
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
  chosen: { marginVertical: spacing.md },
  extras: { gap: spacing.sm, marginTop: spacing.md },
  groupGrid: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'flex-start', gap: 8 },
  groupCell: { marginBottom: 6 },
  groupCap: { fontSize: 16, lineHeight: 22, fontWeight: '700', marginTop: 2 },
  leave: { gap: spacing.sm, marginTop: spacing.sm },
  // answers
  answers: { gap: spacing.sm },
  pairRow: { flexDirection: 'row', gap: spacing.sm },
  ans: { flexBasis: 0, borderRadius: 16, paddingHorizontal: 10, paddingVertical: 8, alignItems: 'center', justifyContent: 'center' },
  ansTight: { paddingHorizontal: 5, paddingVertical: 4 },      // three small buttons in one row of a narrow phone
  ansFill: { flexBasis: 'auto', width: '100%' },
  markAsk: { marginBottom: 8 },
  ansRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6 },
  btnWord: { fontWeight: '800', textAlign: 'center' },
  btnRest: { fontSize: 17, lineHeight: 22, fontWeight: '600', textAlign: 'center', flexShrink: 1 },
  btnNote: { fontSize: 16, lineHeight: 20, textAlign: 'center' },
  btnHead: { fontSize: 26, lineHeight: 30, fontWeight: '800' },
  sendBtn: { flexGrow: 2, flexBasis: 0, minHeight: 56 },
  // the phone's frame
  topBar: { paddingHorizontal: PAD, paddingTop: 4, paddingBottom: spacing.sm, gap: 6 },
  topRow: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' },
  topBack: { minHeight: 48, minWidth: 48, flexDirection: 'row', alignItems: 'center', gap: 4, paddingRight: 8 },
  topHelp: { paddingHorizontal: 10, borderRadius: 14 },
  topStep: { fontSize: 20, lineHeight: 26, fontWeight: '800', textAlign: 'center', flexShrink: 1, minWidth: 120 },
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
  helpBox: { borderWidth: 1.5, borderRadius: 14, padding: spacing.md, gap: spacing.sm, marginBottom: spacing.md },
  helpWide: { minHeight: 48, flexDirection: 'row', alignItems: 'center', gap: 6, marginLeft: 'auto' },
  savedRow: { flexDirection: 'row', alignItems: 'center', gap: 4, flexShrink: 1 },
  savedText: { fontWeight: '700', flexShrink: 1 },
  noticeText: { flex: 1, fontSize: 17, lineHeight: 24, fontWeight: '700' },
});
