// Run: node src/utils/projectAddress.test.cjs   (made-up addresses)
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const A = loadEsm('src/utils/projectAddress.js');
const R = loadEsm('src/utils/readingProgress.js');
const read = (f) => fs.readFileSync(path.join(__dirname, '..', '..', f), 'utf8');
let pass = 0, fail = 0;
const ok = (c, l) => { if (c) { pass++; console.log(`  PASS  ${l}`); } else { fail++; console.log(`  FAIL  ${l}`); } };
ok(A.newAddress('  9  Oak St ', 'x') === '9 Oak St' && A.newAddress('9 Oak St', '9 Oak St') === '' && A.newAddress('9', '') === '', 'only a new address is looked up');
const now = { address: '9 WEST OAK STREET', nyc_bin: '1000001', bbl: '1000010002' };
const w = A.foundWords({ typed: '9 East Oak', address: '9 EAST OAK STREET', nyc_bin: '2000002', bbl: '2001230045', known: true, differs: false, same_building: false, now });
ok(w.rows[1].join() === 'Building number,1000001,2000002' && w.rows[2].join() === 'Block and lot,Block 1, lot 2,Block 123, lot 45', 'the old and the new number stand side by side');
ok(/looked up again/.test(w.note) && /kept/.test(w.note) && !w.warn, 'what happens to city records is said');
const d = A.foundWords({ typed: '9 East Oak', address: '9 WEST OAK STREET', nyc_bin: '1', known: true, differs: true, now });
ok(/You typed 9 East Oak/.test(d.warn) && !/^Yes/.test(d.button), 'another place than the typed one is a warning');
const e = A.foundWords({ typed: '9 East Oak', address: '9 WEST OAK STREET', nyc_bin: '1', known: true, differs: true, drawings: '9 East Oak Street, Bronx', as_drawings: true, now });
ok(d.mineFirst && e.mineFirst && !e.look && /which is a different place/.test(d.warn) && /The drawings say 9 East Oak Street, Bronx\.$/.test(e.warn), 'another place is never the first thing to press, and the drawings are heard');
const f = A.foundWords({ typed: '9 West Oak', address: '9 WEST OAK STREET', nyc_bin: '1', known: true, differs: false, drawings: '9 East Oak Street, Bronx', as_drawings: false, now });
ok(!f.mineFirst && f.look === '9 East Oak Street, Bronx' && f.warn === 'The drawings say 9 East Oak Street, Bronx.' && !w.look && !w.mineFirst, 'the drawings are looked up with one press');
ok(A.drawingsSay({ drawings: '9 East Oak Street, Bronx', project: '9 West Oak Street', job: 'X01234567' }) === 'The drawings carry DOB job X01234567. The city has that job at 9 East Oak Street, Bronx. The project says 9 West Oak Street.'
  && A.drawingsSay({ drawings: '9 East Oak Street', project: '9 West Oak Street' }) === 'The drawings say 9 East Oak Street. The project says 9 West Oak Street.' && A.drawingsSay({}) === '', 'who says it is said');
const two = A.foundWords({ typed: '9 Oak St', address: '9 OAK STREET, Bronx', also: ['9 OAK STREET, Queens'], nyc_bin: '2', known: true, differs: true, now });
ok(two.title === 'Which place is it?' && /also 9 OAK STREET, Queens\. If it is not the first one, go back and write the borough/.test(two.warn), 'two places that fit are both named');
ok(A.toCheck({ address_unmatched: 'unseen' }) && !A.toCheck({ address_unmatched: 'kept' }) && !A.toCheck({}) && !A.toCheck(null), 'only an address nobody has looked at yet is to be checked');
ok(/newAddress\(typed, check \? '' : now\)/.test(read('src/components/EditProjectAddress.jsx')) && /Check the address/.test(read('src/components/ChangeAddressButton.jsx')), 'the address to check can be looked up as it is');
const n = A.foundWords({ typed: '9 Nowhere', address: '9 Nowhere', nyc_bin: null, bbl: null, known: false, now });
ok(n.rows[1][2] === 'none' && /no building number/.test(n.warn), 'an unknown address says that the number goes');
ok(d.keep === 'Keep 9 East Oak' && /no building number/.test(d.warn) && !w.keep && !n.keep, 'the words typed can be kept when the city answers with another place');
for (const [a, b, same] of [['9 Oak St', '9 OAK STREET, Bronx, NY, USA', true], ['9 East 299th Street, The Bronx', '9 EAST 299 STREET, Bronx', true], ['46 Oak', '46 OAK AVENUE, Bronx', true], ['9 Oak St', '9 OAK AVENUE', false],
  ['9 East 299th Street', '9 WEST 299 STREET', false], ['53 Oak', '46 ELM AVENUE', false], ['', '9 OAK', false]]) ok(A.sameAddress(a, b) === same && A.sameAddress(b, a) === same, `${a} | ${b}: ${same ? 'one address' : 'two'}`);
const job = { name: '53 Oak', address: '46 ELM AVENUE, Bronx' };
ok(A.startWith(job, '7 Ash St') === '7 Ash St' && A.startWith(job) === '53 Oak' && A.startWith({ ...job, name: 'The Church Job' }) === job.address && A.startWith({ ...job, name: '46 Elm Ave' }) === job.address,
  'the field starts with the drawings\' address, or with the name where that is another address');
const page = read('app/project/[id].jsx');
ok((page.match(/\{isAdmin \? <ChangeAddressButton project=\{project\} onChanged=\{setProject\} \/> : null\}/g) || []).length === 2, 'one button on the project page, on a phone and on a laptop');
ok(!fs.existsSync(path.join(__dirname, '..', 'components', 'RenameProject.jsx')) && !/PROJECT NAME/.test(read('app/onboarding.jsx')), 'a project has no name apart from its address');
ok(A.drawingsSay({ drawings: '9 East Oak St', project: '9 WEST OAK STREET' }) === 'The drawings say 9 East Oak St. The project says 9 WEST OAK STREET.' && A.drawingsSay({ drawings: null }) === '' && A.drawingsSay(null) === '', 'the quiet line');
const edit = read('src/components/EditProjectAddress.jsx');
ok(/saveAddress\(id, found\.typed, asTyped \? \{ address: found\.typed, nyc_bin: null, bbl: null \} : \{ address: found\.address, nyc_bin: found\.nyc_bin, bbl: found\.bbl \}, asTyped\)/.test(edit) && (edit.match(/saveAddress\(/g) || []).length === 1, 'saved only from what was shown');
ok(!/saveAddress|\.update\(/.test(read('src/components/DrawingsAddressLine.jsx')), 'the quiet line changes nothing');
ok(/projectsAPI\.sameBuilding\(id, got\)/.test(read('src/components/DrawingsAddressLine.jsx')) && /plan-address\/same`, \{ drawings, project \}/.test(read('src/utils/api.js')), 'one press says both addresses are one building, for exactly what was shown');
const L = (run) => R.leftOutView(run);
ok(L({ state: 'waiting', missing: ['a.pdf'] }).waits.join() === 'a.pdf' && L({ state: 'done', missing: ['a.pdf'], never_came: ['a.pdf', 'b.pdf'] }).waits.join() === 'a.pdf,b.pdf', 'each lost file once');
ok(L({ state: 'working', sending: true, missing: ['a.pdf'] }).waits.length === 0 && L(null).out.length === 0, 'nothing is offered while files are sent');
ok(L({ state: 'done', left_out: [{ name: 'a.pdf', by: 'Sam' }] }).out[0].line === 'a.pdf did not arrive. Sam said to go on without it.', 'who left it out is said');
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
