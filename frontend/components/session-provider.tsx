"use client";

import { Clock, Loader2, LogIn, LogOut, WifiOff } from "lucide-react";
import { toast } from "sonner";
import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useRef, useState, useSyncExternalStore } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle
} from "@/components/ui/dialog";
import { logout, OFFLINE_MESSAGE } from "@/lib/api";
import {
  applySession,
  markAnonymous,
  markExpired,
  markLoading,
  markOffline,
  refreshSession,
  type SessionState,
  sessionStore,
  setUser
} from "@/lib/session";
import { loginHref, nextPath } from "@/lib/redirect";
import type { SessionResponse, User } from "@/lib/types";

/** Renew this long before the access token expires. */
const RENEW_BEFORE_MS = 60_000;
/** With no clicks or typing for this long, ask "Still there?" instead of renewing silently. */
const IDLE_AFTER_MS = 10 * 60_000;

interface SessionContextValue extends SessionState {
  signIn: (session: SessionResponse) => void;
  signOut: () => Promise<void>;
  setUser: (user: User) => void;
}

const SessionContext = createContext<SessionContextValue | null>(null);

export function useSession() {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used inside <SessionProvider>");
  return value;
}

/** Retry waits on page load when the API doesn't answer, before showing "can't connect". */
const LOAD_RETRY_DELAYS_MS = [1_000, 3_000];

/** On page load: are we signed in? (The cookies are httpOnly, so ask the API.) */
async function checkSession() {
  for (let attempt = 0; ; attempt++) {
    const result = await refreshSession();
    if (result === "renewed") return;
    if (result === "ended") {
      markAnonymous();
      return;
    }
    const delay = LOAD_RETRY_DELAYS_MS[attempt];
    if (delay === undefined) {
      markOffline(); // keep the sign-in hint: the session is probably fine
      return;
    }
    await new Promise((resolve) => window.setTimeout(resolve, delay));
  }
}

/** Redirects to /login when nobody is signed in; renders nothing until the session is known. */
export function RequireAuth({ children }: { children: React.ReactNode }) {
  const { status } = useSession();
  const router = useRouter();
  useEffect(() => {
    if (status === "anonymous") router.replace(loginHref()); // come back here after signing in
  }, [status, router]);
  if (status === "offline") {
    return (
      <div className="grid min-h-screen place-items-center p-6">
        <div className="grid max-w-sm justify-items-center gap-3 text-center">
          <WifiOff className="size-6 text-muted-foreground" aria-hidden />
          <p className="font-semibold">Couldn&apos;t reach CareerPilot</p>
          <p className="text-sm text-muted-foreground">
            Check your connection. You&apos;re still signed in; nothing was lost.
          </p>
          <Button
            onClick={() => {
              markLoading();
              void checkSession();
            }}
          >
            Try again
          </Button>
        </div>
      </div>
    );
  }
  if (status === "loading" || status === "anonymous") {
    return (
      <div className="grid min-h-screen place-items-center text-muted-foreground">
        <Loader2 className="size-6 animate-spin" aria-label="Loading" />
      </div>
    );
  }
  return <>{children}</>;
}

/** For /login and /register: a signed-in visitor goes straight to the dashboard. */
export function useRedirectIfSignedIn() {
  const { status } = useSession();
  const router = useRouter();
  useEffect(() => {
    if (status === "authenticated") router.replace(nextPath());
  }, [status, router]);
}

type Prompt = null | "idle" | "paused" | "ended";

function minutesLeft(ms: number) {
  const seconds = Math.max(0, Math.round(ms / 1000));
  return seconds >= 60 ? `${Math.round(seconds / 60)} min` : `${seconds} s`;
}

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const state = useSyncExternalStore(sessionStore.subscribe, sessionStore.getState, sessionStore.getState);
  const router = useRouter();
  const [prompt, setPrompt] = useState<Prompt>(null);
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const lastActivity = useRef(Date.now());

  // On page load: are we signed in? (The cookies are httpOnly, so ask the API.)
  useEffect(() => {
    if (sessionStore.getState().status !== "loading") return;
    if (!sessionStore.hasHint()) {
      markAnonymous();
      return;
    }
    void checkSession();
  }, []);

  // Remember when the user last did something.
  useEffect(() => {
    const touch = () => {
      lastActivity.current = Date.now();
    };
    const events = ["pointerdown", "keydown", "wheel", "touchstart"] as const;
    events.forEach((name) => window.addEventListener(name, touch, { passive: true }));
    return () => events.forEach((name) => window.removeEventListener(name, touch));
  }, []);

  // Shortly before the access token expires: renew silently if the user is active,
  // otherwise ask. If nobody answers, the session "pauses" until they click Continue.
  const { status, accessExpiresAt, accessLifetime } = state;
  useEffect(() => {
    if (status !== "authenticated" || !accessExpiresAt) return;
    // Renew a minute early, or halfway through for very short tokens (never in a tight loop).
    const renewAt = accessExpiresAt - Math.min(RENEW_BEFORE_MS, (accessLifetime ?? 0) / 2);
    const timer = window.setTimeout(async () => {
      if (Date.now() - lastActivity.current < IDLE_AFTER_MS) {
        // Offline: leave it; the next request (or the prompt at expiry) tries again.
        if ((await refreshSession()) === "ended") markExpired();
      } else {
        setNow(Date.now()); // start the countdown from the right time
        setPrompt("idle");
      }
    }, Math.max(0, renewAt - Date.now()));
    return () => window.clearTimeout(timer);
  }, [status, accessExpiresAt, accessLifetime]);

  // Countdown while the "Still there?" prompt is open.
  useEffect(() => {
    if (prompt !== "idle") return;
    const tick = window.setInterval(() => {
      setNow(Date.now());
      if (accessExpiresAt && Date.now() >= accessExpiresAt) setPrompt("paused");
    }, 1000);
    return () => window.clearInterval(tick);
  }, [prompt, accessExpiresAt]);

  // A request found the session over (refresh failed): say so.
  useEffect(() => {
    if (status === "expired") setPrompt("ended");
    if (status === "anonymous") setPrompt(null);
  }, [status]);

  const signIn = useCallback((session: SessionResponse) => {
    applySession(session);
    setPrompt(null);
  }, []);

  const signOut = useCallback(async () => {
    try {
      await logout();
    } catch {
      // Already signed out on the server: clearing locally is all that's left.
    }
    markAnonymous({ broadcast: true });
    router.replace("/login");
  }, [router]);

  const continueSession = async () => {
    setBusy(true);
    const result = await refreshSession();
    setBusy(false);
    if (result === "renewed") {
      lastActivity.current = Date.now();
      setPrompt(null);
    } else if (result === "ended") {
      markExpired();
      setPrompt("ended");
    } else {
      toast.error(OFFLINE_MESSAGE);
    }
  };

  const signInAgain = () => {
    setPrompt(null);
    markAnonymous({ broadcast: true });
    router.replace(loginHref());
  };

  const value: SessionContextValue = { ...state, signIn, signOut, setUser };

  return (
    <SessionContext.Provider value={value}>
      {children}
      <Dialog open={prompt !== null}>
        <DialogContent showCloseButton={false} className="sm:max-w-md" onEscapeKeyDown={(e) => e.preventDefault()} onInteractOutside={(e) => e.preventDefault()}>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 font-heading text-xl font-extrabold">
              <Clock className="size-5 text-primary" />
              {prompt === "idle" && "Still there?"}
              {prompt === "paused" && "Your session is paused"}
              {prompt === "ended" && "Your session has ended"}
            </DialogTitle>
            <DialogDescription>
              {prompt === "idle" &&
                `You've been inactive for a while. For your security, your session pauses in ${minutesLeft(
                  (accessExpiresAt ?? now) - now
                )}.`}
              {prompt === "paused" && "You were away for a while. Continue where you left off?"}
              {prompt === "ended" && "For your security, please sign in again to continue."}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            {prompt === "ended" ? (
              <Button onClick={signInAgain}>
                <LogIn /> Sign in again
              </Button>
            ) : (
              <>
                <Button variant="outline" onClick={() => void signOut()} disabled={busy}>
                  <LogOut /> Sign out
                </Button>
                <Button onClick={() => void continueSession()} disabled={busy}>
                  {busy && <Loader2 className="animate-spin" />} Continue
                </Button>
              </>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </SessionContext.Provider>
  );
}
