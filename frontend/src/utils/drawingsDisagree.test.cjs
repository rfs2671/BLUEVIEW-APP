// Run: node src/utils/drawingsDisagree.test.cjs
// "Drawings that disagree" on Takeoff & Model: the heading, the order, the words, and that the screen is wired.
// (Backend: backend/lib/plan_disagree.py.)
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const M = loadEsm('src/utils/drawingsDisagree.js');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}

const data = { state: 'found', count: 3, compared: { size_labels_paired: 469, light_air_rows: 155, units_listed: 95 },
  findings: [{ kind: 'light_air_marginal', key: 'c' }, { kind: 'drawings_disagree_size', key: 'a' }, { kind: 'light_air_apt_missing', key: 'b' }] };
ok(M.sectionTitle(data) === 'Drawings that disagree (3)', 'the heading carries the count');
ok(M.sectionTitle(null) === 'Drawings that disagree (0)', 'no answer: a count of 0, never a guess');
ok(M.orderedFindings(data).map((f) => f.key).join('') === 'abc', 'a real disagreement first, the rounding-sized note last');
ok(M.KIND_ORDER.includes('drawings_disagree_elevation') && M.orderedFindings({ findings: [{ kind: 'drawings_disagree_light_air', key: 'b' }, { kind: 'drawings_disagree_elevation', key: 'a' }] }).map((f) => f.key).join('') === 'ab',
  'the plans against the elevations stand with the real disagreements');
ok(M.sectionIntro({ state: 'found' }).includes('Check them with the architect'), 'found: says who to ask');
ok(M.sectionIntro({ state: 'none' }) === 'We compared the drawings with each other and found nothing that disagrees.', 'compared and none: says so');
ok(/could not be compared/.test(M.sectionIntro({ state: 'unread' })), 'a failed check is said, never read as "nothing disagrees"');
ok(M.sectionIntro({ state: 'nothing_to_compare' }) === null && M.sectionIntro({ state: 'not_read' }) === null && M.sectionIntro(null) === null,
  'nothing compared, not read, or no answer: no section at all');
ok(M.comparedLine(data) === 'We compared 469 door and window sizes, 155 lines of the light and air table, the 95 apartments in the unit list.', 'what was compared');
ok(M.placeCaption({ sheet: 'A-101', printed: '36" x 88"' }) === 'On A-101 it says: 36" x 88"', 'each picture says its sheet and what it prints');
ok(M.placeCaption({ what: 'APT 5K BEDROOM #2 on A-104', sheet: 'A-104' }) === 'APT 5K BEDROOM #2 on A-104', 'the server\'s own caption wins');
ok(M.pictureButton(false, 2) === 'See it on the drawing' && M.pictureButton(true, 2) === 'Hide the drawing', 'the button words');

const screen = read('app/projects/[id]/plan-tools.jsx');
ok(/import DrawingsDisagree from/.test(screen) && /<DrawingsDisagree projectId=\{projectId\} allowed=\{allowed\} again=\{looks\} onCount=\{countDisagreeing\}/.test(screen), 'Takeoff & Model shows the section');
const api = read('src/utils/api.js');
ok(/drawing-disagreements`\);/.test(api) && /drawing-disagreements\/\$\{encodeURIComponent\(key\)\}\/\$\{n\}\/crop/.test(api), 'both calls are in the API');
const comp = read('src/components/DrawingsDisagree.jsx');
ok(/See it on the drawing|pictureButton/.test(comp) && /drawingDisagreementCrop/.test(comp), 'the component fetches the picture of each place');
ok(!/\b(rows?|stored|glyph|track|basis)\b/i.test(M.sectionIntro({ state: 'found' }) + M.comparedLine(data)), 'no jargon in the section\'s own words');

// ── the same three answers as in the problems list (backend lib/plan_place_answers.py) ──
ok(/drawing-disagreements\/answers/.test(comp) && /<AnswerBox /.test(comp) && /<SaidStrip /.test(comp) && /<ToldLine /.test(comp), 'each place takes the three answers, Undo, and says who was first');
const sleeve = read('src/components/SleeveDrawing.jsx');
ok(/decide-answers/.test(sleeve) && /<AnswerBox /.test(sleeve) && /view="decide"/.test(sleeve), 'so does what an engineer must decide, each with its own picture');
ok(/`An engineer must decide \(\$\{doc\.decide\.length\}\)`/.test(sleeve) && /all \|\| far \? doc\.decide : few/.test(sleeve), 'the count and the list of the engineer are the whole list, whatever was answered');
ok(!/decide\.filter/.test(sleeve) && !/list\.filter/.test(comp), 'no answered line is taken away');
const { pictureRoom } = loadEsm('src/utils/problemAnswers.js');
for (const [h, words, n] of [[844, 110, 1], [844, 110, 2], [844, 190, 2], [740, 110, 1], [667, 84, 1]]) {
  const used = 68 + 252 + 84 + words + n * (pictureRoom(h, words, n) + 32);
  ok(used <= h, `a phone ${h} high shows the words (${words}), ${n} picture${n > 1 ? 's' : ''} and the three answers together (${used})`);
}
console.log(`${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
