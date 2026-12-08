"use client";

import { Check, Copy, FileText, Info, Loader2, Pencil, Plus, RotateCw, WandSparkles } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle
} from "@/components/ui/dialog";
import { tailorJob } from "@/lib/api";
import type { Job, TailorResult } from "@/lib/types";

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast.success("Copied");
  } catch {
    toast.error("Couldn't copy. Select the text and copy it instead.");
  }
}

function SkillGroup({ title, skills, kind }: { title: string; skills: string[]; kind: "have" | "missing" }) {
  if (skills.length === 0) return null;
  const Icon = kind === "have" ? Check : Plus;
  return (
    <section>
      <h3 className="tailor-heading">
        {title} <span className="text-muted-foreground">({skills.length})</span>
      </h3>
      <ul className={`tailor-skills tailor-skills-${kind}`}>
        {skills.map((skill) => (
          <li key={skill}>
            <Icon className="size-3" aria-hidden="true" />
            {skill}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Compare the user's resume with one job, and show what to change. */
export function TailorDialog({
  job,
  hasResume,
  onOpenChange,
  onEditJob
}: {
  job: Job | null;
  hasResume: boolean;
  onOpenChange: (open: boolean) => void;
  onEditJob: (job: Job) => void;
}) {
  const [result, setResult] = useState<TailorResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const jobId = job?.id;
  const run = useCallback(async () => {
    if (jobId === undefined) return;
    setBusy(true);
    setError(null);
    try {
      setResult(await tailorJob(jobId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't compare your resume with this job");
    } finally {
      setBusy(false);
    }
  }, [jobId]);

  useEffect(() => {
    setResult(null);
    void run();
  }, [run]);

  const allText = result
    ? [result.summary, ...result.suggestions.map((tip) => `- ${tip}`)].filter(Boolean).join("\n")
    : "";

  return (
    <Dialog open={job !== null} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] grid-rows-[auto_minmax(0,1fr)_auto] sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 font-heading text-xl font-extrabold">
            <WandSparkles className="size-5 text-primary" aria-hidden="true" /> Tailor your resume
          </DialogTitle>
          <DialogDescription>{job && `For ${job.role} at ${job.company}`}</DialogDescription>
        </DialogHeader>

        <div className="-mx-4 grid content-start gap-5 overflow-y-auto px-4 pb-1" aria-busy={busy}>
          {busy && !result && (
            <p className="flex items-center gap-2 py-6 text-sm text-muted-foreground" role="status">
              <Loader2 className="size-4 animate-spin" /> Comparing your resume with the posting. With an AI
              model this can take up to a minute.
            </p>
          )}
          {error && (
            <p className="text-sm text-destructive" role="alert">
              {error}
            </p>
          )}

          {result && (
            <>
              {result.notes.length > 0 && (
                <ul className="tailor-notes">
                  {result.notes.map((note) => (
                    <li key={note}>
                      <Info className="size-4 shrink-0" aria-hidden="true" /> {note}
                    </li>
                  ))}
                </ul>
              )}

              {(result.matched_skills.length > 0 || result.missing_skills.length > 0) && (
                <div className="grid gap-4 sm:grid-cols-2">
                  <SkillGroup title="In your resume" skills={result.matched_skills} kind="have" />
                  <SkillGroup title="Not in your resume" skills={result.missing_skills} kind="missing" />
                </div>
              )}

              {result.summary && (
                <section>
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="tailor-heading">Suggested summary</h3>
                    <Button variant="ghost" size="sm" onClick={() => void copy(result.summary)}>
                      <Copy /> Copy
                    </Button>
                  </div>
                  <p className="tailor-summary">{result.summary}</p>
                </section>
              )}

              <section>
                <h3 className="tailor-heading">{result.source === "ai" ? "Suggested changes" : "Tips"}</h3>
                <ol className="tailor-list">
                  {result.suggestions.map((tip) => (
                    <li key={tip}>{tip}</li>
                  ))}
                </ol>
              </section>

              <p className="text-xs text-muted-foreground">
                {result.source === "ai"
                  ? `Written by ${result.model ?? "the AI model"} on your CareerPilot server. Check every line and only claim what's true.`
                  : "Standard tips, based on the skills in the posting and your resume."}
              </p>
            </>
          )}
        </div>

        <DialogFooter className="flex-wrap gap-2 sm:justify-between">
          <div className="flex flex-wrap gap-2">
            {!hasResume && (
              <Button variant="outline" asChild>
                <Link href="/settings#resume">
                  <FileText /> Add your resume
                </Link>
              </Button>
            )}
            {job && !job.description && (
              <Button variant="outline" onClick={() => onEditJob(job)}>
                <Pencil /> Add the job description
              </Button>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            {result && allText && (
              <Button variant="outline" onClick={() => void copy(allText)}>
                <Copy /> Copy all
              </Button>
            )}
            <Button variant="outline" onClick={() => void run()} disabled={busy}>
              {busy ? <Loader2 className="animate-spin" /> : <RotateCw />} Run again
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
