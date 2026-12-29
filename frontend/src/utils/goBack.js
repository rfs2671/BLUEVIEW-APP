import { ownSteps } from './backSteps';

/**
 * BACK ALWAYS GOES SOMEWHERE. A page that was opened from a link, or that the phone threw away in the pocket and loaded
 * again, has no page before it: router.back() then does nothing at all, and the tap is dead. `home` is the page this one
 * belongs to; it is where Back goes then. goBack.test.cjs checks that every `home` is a real screen.
 */
export function backOr(router, home) {
  const go = () => { if (router.canGoBack()) router.back(); else router.replace(home); };
  const steps = ownSteps();                 // what is open on this page has steps of its own in the browser's history: they go first
  if (steps) steps.let(go); else go();
}
