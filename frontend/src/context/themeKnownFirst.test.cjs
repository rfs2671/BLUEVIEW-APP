/**
 * Nothing is drawn before the theme is known, so nothing is drawn twice.
 *
 * The app is keyed on themeKey. The provider started dark, drew the screen, read
 * "light" from the phone, and the key changed: the screen was thrown away and
 * built again, and every list on it was read twice on each open.
 *
 * RUNS THE REAL ThemeProvider with a very small stand-in for React.
 *
 * Run:  node src/context/themeKnownFirst.test.cjs
 */
const fs = require('fs');
const path = require('path');
const babel = require('@babel/core');

const { code } = babel.transformSync(fs.readFileSync(path.join(__dirname, 'ThemeContext.js'), 'utf8'), {
  filename: 'ThemeContext.js', configFile: false, babelrc: false,
  presets: [[require.resolve('@babel/preset-react'), { runtime: 'classic' }]],
  plugins: [require.resolve('@babel/plugin-transform-modules-commonjs')],
});

let passed = 0;
let failed = 0;
const ok = (c, name) => { if (c) { passed += 1; } else { failed += 1; console.log(`  FAIL ${name}`); } };

/** Open the app with these two values stored; every key a screen was drawn under. */
async function open(stored, { wait = 0, hangs = false, web = false } = {}) {
  const cells = [];
  let at = 0;
  let effects = [];
  let again = false;
  const cell = (first) => { const i = at; at += 1; if (!(i in cells)) cells[i] = first(); return [cells[i], i]; };
  const React = {
    createContext: () => ({ Provider: 'provider' }),
    createElement: (type, props, ...children) => ({ type, props, children }),
    useState: (v) => { const [value, i] = cell(typeof v === 'function' ? v : () => v); return [value, (n) => { const next = typeof n === 'function' ? n(cells[i]) : n; if (next !== cells[i]) { cells[i] = next; again = true; } }]; },
    useRef: (v) => cell(() => ({ current: v }))[0],
    useMemo: (f) => f(),
    useContext: () => null,
    useEffect: (f) => { const [, i] = cell(() => null); if (!cells[i]) { cells[i] = 1; effects.push(f); } },
  };
  let active = 'dark';
  const stubs = {
    react: { __esModule: true, default: React, ...React },
    'react-native': { Dimensions: {}, StyleSheet: {}, InteractionManager: {} },
    'react-native-reanimated': { __esModule: true, default: {}, useSharedValue: () => ({}), useAnimatedStyle: () => ({}), Easing: {} },
    '../utils/viewTransition': {}, '../utils/prefetchSoftAssets': { prefetchSoftAssets() {} },
    '@react-native-async-storage/async-storage': { __esModule: true, default: { getItem: (k) => (hangs ? new Promise(() => {}) : new Promise((r) => { setTimeout(() => r(stored[k] ?? null), wait); })) } },
    '../styles/theme': { colors: {}, getActiveMode: () => active, applyTheme: (m) => { active = m; } },
    // In a browser what is stored can be read at once; on the phone it is waited for.
    '../utils/readNow': {
      canReadNow: () => web, readNow: (k) => (web ? stored[k] ?? null : null),
      readNowJson: (k) => { try { return JSON.parse(web ? stored[k] ?? null : null); } catch (_e) { return null; } },
    },
    '../utils/themeMode': { effectiveIsDark: (user, forced) => (forced ? forced === 'dark' : user) },
  };
  const mod = { exports: {} };
  const later = [];
  // eslint-disable-next-line no-new-func
  new Function('module', 'exports', 'require', 'setTimeout', 'clearTimeout', code)(mod, mod.exports,
    (n) => stubs[n], (f, ms) => { const t = { f, ms }; later.push(t); return t; }, (t) => { const i = later.indexOf(t); if (i >= 0) later.splice(i, 1); });
  const drawn = [];
  const render = () => {
    do {
      again = false; at = 0; effects = [];
      const out = mod.exports.ThemeProvider({ children: 'SCREEN' });
      if (out.children.includes('SCREEN')) drawn.push(`${out.props.value.themeKey} ${out.props.value.isDark ? 'dark' : 'light'}`);
      effects.forEach((f) => f());
    } while (again);
  };
  render();
  if (web) ok(drawn.length === 1, 'in a browser the very first drawing is the page');
  for (let i = 0; i < 6; i += 1) { await new Promise((r) => { setTimeout(r, 5); }); if (again) render(); } // eslint-disable-line no-await-in-loop
  if (hangs) { ok(drawn.length === 0, 'a store that does not answer: it waits'); later.filter((t) => t.ms <= 1000).forEach((t) => t.f()); if (again) render(); }
  return [...new Set(drawn)];
}

(async () => {
  const site = JSON.stringify({ site_mode: true });
  for (const [name, stored, want] of [
    ['light', { blueview_theme: 'light' }, 'light'], ['dark', { blueview_theme: 'dark' }, 'dark'], ['nothing stored', {}, 'dark'],
    ['the gate tablet', { blueview_theme: 'dark', blueview_user: site }, 'light'], ['a bad record', { blueview_user: '{' }, 'dark'],
  ]) {
    for (const wait of [0, 8]) {
      const drawn = await open(stored, { wait }); // eslint-disable-line no-await-in-loop
      ok(drawn.length === 1 && drawn[0].endsWith(want), `${name}: drawn once, ${want}: ${drawn}`);
      const inBrowser = await open(stored, { wait, web: true }); // eslint-disable-line no-await-in-loop
      ok(inBrowser.length === 1 && inBrowser[0].endsWith(want), `${name}, in a browser: drawn once, ${want}: ${inBrowser}`);
    }
  }
  const drawn = await open({}, { hangs: true });
  ok(drawn.length === 1, `and then draws anyway: ${drawn}`);
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
})();
