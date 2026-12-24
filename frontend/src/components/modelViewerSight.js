/**
 * THE PICTURE STAYS IN SIGHT. Pure: where things stand on the screen in, how far the page has to move out.
 *
 * `p` { top, bottom: the part of the screen the page scrolls in; from: the top of the whole viewer; seenTop, stage: the picture's top and
 * bottom; floorsTop, floors: the floor buttons' (or the tour's card's) }. All in dots from the top of the window.
 */
export const SIGHT_MS = 900;          // how long the page is held after a change of size: a phone settles in steps

/** Is the picture being looked at: half of it or more is on the screen. */
export function inSight(p) {
  const seen = Math.min(p.stage, p.bottom) - Math.max(p.seenTop, p.top);
  return seen >= (p.stage - p.seenTop) * 0.5;
}

/** How far the page must be scrolled so that the picture and the floor buttons are on the screen. 0 when they are. */
export function moveFor(p) {
  const all = p.seenTop >= p.top - 1 && p.stage <= p.bottom + 1 && p.floorsTop >= p.top - 1 && p.floors <= p.bottom + 1;
  if (all) return 0;
  const d = Math.round(p.from - p.top);
  return Math.abs(d) < 2 ? 0 : d;
}

/**
 * Does a change of the window's size move the page? A phone turned or a window dragged does; a phone's address bar that slides away, or
 * its keyboard, does not.
 */
export function sizeChanged(was, now, typing = false) {
  if (typing) return false;
  return now.w !== was.w || Math.abs(now.h - was.h) > 110;
}
