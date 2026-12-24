import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  View, StyleSheet, ScrollView, Pressable, ActivityIndicator, Platform, useWindowDimensions,
} from 'react-native';
import Text from '../../../src/components/PlanText';
import { useRouter, useLocalSearchParams } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import * as FileSystem from 'expo-file-system/legacy';
import * as Sharing from 'expo-sharing';
import {
  ArrowLeft, FileSpreadsheet, FileText, Box, AlertTriangle, ChevronDown, ChevronUp, CloudOff, Download, RefreshCw, X,
} from 'lucide-react-native';
import AnimatedBackground from '../../../src/components/AnimatedBackground';
import { GlassCard } from '../../../src/components/GlassCard';
import ConfirmDialog from '../../../src/components/ConfirmDialog';
import { SoftBox } from '../../../src/components/SoftPanel';
import {
  PlanButton, StatusPill, Segmented, SectionHeading, IconTile, useWash,
} from '../../../src/components/PlanUI';
import HeaderBrand from '../../../src/components/HeaderBrand';
import { useWordBackRoom } from '../../../src/components/CornerInset';
import ModelViewer from '../../../src/components/ModelViewer';
import { dropStage, warmBuilding } from '../../../src/components/modelViewerWarm';
import { learnFloors } from '../../../src/components/modelViewerWords';
import { backOr } from '../../../src/utils/goBack';
import PlanQuestionsBanner from '../../../src/components/PlanQuestionsBanner';
import DrawingsDisagree from '../../../src/components/DrawingsDisagree';
import ReadingProgress from '../../../src/components/ReadingProgress';
import { DrawingsChanged, DrawingFileState } from '../../../src/components/DrawingFiles';
import { failedLine, missingLine, needsLooking, anyReading, changedSentence } from '../../../src/utils/drawingFiles';
import { useToast } from '../../../src/components/Toast';
import apiClient, { getToken, planToolsAPI, projectsAPI } from '../../../src/utils/api';
import { useAuth } from '../../../src/context/AuthContext';
import { useTheme } from '../../../src/context/ThemeContext';
import { useIsDesktop } from '../../../src/hooks/useIsDesktop';
import { useNetworkStatus } from '../../../src/hooks/useNetworkStatus';
import { spacing } from '../../../src/styles/theme';
import { LONGEST_WORD, typedName, wordColumn } from '../../../src/styles/wordWidth';
import {
  canUsePlanTools, canRunPlanReading, normalizeModel, normalizeClash, classifyFailure,
  clashStatusLabel, readingTone, filterClash, clashTracks, levelLabel, sortLevels, plainPart, describePlanReading,
  runOutcome, runHeading, updateButton, runConfirm, jobLabel, downloadErrorText, trackLabel, CLASH_STATUS, readingHero, plainReasonRows,
  setOptions, defaultSet, NOT_YET, settlePart, startPart, officeText, downloadsWhy as downloadsWhyWords,
  quantitiesCard, modelCard, problemsCard, meetsLine, whereWords, placeWords, disagreeLine, floorsLine, floorCount, itemDetails, groupByFloor, pageGroups,
  plain, marginLine, shortDate,
} from '../../../src/utils/planTools';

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

// ── one part's fetch: loading | ok | unavailable | forbidden | offline | failed ─
function usePart(load, online) {
  const [part, setPart] = useState({ loadState: 'loading', data: null });
  const loadRef = useRef(load);
  loadRef.current = load;
  const seq = useRef(0);
  // `quiet`: one of the looks every few seconds, which leaves on the page what is there until its answer comes.
  const run = useCallback(async (quiet) => {
    const n = (seq.current += 1);
    // A refresh of a REAL answer already showing keeps showing it (no flicker every poll). An "ok" with nothing in it
    // is not an answer: it goes back to loading.
    if (quiet !== true) setPart(startPart);
    try {
      const data = await loadRef.current();
      // NOT_YET (the account is not known yet) is still loading, never "loaded with nothing".
      if (n === seq.current) setPart(settlePart(data));
    } catch (e) {
      if (n === seq.current) { setPart({ loadState: classifyFailure(e).state, data: null }); }
    }
  }, []);
  // `load` changes when the account arrives (a signed-in user is not known on the first render).
  useEffect(() => { run(); }, [run, load]);
  // Back online: whatever failed for want of a connection tries again.
  const loadStateRef = useRef(part.loadState);
  loadStateRef.current = part.loadState;
  const was = useRef(online);
  useEffect(() => {
    if (online && !was.current && loadStateRef.current === 'offline') run();
    was.current = online;
  }, [online, run]);
  return [part, run];
}

// Looks again every 10 seconds while something goes on, and does not stop when one look gets no answer: as far as anyone
// knows it still goes on.
function useFollow(part, goingOn, look) {
  const [was, setWas] = useState(false);
  useEffect(() => { if (part.data != null) setWas(goingOn); }, [part.data, goingOn]);
  const on = goingOn || (was && ['failed', 'offline'].includes(part.loadState));
  useEffect(() => {
    if (!on) return undefined;
    const t = setInterval(look, 10000);
    return () => clearInterval(t);
  }, [on, look]);
}

// Saves or hands over a workbook: a download on the web, the share sheet on a phone.
async function deliverWorkbook(projectId, name) {
  if (Platform.OS === 'web') {
    const { blob, fileName } = await planToolsAPI.workbook(projectId, name);
    const url = window.URL.createObjectURL(blob);
    const a = window.document.createElement('a');
    a.href = url;
    a.download = fileName;
    a.click();
    window.setTimeout(() => window.URL.revokeObjectURL(url), 4000);
    return;
  }
  const token = await getToken();
  const base = apiClient.defaults.baseURL || '';
  const target = `${FileSystem.cacheDirectory}${name.replace(/[^A-Za-z0-9._-]+/g, '_')}`;
  const { uri, status } = await FileSystem.downloadAsync(
    `${base}/api/projects/${projectId}/${name}`, target, { headers: { Authorization: `Bearer ${token}` } });
  if (status !== 200) {
    const e = new Error(`status ${status}`);
    e.response = { status };
    throw e;
  }
  if (!(await Sharing.isAvailableAsync())) throw new Error('sharing unavailable');
  const pdf = name.endsWith('.pdf');
  await Sharing.shareAsync(uri, pdf
    ? { mimeType: 'application/pdf', UTI: 'com.adobe.pdf', dialogTitle: 'Save the PDF list' }
    : { mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        UTI: 'org.openxmlformats.spreadsheetml.sheet', dialogTitle: 'Save the Excel list' });
}

function useWorkbook(projectId, name) {
  const [state, setState] = useState({ busy: false, error: null });
  const go = useCallback(async () => {
    setState({ busy: true, error: null });
    try {
      await deliverWorkbook(projectId, name);
      setState({ busy: false, error: null });
    } catch (e) {
      setState({ busy: false, error: downloadErrorText(e) });
    }
  }, [projectId, name]);
  return [state, go];
}

// ── small parts ──────────────────────────────────────────────────────────────

// One trade's line from the takeoff, said as the server says it, set so it can be read at a glance: the part before the
// first colon (the trade, or the floor) in bold on its own line, the rest under it. A figure and its unit (1,525.8 LF)
// never break across two lines.
function TradeLine({ line, colors }) {
  const wash = useWash();
  const i = line.indexOf(': ');
  const head = i > 0 && i <= 40 && !/[.;]/.test(line.slice(0, i)) ? line.slice(0, i) : '';
  const rest = (head ? line.slice(i + 2) : line).replace(/(\d) (LF|SF)\b/g, '$1\u00A0$2');
  return (
    <View style={[styles.tradeLine, { backgroundColor: wash }]}>
      <Text selectable style={[styles.small, { color: colors.text.primary }]}>
        {head ? <Text style={styles.tradeHead}>{`${head}: `}</Text> : null}{rest}
      </Text>
    </View>
  );
}

// A faint rule between rows inside a surface.
function Rule({ colors, style }) {
  return <View style={[styles.rule, { backgroundColor: colors.border.subtle }, style]} />;
}

// The big box under the job's name: the one thing to do next, in plain words. Shown only until the drawings have
// been read (then the answer is one quiet pill in the header, and this is gone).
function Hero({ hero, onAction, colors, isDesktop }) {
  const pct = hero.fraction == null ? null : Math.round(hero.fraction * 100);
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
      {pct != null ? (
        <View style={styles.progressRow}>
          <View accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: pct }}
                style={[styles.barTrack, { backgroundColor: colors.border.medium }]}>
            <View style={[styles.barFill, { width: `${Math.max(pct, 3)}%`, backgroundColor: colors.primary }]} />
          </View>
          <Text style={[styles.pct, { color: colors.text.primary }]}>{`${pct}%`}</Text>
        </View>
      ) : null}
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

// One of the three results: what it is, its status in one pill, and (for the two that open) a plain "open" row.
// The whole tile is the button for the two that open; Quantities carries its own two download buttons instead.
function ResultTile({ icon, title, meaning, card, note, onPress, open, busy, busyText, openWord, closeWord, children, colors, detail, lead }) {
  const opens = open !== undefined;
  const wideScreen = useIsDesktop();
  const warned = card.tone === 'warn' || card.tone === 'stop';
  const body = (
    <>
      <View style={styles.tileHead}>
        <IconTile tone={card.tone === 'warn' || card.tone === 'stop' ? 'warn' : undefined}>{icon}</IconTile>
        <View style={styles.words}>
          <Text style={[styles.tileTitle, { color: colors.text.primary }]}>{title}</Text>
          <Text style={[styles.tileMeaning, { color: colors.text.secondary }]}>{meaning}</Text>
        </View>
      </View>
      {/* A card that carries a warning shows it FIRST: nobody should download and order from a partial list before reading it. */}
      {warned ? null : lead}
      <View style={styles.statusLine}>
        <StatusPill tone={card.tone} busy={busy}>{busy ? busyText : card.badge}</StatusPill>
        {note ? <Text style={[styles.tileNote, { color: colors.text.secondary }]}>{note}</Text> : null}
      </View>
      {warned ? lead : null}
      {detail ? <CardDetails text={detail} colors={colors} about={title} /> : null}
      {children}
      {opens ? (
        <View style={[styles.openRow, { borderTopColor: colors.border.subtle }]}>
          <Text style={[styles.openText, { color: colors.primary }]}>{open ? closeWord : openWord}</Text>
          {open ? <ChevronUp size={24} color={colors.primary} /> : <ChevronDown size={24} color={colors.primary} />}
        </View>
      ) : null}
    </>
  );
  if (onPress) {
    return (
      <SoftBox
        kind="card"
        onPress={onPress}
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

// An opened result: one wide surface under the tiles, with its own title and a Close button.
function OpenPanel({ title, icon, onClose, right, children, colors, wide, picture }) {
  return (
    <GlassCard style={styles.panelGap} contentStyle={[styles.panel, picture && !wide ? styles.panelPicture : null]} hoverEffect={false}>
      <View style={styles.panelHead}>
        {icon}
        <Text style={[styles.panelTitle, styles.grow, { color: colors.text.primary }]}>{title}</Text>
        {right || null}
        <PlanButton title="Close" variant="plain" onPress={onClose} icon={(c) => <X size={20} color={c} />} />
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

// A section that stays shut until it is tapped.
function Collapsible({ title, children, colors }) {
  const [open, setOpen] = useState(false);
  const wash = useWash();
  return (
    <View style={[styles.collapsible, { backgroundColor: wash }]}>
      <Pressable onPress={() => setOpen((o) => !o)} accessibilityRole="button"
                 accessibilityState={{ expanded: open }} style={styles.collapsibleHead}>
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
  const plainRows = plainReasonRows(rows);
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
function LeftOut({ info, colors }) {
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
    </Collapsible>
  );
}

// One place two things meet. A flag has an amber bar down its left edge and a pill that says what to do; a
// within-tolerance line is the same row, quiet.
function ProblemRow({ item, colors, onSee }) {
  const [open, setOpen] = useState(false);
  const wash = useWash();
  const flag = item.status !== CLASH_STATUS.withinTolerance;
  const rows = itemDetails(item);
  return (
    <View style={styles.problem}>
      <View style={[styles.sev, { backgroundColor: flag ? colors.state.attention : colors.border.medium }]} />
      <View style={[styles.grow, styles.problemBody]}>
        <Text style={[styles.problemLine, { color: colors.text.primary }]}>{meetsLine(item)}</Text>
        {placeWords(item) ? <Text style={[styles.small, { color: colors.text.secondary }]}>{placeWords(item)}</Text> : null}
        <View style={styles.rowWrap}>
          <StatusPill tone={flag ? 'warn' : 'info'}>{clashStatusLabel(item.status)}</StatusPill>
          {rows.length ? (
            <PlanButton title={open ? 'Hide detail' : 'More detail'} variant="plain" onPress={() => setOpen((o) => !o)}
                        style={styles.detailsTap} />
          ) : null}
          {onSee ? (
            <PlanButton title="See this floor in 3D" hint={`See the ${levelLabel(item.level).replace(/^./, (c) => c.toLowerCase())} in 3D`} variant="plain"
                        onPress={() => onSee(item.level)} style={styles.detailsTap} />
          ) : null}
        </View>
        {open ? (
          <View style={[styles.detailRows, { backgroundColor: wash }]}>
            {rows.map((r) => (
              <Text key={r.label} style={[styles.small, { color: colors.text.primary }]}>
                <Text style={styles.strong}>{`${r.label}: `}</Text>{r.value}
              </Text>
            ))}
          </View>
        ) : null}
      </View>
    </View>
  );
}

function ProblemsPanel({ clash, set, colors, onDownload, sheet, online, floors3d, onSee }) {
  const [shown, setShown] = useState(PAGE);
  useEffect(() => { setShown(PAGE); }, [set]);
  const mine = filterClash(clash.items, { track: set });
  const all = groupByFloor(mine, floors3d);
  const groups = pageGroups(all, shown);
  const disagree = filterClash(clash.inconsistencies, { track: set });
  const sens = clash.summary && clash.summary.sensitivity ? marginLine(clash.summary.sensitivity) : '';
  return (
    <View style={styles.panelBody}>
      {mine.length === 0 ? (
        <Text style={[styles.body2, { color: colors.text.primary }]}>
          {`Nothing found for the ${trackLabel(set).toLowerCase()}.`}
        </Text>
      ) : null}
      {all.length > 1 && floorsLine(all) ? <Text style={[styles.body2, { color: colors.text.primary }]}>{floorsLine(all)}</Text> : null}
      {groups.map((g) => (
        <View key={g.label}>
          <Text accessibilityRole="header" style={[styles.floorHead, { color: colors.text.primary }]}>{floorCount(g)}</Text>
          {g.items.map((i, n) => (
            <View key={i.id}>
              {n > 0 ? <Rule colors={colors} /> : null}
              <ProblemRow item={i} colors={colors} onSee={floors3d.includes(i.level) ? onSee : undefined} />
            </View>
          ))}
        </View>
      ))}
      {mine.length > shown ? (
        <PlanButton title={`Show more (${mine.length - shown} left)`} onPress={() => setShown((n) => n + PAGE)} />
      ) : null}
      <View style={styles.panelFoot}>
        <PlanButton title="Download this list (Excel)" onPress={onDownload} busy={sheet.busy} disabled={!online}
                    icon={(c) => <Download size={20} color={c} />} />
      </View>
      {sheet.error ? <Text style={[styles.small, { color: colors.status.error }]}>{sheet.error}</Text> : null}
      {disagree.length ? (
        <Collapsible title={`Drawings disagree with each other (${disagree.length})`} colors={colors}>
          {disagree.map((r) => (
            <View key={r.id} style={styles.gap2}>
              <Text style={[styles.small, { color: colors.text.primary }]}>{whereWords(r)}</Text>
              <Text style={[styles.small, { color: colors.text.secondary }]}>{`${disagreeLine(r) || 'Two drawings do not match here.'} Ask the engineer to look.`}</Text>
              {r.note && !disagreeLine(r) ? <Text selectable style={[styles.small, { color: colors.text.secondary }]}>{`For the office: ${plain(r.note)}`}</Text> : null}
            </View>
          ))}
        </Collapsible>
      ) : null}
      {clash.notChecked.length || sens ? (
        <Collapsible title={clash.notChecked.length ? `What we could not check (${clash.notChecked.length})` : 'How sure is this?'}
                     colors={colors}>
          <ReasonRows rows={clash.notChecked} colors={colors} />
          {sens ? <Text style={[styles.small, { color: colors.text.primary }]}>{sens}</Text> : null}
        </Collapsible>
      ) : null}
    </View>
  );
}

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

const calmScreen = () => {
  try { return !!window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (_e) { return false; }
};

// Making a window narrower or wider lays the whole page out afresh (the side menu comes or goes): what was open is open again.
let lastOpen = null;

// On a wide window: big, and never past the lower edge of a short one (the top bar and the panel's own heading take 172 above it).
const pictureHeight = (winH) => Math.max(260, Math.min(winH - 330, 780), Math.min(440, winH - 188));

function ModelPanel({ track, isDesktop, active, onRetry, floor, onFloor }) {
  const { height: winH } = useWindowDimensions();
  // The viewer draws its own floor picker, turn / zoom / start-over buttons, hint and
  // "not shown" line; this panel only gives it the file, the size and what the server left out.
  return (
    <View style={styles.panelBody}>
      <ModelViewer
        url={track.url}
        level={floor}
        onLevelChange={onFloor}
        fileName={`levelog_${track.track}_3d.glb`}
        height={pictureHeight(winH)}
        refused={track.refused}
        levels={track.levels}
        notDrawn={track.notDrawn}
        scaleNote={track.scaleNote}
        typical={track.typical}
        doorMarks={track.doorMarks}
        floorPlans={track.floorPlans}
        fileBytes={track.bytes}
        onRetry={onRetry}
        active={active}
      />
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

export default function ProjectPlanToolsScreen() {
  const router = useRouter();
  const { id: projectId } = useLocalSearchParams();
  const { colors } = useTheme();
  const { user, isLoading: authLoading } = useAuth();
  const toast = useToast();
  const isDesktop = useIsDesktop();
  const { isOnline } = useNetworkStatus();
  const allowed = canUsePlanTools(user);
  const text = { color: colors.text.primary };

  // ── the parts: each loads and shows by itself ────────────────────────────
  const [projectRes, reloadProject] = usePart(
    useCallback(async () => (allowed ? projectsAPI.getById(projectId) : NOT_YET), [projectId, allowed]), isOnline);
  const [modelPart, reloadModel] = usePart(
    useCallback(async () => (allowed ? normalizeModel(await planToolsAPI.model(projectId)) : NOT_YET),
      [projectId, allowed]), isOnline);
  const [clashPart, reloadClash] = usePart(
    useCallback(async () => (allowed ? normalizeClash(await planToolsAPI.clash(projectId)) : NOT_YET),
      [projectId, allowed]), isOnline);
  const [readingPart, reloadReading] = usePart(
    useCallback(async () => (allowed ? planToolsAPI.planReadingStatus(projectId) : NOT_YET),
      [projectId, allowed]), isOnline);
  const [summaryPart, reloadSummary] = usePart(
    useCallback(async () => (allowed ? planToolsAPI.takeoffSummary(projectId) : NOT_YET), [projectId, allowed]), isOnline);
  const [filesPart, reloadFiles] = usePart(
    useCallback(async () => (allowed ? planToolsAPI.drawingFiles(projectId) : NOT_YET), [projectId, allowed]), isOnline);
  // Every part of the page: after an outage the warnings must come back with the numbers.
  const reloadAll = () => { reloadProject(); reloadReading(); reloadModel(); reloadClash(); reloadSummary(); reloadFiles(); setLooks((n) => n + 1); };
  const [looks, setLooks] = useState(0);      // the two parts that load by themselves load again when this changes
  const [takeoff, downloadTakeoff] = useWorkbook(projectId, 'takeoff.xlsx');
  const [takeoffPdf, downloadTakeoffPdf] = useWorkbook(projectId, 'takeoff.pdf');
  const [clashSheet, downloadClashSheet] = useWorkbook(projectId, 'plan-clash.xlsx');
  const projectName = projectRes.data && projectRes.data.name ? String(projectRes.data.name) : '';

  // Every place a reading is started or confirmed names the job.
  const job = jobLabel(projectRes.data);
  const jobWhy = projectRes.loadState === 'loading' ? 'Getting the name of this job.'
    : 'The name of this job did not load. Leave this screen and open it again.';
  const confirmBox = runConfirm(job);

  // A reading in progress is looked at again every 10 seconds; when it ends, the lists are fetched again.
  const running = !!(readingPart.data && readingPart.data.running);
  const waiting = !!(readingPart.data && readingPart.data.queue && readingPart.data.queue.state === 'queued');
  // So is a start whose answer never came: the reading may have begun.
  const [runMessage, setRunMessage] = useState('');
  const [answerLost, setAnswerLost] = useState(false);
  useFollow(readingPart, running || waiting || answerLost, useCallback(() => { reloadReading(true); }, [reloadReading]));
  const wasRunning = useRef(running);
  const answered = readingPart.data != null;     // no answer just now: the reading has not ended
  useEffect(() => {
    if (!answered) return;
    if (wasRunning.current && !running) { reloadModel(); reloadClash(); reloadSummary(); reloadFiles(); }
    wasRunning.current = running;
  }, [answered, running, reloadModel, reloadClash, reloadSummary, reloadFiles]);
  // A file still being read is looked at again every 10 seconds.
  useFollow(filesPart, anyReading(filesPart.data),
            useCallback(() => { reloadFiles(true); reloadReading(true); }, [reloadFiles, reloadReading]));

  // ── which drawings: the latest unless somebody switches; one set at a time ─
  const model = modelPart.data;
  const clash = clashPart.data;
  const known = new Set();
  if (model && model.status === 'ready') model.tracks.forEach((t) => known.add(t.track));
  if (clash && clash.status === 'ready') clashTracks(clash.items).forEach((t) => known.add(t));
  const sets = [...known];
  const [setKey, setSetKey] = useState(null);
  const activeSet = sets.includes(setKey) ? setKey : defaultSet(sets);
  const choices = setOptions(sets);

  // ── the three cards ──────────────────────────────────────────────────────
  const reading = describePlanReading(readingPart.data);
  const cardQ = quantitiesCard({ load: readingPart.loadState, reading,
                                takeoff: { load: summaryPart.loadState, data: summaryPart.data } });
  // The reading is FINISHED (it ran, and is not running now): a reason that came out of it will not change by waiting.
  const finished = readingPart.loadState === 'ok' && !!reading.hasData && !reading.running;
  const cardM = modelCard({ load: modelPart.loadState, model, finished });
  const cardP = problemsCard({ load: clashPart.loadState, clash, set: activeSet, finished });
  const track = model && model.status === 'ready' ? (model.tracks.find((t) => t.track === activeSet) || null) : null;
  useWarmBuilding(cardM.canOpen ? track : null);
  if (track) learnFloors(track.levels.shown);       // the floors are called the same in the list as in the building
  // The date a result was made is said once: the header says when the drawings were read, so a result made the same
  // day does not repeat it.
  const readOn = reading && reading.updatedAt ? shortDate(reading.updatedAt) : null;
  const dateNote = (card) => (card.note && readOn && card.note === `Updated ${readOn}` ? '' : card.note);

  // Which card is open. Until somebody taps one, the list of problems opens by itself when there are some.
  // (The new page is made while the old one is still there: `lastOpen` is only ever the old one's then, and is let go when a page is left.)
  const [picked, setPicked] = useState(() => (lastOpen && lastOpen.job === projectId ? lastOpen.card : undefined));       // undefined = nobody chose yet
  useEffect(() => {
    const mine = { job: projectId, card: picked };
    lastOpen = mine;
    return () => { if (lastOpen === mine) lastOpen = null; };
  }, [projectId, picked]);
  const openCard = picked !== undefined ? picked : (cardP.canOpen && cardP.count > 0 ? 'problems' : null);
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
    if (openCard !== '3d' || !has3d || !tapped3d.current || Platform.OS !== 'web') return undefined;
    const t = setTimeout(() => {
      tapped3d.current = false;
      const el = window.innerHeight < 520 && view3d.current ? view3d.current : box3d.current;      // a phone on its side has room for the picture only
      if (!el || !el.getBoundingClientRect) return;
      // Only the page's own list is moved: scrollIntoView would also push the frame round it, and the top bar with it.
      let list = el.parentElement;
      while (list && !/auto|scroll/.test(window.getComputedStyle(list).overflowY)) list = list.parentElement;
      if (!list) return;
      list.scroll({ top: list.scrollTop + el.getBoundingClientRect().top - list.getBoundingClientRect().top - 4, behavior: calmScreen() ? 'auto' : 'smooth' });
    }, 30);
    return () => clearTimeout(t);
  }, [openCard, has3d, brought]);
  const toggle = (name) => { tapped3d.current = name === '3d' && openCard !== '3d'; setPicked(openCard === name ? null : name); };
  // The floor a problem is on, shown in the building; the floor buttons there take over from it.
  const [floor3d, setFloor3d] = useState(null);
  const see3d = (level = null) => {
    tapped3d.current = true;
    if (level) setFloor3d(level);
    setPicked('3d');
    setBrought((n) => n + 1);
  };

  const tapModel = () => {
    if (modelPart.loadState === 'failed' || modelPart.loadState === 'offline') { reloadModel(); return; }
    if (cardM.canOpen) toggle('3d');
  };
  const tapProblems = () => {
    if (clashPart.loadState === 'failed' || clashPart.loadState === 'offline') { reloadClash(); return; }
    if (cardP.canOpen) toggle('problems');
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

  const { width: pageW } = useWindowDimensions();
  const pageWidth = { maxWidth: pageW >= 1680 ? 1480 : 1180, alignSelf: 'center', width: '100%' };      // on a big screen the building gets the room

  // Opened from a link there is no page before this one: Back then goes to the job.
  const goBack = () => backOr(router, `/project/${projectId}`);
  const brandRoom = useWordBackRoom(136);
  const header = (
    <View style={styles.header}>
      <Pressable onPress={goBack} accessibilityRole="button" accessibilityLabel="Back" style={styles.backWord}>
        <ArrowLeft size={24} strokeWidth={2} color={text.color} />
        <Text style={[styles.label, text]}>Back</Text>
      </Pressable>
      <HeaderBrand style={brandRoom} />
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
  const someFailed = failedLine(filesPart.data);
  const missing = missingLine(filesPart.data);
  // not while one is running or in line: there is nothing to press
  const changed = running || reading.queued ? '' : changedSentence(filesPart.data);
  // The files did not answer while numbers are on the page, the last reading's or older ones: whether the drawings
  // changed is not known, and nothing here says all is well.
  const unchecked = reading.hasData && filesPart.data == null && ['failed', 'offline'].includes(filesPart.loadState);
  const update = updateButton(hero);
  const drawingFiles = (filesPart.data && filesPart.data.files) || [];
  // The date is true either way; the green check is for a reading that gave something usable.
  const readTone = readingTone({ quantities: cardQ, model: cardM, problems: cardP });

  // The opened results. On a desktop they sit under the three cards (`last` puts them there); on a phone each sits right UNDER the card that was
  // tapped, so what was opened is on the screen where the thumb is, not pages further down. One place in the tree for both:
  // the page's order is the same at every width, for the eye and for a screen reader.
  const panel3d = has3d ? (
    <View ref={box3d} style={[styles.fullWidth, isDesktop && styles.last, openCard === '3d' ? null : styles.hidden]}>
      <OpenPanel title="The building" picture wide={isDesktop} colors={colors} onClose={() => setPicked(null)}
                 icon={<Box size={26} color={colors.primary} />}>
        {track ? (
          <View ref={view3d}>
            <ModelPanel key={track.track} track={track} isDesktop={isDesktop}
                        active={openCard === '3d'} onRetry={reloadModel} floor={floor3d} onFloor={setFloor3d} />
          </View>
        ) : (
          <Text style={[styles.body2, text]}>{`No 3D building for the ${trackLabel(activeSet).toLowerCase()} yet.`}</Text>
        )}
      </OpenPanel>
    </View>
  ) : null;
  const panelProblems = openCard === 'problems' && cardP.canOpen && clash ? (
    <View style={[styles.fullWidth, isDesktop && styles.last]}>
      <OpenPanel title="Problems to check" wide={isDesktop} colors={colors} onClose={() => setPicked(null)}
                 icon={<AlertTriangle size={26} color={colors.state.attention} />}>
        <ProblemsPanel clash={clash} set={activeSet} colors={colors}
                       onDownload={downloadClashSheet} sheet={clashSheet} online={isOnline}
                       floors3d={cardM.canOpen && track ? track.levels.shown.map((l) => l.level) : []} onSee={see3d} />
      </OpenPanel>
    </View>
  ) : null;

  return (
    <AnimatedBackground>
      <SafeAreaView style={styles.flex} edges={['top']}>
        {header}
        <ScrollView contentContainerStyle={styles.body}>
          <View style={pageWidth}>
            {/* ── WHICH JOB, and (once read) when the drawings were read ───── */}
            <GlassCard style={styles.cardGap} contentStyle={styles.band} hoverEffect={false}>
              <View style={styles.bandRow}>
                <IconTile size={52}>{(c) => <Box size={26} color={c} />}</IconTile>
                <View style={styles.jobWords}>
                  {projectName ? <Text style={[styles.jobName, text]}>{typedName(projectName)}</Text>
                    : projectRes.loadState === 'loading'
                      ? <View style={[styles.jobNameWait, { backgroundColor: colors.border.medium }]} />
                      : <Text style={[styles.jobName, text]}>This job</Text>}
                  <Text style={[styles.title, { color: colors.text.secondary }]}>Takeoff &amp; Model</Text>
                </View>
                {readyLine ? <StatusPill tone={someFailed || missing || changed || unchecked ? 'warn' : readTone}>{readyLine}</StatusPill> : null}
              </View>
              {someFailed ? <Text style={[styles.body2, text]}>{someFailed}</Text> : null}
              {missing ? <StatusPill tone="warn">{missing}</StatusPill> : null}
              {/* On a phone the building's own card is a few screens down. */}
              {!isDesktop && cardM.canOpen && track ? (
                <PlanButton title="See the 3D building" onPress={() => see3d()} icon={(c) => <Box size={20} color={c} />} style={styles.see3d} />
              ) : null}
            </GlassCard>
            {!isOnline ? (
              <View style={[styles.row, styles.offlineBar, { backgroundColor: colors.status.warningBg }]}>
                <CloudOff size={22} color={colors.text.primary} />
                <Text style={[styles.body2, styles.grow, { color: colors.text.primary }]}>You are offline. Connect to the internet to see the newest.</Text>
              </View>
            ) : null}

            {/* ── THE ONE NEXT STEP (until the drawings have been read) ───── */}
            {hero.kind === 'reading' ? <ReadingProgress status={readingPart.data} job={job} />
              : hero.kind !== 'ready' ? <Hero hero={hero} onAction={onHeroAction} colors={colors} isDesktop={isDesktop} /> : null}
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
            {/* each drawing file: reading, read, or why it could not be; first when one needs looking at */}
            {needsLooking(filesPart.data) ? <FileList files={drawingFiles} colors={colors} /> : null}

            {/* a few questions a person can answer by looking at the drawing */}
            {hero.kind === 'ready' ? <PlanQuestionsBanner projectId={projectId} allowed={allowed} again={looks} onShown={setAskingQuestions} /> : null}
            {/* ── which drawings (only when there are two) ─────────────────── */}
            {choices.length > 1 ? (
              <View style={styles.switchBlock}>
                <View style={styles.switchWords}>
                  <Text style={[styles.label, text]}>Which drawings?</Text>
                  <Text style={[styles.small, { color: colors.text.secondary }]}>
                    Latest = the newest drawings. City-filed = the set filed with the city.
                  </Text>
                </View>
                <Segmented
                  label="Which drawings?"
                  value={activeSet}
                  onChange={setSetKey}
                  options={choices.map((c) => ({ key: c.track, label: c.label }))}
                  minWidth={150}
                  style={styles.switchTrack}
                />
              </View>
            ) : null}

            <SectionHeading label={hero.kind === 'unread' ? 'What you get after the reading' : 'Your results'} />

            {/* ── THE THREE RESULTS ────────────────────────────────────────── */}
            <View style={[styles.tiles, !isDesktop && styles.tilesPhone]}>
              <ResultTile
                icon={(c) => <FileSpreadsheet size={26} color={c} />}
                title="Quantities"
                meaning="Download the Excel list of what to order."
                card={cardQ}
                note={dateNote(cardQ)}
                busy={takeoff.busy}
                busyText="Getting the Excel list..."
                colors={colors}
                lead={(
                <View style={styles.dlRow}>
                  <PlanButton big variant={askingQuestions ? 'tonal' : 'primary'} title="Download Excel" disabled={!downloadsReady} busy={takeoff.busy}
                              hint={downloadsReady ? 'Download Excel' : `Download Excel. ${downloadsWhy}`}
                              onPress={downloadTakeoff} icon={(c) => <Download size={20} color={c} />} />
                  <PlanButton big title="Download PDF" disabled={!downloadsReady} busy={takeoffPdf.busy}
                              hint={downloadsReady ? 'Download PDF' : `Download PDF. ${downloadsWhy}`}
                              onPress={downloadTakeoffPdf} icon={(c) => <FileText size={20} color={c} />} />
                </View>
                )}
              >
                {!downloadsReady ? <Text style={[styles.small, { color: colors.text.secondary }]}>{downloadsWhy}</Text> : null}
                {takeoff.error ? <Text style={[styles.small, { color: colors.status.error }]}>{takeoff.error}</Text> : null}
                {takeoffPdf.error ? <Text style={[styles.small, { color: colors.status.error }]}>{takeoffPdf.error}</Text> : null}
                {cardQ.lines && cardQ.lines.length ? (
                  <View style={styles.tradeLines}>
                    {cardQ.lines.map((l) => <TradeLine key={l} line={l} colors={colors} />)}
                  </View>
                ) : null}
                {cardQ.leftOut && cardQ.leftOut.total > 0 ? <LeftOut info={cardQ.leftOut} colors={colors} /> : null}
              </ResultTile>

              <ResultTile
                icon={(c) => <Box size={26} color={c} />}
                title="3D building"
                meaning="See the building floor by floor."
                card={cardM}
                detail={firstTime ? '' : cardM.detail}
                note={dateNote(cardM)}
                open={cardM.canOpen && modelPart.loadState === 'ok' ? openCard === '3d' : undefined}
                openWord="Open the 3D building"
                closeWord="Close the 3D building"
                onPress={cardM.canOpen || ['failed', 'offline'].includes(modelPart.loadState) ? tapModel : undefined}
                colors={colors}
              />
              {panel3d}

              <ResultTile
                icon={(c) => <AlertTriangle size={26} color={c} />}
                title="Problems to check"
                meaning="Places where pipes run through a steel brace or wall."
                card={cardP}
                detail={firstTime ? '' : cardP.detail}
                note={dateNote(cardP)}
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
              </ResultTile>
              {panelProblems}
            </View>

            {/* places where the drawings contradict themselves, each with its picture */}
            {hero.kind === 'ready' ? <DrawingsDisagree projectId={projectId} allowed={allowed} again={looks} /> : null}

            {/* ── READ AGAIN: quiet, at the bottom, once there is something to refresh ── */}
            {hero.kind === 'ready' && hero.again ? (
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
          </View>
        </ScrollView>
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
  see3d: { marginTop: spacing.md },
  bandRow: { flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap', gap: spacing.md },
  jobName: { fontSize: 28, lineHeight: 34, fontWeight: '800', letterSpacing: -0.6 },
  jobNameWait: { height: 30, width: '60%', borderRadius: 8, opacity: 0.5, marginBottom: 4 },
  title: { fontSize: 18, lineHeight: 24, fontWeight: '600' },
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  rowWrap: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.sm },
  body2: { fontSize: 18, lineHeight: 26 },
  small: { fontSize: 16, lineHeight: 24 },
  strong: { fontWeight: '700' },
  label: { fontSize: 18, fontWeight: '700' },
  gap2: { gap: 2, marginBottom: spacing.sm },
  tradeLines: { gap: spacing.sm },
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
  progressRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  barTrack: { flex: 1, height: 14, borderRadius: 7, overflow: 'hidden' },
  barFill: { height: 14, borderRadius: 7 },
  pct: { fontSize: 20, fontWeight: '800', minWidth: 52, textAlign: 'right' },
  tiles: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.lg, alignItems: 'flex-start', marginBottom: spacing.md },
  tileSlot: { flexGrow: 1, flexBasis: 300, minWidth: 260 },
  // One column on a phone: the width is the card's own, and its height is whatever it holds (a basis of 300 would be a height here).
  tileSlotPhone: { flexBasis: 'auto', flexGrow: 0, minWidth: 0, width: '100%' },
  tileBody: { flexGrow: 1, padding: spacing.lg, gap: spacing.md },
  tileHead: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.md },
  tileTitle: { fontSize: 22, lineHeight: 28, fontWeight: '800', letterSpacing: -0.3 },
  tileMeaning: { fontSize: 16, lineHeight: 24, marginTop: 2 },
  statusLine: { gap: spacing.xs },
  tileNote: { fontSize: 16, lineHeight: 24 },
  dlRow: { gap: spacing.sm, marginTop: spacing.xs },
  openRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', minHeight: 48,
             borderTopWidth: 1, paddingTop: spacing.sm, marginTop: 'auto' },
  openText: { fontSize: 18, fontWeight: '700', flexShrink: 1, ...LONGEST_WORD },
  errLine: { marginBottom: spacing.sm, marginTop: spacing.xs },
  panel: { overflow: 'visible', padding: spacing.md },
  panelPicture: { paddingHorizontal: 10, paddingTop: 6 },
  panelHead: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: spacing.sm, marginBottom: spacing.md },
  panelTitle: { fontSize: 21, fontWeight: '800', letterSpacing: -0.3 },
  panelBody: { gap: spacing.md },
  panelFoot: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  afterTiles: { marginTop: spacing.md },
  hidden: { display: 'none' },
  fullWidth: { width: '100%' },
  last: Platform.OS === 'web' ? { order: 1 } : {},
  tilesPhone: { flexDirection: 'column', alignItems: 'stretch', gap: spacing.md },
  floorHead: { fontSize: 20, fontWeight: '800', marginTop: spacing.md, marginBottom: spacing.xs },
  rule: { height: 1 },
  problem: { flexDirection: 'row', gap: spacing.md, paddingVertical: spacing.md },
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
