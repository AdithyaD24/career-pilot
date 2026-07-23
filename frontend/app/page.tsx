"use client";

import { useEffect, useMemo, useState } from "react";

import { getAnalytics, getJobs, updateStatus } from "../lib/api";
import type { Analytics, Job, JobStatus } from "../lib/types";

const statusLabels: Record<JobStatus, string> = {
  saved: "Saved",
  applied: "Applied",
  interview: "Interview",
  offer: "Offer",
  rejected: "Closed"
};

const statusOrder: JobStatus[] = ["saved", "applied", "interview", "offer", "rejected"];

function Logo() {
  return (
    <div className="brand">
      <span className="logo-mark">C</span>
      <span>CareerPilot</span>
    </div>
  );
}

function StatCard({
  label,
  value,
  detail,
  accent
}: {
  label: string;
  value: string | number;
  detail: string;
  accent?: boolean;
}) {
  return (
    <article className={`stat-card ${accent ? "stat-accent" : ""}`}>
      <p>{label}</p>
      <strong>{value}</strong>
      <span>{detail}</span>
    </article>
  );
}

function JobRow({
  job,
  onStatus
}: {
  job: Job;
  onStatus: (id: number, status: JobStatus) => void;
}) {
  return (
    <article className="job-row">
      <div className="company-avatar" aria-hidden="true">
        {job.company.slice(0, 1)}
      </div>
      <div className="job-main">
        <div className="job-heading">
          <div>
            <p className="company">{job.company}</p>
            <h3>{job.role}</h3>
          </div>
          <span className={`score ${job.match_score >= 85 ? "score-high" : ""}`}>
            {job.match_score}% match
          </span>
        </div>
        <p className="meta">
          {job.location} <i /> {job.work_mode} <i /> ₹{job.min_ctc}–{job.max_ctc} LPA
        </p>
        <div className="skill-list">
          {job.skills.slice(0, 5).map((skill) => (
            <span key={skill}>{skill}</span>
          ))}
        </div>
      </div>
      <div className="row-actions">
        <select
          aria-label={`Status for ${job.role} at ${job.company}`}
          value={job.status}
          onChange={(event) => onStatus(job.id, event.target.value as JobStatus)}
        >
          {statusOrder.map((status) => (
            <option key={status} value={status}>
              {statusLabels[status]}
            </option>
          ))}
        </select>
        {job.source_url && (
          <a href={job.source_url} target="_blank" rel="noreferrer" aria-label="Open job listing">
            ↗
          </a>
        )}
      </div>
    </article>
  );
}

export default function Dashboard() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [analytics, setAnalytics] = useState<Analytics | null>(null);
  const [filter, setFilter] = useState<JobStatus | "all">("all");
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadData = async () => {
    try {
      const [jobData, analyticsData] = await Promise.all([getJobs(), getAnalytics()]);
      setJobs(jobData);
      setAnalytics(analyticsData);
      setError("");
    } catch {
      setError("The API is unavailable. Start the FastAPI service on port 8000.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
  }, []);

  const visibleJobs = useMemo(() => {
    const needle = query.toLowerCase();
    return jobs.filter(
      (job) =>
        (filter === "all" || job.status === filter) &&
        `${job.company} ${job.role} ${job.skills.join(" ")}`.toLowerCase().includes(needle)
    );
  }, [filter, jobs, query]);

  const handleStatus = async (id: number, status: JobStatus) => {
    const previous = jobs;
    setJobs((current) => current.map((job) => (job.id === id ? { ...job, status } : job)));
    try {
      await updateStatus(id, status);
      const freshAnalytics = await getAnalytics();
      setAnalytics(freshAnalytics);
    } catch {
      setJobs(previous);
      setError("The status could not be updated. Please try again.");
    }
  };

  return (
    <main>
      <header className="topbar">
        <Logo />
        <div className="top-actions">
          <button className="icon-button" aria-label="Notifications">
            ◌
          </button>
          <div className="profile-chip">
            <span>AD</span>
            <div>
              <strong>Adithya</strong>
              <small>Software developer</small>
            </div>
          </div>
        </div>
      </header>

      <div className="shell">
        <section className="hero">
          <div>
            <p className="eyebrow">THURSDAY, 23 JULY</p>
            <h1>Your next role is a pipeline.</h1>
            <p className="hero-copy">
              Keep the right opportunities moving and focus your energy where the match is strongest.
            </p>
          </div>
          <button className="primary-button">＋ Add opportunity</button>
        </section>

        <section className="stats" aria-label="Application overview">
          <StatCard
            label="Active pipeline"
            value={analytics?.active ?? "—"}
            detail={`${analytics?.total ?? 0} opportunities tracked`}
          />
          <StatCard
            label="Interviews"
            value={analytics?.interviews ?? "—"}
            detail="Keep the momentum"
          />
          <StatCard
            label="Average match"
            value={analytics ? `${analytics.average_match}%` : "—"}
            detail="Based on your core stack"
            accent
          />
          <StatCard
            label="Offers"
            value={analytics?.offers ?? "—"}
            detail="Your work is paying off"
          />
        </section>

        <section className="workspace">
          <div className="section-heading">
            <div>
              <p className="eyebrow">OPPORTUNITY BOARD</p>
              <h2>Applications</h2>
            </div>
            <label className="search">
              <span>⌕</span>
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search company, role or skill"
              />
            </label>
          </div>

          <nav className="filters" aria-label="Filter applications">
            {(["all", ...statusOrder] as const).map((status) => (
              <button
                key={status}
                className={filter === status ? "active" : ""}
                onClick={() => setFilter(status)}
              >
                {status === "all" ? "All roles" : statusLabels[status]}
                <span>
                  {status === "all"
                    ? jobs.length
                    : jobs.filter((job) => job.status === status).length}
                </span>
              </button>
            ))}
          </nav>

          {error && <p className="error-banner">{error}</p>}
          {loading ? (
            <div className="empty-state">Loading your pipeline…</div>
          ) : visibleJobs.length ? (
            <div className="job-list">
              {visibleJobs.map((job) => (
                <JobRow key={job.id} job={job} onStatus={handleStatus} />
              ))}
            </div>
          ) : (
            <div className="empty-state">No opportunities match this view.</div>
          )}
        </section>
      </div>
    </main>
  );
}

