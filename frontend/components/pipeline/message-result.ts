import { stageLabel } from "@/lib/pipeline";
import type { InboundMessage } from "@/lib/types";

const jobName = (msg: InboundMessage) =>
  msg.job_company ? `${msg.job_role} at ${msg.job_company}` : msg.detected_company || "the job";

/** A one-line, human explanation of what the backend did with a message. */
export function describeResult(msg: InboundMessage): { title: string; kind: "success" | "info" } {
  const stage = stageLabel(msg.detected_status);
  switch (msg.outcome) {
    case "applied":
      return { title: `Moved ${jobName(msg)} to ${stage}`, kind: "success" };
    case "created":
      return { title: `Added ${jobName(msg)} as ${stage}`, kind: "success" };
    case "confirmed":
      return { title: `Updated ${jobName(msg)} to ${stage}`, kind: "success" };
    case "suggested":
      return { title: `Looks like "${stage}". Please confirm it under Needs your review.`, kind: "info" };
    case "no_change":
      return { title: `${jobName(msg)} is already at this stage or further. Nothing changed.`, kind: "info" };
    case "dismissed":
      return { title: "Dismissed", kind: "info" };
    default:
      return { title: "This doesn't look like an update about one of your applications.", kind: "info" };
  }
}

export const confidenceLabel = (confidence: number) => `${Math.round(confidence * 100)}% sure`;

export const classifierLabel = (classifier: string) =>
  classifier.startsWith("ollama:") ? `AI (${classifier.slice(7)})` : "Keyword rules";
