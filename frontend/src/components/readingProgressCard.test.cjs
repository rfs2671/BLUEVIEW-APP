// Run: node src/components/readingProgressCard.test.cjs
// The shipped ReadingProgress, drawn. Files that did not arrive: what is missing and one big button, no bar, no percent and
// no list of steps. While this phone sends: which file, the percent of the bytes, and to keep the app open. And a reading on a
// phone: one short card, the steps behind one button; on a laptop all of it, as before.
// Control before 2026-12-27: "Reading the drawings", 1%, the steps, and "Not sent: ..." in small words under it.
const fs = require('fs');
const path = require('path');
const babel = require('@babel/core');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const ROOT = path.join(__dirname, '..', '..');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}

const styles = [];
const buttons = [];
const went = [];
const os = { is: 'ios', width: 390 };
let opened = null;                       // null: as the card opens; true: after a tap
const taps = [];
const host = (tag) => function Host({ children, style, accessibilityRole, accessibilityLiveRegion }) {
  styles.push(Object.assign({}, ...[style].flat(9).filter(Boolean)));
  return React.createElement(tag, { role: accessibilityRole, 'aria-live': accessibilityLiveRegion }, children);
};
const colors = { text: { primary: 'ink', secondary: 'soft' }, border: { medium: 'line' }, primary: 'gold', status: { warning: 'warn' } };
const STUBS = {
  react: { ...React, useState: (first) => [opened ?? first, (v) => taps.push(v)] },
  'react-native': { View: host('div'), Text: host('p'), ActivityIndicator: host('i'), StyleSheet: { create: (o) => o }, Platform: { get OS() { return os.is; } }, useWindowDimensions: () => ({ width: os.width, height: 844 }) },
  'expo-router': { useLocalSearchParams: () => ({ id: 'p1' }), useRouter: () => ({ push: (to) => went.push(to) }) },
  'lucide-react-native': { AlertTriangle: () => null, Check: () => null, Upload: () => null },
  './GlassCard': { GlassCard: ({ children }) => React.createElement('section', null, children) },
  './FilesLeftOut': { __esModule: true, default: () => null },         // its words: src/utils/projectAddress.test.cjs
  './PlanUI': { IconTile: ({ children }) => children('c'), PlanButton: (props) => { buttons.push(props); return React.createElement('button', null, props.title); } },
  '../context/ThemeContext': { useTheme: () => ({ colors }) },
  '../styles/theme': { spacing: { xs: 4, sm: 8, md: 16, lg: 24 } },
};
const cache = new Map();
function load(file) {
  if (cache.has(file)) return cache.get(file);
  const { code } = babel.transformSync(fs.readFileSync(file, 'utf8'), {
    filename: file, babelrc: false, configFile: false,
    plugins: [require.resolve('@babel/plugin-transform-react-jsx'), require.resolve('@babel/plugin-transform-modules-commonjs')],
  });
  const mod = { exports: {} };
  cache.set(file, mod.exports);
  // eslint-disable-next-line no-new-func
  new Function('module', 'exports', 'require', 'React', code)(mod, mod.exports, (id) => {
    if (id in STUBS) return STUBS[id];
    const at = path.resolve(path.dirname(file), id);
    return load(['', '.js', '.jsx'].map((e) => at + e).find((p) => fs.existsSync(p)));
  }, React);
  cache.set(file, mod.exports);
  return mod.exports;
}
const ReadingProgress = load(path.join(ROOT, 'src/components/ReadingProgress.jsx')).default;
const S = fs.existsSync(path.join(ROOT, 'src/hooks/useSendingHere.js')) ? load(path.join(ROOT, 'src/utils/setSending.js')) : null;
const draw = (props) => {
  styles.length = 0; buttons.length = 0;
  return renderToStaticMarkup(React.createElement(ReadingProgress, props)).replace(/&amp;/g, '&').replace(/&#x27;/g, "'");
};
const words = (html) => html.replace(/<[^>]+>/g, '|').replace(/\|+/g, '|');

// the answer of the server on the morning after
const WAITS = {
  state: 'waiting', bar: 0.0101, step: 'send', words: 'Waiting for 5 files', detail: 'Not sent: A.pdf, B.pdf, C.pdf and more. Send them again, or read the drawings that are here.',
  server_time: '2027-03-01T12:00:00Z', sending: false, files_here: 0, reads_after: true, missing: ['A.pdf', 'B.pdf', 'C.pdf', 'D.pdf', 'E.pdf'],
  steps: [{ key: 'send', words: 'Sending the files', state: 'now' }, { key: 'sheets', words: 'Reading every sheet', state: 'next' }],
  parts: [{ key: 'results', words: 'The lists, the 3D building and the problems to check', ready: false }], notes: [],
};
const pick = () => {};

{
  const html = draw({ run: WAITS, job: 'Tower', onUpload: pick, onOpen: pick, mayRead: true });
  ok(/5 files did not arrive/.test(html) && /Nothing is being read yet\. The upload stopped before it finished\./.test(html), 'nothing arrived: said in the title and one line');
  ok(!/progressbar|%/.test(html) && !/Reading every sheet|What you get|Reading the drawings/.test(html), 'no bar, no percent, no list of steps');
  ok(/A\.pdf/.test(html) && /C\.pdf/.test(html) && !/D\.pdf/.test(html) && /and 2 more/.test(html), 'the first names, and how many more');
  ok(buttons.length === 1 && buttons[0].title === 'Upload them again' && buttons[0].big && buttons[0].variant === 'primary' && buttons[0].onPress === pick, 'one big button, and it opens the file picker');
  const small = styles.filter((s) => s.fontSize && s.fontSize < 16);
  ok(!small.length && styles.some((s) => s.fontSize >= 24), 'no word under 16 points');
  const column = styles.find((s) => s.flexGrow === 1);
  // 320 points wide: the page takes 48 and the card 50 of them, the picture 56 and the space beside it 16
  ok(typeof column.minWidth === 'number' && column.minWidth <= 320 - 48 - 50 - 56 - 16, `on a phone the words beside the picture keep a width in points (${column.minWidth})`);
}
{
  draw({ run: WAITS, job: 'Tower' });
  if (buttons[0]) buttons[0].onPress();
  ok(went.join() === '/projects/p1/files' && buttons.length === 1, 'on Takeoff & Model the button leads to Files');
  const html = draw({ run: WAITS, onUpload: null });
  ok(!buttons.length && /Ask a company admin to upload again\./.test(html), 'who may not upload is told whom to ask');
}
{
  const some = { ...WAITS, files_here: 2, missing: ['E.pdf'] };
  const html = draw({ run: some, onUpload: pick, onOpen: pick, mayRead: true });
  ok(/1 file did not arrive/.test(html) && !/Nothing is being read/.test(html) && /wait for it\./.test(html), 'some arrived: what waits, and nothing untrue');
  ok(buttons.map((b) => b.title).join() === 'Upload it again,Read only what is here' && buttons[1].variant === 'plain', '...and a second, plain button to read what is here');
  draw({ run: some, onUpload: pick, onOpen: pick, mayRead: false });
  ok(buttons.length === 1, 'not for a person who may not start a reading');
}
ok(/5 files did not arrive/.test(draw({ run: { ...WAITS, state: 'stopped', words: 'Some files were not sent' }, onUpload: pick })), 'given up after half a day it still says the same');
ok(/5 files did not arrive/.test(draw({ run: { ...WAITS, state: 'stopped', words: 'Nothing to read', detail: 'None of the files sent is a drawing we can read.' }, onUpload: pick })), 'sent only to be kept, and none came: not "none of them is a drawing"');
ok(/5 files did not arrive/.test(draw({ run: { ...WAITS, state: 'working', needs_you: 'A.pdf did not arrive.' }, onUpload: pick })), 'and so while the sheets that are here are looked at');
ok(/progressbar/.test(draw({ run: { ...WAITS, state: 'working', sending: true, words: 'Sending the files' } })), 'another phone is sending: the bar stays');
ok(/progressbar/.test(draw({ run: { ...WAITS, state: 'working', words: 'Reading the floor plans', step: 'plans' } })), 'a reading that a person started without them: the bar stays');
ok(/are ready/.test(draw({ run: { ...WAITS, state: 'done', missing: [] }, job: 'Tower' })) && buttons.length === 0, 'an ended reading is drawn as before');

{ // ── a reading that goes on: short on a phone, the same as ever on a laptop ───────────────────────────────────────────────
  const READS = {
    state: 'working', bar: 0.4231, step: 'plans', words: 'Reading the floor plans', detail: '12 of 35 sheets', files_here: 3, missing: [], rough: true,
    server_time: '2027-03-01T12:00:00Z', ready_from: '2027-03-01T12:50:00Z', ready_to: '2027-03-01T13:10:00Z',
    notes: [{ words: '1 more drawing file was added, so there is more to read.', at: '2027-03-01T11:40:00Z' }],
    steps: [{ key: 'sheets', words: 'Reading every sheet', state: 'done' }, { key: 'plans', words: 'Reading the floor plans', state: 'now' }, { key: 'model', words: 'Building the 3D model', state: 'next' }],
    parts: [{ key: 'sheets', words: 'Every sheet, to look at and search', ready: true }],
  };
  const long = /Building the 3D model|What you get|more to read|first estimate|You can leave/;
  let html = draw({ run: READS, job: 'Tower' });
  ok(/>Reading the drawings</.test(html) && !/Tower/.test(html), 'a phone, Takeoff & Model: the title, without the name that stands right above');
  ok(/Reading the floor plans/.test(html) && /42%/.test(html) && /progressbar/.test(html) && /About 50 minutes to 1 hour 10 left/.test(html) && /Everything should be ready between/.test(html), 'the step of now, the bar with its percent, the time left and when it is ready');
  ok(!long.test(html), '...and nothing more');
  ok(buttons.length === 1 && buttons[0].title === 'See the steps' && buttons[0].variant === 'plain', 'the rest is behind one plain button');
  buttons[0]?.onPress();
  ok(taps.join() === 'true', 'a tap opens it');
  opened = true;
  html = draw({ run: READS, job: 'Tower' });
  ok(['Building the 3D model', 'What you get', 'more to read', 'first estimate', 'You can leave'].every((w) => html.includes(w)) && buttons[0]?.title === 'Hide the steps', 'open: all of it, and a button to hide it');
  ok(!styles.some((s) => s.fontSize && s.fontSize < 16), 'no word under 16 points, open too');
  buttons[0]?.onPress();
  ok(taps.join() === 'true,false', '...which hides it');
  opened = null;
  ok(/Reading the drawings for Tower/.test(draw({ run: READS, job: 'Tower', onOpen: pick })) && buttons.map((b) => b.title).join() === 'See the steps,Open Takeoff & Model', 'on Files the name stays, and the way to the results');
  ok(/Keep the screen that sends them open/.test(draw({ run: { ...READS, sending: true } })), 'closed or not: that a screen must stay open is always said');
  ok(/X\.pdf did not/.test(draw({ run: { ...READS, needs_you: 'X.pdf did not arrive.', ready_from: null, ready_to: null } })), '...and so is what a person has to do');
  os.is = 'web'; os.width = 1023;
  ok(!long.test(draw({ run: READS })), 'a narrow browser is a phone');
  os.width = 1024;
  html = draw({ run: READS, job: 'Tower' });
  ok(/Reading the drawings for Tower/.test(html) && ['Building the 3D model', 'What you get', 'more to read', 'You can leave'].every((w) => html.includes(w)) && !buttons.length, 'a laptop: all of it, no button');
  os.is = 'ios'; os.width = 390;
}

if (!S) ok(false, 'this phone says what it sends');
else {
  const files = [1, 2, 3, 4, 5].map((n) => ({ name: `${n}.pdf`, size: 100 }));
  const up = S.showSending('p1', files);
  up.there(files[0]); up.sent(files[1], 50);
  let html = draw({ run: { ...WAITS, state: 'working', sending: true }, sending: true });
  ok(/Sending 2 of 5 files/.test(html) && /30%/.test(html) && /progressbar/.test(html), 'while it sends: which file, and the percent of the bytes');
  ok(/Keep the app open until all files are sent\./.test(html) && !/Reading every sheet|did not arrive/.test(html), '...and to keep the app open, and nothing else');
  ok(/Sending 2 of 5 files/.test(draw({ run: null })), 'the same on every screen, also before the server answered');
  os.is = 'web';
  ok(/Keep this page open until all files are sent\./.test(draw({ run: null })), 'in a browser it is the page');
  os.is = 'ios';
  up.sent(files[1], 0, true);
  ok(/The connection dropped\. It is sent again by itself\./.test(draw({ run: null })), 'a dropped line is said');
  files.slice(1).forEach((f) => up.lost(f)); up.end();
  html = draw({ run: { ...WAITS, state: 'working', sending: true, missing: [] }, onUpload: pick });
  ok(/4 files did not arrive/.test(html) && !/progressbar/.test(html), 'it gave up: said at once, not when the server has noticed');
  ok(/4 files did not arrive/.test(draw({ run: null, onUpload: pick })), '...and with no signal at all');
  ok(!/did not arrive/.test(draw({ run: { ...WAITS, state: 'working', missing: [], step: 'sheets' } })), 'when the server has looked, the server is believed');
  const { sendingView, notArrived } = load(path.join(ROOT, 'src/utils/readingProgress.js'));
  ok(sendingView({ files: 1, now: 1, pct: null }).title === 'Sending 1 file' && /until the file is sent/.test(sendingView({ files: 1, now: 1 }).keep) && notArrived(null, null) === null && notArrived(null, { files: 2 }) === null, 'one file; nothing known, nothing said');
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
