/**
 * ONE ICON, NOT ALL FIFTEEN HUNDRED.
 *
 * `import { X } from 'lucide-react-native'` pulls the library's index file, and the index imports every icon it has.
 * Metro does not drop unused exports, so the web bundle carried about 1.2 MB of icons nobody draws (measured on the
 * 2026-12-23 export: the largest single package in it). This plugin rewrites each named import at build time to the
 * file that icon lives in:
 *
 *   import { X, Check as Tick } from 'lucide-react-native'
 *   -> import X from 'lucide-react-native/dist/esm/icons/x.js'; import Tick from '.../icons/check.js'
 *
 * THE NAME -> FILE LIST IS THE LIBRARY'S OWN, read from its index at build time, aliases included (AlertTriangle lives
 * in triangle-alert.js). A name that is not in it is left exactly as written, so the plugin can never turn a working
 * import into a broken one: at worst it saves nothing. `import * as` and default imports are left alone too.
 */
const fs = require('fs');

const LIB = 'lucide-react-native';
let map = null;

function iconFiles() {
  if (map) return map;
  map = new Map();
  try {
    const index = require.resolve(`${LIB}/dist/esm/lucide-react-native.js`);
    const src = fs.readFileSync(index, 'utf8');
    for (const m of src.matchAll(/^export \{([^}]*)\} from '\.\/([^']+)';/gm)) {
      for (const part of m[1].split(',')) {
        const name = /^\s*default as (\w+)\s*$/.exec(part);
        if (name) map.set(name[1], `${LIB}/dist/esm/${m[2]}`);
      }
    }
  } catch (_e) { /* the library moved: every import stays as written */ }
  return map;
}

module.exports = function oneIconAtATime({ types: t }) {
  return {
    name: 'one-icon-at-a-time',
    visitor: {
      ImportDeclaration(p) {
        if (p.node.source.value !== LIB || p.node.importKind === 'type') return;
        const files = iconFiles();
        const kept = [];
        const single = [];
        for (const s of p.node.specifiers) {
          const name = t.isImportSpecifier(s) ? (s.imported.name || s.imported.value) : null;
          const file = name ? files.get(name) : null;
          if (file) single.push(t.importDeclaration([t.importDefaultSpecifier(t.identifier(s.local.name))], t.stringLiteral(file)));
          else kept.push(s);
        }
        if (!single.length) return;
        if (kept.length) single.push(t.importDeclaration(kept, t.stringLiteral(LIB)));
        p.replaceWithMultiple(single);
      },
    },
  };
};
module.exports.iconFiles = iconFiles;
