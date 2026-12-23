/**
 * Fetch the 3D library ahead of the first tap on "3D building". Only the library (the browser keeps it), never the building's
 * file; and not for somebody who asked their phone to save data or is on a very slow line.
 */
let asked = false;

export function warmModelViewer() {
  if (asked) return;
  const c = typeof navigator !== 'undefined' ? navigator.connection : null;
  if (c && (c.saveData || /2g/.test(String(c.effectiveType || '')))) return;
  asked = true;
  Promise.all([
    import('three'),
    import('three/examples/jsm/controls/OrbitControls.js'),
    import('three/examples/jsm/utils/BufferGeometryUtils.js'),
  ]).catch(() => { asked = false; });
}
