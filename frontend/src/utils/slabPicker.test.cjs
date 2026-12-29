// "Another thickness": the picker's numbers, and sheet numbers that never break across lines.
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const load = (file) => {
  const src = fs.readFileSync(path.join(__dirname, file), 'utf8').replace(/export function /g, 'function ').replace(/export const /g, 'const ');
  const names = [...src.matchAll(/^(?:const|function) (\w+)/gm)].map((m) => m[1]);
  return new Function(`${src}\nreturn { ${names.join(', ')} };`)();
};
const P = load('slabPicker.js');
const { keepSheets } = load('sheetText.js');

assert.deepStrictEqual([P.WHOLE_INCHES[0], P.WHOLE_INCHES[P.WHOLE_INCHES.length - 1], P.WHOLE_INCHES.length], [4, 36, 33]);
assert.deepStrictEqual(P.PARTS.map((p) => p.v), [0, 0.25, 0.5, 0.75]);
assert.strictEqual(P.slabWords(10, 0), '10"');
assert.strictEqual(P.slabWords(10, 0.25), '10 1/4"');
assert.strictEqual(P.slabChoice(10, 0.25), 'slab:10.25');
assert.strictEqual(P.slabChoice(4, 0), 'slab:4');
assert.strictEqual(P.wallHeight(124, 10, 0), '9\'-6"');
assert.strictEqual(P.wallHeight(124, 10, 0.25), '9\'-5 3/4"');
assert.strictEqual(P.wallHeight(30, 30, 0), null);
assert.strictEqual(P.wallHeight(30, 36, 0), null);
// one thickness on floors of several heights: each height is said for its own floors, and a floor left with no wall refuses it
assert.strictEqual(P.wallWords(124, undefined, 8, 0), 'Walls would be 9\'-8" tall (floor to floor 10\'-4").');
const two = [{ floors: 'the 1st floor', floor_to_floor_in: 144 }, { floors: 'floors 2 to 9', floor_to_floor_in: 124 }];
assert.strictEqual(P.wallWords(124, two, 8, 0), 'Walls would be 11\'-4" on the 1st floor and 9\'-8" on floors 2 to 9.');
assert.strictEqual(P.wallWords(30, [two[0], { floors: 'the roof', floor_to_floor_in: 30 }], 30, 0), null);
assert.strictEqual(P.wallWords(124, [124, 130, 136, 144].map((h) => ({ floors: 'x', floor_to_floor_in: h })), 8, 0), 'Walls would be 9\'-8" to 11\'-4" tall, by floor.');
// the picker never opens showing a number it would not send
assert.deepStrictEqual(P.prefillParts(10), { whole: 10, frac: 0 });
assert.deepStrictEqual(P.prefillParts(10.75), { whole: 10, frac: 0.75 });
for (const bad of [8.625, 8.1, 3.75, 36.25, 40, 0, -8, null, undefined, '', 'x', NaN]) assert.deepStrictEqual(P.prefillParts(bad), { whole: null, frac: 0 }, String(bad));
assert.ok(fs.readFileSync(path.join(__dirname, '..', 'components', 'ThicknessPicker.jsx'), 'utf8').includes('prefillParts(prefill)'));
// the list behind it is asked for again while a person chooses, and brings the same figure in a new object: what was tapped stays
assert.ok(/\}, \[visible, floor\]\);/.test(fs.readFileSync(path.join(__dirname, '..', 'components', 'ThicknessPicker.jsx'), 'utf8')), 'the picker starts again under the finger');
// the server accepts exactly what the picker sends
const server = fs.readFileSync(path.join(__dirname, '..', '..', '..', 'backend', 'lib', 'plan_deck_height.py'), 'utf8');
assert.ok(server.includes('ENTERED_MIN') && /ENTERED_MIN, ENTERED_MAX = 4, 36/.test(server), 'the server range differs from the picker');

assert.strictEqual(keepSheets('A-401.00 and S-201.00'), 'A\u2011401.00 and S\u2011201.00');
assert.strictEqual(keepSheets('SK-12 and floor-to-floor, 2019-2020'), 'SK\u201112 and floor-to-floor, 2019-2020');
assert.strictEqual(keepSheets(7), 7);

const screen = fs.readFileSync(path.join(__dirname, '..', '..', 'app', 'projects', '[id]', 'plan-questions.jsx'), 'utf8');
assert.ok(screen.includes("components/PlanText'") && screen.includes('ThicknessPicker'), 'the questions screen lost the picker or PlanText');
console.log('slabPicker: all passed');
