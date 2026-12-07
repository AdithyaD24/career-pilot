"use client";

import { Layers } from "lucide-react";

import { JOB_STATUSES, STAGES } from "@/lib/pipeline";
import type { JobStatus } from "@/lib/types";

export type StageFilter = JobStatus | "all";

/** One card per pipeline stage with its count. Clicking a card filters the application list. */
export function StageCards({
  counts,
  total,
  selected,
  onSelect
}: {
  counts: Record<JobStatus, number>;
  total: number;
  selected: StageFilter;
  onSelect: (stage: StageFilter) => void;
}) {
  return (
    <section className="stage-grid" aria-label="Pipeline stages">
      <button
        type="button"
        className="stage-card stage-all"
        aria-pressed={selected === "all"}
        onClick={() => onSelect("all")}
      >
        <span className="stage-name">
          <Layers className="size-3.5" /> All
        </span>
        <strong>{total}</strong>
        <small>Every opportunity</small>
      </button>
      {JOB_STATUSES.map((status) => {
        const stage = STAGES[status];
        return (
          <button
            key={status}
            type="button"
            className="stage-card"
            style={{ "--stage": stage.color } as React.CSSProperties}
            aria-pressed={selected === status}
            onClick={() => onSelect(selected === status ? "all" : status)}
          >
            <span className="stage-name">
              <i aria-hidden="true" /> {stage.label}
            </span>
            <strong>{counts[status] ?? 0}</strong>
            <small>{stage.hint}</small>
          </button>
        );
      })}
    </section>
  );
}
