import React, { useCallback, useDeferredValue, useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react';
import {
  View, StyleSheet, ScrollView, Pressable, ActivityIndicator, Platform, BackHandler, useWindowDimensions,
} from 'react-native';
import Text from '../../../src/components/PlanText';
import { useRouter, useLocalSearchParams, useFocusEffect } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import * as FileSystem from 'expo-file-system/legacy';
import * as Sharing from 'expo-sharing';
import {
  ArrowLeft, FileSpreadsheet, FileText, Box, AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, ChevronUp, CloudOff, Download, FileWarning, Files, PencilRuler, RefreshCw,
} from 'lucide-react-native';
import AnimatedBackground from '../../../src/components/AnimatedBackground';
import { GlassCard } from '../../../src/components/GlassCard';
import ConfirmDialog from '../../../src/components/ConfirmDialog';
import { SoftBox } from '../../../src/components/SoftPanel';
import {
  PlanButton, StatusPill, Segmented, SectionHeading, IconTile, useWash,
} from '../../../src/components/PlanUI';
import HeaderBrand from '../../../src/components/HeaderBrand';
import { useCornerInset, useWordBackRoom } from '../../../src/components/CornerInset';
import ModelViewer from '../../../src/components/ModelViewer';
import { sayPageIsUp } from '../../../src/utils/buildingInApp';
import { dropStage, warmBuilding } from '../../../src/components/modelViewerWarm';
import { learnFloors } from '../../../src/components/modelViewerWords';
import { lookEvery, oneQuestion } from '../../../src/utils/lookEvery';
import { backOr } from '../../../src/utils/goBack';
import { useBackStep } from '../../../src/hooks/useBackStep';
import PlanQuestionsBanner from '../../../src/components/PlanQuestionsBanner';
import BetaLine from '../../../src/components/BetaLine';
import ScanNotice from '../../../src/components/ScanNotice';
import { LABELS, downloadName } from '../../../src/utils/planWords';
import DrawingsDisagree from '../../../src/components/DrawingsDisagree';
import SleeveDrawing, { SleeveAsk } from '../../../src/components/SleeveDrawing';
import TakeoffPick from '../../../src/components/TakeoffPick';
import ClashSpot from '../../../src/components/ClashSpot';
import ZoomPicture from '../../../src/components/ZoomPicture';
import { AnswerBox, AnswerProgress, HatchBox, SaidStrip, ToldLine } from '../../../src/components/ProblemAnswers';
import useProblemAnswers from '../../../src/hooks/useProblemAnswers';
import { USUAL_LINE, apartUsual, usualWords } from '../../../src/utils/usuallyFine';
import { CHOICES, answeredItems, isAnswered, keepSpot, nextAfter, openItems, openOrder, saidLine, spotOf, tally, toCheckWords, toldTogether } from '../../../src/utils/problemAnswers';
import { afterWords, hatchFor, normalizeHatch } from '../../../src/utils/hatchQuestions';
import ReadingProgress from '../../../src/components/ReadingProgress';
import DrawingsAddressLine from '../../../src/components/DrawingsAddressLine';
import useSetRun from '../../../src/hooks/useSetRun';
import { partWhen } from '../../../src/utils/readingProgress';
import { DrawingsChanged, DrawingFileState } from '../../../src/components/DrawingFiles';
import { notInNumbers, needsLooking, namesSaid, anyReading, changedSentence } from '../../../src/utils/drawingFiles';
import { useToast } from '../../../src/components/Toast';
import apiClient, { getToken, planToolsAPI, projectsAPI } from '../../../src/utils/api';
import { useAuth } from '../../../src/context/AuthContext';
import { useTheme } from '../../../src/context/ThemeContext';
import { useIsDesktop } from '../../../src/hooks/useIsDesktop';
import { useAfterFirstPaint } from '../../../src/hooks/useAfterFirstPaint';
import { useNetworkStatus } from '../../../src/hooks/useNetworkStatus';
import { spacing } from '../../../src/styles/theme';
import { LONGEST_WORD, typedName, wordColumn } from '../../../src/styles/wordWidth';
import {
  PREPARING, canUsePlanTools, canRunPlanReading, normalizeModel, normalizeClash, classifyFailure,
  clashStatusLabel, pictureWords, placeStatusLabel, problemsMeaning, filterClash, emptyClashLine, neverCompared, noRecord, clashTracks, levelLabel, sortLevels, plainPart, describePlanReading,
  coverageFor, limitsFor, styleNotesFor, unreadFor, unreadWords, openPlaces, floorsFor, floorSummaryFor, floorGroupsFor, summaryFor, runOutcome, runHeading, updateButton, runConfirm, jobLabel,
  downloadErrorText, trackLabel, CLASH_STATUS, readingHero, clashReasonRows,
  setOptions, defaultSet, NOT_YET, settlePart, loadOf, startPart, officeText, downloadsWhy as downloadsWhyWords,
  quantitiesCard, modelCard, problemsCard, meetsLine, whereWords, placeWords, disagreeLine, floorsLine, floorCount, itemDetails, groupByFloor, pageGroups, firstPlaces, everyPlace, placesTap, comparedFor, nothingFoundLine,
  plain, marginLine, shortDate,
} from '../../../src/utils/planTools';
import { lastKey, readLast, peekLast, keepLast, dropLast, showLast, showAgain, showFresh, showFailed, freshLine } from '../../../src/utils/lastKnown';
import { cacheProject } from '../../../src/utils/projectCache';
import { spotAhead, answersSent, answersWaiting, answersIn } from '../../../src/utils/questionsAhead';
import { readingSeen, readingRunning } from '../../../src/utils/readingWatch';
import { useReadingWatch } from '../../../src/hooks/useReadingWatch';
import { useCover } from '../../../src/hooks/useCover';
import Only from '../../../src/components/Only';
import { useTapFirst } from '../../../src/hooks/useTapFirst';
import { fileNameOf, sleeveCard, wantedSet } from '../../../src/utils/sleeveDrawing';
import { easternToday } from '../../../src/utils/dates';

// Project -> Takeoff & Model, for somebody who has never used an app. The job's name
// comes first. Then ONE next step in a big box (read the drawings / how far the
// reading is / try again / "drawings read on Dec 15"), then three calm cards
// (Quantities, 3D building, Problems to check), each with its own plain status.
// The words and the rules are in src/utils/planTools.js: every reason the server
// gives is turned into a plain sentence there, and the server's own text stays
// behind a "More detail" tap. Each card fills in on its own: nothing waits for the
// 3D library (fetched quietly once the page has settled) or the model file, which loads only when the 3D card is opened.
// Every word is 16 points or more, every tap 48 or more, in light and in dark.

const PAGE = 30;
const FIRST_ROWS = 6;

// ── one part's fetch: loading | ok | unavailable | forbidden | offline | failed ─
// `keep` (optional) = { key, shape, ok }: the answer is kept on this device under `key` and shown at once on the next visit,
// marked with its date until the server has answered (src/utils/lastKnown.js). `shape` turns the server's answer into
// what the screen reads; `ok(raw)` false = this answer is only true right now (a reading in progress), so it is not kept.
const asIs = (x) => x;
const MISSES = 3;                   // looks in a row that may fail before the screen says so
function usePart(load, online, keep) {
  const [part, setPart] = useState({ loadState: 'loading', data: null });
  const loadRef = useRef(load);
  loadRef.current = load;
  const keepRef = useRef(keep);
  keepRef.current = keep;
  // Where the device can answer at once (the web) the last visit is in the very first drawing, not in a second one.
  const { key: keyNow = null, shape: shapeNow = asIs } = keep || {};
  const peeked = useMemo(() => showLast(null, peekLast(keyNow), shapeNow), [keyNow, shapeNow]);
  const peekedRef = useRef(peeked);
  peekedRef.current = peeked;
  const seq = useRef(0);
  // `after` (optional): ask again, once this has settled. Until the new answer is here the screen says it is being checked.
  // `quiet`: a look by itself, while the page is open. One that fails now and then changes nothing on the screen.
  const misses = useRef(0);
  const [run] = useState(() => oneQuestion(async ({ after = null, quiet = false } = {}) => {
    const n = (seq.current += 1);
    if (after) {
      setPart(showAgain);
      await after;
      if (n !== seq.current) return;
    }
    // A refresh of a REAL answer already showing keeps showing it (no flicker every poll). An "ok" with nothing in it
    // is not an answer: it goes back to loading.
    if (!quiet) setPart(startPart);
    if (peekedRef.current) setPart((p) => (p.data == null ? peekedRef.current : p));
    const { key = null, shape = asIs, ok = null } = keepRef.current || {};
    let answered = false;
    const last = (peekedRef.current ? Promise.resolve(null) : readLast(key)).then((l) => {
      if (l && !answered && n === seq.current) setPart((p) => showLast(p, l, shape));
    });
    try {
      const data = await loadRef.current();
      answered = true;
      misses.current = 0;
      if (n !== seq.current) return;
      // NOT_YET (the account is not known yet) is still loading, never "loaded with nothing".
      if (data === NOT_YET) { setPart(settlePart(data)); return; }
      setPart((p) => showFresh(p, data, shape));
      if (!ok || ok(data)) keepLast(key, data); else dropLast(key);
    } catch (e) {
      const { state } = classifyFailure(e);
      misses.current += 1;
      if (quiet && (state === 'offline' || state === 'failed') && misses.current < MISSES) return;
      if (state === 'forbidden' || state === 'unavailable') dropLast(key);
      await last;                       // no connection: what is kept here is shown, with its date
      if (n === seq.current) setPart((p) => (key && (!ok || (p.raw && ok(p.raw))) ? showFailed(p, state) : { loadState: state, data: null }));
    }
  }));
  // `load` changes when the account arrives (a signed-in user is not known on the first render).
  useEffect(() => { run(); }, [run, load]);
  // Back online: whatever failed for want of a connection tries again.
  const loadStateRef = useRef(part.loadState);
  loadStateRef.current = part.checkFailed || part.loadState;
  const was = useRef(online);
  useEffect(() => {
    if (online && !was.current && ['offline', 'failed'].includes(loadStateRef.current)) run();
    was.current = online;
  }, [online, run]);
  return [part.data == null && part.loadState === 'loading' && peeked ? peeked : part, run];
}

// Kept for the other screens of this job and for the page that shows before the app is here, like the project page does.
const openProject = async (projectId) => { const p = await projectsAPI.getById(projectId); cacheProject(p); return p; };

// A reading that finished and is not running: the only state worth showing again on another day.
const readingAtRest = (raw) => {
  const r = describePlanReading(raw);
  return r.hasData && !r.running && !r.failedLast && !r.busyReindex;
};

const seenOn = (ms) => {
  const d = shortDate(ms);
  return d === shortDate(Date.now()) ? 'earlier today' : `on ${d}`;
};

// The line under the job's name that says how fresh this page is. Once it is there its place stays there and only its
// words change, so nothing under a thumb moves when the check is done. "Nothing has changed" is true for a moment only:
// it goes after SAME_MS, and at once while the drawings are being read (`quiet`).
const SAME_MS = 8000;
function FreshLine({ line, colors, onRetry, online, quiet }) {
  const kind = line ? line.kind : '';
  const [gone, setGone] = useState(false);
  useEffect(() => {
    setGone(false);
    if (kind !== 'same') return undefined;
    const t = setTimeout(() => setGone(true), SAME_MS);
    return () => clearTimeout(t);
  }, [kind]);
  if (!line) return null;
  if (kind === 'same' && (gone || quiet)) return <View style={styles.freshLine} />;
  const Icon = { checking: null, unchecked: CloudOff, changed: RefreshCw, same: CheckCircle2 }[line.kind];
  const loud = line.kind === 'changed' || line.kind === 'unchecked';
  return (
    <View style={[styles.freshLine, loud && { backgroundColor: line.kind === 'changed' ? colors.status.successBg : colors.status.warningBg }]}
          accessibilityLiveRegion="polite">
      <View style={styles.freshIcon}>
        {Icon ? <Icon size={20} color={colors.text.primary} /> : <ActivityIndicator size="small" color={colors.text.primary} />}
      </View>
      <Text style={[styles.small, styles.grow, loud && styles.strong, { color: colors.text.primary }]}>{line.text}</Text>
      {line.kind === 'unchecked' && online ? <PlanButton title="Try again" onPress={onRetry} /> : null}
    </View>
  );
}

// Looks again every 10 seconds while something goes on, and does not stop when one look gets no answer: as far as anyone
// knows it still goes on.
function useFollow(part, goingOn, look) {
  const [was, setWas] = useState(false);
  useEffect(() => { if (part.data != null) setWas(goingOn); }, [part.data, goingOn]);
  const on = goingOn || (was && ['failed', 'offline'].includes(part.loadState));
  useEffect(() => {
    if (!on) return undefined;
    return lookEvery(look, 10000);
  }, [on, look]);
}

// Saves or hands over a workbook: a download on the web, the share sheet on a phone.
async function deliverWorkbook(projectId, name, projectName, only) {
  // the sleeve drawing's files carry DRAFT in their name
  const own = name.startsWith('sleeve-drawings/') ? fileNameOf(name, easternToday()) : null;
  if (Platform.OS === 'web') {
    const { blob } = await planToolsAPI.workbook(projectId, name);
    const url = window.URL.createObjectURL(blob);
    const a = window.document.createElement('a');
    a.href = url;
    a.download = own || downloadName(projectName, name, undefined, only);
    a.click();
    window.setTimeout(() => window.URL.revokeObjectURL(url), 4000);
    return;
  }
  const token = await getToken();
  const base = apiClient.defaults.baseURL || '';
  const target = `${FileSystem.cacheDirectory}${encodeURIComponent(own || downloadName(projectName, name, undefined, only))}`;
  const { uri, status } = await FileSystem.downloadAsync(
    `${base}/api/projects/${projectId}/${name}`, target, { headers: { Authorization: `Bearer ${token}` } });
  if (status !== 200) {
    const e = new Error(`status ${status}`);
    e.response = { status };
    throw e;
  }
  if (!(await Sharing.isAvailableAsync())) throw new Error('sharing unavailable');
  const file = name.split('?')[0];
  const pdf = file.endsWith('.pdf');
  await Sharing.shareAsync(uri, pdf
    ? { mimeType: 'application/pdf', UTI: 'com.adobe.pdf', dialogTitle: own ? 'Save the PDF drawing' : 'Save the PDF list' }
    : file.endsWith('.dxf') ? { mimeType: 'application/dxf', UTI: 'public.data', dialogTitle: 'Save the CAD file' }
    : { mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        UTI: 'org.openxmlformats.spreadsheetml.sheet', dialogTitle: 'Save the Excel list' });
}

function useWorkbook(projectId, name, projectName) {
  const [state, setState] = useState({ busy: false, error: null });
  const go = useCallback(async () => {
    setState({ busy: true, error: null });
    try {
      await deliverWorkbook(projectId, name, projectName);
      setState({ busy: false, error: null });
    } catch (e) {
      setState({ busy: false, error: downloadErrorText(e) });
    }
  }, [projectId, name, projectName]);
  return [state, go];
}

// ── small parts ──────────────────────────────────────────────────────────────

// One trade's line from the takeoff, said as the server says it, set so it can be read at a glance: the part before the
// first colon (the trade, or the floor) in bold on its own line, the rest under it. A figure and its unit (1,525.8 LF)
// never break across two lines.
function TradeLine({ line, colors, wide }) {
  const wash = useWash();
  const i = line.indexOf(': ');
  const head = i > 0 && i <= 40 && !/[.;]/.test(line.slice(0, i)) ? line.slice(0, i) : '';
  const rest = (head ? line.slice(i + 2) : line).replace(/(\d) (LF|SF)\b/g, '$1\u00A0$2');
  return (
    <View style={[styles.tradeLine, wide && styles.tradeHalf, { backgroundColor: wash }]}>
      <Text selectable style={[styles.small, { color: colors.text.primary }]}>
        {head ? <Text style={styles.tradeHead}>{`${head}: `}</Text> : null}{rest}
      </Text>
    </View>
  );
}

// On a laptop the menu beside the page says it already.
function PanelBeta() {
  return useIsDesktop() ? null : <BetaLine />;
}

// A faint rule between rows inside a surface.
function Rule({ colors, style }) {
  return <View style={[styles.rule, { backgroundColor: colors.border.subtle }, style]} />;
}

// The big box under the job's name: the one thing to do next, in plain words. Shown only until the drawings have
// been read (then the answer is one quiet pill in the header, and this is gone).
function Hero({ hero, onAction, colors, isDesktop }) {
  const bad = hero.kind === 'failed' || hero.kind === 'problem';
  const busy = hero.kind === 'checking' || hero.kind === 'reading' || hero.kind === 'waiting';
  const button = hero.button;
  const off = !!(button && button.disabled);
  return (
    <GlassCard style={styles.cardGap} contentStyle={styles.hero} hoverEffect={false}>
      <View style={styles.heroTop}>
        <IconTile size={56} tone={bad ? 'warn' : undefined}>
          {(c) => (busy ? <ActivityIndicator color={c} />
            : bad ? <AlertTriangle size={28} color={c} />
              : <FileSpreadsheet size={28} color={c} />)}
        </IconTile>
        <View style={styles.words} accessibilityLiveRegion="polite">
          <Text style={[styles.heroTitle, { color: colors.text.primary }]}>{hero.title}</Text>
          {hero.body ? <Text style={[styles.heroBody, { color: colors.text.secondary }]}>{hero.body}</Text> : null}
        </View>
      </View>
      {hero.note && hero.kind !== 'ready' ? <Text style={[styles.heroBody, { color: colors.text.secondary }]}>{hero.note}</Text> : null}
      {button ? (
        <View style={styles.heroAction}>
          <PlanButton
            big
            variant="primary"
            title={button.label}
            busy={!!button.busy}
            disabled={off && !button.busy}
            hint={off && button.why ? `${button.label}. ${button.why}` : button.label}
            onPress={() => onAction(button.action)}
            style={isDesktop ? styles.heroButtonDesktop : styles.heroButtonPhone}
          />
          {off && button.why ? <Text style={[styles.heroBody, { color: colors.text.primary }]}>{button.why}</Text> : null}
        </View>
      ) : null}
    </GlassCard>
  );
}

// The bottom row of a card that opens. It turns over by itself the moment the card is tapped; the page follows.
function OpenRow({ open, openWord, closeWord, colors, tapRef, onPress }) {
  const [shown, tap] = useTapFirst(open);
  useImperativeHandle(tapRef, () => () => tap(!shown, onPress));
  return (
    <View style={[styles.openRow, { borderTopColor: colors.border.subtle }]}>
      <Text style={[styles.openText, { color: colors.primary }]}>{shown ? closeWord : openWord}</Text>
      {shown ? <ChevronUp size={24} color={colors.primary} /> : <ChevronDown size={24} color={colors.primary} />}
    </View>
  );
}

// One of the three results: what it is, its status in one pill, and (for the two that open) a plain "open" row.
// The whole tile is the button for the two that open; Quantities carries its own two download buttons instead.
function ResultTile({ icon, title, meaning, card, note, onPress, open, busy, busyText, openWord, closeWord, children, colors, detail, lead }) {
  const opens = open !== undefined;
  const row = useRef(null);
  const wideScreen = useIsDesktop();
  const warned = card.tone === 'warn' || card.tone === 'stop';
  const body = (
    <>
      {!wideScreen ? null : <View style={styles.tileHead}>
        <IconTile tone={card.tone === 'warn' || card.tone === 'stop' ? 'warn' : undefined}>{icon}</IconTile>
        <View style={styles.words}>
          <Text style={[styles.tileTitle, { color: colors.text.primary }]}>{title}</Text>
          <Text style={[styles.tileMeaning, { color: colors.text.secondary }]}>{meaning}</Text>
        </View>
      </View>}
      {/* A card that carries a warning shows it FIRST: nobody should download and order from a partial list before reading it. */}
      {warned ? null : lead}
      <View style={styles.statusLine}>
        <StatusPill tone={card.tone} busy={busy}>{busy ? busyText : card.badge}</StatusPill>
        {note ? <Text style={[styles.tileNote, { color: colors.text.secondary }]}>{note}</Text> : null}
      </View>
      {warned ? lead : null}
      {detail ? <CardDetails text={detail} colors={colors} about={title} /> : null}
      {children}
      {opens ? <OpenRow open={open} openWord={openWord} closeWord={closeWord} colors={colors} tapRef={row} onPress={onPress} /> : null}
    </>
  );
  if (onPress) {
    return (
      <SoftBox
        kind="card"
        onPress={() => (row.current ? row.current() : onPress())}
        style={[styles.tileSlot, !wideScreen && styles.tileSlotPhone]}
        contentStyle={styles.tileBody}
        accessibilityRole="button"
        accessibilityLabel={`${title}. ${card.badge}${card.note ? `. ${card.note}` : ''}`}
        accessibilityState={{ expanded: opens ? !!open : undefined }}
      >
        {body}
      </SoftBox>
    );
  }
  return <SoftBox kind="card" style={[styles.tileSlot, !wideScreen && styles.tileSlotPhone]} contentStyle={styles.tileBody}>{body}</SoftBox>;
}

// The menu has room for one sentence; the page behind it says all of it.
const firstSentence = (t) => String(t || '').split(/\.\s/)[0].replace(/\.$/, '');

// One line of the phone's menu: what it is, how it stands, and that it opens. The whole line is the button.
function MenuRow({ icon, title, status, warn, onPress, colors, first, chosen }) {
  const wash = useWash();
  return (
    <>
      {first ? null : <Rule colors={colors} />}
      <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={status ? `${title}. ${status}` : title}
                 accessibilityState={chosen === undefined ? undefined : { selected: chosen }}
                 style={({ pressed }) => [styles.menuRow, chosen ? [styles.menuChosen, { backgroundColor: wash, borderLeftColor: colors.primary }] : null, pressed ? styles.dim : null]}>
        <IconTile size={48} tone={warn ? 'warn' : undefined}>{icon}</IconTile>
        <View style={styles.menuWords}>
          <Text style={[styles.menuTitle, { color: colors.text.primary }]}>{title}</Text>
          {status ? <Text style={[styles.menuStatus, { color: colors.text.secondary }]}>{status}</Text> : null}
        </View>
        <ChevronRight size={26} color={colors.text.secondary} />
      </Pressable>
    </>
  );
}

// An opened result: on a laptop one wide surface beside the menu, with its own title.
// On a phone it is a page of its own: the bar at the top has its name and Back, and what is in it gets the whole width.
function OpenPanel({ title, icon, right, children, colors, wide }) {
  if (!wide) return <View>{children}</View>;
  return (
    <GlassCard contentStyle={styles.panel} hoverEffect={false}>
      <View style={styles.panelHead}>
        {icon}
        <Text style={[styles.panelTitle, styles.grow, { color: colors.text.primary }]}>{title}</Text>
        {right || null}
      </View>
      {children}
    </GlassCard>
  );
}

// The server's own words behind a not-ready line, for the office. Shut until tapped.
// `about` says what the words belong to (it is read out with the button), and `label` is the visible words when the
// toggle sits outside a card.
function CardDetails({ text, colors, about, label }) {
  const [open, setOpen] = useState(false);
  if (!text) return null;
  const shut = label || 'More detail';
  return (
    <View style={styles.cardDetails}>
      <PlanButton title={open ? 'Hide detail' : shut} variant="plain" onPress={() => setOpen((o) => !o)}
                  hint={`${open ? 'Hide' : 'More'} detail about ${about}`} style={styles.detailsTap} />
      {open ? (
        <Text selectable style={[styles.small, { color: colors.text.secondary }]}>{`For the office: ${text}`}</Text>
      ) : null}
    </View>
  );
}

// A section that stays shut until it is tapped, unless it starts open.
function Collapsible({ title, children, colors, isOpen, onToggle, startOpen }) {
  const [own, setOwn] = useState(!!startOpen);
  const open = onToggle ? isOpen : own;
  const wash = useWash();
  return (
    <View style={[styles.collapsible, { backgroundColor: wash }]}>
      <Pressable onPress={onToggle || (() => setOwn((o) => !o))} accessibilityRole="button"
                 accessibilityState={{ expanded: open }} aria-expanded={open} style={styles.collapsibleHead}>
        <Text style={[styles.label, styles.grow, { color: colors.text.primary }]}>{title}</Text>
        {open ? <ChevronUp size={22} color={colors.text.secondary} /> : <ChevronDown size={22} color={colors.text.secondary} />}
      </Pressable>
      {open ? <View style={styles.collapsibleBody}>{children}</View> : null}
    </View>
  );
}

// A list of "what, and why", in plain words; the server's text is behind "More detail".
function ReasonRows({ rows, colors }) {
  const [more, setMore] = useState(false);
  const plainRows = clashReasonRows(rows);
  return (
    <View style={styles.panelBody}>
      {plainRows.map((r, i) => (
        <Text key={`${r.what}-${i}`} style={[styles.small, { color: colors.text.primary }]}>
          {r.what ? <Text style={styles.strong}>{`${r.what}: `}</Text> : null}{r.why}
        </Text>
      ))}
      {plainRows.some((r) => r.office) ? (
        <>
          <PlanButton title={more ? 'Hide detail' : 'More detail'} variant="plain" onPress={() => setMore((o) => !o)}
                      style={styles.detailsTap} />
          {more ? plainRows.filter((r) => r.office).map((r, i) => (
            <Text key={`raw-${i}`} selectable style={[styles.small, { color: colors.text.secondary }]}>{`For the office: ${r.office}`}</Text>
          )) : null}
        </>
      ) : null}
    </View>
  );
}

// What the takeoff left out, by plain reason. The list comes from the takeoff summary; when the server has not sent
// it, the PDF's last part ("Not checked") is the place to look, and this says so.
// `onAsk`: there are questions about these drawings that a person can answer; they count what is left out.
function LeftOut({ info, colors, onAsk }) {
  return (
    <Collapsible title={`What was left out (${info.total})`} colors={colors}>
      {info.available ? (
        <View style={styles.panelBody}>
          {info.groups.map((g) => (
            <View key={g.reason} style={styles.gap2}>
              <Text style={[styles.small, { color: colors.text.primary }]}>
                <Text style={styles.strong}>{`${g.count} left out: `}</Text>{g.reason}
              </Text>
              {g.parts.length ? (
                <Text style={[styles.small, { color: colors.text.secondary }]}>
                  {g.parts.map((p) => `${p.trade} ${p.count}`).join(', ')}
                </Text>
              ) : null}
            </View>
          ))}
        </View>
      ) : (
        <Text style={[styles.small, { color: colors.text.primary }]}>
          {`${info.total} ${info.total === 1 ? 'item was' : 'items were'} left out because they could not be proven from the drawings. The PDF list ends with a part called "Not checked" that says what was left out and why.`}
        </Text>
      )}
      {onAsk ? <PlanButton title="Answer the questions about these drawings" onPress={onAsk} style={styles.detailsTap} /> : null}
    </Collapsible>
  );
}

// One place two things meet. A flag has an amber bar down its left edge and a pill that says what to do; a
// within-tolerance line is the same row, quiet.
// The real plan cut round the place (concrete tinted, member outlined, pipes ringed), served like the drawing questions' pictures;
// when no page image can be served the sketch drawn from the item's own numbers stands in.
// The pictures looked at last and the next one, held here: a place that moves to "Answered", and the one that opens after it, show theirs at once.
const pictures = new Map();
function pictureOf(projectId, item) {
  const key = `${projectId}|${item.id}|${item.cropKey}`;
  if (!pictures.has(key)) {
    const got = item.hatch ? planToolsAPI.hatchCrop(projectId, item.id) : planToolsAPI.clashCrop(projectId, item.id, item.cropKey);
    pictures.set(key, got);
    got.catch(() => pictures.delete(key));
    while (pictures.size > 12) pictures.delete(pictures.keys().next().value);
  }
  return pictures.get(key);
}

function PlacePicture({ projectId, item, colors, maxHeight, words }) {
  const [img, setImg] = useState({ state: item.hasCrop && projectId ? 'loading' : 'failed', uri: '', width: 0, height: 0 });
  const [tries, setTries] = useState(0);
  useEffect(() => {
    if (!item.hasCrop || !projectId) return undefined;
    let live = true;
    setImg({ state: 'loading', uri: '', width: 0, height: 0 });     // a changed picture never shows the old outline while the new one loads
    pictureOf(projectId, item)
      .then((r) => { if (live) setImg({ state: 'ok', uri: r.image, width: r.width, height: r.height, plans: r.plans, big: r.big }); })
      .catch(() => { if (live) setImg({ state: 'failed', uri: '', width: 0, height: 0 }); });
    return () => { live = false; };
  }, [projectId, item.id, item.hasCrop, item.cropKey, tries]); // eslint-disable-line react-hooks/exhaustive-deps
  if (img.state === 'failed') {
    return item.spot ? <ClashSpot spot={item.spot} colors={colors} words={pictureWords(item, true)} />
      : item.hasCrop && projectId ? <ZoomPicture state="failed" failWords="The picture did not load. It needs the internet." onRetry={() => setTries((n) => n + 1)} label="" /> : null;
  }
  return (
    <View style={styles.gap2}>
      <ZoomPicture uri={img.uri} state={img.state} width={img.width} height={img.height} maxHeight={maxHeight} noBigButton
                   bigUri={img.big ? img.big.image : undefined} bigRatio={img.big ? img.big.width / img.big.height : undefined} top={item.hatch}
                   label={img.plans === 2 ? 'The plan at this place, on both drawings, with the area marked in colour.'
                     : `The plan at this place${item.pictureSheet ? `, from drawing ${item.pictureSheet}` : ''}, with the area marked in colour.`} />
      {words ? <Text style={[styles.small, { color: colors.text.secondary }]}>{words}</Text> : null}
    </View>
  );
}

// One line of the list: its name and its place, and once it is tapped the picture, "What is it?" with the three answers right under it, and what is
// known of it. One line is open at a time. `ask`: what was said and how to say it (null: this server takes no answers); `at`: the open place, when it is
// in this line; `strip`: what was just answered, shown over the place that opened next.
const ProblemRow = React.memo(function ProblemRow({ item, colors, projectId, onSee, ask, open, at, strip, boxRef, onOpen, onPlace, wide, legend }) {
  const [more, setMore] = useState(false);
  const many = !!(item.places && item.places.length);
  const seePlaces = !!(at && at.places);
  const wash = useWash();
  const flag = item.status === CLASH_STATUS.flag;
  // On a phone a place is short: its name, one sentence, the picture and the question. What a person can do without is behind "More detail"; that the
  // engineer has to look at it never is.
  const told = item.story || [];
  const brief = wide || many || item.hatch ? told : told.filter((t) => /engineer/i.test(t));
  const rows = [...(brief.length < told.length ? [{ label: 'About it', value: told.filter((t) => !brief.includes(t)).join(' ') }] : []), ...itemDetails(item),
    ...(item.hasCrop && item.title && pictureWords(item, false) ? [{ label: 'The picture', value: pictureWords(item, false) }] : [])];
  const name = meetsLine(item);
  // the heading above names the floor; a place that has its own words, or no floor, says it itself
  const where = (item.title || !item.level ? whereWords : placeWords)(item);
  const a = ask ? ask.said[item.id] : null;
  const answered = !!(a && a.answer);
  const inside = many && seePlaces && at.id;         // the open place is one of this line's
  const box = !ask || !item.shown && !many ? null : item.hatch ? <HatchBox item={item} a={a} onSay={(k) => ask.say([item], k)} /> : (
    <AnswerBox a={many ? null : a} many={many ? item.places.length : 1} about={name}
               onSay={(k) => ask.say(many ? item.places : [item], k)} onNote={(w) => ask.note(item, w)} onBack={() => ask.back(item)} />
  );
  // A line of several places shows the first of them over its question: nobody answers for all of them without having seen one.
  const one = many ? item.places.find((p) => p.hasCrop && p.title) || null : null;
  const pic = many ? (one && !seePlaces ? (
    <View style={styles.gap2}>
      <Text style={[styles.small, { color: colors.text.primary }]}>{`This is one of the ${item.places.length} places.`}</Text>
      <PlacePicture projectId={projectId} item={one} colors={colors} maxHeight={wide ? 380 : 230} words={open && legend ? legend(one) : ''} />
    </View>
  ) : null) : item.title ? <PlacePicture projectId={projectId} item={item} colors={colors} maxHeight={wide ? 380 : 230} words={open && legend ? legend(item) : ''} />
    : (item.spot ? <ClashSpot spot={item.spot} colors={colors} words={pictureWords(item, true)} /> : null);
  const facts = (
    <>
      <View style={styles.rowWrap}>
        {item.hatch ? (item.covers.length ? (
          <PlanButton title={more ? 'Hide the places' : `See the places on this list (${item.covers.length})`} variant="plain" onPress={() => setMore((o) => !o)} style={styles.detailsTap} />
        ) : null) : many ? (
          <PlanButton title={placesTap(item, seePlaces)} variant="plain" onPress={() => onPlace(item, null, !seePlaces)} style={styles.detailsTap} />
        ) : rows.length ? (
          <PlanButton title={more ? 'Hide detail' : 'More detail'} variant="plain" onPress={() => setMore((o) => !o)}
                      style={styles.detailsTap} />
        ) : null}
        {onSee ? (
          <PlanButton title="See this floor in 3D" hint={`See the ${levelLabel(item.level).replace(/^./, (c) => c.toLowerCase())} in 3D`} variant="plain"
                      onPress={() => onSee(item.level)} style={styles.detailsTap} />
        ) : null}
      </View>
      {more && item.hatch ? <Covered rows={item.covers} said={a} colors={colors} projectId={projectId} wide={wide} /> : null}
      {more && !many && !item.hatch ? (
        <View style={[styles.detailRows, { backgroundColor: wash }]}>
          {rows.map((r) => (
            <Text key={r.label} style={[styles.small, { color: colors.text.primary }]}>
              <Text style={styles.strong}>{`${r.label}: `}</Text>{r.value}
            </Text>
          ))}
        </View>
      ) : null}
    </>
  );
  const story = brief.length ? (
    <View style={styles.gap2}>
      {brief.map((t, k) => (
        <Text key={`st${k}`} style={[styles.small, { color: colors.text.primary }]}>{t}</Text>
      ))}
    </View>
  ) : null;
  const pill = item.unread ? null : <StatusPill tone={flag ? 'warn' : 'info'}>{item.title ? placeStatusLabel(item.status) : clashStatusLabel(item.status)}</StatusPill>;
  return (
    <View ref={open && !inside ? boxRef : null} style={styles.problemWrap}>
      {open && !inside ? strip : null}
      <View style={styles.problem}>
        <View style={[styles.sev, { backgroundColor: flag ? colors.state.attention : colors.border.medium }]} />
        <View style={[styles.grow, styles.problemBody]}>
          <Pressable onPress={() => onOpen(item)} accessibilityRole="button" accessibilityState={{ expanded: open }} aria-expanded={open} style={({ hovered }) => [styles.problemHead, hovered && !open ? { backgroundColor: wash } : null]}>
            <View style={[styles.grow, styles.gap2]}>
              <Text style={[styles.problemLine, { color: colors.text.primary }]}>{name}</Text>
              {where ? <Text style={[styles.small, { color: colors.text.secondary }]}>{where}</Text> : null}
              {many && item.of ? <Text style={[styles.small, { color: colors.text.secondary }]}>{`${item.of - item.places.length} of these ${item.of} are answered, ${item.places.length} still open.`}</Text> : null}
              {answered && !open ? <Text style={[styles.small, styles.strong, { color: colors.text.primary }]}>{`${saidLine(a)}${a.waiting ? ' (being saved)' : ''}`}</Text> : null}
              {!open && a && a.unsure ? <Text style={[styles.small, styles.strong, { color: colors.text.primary }]}>{`${a.mine ? 'You said: ' : 'Answered: '}Not sure. Still open.`}</Text> : null}
              {item.above ? <Text style={[styles.small, styles.strong, { color: colors.text.primary }]}>{item.above}</Text> : null}
              {!open && !answered && a && a.before ? <Text style={[styles.small, { color: colors.text.secondary }]}>Answered before, open again: the drawings changed.</Text> : null}
            </View>
            {open ? <ChevronUp size={22} color={colors.text.secondary} /> : <ChevronDown size={22} color={colors.text.secondary} />}
          </Pressable>
          {!open ? null : wide && pic ? (
            <View style={styles.twoCols}>
              <View style={styles.colPicture}>{pic}</View>
              <View style={styles.colWords}>{box}{story}{pill}{facts}</View>
            </View>
          ) : many ? (
            <View style={styles.problemOpen}>{pic}{seePlaces ? null : box}{facts}{story}{pill}</View>
          ) : (
            <View style={styles.problemOpen}>{pic}{box}{facts}{story}{pill}</View>
          )}
          {open && many && seePlaces ? (
            <View>
              {item.places.map((p, n) => (
                <View key={p.id}>
                  {n > 0 ? <Rule colors={colors} /> : null}
                  <ProblemRow item={p} colors={colors} projectId={projectId} onSee={p.level === item.level ? onSee : undefined} ask={ask} wide={wide} legend={legend}
                              open={at.id === p.id} strip={at.id === p.id ? strip : null} boxRef={at.id === p.id ? boxRef : null} onOpen={() => onPlace(item, at.id === p.id ? null : p, true)} />
                </View>
              ))}
            </View>
          ) : null}
        </View>
      </View>
    </View>
  );
});

// The lines of the list that one question about a hatching stands for: each with its place and its picture, and no question of its own.
function Covered({ rows, said, down, colors, projectId, wide }) {
  const [at, setAt] = useState(null);
  const above = down ? 'One question about its hatching stands for this place.' : said && said.answer ? `Answered above: ${said.words}` : 'The question above is about this place too.';
  return (
    <View>
      {rows.map((p, n) => (
        <View key={p.id}>
          {n > 0 ? <Rule colors={colors} /> : null}
          <ProblemRow item={{ ...unreadLine(p), above }} colors={colors} projectId={projectId} ask={null} wide={wide} open={at === p.id} onOpen={() => setAt((k) => (k === p.id ? null : p.id))} />
        </View>
      ))}
    </View>
  );
}

// A line the list is not counted by: its question is behind one tap.
function AskLater({ item, ask, about }) {
  const [open, setOpen] = useState(false);
  const a = ask ? ask.said[item.id] : null;
  if (!ask || !item.shown) return null;
  if (!open && !(a && a.answer)) return <PlanButton title="Say what it is" hint={`Say what it is. ${about}`} onPress={() => setOpen(true)} style={styles.detailsTap} />;
  return <AnswerBox a={a} about={about} onSay={(k) => ask.say([item], k)} onNote={(w) => ask.note(item, w)} onBack={() => ask.back(item)} />;
}

// What the app could not read, as a line of the list like any other: where it is (the section over it says "Check on site"), one sentence of why, the rest
// behind "More detail".
const unreadLine = (p) => ({ ...p, ...unreadWords(p), status: CLASH_STATUS.withinTolerance, story: [], sheets: [], perFloor: [], lessCertain: [], unread: true });
const groupKey = (g) => (g.level || String(g.label).replace(/\s*\(.*$/, ''));
const LOCK_MS = 700;                // a second tap of a double tap never answers the place that has just opened under the finger

const ProblemsPanel = React.memo(function ProblemsPanel({ clash, set, colors, onDownload, sheet, online, projectId, onShow, floors3d, onSee, answers, hatch, hatchDown, onHatch }) {
  const [shown, setShown] = useState(PAGE);
  const [seeChecked, setSeeChecked] = useState(false);
  const [checkedDetail, setCheckedDetail] = useState(false);
  const checkedAt = useRef(null);
  // Where this person was: Back, or a look at the 3D building, and in again finds the same place open.
  const spotKey = `${projectId}|${set}`;
  const [spot, setSpot] = useState(() => spotOf(spotKey) || {});
  const { all = false, at, groups: opened = {} } = spot;      // at: { line, id, places } | null (shut) | undefined (nobody opened one yet)
  const put = (more) => setSpot((s) => ({ ...s, ...more }));
  const lastKeyed = useRef(spotKey);
  if (lastKeyed.current !== spotKey) { lastKeyed.current = spotKey; setSpot(spotOf(spotKey) || {}); }
  useEffect(() => { keepSpot(spotKey, spot); }, [spotKey, spot]);
  const setAll = (v) => put({ all: v });
  useEffect(() => { setShown(PAGE); }, [set]);
  const { said } = answers;
  const listed = filterClash(clash.items, { track: set });
  // an answered place is under "Answered", lower down; the ones people always said are fine are one closed line at the end
  const { items: everything, line: usualLine } = apartUsual(openItems(listed, said), clash.usual, at && at.line !== USUAL_LINE && !at.usual ? at.id : null);
  const mine = firstPlaces(everything, all);
  // The list opens by itself with the page. The rows a phone can see come first, the rest of this page a few at a time
  // right after, so the screen answers a tap while they are being drawn.
  const [drawn, setDrawn] = useState(FIRST_ROWS);
  const due = Math.min(shown, mine.length);
  useEffect(() => {
    if (drawn >= due) return undefined;
    const t = setTimeout(() => setDrawn((n) => n + FIRST_ROWS), 60);
    return () => clearTimeout(t);
  }, [drawn, due]);
  const byFloor = groupByFloor(mine, floors3d, everything);
  const phone = !useIsDesktop();
  const wide = useWindowDimensions().width >= 1000;      // room for the picture and its question side by side
  // (on a phone every floor is one line until it is tapped: the whole list would be pages of scrolling)
  const groups = pageGroups(byFloor, Math.min(shown, drawn));
  const compared = comparedFor(clash, set);
  const disagree = filterClash(clash.inconsistencies, { track: set });
  const sum = summaryFor(clash, set);
  const sens = marginLine(sum.closePlaces);
  const cov = coverageFor(clash, set);
  const limits = limitsFor(clash, set);
  const unread = unreadFor(clash, set);
  const spots = openPlaces(clash, set);
  const floors = floorsFor(clash, set);
  const floorLine = floorSummaryFor(clash, set);
  const empty = listed.length === 0;
  const count = tally(clash, set, said);
  const canSay = everyPlace(listed).some((i) => i.shown) || unread.places.some((p) => p.shown);
  // One question about a hatching stands for all the areas that have it: it comes first, and they are shown under it.
  const byHatch = hatchFor(clash, hatch, set);
  const openHatch = byHatch.lines.filter((q) => !isAnswered(said, q));
  // One that nothing goes through is not in the count of the list: it is answered like the others, and stays in its own section with the answer on it.
  const openUnread = byHatch.alone.filter((p) => !(p.crosses && isAnswered(said, p))).map(unreadLine);
  const inSection = openHatch.length + openUnread.length + byHatch.left.length;
  const saidUnread = openUnread.filter((p) => isAnswered(said, p)).length;
  // What the colours of a picture are, and that it opens, is said under the first picture that has them; after that it is behind "More detail".
  const saidOnce = useRef({});
  const legend = useCallback((i) => [...String(i.pictureKey || '').split(/(?<=[.])\s+/), i.hatch ? '' : 'Tap the picture to make it bigger.'].filter((t) => {
    if (!t) return false;
    if (!saidOnce.current[t]) saidOnce.current[t] = i.id;
    return saidOnce.current[t] === i.id;
  }).join(' '), []);
  const order = [...openOrder(byFloor.flatMap((g) => g.items)), ...openOrder(everything.filter((i) => !mine.includes(i))), ...openHatch.map((q) => ({ id: q.id, line: q.id })), ...[true, false].flatMap((x) => openUnread.filter((p) => p.crosses === x && p.shown && !isAnswered(said, p))).map((p) => ({ id: p.id, line: p.id }))];
  const first = order[0] || null;
  const apart = openOrder(usualLine ? [usualLine] : []);   // never opened by itself: a person opens it
  const lineOf = (id) => everything.find((i) => i.id === id) || (usualLine && (id === usualLine.id || id === USUAL_LINE) ? usualLine : undefined);
  const spotAt = (o) => { const i = o && lineOf(o.line); return o ? (i && i.places && i.places.length ? { line: o.line, id: null, places: false } : { line: o.line, id: o.id, places: false }) : null; };
  // On a laptop the first one is open; on a phone the button over the list opens it, or a tap on any line.
  const wanted = at === undefined ? (phone ? null : spotAt(first)) : at;
  const cur = wanted && (lineOf(wanted.line) || [...openHatch, ...openUnread].some((p) => p.id === wanted.line)) ? { ...wanted, line: (lineOf(wanted.line) || { id: wanted.line }).id } : null;
  const [last, setLast] = useState(null);                 // what was just answered: { items, answer, words, back, still, key }
  const [seen, setSeen] = useState(null);                 // the place open under "Answered"
  const answeredRef = useRef(null);
  const boxRef = useRef(null);
  const lock = useRef(0);
  const locked = () => Date.now() < lock.current;
  // After an answer the list moves under the finger: for that moment nothing in it can be tapped, the picture and the links too.
  const [still, setStill] = useState(false);
  const holdStill = () => { lock.current = Date.now() + LOCK_MS; setStill(true); };
  useEffect(() => {
    if (!still) return undefined;
    const t = setTimeout(() => setStill(false), LOCK_MS);
    return () => clearTimeout(t);
  }, [still, last]);
  // (a second time once everything over it has its height: a line that closed above moves the place up)
  const bring = (ref, after = 60) => [after, after + 340].forEach((ms) => setTimeout(() => { if (onShow && ref.current) onShow(ref.current); }, ms));
  const inGroup = (o) => { const i = o && lineOf(o.line); const g = i ? byFloor.find((x) => x.items.some((y) => y.id === i.id)) : null; return g ? groupKey(g) : o ? 'unread' : null; };
  const goTo = (o, more = {}) => {
    const k = inGroup(o);
    if (o && !mine.some((i) => i.id === o.line) && lineOf(o.line) && lineOf(o.line) !== usualLine) { put({ all: true, at: spotAt(o), ...more }); setShown(everything.length); } else {
      const n = o ? mine.findIndex((i) => i.id === o.line) : -1;
      if (n >= shown) setShown(mine.length);
      setSpot((s) => ({ ...s, at: spotAt(o), ...more, groups: k ? { ...(s.groups || {}), [k]: true } : s.groups }));
    }
  };
  const openLine = useCallback((item) => {
    if (Date.now() < lock.current) return;
    setLast(null);
    const l = latest.current;
    if (l.apart.some((o) => o.line === item.id) && !(l.cur && l.cur.line === item.id)) l.bring(boxRef);     // the last line of the page opens under the edge of the screen
    setSpot((s) => {
      const isOpen = latest.current.cur && latest.current.cur.line === item.id;
      return { ...s, at: isOpen ? null : { line: item.id, id: item.places && item.places.length ? null : item.id, places: false, usual: item.usual } };
    });
  }, []);
  const openPlace = useCallback((line, place, places) => {
    if (Date.now() < lock.current) return;
    setLast(null);
    setSpot((s) => ({ ...s, at: { line: line.id, id: place ? place.id : null, places } }));
  }, []);
  const latest = useRef({});
  latest.current = { cur, order, apart, said, goTo, bring, answers, spotAt };
  const ask = useMemo(() => (canSay ? {
    said,
    say: (items, answer) => {
      if (Date.now() < lock.current) return;
      const l = latest.current;
      const ids = items.map((i) => i.id);
      const below = ids.some((id) => l.apart.some((o) => o.id === id));
      const open = below || ids.some((id) => l.order.some((o) => o.id === id));
      l.answers.say(items, { answer });
      if (!open) return;                                   // a changed answer, or a line that stays where it is
      holdStill();
      setLast({ key: `${ids[0]}:${Date.now()}`, items, answer, words: ((items[0].choices || CHOICES).find((c) => c.key === answer) || {}).label, after: items[0].hatch ? afterWords(answer) : '', back: Object.fromEntries(ids.map((id) => [id, l.said[id]])),
        still: answer === 'not_a_problem' && items.some((i) => i.engineer !== false) });
      const next = (below && nextAfter(l.apart, ids)) || nextAfter(l.order, ids);
      const same = next && l.cur && l.cur.places && next.line === l.cur.line;
      l.goTo(next, same ? { at: { line: next.line, id: next.id, places: true } } : {});
      bring(boxRef);
    },
    note: (item, words) => { const a = latest.current.answers; const s = latest.current.said[item.id]; if (s && s.answer) a.say([item], { answer: s.answer, note: words }); },
    back: (item) => { if (Date.now() >= lock.current) { holdStill(); latest.current.answers.say([item], { answer: null }); } },
  } : null), [canSay, said]); // eslint-disable-line react-hooks/exhaustive-deps
  const undo = () => {
    if (locked()) return;
    holdStill();
    answers.say(last.items, { undo: true, back: last.back });
    const p = last.items[0];
    const line = clash.usual.some((g) => g.ids.includes(p.id)) ? { id: USUAL_LINE } : listed.find((i) => i.places && i.places.some((x) => x.id === p.id));
    setSpot((s) => ({ ...s, at: line ? { line: line.id, id: last.items.length > 1 ? null : p.id, places: last.items.length === 1 } : { line: p.id, id: p.id, places: false } }));
    setLast(null);
    bring(boxRef);
  };
  const look = (t) => {
    answers.hear(t.id);
    setLast(null);
    if (said[t.id] && said[t.id].answer) { setSeen(t.id); put({ groups: { ...opened, answered: true } }); bring(answeredRef); return; }
    const o = [...order, ...apart].find((x) => x.id === t.id);
    if (o) { const line = lineOf(o.line); setSpot((s) => ({ ...s, at: line && line.places && line.places.length ? { line: o.line, id: o.id, places: true } : spotAt(o), groups: { ...(s.groups || {}), [inGroup(o)]: true } })); bring(boxRef); }
  };
  const known = (id) => [...everyPlace(listed), ...byHatch.lines, ...unread.places, ...disagree].some((i) => i.id === id);
  const told = toldTogether(answers.told).map((t) => <ToldLine key={t.id} told={t} onLook={known(t.id) ? () => { t.ids.forEach(answers.hear); look(t); } : null} onHeard={() => t.ids.forEach(answers.hear)} />);
  // "You said" and Undo are for what was kept: an answer that came second is told, not repeated as if it stood.
  const lost = !!last && last.items.every((i) => answers.told.some((t) => t.id === i.id));
  const strip = last || told.length ? (
    <View style={styles.gap2}>
      {told}
      {last && !lost ? <SaidStrip last={last} trouble={answers.trouble} onUndo={undo} onNote={(w) => answers.say(last.items, { answer: last.answer, note: w })} /> : null}
    </View>
  ) : null;
  // Back on this page: the place that was open is on the screen again.
  useEffect(() => { if (phone && cur) bring(boxRef, 150); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  // The picture of the next one is fetched while this one is looked at.
  const after = cur ? nextAfter(order, [cur.id || cur.line]) : first;
  const soon = after && [...everyPlace(everything), ...openHatch, ...openUnread].find((i) => i.id === after.id);
  const soonId = soon && soon.hasCrop ? soon.id : null;
  useEffect(() => {
    if (!soonId || !online) return undefined;
    const t = setTimeout(() => { pictureOf(projectId, soon).catch(() => {}); }, 700);
    return () => clearTimeout(t);
  }, [soonId]); // eslint-disable-line react-hooks/exhaustive-deps
  const row = (i, onSeeIt) => {
    const here = cur && cur.line === i.id ? cur : null;
    return (
      <ProblemRow item={i} colors={colors} projectId={projectId} onSee={onSeeIt} ask={ask} wide={wide} legend={legend}
                  open={!!here} at={here} strip={here ? strip : null} boxRef={here ? boxRef : null} onOpen={openLine} onPlace={openPlace} />
    );
  };
  const done = [...answeredItems(listed, said), ...byHatch.lines.filter((q) => isAnswered(said, q)), ...byHatch.alone.filter((p) => p.crosses && isAnswered(said, p)).map(unreadLine)];
  const old = answers.kept.filter((k) => !k.track || !set || k.track === set);
  const isShut = (k, start) => (opened[k] === undefined ? !start : !opened[k]);
  const flip = (k, start) => put({ groups: { ...opened, [k]: isShut(k, start) } });
  const holdsAt = (g) => !!cur && g.items.some((i) => i.id === cur.line);
  // With nothing listed the limits are written out above, not folded away.
  const folded = empty ? [] : limits;
  const showChecked = () => {
    setSeeChecked(true);
    setTimeout(() => { if (onShow) onShow(checkedAt.current); }, 50);
  };
  return (
    <View style={styles.panelBody} pointerEvents={still ? 'none' : 'auto'}>
      <PanelBeta />
      {clash.beingUpdated ? <StatusPill tone="wait">{clash.beingUpdated}</StatusPill> : null}
      {toCheckWords(count) ? <Text style={[styles.problemLine, { color: colors.text.primary }]}>{toCheckWords(count)}</Text> : null}
      {sum.headline ? (
        <Text style={[toCheckWords(count) ? styles.small : styles.problemLine, { color: colors.text.primary }]}>{toCheckWords(count) ? `The whole list: ${sum.headline}` : sum.headline}</Text>
      ) : null}
      {floorLine ? (
        <View style={styles.gap2}>
          <Text style={[styles.small, styles.strong, { color: colors.text.primary }]}>{plain(floorLine)}</Text>
          <PlanButton title="See what was checked" variant="plain" onPress={showChecked} style={styles.detailsTap} />
        </View>
      ) : null}
      {unread.lines.length ? (
        <View style={styles.gap2}>
          {unread.lines.map((t) => (
            <Text key={t} style={[styles.problemLine, { color: colors.status.error }]}>{t}</Text>
          ))}
          <Text style={[styles.small, { color: colors.text.primary }]}>This list is not complete. Check those on site.</Text>
        </View>
      ) : null}
      {empty ? (
        <Text style={[styles.body2, { color: colors.text.primary }]}>
          {nothingFoundLine(clash, set, trackLabel(set))}
        </Text>
      ) : null}
      {empty ? (
        <View style={styles.gap2}>
          {!neverCompared(clash, set) || noRecord(clash) ? <Text style={[styles.small, { color: colors.text.secondary }]}>{emptyClashLine(clash, set)}</Text> : null}
          {empty ? styleNotesFor(clash, set).map((r) => (
            <Text key={r.why} style={[styles.small, { color: colors.text.secondary }]}>{plain(r.why)}</Text>
          )) : null}
          {limits.some((r) => !r.styleNote) ? (
            <>
              <Text style={[styles.floorHead, { color: colors.text.primary }]}>{LABELS.notCheckedHead}</Text>
              <ReasonRows rows={limits.filter((r) => !r.styleNote)} colors={colors} />
            </>
          ) : null}
        </View>
      ) : null}
      {byFloor.length > 1 && floorsLine(byFloor) ? <Text style={[styles.body2, { color: colors.text.primary }]}>{floorsLine(byFloor)}</Text> : null}
      {canSay && count.total ? (
        <AnswerProgress tally={count} waiting={answers.waiting} trouble={answers.trouble} unread={answers.unread} more={!!first}
                        onNext={!cur && first ? () => { if (!locked()) { holdStill(); setLast(null); goTo(first); bring(boxRef); } } : null} />
      ) : null}
      {usualLine ? <Text style={[styles.small, { color: colors.text.primary }]}>{usualWords(usualLine)}</Text> : null}
      {!cur ? strip : null}
      {phone ? byFloor.map((g) => (
        <Collapsible key={groupKey(g)} title={floorCount(g)} colors={colors} isOpen={!isShut(groupKey(g), byFloor.length === 1 || holdsAt(g))} onToggle={() => flip(groupKey(g), byFloor.length === 1 || holdsAt(g))}>
          {g.items.map((i, n) => (
            <View key={i.id}>
              {n > 0 ? <Rule colors={colors} /> : null}
              {row(i, floors3d.includes(i.level) ? onSee : undefined)}
            </View>
          ))}
        </Collapsible>
      )) : groups.map((g) => (
        <View key={groupKey(g)}>
          <Text accessibilityRole="header" style={[styles.floorHead, { color: colors.text.primary }]}>{floorCount(g)}</Text>
          {g.items.map((i, n) => (
            <View key={i.id}>
              {n > 0 ? <Rule colors={colors} /> : null}
              {row(i, floors3d.includes(i.level) ? onSee : undefined)}
            </View>
          ))}
        </View>
      ))}
      {!phone && drawn >= due && mine.length > shown ? (
        <PlanButton title={`Show more (${mine.length - shown} left)`} onPress={() => setShown((n) => n + PAGE)} />
      ) : null}
      {(phone || mine.length <= shown) && everything.length > mine.length ? (
        <PlanButton title={`More places (${everyPlace(everything).length - everyPlace(mine).length})`} onPress={() => { setAll(true); setShown(everything.length); }} />
      ) : null}
      {inSection || (hatchDown && byHatch.asked) ? (
        <Collapsible title={spots || byHatch.asked ? `Check on site: areas the app could not name (${inSection}${saidUnread ? `, ${saidUnread} answered` : ''})` : `Areas the app could not read (${inSection}${saidUnread ? `, ${saidUnread} answered` : ''})`}
                     colors={colors} isOpen={!isShut('unread', spots > 0 || byHatch.asked > 0)} onToggle={() => flip('unread', spots > 0 || byHatch.asked > 0)}>
          {hatchDown && byHatch.asked && !byHatch.lines.length ? (
            <View style={styles.gap2}>
              <StatusPill tone="warn">The questions about hatching did not load. The list itself is complete.</StatusPill>
              <PlanButton title="Try again" hint="Load the questions about hatching again" onPress={onHatch} style={styles.detailsTap} />
            </View>
          ) : null}
          {openHatch.map((q, n) => (
            <View key={q.id}>
              {n > 0 ? <Rule colors={colors} /> : null}
              {row(q)}
            </View>
          ))}
          {openHatch.length && inSection > openHatch.length ? <Rule colors={colors} /> : null}
          {byHatch.left.length ? <Covered down rows={byHatch.left} colors={colors} projectId={projectId} wide={wide} /> : null}
          {byHatch.left.length && openUnread.length ? <Rule colors={colors} /> : null}
          {openUnread.map((p, n) => (
            <View key={p.id}>
              {n > 0 ? <Rule colors={colors} /> : null}
              {row(p)}
            </View>
          ))}
        </Collapsible>
      ) : null}
      {usualLine ? <View><Rule colors={colors} />{row(usualLine)}</View> : null}
      {done.length || old.length ? (
        <View ref={answeredRef}>
          <Collapsible title={`Answered (${count.answered})`} colors={colors} isOpen={!isShut('answered', false)} onToggle={() => flip('answered', false)}>
            {done.map((i, n) => (
              <View key={i.id}>
                {n > 0 ? <Rule colors={colors} /> : null}
                <ProblemRow item={i} colors={colors} projectId={projectId} onSee={floors3d.includes(i.level) ? onSee : undefined} ask={ask} wide={wide} legend={legend}
                            open={seen === i.id} onOpen={() => { if (!locked()) setSeen(seen === i.id ? null : i.id); }} />
              </View>
            ))}
            {old.length ? (
              <View style={styles.gap2}>
                <Text style={[styles.small, styles.strong, { color: colors.text.primary }]}>Answered before, at places that are not in the list any more</Text>
                {old.map((k, n) => (
                  <Text key={`${k.title}-${n}`} selectable style={[styles.small, { color: colors.text.secondary }]}>
                    {`${plain(k.title)} ${plain(k.where)} ${saidLine(k)}${k.day ? ` (${k.day})` : ''}.${k.note ? ` "${k.note}"` : ''}`}
                  </Text>
                ))}
              </View>
            ) : null}
          </Collapsible>
        </View>
      ) : null}
      <View style={styles.panelFoot}>
        <PlanButton title="Download this list (Excel)" onPress={onDownload} busy={sheet.busy} disabled={!online}
                    icon={(c) => <Download size={20} color={c} />} />
      </View>
      {sheet.error ? <Text style={[styles.small, { color: colors.status.error }]}>{sheet.error}</Text> : null}
      {disagree.length ? (
        <Collapsible title={`Pipes, sleeves and columns that don't match (${disagree.length})`} colors={colors}>
          {disagree.map((r) => (
            <View key={r.id} style={styles.gap2}>
              <Text style={[styles.small, { color: colors.text.primary }]}>{whereWords(r)}</Text>
              <Text style={[styles.small, { color: colors.text.secondary }]}>{r.plain ? `${plain(r.plain)} ${plain(r.action)}`.trim() : `${disagreeLine(r) || 'Two drawings do not match here.'} Ask the engineer to look.`}</Text>
              <AskLater item={r} ask={ask} about={whereWords(r)} />
              {r.note ? <CardDetails text={plain(r.note)} about={whereWords(r)} colors={colors} /> : null}
            </View>
          ))}
        </Collapsible>
      ) : null}
      {floors.length || cov.coverage.length ? (
        <View ref={checkedAt}>
        <Collapsible title="What was checked" colors={colors} isOpen={seeChecked} onToggle={() => setSeeChecked((o) => !o)}>
          {compared.length ? (
            <Text style={[styles.small, { color: colors.text.primary }]}>{`Compared: ${compared.map(plain).join('; ')}.`}</Text>
          ) : null}
          <FloorLines floors={floorGroupsFor(clash, set)} never={floorLine ? '' : clash.neverChecked} colors={colors} />
          {cov.coverage.length ? (
            <PlanButton title={checkedDetail ? 'Hide detail' : 'More detail'} variant="plain" hint="What was checked on each floor"
                        onPress={() => setCheckedDetail((o) => !o)} style={styles.detailsTap} />
          ) : null}
          {checkedDetail ? (
            <View style={styles.panelBody}>
              {cov.common.length ? (
                <View style={styles.gap2}>
                  <Text style={[styles.small, styles.strong, { color: colors.text.primary }]}>On every floor</Text>
                  {cov.common.map((t, k) => (
                    <Text key={`m${k}`} style={[styles.small, { color: colors.text.secondary }]}>{`Not checked: ${plain(t)}`}</Text>
                  ))}
                </View>
              ) : null}
              {cov.coverage.map((c) => (
                <View key={c.id} style={styles.gap2}>
                  <Text style={[styles.small, styles.strong, { color: colors.text.primary }]}>
                    {`${levelLabel(c.level)}${c.typical.length > 1 ? ` (same plan for floors ${c.typical.join(', ')})` : ''}`}
                  </Text>
                  {c.checked.map((t, k) => (
                    <Text key={`c${k}`} style={[styles.small, { color: colors.text.primary }]}>{`Checked: ${plain(t)}`}</Text>
                  ))}
                  {c.notChecked.map((t, k) => (
                    <Text key={`n${k}`} style={[styles.small, { color: colors.text.secondary }]}>{`Not checked: ${plain(t)}`}</Text>
                  ))}
                </View>
              ))}
            </View>
          ) : null}
        </Collapsible>
        </View>
      ) : null}
      {folded.length || sens ? (
        <Collapsible title={folded.length ? `What we could not check (${folded.length})` : 'How sure is this?'}
                     colors={colors}>
          <ReasonRows rows={folded} colors={colors} />
          {sens ? <Text style={[styles.small, { color: colors.text.primary }]}>{sens}</Text> : null}
        </Collapsible>
      ) : null}
    </View>
  );
});

// Nobody waits for the 3D: once the page has settled and there IS a building to open, what its first picture needs comes down
// quietly (the 3D library, the model, the first floor's drawing), so the tap finds it here. Not on a phone told to save data.
function useWarmBuilding(track) {
  const url = track ? track.url : null;
  useEffect(() => {
    if (!url) return undefined;
    const t = setTimeout(() => { warmBuilding({ url, plans: track.floorPlans }); }, 400);
    return () => { clearTimeout(t); dropStage(); };
  }, [url]);
}

/** One line for every floor: what was checked, what was not and why. */
function FloorLines({ floors, never, colors }) {
  if (!floors.length) return null;
  return (
    <View style={styles.gap2}>
      {never ? <Text style={[styles.small, styles.strong, { color: colors.text.primary }]}>{never}</Text> : null}
      {floors.map((f) => (
        <Text key={`${f.track}-${f.text}`} style={[styles.small, { color: f.status === 'not_checked' ? colors.status.error : colors.text.primary }]}>
          {plain(f.text)}
        </Text>
      ))}
    </View>
  );
}

const calmScreen = () => {
  try { return !!window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (_e) { return false; }
};

// Only the page's own list is moved: scrollIntoView would also push the frame round it, and the top bar with it.
function toTopOfList(el) {
  let list = el.parentElement;
  while (list && !/auto|scroll/.test(window.getComputedStyle(list).overflowY)) list = list.parentElement;
  if (!list) return;
  list.scroll({ top: list.scrollTop + el.getBoundingClientRect().top - list.getBoundingClientRect().top - 4, behavior: calmScreen() ? 'auto' : 'smooth' });
}

// Making a window narrower or wider lays the whole page out afresh (the side menu comes or goes): what was open is open again.
let lastOpen = null;

// On a wide window: big, and never past the lower edge of a short one (the top bar and the panel's own heading take 172 above it).
const pictureHeight = (winH) => Math.max(260, Math.min(winH - 330, 780), Math.min(440, winH - 188));

const NEW_MS = 12000;      // how long "This is the new building." stands there
// A newer building is taken up by itself, on the floor that is open; somebody who walks in the old one is left there until the walk is over.
function useNewest(track, preparing) {
  const [walking, setWalking] = useState(false);
  const shown = useRef(track);
  if (!walking || !track || track.track !== shown.current.track) shown.current = track;
  const url = shown.current.url;
  const was = useRef({ url, preparing });
  const [isNew, setIsNew] = useState(false);
  useEffect(() => {
    const before = was.current;
    was.current = { url, preparing: preparing || (before.url === url ? before.preparing : null) };
    if (before.url === url || !before.preparing || preparing) return undefined;
    setIsNew(true);
    const t = setTimeout(() => setIsNew(false), NEW_MS);
    return () => { clearTimeout(t); setIsNew(false); };
  }, [url, preparing]);
  const old = !!track && track.url !== url;
  return { track: shown.current, setWalking, said: preparing || old ? PREPARING[preparing || 'yes'] : isNew ? PREPARING.done : '' };
}

function ModelPanel({ track: newest, preparing, projectName, colors, active, onRetry, floor, onFloor, floors, never, onProblems }) {
  const { height: winH } = useWindowDimensions();
  const { track, setWalking, said } = useNewest(newest, preparing);
  // The viewer draws its own floor picker, turn / zoom / start-over buttons, hint and
  // "not shown" line; this panel only gives it the file, the size and what the server left out.
  return (
    <View style={styles.panelBody}>
      {said ? <View accessibilityLiveRegion="polite"><StatusPill tone={said === PREPARING.failed ? 'warn' : said === PREPARING.done ? 'ready' : 'wait'}>{said}</StatusPill></View> : null}
      <ModelViewer
        url={track.url}
        level={floor}
        onLevelChange={onFloor}
        fileName={downloadName(projectName, '3d')}
        height={pictureHeight(winH)}
        refused={track.refused}
        levels={track.levels}
        notDrawn={track.notDrawn}
        scaleNote={track.scaleNote}
        typical={track.typical}
        doorMarks={track.doorMarks}
        ceiling={track.ceiling}
        noFall={track.noFall}
        notLooked={track.notLooked}
        alone={track.alone}
        drops={track.drops}
        onWalking={setWalking}
        floorPlans={track.floorPlans}
        fileBytes={track.bytes}
        onRetry={onRetry}
        active={active}
      />
      {/* (under the picture: the picture is as high as the window allows, pictureHeight) */}
      <PanelBeta />
      {floors.length ? (
        <Collapsible title="Pipes against structure, by floor" colors={colors}>
          <FloorLines floors={floors} never={never} colors={colors} />
          {onProblems ? <PlanButton title="Go to the problems to check" onPress={onProblems} style={styles.detailsTap} /> : null}
        </Collapsible>
      ) : null}
    </View>
  );
}

// The job's drawing files, each with what it says about itself.
function FileList({ files: all, colors }) {
  const files = all.filter((f) => !f.own_report);
  if (!files.length) return null;
  return (
    <GlassCard style={styles.cardGap} contentStyle={styles.hero} hoverEffect={false}>
      <Text style={[styles.panelTitle, { color: colors.text.primary }]}>Your drawing files</Text>
      {files.map((f, i) => (
        <View key={f.file_id} style={styles.gap2}>
          {i > 0 ? <Rule colors={colors} /> : null}
          <Text style={[styles.small, styles.strong, { color: colors.text.primary }]}>{f.name}</Text>
          <DrawingFileState file={f} />
        </View>
      ))}
    </GlassCard>
  );
}

// The phone's pages, each with the name that stands beside Back.
const SECTIONS = { quantities: 'Quantities', '3d': '3D building', problems: 'Problems to check', sleeves: 'Sleeve drawing',
  disagree: 'Drawings that disagree', files: 'Drawing files' };

//: from this width the menu stands beside the page it opens
const SIDE_BY_SIDE = 1000;

export default function ProjectPlanToolsScreen() {
  const router = useRouter();
  const { id: projectId, only, set: askedSet, floor: askedFloor } = useLocalSearchParams();
  // `?only=3d`: this page inside the phone app (src/components/ModelViewer.jsx). The building and nothing else.
  const alone = only === '3d' && Platform.OS === 'web';
  useEffect(() => { if (alone) sayPageIsUp(); }, [alone]);
  const { colors } = useTheme();
  const { user, isLoading: authLoading } = useAuth();
  const toast = useToast();
  // A laptop has room for the menu AND the page it opens, side by side; anything narrower shows one of the two.
  const wideWeb = useIsDesktop();
  const { width: pageW } = useWindowDimensions();
  const isDesktop = wideWeb && pageW >= SIDE_BY_SIDE;
  const { isOnline } = useNetworkStatus();
  const allowed = canUsePlanTools(user);
  const drawn = useAfterFirstPaint();
  const text = { color: colors.text.primary };

  // ── the parts: each loads and shows by itself ────────────────────────────
  // What this person saw here last time is shown at once, with its date, while the server is asked (see usePart).
  const who = allowed ? String((user && (user.id || user._id)) || '') : '';
  const kept = (part) => lastKey(who, projectId, part);
  const [projectRes, reloadProject] = usePart(
    useCallback(async () => (allowed ? openProject(projectId) : NOT_YET), [projectId, allowed]), isOnline,
    { key: kept('job') });
  const [modelPart, reloadModel] = usePart(
    useCallback(async () => (allowed ? planToolsAPI.model(projectId) : NOT_YET),
      [projectId, allowed]), isOnline, { key: kept('model'), shape: normalizeModel });
  const [clashPart, reloadClash] = usePart(
    useCallback(async () => (allowed ? planToolsAPI.clash(projectId) : NOT_YET),
      [projectId, allowed]), isOnline, { key: kept('clash'), shape: normalizeClash });
  // "What is this hatching?": asked for only where the list says that there is such a question.
  const hatchAsked = !!(clashPart.data && clashPart.data.hatchAsked && clashPart.data.hatchAsked.length);
  const [hatchPart, reloadHatch] = usePart(
    useCallback(async () => (allowed && hatchAsked ? planToolsAPI.hatchQuestions(projectId) : NOT_YET),
      [projectId, allowed, hatchAsked]), isOnline, { key: kept('hatch'), shape: normalizeHatch });
  const [readingPart, reloadReading] = usePart(
    useCallback(async () => (allowed ? readingSeen(projectId, await planToolsAPI.planReadingStatus(projectId)) : NOT_YET),
      [projectId, allowed]), isOnline, { key: kept('reading'), ok: readingAtRest });
  const [summaryPart, reloadSummary] = usePart(
    useCallback(async () => (allowed ? planToolsAPI.takeoffSummary(projectId) : NOT_YET), [projectId, allowed]), isOnline,
    { key: kept('takeoff') });
  // The sleeve drawing for the set picked below (its own first set until one is picked that it has).
  const [sleeveSet, setSleeveSet] = useState(null);
  const [sleevePart, reloadSleeves] = usePart(
    useCallback(async () => (allowed ? planToolsAPI.sleeves(projectId, sleeveSet) : NOT_YET), [projectId, allowed, sleeveSet]), isOnline);
  // The questions box needs its list too: asked for now, beside the rest, not after the reading's answer has come.
  // Not while the drawings are being read: those questions would be about the old ones.
  useEffect(() => { if (who && !alone && !readingRunning(projectId)) spotAhead(who, projectId).catch(() => {}); }, [who, projectId, alone]);
  // A reading that is going on is not a change to name: the box under this line shows how far it is.
  const running = !!(readingPart.data && readingPart.data.running);
  const fresh = freshLine([['Job details', projectRes], ['Drawings read', running ? null : readingPart], ['Quantities', summaryPart],
    ['3D building', modelPart], ['Problems to check', clashPart]], seenOn);
  const [filesPart, reloadFiles] = usePart(
    useCallback(async () => (allowed ? planToolsAPI.drawingFiles(projectId) : NOT_YET), [projectId, allowed]), isOnline);
  // Every part of the page: after an outage the warnings must come back with the numbers.
  const reloadAll = () => { reloadProject(); reloadReading(); reloadModel(); reloadClash(); reloadHatch(); reloadSummary(); reloadSleeves(); reloadFiles(); setLooks((n) => n + 1); };
  const [looks, setLooks] = useState(0);      // the two parts that load by themselves load again when this changes
  // Coming back to this screen (after answering the questions) asks for the counts again: the new lengths show at once.
  const seenBefore = useRef(false);
  useFocusEffect(useCallback(() => {
    if (seenBefore.current) reloadSummary();
    seenBefore.current = true;
  }, [reloadSummary]));
  const projectName = projectRes.data && projectRes.data.name ? String(projectRes.data.name) : '';
  const [takeoff, downloadTakeoff] = useWorkbook(projectId, 'takeoff.xlsx', projectName);
  const [takeoffPdf, downloadTakeoffPdf] = useWorkbook(projectId, 'takeoff.pdf', projectName);
  const [clashSheet, downloadClashSheet] = useWorkbook(projectId, 'plan-clash.xlsx', projectName);

  // Every place a reading is started or confirmed names the job.
  const job = jobLabel(projectRes.data);
  const jobWhy = projectRes.loadState === 'loading' ? 'Getting the name of this job.'
    : 'The name of this job did not load. Leave this screen and open it again.';
  const confirmBox = runConfirm(job);

  // THE BAR: one run from the tap on Upload to the last result, worked out by the server (src/hooks/useSetRun).
  const setRun = useSetRun(projectId, allowed);
  const lookAtRun = setRun.again;

  // A reading in progress is looked at again every 10 seconds (useReadingWatch, below), and so is one that waits its turn.
  const waiting = !!(readingPart.data && readingPart.data.queue && readingPart.data.queue.state === 'queued');
  // So is a start whose answer never came: the reading may have begun.
  const [runMessage, setRunMessage] = useState('');
  const [answerLost, setAnswerLost] = useState(false);
  useFollow(readingPart, waiting || answerLost || setRun.live, useCallback(() => { reloadReading({ quiet: true }); }, [reloadReading]));
  // A building that is being made is asked for until it is there. One that could not be made is tried again by every look: seldom.
  const making = modelPart.data && !modelPart.asOf ? modelPart.data.preparing : null;
  const lookAtModel = useCallback(() => { reloadModel({ quiet: true }); }, [reloadModel]);
  useFollow(modelPart, !!making && making !== 'failed', lookAtModel);
  useEffect(() => (making === 'failed' ? lookEvery(lookAtModel, 60000) : undefined), [making, lookAtModel]);
  // Bring a section opened from further up into view.
  const bodyRef = useRef(null);
  const showInView = useCallback((node) => {
    if (!node) return;
    if (node.getBoundingClientRect) { toTopOfList(node); return; }
    const page = bodyRef.current;
    if (page && node.measureLayout && page.getInnerViewRef) {
      node.measureLayout(page.getInnerViewRef(), (x, y) => page.scrollTo({ y, animated: true }), () => {});
    }
  }, []);
  // A file still being read is looked at again every 10 seconds.
  useFollow(filesPart, anyReading(filesPart.data),
            useCallback(() => { reloadFiles({ quiet: true }); reloadReading({ quiet: true }); }, [reloadFiles, reloadReading]));

  // A reading in progress is looked at again every 10 seconds. When one has ENDED, everything on this page that was asked
  // for before is about the old drawings: the results, the questions box and the drawings that disagree are asked for again.
  const ends = useReadingWatch(projectId, allowed, () => reloadReading({ quiet: true }));
  useEffect(() => {
    if (!ends) return;
    const after = answersIn();
    reloadModel({ after }); reloadClash({ after }); reloadHatch({ after }); reloadSummary({ after }); reloadSleeves({ after }); reloadFiles();
    setLooks((n) => n + 1);
  }, [ends, reloadModel, reloadClash, reloadHatch, reloadSummary, reloadSleeves, reloadFiles]);

  // Back from the questions, and something was answered there: the results and the questions box are asked for again, once
  // the last answer is in. If that one was not saved, it is said here: its own screen is gone.
  const answersSeen = useRef(answersWaiting() ? -1 : answersSent());
  useFocusEffect(useCallback(() => {
    if (!allowed || answersSeen.current === answersSent()) return;
    answersSeen.current = answersSent();
    const after = answersIn();
    if (answersWaiting()) {
      after.then((saved) => {
        if (!saved) toast?.error?.('Your last answer was not saved', 'The question is still open. Please answer it again.');
      });
    }
    reloadSummary({ after }); reloadModel({ after }); reloadClash({ after });
    setLooks((n) => n + 1);
  }, [allowed, reloadSummary, reloadModel, reloadClash])); // eslint-disable-line react-hooks/exhaustive-deps

  // ── which drawings: the latest unless somebody switches; one set at a time ─
  const model = modelPart.data;
  const clash = clashPart.data;
  const known = new Set();
  if (model && model.status === 'ready') model.tracks.forEach((t) => known.add(t.track));
  if (clash && clash.status === 'ready') clashTracks(clash.items).forEach((t) => known.add(t));
  const sleeves = sleevePart.data;
  ((sleeves && sleeves.sets) || []).forEach((s) => known.add(s.track));
  const sets = [...known];
  const [setKey, setSetKey] = useState(alone && askedSet ? String(askedSet) : null);
  const activeSet = sets.includes(setKey) ? setKey : defaultSet(sets);
  const choices = setOptions(sets);
  const sleeveWant = wantedSet(sleeves, activeSet);
  useEffect(() => { if (sleeveWant && sleeves.set !== sleeveWant) setSleeveSet(sleeveWant); }, [sleeveWant, sleeves]);

  // ── the three cards ──────────────────────────────────────────────────────
  const reading = describePlanReading(readingPart.data);
  const cardQ = quantitiesCard({ load: readingPart.loadState, reading,
                                takeoff: { load: summaryPart.loadState, data: summaryPart.data } });
  // The reading is FINISHED (it ran, and is not running now): a reason that came out of it will not change by waiting.
  const finished = readingPart.loadState === 'ok' && !!reading.hasData && !reading.running;
  const cardM = modelCard({ load: loadOf(modelPart), model, finished });
  const answers = useProblemAnswers({ who: alone ? '' : who, projectId, list: clash && clash.status === 'ready' ? clash : null, hatch: hatchAsked ? hatchPart.data : null, online: isOnline,
    onSettled: () => { reloadClash({ quiet: true }); if (hatchAsked) reloadHatch({ quiet: true }); } });       // every tap is in: the list, with what others answered meanwhile
  const cardP = problemsCard({ load: loadOf(clashPart), clash, set: activeSet, finished, answered: tally(clash, activeSet, answers.said) });
  const cardS = sleeveCard({ load: sleevePart.loadState, data: sleeves, running });
  const track = model && model.status === 'ready' ? (model.tracks.find((t) => t.track === activeSet) || null) : null;
  // Not from what was kept on this device: megabytes of a building that has changed since would come down for nothing.
  useWarmBuilding(cardM.canOpen && !modelPart.asOf ? track : null);
  if (track) learnFloors(track.levels.shown);       // the floors are called the same in the list as in the building
  // The date a result was made is said once: the header says when the drawings were read, so a result made the same
  // day does not repeat it.
  const readOn = reading && reading.updatedAt ? shortDate(reading.updatedAt) : null;
  // A result that is different from the one shown a moment ago says so on its own card as well.
  const dateNote = (card, part) => (part && part.changed && !part.asOf && !part.again ? (part.since === 'now' ? 'Updated' : 'Changed since your last visit')
    : card.note && readOn && card.note === `Updated ${readOn}` ? '' : card.note);

  // Which page is open. On a laptop one always is (the quantities, until somebody picks another).
  // (The new page is made while the old one is still there: `lastOpen` is only ever the old one's then, and is let go when a page is left.)
  const [picked, setPicked] = useState(() => (alone ? '3d' : lastOpen && lastOpen.job === projectId ? lastOpen.card : undefined));       // undefined = nobody chose yet
  useEffect(() => {
    const mine = { job: projectId, card: picked };
    lastOpen = mine;
    return () => { if (lastOpen === mine) lastOpen = null; };
  }, [projectId, picked]);
  // On a phone nothing opens by itself: the page is a short menu that fits the screen, and what is tapped is a page of its own.
  const opensItself = isDesktop ? 'quantities' : null;
  const openCard = isDesktop ? picked || opensItself : picked !== undefined ? picked : opensItself;
  const section = isDesktop ? null : openCard;
  const [disagreeing, setDisagreeing] = useState(0);
  const [disagreeSaid, setDisagreeSaid] = useState(0);
  const countDisagreeing = useCallback((places, answered = 0) => { setDisagreeing(places); setDisagreeSaid(answered); }, []);
  useEffect(() => {
    if (bodyRef.current && bodyRef.current.scrollTo) bodyRef.current.scrollTo({ y: 0, animated: false });
  }, [openCard, isDesktop]);
  // Android's Back closes the page that is open, only while this screen is the one in front: it stays there under Files.
  useFocusEffect(useCallback(() => {
    if (!section || Platform.OS === 'web') return undefined;
    const sub = BackHandler.addEventListener('hardwareBackPress', () => { setPicked(null); return true; });
    return () => sub.remove();
  }, [section]));
  // In a browser, Back does the same: it closes the page that is open (on a laptop the building, which gives its place back to the quantities),
  // and only the next Back leaves the job's page. The walk through the building has a step of its own before that (ModelViewer.web.jsx).
  useBackStep(Platform.OS === 'web' && !alone && (isDesktop ? picked === '3d' : Boolean(section)), () => setPicked(isDesktop ? undefined : null));
  const [seen3d, setSeen3d] = useState(false);
  useEffect(() => { if (openCard === '3d') setSeen3d(true); }, [openCard]);
  // A tap on the 3D card brings the building to the top of the screen: under a long list it would open out of sight.
  const box3d = useRef(null);
  const view3d = useRef(null);
  // (A page laid out anew because the window changed is no tap: the viewer itself brings the picture back when it was being looked at.)
  const tapped3d = useRef(false);
  const [brought, setBrought] = useState(0);       // somebody asked for the building from another place on this page: it comes to the top, open or not
  const has3d = seen3d && cardM.canOpen;
  useEffect(() => {
    if (!isDesktop || openCard !== '3d' || !has3d || !tapped3d.current || Platform.OS !== 'web') return undefined;
    const t = setTimeout(() => {
      tapped3d.current = false;
      const el = window.innerHeight < 520 && view3d.current ? view3d.current : box3d.current;      // a phone on its side has room for the picture only
      if (!el || !el.getBoundingClientRect) return;
      toTopOfList(el);
    }, 30);
    return () => clearTimeout(t);
  }, [openCard, has3d, brought]);
  // Read from what was tapped last, not from what is drawn: a second tap can come before the page has followed the first.
  const toggle = (name) => {
    tapped3d.current = name === '3d';                   // looked at only when the 3D card is the open one
    setPicked((p) => (!isDesktop && p === name ? null : name));
  };
  // THE BUTTON ANSWERS FIRST, THE LONG LIST FOLLOWS. What was tapped (the card's row, which drawings) changes at once, by
  // itself (useTapFirst); the page and the panel under it are built right after. For other drawings the old list is
  // dimmed for that moment, so it never stands there as the new one; a list that is being hidden just goes (dimming it
  // first took longer than taking it away).
  const openPanel = useDeferredValue(openCard);
  const panelSet = useDeferredValue(activeSet);
  const catchingUp = panelSet !== activeSet;
  // The floor a problem is on, shown in the building; the floor buttons there take over from it.
  const [floor3d, setFloor3d] = useState(alone && askedFloor ? String(askedFloor) : null);
  const see3d = useCallback((level = null) => {
    tapped3d.current = true;
    if (level) setFloor3d(level);
    setPicked('3d');
    setBrought((n) => n + 1);
  }, []);
  const has3dFloors = cardM.canOpen && track ? track.levels.shown : null;
  const floors3d = useMemo(() => (has3dFloors || []).map((l) => l.level), [has3dFloors]);

  const tapModel = () => {
    if (modelPart.loadState === 'failed' || modelPart.loadState === 'offline') { reloadModel(); return; }
    if (cardM.canOpen) toggle('3d');
  };
  const tapProblems = () => {
    if (clashPart.loadState === 'failed' || clashPart.loadState === 'offline') { reloadClash(); return; }
    if (cardP.canOpen) toggle('problems');
  };

  const tapSleeves = () => {
    if (sleevePart.loadState === 'failed' || sleevePart.loadState === 'offline') { reloadSleeves(); return; }
    if (cardS.canOpen) toggle('sleeves');
  };

  // ── reading the drawings: the one next step ──────────────────────────────
  const mayRun = canRunPlanReading(user);
  const [confirmRun, setConfirmRun] = useState(false);
  // The questions box (one dark button) is the next step while it is there; the Excel button is the dark one when it is not.
  const [askingQuestions, setAskingQuestions] = useState(false);
  const [starting, setStarting] = useState(false);
  const startReading = async () => {
    setConfirmRun(false);
    setStarting(true);
    setRunMessage('');
    setAnswerLost(false);
    let outcome;
    try {
      outcome = runOutcome(await planToolsAPI.runPlanReading(projectId), null, job);
    } catch (e) {
      outcome = runOutcome(null, e, job);
    }
    setStarting(false);
    const heading = runHeading(outcome, job);
    if (outcome.started) toast?.success?.(heading, outcome.text);
    else { toast?.error?.(heading, outcome.text); setRunMessage(`${heading}. ${outcome.text}`); setAnswerLost(!!outcome.lost); }
    reloadReading();
    lookAtRun();
  };
  // The line about a start goes when it is no longer true: a reading runs or waits, or the drawings are sorted.
  const sorting = reading.known ? reading.busyReindex : null;      // null: not known just now
  const wasSorting = useRef(sorting);
  useEffect(() => {
    if (runMessage && (running || waiting || (wasSorting.current && sorting === false))) { setRunMessage(''); setAnswerLost(false); }
    if (sorting !== null) wasSorting.current = sorting;
  }, [runMessage, running, waiting, sorting]);
  // No read button before the job's real reading state is known (readingPart.data is null until the answer comes).
  const hero = readingHero({ load: readingPart.loadState, reading, mayRun, online: isOnline, starting,
                             known: readingPart.data != null, job, jobWhy });
  const onHeroAction = (action) => {
    if (action === 'retry') { reloadAll(); return; }
    setConfirmRun(true);
  };

  // While a run goes on it says what happens, and the box offers a button only when the run waits for a person (a file
  // that did not come) or will not read the drawings by itself. A run that stopped before any reading says why.
  const run = setRun.run;
  const stoppedRun = !!run && run.state === 'stopped' && hero.kind === 'unread';
  const byHand = !!run && (run.state === 'waiting' || !run.reads_after) && ['unread', 'failed', 'problem'].includes(hero.kind);
  const showHero = hero.kind !== 'ready' && (!setRun.live || byHand);
  const comingWhen = partWhen(run, 'results');

  // What the next visit opens on before the app has started: only what the server has just said.
  const parts = [projectRes, readingPart, summaryPart, modelPart, clashPart];
  const settled = allowed && hero.kind === 'ready' && parts.every((p) => p.loadState === 'ok' && !p.asOf && !p.again);
  const refused = parts.some((p) => p.loadState === 'forbidden');
  useCover(who, projectId, 'plan-tools', refused ? false : !settled ? null : {
    title: projectName, page: 'Takeoff & Model',
    cards: [{ h: hero.title }, { h: 'Quantities', lines: cardQ.lines && cardQ.lines.length ? cardQ.lines : [cardQ.badge] }, { h: '3D building', lines: [cardM.badge] },
      { h: 'Problems to check', lines: [cardP.badge] }],
  });

  const pageWidth = { maxWidth: pageW >= 1680 ? 1480 : 1180, alignSelf: 'center', width: '100%' };      // on a big screen the building gets the room

  // Opened from a link there is no page before this one: Back then goes to the job.
  const goBack = () => (section ? setPicked(null) : backOr(router, `/project/${projectId}`));
  const brandRoom = useWordBackRoom(136);
  const cornerInset = useCornerInset();                 // the round settings button stands in this corner: the title ends before it
  const header = alone ? null : (
    <View style={styles.header}>
      <Pressable onPress={goBack} accessibilityRole="button" accessibilityLabel="Back" style={styles.backWord}>
        <ArrowLeft size={24} strokeWidth={2} color={text.color} />
        <Text style={[styles.label, text]}>Back</Text>
      </Pressable>
      {section ? <Text numberOfLines={2} accessibilityRole="header" style={[styles.sectionName, text, cornerInset]}>{SECTIONS[section]}</Text>
        : <HeaderBrand style={brandRoom} />}
    </View>
  );

  if (!allowed && authLoading) {
    return (
      <AnimatedBackground>
        <SafeAreaView style={styles.flex} edges={['top']}>
          {header}
          <ActivityIndicator style={styles.spinner} color={colors.primary} />
        </SafeAreaView>
      </AnimatedBackground>
    );
  }

  if (!allowed) {
    return (
      <AnimatedBackground>
        <SafeAreaView style={styles.flex} edges={['top']}>
          {header}
          <ScrollView contentContainerStyle={styles.body}>
            <View style={pageWidth}>
              <Text style={[styles.jobName, text]}>Takeoff &amp; Model</Text>
              <GlassCard style={styles.cardGap} contentStyle={styles.hero} hoverEffect={false}>
                <Text style={[styles.heroBody, text]}>
                  This is for company admins and project managers.
                </Text>
              </GlassCard>
            </View>
          </ScrollView>
        </SafeAreaView>
      </AnimatedBackground>
    );
  }

  // Before the drawings have ever been read, only the Start-here box and the three calm cards show.
  const firstTime = hero.kind === 'unread';
  const downloadsReady = cardQ.canOpen && isOnline;
  const downloadsWhy = downloadsWhyWords({ online: isOnline, load: readingPart.loadState, running: reading.running });
  const readyLine = hero.kind === 'ready' ? hero.title : null;
  // Said while the numbers are on the screen: files that are not in them, and a set that changed since.
  const missing = notInNumbers(filesPart.data);
  // not while one is running or in line: there is nothing to press
  const changed = running || reading.queued ? '' : changedSentence(filesPart.data);
  // The files did not answer while numbers are on the page, the last reading's or older ones: whether the drawings
  // changed is not known, and nothing here says all is well.
  const unchecked = reading.hasData && filesPart.data == null && ['failed', 'offline'].includes(filesPart.loadState);
  const update = updateButton(hero);
  const drawingFiles = (filesPart.data && filesPart.data.files) || [];
  // The files the list on this page already says are not in the numbers, each with why.
  const listedFiles = needsLooking(filesPart.data) ? namesSaid(filesPart.data) : [];


  // The opened results. On a desktop they sit under the three cards (`last` puts them there); on a phone each sits right UNDER the card that was
  // tapped, so what was opened is on the screen where the thumb is, not pages further down. One place in the tree for both:
  // the page's order is the same at every width, for the eye and for a screen reader.
  const panel3d = has3d ? (
    <View ref={box3d} style={[styles.fullWidth, openCard === '3d' ? null : styles.hidden]}>
      <OpenPanel title="The building" wide={isDesktop} colors={colors}
                 icon={<Box size={26} color={colors.primary} />}>
        {track ? (
          <View ref={view3d}>
            <ModelPanel key={track.track} track={track} preparing={modelPart.asOf ? null : model.preparing || null} projectName={projectName} colors={colors}
                        active={openCard === '3d'} onRetry={reloadModel} floor={floor3d} onFloor={setFloor3d}
                        floors={floorGroupsFor(clash, activeSet)} never={floorSummaryFor(clash, activeSet) || (clash ? clash.neverChecked : '')} onProblems={cardP.canOpen ? () => setPicked('problems') : null} />
          </View>
        ) : (
          <Text style={[styles.body2, text]}>{`No 3D building for the ${trackLabel(activeSet).toLowerCase()} yet.`}</Text>
        )}
      </OpenPanel>
    </View>
  ) : null;
  const panelProblems = drawn && openPanel === 'problems' && cardP.canOpen && clash ? (
    <View style={[styles.fullWidth, catchingUp ? styles.dim : null]}>
      <OpenPanel title="Problems to check" wide={isDesktop} colors={colors}
                 icon={<AlertTriangle size={26} color={colors.state.attention} />}>
        <ProblemsPanel clash={clash} set={panelSet} colors={colors}
                       onDownload={downloadClashSheet} sheet={clashSheet} online={isOnline} projectId={projectId} onShow={showInView}
                       floors3d={floors3d} onSee={see3d} answers={answers}
                       hatch={hatchAsked ? hatchPart.data : null} hatchDown={hatchAsked && !hatchPart.data && hatchPart.loadState !== 'loading'} onHatch={reloadHatch} />
      </OpenPanel>
    </View>
  ) : null;

  const panelSleeves = drawn && openPanel === 'sleeves' && cardS.canOpen && sleeves ? (
    <View style={styles.fullWidth}>
      <OpenPanel title="Sleeve drawing" wide={isDesktop} colors={colors}
                 icon={<PencilRuler size={26} color={colors.primary} />}>
        {sleeves.status === 'not_asked' ? <SleeveAsk projectId={projectId} data={sleeves} online={isOnline} onAsked={reloadSleeves} /> : <SleeveDrawing key={String(sleeves.set)} projectId={projectId} data={sleeves} set={sleeves.set} online={isOnline}
                       from={choices.length > 1 ? trackLabel(sleeves.set) : ''}
                       deliver={(name) => deliverWorkbook(projectId, name)} onChanged={reloadSleeves} who={who} onShow={showInView} />}
      </OpenPanel>
    </View>
  ) : null;

  // ── the pieces both layouts are made of ───────────────────────────────────
  const tileQuantities = <Only on={[readingPart, summaryPart, takeoff, takeoffPdf, askingQuestions, isOnline, colors, isDesktop, looks, projectName]} draw={() => <ResultTile
                icon={(c) => <FileSpreadsheet size={26} color={c} />}
                title="Quantities"
                meaning="Download the Excel list of what the drawings show."
                card={cardQ}
                note={dateNote(cardQ, summaryPart) || (cardQ.canOpen ? '' : comingWhen)}
                busy={takeoff.busy}
                busyText="Getting the Excel list..."
                colors={colors}
                lead={(
                <View style={[styles.dlRow, isDesktop && styles.dlSide]}>
                  <PlanButton big variant={askingQuestions ? 'tonal' : 'primary'} title="Download Excel" disabled={!downloadsReady} busy={takeoff.busy}
                              hint={downloadsReady ? 'Download Excel' : `Download Excel. ${downloadsWhy}`}
                              onPress={downloadTakeoff} icon={(c) => <Download size={20} color={c} />} />
                  <PlanButton big title="Download PDF" disabled={!downloadsReady} busy={takeoffPdf.busy}
                              hint={downloadsReady ? 'Download PDF' : `Download PDF. ${downloadsWhy}`}
                              onPress={downloadTakeoffPdf} icon={(c) => <FileText size={20} color={c} />} />
                </View>
                )}
              >
                {cardQ.retry ? <PlanButton title="Try again" onPress={() => reloadSummary()} /> : null}
                {!downloadsReady && !(comingWhen && isOnline && !cardQ.canOpen) ? <Text style={[styles.small, { color: colors.text.secondary }]}>{downloadsWhy}</Text> : null}
                {takeoff.error ? <Text style={[styles.small, { color: colors.status.error }]}>{takeoff.error}</Text> : null}
                {takeoffPdf.error ? <Text style={[styles.small, { color: colors.status.error }]}>{takeoffPdf.error}</Text> : null}
                {downloadsReady ? (
                  <TakeoffPick projectId={projectId} again={looks} online={isOnline} errorText={downloadErrorText}
                               deliver={(name, only) => deliverWorkbook(projectId, name, projectName, only)} />) : null}
                {cardQ.lines && cardQ.lines.length ? (
                  <View style={[styles.tradeLines, isDesktop && styles.tradeCols]}>
                    {cardQ.lines.map((l) => <TradeLine key={l} line={l} colors={colors} wide={isDesktop} />)}
                  </View>
                ) : null}
                {cardQ.canOpen && summaryPart.data && summaryPart.data.being_updated ? <StatusPill tone="wait">{summaryPart.data.being_updated}</StatusPill> : null}
                {cardQ.canOpen && summaryPart.data && summaryPart.data.finishes ? (
                  <Text selectable style={[styles.small, { color: colors.text.secondary }]}>{summaryPart.data.finishes}</Text>
                ) : null}
                {cardQ.wallLines && cardQ.wallLines.length ? (
                  <Collapsible title={`Walls, floor by floor (${cardQ.wallLines.length})`} colors={colors}>
                    <View style={[styles.tradeLines, isDesktop && styles.tradeCols]}>
                      {cardQ.wallLines.map((l) => <TradeLine key={l} line={l} colors={colors} wide={isDesktop} />)}
                    </View>
                  </Collapsible>
                ) : null}
                {cardQ.leftOut && cardQ.leftOut.total > 0 ? <LeftOut info={cardQ.leftOut} colors={colors} onAsk={askingQuestions ? () => router.push(`/projects/${projectId}/plan-questions`) : null} /> : null}
              </ResultTile>} />;
  const tileModel = drawn || isDesktop ? <Only on={[modelPart, readingPart, openCard, firstTime, colors, isDesktop]} draw={() => <ResultTile
                icon={(c) => <Box size={26} color={c} />}
                title="3D building"
                meaning="See the building floor by floor."
                card={cardM}
                detail={firstTime ? '' : cardM.detail}
                note={dateNote(cardM, modelPart) || (cardM.canOpen ? '' : comingWhen)}
                open={cardM.canOpen && modelPart.loadState === 'ok' ? openCard === '3d' : undefined}
                openWord="Open the 3D building"
                closeWord="Close the 3D building"
                onPress={cardM.canOpen || ['failed', 'offline'].includes(modelPart.loadState) ? tapModel : undefined}
                colors={colors}
              />} /> : null;
  const tileProblems = drawn || isDesktop ? <ResultTile
                icon={(c) => <AlertTriangle size={26} color={c} />}
                title="Problems to check"
                meaning={problemsMeaning(clash)}
                card={cardP}
                detail={firstTime ? '' : cardP.detail}
                note={dateNote(cardP, clashPart) || (cardP.canOpen ? '' : comingWhen)}
                open={cardP.canOpen && clashPart.loadState === 'ok' ? openCard === 'problems' : undefined}
                openWord="See the list"
                closeWord="Hide the list"
                onPress={cardP.canOpen || ['failed', 'offline'].includes(clashPart.loadState) ? tapProblems : undefined}
                colors={colors}
              >
                {/* What was not checked belongs to THIS card, so it sits inside it. */}
                {!firstTime && clashPart.loadState === 'ok' && clash && clash.status !== 'ready' && clash.notChecked.length ? (
                  <Collapsible title={`What we could not check (${clash.notChecked.length})`} colors={colors}>
                    <ReasonRows rows={clash.notChecked} colors={colors} />
                  </Collapsible>
                ) : null}
              </ResultTile> : null;
  const tileSleeves = drawn || isDesktop ? <ResultTile
                icon={(c) => <PencilRuler size={26} color={c} />}
                title="Sleeve drawing"
                meaning="Where the holes for the pipes go, floor by floor. A draft for the engineer."
                card={cardS}
                note={dateNote(cardS, sleevePart) || (cardS.canOpen ? '' : comingWhen)}
                open={cardS.canOpen && sleevePart.loadState === 'ok' ? openCard === 'sleeves' : undefined}
                openWord="See the drawing"
                closeWord="Close the drawing"
                onPress={cardS.canOpen || ['failed', 'offline'].includes(sleevePart.loadState) ? tapSleeves : undefined}
                colors={colors}
              /> : null;
  const offlineBar = !isOnline ? (
              <View style={[styles.row, styles.offlineBar, { backgroundColor: colors.status.warningBg }]}>
                <CloudOff size={22} color={colors.text.primary} />
                <Text style={[styles.body2, styles.grow, { color: colors.text.primary }]}>You are offline. Connect to the internet to see the newest.</Text>
              </View>
            ) : null;
  const nextStep = (
    <>
            {setRun.live || stoppedRun ? <ReadingProgress run={setRun.run} job={job} mayLeaveOut={mayRun} onChanged={setRun.again} /> : null}
            {showHero ? <Hero hero={hero} onAction={onHeroAction} colors={colors} isDesktop={isDesktop} /> : null}
            {runMessage ? <Text style={[styles.body2, styles.errLine, { color: colors.status.error }]}>{runMessage}</Text> : null}
            {readingPart.loadState === 'ok' && officeText(reading.technical)
              ? <CardDetails text={officeText(reading.technical)} colors={colors} about="the last reading" label="More detail about the last reading" /> : null}

            {/* a file added, replaced or deleted after the reading */}
            <DrawingsChanged sentence={changed}
              buttonLabel={mayRun ? 'Update from drawings' : ''}
              onPress={() => setConfirmRun(true)} busy={starting}
              disabled={update.disabled}
              why={!mayRun ? 'Ask a company admin to update from drawings.' : update.why} />
            <DrawingsChanged sentence={unchecked && isOnline ? 'The app could not check if the drawings changed.' : ''}
              buttonLabel="Check again" onPress={reloadAll} />
            {isOnline && !setRun.live && projectRes.loadState === 'ok' ? <DrawingsAddressLine project={projectRes.data} onChanged={() => reloadProject()} /> : null}
    </>
  );
  const questionsBox = hero.kind === 'ready' && !(setRun.live && run.step === 'questions') ? <PlanQuestionsBanner projectId={projectId} allowed={allowed} onShown={setAskingQuestions} again={looks} /> : null;
  const readAgain = (
    <>
            {hero.kind === 'ready' && hero.again && !readingPart.asOf ? (
              <View style={[styles.againBlock, { borderTopColor: colors.border.subtle }]}>
                <Text style={[styles.small, styles.againWords, { color: colors.text.secondary }]}>
                  Added or changed drawings? Read them again to bring these lists up to date.
                </Text>
                <PlanButton title={hero.again.label} onPress={() => setConfirmRun(true)}
                            disabled={hero.again.disabled} busy={hero.again.busy}
                            icon={(c) => <RefreshCw size={20} color={c} />} />
              </View>
            ) : null}
            {hero.kind === 'ready' && hero.again && hero.again.disabled && hero.again.why ? <Text style={[styles.small, { color: colors.text.secondary }]}>{hero.again.why}</Text> : null}
            {hero.kind === 'ready' && hero.note ? <Text style={[styles.body2, { color: colors.text.secondary }]}>{hero.note}</Text> : null}
    </>
  );

  // ── A PHONE: a short menu that fits one screen; what is tapped is a page of its own with Back at the top. ──
  const toSection = (name) => () => { tapped3d.current = name === '3d'; setPicked(name); };
  const filesWarn = !!missing.gaps || needsLooking(filesPart.data);
  const setSwitch = choices.length > 1 && !alone ? (
    <Segmented label="Which drawings?" value={activeSet} onChange={setSetKey} minWidth={130}
               options={choices.map((c) => ({ key: c.track, label: c.label }))} style={styles.cardGap} />
  ) : null;
  const canShow = !!has3dFloors;
  const ownPage3d = section === '3d' && canShow && Platform.OS !== 'web' ? (
    <View style={styles.flex}>
      {setSwitch}
      <ModelViewer projectId={projectId} set={activeSet} level={floor3d} />
    </View>
  ) : null;
  const at = (name) => (isDesktop ? openCard === name : undefined);
  const menuRows = (
    <GlassCard style={styles.cardGap} contentStyle={styles.menu} hoverEffect={false}>
        <MenuRow first chosen={at('quantities')} colors={colors} title="Quantities" status={firstSentence(cardQ.badge)} warn={cardQ.tone === 'warn' || cardQ.tone === 'stop'}
                 icon={(c) => <FileSpreadsheet size={24} color={c} />} onPress={toSection('quantities')} />
        <MenuRow chosen={at('3d')} colors={colors} title="3D building" warn={cardM.tone === 'warn' || cardM.tone === 'stop'}
                 status={canShow && floors3d.length ? `${floors3d.length} floor${floors3d.length === 1 ? '' : 's'} to look at` : firstSentence(cardM.badge)}
                 icon={(c) => <Box size={24} color={c} />} onPress={toSection('3d')} />
        <MenuRow chosen={at('problems')} colors={colors} title="Problems to check" status={firstSentence(cardP.badge)} warn={cardP.tone === 'warn' || cardP.tone === 'stop'}
                 icon={(c) => <AlertTriangle size={24} color={c} />} onPress={toSection('problems')} />
        <MenuRow chosen={at('sleeves')} colors={colors} title="Sleeve drawing" status={firstSentence(cardS.badge)} warn={cardS.tone === 'warn' || cardS.tone === 'stop'}
                 icon={(c) => <PencilRuler size={24} color={c} />} onPress={toSection('sleeves')} />
        {disagreeing ? (
          <MenuRow chosen={at('disagree')} colors={colors} title="Drawings that disagree" status={disagreeing > 0 ? toCheckWords({ open: disagreeing - disagreeSaid, answered: disagreeSaid }) || `${disagreeing} to look at` : 'Not compared yet'}
                   icon={(c) => <FileWarning size={24} color={c} />} onPress={toSection('disagree')} />) : null}
        <MenuRow chosen={at('files')} colors={colors} title="Drawing files" warn={filesWarn}
                 status={missing.gaps ? 'Some drawings are not in the numbers' : needsLooking(filesPart.data) ? 'Some need a look'
                   : drawingFiles.length ? `${drawingFiles.length} file${drawingFiles.length === 1 ? '' : 's'}` : ''}
                 icon={(c) => <Files size={24} color={c} />} onPress={toSection('files')} />
      </GlassCard>
  );
  const jobHead = (
      <View style={styles.phoneHead}>
        {projectName ? <Text style={[styles.phoneName, text]}>{typedName(projectName)}</Text>
          : projectRes.loadState === 'loading' ? <View style={[styles.jobNameWait, { backgroundColor: colors.border.medium }]} />
            : <Text style={[styles.phoneName, text]}>This job</Text>}
        <Text style={[styles.small, { color: colors.text.secondary }]}>{readyLine || 'Takeoff & Model'}</Text>
      </View>
  );
  const phoneMenu = (
    <>
      {jobHead}
      {offlineBar}
      {fresh && (fresh.kind === 'unchecked' || fresh.kind === 'changed') ? (
        <View style={styles.cardGap}><FreshLine line={fresh} colors={colors} online={isOnline} onRetry={reloadAll} quiet={running} /></View>) : null}
      {nextStep}
      {questionsBox}
      {menuRows}
      <BetaLine />
    </>
  );
  const phoneFiles = openCard === 'files' ? (
    <View style={styles.phoneGap}>
      {!missing.words ? null : missing.gaps ? <StatusPill tone="warn">{missing.words}</StatusPill> : <Text style={[styles.body2, text]}>{missing.words}</Text>}
      <FileList files={drawingFiles} colors={colors} />
      <ScanNotice projectId={projectId} version={`${hero.kind} ${looks}`} listed={namesSaid(filesPart.data)} />
      <PlanButton big title="Add or change files" onPress={() => router.push(`/projects/${projectId}/files`)} />
      {readAgain}
    </View>
  ) : null;
  const waiting3d = alone && section === '3d' && modelPart.loadState === 'loading';
  const page = openCard;
  const pages = (
    <>
      {isDesktop ? null : page && !['files', 'quantities', 'disagree'].includes(page) ? setSwitch : null}
      {page === 'quantities' ? tileQuantities : null}
      {page === 'problems' ? (cardP.canOpen && clash ? panelProblems || <ActivityIndicator color={colors.primary} /> : tileProblems) : null}
      {page === 'sleeves' ? (cardS.canOpen && sleeves ? panelSleeves || <ActivityIndicator color={colors.primary} /> : tileSleeves) : null}
      {waiting3d ? <ActivityIndicator style={styles.spinner} color={colors.primary} /> : page === '3d' && !canShow ? tileModel : null}
      {Platform.OS === 'web' ? panel3d : null}
      {phoneFiles}
      {drawn && hero.kind === 'ready' && !alone ? (
        <View style={page === 'disagree' ? null : styles.hidden}>
          <DrawingsDisagree projectId={projectId} allowed={allowed} again={looks} onCount={countDisagreeing} who={who} online={isOnline} onShow={showInView} />
        </View>
      ) : null}
    </>
  );
  const phonePage = isDesktop ? null : (
    <View style={styles.fullWidth}>
      {page ? null : phoneMenu}
      {pages}
    </View>
  );
  // ── A LAPTOP: the same menu down the left side, and beside it the page it opened. Each scrolls by itself. ──
  const sideBySide = !isDesktop ? null : (
    <View style={[styles.sides, pageWidth]}>
      {alone ? null : (
        <ScrollView style={styles.side} contentContainerStyle={styles.sideIn}>
          {jobHead}
          {setSwitch}
          {menuRows}
          <BetaLine />
        </ScrollView>
      )}
      <ScrollView ref={bodyRef} style={styles.main} contentContainerStyle={styles.mainIn}>
        {offlineBar}
        {fresh ? <View style={styles.cardGap}><FreshLine line={fresh} colors={colors} online={isOnline} onRetry={reloadAll} quiet={running} /></View> : null}
        {nextStep}
        {missing.gaps && page !== 'files' ? <View style={styles.cardGap}><StatusPill tone="warn">{missing.words}</StatusPill></View> : null}
        {page === 'quantities' ? questionsBox : null}
        {firstTime && page === 'quantities' ? null : pages}
      </ScrollView>
    </View>
  );

  return (
    <AnimatedBackground>
      <SafeAreaView style={styles.flex} edges={['top']}>
        {header}
        {isDesktop ? null : ownPage3d || (
          <ScrollView ref={bodyRef} contentContainerStyle={alone ? styles.bodyAlone : styles.bodyPhone}>{phonePage}</ScrollView>
        )}
        {sideBySide}
      </SafeAreaView>
      <ConfirmDialog
        visible={confirmRun && !!confirmBox}
        destructive={false}
        {...(confirmBox || {})}
        onConfirm={startReading}
        onCancel={() => setConfirmRun(false)}
      />
    </AnimatedBackground>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  grow: { flex: 1, ...LONGEST_WORD },
  words: wordColumn(150),
  jobWords: wordColumn(220),
  switchWords: wordColumn(260),
  againWords: wordColumn(240),
  spinner: { marginTop: spacing.xl },
  header: { flexDirection: 'row', alignItems: 'center', gap: spacing.md,
            paddingHorizontal: spacing.lg, paddingVertical: spacing.sm },
  backWord: { minHeight: 52, minWidth: 96, paddingRight: spacing.md, flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  body: { padding: spacing.lg, paddingBottom: spacing.xl * 2 },
  cardGap: { marginBottom: spacing.md },
  panelGap: { marginTop: spacing.md, marginBottom: spacing.md },
  band: { padding: spacing.md },
  bodyPhone: { padding: spacing.md, paddingBottom: spacing.xl * 2 },
  bodyAlone: { paddingHorizontal: spacing.sm, paddingBottom: spacing.xl },
  sectionName: { flex: 1, fontSize: 20, lineHeight: 24, fontWeight: '800', letterSpacing: -0.3, textAlign: 'right', ...LONGEST_WORD },
  phoneHead: { marginBottom: spacing.md },
  phoneName: { fontSize: 24, lineHeight: 30, fontWeight: '800', letterSpacing: -0.4 },
  menu: { paddingHorizontal: spacing.md },
  menuRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.md, minHeight: 76, paddingVertical: spacing.sm },
  menuChosen: { borderLeftWidth: 4, borderRadius: 12, paddingLeft: spacing.sm, marginLeft: -spacing.sm },
  menuWords: { flex: 1, minWidth: 0 },
  sides: { flex: 1, flexDirection: 'row', gap: spacing.lg, paddingHorizontal: spacing.lg },
  side: { width: 330, flexGrow: 0, flexShrink: 0 },
  sideIn: { paddingBottom: spacing.xl },
  main: { flex: 1, minWidth: 0 },
  mainIn: { paddingBottom: spacing.xl * 2 },
  menuTitle: { fontSize: 19, lineHeight: 24, fontWeight: '800', letterSpacing: -0.2 },
  menuStatus: { fontSize: 16, lineHeight: 21, marginTop: 1 },
  phoneGap: { gap: spacing.md },
  bandRow: { flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap', gap: spacing.md },
  jobName: { fontSize: 28, lineHeight: 34, fontWeight: '800', letterSpacing: -0.6 },
  jobNameWait: { height: 30, width: '60%', borderRadius: 8, opacity: 0.5, marginBottom: 4 },
  title: { fontSize: 18, lineHeight: 24, fontWeight: '600' },
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  rowWrap: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.sm },
  body2: { fontSize: 18, lineHeight: 26 },
  small: { fontSize: 16, lineHeight: 24 },
  freshLine: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, minHeight: 48, marginTop: spacing.sm, borderRadius: 12, paddingHorizontal: spacing.sm },
  dim: { opacity: 0.4 },
  freshIcon: { width: 24, alignItems: 'center' },
  strong: { fontWeight: '700' },
  label: { fontSize: 18, fontWeight: '700' },
  gap2: { gap: 2, marginBottom: spacing.sm },
  tradeLines: { gap: spacing.sm },
  tradeCols: { flexDirection: 'row', flexWrap: 'wrap' },
  tradeHalf: { flexGrow: 1, flexBasis: 360 },
  tradeLine: { borderRadius: 12, paddingHorizontal: spacing.md, paddingVertical: spacing.sm },
  tradeHead: { fontWeight: '800' },
  offlineBar: { borderRadius: 14, paddingHorizontal: spacing.md, paddingVertical: spacing.sm, marginBottom: spacing.md, minHeight: 48 },
  switchBlock: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.md, marginTop: spacing.sm, marginBottom: spacing.md },
  switchTrack: { flexGrow: 1, flexShrink: 1, flexBasis: 330, maxWidth: 520 },
  hero: { padding: spacing.lg, gap: spacing.md },
  heroTop: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.md },
  heroTitle: { fontSize: 24, lineHeight: 30, fontWeight: '800', letterSpacing: -0.3 },
  heroBody: { fontSize: 18, lineHeight: 27, marginTop: 4, maxWidth: 680 },
  heroAction: { gap: spacing.sm, alignItems: 'flex-start' },
  heroButtonDesktop: { minWidth: 320 },
  heroButtonPhone: { alignSelf: 'stretch' },
  tiles: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.lg, alignItems: 'flex-start', marginBottom: spacing.md },
  tileSlot: { width: '100%' },
  // One column on a phone: the width is the card's own, and its height is whatever it holds (a basis of 300 would be a height here).
  tileSlotPhone: { flexBasis: 'auto', flexGrow: 0, minWidth: 0, width: '100%' },
  tileBody: { flexGrow: 1, padding: spacing.lg, gap: spacing.md },
  tileHead: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.md },
  tileTitle: { fontSize: 22, lineHeight: 28, fontWeight: '800', letterSpacing: -0.3 },
  tileMeaning: { fontSize: 16, lineHeight: 24, marginTop: 2 },
  statusLine: { gap: spacing.xs },
  tileNote: { fontSize: 16, lineHeight: 24 },
  dlRow: { gap: spacing.sm, marginTop: spacing.xs },
  dlSide: { flexDirection: 'row', flexWrap: 'wrap' },
  openRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', minHeight: 48,
             borderTopWidth: 1, paddingTop: spacing.sm, marginTop: 'auto' },
  openText: { fontSize: 18, fontWeight: '700', flexShrink: 1, ...LONGEST_WORD },
  errLine: { marginBottom: spacing.sm, marginTop: spacing.xs },
  panel: { overflow: 'visible', padding: spacing.md },
  panelHead: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.sm, marginBottom: spacing.md },
  panelTitle: { fontSize: 21, fontWeight: '800', letterSpacing: -0.3 },
  panelBody: { gap: spacing.md },
  panelFoot: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  afterTiles: { marginTop: spacing.md },
  hidden: { display: 'none' },
  fullWidth: { width: '100%' },
  tilesPhone: { flexDirection: 'column', alignItems: 'stretch', gap: spacing.md },
  floorHead: { fontSize: 20, fontWeight: '800', marginTop: spacing.md, marginBottom: spacing.xs },
  rule: { height: 1 },
  problemWrap: { paddingVertical: spacing.sm },
  problem: { flexDirection: 'row', gap: spacing.md },
  problemHead: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, minHeight: 56, borderRadius: 10 },
  problemOpen: { gap: spacing.md, paddingTop: 4 },
  twoCols: { flexDirection: 'row', gap: spacing.lg, paddingTop: spacing.sm },
  colPicture: { flex: 3, minWidth: 0 },
  colWords: { flex: 2, minWidth: 320, gap: spacing.md },
  sev: { width: 4, borderRadius: 2 },
  problemBody: { gap: 6 },
  problemLine: { fontSize: 18, fontWeight: '700', lineHeight: 26 },
  cardDetails: { marginTop: spacing.xs },
  detailsTap: { minHeight: 48, paddingHorizontal: spacing.sm, alignSelf: 'flex-start' },
  detailRows: { gap: 6, padding: spacing.md, borderRadius: 12 },
  collapsible: { borderRadius: 14 },
  collapsibleHead: { minHeight: 56, flexDirection: 'row', alignItems: 'center', gap: spacing.sm, paddingHorizontal: spacing.md },
  collapsibleBody: { gap: spacing.sm, paddingHorizontal: spacing.md, paddingBottom: spacing.md },
  againBlock: { marginTop: spacing.xl, paddingTop: spacing.lg, borderTopWidth: 1, gap: spacing.md,
                flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' },
});
