import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  View, Text, StyleSheet, ScrollView, Pressable, ActivityIndicator, useWindowDimensions,
} from 'react-native';
import { useRouter, useLocalSearchParams } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import { ArrowLeft, CheckCircle2 } from 'lucide-react-native';
import AnimatedBackground from '../../../src/components/AnimatedBackground';
import { GlassCard } from '../../../src/components/GlassCard';
import { SoftPebble } from '../../../src/components/SoftPanel';
import { PlanButton } from '../../../src/components/PlanUI';
import TapPicture from '../../../src/components/TapPicture';
import ZoomPicture from '../../../src/components/ZoomPicture';
import HeaderBrand from '../../../src/components/HeaderBrand';
import { planToolsAPI } from '../../../src/utils/api';
import { useAuth } from '../../../src/context/AuthContext';
import { useTheme } from '../../../src/context/ThemeContext';
import { useIsDesktop } from '../../../src/hooks/useIsDesktop';
import { spacing } from '../../../src/styles/theme';
import { canUsePlanTools } from '../../../src/utils/planTools';
import {
  progressWords, progressShare, nextToAnswer, unsureCount, preparingWords, preparingShare, doneWords, withAnswer, isFloorQuestion,
  NOTHING_TO_ASK, SAVE_NOTE, failWords, isDeckQuestion, mergeDeck, sameAsFor,
  isWallQuestion, mergeWalls, wallProgressWords, wallProgressShare, WALL_ANSWER_NOTES,
  TAP_TITLE, TAP_HELP, toggleTap, tapWords,
} from '../../../src/utils/planQuestions';

// Project -> Takeoff & Model -> "quick questions". For somebody who has never used an app:
// ONE picture, ONE question, three big buttons. The picture is the exact spot on the drawing with
// the printed tag in a yellow box. "Not sure" is always allowed and leaves that count unconfirmed.
// The server (lib/plan_spot_questions.py) chooses the few questions and keeps each answer with who
// gave it, their role and the date. Words 18 points or more; every tap 56 or taller.

const POLL_MS = 5000;

function Bar({ share, colors }) {
  return (
    <View style={[styles.bar, { backgroundColor: colors.border.subtle }]} accessibilityRole="progressbar"
          accessibilityValue={{ min: 0, max: 100, now: Math.round(share * 100) }}>
      <View style={[styles.barFill, { width: `${Math.max(2, Math.round(share * 100))}%`, backgroundColor: colors.primary }]} />
    </View>
  );
}

export default function PlanQuestionsScreen() {
  const router = useRouter();
  const { id } = useLocalSearchParams();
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
  const [askH, setAskH] = useState(190);       // measured height of a wall question's heading + place (phones)
  const [saving, setSaving] = useState(false);
  const [follow, setFollow] = useState(null);       // after a No on a wall question: { id, hash, taps, to }
  const [slab, setSlab] = useState({ key: '', uri: '', state: 'idle', option: '' });   // a deck question: the drawing of one choice
  const [note, setNote] = useState('');
  const seq = useRef(0);

  const load = useCallback(async () => {
    try {
      const spot = await planToolsAPI.spotQuestions(projectId);
      let deck = null;
      try { deck = await planToolsAPI.deckQuestions(projectId); } catch (e) { deck = null; }
      let walls = null;
      try { walls = await planToolsAPI.wallQuestions(projectId); } catch (e) { walls = null; }
      const d = mergeWalls(mergeDeck(spot, deck), walls);
      setData(d);
      setLoadState('ok');
      return d;
    } catch (e) {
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
    setNote('');
    try { await planToolsAPI.spotPrepare(projectId); } catch (e) { setNote(failWords(e)); return; }
    await load();
  }, [projectId, load]);

  const questions = (data && data.questions) || [];
  const q = questions[index] || null;
  const scrollRef = useRef(null);
  const win = useWindowDimensions();
  // a new question starts at the top: the picture first (the buttons are far below it, so the page was left scrolled down)
  useEffect(() => { if (scrollRef.current && scrollRef.current.scrollTo) scrollRef.current.scrollTo({ y: 0, animated: false }); }, [q && q.id]);

  // Start at the first question nobody has answered, once per list.
  const startedFor = useRef('');
  useEffect(() => {
    const key = questions.map((x) => x.spot_id).join(',');
    if (key && startedFor.current !== key) {
      startedFor.current = key;
      const i = nextToAnswer(questions, 0);
      setIndex(i < 0 ? 0 : i);
    }
  }, [questions]);

  // The picture of the question on screen.
  useEffect(() => {
    if (!q || !allowed) return undefined;
    const key = `${q.group_id}/${q.spot_id}`;
    const n = (seq.current += 1);
    setImage({ key, uri: '', state: 'loading', width: 0, height: 0 });
    setSlab({ key: '', uri: '', state: 'idle', option: '' });
    const fetchPic = isWallQuestion(q) ? planToolsAPI.wallCrop(projectId, q.id)
      : isDeckQuestion(q) ? planToolsAPI.deckCrop(projectId, q.id, 'wall', 0)
        : planToolsAPI.spotCrop(projectId, q.group_id, q.spot_id);
    fetchPic
      .then((r) => { if (n === seq.current) setImage({ key, uri: r.image, state: 'ok', width: r.width, height: r.height }); })
      .catch(() => { if (n === seq.current) setImage({ key, uri: '', state: 'failed', width: 0, height: 0 }); });
    return undefined;
  }, [q && q.group_id, q && q.spot_id, projectId, allowed]); // eslint-disable-line react-hooks/exhaustive-deps

  const answer = useCallback(async (value, sameAs) => {
    if (!q || saving) return;
    const choice = value;
    setSaving(true);
    setNote('');
    try {
      const res = isWallQuestion(q) ? await planToolsAPI.wallAnswer(projectId, q.id, value, q.geometry_hash)
        : isDeckQuestion(q) ? await planToolsAPI.deckAnswer(projectId, q.id, value, sameAs)
          : await planToolsAPI.spotAnswer(projectId, q.group_id, q.spot_id, value);
      if (isDeckQuestion(q)) value = res && res.answer === 'yes' ? 'yes' : 'not_sure';
      const picked = choice;
      let next = withAnswer(questions, index, value, !!(res && res.reset_completeness));
      if (isDeckQuestion(q)) next = next.map((x, i) => (i === index ? { ...x, picked_option: x.options.some((o) => o.id === picked) ? picked : null } : x));
      const to = nextToAnswer(next, index + 1);
      if (isWallQuestion(q) && value === 'no') {
        // The No is saved. One optional follow-up before moving on: where is a wall missing?
        setData((d) => ({ ...d, questions: next }));
        setFollow({ id: q.id, hash: q.geometry_hash, taps: [], to });
        return;
      }
      if (to < 0) {
        // The batch is finished: ask the server for what comes next (or "all done").
        startedFor.current = '';
        await load();
        setIndex(0);
      } else {
        setData((d) => ({ ...d, questions: next }));
        setIndex(to);
      }
    } catch (e) {
      setNote(failWords(e));
      if (e && e.response && e.response.status === 409) { startedFor.current = ''; load(); }
    } finally {
      setSaving(false);
    }
  }, [q, saving, questions, index, projectId, load]);

  // After a No: send the places tapped (optional), then go on to the next question.
  const finishFollow = useCallback(async (send) => {
    const f = follow;
    if (!f || saving) return;
    setSaving(true);
    setNote('');
    try {
      if (send && f.taps.length) await planToolsAPI.wallAnswer(projectId, f.id, 'no', f.hash, f.taps);
    } catch (e) {
      // the places are a bonus: the No itself is already saved. Say so and go on.
      setNote('The places were not saved. Your No is saved.');
    }
    try {
      setFollow(null);
      if (f.to < 0) { startedFor.current = ''; await load(); setIndex(0); } else { setIndex(f.to); }
    } finally {
      setSaving(false);
    }
  }, [follow, saving, projectId, load]);

  const showSlab = useCallback(async (optIndex, optId, k) => {
    const n = (seq.current += 1);
    const key = `${optId}:${k}`;
    setSlab({ key, uri: '', state: 'loading', option: key });
    try {
      const r = await planToolsAPI.deckCrop(projectId, q.id, 'slab', optIndex, k);
      if (n === seq.current) setSlab({ key, uri: r.image, state: 'ok', option: key, width: r.width, height: r.height, boxed: r.boxed !== false });
    } catch (e) {
      if (n === seq.current) setSlab({ key, uri: '', state: 'failed', option: key });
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
        <Text style={[styles.body2, sub]}>Check the internet, then try again.</Text>
        <PlanButton big variant="primary" title="Try again" onPress={() => { setLoadState('loading'); load(); }} />
      </GlassCard>);
  }

  // ── the app is finding the places on the drawings ─────────────────────────
  if (data.state === 'needs_prepare' || data.state === 'preparing') {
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
        {note ? <Text style={[styles.small, { color: colors.status.error }]}>{note}</Text> : null}
      </GlassCard>);
  }

  // ── nothing to ask / all answered ─────────────────────────────────────────
  if (data.state === 'none' || data.state === 'done' || !q) {
    const words = data.state === 'none' ? { ...NOTHING_TO_ASK, extra: '' } : doneWords(data);
    return wrap(
      <GlassCard style={styles.cardGap} contentStyle={styles.pad} hoverEffect={false}>
        <View style={styles.row}>
          <CheckCircle2 size={34} color={colors.status.success} />
          <Text style={[styles.h1, styles.grow, text]}>{words.title}</Text>
        </View>
        <Text style={[styles.body2, sub]}>{words.body}</Text>
        {words.extra ? <Text style={[styles.body2, sub]}>{words.extra}</Text> : null}
        <PlanButton big variant="primary" title="Back to Takeoff & Model" onPress={() => router.back()} />
      </GlassCard>);
  }


  // ── ONE QUESTION ───────────────────────────────────────────────────────────
  const unsure = unsureCount(questions);
  const deck = isDeckQuestion(q);
  const wall = isWallQuestion(q);
  const others = questions.filter((x) => !isWallQuestion(x));     // the wall questions count on their own ("12 of 64 answered")
  const sameAs = deck ? (sameAsFor(questions, index) || q.same_as) : null;
  const side = wall && isDesktop;       // a wall question on a laptop: the picture beside the question, both on the first screen
  // A wall question on a phone (under 768 px): the picture, the question AND the Yes button all on the first screen.
  // The picture takes what is left under the page top and the measured heading, never less than 30% of the screen.
  const phoneWall = wall && !isDesktop && win.width < 768;
  const PHONE_TOP_PT = 266;             // page top, progress bar, the picture card's padding + "Make the picture bigger", gaps
  const PHONE_YES_PT = 146;             // the Yes and No row (their words wrap to three lines side by side) and its gap
  const picHeight = !wall ? undefined
    : phoneWall ? Math.round(Math.max(win.height * 0.3, Math.min(win.height * 0.5, win.height - PHONE_TOP_PT - askH - PHONE_YES_PT)))
    : Math.round(win.height * (side ? 0.78 : 0.5));
  const picture = (
      <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>
        <ZoomPicture maxHeight={picHeight}
          uri={image.key === `${q.group_id}/${q.spot_id}` ? image.uri : ''}
          state={image.key === `${q.group_id}/${q.spot_id}` ? image.state : 'loading'}
          width={image.width} height={image.height}
          startZoom={isFloorQuestion(q) ? 2 : 1}
          bigName={isFloorQuestion(q) ? 'Make the floor bigger and look around' : 'Make the picture bigger'}
          label={wall ? `The walls of ${q.title}: blue lines are the walls the app counts for this apartment. A name beside a grey wall is the apartment asked about it.` : deck ? 'The wall drawing. The yellow box is where the drawings say the wall goes from the slab up to the underside of the deck.' : isFloorQuestion(q) ? `The whole floor, sheet ${q.sheet}. Every counted ${q.tag} has a green box.` : `The drawing at the mark ${q.tag}. The yellow box is the place asked about.`}
        />
      </GlassCard>);
  const asking = (
    <View>
      <View onLayout={phoneWall ? (e) => { const h = Math.round(e.nativeEvent.layout.height); if (h && Math.abs(h - askH) > 2) setAskH(h); } : undefined}>
        <Text style={[styles.question, text]}>{q.question}</Text>
        <Text style={[styles.where, sub]}>{q.where}</Text>
        {q.callout ? <Text style={[styles.body2, text, styles.callout]}>{q.callout}</Text> : null}
      </View>
      {phoneWall ? null : <Text style={[styles.body2, sub]}>{q.help}</Text>}
      {wall ? (
        <View style={styles.buttons}>
          {phoneWall ? (
            // a phone: Yes and No side by side, the same size, the same look - neither is the lesser choice
            <View style={styles.pair}>
              <PlanButton big grow variant="tonal" title={q.buttons.yes} busy={saving} onPress={() => answer('yes')} />
              <PlanButton big grow variant="tonal" title={q.buttons.no} disabled={saving} onPress={() => answer('no')} />
            </View>
          ) : (
            <>
              <PlanButton big variant="primary" title={q.buttons.yes} busy={saving} onPress={() => answer('yes')} />
              <PlanButton big title={q.buttons.no} disabled={saving} onPress={() => answer('no')} />
            </>
          )}
          <PlanButton big variant="plain" title={q.buttons.not_sure} disabled={saving} onPress={() => answer('not_sure')} />
          {phoneWall ? <Text style={[styles.body2, sub]}>{q.help}</Text> : null}
          {q.answer ? <Text style={[styles.small, sub]}>{WALL_ANSWER_NOTES[q.answer]}{q.provenance ? ` (${q.provenance})` : ''}</Text> : null}
          {q.stale ? <Text style={[styles.small, sub]}>The drawings were read again and these walls changed since the last answer, so you are asked again.</Text> : null}
        </View>
      ) : deck ? (
        <View style={styles.buttons}>
          {q.types ? <Text style={[styles.small, sub]}>Walls this is about: {q.types}.{q.layers ? ` Board: ${q.layers}.` : ''}</Text> : null}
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
          <PlanButton big variant="plain" title={q.buttons.not_sure} disabled={saving} onPress={() => answer('not_sure')} />
          {q.provenance ? <Text style={[styles.small, sub]}>Answered: {q.provenance}.</Text> : null}
        </View>
      ) : (
      <View style={styles.buttons}>
        <PlanButton big variant="primary" title={q.buttons.yes} busy={saving} onPress={() => answer('yes')} />
        <PlanButton big title={q.buttons.no} disabled={saving} onPress={() => answer('no')} />
        <PlanButton big variant="plain" title={q.buttons.not_sure} disabled={saving} onPress={() => answer('not_sure')} />
      </View>
      )}
      {note ? <Text style={[styles.body2, { color: colors.status.error }]}>{note}</Text> : null}
      <Text style={[styles.small, sub]}>{q.finishes} {SAVE_NOTE}</Text>
      {unsure ? <Text style={[styles.small, sub]}>"Not sure" leaves that count unconfirmed. It is asked again later.</Text> : null}
      {index > 0 ? (
        <PlanButton variant="plain" title="Go back one question" disabled={saving} onPress={() => setIndex(index - 1)} />
      ) : null}
    </View>);
  if (wall && follow && follow.id === q.id && image.state === 'ok') {
    const tapping = (
      <View>
        <Text style={[styles.question, text]}>{TAP_TITLE}</Text>
        <Text style={[styles.body2, sub]}>{TAP_HELP}</Text>
        <Text style={[styles.where, sub]}>{tapWords(follow.taps.length)}</Text>
        <View style={styles.buttons}>
          <PlanButton big variant="primary" title={follow.taps.length ? 'Send these places and go on' : 'Go on'} busy={saving}
                      onPress={() => finishFollow(true)} />
          <PlanButton big variant="plain" title="Skip" disabled={saving} onPress={() => finishFollow(false)} />
        </View>
        {note ? <Text style={[styles.body2, { color: colors.status.error }]}>{note}</Text> : null}
      </View>);
    const tapPic = (
      <GlassCard style={styles.cardGap} contentStyle={styles.picCard} hoverEffect={false}>
        <TapPicture uri={image.uri} width={image.width} height={image.height} taps={follow.taps} maxHeight={picHeight}
          label="The drawing. Tap on a wall the blue lines miss."
          onTap={(t) => setFollow((f) => (f ? { ...f, taps: toggleTap(f.taps, t) } : f))} />
      </GlassCard>);
    return wrap(
      <View>
        <Text style={[styles.step, text]}>No. Thank you.</Text>
        {side ? (
          <View style={styles.sideBySide}><View style={styles.sidePic}>{tapPic}</View><View style={styles.sideAsk}>{tapping}</View></View>
        ) : (<View>{tapPic}{tapping}</View>)}
      </View>);
  }
  return wrap(
    <View>
      <Text style={[styles.step, text]}>{wall ? wallProgressWords(questions) : progressWords(index, others.length)}</Text>
      <Bar share={wall ? wallProgressShare(questions) : progressShare(others)} colors={colors} />
      {side ? (
        <View style={styles.sideBySide}>
          <View style={styles.sidePic}>{picture}</View>
          <View style={styles.sideAsk}>{asking}</View>
        </View>
      ) : (<View>{picture}{asking}</View>)}
    </View>);
}

const styles = StyleSheet.create({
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
  barFill: { height: 12, borderRadius: 6 },
  question: { fontSize: 32, lineHeight: 38, fontWeight: '800', letterSpacing: -0.5, marginTop: spacing.sm },
  where: { fontSize: 20, lineHeight: 26, fontWeight: '600', marginBottom: spacing.sm },
  body2: { fontSize: 18, lineHeight: 26 },
  callout: { fontWeight: '700', marginBottom: 6 },
  small: { fontSize: 16, lineHeight: 24 },
  label: { fontSize: 18, fontWeight: '700' },
  buttons: { gap: spacing.sm, marginVertical: spacing.md },
  pair: { flexDirection: 'row', gap: spacing.sm },
  optionBox: { gap: spacing.xs, marginBottom: spacing.sm },
});
