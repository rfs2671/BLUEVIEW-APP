/**
 * EVERYTHING THAT CAN BE CLICKED CAN BE REACHED WITH THE KEYBOARD. 2026-12-24, on a laptop: the side menu and the rows of
 * jobs answered neither Enter nor Space, a switch and the choice of a floor answered Enter but not Space, and in the side
 * menu nothing showed where one was. The web library presses only what it calls a button.
 *
 * Run:  node src/utils/keys.test.cjs
 */
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
let pass = 0; let fail = 0;
const ok = (c, m) => { if (c) { pass += 1; console.log('  PASS ', m); } else { fail += 1; console.log('  FAIL ', m); } };

const on = {};
global.document = { addEventListener: (t, f, o) => { on[t] = f; on.capture = o === true || !!(o && o.capture); }, removeEventListener: (t) => { delete on[t]; } };
let stop = () => {};
try { stop = loadEsm('src/utils/keys.js').pressWithKeys(); } catch (e) { ok(false, String(e.message).slice(0, 60)); }
const key = (k, tag, role, more = {}) => {
  let clicks = 0; let stopped = 0;
  const target = { tagName: tag, getAttribute: (n) => (n === 'role' ? role : (more[n] || null)), click: () => { clicks += 1; } };
  if (on.keydown) on.keydown({ key: k, target, preventDefault: () => { stopped += 1; }, ...more });
  return `${clicks}${stopped}`;
};
ok(key('Enter', 'DIV', 'link') === '11' && key(' ', 'DIV', 'link') === '11', 'a menu entry or a job row: Enter and Space open it');
ok(['switch', 'radio', 'checkbox', 'tab'].every((r) => key(' ', 'DIV', r) === '11'), 'a switch, a floor, a tick box, a tab: Space chooses it, and the page does not scroll');
ok(['switch', 'radio', 'checkbox', 'tab'].every((r) => key('Enter', 'DIV', r) === '00'), 'Enter there is already answered: not twice');
ok(['Enter', ' '].every((k) => key(k, 'DIV', 'button') === '00' && key(k, 'A', 'link') === '00' && key(k, 'BUTTON', 'switch') === '00' && key(k, 'INPUT', 'checkbox') === '00'), 'what already answers is left alone');
ok(key(' ', 'TEXTAREA', null) === '00' && key('a', 'DIV', 'link') === '00', 'typing is left alone');
ok(['repeat', 'ctrlKey', 'altKey', 'metaKey', 'isComposing'].every((m) => key('Enter', 'DIV', 'link', { [m]: true }) === '00'), 'a key held down, or one with Ctrl, Alt or Cmd, does not open it');
ok(key('Enter', 'DIV', 'link', { 'aria-disabled': 'true' }) === '00', 'nor one that is switched off');
ok(on.capture, 'it hears the key before the library keeps it to itself');
stop();
ok(!on.keydown, 'it can be stopped');
delete global.document;
try { loadEsm('src/utils/keys.js').pressWithKeys()(); ok(true, 'the phone app has no such keys'); } catch (e) { ok(false, 'the phone app has no such keys'); }

const read = (f) => fs.readFileSync(path.join(__dirname, '..', '..', f), 'utf8');
ok(/useEffect\(\(\) => pressWithKeys\(\), \[\]\)/.test(read('app/_layout.jsx')), 'on for every screen');
ok(!/outlineStyle: 'none'/.test(read('src/components/DesktopShell.jsx')), 'and the side menu shows where one is');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
