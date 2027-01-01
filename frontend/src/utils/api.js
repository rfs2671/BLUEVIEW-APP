import axios from 'axios';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { clearAllCpProfiles } from './cpProfileCache';
import { clearAccountQueues, dropOthersWrites, rememberOwner } from './accountQueues';
import { wipeLast } from './lastKnown';
import { clearKeptPages, pagesFor, noteAsker } from './keptPages';
import { dropCachedProject } from './projectCache';
import Constants from 'expo-constants';
import { uploadIdFor, uploadDone, uploadTimeoutMs, uploadTimeoutError } from './uploadIdentity';
import {
  refreshedTokenFrom, unauthorizedVerdict, samePerson, sessionWasEnded, KEEP, EXPIRED, VERIFY, REJECTED,
} from './sessionSurvival';

// The NATIVE build's version, which is what eligibility for an OTA is keyed on.
// Not the bundle id and not its age: an ineligible device can hold a perfectly
// fresh bundle for the version it is stuck on.
const CLIENT_VERSION = Constants.expoConfig?.version
  || Constants.manifest?.version
  || '';

// API Base URL - uses the preview URL which proxies /api to backend
const API_BASE_URL = process.env.EXPO_PUBLIC_API_URL || process.env.NEXT_PUBLIC_API_URL || 'https://api.levelog.com';

/**
 * HOW LONG A REQUEST IS ALLOWED TO SAY NOTHING.
 *
 * There was no timeout at all, so an offline request waited out the PLATFORM
 * socket timeout — on Android well over a minute of a screen that looks frozen
 * rather than a screen that says "offline". And nothing bounds it from the
 * other end either: the deploy runs bare uvicorn with no --timeout, there is no
 * gunicorn and no timeout middleware, so the client is the ONLY ceiling on a
 * request anywhere in this system.
 *
 * 25s, and the number is set by the slowest endpoint still riding this default,
 * not by taste:
 *   • GET /api/weather makes up to two OpenWeather calls at 10s each when an
 *     address needs geocoding — a 20s server-side ceiling.
 *   • GET /api/projects/{id}/dropbox-files does an inline recursive Dropbox
 *     listing on the COLD path (project_files empty): 5-15s.
 * Anything under those turns a slow-but-working request into a false "offline".
 *
 * settleFetch already reads a timeout as offline rather than as an error
 * (isOfflineError matches ECONNABORTED), so this ceiling surfaces as the
 * offline banner, which is what the caller wants.
 *
 * ⚠️ THE DEFAULT MUST NOT AMPUTATE THE GENUINELY LONG JOBS. Every endpoint
 * below that can legitimately exceed 25s carries its own `timeout:` at the call
 * site. Adding a new endpoint that scrapes an external API in a loop, renders a
 * PDF with remote images, or carries a photo payload means adding one there.
 */
const DEFAULT_TIMEOUT_MS = 25000;

// ── ONE ID PER LOGICAL REQUEST ─────────────────────────────────────────────
//
// WHAT THIS IS FOR. A single tap on Amend produced TWO arrivals of
// POST /logbooks/{id}/amend, 3.2 seconds apart, on two different containers
// behind two different edge IPs. `doAmend` cannot have fired twice — at +3.2s
// either the 200 had arrived and the modal had closed, or the await was still
// pending, which leaves `busy` true and the Pressable disabled. And nothing in
// this client re-issues: axios is 0.27.2, there is no axios-retry, and the
// three interceptors below handle a token, a 401 and a 429 without ever
// resending. 3.2s also fits no timeout we own — DEFAULT_TIMEOUT_MS is 25000 and
// every override at a call site is LARGER, never smaller.
//
// So the replay is BELOW the application, and OkHttp's retryOnConnectionFailure
// (on by default, and a new connection is exactly what a new edge IP and a new
// container look like) is the leading candidate. That is platform-default
// inference, not code in this repo, and eight hours of production logs could
// not settle it — because NOTHING IN THE PRODUCT CARRIES AN IDENTITY TWO LOG
// LINES COULD BE JOINED ON. This is that identity.
//
// MINTED PER LOGICAL REQUEST, NOT PER TRANSMISSION. That distinction is the
// whole mechanism:
//
//   • a retry below the app replays the serialized request byte for byte,
//     headers included, so both arrivals carry the SAME id;
//   • two taps, or two queue drains, mint TWO ids.
//
// One grep over the server log therefore says which mechanism is running,
// permanently and without a repro.
//
// AND IT SURVIVES A RETRY WE OWN. `config.requestId` lets a caller re-issue the
// SAME logical request under its original id, and the guard below never
// overwrites an id already on the config — which is what makes offlineQueue's
// three-attempt replay of a queued create honest: the server sees one write
// attempted three times, not three writes.
//
// NOT A SECURITY TOKEN. It is a correlation handle: attacker-visible,
// attacker-settable, and never an input to any authorization decision. Math
// .random is the right cost for that job; the counter is what makes two ids
// minted in the SAME MILLISECOND — the offline-queue duplicate, exactly — still
// distinct, which a timestamp alone would not guarantee.
export const REQUEST_ID_HEADER = 'X-Request-Id';

let _requestIdSeq = 0;
export const newRequestId = () => {
  _requestIdSeq = (_requestIdSeq + 1) % 0xffffffff;
  return [
    Date.now().toString(36),
    _requestIdSeq.toString(36),
    Math.random().toString(36).slice(2, 10),
  ].join('-');
};

/**
 * OUR server answered, and the answer is that this person may not have it or that it is not there. Its refusals carry a
 * `detail`; a 404 without one is the host saying the server is not up, and says nothing about the job.
 */
export const isRefusal = (e) => {
  const r = e && e.response;
  return !!r && [403, 404, 410].includes(r.status) && !!(r.data && r.data.detail);
};

// Create axios instance
const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: DEFAULT_TIMEOUT_MS,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Token management
export const getToken = async () => {
  try {
    return await AsyncStorage.getItem('blueview_token');
  } catch (e) {
    return null;
  }
};

export const setToken = async (token, { renewed = false } = {}) => {
  // Somebody else is signing in: the pages kept for the one before are gone before this token is here.
  // A RENEWED token is the same person's and is written at once: anything waited for here is time in which they may sign
  // out, and this write would bring the ended session back.
  if (!renewed) {
    await dropOthersWrites(token);
    try { if ((await pagesFor(token)) || !samePerson(await getToken(), token)) await wipeLast(); } catch (_e) { /* best effort */ }
  }
  try {
    await AsyncStorage.setItem('blueview_token', token);
  } catch (e) {
    console.error('Error saving token:', e);
  }
};

export const removeToken = async () => {
  try {
    await AsyncStorage.removeItem('blueview_token');
  } catch (e) {
    console.error('Error removing token:', e);
  }
};

// User data management
export const getStoredUser = async () => {
  try {
    const user = await AsyncStorage.getItem('blueview_user');
    return user ? JSON.parse(user) : null;
  } catch (e) {
    return null;
  }
};

export const setStoredUser = async (user) => {
  try {
    await AsyncStorage.setItem('blueview_user', JSON.stringify(user));
  } catch (e) {
    console.error('Error saving user:', e);
  }
};

export const removeStoredUser = async () => {
  try {
    await AsyncStorage.removeItem('blueview_user');
  } catch (e) {
    console.error('Error removing user:', e);
  }
};

// Clear all auth data
//
// AND EVERY SAVED SIGNER PROFILE ON THE DEVICE. A signature left behind on a
// shared phone is how Shawn's drawing reached Michael's filed logs; see
// utils/cpProfileCache.
//
// AND EVERY QUEUED WRITE, FIRST. The offline queue, the pending logbook pushes
// and the filed-photo queue replay on their own after the next sign-in, under
// whoever that is. Every path that ends a session comes through here: the
// explicit logout (which has already tried to SEND them, see
// logoutQueues.drainAndClearAccountQueues), a 401 the server means, a session
// that cannot be restored at boot. So this is where they are emptied, before
// the token goes. clearAccountQueues never throws.
export const clearAuth = async () => {
  try { await rememberOwner(); } catch (_e) { /* best effort */ }
  await clearAccountQueues();
  await removeToken();
  await removeStoredUser();
  await clearAllCpProfiles();
  await clearKeptPages();
  await wipeLast();
};

// Request interceptor to attach JWT
apiClient.interceptors.request.use(
  async (config) => {
    const token = await getToken();
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    // WHICH INSTALL IS ASKING. The server records it per user so an admin can
    // answer "whose phone is stranded" without holding the phone -- a device
    // below the runtimeVersion floor receives no OTA at all and is told
    // nothing. Sent on every request rather than at login: a 30-day token
    // means a login is far too coarse to notice an install that updated.
    if (CLIENT_VERSION) config.headers['X-Client-Version'] = CLIENT_VERSION;
    // ONE ID PER LOGICAL REQUEST — see newRequestId above for why this is the
    // only thing that can tell a transport replay from a second tap.
    //
    // NEVER OVERWRITTEN. A caller re-issuing the same logical request passes
    // `requestId` on the config (or sets the header itself) and keeps its id;
    // only a request that has none gets a fresh one. Minting unconditionally
    // here would give a deliberate retry a new identity and destroy the one
    // property the header exists to provide.
    if (!config.headers[REQUEST_ID_HEADER]) {
      config.headers[REQUEST_ID_HEADER] = config.requestId || newRequestId();
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// ── Phase C2: 429 rate-limit handling ─────────────────────────────
//
// The backend's lib/rate_limits.py middleware returns 429 with a
// JSON body { error, retry_after_seconds, limit } and a Retry-After
// header on every blocked request. We surface a user-friendly
// message via the supplied toast hook (set once at app boot via
// registerRateLimitToast); we do NOT auto-retry — retrying would
// just amplify the abuse signal and burn the user's window faster.
//
// Auth-form-specific lockout (login form locks for retry_after_seconds)
// is handled at the call site (see login.jsx in a future commit if
// needed); this interceptor only owns the toast and the rejected
// promise.
let _onRateLimitedToast = null;
export const registerRateLimitToast = (toastFn) => {
  _onRateLimitedToast = typeof toastFn === 'function' ? toastFn : null;
};

export const parseRateLimitError = (err) => {
  if (!err || !err.response || err.response.status !== 429) return null;
  const body = err.response.data || {};
  const retryAfterFromHeader = parseInt(
    err.response.headers?.['retry-after'] || '0', 10,
  );
  const retry =
    Number.isFinite(body.retry_after_seconds) && body.retry_after_seconds > 0
      ? body.retry_after_seconds
      : Number.isFinite(retryAfterFromHeader) && retryAfterFromHeader > 0
        ? retryAfterFromHeader
        : 60;
  return {
    retryAfterSeconds: retry,
    limit: body.limit || null,
    error: body.error || 'rate_limit_exceeded',
  };
};

// ── THE SLIDING SESSION ────────────────────────────────────────────────────
//
// JWT_EXPIRATION_HOURS is 720 — thirty days — and there is no refresh route:
// create_token is called from POST /api/auth/login and nowhere else. So the
// clock on a gate tablet starts at the one moment an admin typed the kiosk
// password into it, and until now nothing in the product ever moved it again.
//
// The server now hands a fresh token back in a response header on any
// authenticated request whose token has started to age (server.py
// REISSUED_TOKEN_HEADER). This is the half that stores it. Registered as its
// OWN interceptor, ahead of the error handler below, so the success path stays
// a plain pass-through and this cannot change what any caller receives.
//
// FAIL SAFE IN BOTH DIRECTIONS. A server that sends no header (every deploy
// before this one) leaves the device exactly as it was, and refreshedTokenFrom
// refuses anything that is not a live JWT rather than writing it over a token
// that is currently working.
// AND ONLY FOR THE TOKEN IT WAS ASKED WITH. A slow answer to the token from before a password change would otherwise
// put a renewal of that ended session over the new one. (updatePassword stores its own new token.)
// AND ONLY FOR THE PERSON WHO ASKED. An answer can arrive after a sign-out, or after somebody else has signed in on the
// same phone: a renewed token of the first person is then not stored, and a refusal of theirs (handleUnauthorized) is
// not a refusal of the session that is here now.
const askedWith = (config) => {
  const sent = String((config && config.headers && config.headers.Authorization) || '');
  return sent.startsWith('Bearer ') ? sent.slice(7) : null;
};

apiClient.interceptors.response.use(
  (response) => {
    try {
      noteAsker(response.data, askedWith(response.config));
      const fresh = refreshedTokenFrom(response);
      // Not awaited: this is a housekeeping write, and making every response
      // in the app wait on AsyncStorage to satisfy it would be a poor trade.
      if (fresh) getToken().then((now) => { if (samePerson(fresh, now) && askedWith(response.config) === now) setToken(fresh, { renewed: true }); });
    } catch (_e) { /* never let the success path throw */ }
    return response;
  },
);

// ── WHO IS TOLD WHEN A SESSION IS GENUINELY OVER ───────────────────────────
//
// The 401 arm below has always carried the comment "Navigation will be handled
// by AuthContext", and it was not: AuthContext re-validates on mount and never
// again. So a mid-session 401 deleted the token off the disk while the screen
// carried on looking perfectly fine, and the device only revealed it at the
// next cold boot — as a login screen, with no explanation and, on a site
// device, no password. This is the missing wire that makes the comment true.
const PASSWORD_PATH = '/api/auth/password';
let _onAuthRejected = null;
export const registerAuthRejectedHandler = (fn) => {
  _onAuthRejected = typeof fn === 'function' ? fn : null;
};

// De-dupes the corroborating call: a screen that fires six requests at once
// gets one verification, not six.
let _verifyInFlight = null;
// Tells the server this app keeps unsent work when a session is ended (server.py, _session_ended_error).
const KNOWS_ENDED = { ended: 1 };
const verifySession = () => {
  if (!_verifyInFlight) {
    _verifyInFlight = apiClient
      .get('/api/auth/me', { params: KNOWS_ENDED })
      // Alive, or an answer we cannot read (offline, 500, timeout). Both mean
      // "no evidence against the session", and no evidence never clears it.
      .then(() => true)
      .catch((e) => e?.response?.status !== 401)
      .finally(() => { _verifyInFlight = null; });
  }
  return _verifyInFlight;
};

const endSession = async () => {
  await clearAuth();
  try {
    if (_onAuthRejected) _onAuthRejected();
  } catch (_e) { /* the logout must complete even if a listener throws */ }
};

/**
 * A PERSON'S SESSION RAN OUT. Back to sign-in, WITHOUT emptying the queues:
 * a log typed while the token was dead is waiting in them, and every queued
 * item carries its owner (accountQueues.ownerOfToken), so it is sent when
 * the same person signs back in and dropped for anyone else. Signer profiles
 * still go, as at every logout (a signature must never cross accounts), and so
 * does every page kept for a quick start: whoever signs in next is not shown them.
 */
export const expireSession = async () => {
  try { await rememberOwner(); } catch (_e) { /* best effort */ }
  try { await removeToken(); } catch (_e) { /* best effort */ }
  try { await removeStoredUser(); } catch (_e) { /* best effort */ }
  try { await clearAllCpProfiles(); } catch (_e) { /* best effort */ }
  try { await clearKeptPages(); } catch (_e) { /* best effort */ }
  try { await wipeLast(); } catch (_e) { /* best effort */ }
  try {
    if (_onAuthRejected) _onAuthRejected('expired');
  } catch (_e) { /* the sign-out must complete even if a listener throws */ }
};

/**
 * ONE 401 IS NOT A VERDICT — see sessionSurvival.js for why this is not the
 * one-liner it used to be. In short: /api/projects/{id}/dropbox-files answers
 * 401 "No refresh token. Please reconnect Dropbox." That is a statement about
 * Dropbox's token, and `if (401) clearAuth()` deleted the user's own.
 *
 * A GENUINE 401 STILL LOGS OUT, and now does it on time rather than at the
 * next restart: a token that is live by its own clock and refused by
 * /api/auth/me is a real revocation — a soft-deleted user, a deactivated
 * device, a rotated secret — and it is cleared and announced immediately.
 */
// THIS BROWSER OR PHONE IS CHANGING ITS OWN PASSWORD: the old token is refused
// from the moment the server has the new password, and the new token is still on
// its way. A refusal meanwhile, in any tab, waits to see which token there is
// then. Kept in storage because every tab shares the one sign-in.
const PASSWORD_CHANGE_KEY = 'bv_password_change';
const passwordChangeOver = async (token) => {
  for (;;) {
    const age = Date.now() - Number(await AsyncStorage.getItem(PASSWORD_CHANGE_KEY));
    // (Older than its own request can last: the app was closed in the middle.)
    if (!(age >= 0 && age < DEFAULT_TIMEOUT_MS + 5000) || (await getToken()) !== token) return;
    await new Promise((r) => setTimeout(r, 100));
  }
};

export const handleUnauthorized = async (error) => {
  try {
    const url = error?.config?.url || '';
    // The change itself was refused: nobody has anything to wait for.
    if (url.endsWith(PASSWORD_PATH)) await AsyncStorage.removeItem(PASSWORD_CHANGE_KEY);
    else await passwordChangeOver(askedWith(error?.config));
    const token = await getToken();
    const sent = askedWith(error?.config);
    if (sent && sent !== token) return;
    if (token && sessionWasEnded(error)) { await expireSession(); return; }
    const verdict = unauthorizedVerdict({ url, token });

    if (verdict === KEEP) return;
    if (verdict === EXPIRED) { await expireSession(); return; }
    if (verdict === REJECTED) { await endSession(); return; }

    if (verdict === VERIFY) {
      // NO RECURSION PAST ONE HOP: the corroborating call is itself an
      // identity request, so a 401 on it comes back here as REJECTED and
      // stops above rather than asking again.
      const alive = await verifySession();
      // The answer is about `token`. If that is no longer the one stored, the
      // session was already closed, or replaced, while we asked.
      if (!alive && (await getToken()) === token) await endSession();
    }
  } catch (_e) {
    // A failure to DECIDE must never itself destroy credentials. Doing
    // nothing leaves the device exactly as it was, which is survivable; the
    // next request re-runs this.
  }
};

// Response interceptor for error handling
apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    if (error.response?.status === 401) {
      await handleUnauthorized(error);
    } else if (error.response?.status === 429) {
      const info = parseRateLimitError(error);
      if (info && _onRateLimitedToast) {
        try {
          _onRateLimitedToast({
            retryAfterSeconds: info.retryAfterSeconds,
            limit: info.limit,
            // User-facing message — "Please try again in N seconds"
            // is friendlier than the raw 429 stack.
            message:
              `Too many requests. Please try again in ${info.retryAfterSeconds} seconds.`,
          });
        } catch (_e) { /* never let the error path itself throw */ }
      }
    }
    return Promise.reject(error);
  }
);

/**
 * Phase B3 — customer onboarding flow.
 *
 * The frontend RouteGuard reads onboardingAPI.getStatus() on every
 * authed page; when show_onboarding=true it forces a redirect to
 * /onboarding. Each step calls patchStep() to advance / skip / mark
 * complete. Pre-B3 users (no `onboarding_step` field on doc) get
 * show_onboarding=false from the backend and never see the flow.
 */
export const onboardingAPI = {
  getStatus: async () => {
    const response = await apiClient.get('/api/users/me/onboarding-status');
    return response.data;
  },

  patchStep: async (step) => {
    const response = await apiClient.patch('/api/users/me/onboarding-step', { step });
    return response.data;
  },
};

/**
 * Read-only seeded demo for pending (unapproved) accounts. Static server data,
 * no external cost. Open to pending users.
 */
export const demoAPI = {
  getProject: async () => {
    const response = await apiClient.get('/api/demo/project');
    return response.data;
  },
};

/**
 * Authentication APIs
 */
export const authAPI = {
  login: async (email, password) => {
    const response = await apiClient.post('/api/auth/login', {
      email,
      password,
      // THIS APP CAN SHOW A COMPANY PICKER. One email may hold an account in
      // several companies; when the password opens more than one, the server
      // answers { choose_company, accounts } and NO token (see loginChoice.js).
      // An app without this flag gets a 409 asking the person to update.
      company_picker: true,
    });

    // Store token (API returns 'token' not 'access_token'). A picker answer
    // carries none, so nothing is stored until a company is chosen.
    if (response.data.token) {
      await setToken(response.data.token);
    }

    return response.data;
  },

  // The second half of a login with a company picker: the chosen account's
  // five-minute choice, exchanged for its session.
  chooseLoginCompany: async (choiceToken) => {
    const response = await apiClient.post('/api/auth/login/choose', {
      choice_token: choiceToken,
    });
    if (response.data.token) {
      await setToken(response.data.token);
    }
    return response.data;
  },

  // Self-serve signup. The backend forces new accounts to a pending state and
  // does not return a token, so callers register then call login() to sign in.
  register: async (payload) => {
    const response = await apiClient.post('/api/auth/register', payload);
    return response.data;
  },

  getMe: async () => {
    const response = await apiClient.get('/api/auth/me', { params: KNOWS_ENDED });
    return response.data;
  },

  logout: async () => {
    await clearAuth();
  },

  updateProfile: async (data) => {
    const response = await apiClient.put('/api/auth/profile', data);
    return response.data;
  },

  updatePassword: async (data) => {
    await AsyncStorage.setItem(PASSWORD_CHANGE_KEY, String(Date.now()));
    try {
      const response = await apiClient.put(PASSWORD_PATH, data);
      // Every session of this account has ended, this one included: go on with the new token.
      const fresh = refreshedTokenFrom(response);
      if (fresh && samePerson(fresh, await getToken())) await setToken(fresh, { renewed: true });
      return response.data;
    } finally {
      await AsyncStorage.removeItem(PASSWORD_CHANGE_KEY);
    }
  },

  // Apple 5.1.1(v). A REQUEST, not a deletion — see the server note. A CP
  // carries unsynced signed logbooks; revoke his token and the drain takes a
  // 401, which the client correctly reads as a server refusal and banners as
  // "your log was refused". The records survive but are stranded and
  // mislabelled. Drain first, delete second, and only a person can confirm the
  // drain finished.
  requestAccountDeletion: async () => {
    const response = await apiClient.post('/api/auth/me/deletion-request');
    return response.data;
  },

  withdrawAccountDeletion: async () => {
    const response = await apiClient.delete('/api/auth/me/deletion-request');
    return response.data;
  },
};

/**
 * Projects APIs
 */
/**
 * The commit the BACKEND is running. Pairs with the JS bundle identity in
 * settings so a stale-bundle device test cannot be mistaken for a missing
 * feature — which it was, once, for the Step 1 equipment/weather move.
 */
export const versionAPI = {
  get: async () => {
    const response = await apiClient.get('/api/version');
    return response.data;
  },
};

/**
 * THE TRADE VOCABULARY, fetched -- never carried.
 *
 * The list used to exist twice: DEFAULT_TRADES in server.py and
 * TRADE_SUGGESTIONS in app/project/[id]/trades.jsx, twenty identical strings
 * that validated nothing. The server owns it now and a test asserts there is
 * no second copy, so this call is the only way the client learns the list.
 *
 * `deprecated` comes back separately on purpose: those labels stay VALID on
 * rows that already carry them and must never be re-spelled, but they are not
 * offered for a new pick.
 */
export const tradesAPI = {
  getVocabulary: async () => {
    const response = await apiClient.get('/api/trades/vocabulary');
    const data = response.data || {};
    const vocab = Array.isArray(data.trades) ? data.trades : [];
    // The trades this company added (e.g. "add it" in a WhatsApp DM) are on
    // its list too: the server's vocabulary, then the company's own.
    const company = Array.isArray(data.company) ? data.company : [];
    return {
      trades: [...vocab, ...company.filter((t) => !vocab.includes(t))],
      company,
      deprecated: data.deprecated && typeof data.deprecated === 'object'
        ? data.deprecated : {},
    };
  },
};

export const projectsAPI = {
  getAll: async () => {
    const response = await apiClient.get('/api/projects');
    const data = response.data;
    return Array.isArray(data) ? data : (data.items || []);
  },

  getById: async (projectId) => {
    try {
      const response = await apiClient.get(`/api/projects/${projectId}`);
      return response.data;
    } catch (e) {
      // Refused or gone: the copy kept on this device goes too, so no screen falls back on it.
      if (isRefusal(e)) await dropCachedProject(projectId);
      throw e;
    }
  },

  // PR #15D — Compliance Risk forecast. Returns the
  // PredictionResponse shape from server.serialize_prediction_cache
  // _to_response: { prediction_available, horizons, anchored_baseline,
  // confidence, metadata }. Consumed by CompliancePanel.
  getPrediction: async (projectId) => {
    const response = await apiClient.get(
      `/api/projects/${projectId}/prediction`
    );
    return response.data;
  },

  // Phase 1 Week 11-12 PR-A — Defcon 3-tier urgency status. Returns
  // DefconStatusResponse: { tier, tier_color, primary_reason,
  // contributing_factors, last_evaluated_at, cohort_context }.
  // Consumed by CompliancePanel (DefconHeader) and the
  // /project/{id}/defcon detail screen.
  getDefconStatus: async (projectId) => {
    const response = await apiClient.get(
      `/api/projects/${projectId}/defcon-status`
    );
    return response.data;
  },

  // Phase 1 Week 13-19 PR-B — recent complaint buckets rollup.
  // Returns { buckets: [{bucket, n_complaints}, ...] } sorted by
  // count DESC for the project's last-90-day complaint distribution.
  // Feeds the Tactical Recommendations component which fans out into
  // per-bucket /api/causal-lift queries.
  getRecentComplaintBuckets: async (projectId) => {
    const response = await apiClient.get(
      `/api/projects/${projectId}/recent-complaint-buckets`
    );
    return response.data;
  },

  addNfcTag: async (projectId, tagData) => {
    const response = await apiClient.post(`/api/projects/${projectId}/nfc-tags`, tagData);
    return response.data;
  },

  getNfcTags: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/nfc-tags`);
    return response.data;
  },

  deleteNfcTag: async (projectId, tagId) => {
    const response = await apiClient.delete(`/api/projects/${projectId}/nfc-tags/${tagId}`);
    return response.data;
  },

  // The CP emergency path. A SEPARATE sub-resource from /nfc-tags above, not a
  // relaxed call to it: different caller, no id from the client (the server
  // mints it), and a row that comes back flagged provisional.
  bootstrapCheckinPoint: async (projectId, body = {}) => {
    const response = await apiClient.post(`/api/projects/${projectId}/checkin-points/bootstrap`, body);
    return response.data;
  },

  removeCheckinPoint: async (projectId, tagId) => {
    const response = await apiClient.delete(`/api/projects/${projectId}/checkin-points/${tagId}`);
    return response.data;
  },

  // Called ONLY after writeNfcTag has returned success. See the endpoint: the
  // safe order is chip first, flag second, and flipping this optimistically
  // produces the exact silent state the flag exists to prevent.
  markCheckinPointProgrammed: async (projectId, tagId) => {
    const response = await apiClient.post(`/api/projects/${projectId}/checkin-points/${tagId}/programmed`);
    return response.data;
  },

  create: async (projectData) => {
    const response = await apiClient.post('/api/projects', projectData);
    return response.data;
  },

  update: async (projectId, projectData) => {
    const response = await apiClient.put(`/api/projects/${projectId}`, projectData);
    return response.data;
  },

  // A CORRECTED ADDRESS (backend lib/project_address.py): what the city has for it, nothing saved; then the save, with what was shown
  lookUpAddress: async (projectId, address) => {
    const response = await apiClient.post(`/api/projects/${projectId}/address/look-up`, { address }, { timeout: 30000 });
    return response.data;
  },
  // `asTyped`: the city answered with another place, and the person keeps their own words
  saveAddress: async (projectId, address, seen, asTyped = false) => {
    const response = await apiClient.put(`/api/projects/${projectId}/address`, { address, seen, as_typed: asTyped }, { timeout: 60000 });
    return response.data;
  },
  // { drawings, project, may_edit }: the drawings clearly print another address; else both null
  drawingsAddress: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/plan-address`);
    return response.data;
  },
  // both addresses are one building (a corner): the line goes, the address stays
  sameBuilding: async (projectId, { drawings, project }) => {
    const response = await apiClient.put(`/api/projects/${projectId}/plan-address/same`, { drawings, project });
    return response.data;
  },

  updateReportSettings: async (projectId, settingsData) => {
    const response = await apiClient.put(`/api/projects/${projectId}/report-settings`, settingsData);
    return response.data;
  },

  // TIER 1 — mark for deletion (admin or owner). Nothing is removed: the
  // project is flagged, hidden from admin surfaces, and its NFC tags are
  // deactivated. Only the owner can purge it afterwards.
  delete: async (projectId) => {
    const response = await apiClient.delete(`/api/projects/${projectId}`);
    return response.data;
  },

  // Owner-ONLY: projects an admin has marked for deletion, awaiting purge.
  pendingDeletion: async () => {
    const response = await apiClient.get('/api/projects/pending-deletion');
    return response.data;
  },

  // TIER 2 — owner-ONLY irreversible purge. Removes the project and every
  // document, storage object and config key it owns.
  hardDelete: async (projectId) => {
    const response = await apiClient.delete(
      `/api/projects/${projectId}/hard-delete`,
    );
    return response.data;
  },

  getRequiredLogbooks: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/required-logbooks`);
    return response.data;
  },

  /**
   * Which levels this building has, READ OFF ITS OWN INDEXED SHEETS.
   *
   * A SUGGESTION AND A GET. Nothing is written by asking: the admin reads the
   * proposal beside the sheet numbers it came from and presses Save on the
   * form, which goes through the ordinary project update. The server answers
   * with `levels` (each naming the sheets it was found on), `patch` (the
   * fields an Apply would set), `unmapped` (strings the table did not
   * understand, verbatim) and `title_gaps` (indexed pages with no sheet title
   * at all, which is what bounds how complete the answer can be).
   */
  getSuggestedLevels: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/suggested-levels`);
    return response.data;
  },
};

/**
 * Phase 1 Week 13-19 PR-A + PR-B — causal lift readout.
 * Returns the top recommendations from the causal_lift_matrix
 * collection, filtered by complaint_bucket + window_days. By default
 * the backend filters to lift_ratio >= 1.5 AND confidence ∈
 * {HIGH, MEDIUM}; pass { includeAll: true } to bypass.
 */
export const causalLiftAPI = {
  getByBucket: async (bucket, { windowDays = 90, includeAll = false, limit = 50 } = {}) => {
    const params = {
      complaint_bucket: bucket,
      window_days: windowDays,
      limit,
    };
    if (includeAll) params.include_all = true;
    const response = await apiClient.get('/api/causal-lift', { params });
    return response.data;
  },
};

/**
 * Workers APIs
 */
export const workersAPI = {
  // Their voice notes' language: { language: 'auto'|'en'|'es'|'yi', has_phone }.
  getVoiceLanguage: async (workerId) => (await apiClient.get(
    `/api/workers/${encodeURIComponent(workerId)}/voice-language`)).data,
  setVoiceLanguage: async (workerId, language) => (await apiClient.put(
    `/api/workers/${encodeURIComponent(workerId)}/voice-language`, { language })).data,

  getAll: async () => {
    const response = await apiClient.get('/api/workers');
    const data = response.data;
    return Array.isArray(data) ? data : (data.items || []);
},

  getById: async (workerId) => {
    const response = await apiClient.get(`/api/workers/${workerId}`);
    return response.data;
  },

  create: async (workerData) => {
    const response = await apiClient.post('/api/workers', workerData);
    return response.data;
  },

  getOshaCard: async (workerId) => {
    const response = await apiClient.get(`/api/workers/${workerId}/osha-card`);
    return response.data;
  },

  update: async (workerId, workerData) => {
    const response = await apiClient.put(`/api/workers/${workerId}`, workerData);
    return response.data;
  },

  delete: async (workerId) => {
    const response = await apiClient.delete(`/api/workers/${workerId}`);
    return response.data;
  },
};

/**
 * Check-ins APIs
 */
export const checkinsAPI = {
  getAll: async () => {
    const response = await apiClient.get('/api/checkins');
    const data = response.data;
    return Array.isArray(data) ? data : (data.items || []);
  },

  getByDate: async (date) => {
    // Use the New York calendar date, not the UTC one — toISOString() rolls to
    // the next day for any evening EDT time (e.g. 8:30pm EDT = 00:30 UTC), which
    // asked the backend for the wrong day's check-ins. en-CA formats as YYYY-MM-DD.
    const dateStr = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York' }).format(date);
    const response = await apiClient.get(`/api/checkins?date=${dateStr}`);
    // /api/checkins is paginated: {items,total,limit,skip,has_more}. Unwrap so
    // callers get the array they Array.isArray-guard on (projectsAPI.getAll
    // pattern). Tolerates a bare array if the endpoint is ever de-paginated.
    const data = response.data;
    return Array.isArray(data) ? data : (data?.items ?? []);
  },

  getTodayByProject: async (projectId) => {
    const response = await apiClient.get(`/api/checkins/project/${projectId}/today`);
    return response.data;
  },

  getActiveByProject: async (projectId) => {
    const response = await apiClient.get(`/api/checkins/project/${projectId}/active`);
    return response.data;
  },

  checkIn: async (checkinData) => {
    const response = await apiClient.post('/api/checkins', checkinData);
    return response.data;
  },

  checkOut: async (checkinId) => {
    const response = await apiClient.post(`/api/checkins/${checkinId}/checkout`);
    return response.data;
  },

  // GET /api/checkins/project/{id}/flagged — check-ins needing a decision:
  // unreviewed expired-SST, or arrived with no trade assigned. Company-scoped
  // server-side (unlike the other project-checkins endpoints).
  getFlagged: async (projectId) => {
    const response = await apiClient.get(
      `/api/checkins/project/${projectId}/flagged`,
    );
    return response.data;
  },

  // POST /api/checkins/{id}/assign-trade — assign a trade/company to a
  // check-in that arrived without one and clear needs_trade_assignment.
  // The pair must exist on the project's roster; attribution is server-derived.
  assignTrade: async (checkinId, trade, company) => {
    const response = await apiClient.post(
      `/api/checkins/${checkinId}/assign-trade`,
      { trade, company },
    );
    return response.data;
  },

  // POST /api/checkins/{id}/review — record an admin/CP decision on a flagged
  // (e.g. expired-SST) check-in. decision: "approved" | "sent_home".
  // Attribution (reviewed_by) is derived server-side from the auth token —
  // it is never sent by the client.
  review: async (checkinId, decision) => {
    const response = await apiClient.post(
      `/api/checkins/${checkinId}/review`,
      { decision },
    );
    return response.data;
  },
};

/**
 * Daily Logs APIs
 */
export const dailyLogsAPI = {
  getAll: async () => {
    const response = await apiClient.get('/api/daily-logs');
    return response.data;
  },

  getById: async (logId) => {
    const response = await apiClient.get(`/api/daily-logs/${logId}`);
    return response.data;
  },

  getByProject: async (projectId) => {
    const response = await apiClient.get(`/api/daily-logs/project/${projectId}`);
    // Paginated wrapper {items,...} → array (projectsAPI.getAll pattern), so
    // the site daily-log "Previous" list and Today-log lookup stop collapsing
    // to [] under Array.isArray. Bare array tolerated for future de-pagination.
    const data = response.data;
    return Array.isArray(data) ? data : (data?.items ?? []);
  },

  getByProjectAndDate: async (projectId, date) => {
    const response = await apiClient.get(`/api/daily-logs/project/${projectId}/date/${date}`);
    return response.data;
  },

  create: async (logData) => {
    const response = await apiClient.post('/api/daily-logs', logData);
    return response.data;
  },

  update: async (logId, updateData) => {
    const response = await apiClient.put(`/api/daily-logs/${logId}`, updateData);
    return response.data;
  },

  getPdf: async (logId) => {
    const response = await apiClient.get(`/api/daily-logs/${logId}/pdf`, {
      responseType: 'blob',
    });
    return response.data;
  },
};

/**
 * Paginated fetch helper — handles both old (array) and new ({items, total}) response shapes.
 */
export const fetchPaginated = async (url, params = {}) => {
  const response = await apiClient.get(url, {
    params: { limit: 50, skip: 0, ...params },
  });
  if (Array.isArray(response.data)) {
    return { items: response.data, total: response.data.length, has_more: false };
  }
  return response.data;
};

/**
 * Load ALL records across pages (for exports/reports only — not UI lists).
 */
export const fetchAll = async (url, params = {}, maxPages = 20) => {
  const all = [];
  let skip = 0;
  const limit = 200;
  for (let page = 0; page < maxPages; page++) {
    const result = await fetchPaginated(url, { ...params, limit, skip });
    all.push(...result.items);
    if (!result.has_more) break;
    skip += limit;
  }
  return all;
};
/**
 * Dropbox APIs
 */
export const dropboxAPI = {
  getStatus: async () => {
    const response = await apiClient.get('/api/dropbox/status');
    return response.data;
  },

  getAuthUrl: async () => {
    const response = await apiClient.get('/api/dropbox/auth-url');
    return response.data;
  },

  completeAuth: async (code) => {
    const response = await apiClient.post('/api/dropbox/complete-auth', { code });
    return response.data;
  },

  disconnect: async () => {
    const response = await apiClient.delete('/api/dropbox/disconnect');
    return response.data;
  },

  linkToProject: async (projectId, folderPath) => {
    const response = await apiClient.post(`/api/projects/${projectId}/link-dropbox`, {
      folder_path: folderPath,
    });
    return response.data;
  },

  getProjectFiles: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/dropbox-files`);
    return response.data;
  },

  getFolders: async (path = '') => {
    const response = await apiClient.get('/api/dropbox/folders', {
      params: { path },
    });
    return response.data;
  },

  // Site-device visibility config: which subfolders of the linked
  // project folder the kiosk role is allowed to see. Empty list = kiosk
  // sees nothing. Admins/CPs always see everything.
  getSiteDeviceSubfolders: async (projectId) => {
    const response = await apiClient.get(
      `/api/projects/${projectId}/dropbox-subfolders`
    );
    return response.data;
  },

  // The files in ONE site-device folder, each with `hidden` (true = the gate
  // tablet does not show it). Admin only.
  getSiteDeviceFolderFiles: async (projectId, folder) => {
    const response = await apiClient.get(
      `/api/projects/${projectId}/site-device-files`,
      { params: { folder } }
    );
    return response.data;
  },

  // Replace which files in ONE folder the gate tablet hides. Other folders'
  // choices are untouched.
  setSiteDeviceHiddenFiles: async (projectId, folder, hidden) => {
    const response = await apiClient.put(
      `/api/projects/${projectId}/site-device-files`,
      { folder, hidden }
    );
    return response.data;
  },

  setSiteDeviceSubfolders: async (projectId, subfolders) => {
    const response = await apiClient.put(
      `/api/projects/${projectId}/site-device-subfolders`,
      { subfolders }
    );
    return response.data;
  },

  syncProject: async (projectId) => {
    // MOSTLY fire-and-forget, but not entirely: before scheduling the R2 copy
    // it does one INLINE recursive `files/list_folder` against Dropbox purely
    // to return the file count. A big folder takes 12-20s, and the user is
    // watching a Sync button he pressed on purpose.
    const response = await apiClient.post(
      `/api/projects/${projectId}/sync-dropbox`,
      undefined,
      { timeout: 60000 },
    );
    return response.data;
  },

  getFileUrl: async (projectId, filePath) => {
    const response = await apiClient.get(`/api/projects/${projectId}/dropbox-file-url`, {
      params: { file_path: filePath },
    });
    return response.data;
  },

  // A 15-minute link to one stored file, signed for this account. The bearer
  // token rides in the header of THIS request only; the link it returns
  // carries no token. `{ url }` is absolute, joined to the API base the app
  // already talks to.
  signedUrl: async (fileId) => {
    const response = await apiClient.get(`/api/files/${encodeURIComponent(fileId)}/signed-url`);
    const data = response.data || {};
    return { ...data, url: data.path ? `${API_BASE_URL}${data.path}` : data.url };
  },

  // `onSent(bytes, again)`: how much of it has gone out, while it goes; again: the line dropped and it is sent anew.
  uploadFile: async (projectId, formData, file, onSent) => {
    // Web:   axios auto-sets `multipart/form-data; boundary=...` when the body
    //        is a browser FormData, BUT only if the header is absent. Our default
    //        `Content-Type: application/json` would otherwise stick, so we pass
    //        `undefined` to force axios to drop it and let the browser fill it in.
    // Native: React Native's XHR will auto-set the multipart header if we pass
    //         `multipart/form-data` with no boundary. We also need to disable
    //         axios's transformRequest (which would otherwise JSON-stringify our
    //         FormData) by passing the body through as-is.
    const isWeb = typeof window !== 'undefined' && !!window.document;
    const headers = isWeb
      ? { 'Content-Type': undefined }
      : { 'Content-Type': 'multipart/form-data' };
    // The same file tried again is the same upload (src/utils/uploadIdentity).
    formData.append('upload_id', uploadIdFor(projectId, file));
    const sender = require('./uploadSender');         // the phone's own modules: only where a file is sent
    const post = async (more) => await apiClient.post(`/api/projects/${projectId}/upload-file`, formData, {
      timeout: uploadTimeoutMs(file && file.size),
      headers,
      transformRequest: (data) => data,
      ...more,
    });
    const done = sender.stayWhileSending();
    let response;
    try {
      if (isWeb) {
        response = await post(onSent ? { onUploadProgress: (e) => onSent(Number(e && e.loaded) || 0) } : {});
      } else {
        const requestId = newRequestId();             // sent again it is the same request
        const adapter = sender.whenLeaving ? { adapter: sender.sentBySystem(apiClient.defaults.adapter) } : {};
        response = await sender.sendUntilThere((more) => post({ requestId, ...adapter, ...more }),
          { uri: file.uri, size: file.size, wait: uploadTimeoutMs(file.size), onSent });
      }
    } catch (e) {
      throw uploadTimeoutError(e);
    } finally {
      done();
    }
    uploadDone(projectId, file);
    return response.data;
  },

  deleteFile: async (projectId, fileId) => {
    // Hard-delete: removes R2 object + Mongo row. Owner/admin only.
    const response = await apiClient.delete(`/api/projects/${projectId}/files/${fileId}`);
    return response.data;
  },
};

/**
 * Admin User Management APIs
 */
export const adminUsersAPI = {
  // Their voice notes' language: { language: 'auto'|'en'|'es'|'yi', has_phone }.
  getVoiceLanguage: async (userId) => (await apiClient.get(
    `/api/admin/users/${encodeURIComponent(userId)}/voice-language`)).data,
  setVoiceLanguage: async (userId, language) => (await apiClient.put(
    `/api/admin/users/${encodeURIComponent(userId)}/voice-language`, { language })).data,

  // `includeAllRoles` WIDENS WHICH ROLES, NEVER WHICH COMPANY. The server
  // scopes every caller to his own company regardless; this only opts out of
  // the ADMIN_MANAGED_ROLES row filter, and only for a caller that asks.
  //
  // WHY IT IS NOT THE DEFAULT. User Management is a MANAGEMENT surface and
  // keeps the ruling: a company admin does not administer other admins.
  // Defaulting this to true would quietly undo that ruling for every caller.
  //
  // NOBODY OPTS IN ANY MORE, AND THE SENTENCE ABOVE USED TO NAME WHO DID.
  // app/admin/superintendent.jsx was the one caller that passed
  // `includeAllRoles: true` -- it was a PICKER and it linked the construction
  // superintendent of a job, who may himself be an admin, so the role filter
  // would have hidden the one man it existed to link. That screen was deleted
  // on the operator's ruling of 2026-10-08, so the two live callers
  // (admin/users.jsx, admin/checklists/index.jsx) both take the filtered list
  // and the option has no caller.
  //
  // THE OPTION STAYS. `include_all_roles` is the server's parameter, not this
  // wrapper's invention, and the next surface that has to show an admin among
  // the people it lists needs it -- promoting a CP into a superintendent is
  // exactly that shape. Dropping it here would hide a server capability behind
  // a client that no longer mentions it.
  getAll: async ({ includeAllRoles = false } = {}) => {
    const response = await apiClient.get(
      `/api/admin/users${includeAllRoles ? '?include_all_roles=true' : ''}`);
    const data = response.data;
    return Array.isArray(data) ? data : (data.items || []);
  },

  getById: async (userId) => {
    const response = await apiClient.get(`/api/admin/users/${userId}`);
    return response.data;
  },

  create: async (userData) => {
    const response = await apiClient.post('/api/admin/users', userData);
    return response.data;
  },

  update: async (userId, userData) => {
    const response = await apiClient.put(`/api/admin/users/${userId}`, userData);
    return response.data;
  },

  // "Gets chase escalation DMs" (an admin or a PM); admins only, audited.
  setChaseEscalation: async (userId, on) => {
    const response = await apiClient.put(
      `/api/admin/users/${encodeURIComponent(userId)}/chase-escalation`, { on: !!on });
    return response.data;
  },

  delete: async (userId) => {
    const response = await apiClient.delete(`/api/admin/users/${userId}`);
    return response.data;
  },

  // ── A SUPERINTENDENT'S CS REGISTRATIONS ───────────────────────────────
  //
  // THE LICENCE IS NOT SENT. `setCsRegistrations` carries project ids and
  // nothing else; the server reads the DOB number off the user record. That is
  // the whole point of moving this off the old superintendent tab, where the
  // number was retyped for every project with nothing reconciling the copies.
  //
  // `getCsRegistrations` MUST BE CALLED BEFORE THE SELECTION IS SHOWN. The
  // multi-select is seeded from `registered_project_ids`; seeding it from
  // anything the client already has -- `assigned_projects`, say -- would make
  // the first save write a guess, and a wrong guess in the de-select direction
  // soft-deletes a live statutory registration.
  getCsRegistrations: async (userId) => {
    const response = await apiClient.get(`/api/admin/users/${userId}/cs-registrations`);
    return response.data;
  },

  setCsRegistrations: async (userId, projectIds) => {
    const response = await apiClient.put(`/api/admin/users/${userId}/cs-registrations`, {
      project_ids: projectIds,
    });
    return response.data;
  },

  assignProjects: async (userId, projectIds) => {
    const response = await apiClient.post(`/api/admin/users/${userId}/assign-projects`, {
      project_ids: projectIds,
    });
    return response.data;
  },
};

/**
 * Owner Portal APIs
 */
export const ownerAPI = {
  getAdmins: async () => {
    const response = await apiClient.get('/api/owner/admins');
    const data = response.data;
    return Array.isArray(data) ? data : (data.items || []);
  },

  createAdmin: async (adminData) => {
    const response = await apiClient.post('/api/owner/admins', adminData);
    return response.data;
  },

  updateAdmin: async (adminId, adminData) => {
    const response = await apiClient.put(`/api/owner/admins/${adminId}`, adminData);
    return response.data;
  },

  deleteAdmin: async (adminId) => {
    const response = await apiClient.delete(`/api/owner/admins/${adminId}`);
    return response.data;
  },

  // ── Owner portal: one test @mention in a linked WhatsApp group (a live
  // check that mentions notify). Platform operator only.
  mentionTestGroups: async () => (await apiClient.get('/api/owner/whatsapp/mention-test')).data,
  mentionTestPeople: async (groupKey) => (await apiClient.get(
    `/api/owner/whatsapp/mention-test/${encodeURIComponent(groupKey)}/people`)).data,
  sendMentionTest: async (groupKey, personKey) => (await apiClient.post(
    '/api/owner/whatsapp/mention-test', { group_key: groupKey, person_key: personKey })).data,

  // ── Owner portal: company users and Deleted items. Platform operator
  // only; every route answers 404 to anyone else.
  companyUsers: async (companyId) => {
    const r = await apiClient.get(`/api/owner/companies/${companyId}/users`);
    return r.data;
  },
  addCompanyAdmin: async (companyId, body) => {
    const r = await apiClient.post(`/api/owner/companies/${companyId}/admins`, body);
    return r.data;
  },
  changeUserRole: async (companyId, userId, role) => {
    const r = await apiClient.patch(
      `/api/owner/companies/${companyId}/users/${userId}/role`, { role });
    return r.data;
  },
  removeCompanyUser: async (companyId, userId) => {
    const r = await apiClient.delete(`/api/owner/companies/${companyId}/users/${userId}`);
    return r.data;
  },
  deletedItems: async () => {
    const r = await apiClient.get('/api/owner/deleted');
    return r.data;
  },
  restoreDeleted: async (kind, id) => {
    const r = await apiClient.post(`/api/owner/deleted/${kind}/${id}/restore`);
    return r.data;
  },
  previewHardDelete: async (kind, id) => {
    const r = await apiClient.get(`/api/owner/deleted/${kind}/${id}/preview`);
    return r.data;
  },

  // ── Owner portal: the review queue (L6.4). Operator only, 404 otherwise.
  reviewQueue: async (params) => {
    const r = await apiClient.get('/api/owner/review-queue', { params });
    return r.data;
  },
  reviewItem: async (id) => {
    const r = await apiClient.get(`/api/owner/review-queue/${encodeURIComponent(id)}`);
    return r.data;
  },
  reviewDecide: async (id, body) => {
    const r = await apiClient.post(
      `/api/owner/review-queue/${encodeURIComponent(id)}/decide`,
      body);
    return r.data;
  },

  // ── Owner portal: the answer log and "Mark wrong" corrections.
  answers: async (params) => {
    const r = await apiClient.get('/api/owner/answers', { params });
    return r.data;
  },
  answer: async (id) => {
    const r = await apiClient.get(`/api/owner/answers/${encodeURIComponent(id)}`);
    return r.data;
  },
  answerCorrect: async (id, body) => {
    const r = await apiClient.post(
      `/api/owner/answers/${encodeURIComponent(id)}/corrections`, body);
    return r.data;
  },
};

/**
 * Checklists APIs
 */
export const checklistsAPI = {
  getAll: async () => {
    const response = await apiClient.get('/api/admin/checklists');
    return response.data;
  },

  create: async (data) => {
    const response = await apiClient.post('/api/admin/checklists', data);
    return response.data;
  },

  getById: async (id) => {
    const response = await apiClient.get(`/api/admin/checklists/${id}`);
    return response.data;
  },

  update: async (id, data) => {
    const response = await apiClient.put(`/api/admin/checklists/${id}`, data);
    return response.data;
  },

  delete: async (id) => {
    const response = await apiClient.delete(`/api/admin/checklists/${id}`);
    return response.data;
  },

  assign: async (checklistId, data) => {
    const response = await apiClient.post(`/api/admin/checklists/${checklistId}/assign`, data);
    return response.data;
  },

  getAssignments: async (checklistId) => {
    const response = await apiClient.get(`/api/admin/checklists/${checklistId}/assignments`);
    return response.data;
  },

  getByProject: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/checklists`);
    return response.data;
  },

  getAssigned: async () => {
    const response = await apiClient.get('/api/checklists/assigned');
    return response.data;
  },

  getAssignmentDetails: async (assignmentId) => {
    const response = await apiClient.get(`/api/checklists/assignments/${assignmentId}`);
    return response.data;
  },

  updateCompletion: async (assignmentId, data) => {
    const response = await apiClient.put(`/api/checklists/assignments/${assignmentId}/complete`, data);
    return response.data;
  },
};

/**
 * Logbook Type Registry
 */
export const logbookActivationAPI = {
  /**
   * Switch a conditional logbook on or off for a project.
   *
   * The SERVER decides who may: the registry declares `activated_by` per type
   * and the endpoint enforces it, so hiding a control on the client is a
   * courtesy and never the guard. A CP who reaches the hot-work switch some
   * other way still gets a 403.
   *
   * `scope` names WHICH fact is being set, and the server owns both answers:
   *
   *   'standing'  the project condition — a scaffold is up, the site holds a
   *               hot-work permit. Persistent. The default, and the only scope
   *               most types have.
   *   'day'       hot work is happening TODAY. One dated row, and the server
   *               takes the date from its own clock rather than from here — a
   *               date in this payload could declare a day whose log can no
   *               longer be filed.
   *
   * THE PERMIT GATE IS ALSO THE SERVER'S. A 'day' request on a project with no
   * standing hot-work permit comes back 400 HOT_WORK_DAY_REQUIRES_PERMIT, and
   * that refusal is the rule — the greyed control on the screen is the
   * courtesy, exactly as above.
   */
  set: async (projectId, logType, active, scope) => {
    const response = await apiClient.put(
      `/api/logbooks/project/${projectId}/activation`,
      { log_type: logType, active, ...(scope ? { scope } : {}) },
    );
    return response.data;
  },
};

export const logbookTypesAPI = {
  getAll: async () => {
    const response = await apiClient.get('/api/logbook-types');
    return response.data;
  },
};

/**
 * Safety Staff APIs
 */
export const safetyStaffAPI = {
  getByProject: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/safety-staff`);
    return response.data;
  },

  create: async (projectId, data) => {
    const response = await apiClient.post(`/api/projects/${projectId}/safety-staff`, data);
    return response.data;
  },

  update: async (staffId, data) => {
    const response = await apiClient.put(`/api/safety-staff/${staffId}`, data);
    return response.data;
  },

  delete: async (staffId) => {
    const response = await apiClient.delete(`/api/safety-staff/${staffId}`);
    return response.data;
  },
};

export const logbooksAPI = {
  getByProject: async (projectId, logType = null, date = null) => {
    const params = {};
    if (logType) params.log_type = logType;
    if (date) params.date = date;
    const response = await apiClient.get(`/api/logbooks/project/${projectId}`, { params });
    // Paginated wrapper {items,...} → array (projectsAPI.getAll pattern). This
    // is the load-bearing one: the logbook editors Array.isArray-guard this to
    // compute `existing`; the raw wrapper made existing=null, so they reopened
    // blank and re-entered the create path, upsert-$set overwriting the day's
    // record (a real toolbox_talk was overwritten 2026-07-29, no audit trail).
    const data = response.data;
    return Array.isArray(data) ? data : (data?.items ?? []);
  },

  // THE CP HOME'S READ: which logs exist today and whether each is filed, with
  // no content. The whole records carry every photo and signature of the day,
  // megabytes for a screen that prints "Filed" or "Draft". A server older than
  // this app ignores `view` and answers with the whole records, which the
  // screen reads the same way.
  getDayStatus: async (projectId, date) => {
    const response = await apiClient.get(`/api/logbooks/project/${projectId}`, {
      // The most the server gives: each new man's orientation is a record of its
      // own, so a busy day passes the usual 50 and the rest went missing.
      params: { date, view: 'index', limit: 500 },
    });
    const data = response.data;
    return Array.isArray(data) ? data : (data?.items ?? []);
  },

  // A per-worker log (the orientation) holds one row per man and outgrows the
  // server's default page of 50 on a real job. Same read, the server's max page.
  // `view: 'text'` leaves out each man's signature picture (~42 KB, which this
  // list never draws) and says `worker_signature_deferred` in its place. SAVING
  // SUCH A ROW IS SAFE: the server puts the picture back (_restore_light_copy).
  getAllByProject: async (projectId, logType) => {
    const response = await apiClient.get(`/api/logbooks/project/${projectId}`, {
      params: { log_type: logType, limit: 500, view: 'text' },
    });
    const data = response.data;
    return Array.isArray(data) ? data : (data?.items ?? []);
  },

  // `light` leaves the pictures out of the record. Only for a screen that draws
  // its photos from their own address and never saves what it read.
  getById: async (logbookId, { light = false } = {}) => {
    const response = await apiClient.get(`/api/logbooks/${logbookId}`,
      light ? { params: { view: 'text' } } : undefined);
    return response.data;
  },

  // ⚠️ THE BODY CARRIES THE ACTIVITY PHOTOS AS BASE64 — several MB, pushed up
  // jobsite LTE. The server work is fast (enhancement is a background task);
  // what takes the time is the UPLOAD. A false timeout here is the worst kind
  // in this app: the super re-submits and the day's record is written twice.
  create: async (data) => {
    const response = await apiClient.post('/api/logbooks', data, { timeout: 90000 });
    return response.data;
  },

  update: async (logbookId, data) => {
    // Same payload shape — an amendment carries its photos too.
    const response = await apiClient.put(`/api/logbooks/${logbookId}`, data, { timeout: 90000 });
    return response.data;
  },

  delete: async (logbookId) => {
    const response = await apiClient.delete(`/api/logbooks/${logbookId}`);
    return response.data;
  },

  // Tier 1 (1): end-of-day FINALIZATION — locks the log immutable (423 on edit after).
  finalize: async (logbookId) => {
    const response = await apiClient.post(`/api/logbooks/${logbookId}/finalize`);
    return response.data;
  },

  // Tier 1 (1): create a linked AMENDMENT of a finalized log. reason is required;
  // optional data seeds the editable child (else it copies the original's data).
  amend: async (logbookId, reason, data = undefined) => {
    const response = await apiClient.post(`/api/logbooks/${logbookId}/amend`, { reason, data });
    return response.data;
  },

  // Take back an UNSIGNED amendment. A STATE, NOT A DELETE — the document
  // survives and nothing is destroyed; it simply stops being an open
  // correction, so it leaves the compliance card and stops blocking the next
  // amend. `reason` is optional (the amendment's own reason is still on the
  // record saying what was attempted). The server refuses a FILED amendment
  // (423 WITHDRAW_FILED_AMENDMENT) and an original that is not an amendment at
  // all (400 WITHDRAW_NOT_AN_AMENDMENT); a second call is a 200 no-op that
  // leaves the first withdrawal's attested author and timestamp alone.
  //
  // A SIGNATURE IS REQUIRED, and it is the SECOND positional argument
  // deliberately. It used to be `withdraw(id, reason)`; putting the signature
  // after the optional reason would let a caller updated by eye pass a reason
  // where the ink belongs and get a 400 it could not read. The server refuses
  // an inkless call with 400 WITHDRAW_SIGNATURE_REQUIRED, and judges the mark
  // with the same `_has_signature_ink` the app's other signature gates use —
  // an empty object is not a signature.
  withdraw: async (logbookId, signature, reason = undefined) => {
    const response = await apiClient.post(
      `/api/logbooks/${logbookId}/withdraw`, { reason, signature });
    return response.data;
  },

  // Workers who checked in after today's Daily Jobsite Log was signed. The
  // server opens the correction (with the reason filled in) if one is not
  // already open; the CP reviews and signs it.
  syncLateArrivals: async (projectId) => {
    const response = await apiClient.post(
      `/api/logbooks/project/${projectId}/daily-jobsite/late-arrivals`, {},
    );
    return response.data;
  },

  getNotifications: async (projectId) => {
    const response = await apiClient.get(`/api/logbooks/project/${projectId}/notifications`);
    return response.data;
  },

  getScaffoldInfo: async (projectId) => {
    const response = await apiClient.get(`/api/logbooks/project/${projectId}/scaffold-info`);
    return response.data;
  },

  saveScaffoldInfo: async (projectId, data) => {
    const response = await apiClient.put(`/api/logbooks/project/${projectId}/scaffold-info`, data);
    return response.data;
  },

  getSubmitted: async (projectId) => {
    const response = await apiClient.get(`/api/logbooks/project/${projectId}/submitted`);
    return response.data;
  },

  getPdf: async (logbookId) => {
    // Real WeasyPrint, but text-only (this template emits no <img>), so 0.5-3s
    // once warm. The first render after a deploy pays the font-cache warmup,
    // which is what the margin over the default is for.
    const response = await apiClient.get(`/api/reports/logbook/${logbookId}/pdf`, {
      responseType: 'blob',
      timeout: 60000,
    });
    return response.data;
  },

  // `marks: false` leaves out each man's signature picture. Only the pre-shift
  // sheet puts it on its form, so only that screen asks with it.
  getCheckinsForDate: async (projectId, date = null, { marks = true } = {}) => {
    const params = date ? { date } : {};
    if (!marks) params.signatures = 0;
    const response = await apiClient.get(`/api/logbooks/project/${projectId}/checkins-today`, { params });
    return response.data;
  },

  /**
   * The same roster as getCheckinsForDate, but WITH the integrity report the
   * bare list cannot carry:
   *
   *   {workers, partial, degraded_passes, truncated_passes, collapsed}
   *
   * The endpoint runs three passes and each swallows its own failure, so a
   * bare list cannot distinguish "nobody else was on site" from "a query
   * failed and those men are missing". The daily jobsite stepper builds a
   * SIGNED record off this, so it asks for the envelope and says so on screen
   * when `partial` is true rather than rendering a short roster as complete.
   *
   * `collapsed` counts men dropped by the (name, company) dedupe guard —
   * normally a duplicate of the same worker, but indistinguishable from a
   * second man who shares a name at one sub, because the gate and legacy id
   * spaces have no join key.
   *
   * Returns a normalized envelope even on a malformed response, so a caller
   * never has to guess whether it got the list or the wrapper.
   */
  getCheckinsRoster: async (projectId, date = null) => {
    // No signature pictures: the daily log counts men and never draws one.
    const params = { envelope: 1, signatures: 0 };
    if (date) params.date = date;
    const response = await apiClient.get(
      `/api/logbooks/project/${projectId}/checkins-today`, { params },
    );
    const d = response.data;
    if (Array.isArray(d)) {
      // An older server that does not know the flag. Unknown is NOT clean:
      // report it as partial so the CP is never told a roster is complete on
      // the word of something that cannot make that claim.
      return {
        workers: d, partial: true, degraded_passes: [], truncated_passes: [],
        collapsed: 0, envelope_unsupported: true,
      };
    }
    return {
      workers: Array.isArray(d?.workers) ? d.workers : [],
      partial: d?.partial !== false,
      degraded_passes: d?.degraded_passes || [],
      truncated_passes: d?.truncated_passes || [],
      collapsed: Number(d?.collapsed) || 0,
      envelope_unsupported: false,
    };
  },

  /**
   * Ranked activity chips for one project-day.
   * GET /api/projects/{id}/activity-chips — RANKING ONLY. The server never
   * pre-selects (ActivityChip.selected is Literal[False], so a selected chip is
   * unconstructible) and "Other" is always the last chip. `date` is the day
   * being logged; priors are read from the most recent daily_jobsite log
   * STRICTLY BEFORE it.
   */
  getActivityChips: async (projectId, date = null, trade = null, opts = {}) => {
    const params = {};
    if (date) params.date = date;
    // The CREW's roster trade. Without it the whole catalogue comes back, as
    // before. With it the suggested and catalog bands narrow to that trade —
    // an electrical crew was being offered drywall because the ranking keyed
    // off the PROJECT's prior day and nothing else.
    if (trade) params.trade = trade;
    // The crew's COMPANY: its other rostered trades on this project join the
    // catalog band after the crew's own (one company frames, hangs sheetrock,
    // tapes and paints). `catalog` adds every catalog trade's work for the
    // card's "More work" picker.
    if (opts && opts.company) params.company = opts.company;
    if (opts && opts.catalog) params.catalog = true;
    const response = await apiClient.get(
      `/api/projects/${projectId}/activity-chips`, { params },
    );
    return response.data;
  },

  /**
   * Per-company headcount for a project on a given date. Used by
   * Daily Jobsite Log — a headcount log, not a signature roster.
   * Returns [{sub_name, trade, worker_count_today}, ...].
   */
  getDailyHeadcount: async (projectId, date = null) => {
    const params = date ? { date } : {};
    const response = await apiClient.get(`/api/projects/${projectId}/daily-headcount`, { params });
    return response.data;
  },

  /**
   * URL an <Image> can point at for a SAVED logbook activity photo. `variant`
   * selects the derivative: 'enhanced' (long edge 1800) or 'thumb' (400); any
   * other value serves the untouched original. The endpoint falls back to the
   * original on ANY failure (enhancement pending/failed, R2 miss), so this URL
   * never yields a broken image. `bust` cache-busts when the enhance status
   * flips. Only valid once the logbook has an id.
   */
  getLogbookPhotoUrl: (logbookId, activityIndex, photoIndex, variant = 'enhanced', bust = '') => {
    if (!logbookId && logbookId !== 0) return null;
    const q = `?v=${encodeURIComponent(variant)}${bust ? `&t=${encodeURIComponent(bust)}` : ''}`;
    return `${API_BASE_URL}/api/reports/logbook-photo/${encodeURIComponent(logbookId)}/${activityIndex}/${photoIndex}${q}`;
  },
};

/**
 * Signature image helpers. Images come from an authenticated backend
 * proxy — /api/signatures/{signin_id} — which reads from R2 with
 * server-side credentials. The session token travels on the request
 * via apiClient's Authorization header. Never use presigned URLs for
 * signatures anywhere in the app.
 */
export const signaturesAPI = {
  /** Return the URL an <Image> / <img> component can point src/uri at. */
  getImageUrl: (signInId) => {
    if (!signInId) return null;
    return `${API_BASE_URL}/api/signatures/${encodeURIComponent(signInId)}`;
  },

  /**
   * Fetch the signature bytes directly (useful for PDF export pipelines
   * that embed the image rather than referencing it by URL). Returns
   * a Blob on web, a base64 string on native.
   */
  fetchImage: async (signInId) => {
    if (!signInId) return null;
    const response = await apiClient.get(`/api/signatures/${encodeURIComponent(signInId)}`, {
      responseType: 'blob',
    });
    return response.data;
  },
};

export const cpProfileAPI = {
  getProfile: async () => {
    const response = await apiClient.get('/api/cp/profile');
    return response.data;
  },

  updateProfile: async (data) => {
    const response = await apiClient.put('/api/cp/profile', data);
    return response.data;
  },
};

export const weatherAPI = {
  getCurrent: async (lat = null, lng = null, address = null) => {
    const params = {};
    if (lat) params.lat = lat;
    if (lng) params.lng = lng;
    if (address) params.address = address;
    const response = await apiClient.get('/api/weather', { params });
    return response.data;
  },
};

/**
 * Reports APIs (admin)
 */
export const reportsAPI = {
  getPreview: async (projectId, date) => {
    const response = await apiClient.get(`/api/reports/project/${projectId}/preview/${date}`);
    return response.data;
  },

  getFullReport: async (projectId, date) => {
    const response = await apiClient.get(`/api/reports/project/${projectId}/date/${date}`);
    return response.data;
  },

  getHistory: async (projectId, limit = 30, skip = 0) => {
    const response = await apiClient.get(`/api/reports/project/${projectId}/history`, {
      params: { limit, skip },
    });
    return response.data;
  },

  getLogs: async (projectId, date = null, logType = null) => {
    const params = {};
    if (date) params.date = date;
    if (logType) params.log_type = logType;
    const response = await apiClient.get(`/api/reports/project/${projectId}/logs`, { params });
    return response.data;
  },
};

export const dobAPI = {
  // MR.14 commit 3 — activity feed query supports the full filter set:
  //   severity, record_type, signal_kinds (array), severity_kind,
  //   date_range, unread_only, search, limit, skip, include_seed.
  getLogs: async (projectId, params = {}) => {
    const queryParts = [];
    if (params.severity) queryParts.push(`severity=${encodeURIComponent(params.severity)}`);
    if (params.record_type) queryParts.push(`record_type=${encodeURIComponent(params.record_type)}`);
    if (params.signal_kinds && params.signal_kinds.length) {
      queryParts.push(`signal_kinds=${encodeURIComponent(params.signal_kinds.join(','))}`);
    }
    if (params.severity_kind) queryParts.push(`severity_kind=${encodeURIComponent(params.severity_kind)}`);
    if (params.date_range) queryParts.push(`date_range=${encodeURIComponent(params.date_range)}`);
    if (params.unread_only) queryParts.push(`unread_only=true`);
    if (params.search) queryParts.push(`search=${encodeURIComponent(params.search)}`);
    if (typeof params.limit === 'number') queryParts.push(`limit=${params.limit}`);
    if (typeof params.skip === 'number') queryParts.push(`skip=${params.skip}`);
    if (params.include_seed) queryParts.push(`include_seed=true`);
    const queryString = queryParts.length > 0 ? `?${queryParts.join('&')}` : '';
    const response = await apiClient.get(`/api/projects/${projectId}/dob-logs${queryString}`);
    return response.data;
  },

  // Standing OPEN DOB exposure for one project, computed server-side by
  // STATUS deduped by raw_dob_id — NO detected_at window (so tile numbers
  // don't decay as the sync stamp ages). Returns
  // { by_project: { <pid>: { open_violations, open_complaints,
  //   permits_expiring, has_risk_score } }, totals: {...} }.
  getSummary: async (projectId) => {
    const response = await apiClient.get(
      `/api/projects/dob-summary?project_id=${encodeURIComponent(projectId)}`
    );
    return response.data;
  },

  // DOT holiday construction embargo (Nov 15 – Jan 2). Returns
  // { in_window, show, season: {year, start, end},
  //   missing_waiver: [{number, description, work_start, work_end}], unknown: [...] }.
  // `show` is true only inside Nov 1 – Jan 2 when an exposed permit is KNOWN
  // to lack the waiver (stipulation 410); unread stipulations never count.
  getDotEmbargo: async (projectId) => {
    const response = await apiClient.get(
      `/api/projects/${encodeURIComponent(projectId)}/dot/embargo`
    );
    return response.data;
  },

  // What was checked and when, per complaint source (backend
  // lib/complaint_watch.freshness). An empty Complaints list is "none found in
  // what was checked", never "none": NYC Open Data is a daily extract.
  getDobFreshness: async (projectId) => {
    const response = await apiClient.get(
      `/api/projects/${encodeURIComponent(projectId)}/dob-freshness`
    );
    return response.data;
  },

  // DOT Phase 1 B — the DOT tab. GET .../dot/permits returns
  // { permits: [view], needs_confirmation: [view], needs_confirmation_older,
  //   counts, setup_status, can_review }; a view carries number, series,
  //   permit_type, status, permittee, work_start, work_end, days_left,
  //   group ('active'|'expiring'|'expired'), segment {on, from, to, boro_name},
  //   renewed_by, waiver_missing.
  getDotPermits: async (projectId) => {
    const response = await apiClient.get(
      `/api/projects/${encodeURIComponent(projectId)}/dot/permits`
    );
    return response.data;
  },
  // { setup, suggestions: {permittees, frontages}, fallback, can_confirm, can_suggest, ... }
  getDotSetup: async (projectId) => {
    const response = await apiClient.get(
      `/api/projects/${encodeURIComponent(projectId)}/dot/setup`
    );
    return response.data;
  },
  // Company admin / full-access PM. body: { permittees?: [name], frontages?: [{boro,on,from,to}] }
  confirmDotSetup: async (projectId, body) => {
    const response = await apiClient.post(
      `/api/projects/${encodeURIComponent(projectId)}/dot/setup/confirm`, body || {}
    );
    return response.data;
  },
  // A superintendent's call is a suggestion; an admin's is confirmed at once.
  addDotFrontage: async (projectId, frontage) => {
    const response = await apiClient.post(
      `/api/projects/${encodeURIComponent(projectId)}/dot/setup/frontage`, frontage
    );
    return response.data;
  },
  removeDotFrontage: async (projectId, index) => {
    const response = await apiClient.delete(
      `/api/projects/${encodeURIComponent(projectId)}/dot/setup/frontage/${encodeURIComponent(index)}`
    );
    return response.data;
  },
  // DOT Phase 1 A — summonses. { summonses: [view] (open, then settled),
  //   needs_confirmation: [view] (block matches), rejected: [view], counts, can_review }.
  getDotSummonses: async (projectId) => {
    const response = await apiClient.get(
      `/api/projects/${encodeURIComponent(projectId)}/dot/summonses`
    );
    return response.data;
  },
  // decision: 'accept' (it's ours) | 'reject' (not ours). A rejected one can be accepted later.
  reviewDotSummons: async (projectId, ticket, decision) => {
    const response = await apiClient.post(
      `/api/projects/${encodeURIComponent(projectId)}/dot/summonses/${encodeURIComponent(ticket)}/review`,
      { decision }
    );
    return response.data;
  },
  // decision: 'accept' (yours) | 'reject' (not ours)
  reviewDotPermit: async (projectId, permit, decision) => {
    const response = await apiClient.post(
      `/api/projects/${encodeURIComponent(projectId)}/dot/permits/${encodeURIComponent(permit)}/review`,
      { decision }
    );
    return response.data;
  },

  // MR.14 commit 3 — mark a single dob_log as read for the calling user.
  markRead: async (projectId, logId) => {
    const response = await apiClient.post(
      `/api/projects/${projectId}/dob-logs/${logId}/mark-read`
    );
    return response.data;
  },

  // MR.14 commit 3 — bulk-mark all unread dob_logs in the activity-feed
  // window (last 30 days, excluding seed transitions). Server applies the
  // same scope filter as the default GET to keep the write bounded.
  markAllRead: async (projectId) => {
    const response = await apiClient.post(
      `/api/projects/${projectId}/dob-logs/mark-all-read`
    );
    return response.data;
  },

  updateConfig: async (projectId, config) => {
    const response = await apiClient.put(`/api/projects/${projectId}/dob-config`, config);
    return response.data;
  },

  syncNow: async (projectId) => {
    // 23 NYC Open Data endpoints, hit SEQUENTIALLY at 20s each server-side,
    // with a possible second full pass for BIN healing. 8-25s on a good day
    // and minutes on a bad one — the 25s default would fail it routinely.
    const response = await apiClient.post(
      `/api/projects/${projectId}/dob-sync`,
      undefined,
      { timeout: 120000 },
    );
    return response.data;
  },

  getConfig: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/dob-config`);
    return response.data;
  },
};

export const permitRenewalAPI = {
  list: async (params = {}) => {
    const query = new URLSearchParams();
    if (params.project_id) query.set('project_id', params.project_id);
    if (params.status) query.set('status', params.status);
    if (params.limit) query.set('limit', String(params.limit));
    if (params.skip) query.set('skip', String(params.skip));
    const qs = query.toString();
    const response = await apiClient.get(`/api/permit-renewals${qs ? `?${qs}` : ''}`);
    return response.data;
  },
  getById: async (renewalId) => {
    const response = await apiClient.get(`/api/permit-renewals/${renewalId}`);
    return response.data;
  },
  // Both of these run a chain of SEQUENTIAL DOB lookups server-side (15-20s
  // each), so they sit well past the 25s default: 20-60s is ordinary.
  checkEligibility: async (permitDobLogId, projectId) => {
    const response = await apiClient.post('/api/permit-renewals/check-eligibility', {
      permit_dob_log_id: permitDobLogId,
      project_id: projectId,
    }, { timeout: 60000 });
    return response.data;
  },
  prepare: async (permitDobLogId, projectId) => {
    const response = await apiClient.post('/api/permit-renewals/prepare', {
      permit_dob_log_id: permitDobLogId,
      project_id: projectId,
    }, { timeout: 90000 });
    return response.data;
  },
  getDashboardAlerts: async () => {
    const response = await apiClient.get('/api/permit-renewals/dashboard-alerts');
    return response.data;
  },
  getHealthStatus: async () => {
    const response = await apiClient.get('/api/permit-renewals/health-status');
    return response.data;
  },
};

// ── NO SCREEN CALLS THIS ANY MORE, AND IT IS KEPT PENDING A RULING ──────────
//
// app/admin/superintendent.jsx was the only caller of `create`, `update`,
// `delete` and `getAll` here, and it was deleted on the operator's ruling of
// 2026-10-08 ("OUTSIDE SUPERS: DELETE THE TAB"). Registration is now made only
// from User Management, which uses `adminUsersAPI.setCsRegistrations` --
// a different route onto the SAME `_register_cs_on_project`.
//
// THE WRAPPER IS NOT REMOVED AHEAD OF THE ROUTES IT WRAPS. The ruling asked
// whether POST /admin/cs-registrations itself should go or stay for User
// Management's use, and that is the operator's call, not this file's: deleting
// the client while the server route lives would leave a statutory write
// reachable with no client that names it, which is harder to find than an
// unused export. `getForProject` (GET /api/cs/project/{id}) is a separate
// read and is in the same position.
export const csRegistrationAPI = {
  getAll: async (projectId = null) => {
    const params = projectId ? { project_id: projectId } : {};
    const response = await apiClient.get('/api/admin/cs-registrations', { params });
    return response.data;
  },

  create: async (data) => {
    const response = await apiClient.post('/api/admin/cs-registrations', data);
    return response.data;
  },

  getById: async (registrationId) => {
    const response = await apiClient.get(`/api/admin/cs-registrations/${registrationId}`);
    return response.data;
  },

  update: async (registrationId, data) => {
    const response = await apiClient.put(`/api/admin/cs-registrations/${registrationId}`, data);
    return response.data;
  },

  delete: async (registrationId) => {
    const response = await apiClient.delete(`/api/admin/cs-registrations/${registrationId}`);
    return response.data;
  },

  getForProject: async (projectId) => {
    const response = await apiClient.get(`/api/cs/project/${projectId}`);
    return response.data;
  },
};

/**
 * Compliance Alerts APIs (admin)
 */
export const complianceAlertsAPI = {
  getAll: async (resolved = null) => {
    const params = resolved !== null ? { resolved } : {};
    const response = await apiClient.get('/api/admin/compliance-alerts', { params });
    return response.data;
  },

  resolve: async (alertId) => {
    const response = await apiClient.put(`/api/admin/compliance-alerts/${alertId}/resolve`);
    return response.data;
  },
};

/**
 * Signature Events APIs
 */
export const signatureEventsAPI = {
  getForDocument: async (documentType, documentId) => {
    const response = await apiClient.get(
      `/api/signature-events/document/${documentType}/${documentId}`
    );
    return response.data;
  },

  getDetail: async (eventId) => {
    const response = await apiClient.get(`/api/signature-events/${eventId}`);
    return response.data;
  },

  verify: async (documentType, documentId) => {
    const response = await apiClient.get(
      `/api/signature-events/verify/${documentType}/${documentId}`
    );
    return response.data;
  },
};

/**
 * Document Annotations (Plan Notes) APIs
 */
export const annotationsAPI = {
  create: async (data) => {
    const response = await apiClient.post('/api/annotations', data);
    return response.data;
  },
  getForDocument: async (projectId, documentPath) => {
    const encoded = encodeURIComponent(documentPath);
    const response = await apiClient.get(`/api/annotations/${projectId}/${encoded}`);
    return response.data;
  },
  reply: async (annotationId, message) => {
    const response = await apiClient.put(`/api/annotations/${annotationId}/reply`, { message });
    return response.data;
  },
  resolve: async (annotationId) => {
    const response = await apiClient.put(`/api/annotations/${annotationId}/resolve`);
    return response.data;
  },
  delete: async (annotationId) => {
    const response = await apiClient.delete(`/api/annotations/${annotationId}`);
    return response.data;
  },
};

/**
 * Lightweight company user roster for recipient pickers.
 * Available to ANY authenticated user (not admin-only).
 */
export const usersAPI = {
  companyRoster: async () => {
    const response = await apiClient.get('/api/users/company-roster');
    return Array.isArray(response.data) ? response.data : [];
  },
};

/**
 * THE AGREEMENT TO SIGN ELECTRONICALLY — Buildings Bulletin 2024-007 § V.5.
 *
 * THE WORDING COMES FROM THE SERVER AND IS NEVER WRITTEN HERE. lib/
 * esra_consent.py says it plainly: a consent whose text the client chooses is
 * evidence of nothing. `get()` returns `current_text` precisely so the screen
 * has something to show without inventing it, and `agree()` sends back only
 * the VERSION — which the server checks rather than trusts, refusing a stale
 * one with ESRA_CONSENT_VERSION_STALE rather than recording an agreement
 * against text the person never saw.
 *
 * NEITHER CALL IS SWALLOWED. A failed read is not "has not consented", and a
 * failed write is not "recorded" — both throw, and the caller decides. That
 * distinction is the whole point of the gate: absence of an answer and an
 * answer of no are different facts.
 */
export const esraConsentAPI = {
  get: async () => {
    const response = await apiClient.get('/api/esra-consent');
    return response.data;
  },
  agree: async (consentVersion) => {
    const response = await apiClient.post('/api/esra-consent', {
      consent_version: consentVersion,
    });
    return response.data;
  },
  /**
   * A REFUSAL IS A FACT ABOUT THE RECORD, not the absence of one.
   *
   * "Asked on the 2nd, said no" is a different statement from "no consent on
   * file" — which is also what an admin who never sent the invitation
   * produces. The two cannot be told apart unless the refusal is written
   * down, and the person it describes is the one whose signature is missing
   * from a statutory log.
   *
   * The server stores the wording verbatim, exactly as the agreement does,
   * and into a SEPARATE collection so a refusal can never read as a consent.
   */
  decline: async (consentVersion) => {
    const response = await apiClient.post('/api/esra-consent/decline', {
      consent_version: consentVersion,
    });
    return response.data;
  },
};

/**
 * Project memory: Project → Search (the project's WhatsApp messages and
 * daily reports, every result with its source).
 */
export const memoryAPI = {
  search: async (projectId, q, { answer = false, dateFrom, dateTo } = {}) => {
    const params = { q, answer };
    if (dateFrom) params.date_from = dateFrom;
    if (dateTo) params.date_to = dateTo;
    const response = await apiClient.get(`/api/projects/${projectId}/memory/search`, { params });
    return response.data;
  },
  context: async (projectId, sourceId) => {
    const response = await apiClient.get(
      `/api/projects/${projectId}/memory/context/${encodeURIComponent(sourceId)}`);
    return response.data;
  },
};

/**
 * Upcoming: Project → Upcoming (city records, events from the job's group
 * chat, nothing personal) and the private calendar feed (one URL per person).
 */
export const upcomingAPI = {
  list: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/upcoming`);
    return response.data;
  },
  // Dismiss (a soft delete: kept server-side with who and when).
  dismiss: async (projectId, eventId) => {
    const response = await apiClient.delete(
      `/api/projects/${projectId}/upcoming/${encodeURIComponent(eventId)}`);
    return response.data;
  },
  // { date?: 'YYYY-MM-DD', time?: 'HH:MM' | '', title? }
  edit: async (projectId, eventId, patch) => {
    const response = await apiClient.patch(
      `/api/projects/${projectId}/upcoming/${encodeURIComponent(eventId)}`, patch);
    return response.data;
  },
  feedStatus: async () => (await apiClient.get('/api/me/calendar-feed')).data,
  // A new private URL (the old one stops working). Shown once: { url }.
  makeFeed: async () => (await apiClient.post('/api/me/calendar-feed')).data,
  revokeFeed: async () => (await apiClient.delete('/api/me/calendar-feed')).data,
};

/**
 * Takeoff & Model (src/utils/planTools.js has the contract and the words).
 * The model and clash routes are built by other lanes: a 404 from them means
 * "not available yet", not a failure. The workbooks come back as blobs.
 */
// The revision and evidence hash of a question as the screen got it, for its answer (one answer document per place on the
// server: an answer must say which revision it replaces). Absent fields are sent absent, never invented.
function answerVersion(version) {
  const v = version || {};
  const out = {};
  if (Number.isInteger(v.rev)) out.rev = v.rev;
  if (typeof v.evidence_hash === 'string' && v.evidence_hash) out.evidence_hash = v.evidence_hash;
  return out;
}

// The first look after a reading or an answer is counted then and there, and a big set takes more than the usual 25 seconds.
const PLAN_BUILD_MS = 120000;

export const planToolsAPI = {
  model: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/plan-model3d`, { timeout: PLAN_BUILD_MS });
    return response.data;
  },
  // The model file, as bytes for the web viewer. `url` is the track's own
  // (relative) address from the model answer.
  modelFile: async (url, onProgress) => {
    const response = await apiClient.get(url, {
      responseType: 'arraybuffer',
      timeout: 120000,
      onDownloadProgress: onProgress,
    });
    return response.data;
  },
  // A floor's plan drawing, printed under the 3D floor: a small picture. The address changes when the drawing does, so the browser keeps it.
  // The first time it has to be made. The server then answers 202 before the time here is up: it is still coming (`coming`), not failed.
  floorPicture: async (url) => {
    const response = await apiClient.get(url, { responseType: 'blob', timeout: 60000 });
    if (response.status === 202) throw Object.assign(new Error('the picture is still being made'), { coming: true });
    return response.data;
  },
  clash: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/plan-clash`, { timeout: PLAN_BUILD_MS });
    return response.data;
  },
  // What each drawing file says about itself, and whether the set changed after the last reading
  // (src/utils/drawingFiles.js).
  drawingFiles: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/drawing-files-status`);
    return response.data;
  },
  // { checked, not_checked }: what the takeoff list holds (items checked / lines that could not be).
  takeoffSummary: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/takeoff-summary`, { timeout: PLAN_BUILD_MS });
    return response.data;
  },
  // ONE TRADE, SOME FLOORS: { choices: { jobs, floors }, list: { title, where, rows, notes, left_out } | null }. `jobs`, `floors`: keys, "a,b".
  takeoffList: async (projectId, jobs, floors) => {
    const response = await apiClient.get(`/api/projects/${projectId}/takeoff-list`,
      { params: { ...(jobs ? { jobs } : {}), ...(floors ? { floors } : {}) }, timeout: PLAN_BUILD_MS });
    return response.data;
  },
  // 'takeoff.xlsx' | 'takeoff.pdf' | 'plan-clash.xlsx' -> { blob }. The screen names the file (planWords.downloadName).
  workbook: async (projectId, name) => {
    const response = await apiClient.get(`/api/projects/${projectId}/${name}`, {
      responseType: 'blob',
      timeout: 120000,
    });
    return { blob: response.data };
  },
  // { unread_files, partial, stopped, left_out, ocr, where_ocr }: what the numbers are missing or read from a picture.
  scanCheck: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/plan-scan-check`);
    return response.data;
  },
  // THE SLEEVE DRAWING (backend lib/plan_sleeve_store.py), always a draft for the engineer. `set`: which drawings, or null for the server's first.
  // { status: ready | not_ready | not_asked | failed, floors: [...], rule: {...}, sets: [...], set, own: [{ name, floors }] }
  sleeves: async (projectId, set) => {
    const url = `/api/projects/${projectId}/sleeve-drawings`;
    try {
      return (await apiClient.get(url, { params: { ask: 1, ...(set ? { set } : {}) }, timeout: 60000 })).data;
    } catch (e) {                  // a new reading no longer has that set: the server's own first one
      if (!set || !e.response || e.response.status !== 404) throw e;
      return (await apiClient.get(url, { params: { ask: 1 }, timeout: 60000 })).data;
    }
  },
  // somebody asks for the drawing: until then none is made
  askSleeves: async (projectId) => {
    const response = await apiClient.put(`/api/projects/${projectId}/sleeve-drawings/ask`, {}, { timeout: 120000 });
    return response.data;
  },
  sleeveFloor: async (projectId, floor, set) => {
    const response = await apiClient.get(`/api/projects/${projectId}/sleeve-drawings/${encodeURIComponent(floor)}`, { params: set ? { set } : {}, timeout: 60000 });
    return response.data;
  },
  // view: 'plan' | 'sheet' (with page) | 'ends' | 'yes_no' | 'drops' (with `line`, the question's id, and page: the drawing itself round its places) | 'riser' (the size a question asks about, on its riser diagram). { image: 'data:image/png;base64,...', width, height, pages, title }
  sleevePicture: async (projectId, floor, { set, view = 'plan', page = 1, large = false, line } = {}) => {
    const response = await apiClient.get(`/api/projects/${projectId}/sleeve-drawings/${encodeURIComponent(floor)}/picture`,
      { params: { view, page, large, ...(set ? { set } : {}), ...(line ? { line } : {}) }, timeout: 120000 });
    return response.data;
  },
  // how many inches larger than the pipe the hole is, for the whole job; null = back to the drawings' own rule
  sleeveRule: async (projectId, addIn) => {
    const response = await apiClient.put(`/api/projects/${projectId}/sleeve-drawings/rule`, { add_in: addIn });
    return response.data;
  },
  // the suggested spread of riser pipes that stand too near one another, shown (true) or not; the plans' own places are what is shown first
  sleeveSpread: async (projectId, on, set) => {
    const response = await apiClient.put(`/api/projects/${projectId}/sleeve-drawings/spread`, { on }, { params: set ? { set } : {}, timeout: 60000 });
    return response.data;
  },
  // value: 'yes' | 'no' | 'all' | 'none' | [ids] | null (ask again)
  // `shown`: the question's own mark of what it showed; the server refuses an answer to a question that has changed since (409)
  // `looked`: of a question with a picture for each place, the ids of the places whose picture was on the screen
  sleeveAnswer: async (projectId, floor, id, value, set, shown, looked) => {
    const response = await apiClient.put(`/api/projects/${projectId}/sleeve-drawings/${encodeURIComponent(floor)}/answer`, { id, value, ...(value != null && shown ? { shown } : {}), ...(value != null && looked ? { looked } : {}) }, { params: set ? { set } : {} });
    return response.data;
  },
  // THE RISERS NO DRAWING SHOWS (backend lib/plan_sleeve_added.py): the plan to put one on, { image, width, height, corner_pt, pt_per_dot, ppi, page_pt, rulers, shown }
  sleevePlaceMap: async (projectId, floor, set) => {
    const response = await apiClient.get(`/api/projects/${projectId}/sleeve-drawings/${encodeURIComponent(floor)}/place-map`, { params: set ? { set } : {}, timeout: 120000 });
    return response.data;
  },
  // `id`: made by the screen, so that the same tap sent twice is one riser; `body`: utils/sleeveRisers riserBody
  saveSleeveRiser: async (projectId, floor, id, body, set, isNew) => {
    const url = `/api/projects/${projectId}/sleeve-drawings/${encodeURIComponent(floor)}/risers/${encodeURIComponent(id)}`;
    const how = { params: set ? { set } : {}, timeout: 120000 };
    return (isNew ? await apiClient.post(url, body, how) : await apiClient.put(url, body, how)).data;
  },
  removeSleeveRiser: async (projectId, floor, id, set, seen) => {
    const response = await apiClient.delete(`/api/projects/${projectId}/sleeve-drawings/${encodeURIComponent(floor)}/risers/${encodeURIComponent(id)}`, { params: { ...(set ? { set } : {}), ...(seen ? { seen } : {}) }, timeout: 60000 });
    return response.data;
  },
  // { floor_to_floor_in, confirmed_by, confirmed_at, history }. 404 = not deployed yet.
  planSettings: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/plan-settings`);
    return response.data;
  },
  // inches (72..240) or null to clear; the server records who and when.
  savePlanSettings: async (projectId, floorToFloorIn) => {
    const response = await apiClient.put(`/api/projects/${projectId}/plan-settings`,
      { floor_to_floor_in: floorToFloorIn });
    return response.data;
  },
  // Admins and "Same as admin" PMs: { running, last_written_at, rows, reindex_in_flight,
  //   progress, last_result }
  planReadingStatus: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/plan-glyphs/status`);
    return response.data;
  },
  // { run, read_before }: how far this job's drawings are, from the tap on Upload to the last result
  // (src/utils/readingProgress.js). The same answer for every person and screen.
  setRun: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/plan-set-run`);
    return response.data;
  },
  // What this screen is sending: { files: [{ name, size, sent, over }], read_after } (src/utils/setSending.js)
  setRunSending: async (projectId, body) => {
    const response = await apiClient.post(`/api/projects/${projectId}/plan-set-run/sending`, body, { timeout: 15000 });
    return response.data;
  },
  // A file that was sent and never arrived is not needed, or is after all (`undo`). { run }
  leaveOutFile: async (projectId, name, undo) => {
    const response = await apiClient.post(`/api/projects/${projectId}/plan-set-run/left-out`, { name, undo: !!undo });
    return response.data;
  },
  // Starts the plan reading (about an hour). { started, reason? }
  runPlanReading: async (projectId) => {
    const response = await apiClient.post(`/api/projects/${projectId}/plan-glyphs/run`);
    return response.data;
  },
  // A FEW QUESTIONS A PERSON CAN SETTLE BY LOOKING (backend lib/plan_spot_questions.py).
  // { state: none | needs_prepare | preparing | ready | done, questions: [...], progress, summary }
  spotQuestions: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/spot-questions`);
    return response.data;
  },
  // Starts finding where the printed tags are (a minute or two). { started, state }
  spotPrepare: async (projectId) => {
    const response = await apiClient.post(`/api/projects/${projectId}/spot-questions/prepare`);
    return response.data;
  },
  // The picture of one question: { image: 'data:image/png;base64,...' }
  // tight: the close picture of a place in a group (the tag, the door and its size, readable on a phone)
  spotCrop: async (projectId, groupId, spotId, tight = false) => {
    const response = await apiClient.get(
      `/api/projects/${projectId}/spot-questions/${encodeURIComponent(groupId)}/${encodeURIComponent(spotId)}/crop${tight ? '?tight=true' : ''}`, { timeout: 60000 });
    return response.data;
  },
  // ASK ONCE: one answer for places that look the same. members: [{ group_id, spot_id }]. Each place keeps its own stored answer.
  spotAnswerMany: async (projectId, members, verdict, shown) => {
    const response = await apiClient.post(
      `/api/projects/${projectId}/spot-questions/answer-many`,
      { shown, members: members.map((m) => ({ group_id: m.group_id, spot_id: m.spot_id, seen: m.seen || '', verdict })) });
    return response.data;
  },
  // HOW TALL ARE THE FULL-HEIGHT WALLS (backend lib/plan_deck_height.py): one question per floor, the drawings'
  // own heights as the choices. { state, questions: [{ kind: 'deck_height', options: [{id,label,detail}] }] }
  deckQuestions: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/deck-height-questions`);
    return response.data;
  },
  // part: 'wall' (the wall-type detail) | 'slab' (the drawing of choice n, 0-based)
  deckCrop: async (projectId, id, part = 'wall', n = 0, k = 0) => {
    const response = await apiClient.get(
      `/api/projects/${projectId}/deck-height-questions/${encodeURIComponent(id)}/crop?part=${part}&n=${n}&k=${k}`, { timeout: 60000 });
    return response.data;
  },
  // choice: an option id ('o1'...) or 'not_sure'
  // rev: the revision of the stored answer the screen showed (0 = none yet); a stale one is refused (409)
  // `evidence` and `floorRevs` are what the question's screen showed: the server saves only over exactly that
  deckAnswer: async (projectId, id, choice, sameAs = null, evidence = null, floorRevs = null) => {
    const body = sameAs ? { choice, same_as: sameAs } : { choice };
    if (evidence) body.evidence = evidence;
    if (floorRevs) body.floor_revs = floorRevs;
    const response = await apiClient.post(
      `/api/projects/${projectId}/deck-height-questions/${encodeURIComponent(id)}/answer`, body);
    return response.data;
  },
  // DO THE BLUE LINES COVER EVERY WALL? (backend lib/plan_wall_confirm.py): one question per apartment per drawing, and one
  // for the corridor and core. { state, questions: [{ kind: 'wall_confirm', geometry_hash, buttons }], summary: { answered, questions } }
  wallQuestions: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/wall-questions`);
    return response.data;
  },
  // plan: which floor plan's picture of a question that is for walls on several (the question's `plans`)
  wallCrop: async (projectId, id, plan = 0) => {
    const response = await apiClient.get(
      `/api/projects/${projectId}/wall-questions/${encodeURIComponent(id)}/crop${plan ? `?plan=${plan}` : ''}`, { timeout: 60000 });
    return response.data;
  },
  // answer: 'yes' | 'no' | 'not_sure'; geometryHash: the hash of the walls the picture showed (a stale one is a 409)
  // missingTaps (only after a No, optional): [{ x, y, says, wall }] as fractions of the picture: a wall is missing here ('missing'), or the
  // line `wall` (its key in the picture's `walls`) isn't a wall ('not_wall'), which takes it out of every total.
  // version: { rev, evidence_hash } of the question as the screen got it (one answer document per place: a missing or
  // stale one is a 409 that names who answered since). The answer's reply carries the new ones.
  // choice: the legend type picked on a "these walls have no tag" question (answer 'yes').
  // about: for the card about the corridor of several plans, what the answer is about (cardAbout, cardMarks): { plans } or { marks }
  wallAnswer: async (projectId, id, answer, geometryHash, missingTaps, version, choice, about) => {
    const body = { answer, geometry_hash: geometryHash, ...answerVersion(version) };
    if (choice) body.choice = choice;
    if (about) Object.assign(body, about);
    if (answer === 'no' && Array.isArray(missingTaps) && missingTaps.length) body.missing_taps = missingTaps;
    const response = await apiClient.post(
      `/api/projects/${projectId}/wall-questions/${encodeURIComponent(id)}/answer`, body);
    return response.data;
  },
  // a line taken out as "not a wall" counts again: `line` is one of a question's `taken_out`
  wallPutBack: async (projectId, line) => {
    const response = await apiClient.post(`/api/projects/${projectId}/wall-questions/${encodeURIComponent(line.place)}/put-back`, { wall: line.key });
    return response.data;
  },
  // IS THIS A COLUMN? (backend lib/plan_column_questions.py): one question per place the structural reader could not
  // measure an outline. { state, questions: [{ kind: 'column_confirm', geometry_hash, buttons }], summary: { answered, questions } }
  columnQuestions: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/column-questions`);
    return response.data;
  },
  // the structural sheet round the outline beside the architect's sheet at the same place
  // plan: which plan of a question about rings (its key in q.plans)
  columnCrop: async (projectId, id, plan) => {
    const response = await apiClient.get(
      `/api/projects/${projectId}/column-questions/${encodeURIComponent(id)}/crop`, { timeout: 60000, ...(plan ? { params: { plan } } : {}) });
    return response.data;
  },
  // answer: 'yes' | 'no' | 'not_sure'; geometryHash: the hash of the outlines the picture showed (a stale one is a 409)
  // version: { rev, evidence_hash } as for wallAnswer
  // taps: after a No to "Does every one have a ring?" (kind 'count_ringed'), the places tapped, each a fraction of the picture
  // at: for that question, { plans: the keys of the plans it was asked with, plan: the one the places were tapped on }
  columnAnswer: async (projectId, id, answer, geometryHash, version, taps, at) => {
    const response = await apiClient.post(
      `/api/projects/${projectId}/column-questions/${encodeURIComponent(id)}/answer`,
      { answer, geometry_hash: geometryHash, ...answerVersion(version), ...(at || {}), ...(taps && taps.length ? { taps } : {}) });
    return response.data;
  },
  // ARE THESE WALLS? (backend lib/plan_layer_questions.py): one question per layer per set that draws paired faces and is
  // not a wall layer by name. { state, questions: [{ kind: 'layer_confirm', layer, geometry_hash, buttons }], summary }
  layerQuestions: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/layer-questions`);
    return response.data;
  },
  // the floor where the layer draws the most, its paired faces in red
  layerCrop: async (projectId, id) => {
    const response = await apiClient.get(
      `/api/projects/${projectId}/layer-questions/${encodeURIComponent(id)}/crop`, { timeout: 60000 });
    return response.data;
  },
  // answer: 'yes' | 'no' | 'not_sure'; version: { rev, evidence_hash } as for wallAnswer; choice: the type picked on a
  // question per thickness (kind 'wall_thickness'), sent with a yes
  layerAnswer: async (projectId, id, answer, geometryHash, version, choice) => {
    const response = await apiClient.post(
      `/api/projects/${projectId}/layer-questions/${encodeURIComponent(id)}/answer`,
      { answer, geometry_hash: geometryHash, ...answerVersion(version), ...(choice ? { choice } : {}) });
    return response.data;
  },
  // WHERE THE DRAWINGS DISAGREE WITH THEMSELVES (backend lib/plan_disagree.py).
  // { state: not_read | unread | found | none | nothing_to_compare, count, compared, findings: [{ key, kind, sentence, places }] }
  drawingDisagreements: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/drawing-disagreements`);
    return response.data;
  },
  // The picture of one place of one finding: { image: 'data:image/png;base64,...', width, height }
  drawingDisagreementCrop: async (projectId, key, n) => {
    const response = await apiClient.get(
      `/api/projects/${projectId}/drawing-disagreements/${encodeURIComponent(key)}/${n}/crop`, { timeout: 60000 });
    return response.data;
  },
  // The picture of one concrete clash item, cut from the real plan: { image: 'data:image/png;base64,...', width, height, sheet }
  clashCrop: async (projectId, itemId, version) => {
    const response = await apiClient.get(
      `/api/projects/${projectId}/plan-clash/${encodeURIComponent(itemId)}/crop`,
      { timeout: 60000, params: version ? { v: version } : undefined });
    return response.data;
  },
  // What this person says of one place of the problems list, or of several with one tap (src/utils/problemAnswers.js): { items: [{ id, shown, rev }],
  // answer, note, undo }. 409 = somebody else was first, or the drawings changed: detail.conflicts names each place.
  clashAnswer: async (projectId, press) => {
    const { items, answer, note, undo } = press;
    const response = await apiClient.post(`/api/projects/${projectId}/plan-clash/answers`,
      { items: items.map(({ id, shown, rev }) => ({ id, shown, rev })), answer: answer || null, undo: !!undo, ...(note != null ? { note } : {}) }, { timeout: 30000 });
    return response.data;
  },
  // The same of a place where the drawings disagree, and of what an engineer must decide on a floor of the sleeve drawing (backend lib/plan_place_answers.py).
  placeAnswer: async (projectId, path, press, params) => {
    const { items, answer, note, undo } = press;
    const response = await apiClient.post(`/api/projects/${projectId}/${path}`,
      { items: items.map(({ id, shown, rev }) => ({ id, shown, rev })), answer: answer || null, undo: !!undo, ...(note != null ? { note } : {}) }, { params, timeout: 60000 });
    return response.data;
  },
  // What a hatching on the structural drawings means: one question for all the places that have it (src/utils/hatchQuestions.js).
  hatchQuestions: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/hatch-questions`, { timeout: 60000 });
    return response.data;
  },
  // its picture: up to three of the places, ringed in red, and the legend's sample when one is printed
  hatchCrop: async (projectId, questionId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/hatch-questions/${encodeURIComponent(questionId)}/crop`, { timeout: 60000 });
    return response.data;
  },
  // said: { answer: 'below' | 'here' | 'not' | 'not_sure', rev, evidence_hash }. 409 = somebody else was first, or the question changed.
  hatchAnswer: async (projectId, questionId, said) => {
    const response = await apiClient.post(`/api/projects/${projectId}/hatch-questions/${encodeURIComponent(questionId)}/answer`, said, { timeout: 30000 });
    return response.data;
  },
  // answer: 'yes' | 'no' | 'not_sure'. Kept with who gave it, their role and the date.
  // seen: the version of the question this screen showed (the list's `seen`); the server refuses (409) if somebody else
  // answered it since.
  spotMissing: async (projectId, groupId, taps, seen) => {
    const response = await apiClient.post(
      `/api/projects/${projectId}/spot-questions/missing`, { group_id: groupId, taps, seen }, { timeout: 60000 });
    return response.data;
  },

  spotAnswer: async (projectId, groupId, spotId, verdict, shown, seen, mark) => {
    const response = await apiClient.post(
      `/api/projects/${projectId}/spot-questions/${encodeURIComponent(groupId)}/${encodeURIComponent(spotId)}/answer`,
      { verdict, shown, seen: seen || '', ...(mark ? { mark } : {}) });
    return response.data;
  },
};

/**
 * Punch list: Project → Punch list (items from walkthroughs in WhatsApp).
 */
export const punchAPI = {
  // filters: { floor?, trade?, status?, assignee? }
  list: async (projectId, filters = {}) => {
    const params = {};
    for (const k of ['floor', 'trade', 'status', 'assignee']) if (filters[k]) params[k] = filters[k];
    const response = await apiClient.get(`/api/projects/${projectId}/punch`, { params });
    return response.data;
  },
  // Who an item may be given to (Reassign): { people: [{ key, name, company, on_job }] }.
  people: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/punch-people`);
    return response.data;
  },
  // A short-lived photo link: { url }. which: 'item' (the first), 'item:2', … | 'done'.
  photo: async (projectId, pid, which = 'item') => {
    const response = await apiClient.get(
      `/api/projects/${projectId}/punch/${encodeURIComponent(pid)}/photo`, { params: { which } });
    return response.data;
  },
  // Admins and PMs: { status?, trade?, floor?, area?, assignee? (a key), due? (words) }
  edit: async (projectId, pid, patch) => {
    const response = await apiClient.patch(
      `/api/projects/${projectId}/punch/${encodeURIComponent(pid)}`, patch);
    return response.data;
  },
};

/**
 * Project reports: Project → Reports (PDF of a period; lib/project_report.py).
 */
export const projectReportsAPI = {
  // { reports: [{ id, title, start, end, period, kind_label, summary, source, source_label,
  //   requested_by, created_at, link, has_pdf }], settings, presets }
  list: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/project-reports`);
    return response.data;
  },
  // what: a preset key ('last_7_days' … 'whole_project'), { start, end } (YYYY-MM-DD), or
  // words the server reads ("last 2 weeks").
  create: async (projectId, what) => {
    const body = (what && typeof what === 'object') ? { start: what.start, end: what.end }
      : (/^[a-z_0-9]+$/.test(String(what || '')) ? { preset: what } : { range: what });
    const response = await apiClient.post(`/api/projects/${projectId}/project-reports`, body);
    return response.data;
  },
  pdf: async (reportId) => {
    const response = await apiClient.get(`/api/project-reports/${encodeURIComponent(reportId)}/pdf`, {
      responseType: 'blob',
    });
    return response.data;
  },
  // { schedules, recipient_ids, delivery: {whatsapp, email}, people: [{ id, name, role, email,
  //   whatsapp }], kinds, summary, daily: { send_time, email_list }, can_edit }
  settings: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/project-report-settings`);
    return response.data;
  },
  // Admins and full-access PMs: { schedules: [...], recipient_ids: [...], delivery }
  saveSettings: async (projectId, body) => {
    const response = await apiClient.put(`/api/projects/${projectId}/project-report-settings`, body);
    return response.data;
  },
};

/**
 * Project schedule import: a draft is read from a file and only used by the
 * progress report once an admin confirms it.
 */
export const projectScheduleAPI = {
  // { confirmed, draft, candidates: [{ id, name }], can_edit, formats }
  get: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/baseline-schedule`);
    return response.data;
  },
  // formData: multipart with `file`. Same web / native header rule as dropboxAPI.uploadFile.
  upload: async (projectId, formData) => {
    const isWeb = typeof window !== 'undefined' && !!window.document;
    const headers = isWeb ? { 'Content-Type': undefined } : { 'Content-Type': 'multipart/form-data' };
    const response = await apiClient.post(`/api/projects/${projectId}/baseline-schedule/upload`, formData, {
      timeout: 120000,
      headers,
      transformRequest: (data) => data,
    });
    return response.data;
  },
  fromFile: async (projectId, fileId) => {
    const response = await apiClient.post(`/api/projects/${projectId}/baseline-schedule/from-file`,
      { file_id: fileId }, { timeout: 120000 });
    return response.data;
  },
  confirm: async (projectId, scheduleId, replaceConfirmed = false) => {
    const response = await apiClient.post(
      `/api/projects/${projectId}/baseline-schedule/${encodeURIComponent(scheduleId)}/confirm`,
      { reviewed: true, replace_confirmed: !!replaceConfirmed });
    return response.data;
  },
  discard: async (projectId, scheduleId) => {
    const response = await apiClient.delete(
      `/api/projects/${projectId}/baseline-schedule/${encodeURIComponent(scheduleId)}`);
    return response.data;
  },
};

/**
 * WhatsApp Integration APIs
 */
export const whatsappAPI = {
  getStatus: async () => {
    const response = await apiClient.get('/api/whatsapp/status');
    return response.data;
  },

  // Phase 1: may this user connect WhatsApp, have they, and the wa.me link.
  getMe: async () => {
    const response = await apiClient.get('/api/whatsapp/me');
    return response.data;
  },

  // Morning brief: { brief_time?: 'off'|'07:00'|'08:00'|'09:00', brief_saturday?: bool }.
  setBrief: async (patch) => {
    const response = await apiClient.put('/api/whatsapp/brief', patch);
    return response.data;
  },

  // A fresh "Turn on Levelog Assistant" link: START plus a single-use code that expires
  // in 15 minutes. { url, expires_at }.
  connectLink: async () => {
    const response = await apiClient.post('/api/whatsapp/connect-link');
    return response.data;
  },

  activate: async () => {
    const response = await apiClient.post('/api/whatsapp/activate');
    return response.data;
  },

  // Project → WhatsApp settings (admins). { gc_group, gc_pending_question,
  // groups, violation_alerts, permit_reminders }.
  getProjectSettings: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/whatsapp-settings`);
    return response.data;
  },

  // { violation_alerts?: bool, permit_reminders?: bool }
  setProjectAlerts: async (projectId, patch) => {
    const response = await apiClient.patch(`/api/projects/${projectId}/whatsapp-alerts`, patch);
    return response.data;
  },

  // Company-wide WhatsApp settings (admins): { chase_sundays_default }.
  getCompanySettings: async () => {
    const response = await apiClient.get('/api/company/whatsapp-settings');
    return response.data;
  },

  setCompanySettings: async (patch) => {
    const response = await apiClient.patch('/api/company/whatsapp-settings', patch);
    return response.data;
  },

  // Pick (and confirm) the project's GC group.
  setGcGroup: async (projectId, waGroupId) => {
    const response = await apiClient.put(`/api/projects/${projectId}/whatsapp-gc-group`,
      { gc_group_id: waGroupId, gc_group_confirmed: true });
    return response.data;
  },

  // Attention (beta), admins: { items, precision, state_precision, total,
  // shadow_mode }. status: 'open' (default) | 'closed' | 'reviewed' | 'all'.
  getAttention: async (projectId, status = 'open') => {
    const response = await apiClient.get(`/api/projects/${projectId}/attention`,
      { params: { status } });
    return response.data;
  },

  // Correct / Wrong on one change in an item's timeline.
  reviewAttentionChange: async (projectId, itemId, changeId, verdict) => {
    const response = await apiClient.post(
      `/api/projects/${projectId}/attention/${encodeURIComponent(itemId)}`
      + `/history/${encodeURIComponent(changeId)}/review`, { verdict });
    return response.data;
  },

  // Voice & media log, admins: { notes, next_before, scanned, facets: {senders, langs} } --
  // every voice note of the job (its groups', and DM notes answered about it) and every
  // photo posted in its groups (kind: 'photo', photo_url good for 15 minutes).
  // Filters: sender, lang, status ('transcribed' | 'flagged' | 'not_processed'),
  // media ('voice' | 'photo').
  // `before`: the next_before of the previous page ("Load more").
  getVoiceLog: async (projectId, filters = {}, before = null) => {
    const params = {};
    ['sender', 'lang', 'status', 'media'].forEach((k) => { if (filters[k]) params[k] = filters[k]; });
    if (before) params.before = before;
    const response = await apiClient.get(`/api/projects/${projectId}/whatsapp/voice-log`,
      { params });
    return response.data;
  },

  // Would chase (beta), admins: { entries, precision, total, shadow_mode,
  // disabled } -- the nudges sub chasing would have sent. Nothing was sent.
  getChase: async (projectId) => {
    const response = await apiClient.get(`/api/projects/${projectId}/whatsapp/chase`);
    return response.data;
  },

  // The message an item, a change, an event or an answer came from: its words
  // as said, and for a voice note its language, confidence, English and a
  // short-lived audio link. Admins, and PMs on their projects.
  getSource: async (projectId, rowId) => {
    const response = await apiClient.get(
      `/api/projects/${projectId}/whatsapp/messages/${encodeURIComponent(rowId)}/source`);
    return response.data;
  },

  // Correct / Wrong on one would-chase entry.
  reviewChase: async (projectId, entryId, verdict) => {
    const response = await apiClient.post(
      `/api/projects/${projectId}/whatsapp/chase/${encodeURIComponent(entryId)}/review`,
      { verdict });
    return response.data;
  },

  // verdict: 'correct' | 'wrong' | 'dismissed'
  // Project → WhatsApp → People: unknown group senders and who they are.
  // Admin / PM. Senders are addressed by an opaque key, never their id.
  getWhatsAppPeople: async (projectId) => {
    const r = await apiClient.get(`/api/projects/${projectId}/whatsapp/people`);
    return r.data;
  },

  // phone: optional WhatsApp number (digits) for real @mentions.
  // undefined / null: the number on file is kept; '': it is removed.
  setWhatsAppPerson: async (projectId, key, personName, subCompany, phone = null) => {
    const body = { person_name: personName, sub_company: subCompany };
    if (phone !== null && phone !== undefined) body.phone = phone;
    const r = await apiClient.put(
      `/api/projects/${projectId}/whatsapp/people/${encodeURIComponent(key)}`, body);
    return r.data;
  },

  // language: 'auto' | 'en' | 'es' | 'yi' — their voice notes' language.
  setWhatsAppPersonLanguage: async (projectId, key, language) => {
    const r = await apiClient.put(
      `/api/projects/${projectId}/whatsapp/people/${encodeURIComponent(key)}/language`,
      { language });
    return r.data;
  },

  clearWhatsAppPerson: async (projectId, key) => {
    const r = await apiClient.delete(
      `/api/projects/${projectId}/whatsapp/people/${encodeURIComponent(key)}`);
    return r.data;
  },

  reviewAttention: async (projectId, itemId, verdict) => {
    const response = await apiClient.post(
      `/api/projects/${projectId}/attention/${encodeURIComponent(itemId)}/review`,
      { verdict });
    return response.data;
  },

  getGroups: async (projectId) => {
    const response = await apiClient.get(`/api/whatsapp/groups/${projectId}`);
    return response.data;
  },

  // ── PENDING GROUPS: THE FRONT DOOR THAT NEEDS NO CODE ──────────────────
  //
  // Every group the bot can see but is not connected to a project. The
  // six-digit flow below still works and is still exposed, behind an
  // "Advanced" disclosure — see app/projects/[id]/whatsapp-groups.jsx.
  getPendingGroups: async () => {
    const response = await apiClient.get('/api/whatsapp/pending-groups');
    return response.data;
  },

  // Every group the Levelog number is in, for Integrations → WhatsApp:
  // linked ones with their job and GC status, then the ones not linked yet.
  getCompanyGroups: async () => {
    const response = await apiClient.get('/api/whatsapp/company-groups');
    return response.data;
  },

  // A single pending group, named by a signed token from an in-chat link.
  // The token says WHICH group; it grants nothing — this call is
  // authenticated and tenant-checked exactly like the list above.
  getPendingGroupByToken: async (token) => {
    const response = await apiClient.get(
      `/api/whatsapp/pending-groups/by-token?t=${encodeURIComponent(token)}`,
    );
    return response.data;
  },

  linkPendingGroup: async (groupId, projectId) => {
    const response = await apiClient.post(
      `/api/whatsapp/pending-groups/${encodeURIComponent(groupId)}/link`,
      { project_id: projectId },
    );
    return response.data;
  },

  ignorePendingGroup: async (groupId) => {
    const response = await apiClient.post(
      `/api/whatsapp/pending-groups/${encodeURIComponent(groupId)}/ignore`,
    );
    return response.data;
  },

  initiateLink: async (projectId) => {
    const response = await apiClient.post('/api/whatsapp/group-link/initiate', {
      project_id: projectId,
    });
    return response.data;
  },

  // Two steps: without `confirmGroupId` the server answers
  // {status: 'confirm', group_name, project_name} and links nothing; with the
  // group it named, it links.
  verifyLink: async (code, projectId, confirmGroupId) => {
    const response = await apiClient.post('/api/whatsapp/group-link/verify', {
      code,
      project_id: projectId,
      ...(confirmGroupId
        ? { confirm_group_id: confirmGroupId }
        : { confirm_by_name: true }),
    });
    return response.data;
  },

  unlinkGroup: async (groupDocId) => {
    const response = await apiClient.delete(`/api/whatsapp/groups/${groupDocId}`);
    return response.data;
  },

  /**
   * Update per-group bot configuration. Frontend sends the full bot_config
   * object on every save (simpler than diffing). Backend uses $set with dot
   * notation so partial updates from other clients still work.
   */
  updateGroupConfig: async (groupDocId, config) => {
    const response = await apiClient.put(
      `/api/whatsapp/groups/${groupDocId}/config`,
      config,
    );
    return response.data;
  },

  /**
   * Download the Levelog Assistant vCard and save to contacts.
   *
   * Web:    fetches as blob and triggers a browser download.
   * Native: uses React Native's Linking to open the authed .vcf URL in the
   *         system handler -- iOS/Android auto-present the "Add Contact" flow.
   *
   * OTA-safe: uses only the existing core libraries (axios + Platform + Linking).
   * No expo-sharing dependency -- that would require a native rebuild.
   */
};

/**
 * Document indexing (Sprint 3 — plan queries).
 */
export const documentsAPI = {
  getIndexStatus: async (projectId) => {
    const response = await apiClient.get(
      `/api/projects/${projectId}/document-index-status`,
    );
    return response.data;
  },
  reindexFile: async (projectId, fileId) => {
    const response = await apiClient.post(
      `/api/projects/${projectId}/reindex-document`,
      { file_id: fileId },
    );
    return response.data;
  },
};

/**
 * WhatsApp checklists — server-extracted action items from group conversations.
 */
export const checklistAPI = {
  getForProject: async (projectId, params = {}) => {
    const response = await apiClient.get(
      `/api/projects/${projectId}/whatsapp-checklists`,
      { params },
    );
    return response.data;
  },

  updateItem: async (checklistId, itemIndex, data) => {
    const response = await apiClient.put(
      `/api/whatsapp-checklists/${checklistId}/items/${itemIndex}`,
      data,
    );
    return response.data;
  },
};

// V2.3 Commit 7 — In-app notifications inbox.
// Backs the project-page notifications surface. Each endpoint
// is server-scoped to current_user (no cross-user leakage).
export const notificationsAPI = {
  // GET /api/notifications — paginated list. Default
  // status="active" filter (hides dismissed). Optional
  // unread_only and project_id filters.
  list: async ({ projectId, unreadOnly = false, limit = 50, offset = 0 } = {}) => {
    const params = { limit, offset };
    if (unreadOnly) params.unread_only = true;
    if (projectId) params.project_id = projectId;
    const response = await apiClient.get('/api/notifications', { params });
    return response.data;
  },

  // GET /api/notifications/unread-count — single integer count.
  // FE polls this on a 60-second interval for the per-project
  // badge. Optional project_id scope.
  unreadCount: async ({ projectId } = {}) => {
    const params = {};
    if (projectId) params.project_id = projectId;
    const response = await apiClient.get(
      '/api/notifications/unread-count', { params },
    );
    return response.data;
  },

  // POST /api/notifications/{id}/mark-read — sets read_at=now
  // for one notification. Ownership enforced server-side; 404
  // on cross-user access.
  markRead: async (notificationId) => {
    const response = await apiClient.post(
      `/api/notifications/${notificationId}/mark-read`,
    );
    return response.data;
  },

  // POST /api/notifications/mark-all-read — bulk update for
  // the current user's unread-active notifications. Optional
  // project_id scopes to one project's inbox.
  markAllRead: async ({ projectId } = {}) => {
    const params = {};
    if (projectId) params.project_id = projectId;
    const response = await apiClient.post(
      '/api/notifications/mark-all-read', null, { params },
    );
    return response.data;
  },
};

export default apiClient;
