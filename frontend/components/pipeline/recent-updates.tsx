"use client";

import { Mail, MessageSquareText, Undo2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { STAGES } from "@/lib/pipeline";
import type { InboundMessage } from "@/lib/types";

import { describeResult } from "./message-result";

/** The latest automatic changes, each with an undo button while it's still the job's latest change. */
export function RecentUpdates({
  messages,
  onUndo
}: {
  messages: InboundMessage[];
  onUndo: (eventId: number) => void;
}) {
  return (
    <section className="panel" aria-labelledby="recent-title">
      <p className="eyebrow">RECENT AUTOMATIC UPDATES</p>
      <h2 id="recent-title" className="sr-only">
        Recent automatic updates
      </h2>
      {messages.length ? (
        <ul className="recent-list">
          {messages.map((message) => (
            <li key={message.id}>
              <span
                className="stage-dot"
                style={{ background: message.detected_status ? STAGES[message.detected_status].color : undefined }}
                aria-hidden="true"
              />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium">{describeResult(message).title}</p>
                <p className="flex items-center gap-1 truncate text-xs text-muted-foreground">
                  {message.source === "gmail" ? (
                    <Mail className="size-3" />
                  ) : (
                    <MessageSquareText className="size-3" />
                  )}
                  {message.subject || message.snippet}
                </p>
              </div>
              {message.event_id && (
                <Button variant="ghost" size="sm" onClick={() => onUndo(message.event_id!)}>
                  <Undo2 /> Undo
                </Button>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">
          Nothing yet. Connect Gmail or paste a recruiter message and changes will appear here.
        </p>
      )}
    </section>
  );
}
