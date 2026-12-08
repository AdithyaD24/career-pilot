export type JobStatus =
  | "saved"
  | "applied"
  | "in_review"
  | "assessment"
  | "interview"
  | "offer"
  | "accepted"
  | "rejected"
  | "withdrawn";
export type WorkMode = "remote" | "hybrid" | "onsite";

export interface Job {
  id: number;
  company: string;
  role: string;
  location: string;
  work_mode: WorkMode | null;
  status: JobStatus;
  min_ctc: number | null;
  max_ctc: number | null;
  skills: string[];
  source_url: string;
  notes: string;
  follow_up_on: string | null;
  /** The posting's text (from a job link, or pasted), used by Tailor resume. */
  description: string;
  /** Null when the job lists no skills. */
  match_score: number | null;
  created_at: string;
  updated_at: string;
}

export interface User {
  id: number;
  email: string;
  full_name: string;
  created_at: string;
  has_password: boolean;
  google_linked: boolean;
  email_verified: boolean;
  skills: string[];
  email_reminders: boolean;
  /** IANA timezone; null until the browser reports it. */
  timezone: string | null;
  has_resume: boolean;
}

/** Returned by sign-in and refresh. The tokens are also set as httpOnly cookies. */
export interface SessionResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  csrf_token: string;
  session_expires_at: string;
  user: User;
}

export interface DeviceSession {
  id: number;
  user_agent: string;
  ip_address: string;
  created_at: string;
  last_used_at: string;
  current: boolean;
}

export type JobInput = Omit<Job, "id" | "match_score" | "created_at" | "updated_at">;

export interface JobPage {
  items: Job[];
  total: number;
  limit: number;
  offset: number;
}

export interface Analytics {
  total: number;
  active: number;
  interviews: number;
  offers: number;
  average_match: number;
  /** Percent of applications that got any answer. */
  response_rate: number;
  pipeline: Record<JobStatus, number>;
}


export type MessageOutcome =
  | "applied"
  | "created"
  | "suggested"
  | "confirmed"
  | "dismissed"
  | "no_change"
  | "ignored";

/** An email or pasted message the backend classified. */
export interface InboundMessage {
  id: number;
  source: MessageSource;
  sender: string;
  subject: string;
  snippet: string;
  received_at: string;
  detected_status: JobStatus | null;
  detected_company: string;
  detected_role: string;
  confidence: number;
  classifier: string;
  reason: string;
  outcome: MessageOutcome;
  job_id: number | null;
  job_company: string | null;
  job_role: string | null;
  /** Set when the change this message made can still be undone. */
  event_id: number | null;
}

export interface InboundMessagePage {
  items: InboundMessage[];
  total: number;
}

export interface JobEvent {
  id: number;
  job_id: number;
  from_status: JobStatus | null;
  to_status: JobStatus;
  source: "manual" | "message" | "undo" | "import";
  message_id: number | null;
  message_subject: string | null;
  undone: boolean;
  can_undo: boolean;
  created_at: string;
}

export type MailProvider = "gmail" | "outlook" | "imap";
export type MessageSource = MailProvider | "paste";

export interface MailboxStatus {
  provider: MailProvider;
  label: string;
  /** Configured on this server. */
  available: boolean;
  connected: boolean;
  account_email: string | null;
  host: string | null;
  last_synced_at: string | null;
  last_error: string;
  messages_processed: number;
  syncing: boolean;
}

export interface IntegrationsStatus {
  mailboxes: MailboxStatus[];
  ai_enabled: boolean;
  ai_model: string | null;
}

export interface WeekActivity {
  week_start: string;
  applied: number;
  responses: number;
  interviews: number;
  offers: number;
  rejections: number;
}

export interface Timeline {
  timezone: string;
  weeks: WeekActivity[];
}

export interface ImportResult {
  dry_run: boolean;
  total_rows: number;
  ready: number;
  created: number;
  duplicates: number;
  invalid: number;
  errors: { row: number; message: string }[];
  unknown_columns: string[];
  preview: { company: string; role: string; status: JobStatus }[];
}

export interface JobDraft {
  source_url: string;
  company: string;
  role: string;
  location: string;
  work_mode: WorkMode | null;
  min_ctc: number | null;
  max_ctc: number | null;
  skills: string[];
  description: string;
  found: string[];
  source: string;
}

export interface Resume {
  text: string;
  updated_at: string | null;
}

/** How a resume lines up with one job, and what to change. */
export interface TailorResult {
  source: "ai" | "rules";
  model: string | null;
  matched_skills: string[];
  missing_skills: string[];
  summary: string;
  suggestions: string[];
  notes: string[];
}
