// Run: node src/components/modelViewerQueue.test.cjs
// The floor plan pictures are asked for one after another, and what is said of each one is true: on its way while it is, not here only
// after it really failed. Run on a clock of its own: no waiting.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('../utils/esmHarness.cjs');
let pass = 0; let fail = 0;
function ok(cond, label) { if (cond) { pass += 1; console.log(`  PASS  ${label}`); } else { fail += 1; console.log(`  FAIL  ${label}`); } }
const has = fs.existsSync(path.join(__dirname, 'modelViewerQueue.js'));
const Q = has ? loadEsm('src/components/modelViewerQueue.js') : {};

function bench(order) {
  let t = 0; let id = 0; const timers = new Map(); const asked = []; const said = []; const shown = [];
  const b = {
    order, asked, said, shown,
    get t() { return t; },
    flush: async () => { for (let i = 0; i < 12; i += 1) await null; },
    run: async (ms) => {
      const end = t + ms;
      for (;;) {
        await b.flush();
        const next = [...timers].filter(([, x]) => x.at <= end).sort((a, c) => a[1].at - c[1].at)[0];
        if (!next) break;
        t = Math.max(t, next[1].at); timers.delete(next[0]); next[1].f();
      }
      t = end; await b.flush();
    },
    open: (u) => asked.filter((a) => a.u === u && !a.done),
    end: (u, how, v) => { const a = b.open(u)[0]; a.done = true; a[how](v); },
  };
  b.q = Q.planQueue({
    order: () => b.order,
    get: (u) => new Promise((yes, no) => { asked.push({ u, at: t, yes, no }); }),
    show: (u) => shown.push(u),
    say: (u, how) => said.push(`${u} ${how}`),
    now: () => t, later: (f, ms) => { id += 1; timers.set(id, { f, at: t + ms }); return id; }, cancel: (k) => timers.delete(k),
  });
  return b;
}
const gone = Object.assign(new Error('x'), { response: { status: 500 } });

(async () => {
  if (!Q.planQueue) { ok(false, 'there is a queue for the pictures'); console.log(`\n${pass} passed, ${fail} failed`); process.exit(1); }
  {
    const b = bench(['a', 'b', 'c']); b.q.go(); await b.run(55000);
    ok(b.said.length === 0, `a picture that takes 55 seconds to come is never said not to have come: ${b.said}`);
    ok(b.asked.filter((x) => x.u === 'a').length === 1, 'and it is not asked for a second time while the first request is open');
    b.end('a', 'yes', 1); await b.run(1);
    ok(b.shown.join() === 'a', 'when it comes it is shown');
  }
  {
    const b = bench(['a', 'b', 'c', 'd', 'e', 'f']); b.q.go(); await b.run(1000);
    ok(b.asked.map((x) => x.u).join() === 'a', 'one at a time');
    await b.run(20000);
    ok(b.asked.map((x) => x.u).join() === 'a,b', 'one that is slow does not hold up the next');
    await b.run(200000);
    ok(b.asked.length === 3, `but never more than three are open at once: ${b.asked.length}`);
    b.order = ['f', 'e', 'd', 'c', 'b', 'a']; b.q.again(); await b.run(1);
    ok(b.open('f').length === 1, 'the picture of the floor on show is asked for at once, whatever else is open');
    for (const f of ['e', 'd']) { b.order = [f, ...b.order.filter((x) => x !== f)]; b.q.again(f); await b.run(1); }
    ok(b.asked.filter((x) => !x.done).length === 5 && b.open('d').length === 0, 'but going through the floors quickly never fills the line');
    b.end('a', 'yes', 1); await b.run(1);
    ok(b.open('d').length === 1, 'the one on show is next as soon as another has come');
  }
  {
    const b = bench(['a', 'b']); b.q.go(); await b.run(1); b.end('a', 'no', gone); await b.run(1);
    ok(b.said.join() === 'a failed' && b.open('b').length === 1, 'a real error is said, and the next one is asked for');
    b.end('b', 'yes', 1); await b.run(3100);
    ok(b.open('a').length === 1, 'and the first is asked for again by itself');
    b.end('a', 'yes', 1); await b.run(100000);
    ok(b.shown.join() === 'b,a' && b.asked.length === 3, 'then it is over: nothing is asked for twice');
  }
  {
    const b = bench(['a']); b.q.go(); await b.run(1); b.end('a', 'no', Object.assign(new Error('x'), { coming: true })); await b.run(2000);
    ok(!b.said.includes('a failed') && b.open('a').length === 1, 'the server says it is still being made: asked again soon, and not said to have failed');
    b.end('a', 'no', gone); await b.run(3100); b.end('a', 'no', Object.assign(new Error('x'), { coming: true })); await b.run(1);
    ok(b.said.join() === 'a coming,a failed,a coming', `and one that failed before is on its way again: ${b.said}`);
  }
  {
    const b = bench(['a']); b.q.go(); await b.run(1); b.end('a', 'no', Object.assign(new Error('x'), { response: { status: 409 } })); await b.run(200000);
    ok(b.said.join() === 'a refused' && b.asked.length === 1, 'one the server will not show is not asked for again');
  }
  {
    const b = bench([]); b.q.go(); await b.run(5000); ok(b.asked.length === 0, 'nothing is fetched while the building is closed');
    b.order = ['a']; b.q.again(); await b.run(1); ok(b.open('a').length === 1, 'opened again, it is');
    b.q.stop(); b.end('a', 'yes', 1); await b.run(100000); ok(b.shown.length === 0 && b.asked.length === 1, 'left: nothing more is shown or asked for');
  }
  {
    const b = bench(['a', 'b']); b.q.have('a'); b.q.go(); await b.run(1); ok(b.asked.map((x) => x.u).join() === 'b', 'one that is here already is not fetched');
  }
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
