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
  /** CSS colour for the stage's dot and active card. */
  color: string;
  closed?: boolean;
}

export const STAGES: Record<JobStatus, StageInfo> = {
  saved: { label: "Saved", hint: "Not applied yet", color: "#8a938c" },
  applied: { label: "Applied", hint: "Waiting to hear back", color: "#3b82c4" },
  in_review: { label: "In review", hint: "Shortlisted / screening", color: "#6d63c9" },
  assessment: { label: "Assessment", hint: "Tests & assignments", color: "#b7791f" },
  interview: { label: "Interview", hint: "Talking to the team", color: "#d0622b" },
  offer: { label: "Offer", hint: "Decide and negotiate", color: "#176b42" },
  accepted: { label: "Accepted", hint: "You said yes", color: "#0f5132", closed: true },
  rejected: { label: "Rejected", hint: "Not this time", color: "#b4373a", closed: true },
  withdrawn: { label: "Withdrawn", hint: "You stepped back", color: "#6b6f6c", closed: true }
};

export const stageLabel = (status: JobStatus | null | undefined) =>
  status ? STAGES[status].label : "Unknown";
