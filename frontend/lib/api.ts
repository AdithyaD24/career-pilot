import { clearToken, getToken } from "./auth";
import type {
  Analytics,
  GmailStatus,
  InboundMessage,
  InboundMessagePage,
  Job,
  JobEvent,
  JobInput,
  JobPage,
  JobStatus,
  MessageOutcome,
  Token,
  User
} from "./types";

// NEXT_PUBLIC_* variables are inlined into the browser bundle at BUILD time,
// so set this before `npm run build` (the Dockerfile takes it as a build arg).
const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
const API_BASE = `${API_URL}/api/v1`;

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

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const token = getToken();
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options?.headers
    },
    cache: "no-store"
  });
  if (response.status === 401 && token) {
    // Expired or revoked token: forget it so the app sends the user back to /login.
    clearToken();
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(describeError(body, response.status), response.status);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

// Login uses the OAuth2 password flow: a form-encoded body with `username` (the email) and `password`.
export const login = (email: string, password: string) =>
  request<Token>("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ username: email, password })
  });
export const register = (email: string, fullName: string, password: string) =>
  request<Token>("/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, full_name: fullName, password })
  });
export const getMe = () => request<User>("/auth/me");
/** Exchange the ID token from Google's button for our own access token. */
export const googleLogin = (credential: string) =>
  request<Token>("/auth/google", { method: "POST", body: JSON.stringify({ credential }) });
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
