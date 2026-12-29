import React, { createContext, useContext, useState, useEffect, useRef } from 'react';
import {
  authAPI, getToken, getStoredUser, setStoredUser, clearAuth,
  registerAuthRejectedHandler, expireSession,
} from '../utils/api';
import { isTokenExpired, isSiteDeviceToken, samePerson } from '../utils/sessionSurvival';
import { mayOpenFromStored, storedFor, sameAccount, inFirstDrawing } from '../utils/openFromStored';
import { readNow, readNowJson } from '../utils/readNow';
import { watchOtherTabs } from '../utils/otherTabs';
import { setSentryUser, clearSentryUser } from '../lib/sentryLazy';
import { drainAccountQueues, drainAndClearAccountQueues } from '../utils/logoutQueues';
import { countPendingWrites } from '../utils/accountQueues';

const AuthContext = createContext(null);

// The stored account, when it may be used from the first drawing on (openFromStored has the rule), else null.
const accountAtStart = () => {
  if (typeof window === 'undefined' || !window.location || !inFirstDrawing(window.location.pathname)) return null;
  const token = readNow('blueview_token');
  const stored = readNowJson('blueview_user');
  if (!token || token.split('.').length !== 3 || isTokenExpired(token) || isSiteDeviceToken(token)) return null;
  return mayOpenFromStored(stored) && storedFor(stored, token) ? { ...stored, full_name: stored.full_name || stored.name } : null;
};

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(accountAtStart);
  const [isLoading, setIsLoading] = useState(() => !user);
  const [isAuthenticated, setIsAuthenticated] = useState(() => !!user);
  const [siteMode, setSiteMode] = useState(false);
  const [siteProject, setSiteProject] = useState(null);
  // READ-ONLY CACHED MODE. True when the token on disk has run out and the
  // device is running off what it already downloaded. Authenticated against
  // its own cache and nothing else — a screen that wants to refuse a WRITE
  // has to be able to tell that from a live session.
  const [isSessionExpired, setIsSessionExpired] = useState(false);
  // 'expired' when a person's session ran out and they were sent to sign in;
  // the login screen says so. Cleared by the next successful sign-in.
  const [sessionNotice, setSessionNotice] = useState(null);

  // Guard: when true, the 401 interceptor should NOT wipe auth
  const isValidatingRef = useRef(false);
  // WHOSE CHECK IS IT. The screens are in use while /auth/me is still being asked (validateSession), so the person can
  // sign out, and somebody else can sign in, before it answers. Each check has a number; a sign-out, a sign-in and a
  // session that ended move it on, and a check whose number has passed changes nothing: not the screen, not the device.
  const checkRef = useRef(0);
  const endCheck = () => { checkRef.current += 1; };

  useEffect(() => {
    validateSession();
  }, []);

  // A GENUINE 401 NOW ARRIVES HERE INSTEAD OF WAITING FOR A RESTART. api.js
  // has always said "Navigation will be handled by AuthContext" on its 401
  // arm; it was not, because this provider re-validates on mount and never
  // again. The token came off the disk mid-session and the screen carried on
  // looking fine until the next cold boot. This is that missing wire.
  useEffect(() => {
    registerAuthRejectedHandler((reason) => {
      endCheck();
      setSessionNotice(reason === 'expired' ? 'expired' : null);
      setUser(null);
      setIsAuthenticated(false);
      setSiteMode(false);
      setSiteProject(null);
      setIsSessionExpired(false);
      clearSentryUser();
    });
    return () => registerAuthRejectedHandler(null);
  }, []);

  // SIGNED OUT, OR SOMEBODY ELSE SIGNED IN, IN ANOTHER TAB. This one goes to nobody at once and then starts again as
  // whoever is signed in now. Starting again is the point: what the page fetched for the person before (his job, his
  // building, his drawings) is held in memory, and only a new page is sure to hold none of it.
  const userRef = useRef(null);
  userRef.current = user;
  useEffect(() => watchOtherTabs(() => userRef.current, () => {
    endCheck();
    setUser(null);
    setIsAuthenticated(false);
    setSiteMode(false);
    setSiteProject(null);
    clearSentryUser();
    setTimeout(() => window.location.replace('/'), 0);
  }), []);

  /**
   * Adopt the principal already on disk. Used by both offline paths: the
   * network-error fallback that has always existed, and the expired-token
   * path below that could never reach it.
   */
  const adoptStoredUser = (storedUser) => {
    const normalizedUser = {
      ...storedUser,
      full_name: storedUser.full_name || storedUser.name,
    };
    setUser((now) => (sameAccount(now, normalizedUser) ? now : normalizedUser));
    setIsAuthenticated(true);

    if (storedUser?.site_mode) {
      setSiteMode(true);
      setSiteProject({
        id: storedUser.project_id,
        name: storedUser.project_name,
      });
    }
  };

  const validateSession = async () => {
    isValidatingRef.current = true;
    const run = (checkRef.current += 1);
    let token = null;
    // May this check still say who is signed in? Not when it was ended (endCheck), and not when the device holds nobody's
    // or another person's token by now: another tab signed out, and this check starts over with what is there.
    const mine = async () => {
      const now = await getToken();
      if (run !== checkRef.current) return false;
      if (token ? samePerson(token, now) : !now) return true;
      validateSession();
      return false;
    };
    try {
      token = await getToken();
      const storedUser = await getStoredUser();
      if (run !== checkRef.current) return;

      if (!token || token.split('.').length !== 3) {
        throw new Error('Invalid or missing token format');
      }

      // ── AN EXPIRY IS A REASON TO STOP FETCHING, NOT TO STOP READING ─────
      //
      // This check runs BEFORE any network call, so being offline never
      // protected it. It used to `throw new Error('Token expired')`, the
      // throw reached the outer catch, and the outer catch calls clearAuth().
      // A gate tablet 30 days offline therefore deleted its own credentials
      // — the password lives in an admin's head, not on the jobsite — and
      // then could not reach a single one of the submitted logbooks, plans
      // and documents still sitting on its disk. That is the moment a DOB
      // inspector walks in.
      //
      // The content was approved and downloaded long ago; the session running
      // out does not unapprove it. So the device stays authenticated against
      // its cache, keeps its site mode and its project, and every /site/*
      // screen — each of which redirects on `!isAuthenticated` — renders what
      // it has. `isSessionExpired` names the state so nothing mistakes it for
      // a live session.
      //
      // NO REQUEST IS MADE. A token we already know is dead can only earn a
      // 401, and a 401 is one more thing that used to end with clearAuth().
      if (isTokenExpired(token)) {
        // A PERSON signs in again (they know their password); their unsent
        // work stays queued for them. Only a gate tablet serves its cache.
        if (!(storedUser?.site_mode) && !isSiteDeviceToken(token)) {
          await expireSession();
          setSessionNotice('expired');
          setUser(null);
          setIsAuthenticated(false);
          setSiteMode(false);
          setSiteProject(null);
          setIsSessionExpired(false);
          return;
        }
        if (!storedUser) {
          // Nothing cached: nothing to preserve and nothing to render. This
          // one really does belong at the login screen.
          throw new Error('Session expired with nothing cached');
        }
        console.log('Session expired - serving the device cache read-only');
        adoptStoredUser(storedUser);
        setIsSessionExpired(true);
        return;
      }

      if (token && storedUser) {
        // The screens start on the stored account while the server is asked (see openFromStored).
        if (!isSiteDeviceToken(token) && mayOpenFromStored(storedUser) && storedFor(storedUser, token)) {
          adoptStoredUser(storedUser);
          setIsLoading(false);
        }
        try {
          const userData = await authAPI.getMe();
          if (!(await mine())) return;
          const normalizedUser = {
            ...userData,
            full_name: userData.full_name || userData.name,
          };

          setUser((now) => (sameAccount(now, normalizedUser) ? now : normalizedUser));
          await setStoredUser(normalizedUser);
          if (run !== checkRef.current) return;
          setIsAuthenticated(true);
          // The server answered, so this is a live session however it got
          // here — including a device that woke up in cached mode and then
          // found signal.
          setIsSessionExpired(false);
          // Phase C1: tag Sentry events with user_email + company.
          // No-op when Sentry isn't initialized (no DSN) — safe in dev.
          setSentryUser({
            email: normalizedUser.email,
            company_name: normalizedUser.company_name,
            role: normalizedUser.role,
          });

          if (userData.site_mode) {
            setSiteMode(true);
            setSiteProject({
              id: userData.project_id || storedUser?.project_id,
              name: userData.project_name || storedUser?.project_name,
              ...userData.project,
            });
          } else if (storedUser?.site_mode) {
            setSiteMode(true);
            setSiteProject({
              id: storedUser.project_id,
              name: storedUser.project_name,
            });
          } else {
            setSiteMode(false);
            setSiteProject(null);
          }
        } catch (apiError) {
          if (!(await mine())) return;
          // 401 = token genuinely invalid → wipe and go to login
          if (apiError?.response?.status === 401) {
            // ... unless it was about a token that has been replaced since, by a
            // changed password here or in another tab: ask again with the new one.
            if ((await getToken()) !== token) { validateSession(); return; }
            throw new Error('Token rejected by server');
          }

          // Network / 500 / timeout → trust stored user for offline use.
          // OFFLINE IS NOT EXPIRED: the token here is live by its own clock,
          // so the device is not put into read-only cached mode for it.
          console.log('Network error during validation, using stored user:', apiError.message);
          adoptStoredUser(storedUser);
          setIsSessionExpired(false);
        }
      } else {
        throw new Error('No stored session');
      }
    } catch (error) {
      // ONLY THREE THINGS REACH HERE NOW, and all three are cases where the
      // device has nothing it could show: no token, a token that is not a
      // token, and an expired token with an empty cache behind it. A local
      // expiry on a device that HAS a cache no longer throws, which is the
      // whole point — that throw is what deleted the credentials.
      if (!(await mine())) return;
      console.error('Auth cleanup triggered:', error.message);
      // NOBODY IS SIGNED IN: nothing to end, and what is queued here belongs to
      // someone whose session ran out and who was told it is still on this
      // phone. Closing and opening the app must not be what deletes it.
      if (token) await clearAuth();
      setUser(null);
      setIsAuthenticated(false);
      setSiteMode(false);
      setSiteProject(null);
      setIsSessionExpired(false);
    } finally {
      isValidatingRef.current = false;
      setIsLoading(false);
    }
  };

  // `choiceToken`: the company the person picked when one email has accounts
  // in several companies. Without it this is the ordinary sign-in; with it,
  // the picked account's choice is exchanged for its session.
  const login = async (email, password, choiceToken) => {
    const answer = choiceToken
      ? await authAPI.chooseLoginCompany(choiceToken)
      : await authAPI.login(email, password);

    // SEVERAL COMPANIES: there is no session yet, so there is nothing to ask
    // /auth/me about. The login screen shows the picker and calls back here
    // with the choice.
    if (answer && answer.choose_company === true) {
      return { choose_company: true, accounts: answer.accounts || [] };
    }

    endCheck();                        // the token on the device is this person's now

    const userData = await authAPI.getMe();
    const normalizedUser = {
      ...userData,
      full_name: userData.full_name || userData.name,
    };

    setUser(normalizedUser);
    await setStoredUser(normalizedUser);
    setIsAuthenticated(true);
    setIsSessionExpired(false);
    // Phase C1: tag Sentry on explicit login too (validateSession
    // covers re-loads, login covers fresh sign-ins).
    setSentryUser({
      email: normalizedUser.email,
      company_name: normalizedUser.company_name,
      role: normalizedUser.role,
    });

    if (userData.site_mode) {
      setSiteMode(true);
      setSiteProject({
        id: userData.project_id,
        name: userData.project_name,
        ...userData.project,
      });
    } else {
      setSiteMode(false);
      setSiteProject(null);
    }

    // What this person had not sent when their last session ended goes now, not
    // at the next restart. Not waited for: the sign-in is done.
    drainAccountQueues().catch(() => {});

    return normalizedUser;
  };

  /**
   * BEFORE A LOGOUT: try to send what is queued, then say what is left.
   *
   * Runs with the token still on disk, so anything that goes, goes under the
   * account that queued it. Returns the count still unsent — the number the
   * "will be deleted if you log out" confirm shows (useLogoutConfirm).
   */
  const prepareLogout = async () => {
    try { await drainAccountQueues(); } catch (e) { /* the count below still answers */ }
    try {
      return await countPendingWrites();
    } catch (e) {
      return { offline: 0, drafts: 0, photos: 0, total: 0 };
    }
  };

  // `drain: false` when prepareLogout already drained and the person chose to
  // delete the rest. A bare logout() drains first. Either way the queues are
  // EMPTIED before the token goes: nothing queued here may replay after the
  // next sign-in, under whoever that is (logoutQueues).
  // (Read off `opts` rather than destructured: a screen may still pass this
  // straight to onPress, which hands it an event, or nothing.)
  const logout = async (opts) => {
    const drain = !(opts && opts.drain === false);
    endCheck();
    try {
      await drainAndClearAccountQueues({ drain });
    } catch (e) {
      // clearAuth below empties them again; a logout must complete.
    }
    try {
      await authAPI.logout();
    } catch (e) {
      console.error('Logout API call failed, clearing local state anyway');
    } finally {
      await clearAuth();
      setUser(null);
      setIsAuthenticated(false);
      setSiteMode(false);
      setSiteProject(null);
      setIsSessionExpired(false);
      // Phase C1: clear Sentry user tagging on logout so events
      // captured before the next login aren't attributed to the
      // previous user.
      clearSentryUser();
    }
  };

  // Account activation gating: pending accounts get the read-only demo. The
  // server is authoritative (cost-bearing endpoints 403 with account_pending);
  // this flag just routes the UI. Site-mode devices are never "pending".
  // A change the server already saved to the signed-in user's own account
  // (e.g. "Gets chase escalation DMs"), kept here and in the device cache so
  // a screen mounted later reads it, not the value from sign-in.
  const updateUser = async (patch) => {
    if (!user) return;
    const idOf = (u) => String((u && (u.id || u._id)) || '');
    // The save may come back after this person signed out: then there is nobody here to change.
    if (!(await getToken()) || idOf(await getStoredUser()) !== idOf(user)) return;
    const next = { ...user, ...patch };
    setUser((now) => (idOf(now) === idOf(next) ? { ...now, ...patch } : now));
    try { await setStoredUser(next); } catch (e) { /* the server has it */ }
  };

  const isPending =
    isAuthenticated && !siteMode && user?.account_status === 'pending';

  return (
    <AuthContext.Provider
      value={{
        user,
        isLoading,
        isAuthenticated,
        isPending,
        // Authenticated against the device cache only: the token has run out
        // and nothing on screen came from the server this session.
        isSessionExpired,
        sessionNotice,
        clearSessionNotice: () => setSessionNotice(null),
        siteMode,
        siteProject,
        login,
        logout,
        prepareLogout,
        validateSession,
        updateUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};

/**
 * IS THE PLATFORM OPERATOR? One human, one account, and never a role.
 *
 * `=== true`, NOT TRUTHINESS AND NOT `!== false`. GET /auth/me is deliberately
 * not a response model — it serves a user and a gate tablet through one
 * handler and a model would 500 every device on boot — so it returns the
 * principal document minus secrets. The server computes this key on the way
 * out, but a client running against an older deploy, a cached principal from
 * disk, or a site-device shape may not carry it at all. ABSENT MUST READ AS
 * NO. `!== false` would make every one of those cases the operator.
 */
export function isPlatformOperator(user) {
  return (user || {}).is_platform_operator === true;
}

/**
 * MAY THIS PRINCIPAL ACT AS A COMPANY ADMIN? The screen half of the server's
 * `is_company_admin`.
 *
 * ── WHY THIS IS A FUNCTION AND NOT `role === 'admin'` INLINE ───────────────
 *
 * It was inline, fifteen times, as `user?.role === 'admin' || user?.role ===
 * 'owner'`. The second clause was not a rank: every self-serve signup was
 * minted role "owner", so the check said "an admin, or anybody who registered".
 * Retiring the role meant editing fifteen copies of one rule, which is the
 * argument for the rule having a name.
 *
 * THE OPERATOR IS ADMITTED BY THE FLAG, AND THAT IS THE LOAD-BEARING HALF.
 * His account still literally carries `role: "owner"` — the migration to
 * "admin" is a separate step — so a screen that asked only for 'admin' would
 * blank every admin control in his own product between the two changes. The
 * server admits him the same way, on the same flag, so the screen and the API
 * cannot disagree about what he may do.
 *
 * NOT A SECURITY BOUNDARY. Hiding a button is a courtesy; the boundary is the
 * gate on the endpoint, and a client that ignores this still gets 403s.
 */
export function isCompanyAdmin(user) {
  return isAccountAdmin(user) || isFullAccessPm(user);
}

/**
 * A PM whose permission level is "Same as admin" (`pm_access: "full"`): an
 * admin everywhere except user/admin management (and billing), which stay
 * with `isAccountAdmin`. Mirrors the server's pm_has_full_access.
 */
export function isFullAccessPm(user) {
  const u = user || {};
  return String(u.role || '').trim().toLowerCase() === 'pm' && u.pm_access === 'full';
}

/**
 * The admin seat itself: managing users and admins, an admin's own password
 * route. A full-access PM is NOT this. Mirrors the server's holds_admin_seat.
 */
export function isAccountAdmin(user) {
  const role = String((user || {}).role || '').trim().toLowerCase();
  return role === 'admin' || isPlatformOperator(user);
}

export default AuthContext;
