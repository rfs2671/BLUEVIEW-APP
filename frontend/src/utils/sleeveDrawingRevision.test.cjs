// Run: node src/utils/sleeveDrawingRevision.test.cjs
// The open sleeve drawing follows the reading: when the drawings were read again, the floor and its pictures are fetched again, and an answer says what the
// question showed. The real component is run, with a few lines in the place of React.
const fs = require('fs');
const path = require('path');
const babel = require('@babel/core');
const { loadEsm } = require('./esmHarness.cjs');
const FILE = path.join(__dirname, '..', 'components', 'SleeveDrawing.jsx');
const FIX = JSON.parse(fs.readFileSync(path.join(__dirname, '..', '..', 'scripts', 'fixtures', 'sleeve_drawing.json'), 'utf8'));

let pass = 0, fail = 0;
function ok(cond, label) { if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); } }

// ── state and effects of each component, kept by where it stands in the tree ──
const kept = new Map();
let here = null, at = 0, dirty = false, effects = [];
const slot = (make) => { const s = here; const i = at++; if (!(i in s)) s[i] = make(); return s[i]; };
const changed = (a, b) => !a || !b || a.length !== b.length || a.some((x, i) => !Object.is(x, b[i]));
const React = {
  createElement: (type, props, ...kids) => ({ type, props: { ...props, children: kids.length > 1 ? kids : kids[0] }, key: props && props.key }),
  Fragment: 'fragment',
  useState: (v) => { const s = slot(() => ({ v: typeof v === 'function' ? v() : v })); return [s.v, (n) => { const w = typeof n === 'function' ? n(s.v) : n; if (!Object.is(w, s.v)) { s.v = w; dirty = true; } }]; },
  useRef: (v) => slot(() => ({ current: v })),
  useMemo: (f, deps) => { const s = slot(() => ({})); if (changed(s.deps, deps)) { s.v = f(); s.deps = deps; } return s.v; },
  useCallback: (f, deps) => { const s = slot(() => ({})); if (changed(s.deps, deps)) { s.f = f; s.deps = deps; } return s.f; },
  useEffect: (f, deps) => { const s = slot(() => ({})); if (changed(s.deps, deps)) { s.deps = deps; effects.push(() => { if (s.off) s.off(); s.off = f(); }); } },
};
let nodes = [];
function walk(el, where) {
  if (Array.isArray(el)) return el.forEach((e, i) => walk(e, `${where}/${(e && e.key) || i}`));
  if (!el || typeof el !== 'object') return undefined;
  const id = `${where}>${typeof el.type === 'function' ? el.type.name : el.type}:${el.key || ''}`;
  nodes.push(el);
  if (typeof el.type !== 'function') return walk(el.props.children, id);
  if (!kept.has(id)) kept.set(id, []);
  [here, at] = [kept.get(id), 0];
  return walk(el.type(el.props), id);
}
const calls = { floor: 0, pictures: [], answers: [] };
let refuse = null, asked = 'mark-1', done = false;
const api = {
  sleeveFloor: async () => { calls.floor += 1; const doc = JSON.parse(JSON.stringify(FIX.ready.floors['2'])); doc.questions.forEach((q) => { q.shown = asked; }); if (done) doc.questions = doc.questions.filter((q) => q.kind !== 'ends'); return doc; },
  sleevePicture: async (_p, _f, { view }) => { calls.pictures.push(view); return { image: 'data:x', width: 10, height: 10, pages: 1, title: 't' }; },
  sleeveAnswer: async (...a) => { calls.answers.push(a); if (refuse) throw refuse; return {}; },
  sleeveRule: async () => ({}),
};
const box = (name) => name;
const words = loadEsm('src/utils/sleeveDrawing.js');
const stubs = {
  react: { __esModule: true, default: React, ...React },
  'react-native': { View: 'View', Pressable: 'Pressable', StyleSheet: { create: (s) => s }, useWindowDimensions: () => ({ width: 1200, height: 900 }) },
  'lucide-react-native': new Proxy({}, { get: (_t, k) => (k === '__esModule' ? false : String(k)) }),
  './PlanText': { __esModule: true, default: box('Text') }, './PlanUI': { PlanButton: 'PlanButton', StatusPill: 'StatusPill', Segmented: 'Segmented', useWash: () => '#eee' },
  './ZoomPicture': { __esModule: true, default: 'ZoomPicture' }, './SleeveRisers': { __esModule: true, default: 'SleeveRisers' }, '../utils/api': { planToolsAPI: api },
  '../context/ThemeContext': { useTheme: () => ({ colors: { text: {}, status: {}, border: {} } }) }, '../styles/theme': { spacing: new Proxy({}, { get: () => 8 }) }, '../utils/sleeveDrawing': words,
  '../utils/lookedAt': loadEsm('src/utils/lookedAt.js'), '../utils/lastKnown': { lastKey: () => 'k', readLast: async () => null, keepLast: async () => {} },
  './ProblemAnswers': { AnswerBox: 'AnswerBox', AnswerProgress: 'AnswerProgress', SaidStrip: 'SaidStrip', ToldLine: 'ToldLine' }, '../utils/problemAnswers': loadEsm('src/utils/problemAnswers.js'),
  '../hooks/useProblemAnswers': { __esModule: true, default: () => ({ said: {}, told: [], waiting: 0, trouble: '', say() {}, hear() {} }) },
  '../hooks/useAnswersInTurn': { __esModule: true, default: () => ({ at: null, last: null, still: false, flip() {}, tally: { total: 0, open: 0, answered: 0 } }), usePictureRoom: () => [200, () => {}] },
};
const code = babel.transformSync(fs.readFileSync(FILE, 'utf8'), { filename: FILE, configFile: false, babelrc: false,
  plugins: [[require.resolve('@babel/plugin-transform-react-jsx'), { runtime: 'classic' }], require.resolve('@babel/plugin-transform-modules-commonjs')] }).code;
const mod = { exports: {} };
new Function('module', 'exports', 'require', code)(mod, mod.exports, (k) => { if (!(k in stubs)) throw new Error(`no stand-in for ${k}`); return stubs[k]; });
const Screen = mod.exports.default;

let props = null;
async function settle() {
  for (let i = 0; i < 40; i++) {
    dirty = false; effects = []; nodes = [];
    walk(React.createElement(Screen, props), '');
    effects.forEach((f) => f());
    await new Promise((r) => { setTimeout(r, 0); });
    if (!dirty && !effects.length) return;
  }
  throw new Error('the screen never came to rest');
}
const fresh = () => { calls.floor = 0; calls.pictures = []; calls.answers = []; };
const button = (title) => nodes.find((n) => n.type === 'PlanButton' && n.props.title === title);

(async () => {
  let reloads = 0;
  const list = { ...FIX.ready.list, made_at: '2026-12-25T10:00:00Z' };
  props = { projectId: 'p1', data: list, set: null, from: '', online: true, deliver: async () => {}, onChanged: async () => { reloads += 1; } };
  await settle();
  ok(calls.floor >= 1 && calls.pictures.includes('plan'), 'the floor and its picture come');
  fresh();
  props = { ...props, data: { ...list } };
  await settle();
  ok(calls.floor === 0 && !calls.pictures.length, 'the same reading again: nothing is fetched twice');
  props = { ...props, data: { ...list, made_at: '2026-12-25T18:00:00Z' } };
  asked = 'mark-2';
  await settle();
  ok(calls.floor === 1, 'a new reading: the open floor is fetched again');
  ok(calls.pictures.includes('plan'), 'and its picture');

  const fold = nodes.filter((n) => n.type === 'Pressable' && n.props.accessibilityState);
  fold.filter((n) => !n.props.accessibilityState.expanded).forEach((n) => n.props.onPress());
  await settle();
  fresh();
  props = { ...props, data: { ...list, made_at: '2026-12-25T20:00:00Z' } };
  asked = 'mark-3';
  await settle();
  ok(calls.pictures.includes('ends'), 'the picture of the numbered pipe ends is fetched again too');
  fresh(); reloads = 0;
  await button('All of them').props.onPress();
  await settle();
  ok(calls.answers.length === 1 && calls.answers[0][5] === 'mark-3', 'an answer carries what the question showed');
  refuse = { response: { status: 409, data: { detail: 'Look again.' } } };
  fresh(); reloads = 0;
  await button('None of them').props.onPress();
  await settle();
  ok(calls.floor === 1 && reloads === 1, 'refused because the drawing is newer: the floor is fetched again');
  ok(nodes.some((n) => n.type === 'Text' && n.props.children === 'Look again.'), 'and the reason stays on the screen');
  // the last question of a kind is answered, twice in a row: one answer is sent, and its picture is never asked for again
  refuse = null; asked = 'mark-4';
  props = { ...props, data: { ...list, made_at: '2026-12-25T21:00:00Z' } };
  await settle();
  fresh(); done = true;
  const all = button('All of them');
  await Promise.all([all.props.onPress(), all.props.onPress()]);
  await settle();
  ok(calls.answers.length === 1 && calls.floor === 1, 'two quick taps are one answer');
  ok(!calls.pictures.includes('ends') && !button('All of them'), 'no picture is asked for where no question is left');
  console.log(`${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
