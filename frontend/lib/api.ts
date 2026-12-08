import { API_BASE } from "./config";
import { markExpired, refreshSession, sessionStore } from "./session";
import type {
  Analytics,
  DeviceSession,
  GmailStatus,
  InboundMessage,
  InboundMessagePage,
  Job,
  JobEvent,
  JobInput,
  JobPage,
  JobStatus,
  MessageOutcome,
  SessionResponse,
  User
} from "./types";

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number
  ) {
    super(message);
  }
}

/** FastAPI errors are {detail: string} or, for validation errors, {detail: [{loc, msg}, ...]}. */
function describeError(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item: { loc?: (string | number)[]; msg?: string }) => {
        const field = item.loc?.filter((part) => part !== "body").join(".");
        return field ? `${field}: ${item.msg}` : item.msg;
      })
      .join("; ");
  }
  if (status === 429) return "Too many attempts. Please wait a few minutes and try again.";
  return `Request failed with status ${status}`;
}

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);
// Auth routes manage the session themselves: a 401 there is a real answer, not an expired token.
const NO_RETRY = ["/auth/login", "/auth/register", "/auth/google", "/auth/refresh", "/auth/logout"];

function send(path: string, options: RequestInit | undefined): Promise<Response> {
  const method = (options?.method ?? "GET").toUpperCase();
  const csrf = sessionStore.getState().csrfToken;
  return fetch(`${API_BASE}${path}`, {
    ...options,
    // Send the session cookies (the API is on another port/subdomain of the same site).
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(csrf && !SAFE_METHODS.has(method) ? { "X-CSRF-Token": csrf } : {}),
      ...options?.headers
    },
    cache: "no-store"
  });
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  let response = await send(path, options);
  if (response.status === 401 && !NO_RETRY.some((prefix) => path.startsWith(prefix))) {
    // The access token expired: renew it with the refresh cookie and try once more.
    if (await refreshSession()) {
      response = await send(path, options);
    } else {
      markExpired(); // the session is over; the session dialog asks the user to sign in
    }
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(describeError(body, response.status), response.status);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

// Login uses the OAuth2 password flow: a form-encoded body with `username` (the email) and `password`.
export const login = (email: string, password: string) =>
  request<SessionResponse>("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ username: email, password })
  });
export const register = (email: string, fullName: string, password: string) =>
  request<SessionResponse>("/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, full_name: fullName, password })
  });
export const getMe = () => request<User>("/auth/me");
/** Exchange the ID token from Google's button for a session. */
export const googleLogin = (credential: string) =>
  request<SessionResponse>("/auth/google", { method: "POST", body: JSON.stringify({ credential }) });
export const logout = () => request<void>("/auth/logout", { method: "POST" });
export const logoutEverywhere = () => request<void>("/auth/logout-all", { method: "POST" });
export const getSessions = () => request<DeviceSession[]>("/auth/sessions");
export const revokeSession = (id: number) => request<void>(`/auth/sessions/${id}`, { method: "DELETE" });
export const updateProfile = (changes: Partial<Pick<User, "full_name" | "skills" | "email_reminders">>) =>
  request<User>("/auth/me", { method: "PATCH", body: JSON.stringify(changes) });
export const changePassword = (currentPassword: string | null, newPassword: string) =>
  request<User>("/auth/change-password", {
    method: "POST",
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword })
  });
export const deleteAccount = (password: string | null) =>
  request<void>("/auth/me", { method: "DELETE", body: JSON.stringify({ confirm: "DELETE", password }) });
export const verifyEmail = (token: string) =>
  request<{ detail: string }>("/auth/verify-email", { method: "POST", body: JSON.stringify({ token }) });
export const resendVerification = () =>
  request<{ detail: string }>("/auth/verify-email/resend", { method: "POST" });
export const forgotPassword = (email: string) =>
  request<{ detail: string }>("/auth/forgot-password", { method: "POST", body: JSON.stringify({ email }) });
export const resetPassword = (token: string, password: string) =>
  request<{ detail: string }>("/auth/reset-password", {
    method: "POST",
    body: JSON.stringify({ token, password })
  });

export const getJobs = () => request<JobPage>("/jobs?limit=200");
export const getAnalytics = () => request<Analytics>("/analytics");
export const createJob = (job: JobInput) =>
  request<Job>("/jobs", { method: "POST", body: JSON.stringify(job) });
export const updateStatus = (id: number, status: JobStatus) =>
  request<Job>(`/jobs/${id}`, { method: "PATCH", body: JSON.stringify({ status }) });
export const updateJob = (id: number, job: JobInput) =>
  request<Job>(`/jobs/${id}`, { method: "PATCH", body: JSON.stringify(job) });
export const deleteJob = (id: number) => request<void>(`/jobs/${id}`, { method: "DELETE" });

// --- Automatic pipeline ---------------------------------------------------------------------

export const pasteMessage = (body: string, subject: string, sender: string) =>
  request<InboundMessage>("/inbox/messages", {
    method: "POST",
    body: JSON.stringify({ body, subject, sender })
  });
export const getMessages = (outcomes: MessageOutcome[], limit = 20) => {
  const params = new URLSearchParams({ limit: String(limit) });
  outcomes.forEach((outcome) => params.append("outcome", outcome));
  return request<InboundMessagePage>(`/inbox/messages?${params}`);
};
export const confirmMessage = (
  id: number,
  choice: { job_id?: number; status?: JobStatus; create_job?: boolean }
) => request<InboundMessage>(`/inbox/messages/${id}/confirm`, { method: "POST", body: JSON.stringify(choice) });
export const dismissMessage = (id: number) =>
  request<InboundMessage>(`/inbox/messages/${id}/dismiss`, { method: "POST" });
export const getJobEvents = (jobId: number) => request<JobEvent[]>(`/jobs/${jobId}/events`);
export const undoEvent = (eventId: number) =>
  request<{ job: Job | null }>(`/events/${eventId}/undo`, { method: "POST" });

export const getGmail = () => request<GmailStatus>("/integrations/gmail");
export const connectGmail = (code: string) =>
  request<GmailStatus>("/integrations/gmail/connect", { method: "POST", body: JSON.stringify({ code }) });
export const syncGmail = () => request<GmailStatus>("/integrations/gmail/sync", { method: "POST" });
export const disconnectGmail = () => request<void>("/integrations/gmail", { method: "DELETE" });
