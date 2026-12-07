"use client";

import { Check, Loader2, Mail, MessageSquareText, X } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { JOB_STATUSES, STAGES } from "@/lib/pipeline";
import type { InboundMessage, Job, JobStatus } from "@/lib/types";

import { classifierLabel, confidenceLabel } from "./message-result";

const NEW_JOB = "new";

export interface ConfirmChoice {
  job_id?: number;
  status: JobStatus;
  create_job?: boolean;
}

function Suggestion({
  message,
  jobs,
  onConfirm,
  onDismiss
}: {
  message: InboundMessage;
  jobs: Job[];
  onConfirm: (message: InboundMessage, choice: ConfirmChoice) => Promise<void>;
  onDismiss: (message: InboundMessage) => Promise<void>;
}) {
  const defaultTarget = message.job_id
    ? String(message.job_id)
    : message.detected_company
      ? NEW_JOB
      : "";
  const [target, setTarget] = useState(defaultTarget);
  const [status, setStatus] = useState<JobStatus>(message.detected_status ?? "applied");
  const [busy, setBusy] = useState(false);

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    try {
      await action();
    } finally {
      setBusy(false);
    }
  };

  return (
    <article className="suggestion">
      <div className="suggestion-head">
        {message.source === "gmail" ? <Mail className="size-4" /> : <MessageSquareText className="size-4" />}
        <div className="min-w-0">
          <p className="truncate font-semibold">{message.subject || message.sender || "Pasted message"}</p>
          {message.subject && message.sender && (
            <p className="truncate text-xs text-muted-foreground">{message.sender}</p>
          )}
        </div>
        <Badge variant="secondary" className="ml-auto shrink-0">
          {confidenceLabel(message.confidence)}
        </Badge>
      </div>
      <p className="suggestion-snippet">{message.snippet}</p>
      {message.reason && (
        <p className="text-xs text-muted-foreground">
          {classifierLabel(message.classifier)}: {message.reason}
        </p>
      )}
      <div className="suggestion-actions">
        <Select value={target} onValueChange={setTarget}>
          <SelectTrigger className="w-full sm:w-60" aria-label="Which job is this about?">
            <SelectValue placeholder="Which job is this about?" />
          </SelectTrigger>
          <SelectContent>
            {message.detected_company && (
              <SelectItem value={NEW_JOB}>New job: {message.detected_company}</SelectItem>
            )}
            {jobs.map((job) => (
              <SelectItem key={job.id} value={String(job.id)}>
                {job.company} · {job.role}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select value={status} onValueChange={(value) => setStatus(value as JobStatus)}>
          <SelectTrigger className="w-full sm:w-40" aria-label="Stage">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {JOB_STATUSES.map((value) => (
              <SelectItem key={value} value={value}>
                {STAGES[value].label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <div className="flex gap-2 sm:ml-auto">
          <Button
            variant="outline"
            disabled={busy}
            onClick={() => run(() => onDismiss(message))}
            aria-label="Dismiss suggestion"
          >
            <X /> Dismiss
          </Button>
          <Button
            disabled={busy || !target}
            onClick={() =>
              run(() =>
                onConfirm(
                  message,
                  target === NEW_JOB ? { status, create_job: true } : { status, job_id: Number(target) }
                )
              )
            }
          >
            {busy ? <Loader2 className="animate-spin" /> : <Check />} Confirm
          </Button>
        </div>
      </div>
    </article>
  );
}

/** Detections the system wasn't sure about. The user confirms, corrects or dismisses each one. */
export function ReviewQueue({
  messages,
  jobs,
  onConfirm,
  onDismiss
}: {
  messages: InboundMessage[];
  jobs: Job[];
  onConfirm: (message: InboundMessage, choice: ConfirmChoice) => Promise<void>;
  onDismiss: (message: InboundMessage) => Promise<void>;
}) {
  if (!messages.length) return null;
  return (
    <section className="panel review-panel" aria-labelledby="review-title">
      <div className="panel-heading">
        <div>
          <p className="eyebrow">NEEDS YOUR REVIEW</p>
          <h2 id="review-title">
            {messages.length} {messages.length === 1 ? "update" : "updates"} to confirm
          </h2>
        </div>
      </div>
      <div className="grid gap-3">
        {messages.map((message) => (
          <Suggestion
            key={message.id}
            message={message}
            jobs={jobs}
            onConfirm={onConfirm}
            onDismiss={onDismiss}
          />
        ))}
      </div>
    </section>
  );
}
