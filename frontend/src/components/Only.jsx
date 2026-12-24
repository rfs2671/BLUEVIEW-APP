import React from 'react';

/**
 * A PART OF A LONG PAGE THAT IS DRAWN AGAIN ONLY WHEN SOMETHING IT SHOWS HAS CHANGED.
 *
 * A tap on one card used to draw every other card again, and on a phone the card that was tapped waited for them.
 * `on` is the list of everything `draw` uses that can change; `draw` returns the part. Leaving something out of `on`
 * leaves an old value on the screen: when in doubt, put it in.
 */
const same = (a, b) => a.on.length === b.on.length && a.on.every((x, i) => Object.is(x, b.on[i]));
export default React.memo(function Only({ draw }) { return draw(); }, same);
