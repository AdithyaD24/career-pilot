// The pipeline stages, in order, with how each one is shown. Mirrors app/services/pipeline.py.
import type { JobStatus } from "./types";

export const JOB_STATUSES = [
  "saved",
  "applied",
  "in_review",
  "assessment",
  "interview",
  "offer",
  "accepted",
  "rejected",
  "withdrawn"
] as const satisfies readonly JobStatus[];

export interface StageInfo {
  label: string;
  /** Shown under the count on the stage card. */
  hint: string;
  /** CSS colour for the stage's dot and active card (a variable: it changes with the theme). */
  color: string;
  closed?: boolean;
}

export const STAGES: Record<JobStatus, StageInfo> = {
  saved: { label: "Saved", hint: "Not applied yet", color: "var(--stage-saved)" },
  applied: { label: "Applied", hint: "Waiting to hear back", color: "var(--stage-applied)" },
  in_review: { label: "In review", hint: "Shortlisted / screening", color: "var(--stage-in_review)" },
  assessment: { label: "Assessment", hint: "Tests & assignments", color: "var(--stage-assessment)" },
  interview: { label: "Interview", hint: "Talking to the team", color: "var(--stage-interview)" },
  offer: { label: "Offer", hint: "Decide and negotiate", color: "var(--stage-offer)" },
  accepted: { label: "Accepted", hint: "You said yes", color: "var(--stage-accepted)", closed: true },
  rejected: { label: "Rejected", hint: "Not this time", color: "var(--stage-rejected)", closed: true },
  withdrawn: { label: "Withdrawn", hint: "You stepped back", color: "var(--stage-withdrawn)", closed: true }
};

export const stageLabel = (status: JobStatus | null | undefined) =>
  status ? STAGES[status].label : "Unknown";
