/**
 * OPEN THE APP ON WHAT THIS DEVICE ALREADY KNOWS, THEN CHECK.
 *
 * Every screen used to wait for GET /api/auth/me before it asked for anything of its own: on a phone that is a blank
 * page and then a second round of waiting. The signed-in person is already stored on the device by the last answer to
 * that same question, so the app starts with that and the check runs beside it. The check still decides: a 401 signs
 * the person out, a changed role or company replaces the stored one the moment it is known, and the server checks
 * every request on its own as before.
 *
 * ONLY WHEN THE STORED ANSWER CANNOT SEND SOMEBODY TO THE WRONG PLACE. A gate tablet (its project comes with the
 * check), an account still waiting for approval, one in the middle of its first set-up, and a CP or superintendent
 * with no company all have screens they are sent to; those wait for the server, as they always did.
 */
import { decodeJwtPayload } from './sessionSurvival';

const SETTING_UP = new Set(['1', '2', '3', '4']);
const NEEDS_COMPANY = new Set(['cp', 'superintendent']);

export function mayOpenFromStored(user) {
  if (!user || typeof user !== 'object') return false;
  if (!(user.id || user._id) || !user.role) return false;
  if (user.site_mode || user.role === 'site_device') return false;
  if (user.account_status && user.account_status !== 'approved') return false;
  if (SETTING_UP.has(String(user.onboarding_step))) return false;
  if (NEEDS_COMPANY.has(user.role) && !user.company_id) return false;
  return true;
}

// THE SCREENS THAT MAY HAVE THE ACCOUNT IN THEIR VERY FIRST DRAWING. A screen that sends a signed-in person somewhere
// else (sign in, register, the gate tablet's, the office ones) would do so before the router is up, and that crashes the
// app. So this is a closed list of screens that stay where they are; every other address gets the stored account a
// moment later, once the router is there. fastScreens.test.cjs reads these screens' own code to keep it true.
const FIRST_DRAWING = [
  /^\/$/, /^\/projects$/, /^\/project\/[^/]+$/, /^\/projects\/[^/]+\/(files|plan-tools|plan-questions)$/, /^\/logbooks$/,
];
export const inFirstDrawing = (path) => {
  const p = String(path || '').replace(/(.)\/+$/, '$1');
  return FIRST_DRAWING.some((r) => r.test(p));
};

/** The stored account is the one the token on the device was given to. If not, wait for the server's answer. */
export const storedFor = (user, token) => {
  const payload = decodeJwtPayload(token);
  return !!(payload && user && payload.sub && String(payload.sub) === String(user.id || user._id));
};

// The same person with the same rights: the screens already on show keep the object they have and load nothing twice.
export function sameAccount(a, b) {
  if (!a || !b) return false;
  const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
  for (const k of keys) {
    if (JSON.stringify(a[k]) !== JSON.stringify(b[k])) return false;
  }
  return true;
}
