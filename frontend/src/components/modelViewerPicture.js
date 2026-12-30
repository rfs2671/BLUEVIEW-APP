/**
 * A PLAN DRAWING, AS THE SCENE WANTS IT: { bmp, px, box, cut }. No React, no 3D library.
 *
 * The server sends a picture that reaches well past what was read of the building, so that the whole plan is on it. It is trimmed to that plan: `box`
 * is the ground it really covers and `px` [x0, y0, x1, y1] the piece of the picture that goes onto the graphics card (null: all of it).
 *
 * ONE UNPACKED PICTURE AT A TIME. A drawing of 120 KB is 31 MB unpacked, and a small phone has no room for it twice: nothing is copied out of it,
 * the small copy its size is read from goes back at once, and whoever takes the picture closes it once it is on the card.
 */
import { inkBox } from './modelViewerPlans';

const LOOK_DOTS = 1000;              // the plan's own size is read from a small copy, this long at most

export async function planPicture(blob, plan, { breath, decode = (b) => window.createImageBitmap(b), canvas = () => document.createElement('canvas') }) {
  const bmp = await decode(blob);
  try {
    await breath();
    if (!plan || !plan.searched) return { bmp, px: null, box: null, cut: [] };
    const k = Math.min(1, LOOK_DOTS / Math.max(bmp.width, bmp.height));
    const c = canvas();
    c.width = Math.max(1, Math.round(bmp.width * k)); c.height = Math.max(1, Math.round(bmp.height * k));
    const w = c.width; const h = c.height;
    const g = c.getContext('2d', { willReadFrequently: true });
    g.imageSmoothingQuality = 'high';
    g.drawImage(bmp, 0, 0, w, h);
    const rgba = g.getImageData(0, 0, w, h).data;
    c.width = 0; c.height = 0;
    await breath();
    const grey = new Uint8Array(w * h);
    for (let i = 0; i < grey.length; i += 1) grey[i] = rgba[i * 4];
    const ink = inkBox(grey, w, h, plan.box, 1.5, plan.known);
    if (!ink) return { bmp, px: null, box: plan.box, cut: [] };
    const [x0, y0, x1, y1] = ink.px.map((v) => Math.round(v / k));
    const px = [x0, y0, Math.min(x1, bmp.width), Math.min(y1, bmp.height)];
    if (px[2] - x0 < 2 || px[3] - y0 < 2) return { bmp, px: null, box: plan.box, cut: ink.cut };
    return { bmp, px, box: ink.box, cut: ink.cut };
  } catch (e) {
    bmp.close();
    throw e;
  }
}
