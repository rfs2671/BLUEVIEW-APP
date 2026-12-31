// Run: node src/components/modelViewerSaid.test.cjs
// What the 3D building says when it is tapped, and that it is all there on the smallest phone:
//   how high a stair goes (and that it may go higher), a wall that can be a window, a wall in plain words, what is left out said once,
//   an answer that is not cut on a narrow picture, the company's name whole beside Back, and what to do when the app was updated.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('../utils/esmHarness.cjs');
let pass = 0; let fail = 0;
const ok = (c, m) => { if (c) { pass += 1; console.log('  PASS ', m); } else { fail += 1; console.log('  FAIL ', m); } };
const group = async (name, f) => { console.log(`-- ${name}`); try { await f(); } catch (e) { ok(false, `${name}: ${String(e.message).slice(0, 140)}`); } };
const src = (p) => fs.readFileSync(path.join(__dirname, '..', '..', p), 'utf8');

(async () => {
  const W = loadEsm('src/components/modelViewerWords.js');
  const T = loadEsm('src/components/modelViewerStairWords.js');
  const A = loadEsm('src/components/modelViewerAnswer.js');
  const B = loadEsm('src/utils/brandLabel.js');

  await group('stairs', () => {
    const s = (no, x) => ({ kind: 'stair', stair_no: no, run_from: 'FLOOR_1', run_to: 'FLOOR_3', run_sheets: ['a', 'b'], outline_read: true, ...x });
    const said = T.stairsSay([s(1, { run_open: true }), s(2, { run_open: true })]);
    ok(said === 'Stairs 1 and 2: drawn here from the 1st floor to the 3rd floor. The drawings may take them higher.', said);
    ok(/may take it higher\.$/.test(T.stairsSay([s(1, { run_open: true })])) && !/drawings\b.*\d|\d+ drawing/.test(T.stairsSay([s(1, { run_open: true })])), 'one stair, and no count of drawings that is not the full count');
    ok(T.stairsSay([s(1)]) === 'Stair 1: from the 1st floor to the 3rd floor. Shown on 2 drawings.', 'a stair whose top is known is said as before');
    ok(/^Stair 1: .*Stair 2: /.test(T.stairsSay([s(1), s(2, { run_open: true })])), 'one that may go higher is not said together with one that does not');
  });

  await group('walls', () => {
    const wall = { kind: 'wall', status: 'typed', wall_type: 'W2', level: 'FLOOR_2', sheet: 'A-102.00' };
    const said = W.tapSentence(wall, '', null, { noWindows: true });
    ok(/^Wall of type W2, 2nd floor\. No window was read on this floor, so this can be one\./.test(said), said);
    ok(!/window/i.test(W.tapSentence(wall, '', null, { noWindows: false })), 'on a floor whose windows were read nothing of the kind is said');
    ok(!/window/i.test(W.tapSentence({ ...wall, above_opening: true }, '', null, { noWindows: true })), 'nor of the piece over a door');
    ok(/^Thin wall layer in front of a wall, 2nd floor\./.test(W.tapSentence({ ...wall, wall_type: 'furring' }, '')), 'furring is said in plain words');
    ok(/sayPart\(hit\.ex, /.test(src('src/components/ModelViewer.web.jsx')) && /noWindows/.test(src('src/components/ModelViewer.web.jsx')), 'and the viewer tells it whether windows were read there');
  });

  await group('what is left out', () => {
    const rows = W.notShownRows([
      { what: '2 plumbing stack on A-9', why: 'not placed on the architectural plan: a' }, { what: '4 plumbing stack on A-9', why: 'not placed on the architectural plan: b' },
      { what: '1 plumbing stack on A-8', why: 'below the slab: no level elevation is printed for it' }, { what: '4 wall on A-9', why: 'no model of this kind of element exists' },
      { what: '40 column on A-1, A-2', why: 'no model of this kind of element exists' }, { what: '3 slab opening on A-1', why: 'no model of this kind of element exists' }]);
    ok(rows.filter((r) => /pipe/i.test(r.text)).map((r) => r.text).join('|') === '6 pipes (drawing A-9)|1 pipe (drawing A-8)', `the same thing left out for the same reason is one line: ${rows.map((r) => r.text).join('|')}`);
    const why = (re) => rows.find((r) => re.test(r.text)).why;
    ok(!/do not draw/.test(why(/wall/)) && !/do not draw/.test(why(/column/)) && /engineer/.test(why(/wall/)), `walls and columns ARE drawn: ${why(/wall/)}`);
    ok(/do not draw/.test(why(/opening/)), 'a kind that is never drawn still says so');
    ok(W.notShownLine([{ what: '2 apartment label on A-3', why: 'x' }]).includes('2 apartment names'), 'the names of homes are called that');
  });

  await group('the answer on the smallest phone', () => {
    const r = A.answerRoom(252, 303);
    for (const t of ['The stairs on the 4th floor are lit up.', 'Stair 1: from the 1st floor to the 7th floor.', 'Stairs 1 and 2: drawn here from the 1st floor to the 7th floor.', 'The load-bearing walls on the 2nd floor are lit up.', 'Doors: 12 drawn on the 1st floor. The drawings may show more.']) {
      const q = A.splitAnswer(`${t} Drawing A-101.00.`, r);
      ok(q.say.startsWith(t), `whole: ${q.say}`);
    }
    ok(A.cardHeight(r.lines) <= 303 * 0.42, `and most of the picture stays in sight (${A.cardHeight(r.lines)} of 303)`);
    const long = A.answerRoom(340, 422);
    ok(!long.narrow && r.narrow, 'only a narrow picture gets the narrow card');
    for (let y = 0; y <= 303; y += 10) {
      const top = A.cardAtTop(y, 303, { part: r.part });
      const c = top ? { t: 64, b: 64 + 303 * r.part } : { t: 303 - 10 - 303 * r.part, b: 293 };
      if (y > c.t - 6 && y < c.b + 6 && !(y >= 64 && c.b - c.t > 303 - 64 - 20)) { ok(false, `a tap at ${y} is under its own answer`); break; }
    }
    const web = src('src/components/ModelViewer.web.jsx');
    ok(/room\.narrow/.test(web), 'the card is drawn that way');
  });

  await group('a name in an answer', () => {
    const t = 'Electric riser E-1. Placed by A. Person on Dec 29. The drawings do not print where it stands, so its place is the one that was tapped.';
    const cuts = [20, 24, 30, 36, 44].map((perLine) => A.splitAnswer(t, { lines: 2, perLine }));
    ok(cuts.every((c) => !/ A\.$/.test(c.say) && `${c.say} ${c.more}`.trim() === t) && cuts.some((c) => c.more), `a first letter and a dot is not the end of a sentence (${cuts.map((c) => c.say).join(' | ')})`);
  });

  await group('the name at the top', () => {
    const z = B.brandSizing('Levelog', 320, 104);
    ok(z.maxWidth === 104 && 7 * (z.fontSize * 0.68 + z.letterSpacing) <= 104, `the name fits beside Back and the gear (${z.fontSize})`);
    ok(B.brandSizing('Levelog', 390).fontSize === 27, 'and is as big as before where there is room');
    ok(/flatten\(style\)/.test(src('src/components/HeaderBrand.js')), 'the header sizes the name for the room it is given');
    ok(/<HeaderBrand style=\{brandRoom\}/.test(src('app/projects/[id]/plan-tools.jsx')) && /<HeaderBrand style=\{brandRoom\}/.test(src('app/projects/[id]/plan-questions.jsx')), 'both screens with the word Back give it');
  });

  await group('the app was updated while the page was open', async () => {
    const page = { origin: 'https://app.test', scripts: ['https://app.test/_expo/static/js/web/entry-aaa.js'] };
    const window = { location: { origin: page.origin } };
    const document = { querySelectorAll: () => page.scripts.map((s) => ({ src: s })) };
    let html = '';
    const make = (fetch) => loadEsm('src/utils/appUpdated.js', { globals: { window, document, fetch } }).appWasUpdated();
    html = '<script src="/_expo/static/js/web/entry-bbb.js"></script>';
    ok(await make(async () => ({ ok: true, text: async () => html })) === true, 'the server has a newer app: yes');
    html = '<script src="/_expo/static/js/web/entry-aaa.js"></script>';
    ok(await make(async () => ({ ok: true, text: async () => html })) === false, 'the same app: no, it is the internet');
    ok(await make(async () => { throw new Error('no line'); }) === false, 'no line: no');
    ok(await make(async () => ({ ok: true, text: async () => 'something else entirely' })) === false, 'a page that is not ours says nothing');
    const web = src('src/components/ModelViewer.web.jsx');
    ok(/The app was updated\. Open this page again\./.test(web) && /location\.reload\(\)/.test(web), 'the viewer says so and has the button');
  });

  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
