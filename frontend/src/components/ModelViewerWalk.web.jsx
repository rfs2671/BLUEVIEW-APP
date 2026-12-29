import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { View, Pressable, StyleSheet } from 'react-native';
import { createPortal } from 'react-dom';
import { ArrowDown, ArrowUp, ChevronDown, DoorOpen, Info, X } from 'lucide-react-native';
import Text from './PlanText';
import { PlanButton } from './PlanUI';
import { useTheme } from '../context/ThemeContext';
import { LONGEST_WORD } from '../styles/wordWidth';
import { STUDIO } from './modelViewerStudio';
import { makeWalk, walkSteps } from './modelViewerWalkScene';
import { inSlices } from '../utils/slices';
import { floorAt, freeNear } from './modelViewerWalkWorld';
import { boundsOn, drawPlan, fitPlan, namesOn, planImage, toDots, toFeet } from './modelViewerWalkPlan';
import { WALK_WORDS, floorTitle, stairButton } from './modelViewerWalkWords';

/**
 * WALK THROUGH THE BUILDING, FROM THE INSIDE. This file is the hands and the words: the thumb stick, the look, the keys, the small plan and the
 * buttons. The person is modelViewerWalker.js, the picture modelViewerWalkScene.js, what is solid modelViewerWalkWorld.js.
 *
 * It lies over the whole page, on the drawing surface of the building (lend), and gives it back when it closes. TAPPING THE FLOOR IS ENOUGH to see
 * the whole building; everything else is for people who like it.
 *
 * Props: lend(element) -> { renderer, parts, levels, names, from, back() } from the scene (lend(null) the same without the surface); lib the 3D library; calm less motion; onLeave().
 */

const STICK = 62;                       // how far the stick goes, in dots
const TAP_PX = 10; const TAP_MS = 450;
let hinted = false;                     // the hint was seen, in this visit or an earlier one
const seenHint = () => { try { return hinted || window.localStorage.getItem('walk_hint') === '1'; } catch (_e) { return hinted; } };
const keepHint = () => { hinted = true; try { window.localStorage.setItem('walk_hint', '1'); } catch (_e) { /* a private window keeps nothing */ } };
const touchFirst = () => { try { return window.matchMedia('(pointer: coarse)').matches; } catch (_e) { return false; } };

const KEYS = { ArrowUp: ['fwd', 1], ArrowDown: ['fwd', -1], ArrowLeft: ['turn', -1], ArrowRight: ['turn', 1], KeyW: ['fwd', 1], KeyS: ['fwd', -1], KeyA: ['side', -1], KeyD: ['side', 1] };

// The plan of the floor, with the person on it. Small in its corner, or large to pick a place.
function FloorPlan({ walkRef, i, w, h, look, big, onPlace, marks }) {
  const canvasRef = useRef(null); const personRef = useRef(null);
  const world = walkRef.current.world;
  const fit = useMemo(() => fitPlan(boundsOn(world, i), w, h), [world, i, w, h]);
  useLayoutEffect(() => {
    const c = canvasRef.current; const r = Math.min(3, window.devicePixelRatio || 1);
    c.width = Math.round(w * r); c.height = Math.round(h * r);
    const g = c.getContext('2d'); g.setTransform(r, 0, 0, r, 0, 0);
    drawPlan(g, planImage(world, i, document.createElement('canvas'), look.plan), world, fit, w, h);
    if (big) {
      g.font = '700 16px system-ui, sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.lineJoin = 'round';
      const here = world.names.filter((n) => n.level === world.storeys[i].level);
      const stairs = floorAt(world, i).mouths.map((m) => ({ text: `Stair ${m.stair.no}`, x: (m.stair.ends[0].x + m.stair.ends[1].x) / 2, z: (m.stair.ends[0].z + m.stair.ends[1].z) / 2 }));
      const taken = namesOn(stairs, fit, w, h, (t) => g.measureText(t).width);
      const rest = namesOn(here, fit, w, h, (t) => g.measureText(t).width).filter((n) => !taken.some((o) => Math.abs(o.x - n.x) < o.half + n.half && Math.abs(o.y - n.y) < 20));
      for (const n of [...taken, ...rest]) { g.strokeStyle = look.plan.ground; g.lineWidth = 5; g.strokeText(n.text, n.x, n.y); g.fillStyle = look.plan.word; g.fillText(n.text, n.x, n.y); }
    }
  }, [world, i, w, h, fit, big, look]);
  useEffect(() => {
    const put = (me) => { const el = personRef.current; if (!el) return; const q = toDots(fit, me.x, me.z); el.style.transform = `translate(${q.x.toFixed(1)}px,${q.y.toFixed(1)}px) rotate(${(-me.yaw).toFixed(3)}rad)`; };
    marks.current.add(put); put(walkRef.current.me);
    return () => { marks.current.delete(put); };
  }, [fit, marks, walkRef]);
  const s = big ? 34 : 26;
  return React.createElement('div', {
    style: { position: 'relative', width: w, height: h, touchAction: 'none', cursor: 'pointer' },
    onClick: big ? (e) => { const r = e.currentTarget.getBoundingClientRect(); const q = toFeet(fit, e.clientX - r.left, e.clientY - r.top); onPlace(q.x, q.z); } : undefined,
  },
  <canvas ref={canvasRef} style={{ width: w, height: h, display: 'block' }} />,
  <svg ref={personRef} width={s} height={s} viewBox="-13 -13 26 26" style={{ position: 'absolute', left: -s / 2, top: -s / 2, pointerEvents: 'none', transformOrigin: '50% 50%' }}>
    <path d="M0 -12 L8.5 9 L0 4.5 L-8.5 9 Z" fill={look.hi} stroke="#FFFFFF" strokeWidth="2" strokeLinejoin="round" />
  </svg>);
}

export default function ModelViewerWalk({ lend, lib, calm, onLeave }) {
  const { isDark } = useTheme();
  const base = isDark ? STUDIO.dark : STUDIO.light;
  const look = useMemo(() => ({ ...base, plan: isDark ? { ground: '#24384A', wall: '#C9DCEB', stair: '#3F8F7F', word: '#F0F5F9' } : { ground: '#F4F0E7', wall: '#3A4650', stair: '#7CC4B4', word: '#1B2630' } }), [base, isDark]);
  const boxRef = useRef(null); const stageRef = useRef(null); const knobRef = useRef(null); const ringRef = useRef(null); const darkRef = useRef(null);
  const walkRef = useRef(null); const marks = useRef(new Set());
  const [size, setSize] = useState(() => ({ w: window.innerWidth, h: window.innerHeight }));
  const [now, setNow] = useState(null);           // { i, level, name, offer, note, stairs, mode, flying }
  const [open, setOpen] = useState('');           // '' | 'floors' | 'plan' | 'about'
  const [hint, setHint] = useState(() => !seenHint());
  const [touch] = useState(touchFirst);
  const leaveRef = useRef(onLeave); leaveRef.current = onLeave;
  const openRef = useRef(open); openRef.current = open;

  // ── the surface, borrowed ──────────────────────────────────────────────────────────────────────────────────────────────
  // Working the floors out takes a slow phone a second or two: the building stays in sight under the words "Going inside", and the work is done in
  // short turns, so that Leave and Back answer at once. The surface is taken when the first floor is ready.
  useEffect(() => {
    let end = null; let stop = () => {};
    const none = (e) => { if (e && window.__mvStats) console.error(e); leaveRef.current('none'); };
    const frame = requestAnimationFrame(() => {
      const wares = lend(null);
      if (!wares) { none(); return; }
      stop = inSlices(walkSteps(lib.THREE, wares), (world) => { if (world) end = enter(world); else none(); }, { ms: 16, failed: none });
    });
    return () => { cancelAnimationFrame(frame); stop(); if (end) end(); };
  }, []);
  const enter = (world) => {
    const loan = lend(stageRef.current);
    if (!loan) { leaveRef.current('none'); return null; }
    let walk = null;
    try {
      walk = makeWalk({
        THREE: lib.THREE, renderer: loan.renderer, stage: stageRef.current, world, dark: isDark, calm, from: loan.from, stats: window.__mvStats || null,
        on: { change: setNow, frame: (me) => { for (const f of marks.current) f(me); if (darkRef.current) darkRef.current.style.opacity = me.dark.toFixed(3); } },
      });
    } catch (e) { walk = null; if (window.__mvStats) throw e; }
    if (!walk) { loan.back(); leaveRef.current('none'); return null; }
    walkRef.current = walk;
    if (window.__mvStats) window.__mvWalk = walk;
    setNow((n) => (n ? { ...n } : n));
    return () => { walkRef.current = null; if (window.__mvWalk === walk) window.__mvWalk = null; walk.dispose(); loan.back(); };
  };
  useEffect(() => { if (walkRef.current) walkRef.current.setTheme(isDark); }, [isDark]);

  // ── the page behind it does not move, and the window's size is followed ────────────────────────────────────────────────
  useEffect(() => {
    const root = document.documentElement; const was = [root.style.overflow, root.style.overscrollBehavior];
    root.style.overflow = 'hidden'; root.style.overscrollBehavior = 'none';
    const box = boxRef.current; const hold = (e) => { if (e.cancelable) e.preventDefault(); };
    const held = (e) => { if (!(e.target.closest && e.target.closest('[data-walk-scroll]')) && e.cancelable) e.preventDefault(); };
    box.addEventListener('touchmove', held, { passive: false }); box.addEventListener('gesturestart', hold); box.addEventListener('wheel', held, { passive: false }); box.addEventListener('contextmenu', hold);
    const resized = () => setSize({ w: box.clientWidth, h: box.clientHeight });
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resized) : null;
    if (ro) ro.observe(box);
    resized();
    try { box.focus({ preventScroll: true }); } catch (_e) { /* the keys are listened to on the page anyway */ }
    return () => { root.style.overflow = was[0]; root.style.overscrollBehavior = was[1]; if (ro) ro.disconnect(); };
  }, []);

  const doneHint = useCallback(() => { keepHint(); setHint(false); }, []);
  useEffect(() => { if (!hint || !now || now.flying) return undefined; const t = setTimeout(doneHint, 12000); return () => clearTimeout(t); }, [hint, now && now.flying, doneHint]);

  // ── the hands ──────────────────────────────────────────────────────────────────────────────────────────────────────────
  const hand = useRef({ stick: null, looks: new Map(), keys: new Set() });
  const tell = useCallback(() => {
    const w = walkRef.current; if (!w) return;
    const h = hand.current; const a = { fwd: 0, side: 0, turn: 0 };
    for (const k of h.keys) if (KEYS[k]) a[KEYS[k][0]] += KEYS[k][1];
    if (h.stick) { a.fwd += h.stick.fwd; a.side += h.stick.side; }
    Object.assign(w.hands, a, { held: Boolean(a.fwd || a.side || a.turn) });
    if (w.hands.held) w.wake();
  }, []);
  const moveKnob = (x, y) => { if (knobRef.current) knobRef.current.style.transform = `translate(${x}px,${y}px)`; };
  const steer = (e) => {
    const h = hand.current; const r = ringRef.current.getBoundingClientRect();
    let x = e.clientX - (r.left + r.width / 2); let y = e.clientY - (r.top + r.height / 2);
    const d = Math.hypot(x, y); const k = d > STICK ? STICK / d : 1;
    x *= k; y *= k; moveKnob(x, y);
    const p = Math.min(1, d / STICK); const go = p < 0.14 ? 0 : (p - 0.14) / 0.86;       // a thumb at rest is never quite in the middle
    h.stick.fwd = d ? (-y / Math.max(1, Math.hypot(x, y))) * go : 0; h.stick.side = d ? (x / Math.max(1, Math.hypot(x, y))) * go : 0;
    tell();
  };
  const grab = (e) => { try { e.currentTarget.setPointerCapture(e.pointerId); } catch (_e) { /* an old phone: the finger is followed as long as it stays on the picture */ } };
  const stickDown = (e) => { e.preventDefault(); e.stopPropagation(); if (hand.current.stick) return; grab(e); hand.current.stick = { id: e.pointerId, fwd: 0, side: 0 }; steer(e); };
  const stickMove = (e) => { const s = hand.current.stick; if (s && s.id === e.pointerId) steer(e); };
  const stickUp = (e) => { const s = hand.current.stick; if (!s || s.id !== e.pointerId) return; const far = Math.hypot(s.fwd, s.side); hand.current.stick = null; moveKnob(0, 0); tell(); if (hint && (far || !s)) doneHint(); };
  const lookDown = (e) => {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    if (openRef.current) { setOpen(''); return; }
    grab(e);
    hand.current.looks.set(e.pointerId, { x: e.clientX, y: e.clientY, x0: e.clientX, y0: e.clientY, at: performance.now(), far: 0 });
  };
  const lookMove = (e) => {
    const q = hand.current.looks.get(e.pointerId); if (!q || !walkRef.current) return;
    const dx = e.clientX - q.x; const dy = e.clientY - q.y;
    q.far = Math.max(q.far, Math.hypot(e.clientX - q.x0, e.clientY - q.y0));
    q.x = e.clientX; q.y = e.clientY;
    if (q.far > TAP_PX) walkRef.current.look(dx, dy);
  };
  const lookUp = (e) => {
    const q = hand.current.looks.get(e.pointerId); hand.current.looks.delete(e.pointerId);
    if (!q || !walkRef.current || e.type === 'pointercancel' || q.far > TAP_PX || performance.now() - q.at > TAP_MS) return;
    const r = stageRef.current.getBoundingClientRect();
    const how = walkRef.current.tap(e.clientX - r.left, e.clientY - r.top);
    if (hint && how !== 'none') doneHint();
  };
  useEffect(() => {
    const h = hand.current;
    const down = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); if (openRef.current) setOpen(''); else leaveRef.current(); return; }
      if (e.ctrlKey || e.metaKey || e.altKey || !KEYS[e.code]) return;
      e.preventDefault(); e.stopPropagation(); h.keys.add(e.code); tell(); if (hint) doneHint();
    };
    const up = (e) => { if (h.keys.delete(e.code)) tell(); };
    const none = () => { h.keys.clear(); h.stick = null; h.looks.clear(); moveKnob(0, 0); tell(); };      // the window was left with a key still down
    window.addEventListener('keydown', down, true); window.addEventListener('keyup', up, true); window.addEventListener('blur', none); document.addEventListener('visibilitychange', none);
    return () => { window.removeEventListener('keydown', down, true); window.removeEventListener('keyup', up, true); window.removeEventListener('blur', none); document.removeEventListener('visibilitychange', none); };
  }, [tell, hint, doneHint]);

  // ── what is on the picture ─────────────────────────────────────────────────────────────────────────────────────────────
  const walk = walkRef.current; const world = walk && walk.world;
  const ready = Boolean(walk && now && !now.flying);
  const ink = look.tagInk; const card = { backgroundColor: look.tag, borderColor: look.tagLine };
  const small = size.w < 700;
  const mini = small ? { w: 146, h: 122 } : { w: 208, h: 164 };
  const ground = useMemo(() => (world && now ? boundsOn(world, now.i) : null), [world, now && now.i]);
  const bigW = Math.min(size.w - 40, 920, ground ? ((size.h - 190) * (ground.x1 - ground.x0)) / (ground.z1 - ground.z0) : 920);
  const bigH = ground ? (bigW * (ground.z1 - ground.z0)) / (ground.x1 - ground.x0) : 300;
  const pickFloor = (i) => { setOpen(''); walk.toFloor(i); };
  const toStairs = () => { setOpen(''); const q = stairGoal(walk); if (q) { walk.climbNear(q); } };
  const place = (x, z) => { const f = floorAt(world, walk.me.i); const near = freeNear(world, f, x, z, 40); if (!near) return; setOpen(''); walk.toPlace(near.x, near.z); };
  const stairs = ready && now.mode === 'floor' && !open ? now.stairs.filter((q, k, all) => all.findIndex((o) => o.up === q.up && o.to === q.to) === k).slice(0, 2).sort((p, q) => Number(q.up) - Number(p.up)) : [];
  const offered = ready && now.offer && !open;
  const hasStairs = Boolean(world && ready && (floorAt(world, now.i).mouths.length || world.places.some((q) => q.lo === now.i || q.hi === now.i)));

  const body = (
    <div ref={boxRef} role="dialog" aria-modal="true" aria-label={WALK_WORDS.label} tabIndex={-1} data-testid="walk"
         style={{ position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, zIndex: 9999, background: now ? (isDark ? '#1D2C3A' : '#D9D3C8') : 'transparent', overflow: 'hidden', touchAction: 'none', userSelect: 'none', WebkitUserSelect: 'none', WebkitTouchCallout: 'none', WebkitTapHighlightColor: 'transparent', outline: 'none' }}>
      <div ref={stageRef} style={{ position: 'absolute', inset: 0 }} />
      <div data-testid="walk-look" onPointerDown={lookDown} onPointerMove={lookMove} onPointerUp={lookUp} onPointerCancel={lookUp}
           style={{ position: 'absolute', inset: 0, touchAction: 'none', cursor: 'grab' }} />
      <div ref={darkRef} style={{ position: 'absolute', inset: 0, background: isDark ? '#0E1820' : '#EDE8DE', opacity: 0, pointerEvents: 'none' }} />

      {now ? null : <div aria-live="polite" style={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', pointerEvents: 'none' }}><View style={[styles.pill, card]}><Text style={[styles.pillText, { color: ink }]}>{WALK_WORDS.going}</Text></View></div>}
      <View style={styles.top} pointerEvents="box-none">
        <Pressable onPress={() => onLeave()} accessibilityRole="button" accessibilityLabel={WALK_WORDS.leaveLong} style={({ pressed }) => [styles.pill, card, pressed ? styles.pressed : null]}>
          <X size={22} color={ink} /><Text style={[styles.pillText, { color: ink }]}>{WALK_WORDS.leave}</Text>
        </Pressable>
        {now ? (
          <Pressable onPress={() => ready && setOpen(open === 'floors' ? '' : 'floors')} accessibilityRole="button" aria-expanded={open === 'floors'}
                     accessibilityLabel={`${floorTitle(now.level)}${now.name ? `, ${now.name}` : ''}. ${WALK_WORDS.pickLong}`} style={({ pressed }) => [styles.pill, styles.where, card, pressed ? styles.pressed : null]}>
            <View style={styles.whereWords}>
              <Text style={[styles.pillText, { color: ink }]} numberOfLines={1}>{floorTitle(now.level)}</Text>
              {now.name ? <Text style={[styles.room, { color: ink }]} numberOfLines={1}>{now.name}</Text> : null}
            </View>
            <ChevronDown size={20} color={ink} />
          </Pressable>
        ) : null}
        <Pressable onPress={() => setOpen(open === 'about' ? '' : 'about')} accessibilityRole="button" accessibilityLabel={WALK_WORDS.aboutLong} aria-expanded={open === 'about'}
                   style={({ pressed }) => [styles.pill, styles.round, card, pressed ? styles.pressed : null]}><Info size={22} color={ink} /></Pressable>
      </View>

      {ready && open !== 'plan' && open !== 'floors' && open !== 'about' ? (
        <View style={[styles.mini, card]}>
          <Pressable onPress={() => setOpen('plan')} accessibilityRole="button" accessibilityLabel={WALK_WORDS.planLong}>
            <FloorPlan walkRef={walkRef} i={now.i} w={mini.w} h={mini.h} look={look} marks={marks} />
          </Pressable>
        </View>
      ) : null}

      {open === 'about' ? <View style={[styles.about, card]} accessibilityLiveRegion="polite"><Text style={[styles.say, { color: ink }]}>{WALK_WORDS.truth}{world && world.stairs.some((q) => !q.read) ? ` ${WALK_WORDS.wayUnread}` : ''}</Text></View> : null}

      {open === 'floors' && ready ? (
        <View style={[styles.list, card]}>
          <div data-walk-scroll="1" style={{ overflowY: 'auto', maxHeight: Math.max(160, size.h - 170), touchAction: 'pan-y', padding: 10 }}>
            <View style={styles.floors} accessibilityRole="radiogroup" accessibilityLabel={WALK_WORDS.pickLong}>
              {world.storeys.map((s, i) => ({ s, i })).reverse().map(({ s, i }) => (
                <Pressable key={s.level} onPress={() => pickFloor(i)} accessibilityRole="radio" aria-checked={i === now.i}
                           style={({ pressed }) => [styles.floor, { backgroundColor: i === now.i ? look.hi : 'transparent', borderColor: look.tagLine }, pressed ? styles.pressed : null]}>
                  <Text style={[styles.pillText, { color: i === now.i ? look.hiInk : ink }]}>{floorTitle(s.level)}</Text>
                </Pressable>
              ))}
              {hasStairs ? <PlanButton title={WALK_WORDS.toStairs} onPress={toStairs} icon={(c) => <ArrowUp size={20} color={c} />} />
                : <Text style={[styles.say, { color: ink, padding: 6 }]}>{WALK_WORDS.noStair}</Text>}
            </View>
          </div>
        </View>
      ) : null}

      {open === 'plan' && ready ? (
        <View style={[styles.plan, card, { width: bigW + 20, marginLeft: -(bigW + 20) / 2 }]}>
          <View style={styles.planHead}>
            <Text style={[styles.pillText, styles.grow, { color: ink }]}>{WALK_WORDS.pickPlace}</Text>
            <Pressable onPress={() => setOpen('')} accessibilityRole="button" accessibilityLabel={WALK_WORDS.closePlan} style={styles.close}><X size={24} color={ink} /></Pressable>
          </View>
          <FloorPlan walkRef={walkRef} i={now.i} w={bigW} h={bigH} look={look} big marks={marks} onPlace={place} />
        </View>
      ) : null}

      <div data-testid="walk-stick" onPointerDown={stickDown} onPointerMove={stickMove} onPointerUp={stickUp} onPointerCancel={stickUp}
           style={{ position: 'absolute', left: 6, bottom: 'calc(6px + env(safe-area-inset-bottom, 0px))', width: 164, height: 164, display: touch && now && open !== 'plan' ? 'flex' : 'none', alignItems: 'center', justifyContent: 'center', touchAction: 'none' }}
           role="img" aria-label={WALK_WORDS.stick}>
        <div ref={ringRef} style={{ width: 128, height: 128, borderRadius: 64, background: isDark ? 'rgba(14,24,32,0.42)' : 'rgba(255,255,255,0.5)', border: `2px solid ${isDark ? 'rgba(240,245,249,0.65)' : 'rgba(27,38,48,0.5)'}`, display: 'flex', alignItems: 'center', justifyContent: 'center', boxSizing: 'border-box' }}>
          <div ref={knobRef} style={{ width: 60, height: 60, borderRadius: 30, background: isDark ? '#D3E0EA' : look.tag, border: `2px solid ${look.tagLine}`, boxShadow: '0 3px 10px rgba(0,0,0,0.3)', willChange: 'transform', boxSizing: 'border-box' }} />
        </div>
      </div>

      <View style={[styles.low, touch && small ? styles.lowRight : styles.lowMid]} pointerEvents="box-none">
        {hint && ready && !open && !stairs.length && !offered ? <View style={[styles.note, card]} pointerEvents="none"><Text style={[styles.say, { color: ink }]}>{touch ? WALK_WORDS.hintTouch : WALK_WORDS.hintKeys}</Text></View> : null}
        {ready && now.note === 'edge' && !open ? <View style={[styles.note, card]} pointerEvents="none"><Text style={[styles.say, { color: ink }]}>{WALK_WORDS.edge}</Text></View> : null}
        {offered ? (
          <View style={[styles.note, card]} accessibilityLiveRegion="polite">
            <Text style={[styles.say, { color: ink }]}>{WALK_WORDS.noDoor}</Text>
            <PlanButton variant="primary" title={WALK_WORDS.through} onPress={() => walk.through()} icon={(c) => <DoorOpen size={20} color={c} />} style={styles.go} />
          </View>
        ) : null}
        {!offered ? stairs.map((q) => (
          <PlanButton key={`${q.no}${q.up}`} variant="primary" title={stairButton(q.up, world.storeys[q.to].level)} onPress={() => { walk.climb(q); if (hint) doneHint(); }}
                      icon={(c) => (q.up ? <ArrowUp size={22} color={c} /> : <ArrowDown size={22} color={c} />)} style={styles.go} />
        )) : null}
      </View>
    </div>
  );
  return createPortal(body, document.body);
}

const stairGoal = (walk) => walk.nearestStair();

const styles = StyleSheet.create({
  top: { position: 'absolute', top: 'max(10px, env(safe-area-inset-top, 0px))', left: 10, right: 10, flexDirection: 'row', gap: 8, alignItems: 'flex-start' },
  pill: { minHeight: 50, borderRadius: 14, borderWidth: 1, paddingHorizontal: 14, flexDirection: 'row', alignItems: 'center', gap: 8, boxShadow: '0 3px 12px rgba(0,0,0,0.22)' },
  round: { width: 50, paddingHorizontal: 0, justifyContent: 'center' },
  where: { flexShrink: 1, flexGrow: 1, maxWidth: 340, marginLeft: 'auto', marginRight: 'auto', justifyContent: 'center' },
  whereWords: { flexShrink: 1 },
  pillText: { fontSize: 18, lineHeight: 23, fontWeight: '800' },
  room: { fontSize: 16, lineHeight: 20, fontWeight: '600' },
  pressed: { opacity: 0.8 },
  mini: { position: 'absolute', top: 'calc(max(10px, env(safe-area-inset-top, 0px)) + 60px)', right: 10, borderWidth: 1, borderRadius: 14, padding: 4, overflow: 'hidden', boxShadow: '0 3px 12px rgba(0,0,0,0.22)' },
  about: { position: 'absolute', top: 'calc(max(10px, env(safe-area-inset-top, 0px)) + 60px)', right: 10, maxWidth: 340, borderWidth: 1, borderRadius: 14, padding: 14 },
  list: { position: 'absolute', top: 'calc(max(10px, env(safe-area-inset-top, 0px)) + 60px)', left: '50%', width: 270, marginLeft: -135, borderWidth: 1, borderRadius: 16, overflow: 'hidden', boxShadow: '0 6px 24px rgba(0,0,0,0.3)' },
  floors: { gap: 6 },
  floor: { minHeight: 50, borderRadius: 12, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  plan: { position: 'absolute', top: 'calc(max(10px, env(safe-area-inset-top, 0px)) + 60px)', left: '50%', borderWidth: 1, borderRadius: 16, padding: 9, boxShadow: '0 6px 24px rgba(0,0,0,0.3)' },
  planHead: { flexDirection: 'row', alignItems: 'center', minHeight: 48, paddingLeft: 6 },
  close: { width: 48, height: 48, alignItems: 'center', justifyContent: 'center' },
  grow: { flex: 1, ...LONGEST_WORD },
  low: { position: 'absolute', bottom: 'calc(14px + env(safe-area-inset-bottom, 0px))', gap: 8 },
  lowRight: { right: 10, left: 168, alignItems: 'flex-end' },
  lowMid: { left: 0, right: 0, alignItems: 'center' },
  note: { borderWidth: 1, borderRadius: 14, padding: 12, gap: 8, maxWidth: 420, boxShadow: '0 3px 12px rgba(0,0,0,0.22)' },
  say: { fontSize: 17, lineHeight: 23, fontWeight: '600' },
  go: { minHeight: 54, paddingHorizontal: 12, borderRadius: 14 },
});
