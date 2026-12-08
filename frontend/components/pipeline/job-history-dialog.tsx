"use client";

import { Loader2, Mail, Undo2, UserRound } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { getJobEvents } from "@/lib/api";
import { STAGES, stageLabel } from "@/lib/pipeline";
import type { Job, JobEvent } from "@/lib/types";

const SOURCE_TEXT: Record<JobEvent["source"], string> = {
  manual: "Changed by you",
  message: "From a message",
  undo: "Undone",
  import: "Imported from CSV"
};

/** Timeline of a job's stage changes, newest first. */
export function JobHistoryDialog({
  job,
  onOpenChange,
  onUndo
}: {
  job: Job | null;
  onOpenChange: (open: boolean) => void;
  onUndo: (eventId: number) => Promise<void>;
}) {
  const [events, setEvents] = useState<JobEvent[] | null>(null);

  const jobId = job?.id;
  const jobStatus = job?.status;
  useEffect(() => {
    if (jobId === undefined) return;
    let active = true;
    setEvents(null);
    getJobEvents(jobId)
      .then((data) => active && setEvents(data))
      .catch(() => active && setEvents([]));
    return () => {
      active = false;
    };
  }, [jobId, jobStatus]); // reload after an undo changes the status

  return (
    <Dialog open={job !== null} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[85vh] grid-rows-[auto_minmax(0,1fr)] sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="font-heading text-xl font-extrabold">History</DialogTitle>
          <DialogDescription>{job && `${job.role} at ${job.company}`}</DialogDescription>
        </DialogHeader>
        <div className="-mx-4 overflow-y-auto px-4">
          {events === null ? (
            <Loader2 className="mx-auto my-6 size-5 animate-spin text-muted-foreground" />
          ) : events.length === 0 ? (
            <p className="py-4 text-sm text-muted-foreground">No history recorded yet.</p>
          ) : (
            <ol className="timeline">
              {events.map((event) => (
                <li key={event.id} className={event.undone ? "opacity-50" : ""}>
                  <span
                    className="stage-dot"
                    style={{ background: STAGES[event.to_status].color }}
                    aria-hidden="true"
                  />
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium">
                      {event.from_status
                        ? `${stageLabel(event.from_status)} → ${stageLabel(event.to_status)}`
                        : `Added as ${stageLabel(event.to_status)}`}
                      {event.undone && " (undone)"}
                    </p>
                    <p className="flex items-center gap-1 text-xs text-muted-foreground">
                      {event.source === "message" ? <Mail className="size-3" /> : <UserRound className="size-3" />}
                      {SOURCE_TEXT[event.source]}
                      {event.message_subject && `: ${event.message_subject}`} ·{" "}
                      {new Date(event.created_at).toLocaleString("en-IN", {
                        dateStyle: "medium",
                        timeStyle: "short"
                      })}
                    </p>
                  </div>
                  {event.can_undo && (
                    <Button variant="ghost" size="sm" onClick={() => onUndo(event.id)}>
                      <Undo2 /> Undo
                    </Button>
                  )}
                </li>
              ))}
            </ol>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
