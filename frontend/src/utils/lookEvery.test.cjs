// Run: node src/utils/lookEvery.test.cjs
// A screen that follows something asks one question at a time: an answer slower than the pause between two looks is still heard.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const { lookEvery, oneQuestion, GIVE_UP_MS } = loadEsm('src/utils/lookEvery.js');
let pass = 0, fail = 0;
const ok = (c, l) => { if (c) { pass++; console.log(`  PASS  ${l}`); } else { fail++; console.log(`  FAIL  ${l}`); } };
const wait = (ms) => new Promise((r) => { setTimeout(r, ms); });
const later = () => { let done; const p = new Promise((r) => { done = r; }); return { p, done }; };
const read = (p) => fs.readFileSync(path.join(__dirname, '..', '..', p), 'utf8');

(async () => {
  let asked = 0, slow = later(), clock = 0;
  const stop = lookEvery(() => { asked += 1; return slow.p; }, 5, () => clock);
  await wait(80);
  ok(asked === 1, `a slow answer is waited for, not asked for again (${asked} asked)`);
  const old = slow; slow = later();
  old.done();
  await wait(80);
  ok(asked === 2, `once it is there the next look goes out (${asked})`);
  clock = GIVE_UP_MS + 1;
  await wait(40);
  ok(asked > 2, 'a question that gets no answer at all is given up');
  stop();
  const n = asked;
  await wait(40);
  ok(asked === n, 'stopped is stopped');
  let bad = 0;
  const stop2 = lookEvery(async () => { bad += 1; throw new Error('no answer'); }, 5);
  await wait(80);
  stop2();
  ok(bad > 2, 'a look that fails does not end the looking');

  const outs = [];
  const ask = oneQuestion((how) => { const l = later(); outs.push({ how, ...l }); return l.p; });
  const a = ask({ quiet: true });
  const b = ask({ quiet: true });
  ok(outs.length === 1 && a === b, 'two followers of one answer share one question');
  ask();
  ok(outs.length === 2, 'what a person asked for is asked at once');
  ask({ quiet: true });
  ok(outs.length === 2, 'and a look by itself does not put a question over that one');
  outs[0].done('old'); await a;
  ask({ quiet: true });
  ok(outs.length === 2, 'the older answer coming in does not end the newer question');
  outs[1].done('new'); await wait(5);
  ask({ quiet: true });
  ok(outs.length === 3, 'when it is there the next look goes out');

  const tools = read('app/projects/[id]/plan-tools.jsx'), questions = read('app/projects/[id]/plan-questions.jsx');
  ok(/const \[run\] = useState\(\(\) => oneQuestion\(/.test(tools) && /return lookEvery\(look, 10000\)/.test(tools) && !/setInterval\(look/.test(tools), 'Takeoff & Model follows that way');
  ok(/return lookEvery\(\(\) => load\(/.test(questions) && !/setInterval\(\(\) => load\(/.test(questions), 'so do the picture questions');
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
