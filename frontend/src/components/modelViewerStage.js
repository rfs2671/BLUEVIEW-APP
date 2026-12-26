/**
 * THE STAGE, SET BEFORE THE BUILDING COMES. No React.
 *
 * Opening the picture has two slow parts that have nothing to do with the building: asking the browser for a drawing surface, and
 * having the graphics card make its paint programs. Both used to happen one after another between the tap and the first
 * picture, with the page standing still. The stage does them ahead, on a tiny building of one wall and one window nobody sees,
 * through the very same code (makeScene), so the programs are the same ones. The graphics card makes them side by side, by
 * itself; the page never waits for it.
 *
 *   makeStage(lib)   -> { renderer, hand(), drop() }. Throws when this browser cannot draw 3D.
 *     hand()         the real building takes the surface over. Returns release(): call it once the real building is drawn.
 *     drop()         nobody came: the graphics card's memory goes back.
 */
import { makeScene } from './modelViewerScene';
import { STUDIO } from './modelViewerStudio';

const boxPart = (kind, x0, y0, z0, x1, y1, z1) => {
  const pos = []; const nrm = []; const idx = [];
  const quad = (n, ...q) => { const k = pos.length / 3; for (const p of q) { pos.push(...p); nrm.push(...n); } idx.push(k, k + 1, k + 2, k, k + 2, k + 3); };
  quad([0, 1, 0], [x0, y1, z0], [x0, y1, z1], [x1, y1, z1], [x1, y1, z0]);
  quad([0, 0, 1], [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]);
  return { extras: { level: 'STAGE', kind }, matName: kind, color: null, pos: new Float32Array(pos), nrm: new Float32Array(nrm), idx: new Uint16Array(idx) };
};
export const STAGE_PARTS = () => [boxPart('wall', 0, 0, 0, 10, 9, 1), boxPart('window', 0, 3, 4, 4, 6, 5)];

export function makeStage({ THREE, OrbitControls }) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'default' });
  const none = () => false;
  const toy = makeScene({
    THREE, OrbitControls, host: document.createElement('div'), parts: STAGE_PARTS(), plans: [], getPlan: null, early: null,
    theme: { look: STUDIO.light, dark: false }, touch: false, calm: () => true, view: { floor: null, split: false, above: false, kind: null },
    on: { tap: none, openFloor: none, shape: none, plan: none, lost: none }, renderer, rehearse: true,
  });
  let gone = false; let free = null;
  const stage = {
    renderer,
    ready: false,
    lost: () => { try { return renderer.getContext().isContextLost(); } catch (_e) { return true; } },
    hand: () => { gone = true; free = toy.leave(); return free; },
    drop: () => { gone = true; (free || toy.leave())(); renderer.dispose(); renderer.forceContextLoss(); },
  };
  toy.rehearse(() => gone).then((done) => { stage.ready = done; }).catch(() => {});
  return stage;
}
