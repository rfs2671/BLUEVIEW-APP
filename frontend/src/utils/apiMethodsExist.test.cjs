// EVERY `somethingAPI.method(` A SCREEN CALLS IS ONE api.js DEFINES.
// Settings called authAPI.changePassword, which never existed, so nobody could
// change a password in the app and the screen only said "Could not change password".
const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..', '..');
const api = fs.readFileSync(path.join(__dirname, 'api.js'), 'utf8').replace(/\r\n/g, '\n');

const defined = {};
for (const m of api.matchAll(/^export const (\w+API) = \{\n([\s\S]*?)^\};/gm)) {
  defined[m[1]] = new Set([...m[2].matchAll(/^ {2}(?:async )?(\w+)\s*(?::|\(|,)/gm)].map((x) => x[1]));
}

const files = [];
const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).forEach((e) => {
  const p = path.join(d, e.name);
  if (e.isDirectory()) walk(p);
  else if (/\.jsx?$/.test(e.name) && !/\.test\./.test(e.name)) files.push(p);
});
walk(path.join(ROOT, 'app'));
walk(path.join(ROOT, 'src'));

let calls = 0;
const missing = [];
for (const f of files) {
  const src = fs.readFileSync(f, 'utf8');
  for (const m of src.matchAll(/\b(\w+API)\.(\w+)\s*\(/g)) {
    if (!defined[m[1]] || !new RegExp(`import[^;]*\\b${m[1]}\\b[^;]*from\\s*['"][^'"]*utils/api['"]|import[^;]*\\b${m[1]}\\b[^;]*from\\s*['"]\\./api['"]`).test(src)) continue;
    calls += 1;
    if (!defined[m[1]].has(m[2])) missing.push(`${path.relative(ROOT, f)}: ${m[1]}.${m[2]}`);
  }
}

if (calls < 100 || !defined.authAPI || !defined.authAPI.has('updatePassword')) {
  console.error(`FAIL  the check found too little to look at (${calls} calls)`);
  process.exit(1);
}
if (missing.length) {
  console.error(`FAIL  called but not defined in api.js:\n  ${missing.join('\n  ')}`);
  process.exit(1);
}
console.log(`PASS  ${calls} calls, every method exists`);
