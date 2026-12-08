// The browser side of the session.
//
// The tokens themselves live in httpOnly cookies set by the API: page scripts (and so
// any XSS bug) can't read them. What we keep here in memory is only:
//   - the signed-in user,
//   - the CSRF token, sent as X-CSRF-Token on every change (POST/PATCH/DELETE),
//   - when the access token and the whole session expire, to renew in time.
//
// refreshSession() asks the API for a new access token using the refresh cookie.
// It is "single-flight": many requests failing at once trigger only one refresh.
import { API_BASE } from "./config";
import type { SessionResponse, User } from "./types";

export type SessionStatus = "loading" | "authenticated" | "anonymous" | "expired";

export interface SessionState {
  status: SessionStatus;
  user: User | null;
  csrfToken: string | null;
  /** Epoch ms when the access token expires. */
  accessExpiresAt: number | null;
  /** How long the access token lives, in ms. */
  accessLifetime: number | null;
  /** Epoch ms when the session ends unless it is used. */
  sessionExpiresAt: number | null;
}

// A hint, not a secret: lets a page skip the refresh call when nobody is signed in.
const HINT_KEY = "careerpilot.hasSession";
const channel = typeof window !== "undefined" && "BroadcastChannel" in window
  ? new BroadcastChannel("careerpilot-session")
  : null;

let state: SessionState = {
  status: "loading",
  user: null,
  csrfToken: null,
  accessExpiresAt: null,
  accessLifetime: null,
  sessionExpiresAt: null
};
const listeners = new Set<() => void>();

function setState(next: Partial<SessionState>) {
  state = { ...state, ...next };
  listeners.forEach((listener) => listener());
}

export const sessionStore = {
  getState: () => state,
  subscribe(listener: () => void) {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
  hasHint: () => typeof window !== "undefined" && window.localStorage.getItem(HINT_KEY) === "1"
};

/** Store a session returned by sign-in or refresh. */
export function applySession(session: SessionResponse) {
  window.localStorage.setItem(HINT_KEY, "1");
  setState({
    status: "authenticated",
    user: session.user,
    csrfToken: session.csrf_token,
    accessExpiresAt: Date.now() + session.expires_in * 1000,
    accessLifetime: session.expires_in * 1000,
    sessionExpiresAt: new Date(session.session_expires_at).getTime()
  });
}

export function setUser(user: User) {
  setState({ user });
}

/** Signed out (by the user, another tab, or a password reset). */
export function markAnonymous({ broadcast = false } = {}) {
  window.localStorage.removeItem(HINT_KEY);
  setState({
    status: "anonymous",
    user: null,
    csrfToken: null,
    accessExpiresAt: null,
    accessLifetime: null,
    sessionExpiresAt: null
  });
  if (broadcast) channel?.postMessage("signed-out");
}

/** The session ended while the page was open: the UI asks the user to sign in again. */
export function markExpired() {
  window.localStorage.removeItem(HINT_KEY);
  setState({ status: "expired", csrfToken: null, accessExpiresAt: null });
}

channel?.addEventListener("message", (event) => {
  if (event.data === "signed-out" && state.status !== "anonymous") markAnonymous();
});

let inFlight: Promise<boolean> | null = null;

/** Renew the access token. Resolves true if the session is still alive. */
export function refreshSession(): Promise<boolean> {
  inFlight ??= (async () => {
    try {
      const response = await fetch(`${API_BASE}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        cache: "no-store"
      });
      if (!response.ok) return false;
      applySession((await response.json()) as SessionResponse);
      return true;
    } catch {
      return false; // network error: treat as not renewed; the caller decides what to show
    } finally {
      inFlight = null;
    }
  })();
  return inFlight;
}
