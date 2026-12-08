"use client";

import { BarChart3, Loader2, Table2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { getTimeline } from "@/lib/api";
import type { Timeline, WeekActivity } from "@/lib/types";
import { cn } from "@/lib/utils";

const RANGES = [
  { weeks: 8, label: "8 weeks" },
  { weeks: 12, label: "12 weeks" },
  { weeks: 26, label: "6 months" }
] as const;

// Two series, in the validated categorical order (slot 1, slot 2). Colours live in globals.css
// as --series-1/--series-2 with separate light and dark steps.
const SERIES = [
  { key: "applied", label: "Applied", color: "var(--series-1)" },
  { key: "responses", label: "Heard back", color: "var(--series-2)" }
] as const;

const HEIGHT = 220;
const MARGIN = { top: 18, right: 8, bottom: 28, left: 34 };
const MAX_BAR = 24; // columns never fill their slot
const GAP = 2; // surface gap between the two columns of a week
const TOOLTIP_WIDTH = 180;

function parseDay(iso: string) {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year!, month! - 1, day!);
}

const shortDate = (iso: string) => parseDay(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

function weekRange(iso: string) {
  const start = parseDay(iso);
  const end = new Date(start);
  end.setDate(start.getDate() + 6);
  const fmt = (date: Date) => date.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
  return `${fmt(start)} – ${fmt(end)}`;
}

/** A clean axis: 0 to a round top, in at most ~4 steps of 1, 2, 5, 10, 20, ... */
function niceScale(max: number) {
  if (max <= 0) return { top: 4, step: 1 };
  const rough = max / 4;
  const magnitude = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((m) => m * magnitude).find((s) => s >= rough) ?? 10 * magnitude;
  const niceStep = Math.max(1, step);
  return { top: Math.ceil(max / niceStep) * niceStep, step: niceStep };
}

/** A column with a 4px rounded data-end and a square base. */
function columnPath(x: number, y: number, width: number, height: number) {
  const r = Math.min(4, width / 2, height);
  return `M${x},${y + height}V${y + r}Q${x},${y} ${x + r},${y}H${x + width - r}Q${x + width},${y} ${x + width},${y + r}V${y + height}Z`;
}

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry!.contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

function StatTile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="stat-tile">
      <span>{label}</span>
      <strong>{value}</strong>
      {note && <small>{note}</small>}
    </div>
  );
}

function Chart({ weeks }: { weeks: WeekActivity[] }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [active, setActive] = useState<number | null>(null);
  const plotWidth = Math.max(0, width - MARGIN.left - MARGIN.right);
  const plotHeight = HEIGHT - MARGIN.top - MARGIN.bottom;
  const max = Math.max(...weeks.flatMap((week) => SERIES.map((series) => week[series.key])));
  const { top, step } = niceScale(max);
  const y = (value: number) => MARGIN.top + plotHeight - (value / top) * plotHeight;
  const band = weeks.length ? plotWidth / weeks.length : 0;
  const barWidth = Math.max(2, Math.min(MAX_BAR, (band - 10 - GAP) / 2));
  const labelEvery = Math.max(1, Math.ceil(weeks.length / Math.max(1, Math.floor(plotWidth / 58))));
  const ticks = Array.from({ length: Math.floor(top / step) + 1 }, (_, i) => i * step);
  const last = weeks.length - 1;
  const hovered = active === null ? null : weeks[active];

  return (
    <div ref={ref} className="chart-frame" onMouseLeave={() => setActive(null)}>
      {width > 0 && (
        <svg width={width} height={HEIGHT} role="img" aria-label="Applications and responses per week">
          {ticks.map((tick) => (
            <g key={tick}>
              <line x1={MARGIN.left} x2={width - MARGIN.right} y1={y(tick)} y2={y(tick)} className="chart-gridline" />
              <text x={MARGIN.left - 8} y={y(tick)} dy="0.32em" textAnchor="end" className="chart-tick">
                {tick}
              </text>
            </g>
          ))}
          {weeks.map((week, index) => {
            const bandX = MARGIN.left + index * band;
            const pairX = bandX + (band - (2 * barWidth + GAP)) / 2;
            return (
              <g key={week.week_start}>
                {active === index && (
                  <rect x={bandX} y={MARGIN.top} width={band} height={plotHeight} className="chart-hover-band" />
                )}
                {SERIES.map((series, s) => {
                  const value = week[series.key];
                  if (value === 0) return null; // a zero draws nothing
                  const x = pairX + s * (barWidth + GAP);
                  return (
                    <g key={series.key}>
                      <path d={columnPath(x, y(value), barWidth, y(0) - y(value))} fill={series.color} />
                      {index === last && (
                        <text x={x + barWidth / 2} y={y(value) - 5} textAnchor="middle" className="chart-value">
                          {value}
                        </text>
                      )}
                    </g>
                  );
                })}
                {index % labelEvery === (last % labelEvery) && (
                  <text x={bandX + band / 2} y={HEIGHT - 8} textAnchor="middle" className="chart-tick">
                    {shortDate(week.week_start)}
                  </text>
                )}
                {/* The whole week is the hover / focus target, larger than the columns. */}
                <rect
                  x={bandX}
                  y={MARGIN.top}
                  width={band}
                  height={plotHeight}
                  fill="transparent"
                  tabIndex={0}
                  aria-label={`Week of ${weekRange(week.week_start)}: ${week.applied} applied, ${week.responses} heard back`}
                  onMouseEnter={() => setActive(index)}
                  onFocus={() => setActive(index)}
                  onBlur={() => setActive(null)}
                />
              </g>
            );
          })}
          <line x1={MARGIN.left} x2={width - MARGIN.right} y1={y(0)} y2={y(0)} className="chart-baseline" />
        </svg>
      )}
      {hovered && active !== null && (
        <div
          className="chart-tooltip"
          role="status"
          style={{
            // Beside the hovered week (right of it, or left near the edge), never over the columns.
            left:
              MARGIN.left + (active + 1) * band + 8 + TOOLTIP_WIDTH <= width
                ? MARGIN.left + (active + 1) * band + 8
                : Math.max(0, MARGIN.left + active * band - 8 - TOOLTIP_WIDTH),
            top: MARGIN.top,
            width: TOOLTIP_WIDTH
          }}
        >
          <p className="font-semibold">{weekRange(hovered.week_start)}</p>
          {SERIES.map((series) => (
            <p key={series.key} className="chart-tooltip-row">
              <i style={{ background: series.color }} />
              {series.label}
              <strong>{hovered[series.key]}</strong>
            </p>
          ))}
          <p className="chart-tooltip-row">
            <i className="chart-key-blank" />
            Interviews <strong>{hovered.interviews}</strong>
          </p>
          <p className="chart-tooltip-row">
            <i className="chart-key-blank" />
            Offers <strong>{hovered.offers}</strong>
          </p>
          <p className="chart-tooltip-row">
            <i className="chart-key-blank" />
            Rejections <strong>{hovered.rejections}</strong>
          </p>
        </div>
      )}
    </div>
  );
}

function ChartTable({ weeks }: { weeks: WeekActivity[] }) {
  return (
    <div className="chart-table-wrap">
      <table className="chart-table">
        <caption className="sr-only">Applications and responses per week</caption>
        <thead>
          <tr>
            <th scope="col">Week</th>
            <th scope="col">Applied</th>
            <th scope="col">Heard back</th>
            <th scope="col">Interviews</th>
            <th scope="col">Offers</th>
            <th scope="col">Rejections</th>
          </tr>
        </thead>
        <tbody>
          {[...weeks].reverse().map((week) => (
            <tr key={week.week_start}>
              <th scope="row">{weekRange(week.week_start)}</th>
              <td>{week.applied}</td>
              <td>{week.responses}</td>
              <td>{week.interviews}</td>
              <td>{week.offers}</td>
              <td>{week.rejections}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Applications sent and answers received, week by week. `version` changes when jobs change. */
export function ActivityChart({ version }: { version: number }) {
  const [range, setRange] = useState(12);
  const [data, setData] = useState<Timeline | null>(null);
  const [failed, setFailed] = useState(false);
  const [view, setView] = useState<"chart" | "table">("chart");

  useEffect(() => {
    let current = true;
    getTimeline(range)
      .then((timeline) => {
        if (!current) return;
        setData(timeline);
        setFailed(false);
      })
      .catch(() => current && setFailed(true));
    return () => {
      current = false;
    };
  }, [range, version]);

  const weeks = data?.weeks ?? [];
  const sum = (key: keyof Omit<WeekActivity, "week_start">) => weeks.reduce((total, week) => total + week[key], 0);
  const applied = sum("applied");
  const responses = sum("responses");
  const empty = weeks.every((week) => SERIES.every((series) => week[series.key] === 0));

  return (
    <section className="panel activity-panel" aria-labelledby="activity-title">
      <div className="activity-head">
        <div>
          <p className="eyebrow">ACTIVITY</p>
          <h2 id="activity-title">Applications over time</h2>
        </div>
        <div className="activity-controls">
          <div className="segmented" role="radiogroup" aria-label="Time range">
            {RANGES.map((option) => (
              <button
                key={option.weeks}
                type="button"
                role="radio"
                aria-checked={range === option.weeks}
                className={cn(range === option.weeks && "segmented-selected")}
                onClick={() => setRange(option.weeks)}
              >
                {option.label}
              </button>
            ))}
          </div>
          <button
            type="button"
            className="view-switch"
            onClick={() => setView(view === "chart" ? "table" : "chart")}
            aria-label={view === "chart" ? "Show as a table" : "Show as a chart"}
            title={view === "chart" ? "Show as a table" : "Show as a chart"}
          >
            {view === "chart" ? <Table2 className="size-4" /> : <BarChart3 className="size-4" />}
          </button>
        </div>
      </div>

      {failed ? (
        <p className="text-sm text-muted-foreground">The chart couldn&apos;t be loaded. It will retry when your pipeline changes.</p>
      ) : !data ? (
        <div className="grid h-[300px] place-items-center">
          <Loader2 className="size-5 animate-spin text-muted-foreground" />
        </div>
      ) : (
        <>
          <div className="chart-tiles">
            <StatTile label="Applied" value={String(applied)} note={`in ${RANGES.find((r) => r.weeks === range)?.label}`} />
            <StatTile
              label="Heard back"
              value={String(responses)}
              note={applied ? `${Math.round((100 * Math.min(responses, applied)) / applied)}% of applications` : undefined}
            />
            <StatTile label="Interviews" value={String(sum("interviews"))} />
            <StatTile label="Offers" value={String(sum("offers"))} />
          </div>
          {empty ? (
            <p className="empty-state m-0">No applications or responses in this period yet.</p>
          ) : view === "chart" ? (
            <>
              <div className="chart-legend" aria-hidden="true">
                {SERIES.map((series) => (
                  <span key={series.key}>
                    <i style={{ background: series.color }} />
                    {series.label}
                  </span>
                ))}
              </div>
              <Chart weeks={weeks} />
            </>
          ) : (
            <ChartTable weeks={weeks} />
          )}
          <p className="text-xs text-muted-foreground">
            Weeks start on Monday ({data.timezone.replaceAll("_", " ")}). “Heard back” counts the first reply of
            any kind: review, test, interview, offer or rejection.
          </p>
        </>
      )}
    </section>
  );
}
