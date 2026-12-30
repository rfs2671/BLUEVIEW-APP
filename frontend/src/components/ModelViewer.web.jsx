import React, {
  forwardRef, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState,
} from 'react';
import { View, Pressable, StyleSheet, useWindowDimensions } from 'react-native';
import { flushSync } from 'react-dom';
import Text from './PlanText';
import {
  Footprints, RotateCcw, RotateCw, ZoomIn, ZoomOut, Layers, Eye, Home, X, Tag, Scissors, FileText, ChevronDown, ChevronUp, Check,
} from 'lucide-react-native';
import { useTheme } from '../context/ThemeContext';
import { planToolsAPI } from '../utils/api';
import { plainPart, lengthWords as inchesWords } from '../utils/planTools';
import { spacing } from '../styles/theme';
import { withAlpha } from '../styles/semanticColors';
import { PlanButton, useWash } from './PlanUI';
import { LONGEST_WORD } from '../styles/wordWidth';
import {
  floorName, learnFloors, legendNote, legendRows, notShownLine, notShownRows,
  missingLevelsLine, missingLevelRows, nameSentence, notDrawnLines, whatIsHere, tapSentence,
} from './modelViewerWords';
import { aboveLabel, initialView, splitLabel, viewReducer } from './modelViewerMotion';
import { lighterNote } from './modelViewerLook';
import { stairsSay } from './modelViewerStairWords';
import { allMarks, arriveLine, cutLine, flatLine, gapsLine, heightLine, keyRows, noWallsTag, notAll, shortFloor, shortGaps, skippedLine, strayLine, overheadLine, beamLine } from './modelViewerGuide';
import { RUNS, TRADES, crowded, systemRows, tradeOf, tradeStep, tradesMissing, onlyUp } from './modelViewerTrades';
import { CEILING_NOTE, ceilingButton, ceilingList, floorsName, notDrawnShort, placeOnFloor } from './modelViewerCeiling';
import { ANSWER, answerRoom, cardAtTop, splitAnswer } from './modelViewerAnswer';
import { appWasUpdated } from '../utils/appUpdated';
import { sayWalking } from '../utils/buildingInApp';
import { useBackStep } from '../hooks/useBackStep';
import { SIGHT_MS, besideOf, inSight, moveFor, sideWidth, sizeChanged, standingAt } from './modelViewerSight';
import { readModelFile, readWithLoader } from './modelViewerFile';
import { STUDIO } from './modelViewerStudio';
import { SCROLL_UP_DOWN, makeScene } from './modelViewerScene';
import { makeStage } from './modelViewerStage';
import ModelViewerWalk from './ModelViewerWalk';
import { WALK_WORDS } from './modelViewerWalkWords';
import { loadThree, loadThreeAgain, takeEarly, takeStage } from './modelViewerWarm';
import { inkBox, openingPlan, planCutLine, planLine, planOf, planOrder, planTag } from './modelViewerPlans';

/**
 * THE 3D BUILDING, ON THE WEB. Everything a first-time person needs is here, in
 * words: which floor to look at, turn, zoom, start over, what the colours mean,
 * and what is not drawn yet. Nothing depends on a hidden gesture; dragging,
 * pinching, the mouse wheel and the arrow keys work as well, for people who try them.
 *
 * NOBODY WAITS. The 3D library, the model file and the drawing of the floor it opens on are fetched ahead by the page
 * (modelViewerWarm.web.js); a tap finds them here. The first picture is ONE floor, made first and drawn at once; the other floors
 * are made in short slices after it (modelViewerScene.js). Pure JavaScript, so it ships over the air with no rebuild.
 * (ModelViewer.jsx is the phone app's version: it cannot run this without a native module.)
 *
 * This file is the buttons and the words. What is in the picture is modelViewerScene.js.
 *
 * The model is ONE drawing set at a time (`url` is one track's file). The two
 * sets are never loaded into the same scene.
 *
 * Props (all but `url` optional)
 *   url           the model file address (relative, from plan-model3d)
 *   level         the floor to show, or null for all (kept in step with the buttons here)
 *   height        the picture's height in points on a wide window (default 420)
 *   onLoaded      ({ levels, meshes }) once the model is on screen
 *   onPick        (info | null) a tap on a part: { kind, sheet, level, status, ... }
 *   onFail        (error) the file could not be fetched or read
 *   onRetry       asked for with "Try again" when the building is not there yet: the screen looks for its new address
 *   active        false while the building is closed but kept: a walk in it is over then
 *   refused       the server's "what is not drawn" rows [{ what, why }]; said as one calm line
 *   levels        the server's { shown: [{ level, label }], missing: [{ level, label, why }] } - the floors' own names, and the levels the drawings print a height for that are not in this
 *                 model; said beside the building
 *   notDrawn      the server's [{ kind, what, why }] for the kinds of part the model holds none of ("Walls are not drawn: these
 *                 drawings have no wall layers"); said on the picture and beside the building
 *   ceiling       the places where a duct and a drain, or two ducts, cross [{ level, at, dropIn, because, sheets, ids }] (planTools): a list, one tap goes there
 *   doorMarks     the server's [{ level, marked, drawn }]: how many doors the drawings mark on a floor, and how many are drawn here
 *   typical       plain sentences for floors that share one typical plan ("Floors 5, 6, 7 share one plan...")
 *   scaleNote     one sentence on what the sizes rest on, under "More detail"
 *   floorPlans    the server's [{ level, url, sheet, box_ft: { x0, z0, x1, z1 } }]: each floor's own plan drawing, named only where
 *                 it is proven to line up; printed on the board under that floor
 *   fileBytes     the model file's size, for an honest progress bar when the file comes down squeezed
 *   onLevelChange (level | null) when the person taps a floor button here
 *
 * Ref: resetView() ("Start over"), zoom(factor)
 *
 * THE WALK ("Walk through"). The person stands inside the building and goes where they like, up and down its stairs. It lies over the whole
 * page on this very drawing surface (ModelViewerWalk.web.jsx), and when it is left the picture is as it was before.
 */

const reducedMotion = () => {
  try { return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); } catch (_e) { return false; }
};

// A phone or tablet (a finger, not a mouse).
function touchScreen() {
  try { return typeof window !== 'undefined' && !!window.matchMedia && window.matchMedia('(pointer: coarse)').matches; } catch (e) { return false; }
}

const wait = (ms) => new Promise((r) => { setTimeout(() => r(null), ms); });
/** Between two long steps: the browser paints and answers taps, so a slow phone never stands still for all of them together. */
const breath = () => wait(0);

/**
 * A plan drawing as the scene wants it: { bmp, box, cut }. The server sends a picture that reaches well past what was read of the building,
 * so that the whole plan is on it: it is trimmed here to that plan, and `box` is the ground it really covers.
 */
async function planPicture(blob, plan) {
  const bmp = await window.createImageBitmap(blob);
  await breath();
  if (!plan || !plan.searched) return { bmp, box: null, cut: [] };
  const k = Math.min(1, 1000 / Math.max(bmp.width, bmp.height));
  const c = document.createElement('canvas');
  c.width = Math.max(1, Math.round(bmp.width * k)); c.height = Math.max(1, Math.round(bmp.height * k));
  const g = c.getContext('2d', { willReadFrequently: true });
  g.imageSmoothingQuality = 'high';
  g.drawImage(bmp, 0, 0, c.width, c.height);
  const rgba = g.getImageData(0, 0, c.width, c.height).data;
  await breath();
  const grey = new Uint8Array(c.width * c.height);
  for (let i = 0; i < grey.length; i += 1) grey[i] = rgba[i * 4];
  const ink = inkBox(grey, c.width, c.height, plan.box, 1.5, plan.known);
  if (!ink) return { bmp, box: plan.box, cut: [] };
  const [x0, y0, x1, y1] = ink.px.map((v) => Math.round(v / k));
  const w = Math.min(x1, bmp.width) - x0; const h = Math.min(y1, bmp.height) - y0;
  if (w < 2 || h < 2) return { bmp, box: plan.box, cut: ink.cut };
  await breath();
  const own = await window.createImageBitmap(bmp, x0, y0, w, h);
  bmp.close();
  return { bmp: own, box: ink.box, cut: ink.cut };
}

/** What a tap says: a stair's whole run, or what the part is, where, and which drawing it is on. */
function sayPart(ex, noWindows) {
  if ((ex.kind === 'stair' || ex.kind === 'stair treads') && ex.stair_no != null) {
    return stairsSay([ex]);
  }
  const part = plainPart(ex);
  return tapSentence(ex, part.name, inchesWords, { noWindows });
}

// The floors as big buttons, all in view at once, none hidden past an edge.
function FloorChips({ options, value, onChange, label, slim }) {
  const { colors } = useTheme();
  const wash = useWash();
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={label} style={styles.chips}>
      {options.map((o) => {
        const on = o.key === value;
        return (
          <Pressable key={o.key} onPress={() => onChange(o.key)} accessibilityRole="radio" accessibilityState={{ selected: on }} aria-checked={on}
                     accessibilityLabel={o.label}
                     style={({ pressed }) => [styles.chip, { minWidth: slim ? 70 : 96, maxWidth: slim ? undefined : 190, backgroundColor: on ? colors.primary : wash, borderColor: on ? colors.primary : colors.border.medium }, pressed ? styles.pressed : null]}>
            <Text style={[styles.chipText, { color: on ? colors.onPrimary : colors.text.primary }]}>{slim ? o.short : o.label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

// A tool for the thumb: its picture above its word, four to a row on a phone. `slim`: its two words one under the other, so that all four are
// one height on the narrowest phone.
function ToolButton({ title, onPress, icon, selected, variant, slim, half }) {
  const { colors, isDark } = useTheme();
  const filled = variant === 'primary';
  const fg = filled ? colors.onPrimary : colors.text.primary;
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={title} accessibilityState={{ selected: !!selected }}
               style={({ pressed, hovered }) => [styles.tool, half ? styles.toolHalf : null, {
                 backgroundColor: filled ? colors.primary : selected ? withAlpha(colors.primary, isDark ? 0.3 : 0.18) : colors.glass.backgroundHover,
                 borderColor: hovered ? colors.glass.borderHover : colors.glass.border }, pressed ? styles.pressed : null]}>
      {icon(fg)}
      <Text style={[styles.toolText, { color: fg }]}>{slim ? title.replace(' ', '\n') : title}</Text>
    </Pressable>
  );
}

// THE TRADES, ON AND OFF. Each is one button in two parts: the big one puts the trade on or out, "Only" shows that trade alone, and
// "Show all" brings the rest back. A box with a tick says on or out without its colour.
function TradeButtons({ trades, on, onStep }) {
  const { colors, isDark } = useTheme();
  const wash = useWash();
  const all = trades.every((k) => on.has(k));
  return (
    <View accessibilityRole="group" accessibilityLabel="What do you want to see?" style={styles.trades}>
      {TRADES.filter((t) => trades.includes(t.key)).map((t) => {
        const is = on.has(t.key); const paint = isDark ? t.dark : t.side;
        return (
          <View key={t.key} style={[styles.trade, { backgroundColor: is ? withAlpha(paint, isDark ? 0.24 : 0.16) : wash, borderColor: is ? paint : colors.border.medium }]}>
            <Pressable onPress={() => onStep({ type: 'step', key: t.key })} accessibilityRole="switch" accessibilityLabel={t.label} accessibilityState={{ checked: is }} aria-checked={is}
                       style={({ pressed }) => [styles.tradeMain, pressed ? styles.pressed : null]}>
              <View style={[styles.tick, { borderColor: paint, backgroundColor: is ? paint : 'transparent' }]}>{is ? <Check size={15} strokeWidth={3.5} color={isDark ? '#0E1820' : '#FFFFFF'} /> : null}</View>
              <Text style={[styles.tradeText, { color: is ? colors.text.primary : colors.text.secondary }]}>{t.label}</Text>
            </Pressable>
            {trades.length > 1 ? (
              <Pressable onPress={() => onStep({ type: 'only', key: t.key })} accessibilityRole="button"
                         accessibilityLabel={`Only this: ${t.label}`} accessibilityState={{ selected: is && on.size === 1 }}
                         style={({ pressed }) => [styles.tradeOnly, { borderLeftColor: is ? withAlpha(paint, 0.55) : colors.border.medium }, pressed ? styles.pressed : null]}>
                <Text style={[styles.tradeOnlyText, { color: colors.text.primary }]}>Only</Text>
              </Pressable>
            ) : null}
          </View>
        );
      })}
      {trades.length > 1 ? (
        <Pressable onPress={() => onStep({ type: 'all' })} disabled={all} accessibilityRole="button" accessibilityState={{ disabled: all }}
                   style={({ pressed }) => [styles.trade, styles.tradeAll, { backgroundColor: all ? 'transparent' : colors.primary, borderColor: all ? colors.border.subtle : colors.primary }, pressed ? styles.pressed : null]}>
          <Text style={[styles.tradeText, { color: all ? colors.text.secondary : colors.onPrimary }]}>{all ? 'All are on' : 'Show all'}</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

// A line as it is drawn: its colour, or its two colours in turn.
function LineSwatch({ side, top, banded }) {
  return (
    <View style={styles.lineSwatch}>
      {(banded ? [side, top, side, top, side] : [side]).map((c, i) => <View key={`${c}${i}`} style={{ flex: i % 2 ? 0.7 : 1, backgroundColor: c }} />)}
    </View>
  );
}

// The colour of a part as it is drawn: its cut top over its side.
function Swatch({ side, top, size = 22 }) {
  return (
    <View style={[styles.swatch, { width: size, height: size, borderRadius: size / 3.2 }]}>
      <View style={{ flex: 1, backgroundColor: top }} />
      <View style={{ flex: 1, backgroundColor: side }} />
    </View>
  );
}

const NO_INFO = { floors: [], kinds: new Map(), swatches: new Map(), counts: new Map(), stairs: [], strays: [], arrive: new Map(), flat: [], rich: false, assumed: new Set(), trades: [], tradesAt: new Map(), systemsAt: new Map(), hasStructure: false, noWalls: false, heightsOpen: false };
const STALL_MS = 8000;                 // nothing has come down for this long: the person is told, and can try again
const NONE = [];
// The page is laid out afresh when a window is made narrower or wider: the building then opens on the floor that was being looked at.
let lastLook = null;
// What is being looked at right now, so that the same job's OTHER drawings open on that floor too (the new viewer is made while the old one
// is still there). `job` the address up to the model's own part.
let looking = null;
// A window made wider or narrower, or a phone turned, may lay the page out anew: what was looked at a moment ago is what is shown.
const sameLook = (url) => Boolean(lastLook && lastLook.url === url && Date.now() - lastLook.at < 15000);
const jobOf = (url) => String(url || '').split('/plan-model3d')[0];
function startView(url, level) {
  if (level != null) return { ...initialView(), floor: level };
  if (sameLook(url)) return lastLook.view;
  if (looking && looking.url !== url && looking.job === jobOf(url)) return { ...initialView(), ...looking.view };
  return { ...initialView(), floor: null };
}

const ModelViewer = forwardRef(function ModelViewer(
  { url, level = null, height = 420, onLoaded, onPick, onFail, refused, levels, notDrawn, scaleNote, typical, onLevelChange, floorPlans, doorMarks, ceiling, noFall, drops, fileBytes, onRetry, onWalking, active = true }, ref,
) {
  const { colors, isDark } = useTheme();
  const wash = useWash();
  const hostRef = useRef(null);
  const ctlRef = useRef(null);
  const cbRef = useRef({});
  cbRef.current = { onLoaded, onPick, onFail, onLevelChange };
  const [view, setViewState] = useState(() => startView(url, level));
  const viewRef = useRef(view);
  viewRef.current = view;
  // The model stands on a calm table that belongs to the app's theme: warm paper by day, a night drawing by night.
  const look = isDark ? STUDIO.dark : STUDIO.light;
  const themeRef = useRef({});
  themeRef.current = { look, dark: isDark };
  const { width: winW, height: winH } = useWindowDimensions();
  const wide = winW >= 1000;
  const [boxW, setBoxW] = useState(0);        // the room this page has for the building: beside a menu it is far less than the window
  // A phone on its side: the buttons go beside the picture, or they would lie under it. A wide window: only where the picture stays big.
  const beside = wide ? (boxW || winW - 460) >= 1000 : besideOf(winW, winH);
  const besideRef = useRef(beside);
  besideRef.current = beside;
  const [phase, setPhase] = useState('loading');     // loading | ready | error
  const [slowLoad, setSlowLoad] = useState(false);   // the words "Loading" are for a wait a person can feel, not for a blink
  const [stalled, setStalled] = useState(false);     // the internet stopped in the middle
  const [pct, setPct] = useState(0);
  const [errorText, setErrorText] = useState('');
  const [canRetry, setCanRetry] = useState(true);
  const [updated, setUpdated] = useState(false);     // the library is gone because a new app is on the server
  const askAgain = useRef(false);                    // the building was not there: "Try again" also asks the screen for its new address
  const [attempt, setAttempt] = useState(0);
  const activeRef = useRef(active);
  activeRef.current = active;
  const lostRef = useRef(false);                     // the phone took the picture back while nobody was looking at it: it is made again when somebody does
  const remadeAt = useRef(-1e9);                     // when it was last made again by itself
  const [info, setInfo] = useState(NO_INFO);
  const [tapped, setTapped] = useState(null);
  const [tapAt, setTapAt] = useState(null);          // where on the picture the tapped part is: the answer never lies over it
  const [allSaid, setAllSaid] = useState(false);     // "More" was tapped: the whole answer is under the picture
  const [more, setMore] = useState(false);
  const [ways, setWays] = useState(false);           // "More ways to look", folded away
  const [walking, setWalking] = useState(false);     // the person is inside the building
  const libRef = useRef(null);                       // the 3D library, once it is here
  const openFloorRef = useRef(null);                 // the floor the building opens on (the lowest), for "Start over"
  const rootRef = useRef(null);
  const edgeRef = useRef(null);
  const [pinned, setPinned] = useState(false);
  const closedAt = useRef(-1e9);                     // when an answer was closed: the walk button lies right under its X
  const [pictureAspect, setPictureAspect] = useState(null);   // the floors' own shape, width over height: a phone's picture is made for it
  const [stageW, setStageW] = useState(0);
  const [structFull, setStructFull] = useState(false);  // beams, framing and the like: quiet until asked for in their colours
  const [on, setOn] = useState(null);                // the trades on show; null = all this building has
  const onRef = useRef(on);
  onRef.current = on;
  const [ceilOpen, setCeilOpen] = useState(false);   // the list of places where the ceiling comes down
  const [atPlace, setAtPlace] = useState(null);      // the one of them the picture went to
  const [whyOpen, setWhyOpen] = useState(false);     // all that is not drawn, and why
  const [names, setNames] = useState(true);          // the room names on the picture
  const [low, setLow] = useState(true);              // the walls cut low, so every room can be looked into
  const [printed, setPrinted] = useState(true);      // the floor's own plan drawing, printed under the parts
  const [noPlan, setNoPlan] = useState([]);          // plan drawings that did not come down
  const [herePlan, setHerePlan] = useState([]);      // plan drawings that lie under their floor now
  const [planCuts, setPlanCuts] = useState({});      // where a plan runs off its own picture: address -> sides
  const [badPlan, setBadPlan] = useState([]);        // plan drawings the server looked at and would not show
  const [keyed, setKeyed] = useState(false);         // the picture was reached with the keyboard: show where the keys go
  const plans = useMemo(() => planOrder(floorPlans), [floorPlans]);
  const herePlanRef = useRef(herePlan);
  herePlanRef.current = herePlan;
  const plansRef = useRef(plans);
  plansRef.current = plans;

  learnFloors(levels && levels.shown);               // the floors' own names, before any word is made
  const marks = useMemo(() => new Map((Array.isArray(doorMarks) ? doorMarks : []).map((m) => [m.level, m])), [doorMarks]);

  // One way to change what is shown: the state machine says what the view becomes, the scene eases there.
  const act = useCallback((action, opts = {}) => {
    const prev = viewRef.current;
    const next = viewReducer(prev, action);
    if (next === prev && !opts.force) return;
    viewRef.current = next;
    setViewState(next);
    if (next.floor !== prev.floor || action.type === 'reset') {
      setTapped(null);
      if (ctlRef.current) ctlRef.current.clearTap();      // what was lit on the last floor does not stay lit on this one
    }
    // A colour is asked for while an answer is open: the new answer takes the old one's place.
    if (action.type === 'kind' && action.kind != null) { setTapped(null); if (ctlRef.current) ctlRef.current.clearTap(); }
    if (ctlRef.current) ctlRef.current.setView(next, opts);
    if (next.floor !== prev.floor && !opts.silent && cbRef.current.onLevelChange) cbRef.current.onLevelChange(next.floor);
  }, []);

  // The screen may still drive the floor from outside: follow it.
  const levelSeen = useRef(level);
  useEffect(() => {
    if (levelSeen.current === level) return;
    levelSeen.current = level;
    if ((level == null ? null : level) !== viewRef.current.floor) act({ type: 'floor', level }, { silent: true });
  }, [level, act]);

  // What is not drawn: a few words, and all of it in the server's own words behind "More".
  const notDrawnNow = notDrawnShort(notDrawn, view.floor);
  const notDrawnList = notDrawnLines(notDrawnNow.always);
  const notDrawnMore = notDrawnLines(notDrawnNow.more);
  const places = useMemo(() => ceilingList(ceiling, noFall), [ceiling, noFall]);
  const placeCount = places.reduce((n, f) => n + f.rows.length, 0);
  const allKinds = useMemo(() => [...(info.counts.get('') || new Map()).keys()], [info.counts]);
  const notWhole = notAll(allKinds, notDrawn);

  const startOver = useCallback(() => {
    if (ctlRef.current) { ctlRef.current.clearTap(); }
    act({ type: 'reset', floor: openFloorRef.current }, { resetAzimuth: true, force: true });
  }, [act]);
  // ── the walk ───────────────────────────────────────────────────────────
  const startWalk = () => {
    if (!ctlRef.current || performance.now() - closedAt.current < 400) return;      // the second half of a double tap on the X of an answer
    setTapped(null);
    ctlRef.current.clearTap();
    setWalking(true);
  };
  const lend = useCallback((into) => (ctlRef.current ? ctlRef.current.lend(into) : null), []);
  const endWalk = useCallback((why) => {
    setWalking(false);
    if (why === 'none') setTapped('There is no place to stand on in this building yet: no walls were read.');
    else if (hostRef.current) { try { hostRef.current.focus({ preventScroll: true }); } catch (_e) { /* nothing had the keys */ } setKeyed(false); }
  }, []);
  // Back leaves the walk, not the page: in a browser by itself, in the phone app the app is told that there is something to leave.
  useBackStep(walking, endWalk);
  useEffect(() => { if (!walking) return undefined; sayWalking(true); if (onWalking) onWalking(true); return () => { sayWalking(false); if (onWalking) onWalking(false); }; }, [walking, onWalking]);
  // Closed while somebody walks in it: the walk is over. A phone that took the picture back in the meantime gets it made again when it is looked at.
  useEffect(() => { if (!active) setWalking(false); }, [active]);
  useEffect(() => {
    const seen = () => { if (!document.hidden && activeRef.current) comeBack(); };
    document.addEventListener('visibilitychange', seen);
    return () => document.removeEventListener('visibilitychange', seen);
  }, []);
  const comeBack = () => {
    if (lostRef.current) { lostRef.current = false; setAttempt((a) => a + 1); } else if (ctlRef.current) ctlRef.current.wakeUp();
  };
  useEffect(() => { if (active) comeBack(); }, [active]);
  const userAct = act;
  const userActRef = useRef(userAct);
  userActRef.current = userAct;

  useImperativeHandle(ref, () => ({
    resetView: startOver,
    zoom: (f) => ctlRef.current && ctlRef.current.zoom(f),
  }), [startOver]);

  // THE PICTURE AND THE FLOOR BUTTONS STAY IN SIGHT when the phone is turned, the window is made another size, or the page is laid
  // out anew. What was in sight before is scrolled back into sight, again while the page settles, until
  // somebody scrolls it themselves. A browser that holds the page's place by itself is not counted on: a phone may not have it.
  const floorsRef = useRef(null);
  const sight = useRef({ on: sameLook(url) ? lastLook.seen !== false : false, w: winW, h: winH, fit: { w: 0, h: 0 }, busy: 0 });
  const listOf = () => {
    let list = rootRef.current && rootRef.current.parentElement;
    while (list && !/auto|scroll/.test(window.getComputedStyle(list).overflowY)) list = list.parentElement;
    return list || null;
  };
  const placeOf = () => {
    const list = listOf(); const el = rootRef.current;
    if (!list || !el || !el.getBoundingClientRect || !hostRef.current) return null;
    const l = list.getBoundingClientRect(); const s = hostRef.current.getBoundingClientRect(); const f = floorsRef.current && floorsRef.current.getBoundingClientRect();
    return { list, top: l.top, bottom: Math.min(l.bottom, window.innerHeight), from: el.getBoundingClientRect().top, stage: s.bottom, seenTop: s.top, floorsTop: f && f.height ? f.top : s.top, floors: f && f.height ? f.bottom : s.bottom };
  };
  const bringBack = () => {
    const end = performance.now() + SIGHT_MS;
    let mine = true;
    const stop = () => { mine = false; };
    const id = performance.now();                    // the newest one holds the page, an older one lets go
    sight.current.busy = id;
    const say = ['wheel', 'touchstart', 'pointerdown', 'keydown'];
    for (const k of say) window.addEventListener(k, stop, { capture: true, passive: true });
    const step = () => {
      const over = !mine || id !== sight.current.busy || !rootRef.current;
      const p = over ? null : placeOf();
      if (p) { const d = moveFor(p); if (d) p.list.scrollTop += d; }
      if (!over && performance.now() < end) { requestAnimationFrame(step); return; }
      for (const k of say) window.removeEventListener(k, stop, { capture: true });
      if (id === sight.current.busy) { Object.assign(sight.current, { busy: 0, w: window.innerWidth, h: window.innerHeight, fit: { w: window.innerWidth, h: window.innerHeight } }); }
    };
    step();
  };
  useEffect(() => {
    if (!active) { sight.current.on = false; return undefined; }
    // A page that moved because its size changed says nothing about what the person was looking at.
    const look2 = () => {
      const s = sight.current;
      if (s.busy || window.innerWidth !== s.w || window.innerHeight !== s.h) return;
      const p = placeOf();
      if (p) s.on = inSight(p);
    };
    document.addEventListener('scroll', look2, { capture: true, passive: true });
    const t = setInterval(look2, 700);
    return () => { document.removeEventListener('scroll', look2, { capture: true }); clearInterval(t); };
  }, [active]);
  useLayoutEffect(() => {
    if (!active) return;
    const s = sight.current;
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test((document.activeElement && document.activeElement.tagName) || '');
    const key = `${phase}|${beside}`;
    const why = s.key !== key || sizeChanged(s.fit, { w: winW, h: winH }, typing);
    s.key = key;
    if (why && s.on) { s.on = true; bringBack(); return; }
    if (!s.busy) { s.w = winW; s.h = winH; }
  }, [winW, winH, active, phase, beside]);

  // While the picture is held at the top the page runs on under it: its round corners would let scraps of words through, so they are square then.
  useEffect(() => {
    if (wide || !active || !edgeRef.current || typeof window.IntersectionObserver !== 'function') { setPinned(false); return undefined; }
    const io = new window.IntersectionObserver(([e]) => setPinned(!e.isIntersecting));
    io.observe(edgeRef.current);
    return () => io.disconnect();
  }, [wide, active]);

  // ── opening the building ───────────────────────────────────────────────
  useEffect(() => {
    let disposed = false;
    let ctl = null;
    let stage = null;
    setPhase('loading');
    setUpdated(false);
    setSlowLoad(false);
    setStalled(false);
    setPct(0);
    setTapped(null);
    setWalking(false);
    setNoPlan([]);
    setBadPlan([]);
    setHerePlan([]);
    setPlanCuts({});
    const slowT = setTimeout(() => setSlowLoad(true), 250);
    let heard = Date.now();
    const stallT = setInterval(() => { if (!disposed) setStalled(Date.now() - heard > STALL_MS); }, 1000);

    const fail = (text, err, retry = true) => {
      if (disposed) return;
      clearTimeout(slowT); clearInterval(stallT);
      if (ctl) { ctl.dispose(); ctl = null; ctlRef.current = null; }
      if (stage) { stage.drop(); stage = null; }
      setWalking(false);
      setErrorText(text);
      setCanRetry(retry);
      setPhase('error');
      if (cbRef.current.onFail) cbRef.current.onFail(err || new Error(text));
    };

    (async () => {
      // The library and the building's file come down TOGETHER: neither waits for the other. What the page fetched ahead is used.
      const libs = loadThree();
      libs.catch(() => {});
      const tell = (ev) => {
        const all = (ev && ev.total) || fileBytes;
        heard = Date.now();
        if (!disposed && all) setPct(Math.min(99, Math.round((100 * ev.loaded) / all)));
      };
      const ahead = takeEarly(url, tell);
      const file = ahead ? ahead.catch(() => planToolsAPI.modelFile(url, tell)) : planToolsAPI.modelFile(url, tell);
      file.catch(() => {});
      // The drawing of the floor it opens on: asked for now, unless it is here already.
      const firstUrl = openingPlan(floorPlans);
      const decode = (u) => (b) => planPicture(b, plansRef.current.find((p) => p.url === u));
      const firstAhead = firstUrl ? takeEarly(firstUrl) : null;
      const firstPlan = firstUrl ? (firstAhead ? firstAhead.catch(() => planToolsAPI.floorPicture(firstUrl)) : planToolsAPI.floorPicture(firstUrl)).then(decode(firstUrl)) : null;
      if (firstPlan) firstPlan.catch(() => {});
      let lib;
      try {
        lib = await libs;
      } catch (e) {
        const gone = await appWasUpdated();
        if (disposed) return;
        fail(gone ? 'The app was updated. Open this page again.' : 'The 3D viewer could not open. Check the internet and try again.', e);
        setUpdated(gone);
        return;
      }
      if (disposed) return;
      await breath();
      if (disposed) return;
      // The drawing surface and its paints: made ready before the tap, or now, while the building's file is still coming.
      try {
        stage = takeStage() || makeStage(lib);
      } catch (e) {
        const again = performance.now() - remadeAt.current < 20000;      // it could a moment ago
        fail(again ? 'The 3D picture stopped. Tap Try again.' : 'This browser cannot show 3D. Try Chrome, Edge, Safari or Firefox.', e, again);
        return;
      }
      let firstLeft = !!firstPlan;
      const noWindows = (ex) => !!ctl && ex.level != null && !(ctl.counts.get(ex.level) || new Map()).has('window');
      let bytes;
      try {
        bytes = await file;
      } catch (e) {
        if (disposed) return;
        const status = e && e.response && e.response.status;
        fail(status === 404 ? 'The 3D building is not ready yet.' : 'The 3D building did not download. Check the internet and try again.', e);
        askAgain.current = status === 404;
        return;
      }
      clearInterval(stallT);
      if (!disposed) setStalled(false);
      // A drawing that is already on this device is worth a blink; one still on its way is not waited for.
      const firstBmp = firstPlan ? await Promise.race([firstPlan.catch(() => null), wait(firstAhead ? 160 : 0)]) : null;
      if (disposed) return;
      let read = readModelFile(bytes);
      await breath();
      bytes = null;
      if (!read) {
        try {
          read = await readWithLoader(lib, bytes || await file);
        } catch (e) {
          fail('The 3D building could not be opened.', e);
          return;
        }
      }
      if (disposed || !hostRef.current) return;
      try {
        const free = stage.hand();
        const { renderer } = stage;
        ctl = makeScene({
          renderer,
          THREE: lib.THREE, OrbitControls: lib.OrbitControls, host: hostRef.current, parts: read.parts, plans: plansRef.current,
          theme: themeRef.current, touch: touchScreen(), calm: reducedMotion, view: viewRef.current, trades: onRef.current && [...onRef.current],
          early: (u) => (u === firstUrl ? firstBmp : null),
          getPlan: (u) => {
            if (u === firstUrl && !firstBmp && firstLeft) { firstLeft = false; return firstPlan; }      // the one asked for already; a second try asks anew
            return planToolsAPI.floorPicture(u).then(decode(u));
          },
          stats: window.__mvStats || null, slow: window.__mvSlow || 1,
          on: {
            tap: (hit) => {
              setTapAt(hit ? { y: hit.y, y0: hit.y0, y1: hit.y1 } : null);
              setTapped(!hit ? null : hit.name ? nameSentence(hit.name) : hit.stairs ? stairsSay(hit.stairs) : sayPart(hit.ex, noWindows(hit.ex)));
              if (cbRef.current.onPick) cbRef.current.onPick(hit && hit.ex ? hit.ex : null);
            },
            openFloor: (l) => userActRef.current({ type: 'floor', level: l }),
            // The picture takes the floors' shape before the first picture is drawn, so nothing jumps after it.
            shape: (a) => { if (besideRef.current) return false; flushSync(() => { setPictureAspect(a); if (hostRef.current) setStageW(hostRef.current.clientWidth); }); return true; },
            plan: (u, how, cut) => {
              if (how === 'here') { setHerePlan((l) => (l.includes(u) ? l : [...l, u])); if (cut && cut.length) setPlanCuts((q) => ({ ...q, [u]: cut })); }
              setNoPlan((l) => (l.includes(u) === (how === 'failed') ? l : how === 'failed' ? [...l, u] : l.filter((q) => q !== u)));
              if (how === 'refused') setBadPlan((l) => (l.includes(u) ? l : [...l, u]));
            },
            // The phone took the graphics back. Out of sight: made again when it is looked at. In sight: made again at once, once; then the person is asked.
            lost: (e) => {
              if (disposed) return;
              setWalking(false);
              if (!activeRef.current || document.hidden) { lostRef.current = true; return; }
              if (performance.now() - remadeAt.current < 20000) { fail('The 3D picture stopped. Tap Try again.', e); return; }
              remadeAt.current = performance.now();
              setTimeout(() => { if (!disposed) setAttempt((a) => a + 1); }, 200);
            },
          },
        });
        free();                     // the building is drawn: the rehearsal's own things go, its paint programs are in use
        stage = null;
      } catch (e) {
        fail('This browser cannot show 3D. Try Chrome, Edge, Safari or Firefox.', e, false);
        return;
      }
      clearTimeout(slowT);
      ctlRef.current = ctl;
      libRef.current = lib;
      openFloorRef.current = ctl.opens;
      viewRef.current = ctl.first;
      setViewState(ctl.first);
      setInfo({
        floors: ctl.floors, kinds: ctl.kinds(), swatches: ctl.swatches(), counts: ctl.counts, stairs: ctl.stairs, arrive: ctl.arrive, flat: ctl.flat,
        rich: ctl.rich, trades: ctl.trades, tradesAt: ctl.tradesAt, systemsAt: ctl.systemsAt,
        hasStructure: ctl.hasStructure, strays: ctl.strays, noWalls: ctl.noWalls, heightsOpen: ctl.heightsOpen, assumed: ctl.assumed,
      });
      setPhase('ready');
      if (cbRef.current.onLoaded) cbRef.current.onLoaded({ levels: ctl.floors, meshes: read.parts.length });
      read = null;
    })();

    return () => {
      disposed = true;
      clearTimeout(slowT); clearInterval(stallT);
      if (ctl) lastLook = { url, seen: sight.current.on, view: { ...viewRef.current, kind: null }, at: Date.now() };
      if (ctl) ctl.dispose();
      if (stage) { stage.drop(); stage = null; }
      ctlRef.current = null;
    };
  }, [url, attempt]);
  useEffect(() => {
    if (phase === 'ready') looking = { url, job: jobOf(url), view: { floor: view.floor, split: view.split, above: view.above } };
  }, [url, phase, view]);
  useEffect(() => () => { if (looking && looking.url === url) looking = null; }, [url]);

  useEffect(() => {
    const c = ctlRef.current;
    if (!c) return;
    c.setTheme(themeRef.current);
    c.setStructure(structFull);
    setInfo((q) => ({ ...q, kinds: c.kinds(), swatches: c.swatches() }));       // the key shows the colours as they are drawn now
  }, [isDark, structFull, phase]);
  useEffect(() => { if (ctlRef.current) ctlRef.current.setLow(low); }, [low, phase]);
  useEffect(() => { if (ctlRef.current) ctlRef.current.setPrinted(printed); }, [printed, phase]);
  useEffect(() => { if (ctlRef.current && on) ctlRef.current.setTrades([...on]); }, [on, phase]);
  useEffect(() => { if (ctlRef.current) ctlRef.current.setNames(names); }, [names, phase]);

  // What stands on the picture (the buttons, the cards): names keep clear of it.
  const over = useRef(new Map());
  const tellOver = useCallback(() => {
    if (!ctlRef.current) return;
    ctlRef.current.setOver(() => standingAt([...over.current.values()]));
  }, []);
  const standing = (key) => (e) => {
    over.current.set(key, e.nativeEvent.target);
    tellOver();
  };
  const shownKeys = [];                              // filled as the picture's own cards are laid out below

  const ready = phase === 'ready';
  const lvl = view.floor;
  const show = useMemo(() => on || new Set(info.trades), [on, info.trades]);
  const here = info.tradesAt.get(lvl == null ? '' : lvl) || new Set();
  // With the trades in the file, what runs in the pipes and ducts has a colour list of its own, right under the picture.
  const ownList = useCallback((kind) => info.rich && RUNS.has(tradeOf(kind)), [info.rich]);
  const legend = useMemo(
    () => legendRows(new Map([...(info.kinds.get(lvl == null ? '' : lvl) || info.kinds.get('') || new Map())].filter(([k]) => !ownList(k)))),
    [info, lvl, ownList],
  );
  const systems = useMemo(() => (info.rich ? systemRows(info.systemsAt.get(lvl == null ? '' : lvl), show, isDark) : []), [info, lvl, show, isDark]);
  const sysOn = /^sys:/.test(view.kind || '') ? systemRows([view.kind.slice(4)], null, isDark)[0] : null;
  const stepTrades = (action) => {
    const next = tradeStep(show, info.trades, action);
    setOn(next);
    setTapped(null);
    if (ctlRef.current) ctlRef.current.clearTap();
    // what was asked for by its colour goes with its trade
    if (sysOn || (view.kind && action.type === 'only')) act({ type: 'kind', kind: null });
  };
  // A colour of a trade that is out puts that trade on: a tap must never light up nothing.
  const lightKind = (kind, trade) => {
    if (trade && info.trades.includes(trade) && !show.has(trade)) setOn(new Set([...show, trade]));
    act({ type: 'kind', kind });
  };
  // One place of the ceiling list: that floor comes up, the picture goes there, its lines are strong and all the rest is pale.
  const goToPlace = (row, level = row.place.level) => {
    const c = ctlRef.current;
    if (!c) return;
    const place = placeOnFloor(row.place, level);
    const need = c.tradesOf(place.ids).filter((k) => !show.has(k));
    if (need.length) setOn(new Set([...show, ...need]));
    c.clearTap();
    act({ type: 'place', level }, { force: true, place });
    setTapAt(null);
    setTapped(row.said);
    setAtPlace(row.key);
    if (wide && hostRef.current) hostRef.current.scrollIntoView({ block: 'nearest', behavior: reducedMotion() ? 'auto' : 'smooth' });
  };
  const countsHere = info.counts.get(lvl == null ? '' : lvl) || new Map();
  const noteRow = view.kind ? legend.find((r) => r.label === view.kind) : null;
  const note = sysOn ? `Only this is shown: ${sysOn.label}. Close this to see the rest again.` : view.kind
    ? legendNote(view.kind, noteRow ? noteRow.kinds.filter((k) => k !== 'stair treads').reduce((n, k) => n + (countsHere.get(k) || 0), 0) : 0, lvl, lvl == null ? allMarks(marks) : marks.get(lvl))
    : '';
  const notShown = notShownLine(refused);
  const missingLine = missingLevelsLine(levels && levels.missing);
  const missingRows = missingLevelRows(levels && levels.missing);
  const kindsHere = useMemo(() => (lvl == null ? allKinds : [...(info.counts.get(lvl) || new Map()).keys()]), [info.counts, allKinds, lvl]);
  const hereLine = whatIsHere(kindsHere);
  const gaps = gapsLine(allKinds, notDrawn, allMarks(marks));
  const arriving = arriveLine((lvl != null && info.arrive.get(lvl)) || NONE);
  const skipped = skippedLine(info.counts, info.floors, lvl);
  // THE LIGHTER-WALLS NOTE is on the first screen, never folded away: it is what a person must know to read the walls.
  const lighterLine = lighterNote(countsHere.get('lighter wall') || 0, lvl == null ? 'in the building' : 'on this floor');
  const allCounts = info.counts.get('') || new Map();
  const keys = useMemo(() => keyRows(kindsHere.filter((k) => !ownList(k) && (!tradeOf(k) || show.has(tradeOf(k)))), info.swatches, wide ? 9 : 6), [kindsHere, info.swatches, wide, ownList, show]);
  const noneHere = lvl == null || !info.rich ? '' : [tradesMissing(info.trades, here, show), onlyUp(kindsHere, show)].filter(Boolean).join(' ');
  const overhead = info.rich ? [['pipes', 'pipe run', 'sideways pipes'], ['sprinkler', 'sprinkler run', 'sprinkler pipes'], ['ducts', 'duct run', 'ducts'], ['electric', 'conduit run', 'electric pipes']].filter(([k, kind]) => kindsHere.includes(kind) && show.has(k) && info.assumed.has(`${lvl == null ? '' : lvl}|${kind}`)).map(([, , w]) => w) : [];
  // Never folded away, under the picture on every floor: what may be missing from it, and that a wall's height is only drawn, not read.
  const underNow = lvl == null ? null : planOf(plans, lvl);
  const planHere = !!underNow && herePlan.includes(underNow.url);
  const mayMiss = [shortGaps(kindsHere, notDrawn, lvl == null ? 'at all' : 'here', { marks: lvl == null ? allMarks(marks) : marks.get(lvl), plan: planHere && printed }),
    strayLine(info.strays.filter((s) => lvl == null || s.level === lvl)), planHere && printed ? planCutLine(planCuts[underNow.url]) : '', low ? '' : heightLine(info.heightsOpen, kindsHere.includes('window'))].filter(Boolean).join(' ');
  // Whose drawing lies under the floor, and that the walls are cut: said under the picture, never left for somebody to guess.
  const apart = lvl != null || view.split;
  const underLine = [
    printed ? planLine(plans, lvl, noPlan, badPlan, herePlan) : '',
    apart && low ? cutLine(info.rich ? kindsHere.filter((k) => show.has(tradeOf(k)) && (tradeOf(k) === 'rooms' || (tradeOf(k) === 'structure' && crowded(stageW || winW, lvl, show, info.trades)))) : kindsHere) : '',
    overheadLine(overhead),
    info.rich && show.has('structure') ? beamLine(kindsHere, info.flat) : '',
    flatLine(info.flat.filter((k) => kindsHere.includes(k))),
    low ? heightLine(info.heightsOpen, kindsHere.includes('window')) : '',
    apart ? 'The board under a floor is only a stand. It is not the floor slab.' : '',
  ].filter(Boolean).join(' ');
  const hasNames = (allCounts.get('area label') || 0) + (allCounts.get('apartment label') || 0) > 0;
  const notShownList = notShownRows(refused);
  const hasFloors = info.floors.length > 1;
  const planShown = !!underNow && !noPlan.includes(underNow.url) && !badPlan.includes(underNow.url);
  const said = tapped || note;
  const placeRow = tapped && atPlace ? places.flatMap((f) => f.rows).find((r) => r.key === atPlace && r.said === tapped) : null;
  const placeOn = placeRow ? placeRow.key : null;
  const tag = lvl == null ? '' : printed || !planShown ? planTag(plans, lvl, noPlan, badPlan, herePlan) : '';

  const ink = look.tagInk;
  const ALL = '__all';
  // "All floors" shows them pulled apart, one above the next, each named: a heap of floors seen through each other reads as a mess.
  const pickFloor = (f) => (f === ALL ? userAct({ type: 'split' }) : userAct({ type: 'floor', level: f }));
  const tryAgain = () => { if (askAgain.current && onRetry) onRetry(); askAgain.current = false; loadThreeAgain(); setAttempt((a) => a + 1); };
  const doTurn = (d) => () => ctlRef.current && ctlRef.current.turn(d);
  const doZoom = (k) => () => ctlRef.current && ctlRef.current.zoom(k);
  const closeTap = () => {
    closedAt.current = performance.now(); setTapped(null); setAllSaid(false);
    if (placeOn && ctlRef.current) { ctlRef.current.setView(viewRef.current); return; }      // back to the whole floor, all of it in its colours
    if (ctlRef.current) ctlRef.current.clearTap(); if (view.kind) act({ type: 'kind', kind: null });
  };

  // The keys, for somebody at a laptop: the same things the buttons do.
  const onKey = (e) => {
    const c = ctlRef.current;
    if (!c || e.ctrlKey || e.metaKey || e.altKey) return;
    const step = (d) => { const i = info.floors.indexOf(viewRef.current.floor); const f = info.floors[i + d]; if (i >= 0 && f) userAct({ type: 'floor', level: f }); };
    if (e.shiftKey && /^Arrow/.test(e.key)) {
      e.preventDefault();
      c.move({ ArrowLeft: -0.4, ArrowRight: 0.4 }[e.key] || 0, { ArrowUp: 0.4, ArrowDown: -0.4 }[e.key] || 0);
      return;
    }
    const does = {
      ArrowLeft: () => c.turn(1, 0.5), ArrowRight: () => c.turn(-1, 0.5), ArrowUp: () => c.tilt(-1), ArrowDown: () => c.tilt(1),
      '+': () => c.zoom(0.8), '=': () => c.zoom(0.8), '-': () => c.zoom(1.25), PageUp: () => step(1), PageDown: () => step(-1), Home: startOver,
      Escape: closeTap,
    }[e.key];
    if (!does) return;
    e.preventDefault();
    does();
  };

  // ONE HEIGHT FOR EVERY FLOOR, AND FOR "ALL": the buttons under the picture never move away from the finger. The floors'
  // own shape, and a strip above and below it for the floor's name and the buttons, between two and a half fifths of the screen.
  const stageSize = {
    height: wide ? height : beside ? Math.max(210, Math.min(winH - 92, 460))
      : Math.round(Math.min(Math.max(pictureAspect ? (stageW || winW - 68) / pictureAspect + 104 : 0, winH * 0.4), winH * 0.5)),
  };

  // THE ANSWER takes a third of the picture at most and never lies over what was tapped; the rest of it waits behind "More", under the picture.
  const room = answerRoom(stageW || 320, stageSize.height);
  const answer = splitAnswer(said, room);
  const saidLow = !!said && !(tapped && tapAt && cardAtTop(tapAt.y, stageSize.height, { ...tapAt, part: room.part }));
  useEffect(() => { setAllSaid(false); }, [said]);

  const card = { backgroundColor: look.tag, borderColor: look.tagLine };
  const chipBox = [styles.onPicture, styles.tagBox, card];
  const canWalk = ready && !info.noWalls;
  if (canWalk) shownKeys.push('go');
  const saysNoWalls = ready && info.noWalls && !saidLow;      // the answer lies where it stands
  if (saysNoWalls) shownKeys.push('walls');
  if (ready && said) shownKeys.push('tap');
  const shownKey = shownKeys.join();
  useEffect(() => {
    for (const k of [...over.current.keys()]) if (!shownKey.split(',').includes(k)) over.current.delete(k);
    tellOver();
  }, [shownKey, tellOver, phase]);

  const stageView = (
    <View onLayout={(e) => setStageW(Math.round(e.nativeEvent.layout.width))} style={[styles.wrap, pinned ? styles.square : null, stageSize, { backgroundColor: look.solid, backgroundImage: look.page }, keyed ? { outlineStyle: 'solid', outlineWidth: 3, outlineColor: look.hi, outlineOffset: 2 } : null]}>
      {React.createElement('div', {
        ref: hostRef,
        tabIndex: ready ? 0 : -1,
        role: 'group',
        'aria-label': '3D picture of the building. Arrow keys turn it, plus and minus zoom, Shift with the arrow keys moves it, page up and page down change the floor.',
        onKeyDown: onKey,
        onFocus: (e) => { let on = false; try { on = e.currentTarget.matches(':focus-visible'); } catch (_e) { on = false; } setKeyed(on); },
        onBlur: () => setKeyed(false),
        style: { position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, touchAction: touchScreen() ? SCROLL_UP_DOWN : 'none', overflow: 'hidden', outline: 'none' },
      })}
      {phase === 'loading' && slowLoad && (
        <View style={styles.center} pointerEvents="box-none">
          <Text style={[styles.msg, { color: ink }]}>{pct ? `Loading the building… ${pct}%` : 'Loading the building…'}</Text>
          <View style={[styles.barTrack, { backgroundColor: withAlpha(look.tagLine, 0.35) }]}
                accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: pct }}>
            <View style={[styles.barFill, { width: `${pct}%`, backgroundColor: look.hi }]} />
          </View>
          {stalled ? <Text style={[styles.small, { color: ink, textAlign: 'center' }]}>The internet is slow here. We are still trying.</Text> : null}
          {stalled ? <PlanButton title="Try again" onPress={tryAgain} /> : null}
        </View>
      )}
      {phase === 'error' && (
        <View style={styles.center}>
          <Text style={[styles.msg, { color: ink }]}>{errorText}</Text>
          {updated ? <PlanButton variant="primary" title="Open this page again" onPress={() => window.location.reload()} />
            : canRetry ? <PlanButton variant="primary" title="Try again" onPress={tryAgain} /> : null}
        </View>
      )}
      {saysNoWalls ? (
        <View style={[chipBox, styles.wallsPlace]} pointerEvents="none" onLayout={standing('walls')}>
          <Text style={[styles.tagText, { color: ink }]}>{noWallsTag(allKinds)}</Text>
        </View>
      ) : null}
      {canWalk ? (
        <View style={[styles.onPicture, styles.goPlace]} onLayout={standing('go')}>
          <PlanButton variant="primary" title={WALK_WORDS.start} hint={WALK_WORDS.startLong} onPress={startWalk} style={styles.goBtn} icon={(c) => <Footprints size={20} color={c} />} />
        </View>
      ) : null}
      {ready && said ? (
        <View key={saidLow ? 'low' : 'top'} style={[styles.onPicture, styles.tapCard, placeRow && placeRow.levels.length > 1 ? styles.tapWraps : null, saidLow ? styles.tapBottom : styles.tapTop, card]} accessibilityLiveRegion="polite" onLayout={standing('tap')}>
          {room.narrow && answer.more ? (
            <Pressable onPress={() => setAllSaid((q) => !q)} accessibilityRole="button" accessibilityState={{ expanded: allSaid }}
                       accessibilityLabel={`${answer.say} ${allSaid ? 'Show less of this answer' : 'Show all of this answer'}`} style={[styles.grow, styles.narrowSaid]}>
              <Text style={[styles.tapText, { color: ink }]}>
                {`${answer.say.replace(/([^.!?])$/, '$1…')} `}<Text style={[styles.moreText, { color: ink }]}>{allSaid ? 'Less' : 'More'}</Text>
              </Text>
            </Pressable>
          ) : <Text style={[styles.tapText, styles.grow, { color: ink }]} numberOfLines={room.lines + 1}>{answer.more ? answer.say.replace(/([^.!?])$/, '$1…') : answer.say}</Text>}
          {answer.more && !room.narrow ? (
            <Pressable onPress={() => setAllSaid((q) => !q)} accessibilityRole="button" accessibilityState={{ expanded: allSaid }}
                       accessibilityLabel={allSaid ? 'Show less of this answer' : 'Show all of this answer'} style={styles.moreBtn}>
              <Text style={[styles.moreText, { color: ink }]}>{allSaid ? 'Less' : 'More'}</Text>
            </Pressable>
          ) : null}
          <Pressable onPress={closeTap} accessibilityRole="button" accessibilityLabel="Close this answer" style={styles.closeBtn}><X size={22} color={ink} /></Pressable>
          {placeRow && placeRow.levels.length > 1 ? (
            <View style={styles.sameOn}>
              <Text style={[styles.small, { color: ink }]}>{wide ? 'The same place on the' : 'Same place:'}</Text>
              {placeRow.levels.map((l) => (
                <Pressable key={l} onPress={() => goToPlace(placeRow, l)} accessibilityRole="button" accessibilityState={{ selected: l === lvl }} accessibilityLabel={`Show this place on the ${floorName(l)}`}
                           style={({ pressed }) => [styles.sameFloor, { borderColor: withAlpha(ink, 0.35), backgroundColor: l === lvl ? withAlpha(colors.primary, isDark ? 0.4 : 0.2) : 'transparent' }, pressed ? styles.pressed : null]}>
                  <Text style={[styles.small, { color: ink, fontWeight: l === lvl ? '800' : '600' }]}>{wide ? floorName(l) : shortFloor(l)}</Text>
                </Pressable>
              ))}
            </View>
          ) : null}
        </View>
      ) : null}
    </View>
  );

  // All of a long answer, under the picture (beside it on a wide screen): never over the building.
  const restView = ready && said && answer.more && allSaid ? (
    <View style={[styles.restCard, card]} accessibilityLiveRegion="polite">
      <Text style={[styles.tapText, styles.grow, { color: ink }]}>{said}</Text>
      <Pressable onPress={() => setAllSaid(false)} accessibilityRole="button" accessibilityLabel="Show less of this answer" style={styles.closeBtn}><X size={22} color={ink} /></Pressable>
    </View>
  ) : null;

  // The picture's own key: whose drawing lies under it, what is drawn on it and in which colour, and what may be missing. Never folded away.
  const keyView = ready && (keys.rows.length || tag || mayMiss) ? (
    <View style={styles.keyBox}>
      <View style={styles.keyRow} accessibilityLabel={`${lvl == null ? 'In all the floors' : `On the ${floorName(lvl)}`}: ${keys.rows.map((k) => k.text).join(', ')}`}>
        {tag ? (
          <View style={styles.keyItem}>
            <FileText size={16} color={colors.text.secondary} />
            <Text style={[styles.keyText, { color: colors.text.secondary }]}>{tag}</Text>
          </View>
        ) : null}
        {keys.rows.map((k) => (
          <View key={k.text} style={styles.keyItem}>
            <Swatch side={k.side} top={k.top} size={16} />
            <Text style={[styles.keyText, { color: colors.text.primary }]}>{k.text}</Text>
          </View>
        ))}
        {keys.more ? <Text style={[styles.keyText, { color: colors.text.secondary }]}>{`and ${keys.more} more, below`}</Text> : null}
      </View>
      {mayMiss ? <Text style={[styles.small, { color: colors.text.primary }]}>{mayMiss}</Text> : null}
    </View>
  ) : null;

  const lighterView = ready && lighterLine ? (
    <Text style={[styles.small, { color: colors.text.primary }]} accessibilityLiveRegion="polite">{lighterLine}</Text>
  ) : null;

  const floorPicker = ready && hasFloors ? (
    <View ref={floorsRef}><FloorChips
      label="Which floor do you want to see?"
      slim={!wide}
      value={lvl == null ? ALL : lvl}
      onChange={pickFloor}
      options={[{ key: ALL, label: 'All floors', short: 'All' }, ...info.floors.map((f) => ({ key: f, label: floorName(f), short: shortFloor(f) }))]}
    /></View>
  ) : null;

  const tools = ready ? (
    <View style={styles.gapS}>
      <View style={[styles.toolRow, beside ? styles.toolWrap : null]}>
        <ToolButton slim={!beside} half={beside} title="Turn left" onPress={doTurn(1)} icon={(c) => <RotateCcw size={20} color={c} />} />
        <ToolButton slim={!beside} half={beside} title="Turn right" onPress={doTurn(-1)} icon={(c) => <RotateCw size={20} color={c} />} />
        <ToolButton slim={!beside} half={beside} title="Zoom in" onPress={doZoom(0.75)} icon={(c) => <ZoomIn size={20} color={c} />} />
        <ToolButton slim={!beside} half={beside} title="Zoom out" onPress={doZoom(1.33)} icon={(c) => <ZoomOut size={20} color={c} />} />
      </View>
      <View style={styles.btnRow}>
        {lvl != null ? (
          <PlanButton style={styles.wayBtn} title={aboveLabel(view)} selected={view.above} icon={(c) => <Eye size={20} color={c} />}
                      onPress={() => userAct({ type: view.above ? 'side' : 'above' })} />
        ) : hasFloors ? (
          <PlanButton style={styles.wayBtn} title={splitLabel(view)} selected={!view.split} icon={(c) => <Layers size={20} color={c} />}
                      onPress={() => userAct({ type: view.split ? 'join' : 'split' })} />
        ) : null}
        <PlanButton style={styles.homeBtn} title="Start over" onPress={startOver} icon={(c) => <Home size={18} color={c} />} />
      </View>
    </View>
  ) : null;
  const tradeView = ready && info.trades.length > 1 ? (
    <View style={styles.gapS}>
      <TradeButtons trades={info.trades} on={show} onStep={stepTrades} />
    </View>
  ) : null;
  // under the floor buttons: over them it would push them down as one is pressed
  const noneView = ready && info.trades.length > 1 && noneHere ? (
    <Text style={[styles.small, { color: colors.text.primary }]} accessibilityLiveRegion="polite">{noneHere}</Text>
  ) : null;

  // What runs in the pipes and the ducts of this floor, each with the colour it is drawn in. A tap shows that one alone.
  const lowest = lvl == null ? null : (drops || []).find((d) => d.level === lvl);
  const ceilingView = ready && placeCount ? (
    <View style={styles.gapS}>
      <PlanButton variant="plain" title={ceilingButton(placeCount)} onPress={() => setCeilOpen((q) => !q)} selected={ceilOpen} style={styles.foldBtn}
                  icon={(c) => (ceilOpen ? <ChevronUp size={20} color={c} /> : <ChevronDown size={20} color={c} />)} />
      {ceilOpen ? <Text style={[styles.small, { color: colors.text.primary }]}>{`${CEILING_NOTE} Tap a place to see it.`}</Text> : null}
      {ceilOpen && lowest ? <Text style={[styles.small, { color: colors.text.secondary }]}>{`${floorName(lvl)}: ${lowest.said}`}</Text> : null}
      {ceilOpen ? <View style={wide ? styles.placesBox : styles.gapS}>{places.map((f) => (
        <View key={f.level} style={styles.places}>
          <Text style={[styles.label, { color: colors.text.primary }]}>{f.floor}</Text>
          {f.rows.map((r) => (
            <Pressable key={r.key} onPress={() => goToPlace(r)} accessibilityRole="button" accessibilityState={{ selected: placeOn === r.key }} accessibilityLabel={`Show this place. ${r.said}`}
                       style={({ pressed }) => [styles.place, { backgroundColor: placeOn === r.key ? withAlpha(colors.primary, isDark ? 0.3 : 0.18) : wash }, pressed ? styles.pressed : null]}>
              {r.place.dropIn ? <Text style={[styles.placeDrop, { color: colors.text.primary }]}>{`${r.place.dropIn} in.`}</Text> : null}
              <Text style={[styles.small, styles.grow, { color: colors.text.primary }]}>{r.text}</Text>
            </Pressable>
          ))}
        </View>
      ))}</View> : null}
    </View>
  ) : null;

  const systemView = ready && systems.length ? (
    <View accessibilityLabel="What the pipe and duct colours mean" style={styles.systems}>
      {systems.map((r) => {
        const is = view.kind === `sys:${r.key}`;
        return (
          <Pressable key={r.key} onPress={() => lightKind(`sys:${r.key}`)} accessibilityRole="button" accessibilityState={{ selected: is }}
                     accessibilityLabel={is ? `${r.label}. Show the rest again` : `Show only this: ${r.label}`}
                     style={({ pressed }) => [styles.system, { backgroundColor: is ? withAlpha(colors.primary, isDark ? 0.3 : 0.18) : wash }, pressed ? styles.pressed : null]}>
            <LineSwatch side={r.side} top={r.top} banded={r.banded} />
            <Text style={[styles.systemText, { color: colors.text.primary, fontWeight: is ? '800' : '600' }]}>{r.label}</Text>
          </Pressable>
        );
      })}
    </View>
  ) : null;

  const handView = ready ? (
    <Text style={[styles.small, { color: colors.text.secondary }]}>
      {touchScreen() ? 'Slide sideways to turn. Use two fingers to zoom and to move. Tap any part, then Zoom in goes to it.'
        : 'Drag to turn. Hold Ctrl and roll the wheel to zoom. Hold Shift and drag to move. Click any part, then Zoom in goes to it.'}
    </Text>
  ) : null;

  const waysView = ready ? (
    <View style={styles.gapS}>
      <PlanButton variant="plain" title="More ways to look" onPress={() => setWays((w) => !w)} selected={ways} style={styles.foldBtn}
                  icon={(c) => (ways ? <ChevronUp size={20} color={c} /> : <ChevronDown size={20} color={c} />)} />
      {ways ? (
        <View style={styles.btnRow}>
          {hasFloors && lvl != null ? (
            <PlanButton grow title={splitLabel(view)} selected={view.split} icon={(c) => <Layers size={20} color={c} />}
                        onPress={() => userAct({ type: view.split ? 'join' : 'split' })} />
          ) : null}
          <PlanButton grow title={low ? 'Show full walls' : 'Cut walls low'} selected={!low} icon={(c) => <Scissors size={20} color={c} />}
                      onPress={() => setLow((q) => !q)} />
          {planShown ? (
            <PlanButton grow title={printed ? 'Hide the floor plan' : 'Show the floor plan'} selected={!printed} icon={(c) => <FileText size={20} color={c} />}
                        onPress={() => setPrinted((q) => !q)} />
          ) : null}
          {info.hasStructure ? (
            <PlanButton grow title={structFull ? 'Mute the structure' : 'Show the structure in colour'} selected={structFull} icon={(c) => <Layers size={20} color={c} />}
                        onPress={() => setStructFull((f) => !f)} />
          ) : null}
          {lvl != null && hasNames ? (
            <PlanButton grow title={names ? 'Hide room names' : 'Show room names'} selected={!names} icon={(c) => <Tag size={20} color={c} />}
                        onPress={() => setNames((n) => !n)} />
          ) : null}
        </View>
      ) : null}
    </View>
  ) : null;

  const legendView = ready && legend.length ? (
    <View accessibilityLabel="What the colours mean" style={styles.gapS}>
      <View>
        <Text style={[styles.label, { color: colors.text.primary }]}>What the colours mean</Text>
        <Text style={[styles.small, { color: colors.text.secondary }]}>Tap a colour to light those parts up.</Text>
      </View>
      <View style={styles.legendGrid}>
        {legend.map((row) => {
          const on = view.kind === row.label;
          const sw = info.swatches.get(row.kinds[0]) || { side: row.color, top: row.color };
          return (
            <Pressable key={row.label} onPress={() => lightKind(row.label, tradeOf(row.kinds[0]))}
                       accessibilityRole="button" accessibilityState={{ selected: on }}
                       style={[styles.legendRow, { backgroundColor: on ? withAlpha(colors.primary, 0.18) : wash }]}>
              <Swatch side={sw.side} top={sw.top} />
              <Text style={[styles.legendText, { color: colors.text.primary, fontWeight: on ? '800' : '600' }]}>{row.label}</Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  ) : null;

  const underView = ready && underLine ? (
    <Text style={[styles.small, { color: colors.text.secondary }]}>{underLine}</Text>
  ) : null;

  const typicalRows = Array.isArray(typical) ? typical : [];
  const missingView = ready && (missingLine || notDrawnList.length || notDrawnNow.short || gaps || arriving || skipped || typicalRows.length) ? (
    <View style={[styles.wordsCard, { backgroundColor: wash }]} accessibilityLiveRegion="polite">
      <View style={[styles.bar, { backgroundColor: colors.primary }]} />
      <View style={styles.grow}>
        {missingLine || notDrawnList.length || notDrawnNow.short || gaps || arriving || skipped ? <Text style={[styles.label, { color: colors.text.primary }]}>{missingLine || notWhole ? 'This is not the whole building' : 'What may be missing'}</Text> : null}
        {notDrawnNow.short ? (
          <View style={styles.shortRow}>
            <Text style={[styles.small, styles.grow, { color: colors.text.primary }]}>{notDrawnNow.short}</Text>
            <Pressable onPress={() => setWhyOpen((q) => !q)} accessibilityRole="button" accessibilityState={{ expanded: whyOpen }}
                       accessibilityLabel={whyOpen ? 'Hide what is not drawn, floor by floor' : 'Show what is not drawn, floor by floor, and why'} style={styles.moreBtn}>
              <Text style={[styles.moreText, { color: colors.text.primary }]}>{whyOpen ? 'Less' : 'More'}</Text>
            </Pressable>
          </View>
        ) : null}
        {whyOpen ? notDrawnMore.map((t) => (
          <Text key={t} style={[styles.small, { color: colors.text.secondary }]}>{t}</Text>
        )) : null}
        {notDrawnList.map((t) => (
          <Text key={t} style={[styles.small, { color: colors.text.primary }]}>{t}</Text>
        ))}
        {gaps ? <Text style={[styles.small, { color: colors.text.primary }]}>{gaps}</Text> : null}
        {arriving ? <Text style={[styles.small, { color: colors.text.primary }]}>{arriving}</Text> : null}
        {skipped ? <Text style={[styles.small, { color: colors.text.primary }]}>{skipped}</Text> : null}
        {missingLine ? <Text style={[styles.small, { color: colors.text.primary }]}>{missingLine}</Text> : null}
        {hereLine ? <Text style={[styles.small, { color: colors.text.secondary }]}>{hereLine}</Text> : null}
        {typicalRows.map((t) => (
          <Text key={t} style={[styles.small, { color: colors.text.secondary }]}>{t}</Text>
        ))}
      </View>
    </View>
  ) : null;

  const notShownView = ready && (notShown || missingRows.length) ? (
    <View>
      {notShown ? <Text style={[styles.small, { color: colors.text.secondary }]}>{notShown}</Text> : null}
      <PlanButton variant="plain" title={more ? 'Hide detail' : 'More detail'} onPress={() => setMore((m) => !m)}
                  style={styles.foldBtn} />
      {more ? missingRows.map((r) => (
        <Text key={`m-${r.text}`} style={[styles.small, { color: colors.text.secondary }]}>{`Not in this model, ${r.text}: ${r.why}.`}</Text>
      )) : null}
      {more ? notShownList.map((r, i) => (
        <Text key={`${r.text}-${i}`} style={[styles.small, { color: colors.text.secondary }]}>
          {`${r.text}: ${r.why}.`}
        </Text>
      )) : null}
      {more && scaleNote ? <Text style={[styles.small, { color: colors.text.secondary }]}>{scaleNote}</Text> : null}
    </View>
  ) : null;

  // Where there is width the picture is big on the left and every control in one column beside it (on a phone on its side the picture
  // stays there while the column is scrolled). On a phone held upright the picture stays at the top of the screen while its own buttons
  // and colours are used, and scrolls away when the words under them are read.
  // The floor buttons come first under the picture: what changes from floor to floor (the colours, what may be missing) is below them, so
  // they stay under the thumb. ONE TREE for every shape of screen: turning the phone must move the picture, never make it anew.
  return (
    <View ref={rootRef} onLayout={(e) => setBoxW(Math.round(e.nativeEvent.layout.width))} style={beside ? styles.rootWide : styles.root}>
      <View ref={edgeRef} style={styles.edge} pointerEvents="none" />
      <View style={beside ? [styles.stageCol, wide ? null : styles.tallCol] : styles.gapM}>
        <View style={[wide ? null : styles.sticky, styles.gapS]}>{stageView}{beside ? null : restView}</View>
        {beside ? null : tradeView}
        {beside ? null : floorPicker}
        {beside ? null : ceilingView}
        {beside ? null : noneView}
        {beside && !wide ? null : systemView}
        {beside ? null : tools}
        {beside && !wide ? null : keyView}
        {beside ? null : handView}
        {beside && !wide ? null : lighterView}
        {beside ? null : waysView}
        {beside ? null : legendView}
        {wide && beside ? missingView : null}
        {wide && beside ? underView : null}
      </View>
      {beside ? (
        <View style={[styles.sideCol, wide ? null : [styles.sideColSlim, { width: sideWidth(winW) }]]}>
          {restView}
          {tradeView}
          {floorPicker}
          {ceilingView}
          {noneView}
          {wide ? null : systemView}
          {tools}
          {handView}
          {wide ? null : keyView}
          {wide ? null : lighterView}
          {waysView}
          {legendView}
          {wide ? null : missingView}
          {wide ? null : underView}
          {notShownView}
        </View>
      ) : null}
      {beside ? null : missingView}
      {beside ? null : underView}
      {beside ? null : notShownView}
      {walking && ready ? <ModelViewerWalk lend={lend} lib={libRef.current} calm={reducedMotion()} onLeave={endWalk} /> : null}
    </View>
  );
});

export default ModelViewer;

const styles = StyleSheet.create({
  root: { width: '100%', gap: spacing.md },
  rootWide: { width: '100%', flexDirection: 'row', alignItems: 'flex-start', gap: spacing.lg },
  stageCol: { flex: 1, minWidth: 0, gap: spacing.sm },
  tallCol: { alignSelf: 'stretch' },              // as long as the buttons beside it, so the picture can stay while they are scrolled
  sideCol: { width: 344, gap: spacing.md },
  sideColSlim: { gap: spacing.sm + 2 },
  sticky: { position: 'sticky', top: 0, zIndex: 5 },
  gapS: { gap: spacing.sm },
  gapM: { gap: spacing.sm + 2 },
  grow: { flex: 1, ...LONGEST_WORD },
  pressed: { opacity: 0.8, transform: [{ scale: 0.97 }] },
  wrap: { width: '100%', borderRadius: 18, overflow: 'hidden', position: 'relative' },
  center: {
    position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, alignItems: 'center',
    justifyContent: 'center', padding: spacing.lg, gap: spacing.sm,
  },
  msg: { fontSize: 18, lineHeight: 26, textAlign: 'center', fontWeight: '600' },
  square: { borderRadius: 0 },
  edge: { position: 'absolute', top: 0, left: 0, width: 1, height: 1 },
  barTrack: { width: '70%', maxWidth: 320, height: 10, borderRadius: 5, overflow: 'hidden' },
  barFill: { height: 10, borderRadius: 5 },
  onPicture: { position: 'absolute', zIndex: 4 },
  tagBox: { borderWidth: 1, borderRadius: 9, paddingHorizontal: 9, height: 28, justifyContent: 'center' },
  tagText: { fontSize: 16, lineHeight: 21, fontWeight: '600' },
  wallsPlace: { left: 10, bottom: 10 },
  goPlace: { right: 10, top: 10 },
  goBtn: { minHeight: 48, paddingHorizontal: 14, borderRadius: 13 },
  tapCard: { left: ANSWER.edge, right: ANSWER.edge, borderWidth: 1, borderRadius: 14, paddingLeft: ANSWER.side, paddingRight: 2, paddingVertical: 4, flexDirection: 'row', alignItems: 'center', minHeight: 56, maxWidth: 560, zIndex: 6 },
  tapWraps: { flexWrap: 'wrap' },
  sameOn: { flexBasis: '100%', flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8, paddingBottom: 6, paddingRight: 10 },
  sameFloor: { minHeight: 48, paddingHorizontal: 12, borderWidth: 1, borderRadius: 12, justifyContent: 'center' },
  restCard: { borderWidth: 1, borderRadius: 14, paddingLeft: 14, paddingRight: 2, paddingVertical: 8, flexDirection: 'row', alignItems: 'flex-start' },
  moreBtn: { minWidth: ANSWER.more, minHeight: 48, alignItems: 'center', justifyContent: 'center' },
  moreText: { fontSize: 16, lineHeight: 21, fontWeight: '800', textDecorationLine: 'underline' },
  narrowSaid: { minHeight: 48, justifyContent: 'center' },
  tapBottom: { bottom: ANSWER.edge },
  tapTop: { top: ANSWER.top },              // under the floor's name and the walk button: an answer covers neither
  tapText: { fontSize: 16, lineHeight: 21, fontWeight: '600' },
  closeBtn: { width: 46, minHeight: 48, alignItems: 'center', justifyContent: 'center', alignSelf: 'flex-start' },
  keyBox: { gap: 2 },
  keyRow: { flexDirection: 'row', flexWrap: 'wrap', columnGap: 14, rowGap: 2, minHeight: 24, alignItems: 'center' },
  keyItem: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  keyText: { fontSize: 16, lineHeight: 23, fontWeight: '700' },
  trades: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  trade: { flexDirection: 'row', flexGrow: 1, flexBasis: 146, minHeight: 48, borderRadius: 13, borderWidth: 1.5, overflow: 'hidden' },
  tradeAll: { alignItems: 'center', justifyContent: 'center' },
  tradeMain: { flexGrow: 1, flexShrink: 1, flexDirection: 'row', alignItems: 'center', gap: 7, paddingLeft: 9, paddingRight: 4 },
  tick: { width: 20, height: 20, borderRadius: 6, borderWidth: 2, alignItems: 'center', justifyContent: 'center' },
  tradeText: { fontSize: 16, lineHeight: 21, fontWeight: '800', letterSpacing: -0.2, ...LONGEST_WORD },
  tradeOnly: { width: 48, alignItems: 'center', justifyContent: 'center', borderLeftWidth: 1 },
  tradeOnlyText: { fontSize: 16, lineHeight: 21, fontWeight: '600', letterSpacing: -0.2 },
  placesBox: { maxHeight: 330, overflowY: 'auto', gap: spacing.sm },      // beside a wide picture the list scrolls by itself: the picture it moves stays in sight
  places: { gap: 6 },
  place: { flexDirection: 'row', gap: 10, minHeight: 48, paddingHorizontal: 12, paddingVertical: 10, borderRadius: 12 },
  placeDrop: { fontSize: 17, lineHeight: 22, fontWeight: '800', minWidth: 50 },
  shortRow: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  systems: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  system: { flexDirection: 'row', alignItems: 'center', gap: 8, minHeight: 48, paddingHorizontal: 10, borderRadius: 12, flexGrow: 1 },
  systemText: { fontSize: 16, lineHeight: 21, ...LONGEST_WORD },
  lineSwatch: { width: 30, height: 8, borderRadius: 4, overflow: 'hidden', flexDirection: 'row' },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  chip: { minHeight: 48, borderRadius: 13, borderWidth: 1, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 6, flexGrow: 1 },
  chipText: { fontSize: 17, fontWeight: '800', textAlign: 'center', ...LONGEST_WORD },
  toolRow: { flexDirection: 'row', gap: 6 },
  toolWrap: { flexWrap: 'wrap', gap: spacing.sm },
  tool: { flexGrow: 1, flexShrink: 0, flexBasis: 60, minHeight: 72, paddingVertical: 7, borderRadius: 13, borderWidth: 1, alignItems: 'center', justifyContent: 'center', gap: 4 },
  toolHalf: { flexBasis: 110, minHeight: 52, flexDirection: 'row', gap: 10 },      // beside the picture: two and two, its picture before its word
  toolText: { fontSize: 16, lineHeight: 20, fontWeight: '600', letterSpacing: -0.2, textAlign: 'center', ...LONGEST_WORD },
  wayBtn: { flexGrow: 1, flexBasis: 184, minHeight: 50, paddingHorizontal: 6 },
  homeBtn: { flexGrow: 1, flexBasis: 120, minHeight: 50, paddingHorizontal: 6 },
  btnRow: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  foldBtn: { minHeight: 48, alignSelf: 'flex-start' },
  small: { fontSize: 16, lineHeight: 23 },
  label: { fontSize: 17, lineHeight: 24, fontWeight: '800' },
  bar: { width: 4, borderRadius: 2, alignSelf: 'stretch' },
  wordsCard: { flexDirection: 'row', gap: spacing.md, borderRadius: 14, padding: spacing.md, minHeight: 52, alignItems: 'center' },
  legendGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  legendRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, minHeight: 50, paddingVertical: 9, borderRadius: 12, paddingHorizontal: spacing.sm + 2, flexGrow: 1, flexBasis: 150 },
  legendText: { fontSize: 16, lineHeight: 22, flex: 1, ...LONGEST_WORD },
  swatch: { overflow: 'hidden', borderWidth: 1, borderColor: 'rgba(120,130,140,0.6)' },
});
