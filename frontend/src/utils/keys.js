/**
 * WHAT CAN BE CLICKED CAN BE PRESSED WITH THE KEYBOARD. The web library answers Enter and Space on what it calls a button,
 * and nothing else: a menu entry or a job row (a "link" that is no real <a>) answers neither, a switch, a choice, a tick
 * box or a tab answers Enter only. This answers the missing keys, for every screen at once, as a click on the same thing.
 * Returns how to stop. The phone app has no such keys: nothing happens there.
 */
const MISSING = {
  link: ['Enter', ' ', 'Spacebar'],
  switch: [' ', 'Spacebar'], radio: [' ', 'Spacebar'], checkbox: [' ', 'Spacebar'], tab: [' ', 'Spacebar'],
};
const ANSWERS_ITSELF = ['A', 'BUTTON', 'INPUT', 'SELECT', 'TEXTAREA'];

export function pressWithKeys() {
  if (typeof document === 'undefined' || !document.addEventListener) return () => {};
  const press = (e) => {
    const on = e.target;
    if (e.repeat || e.isComposing || e.ctrlKey || e.altKey || e.metaKey || !on || !on.getAttribute) return;
    const keys = MISSING[on.getAttribute('role')];
    if (!keys || !keys.includes(e.key) || ANSWERS_ITSELF.includes(on.tagName) || on.getAttribute('aria-disabled') === 'true') return;
    e.preventDefault();                    // Space would scroll the page
    on.click();
  };
  document.addEventListener('keydown', press, true);      // first: the library keeps a key it has heard to itself
  return () => document.removeEventListener('keydown', press, true);
}
