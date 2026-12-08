"use client";

import {
  AlertCircle,
  CalendarClock,
  ChevronDown,
  Compass,
  Download,
  ExternalLink,
  History,
  Inbox,
  IndianRupee,
  Loader2,
  LogOut,
  MailWarning,
  MapPin,
  Pencil,
  Plus,
  Search,
  Settings,
  Sparkles,
  Trash2,
  Upload,
  WandSparkles
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import { JobFormDialog } from "@/components/job-form-dialog";
import { ActivityChart } from "@/components/pipeline/activity-chart";
import { ImportDialog } from "@/components/pipeline/import-dialog";
import { AutomationCard } from "@/components/pipeline/mail-card";
import { JobHistoryDialog } from "@/components/pipeline/job-history-dialog";
import { describeResult } from "@/components/pipeline/message-result";
import { PasteMessageDialog } from "@/components/pipeline/paste-message-dialog";
import { RecentUpdates } from "@/components/pipeline/recent-updates";
import { type ConfirmChoice, ReviewQueue } from "@/components/pipeline/review-queue";
import { StageCards, type StageFilter } from "@/components/pipeline/stage-cards";
import { TailorDialog } from "@/components/pipeline/tailor-dialog";
import { RequireAuth, useSession } from "@/components/session-provider";
import { ThemeToggle } from "@/components/theme-toggle";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle
} from "@/components/ui/dialog";
import { InputGroup, InputGroupAddon, InputGroupInput } from "@/components/ui/input-group";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import {
  ApiError,
  browserTimezone,
  confirmMessage,
  deleteJob,
  dismissMessage,
  exportJobs,
  getAnalytics,
  getIntegrations,
  getJobs,
  getMessages,
  resendVerification,
  undoEvent,
  updateProfile,
  updateStatus
} from "@/lib/api";
import { JOB_STATUSES, STAGES } from "@/lib/pipeline";
import type { Analytics, InboundMessage, IntegrationsStatus, Job, JobStatus } from "@/lib/types";

const PAGE_SIZE = 50;

function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]!.toUpperCase())
    .join("");
}

const EMPTY_COUNTS = Object.fromEntries(JOB_STATUSES.map((status) => [status, 0])) as Record<
  JobStatus,
  number
>;

function Logo() {
  return (
    <div className="brand">
      <span className="logo-mark">
        <Compass className="size-5" />
      </span>
      <span>CareerPilot</span>
    </div>
  );
}

/** A 401 means the session ended: the session dialog already asks the user to sign in. */
function isSessionError(err: unknown) {
  return err instanceof ApiError && err.status === 401;
}

function localToday() {
  const now = new Date();
  return new Date(now.getFullYear(), now.getMonth(), now.getDate());
}

/** "Follow up today", "2 days overdue", "in 3 days"; null when there is nothing to show. */
function followUp(job: Job): { text: string; due: boolean } | null {
  if (!job.follow_up_on || STAGES[job.status].closed) return null;
  const [year, month, day] = job.follow_up_on.split("-").map(Number);
  const days = Math.round((new Date(year!, month! - 1, day!).getTime() - localToday().getTime()) / 86_400_000);
  if (days < 0) return { text: `Follow-up ${-days} day${days === -1 ? "" : "s"} overdue`, due: true };
  if (days === 0) return { text: "Follow up today", due: true };
  return { text: `Follow up in ${days} day${days === 1 ? "" : "s"}`, due: false };
}

function ctcText(job: Job) {
  if (job.min_ctc === null && job.max_ctc === null) return null;
  if (job.min_ctc === null || job.max_ctc === null || job.min_ctc === job.max_ctc) {
    return `${job.min_ctc ?? job.max_ctc} LPA`;
  }
  return `${job.min_ctc}–${job.max_ctc} LPA`;
}

function JobRow({
  job,
  onStatus,
  onDelete,
  onHistory,
  onEdit,
  onTailor
}: {
  job: Job;
  onStatus: (id: number, status: JobStatus) => void;
  onDelete: (job: Job) => void;
  onHistory: (job: Job) => void;
  onEdit: (job: Job) => void;
  onTailor: (job: Job) => void;
}) {
  const ctc = ctcText(job);
  const reminder = followUp(job);
  const details = [
    job.location && (
      <>
        <MapPin className="size-3.5" /> {job.location}
      </>
    ),
    job.work_mode,
    ctc && (
      <>
        <IndianRupee className="size-3.5" /> {ctc}
      </>
    )
  ].filter(Boolean);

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
          {job.match_score !== null && (
            <span className={`score ${job.match_score >= 85 ? "score-high" : ""}`}>
              {job.match_score}% match
            </span>
          )}
        </div>
        {details.length > 0 && (
          <p className="meta">
            {details.map((detail, index) => (
              <span key={index} className="contents">
                {index > 0 && <i />}
                {detail}
              </span>
            ))}
          </p>
        )}
        {reminder && (
          <p className={`follow-up ${reminder.due ? "follow-up-due" : ""}`}>
            <CalendarClock className="size-3.5" /> {reminder.text}
          </p>
        )}
        {job.skills.length > 0 && (
          <div className="skill-list">
            {job.skills.slice(0, 5).map((skill) => (
              <span key={skill}>{skill}</span>
            ))}
          </div>
        )}
      </div>
      <div className="row-actions">
        <Select value={job.status} onValueChange={(value) => onStatus(job.id, value as JobStatus)}>
          <SelectTrigger className="w-36 bg-card" aria-label={`Stage for ${job.role} at ${job.company}`}>
            <span className="stage-dot" style={{ background: STAGES[job.status].color }} aria-hidden="true" />
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {JOB_STATUSES.map((status) => (
              <SelectItem key={status} value={status}>
                {STAGES[status].label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Button
          variant="outline"
          size="icon"
          onClick={() => onEdit(job)}
          aria-label={`Edit ${job.role} at ${job.company}`}
        >
          <Pencil />
        </Button>
        <Button
          variant="outline"
          size="icon"
          onClick={() => onTailor(job)}
          aria-label={`Tailor resume for ${job.role} at ${job.company}`}
          title="Tailor resume"
        >
          <WandSparkles />
        </Button>
        <Button
          variant="outline"
          size="icon"
          onClick={() => onHistory(job)}
          aria-label={`History of ${job.role} at ${job.company}`}
        >
          <History />
        </Button>
        {job.source_url && (
          <Button variant="outline" size="icon" asChild>
            <a href={job.source_url} target="_blank" rel="noreferrer" aria-label="Open job listing">
              <ExternalLink />
            </a>
          </Button>
        )}
        <Button
          variant="outline"
          size="icon"
          className="hover:border-destructive/40 hover:bg-destructive/10 hover:text-destructive"
          onClick={() => onDelete(job)}
          aria-label={`Delete ${job.role} at ${job.company}`}
        >
          <Trash2 />
        </Button>
      </div>
    </article>
  );
}

export default function DashboardPage() {
  return (
    <RequireAuth>
      <Dashboard />
    </RequireAuth>
  );
}

function Dashboard() {
  const { user, setUser, signOut } = useSession();
  const [jobs, setJobs] = useState<Job[]>([]);
  const [jobTotal, setJobTotal] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [chartVersion, setChartVersion] = useState(0);
  const [analytics, setAnalytics] = useState<Analytics | null>(null);
  const [suggestions, setSuggestions] = useState<InboundMessage[]>([]);
  const [recent, setRecent] = useState<InboundMessage[]>([]);
  const [mail, setMail] = useState<IntegrationsStatus | null>(null);
  const [filter, setFilter] = useState<StageFilter>("all");
  const [query, setQuery] = useState("");
  // The search box filters on the server (all jobs, not just the loaded page), a moment after typing stops.
  const [search, setSearch] = useState("");
  useEffect(() => {
    const timer = window.setTimeout(() => setSearch(query.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [query]);
  const loaded = useRef(PAGE_SIZE); // how many jobs the list shows; "Load more" raises it
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingJob, setEditingJob] = useState<Job | null>(null);
  const [pasteOpen, setPasteOpen] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<Job | null>(null);
  const [historyJob, setHistoryJob] = useState<Job | null>(null);
  const [tailoringJob, setTailoringJob] = useState<Job | null>(null);
  // A job link handed over by the browser extension or bookmarklet (/?add=<url>).
  const [linkToAdd, setLinkToAdd] = useState("");
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const link = params.get("add");
    if (!link) return;
    window.history.replaceState(null, "", window.location.pathname); // a reload shouldn't add it again
    if (/^https?:\/\//i.test(link) && link.length <= 500) {
      setLinkToAdd(link);
      setDialogOpen(true);
    }
  }, []);
  const today = useMemo(
    () =>
      new Date()
        .toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" })
        .toUpperCase(),
    []
  );

  const jobQuery = useMemo(
    () => ({ status: filter === "all" ? undefined : filter, search: search || undefined }),
    [filter, search]
  );

  /** Reload everything the automatic pipeline can change. Keeps as many jobs loaded as before. */
  const refresh = useCallback(async () => {
    const [jobData, analyticsData, pending, latest] = await Promise.all([
      getJobs({ ...jobQuery, limit: Math.min(200, loaded.current) }),
      getAnalytics(),
      getMessages(["suggested"], 50),
      getMessages(["applied", "created", "confirmed"], 6)
    ]);
    setJobs(jobData.items);
    setJobTotal(jobData.total);
    setAnalytics(analyticsData);
    setSuggestions(pending.items);
    setRecent(latest.items);
    setChartVersion((version) => version + 1);
  }, [jobQuery]);

  const loadMore = async () => {
    setLoadingMore(true);
    try {
      const page = await getJobs({ ...jobQuery, limit: PAGE_SIZE, offset: jobs.length });
      const known = new Set(jobs.map((job) => job.id));
      setJobs((current) => [...current, ...page.items.filter((job) => !known.has(job.id))]);
      setJobTotal(page.total);
      loaded.current = jobs.length + page.items.length;
    } catch (err) {
      if (!isSessionError(err)) toast.error("Could not load more opportunities");
    } finally {
      setLoadingMore(false);
    }
  };

  // A new filter or search starts again from the first page.
  const firstLoad = useRef(true);
  useEffect(() => {
    if (firstLoad.current) {
      firstLoad.current = false;
      return;
    }
    loaded.current = PAGE_SIZE;
    getJobs({ ...jobQuery, limit: PAGE_SIZE })
      .then((page) => {
        setJobs(page.items);
        setJobTotal(page.total);
      })
      .catch(() => undefined);
  }, [jobQuery]);

  // Accounts created before timezones existed: take this device's, once.
  useEffect(() => {
    const timezone = browserTimezone();
    if (user && user.timezone === null && timezone) {
      updateProfile({ timezone }).then(setUser).catch(() => undefined);
    }
  }, [user, setUser]);

  const softRefresh = useCallback(() => {
    refresh().catch(() => undefined); // non-critical; a failed session shows its own dialog
  }, [refresh]);

  useEffect(() => {
    const loadData = async () => {
      try {
        await refresh();
        setError("");
        setMail(await getIntegrations().catch(() => null));
      } catch (err) {
        if (isSessionError(err)) return;
        setError("The API is unavailable. Check that the FastAPI service is running.");
      } finally {
        setLoading(false);
      }
    };
    void loadData();
    // Only on first load; filters reload the list on their own (above).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // While a mailbox syncs in the background, poll until it's done, then show the results.
  const syncing = mail?.mailboxes.some((mailbox) => mailbox.syncing) ?? false;
  useEffect(() => {
    if (!syncing) return;
    const timer = window.setInterval(async () => {
      try {
        const status = await getIntegrations();
        setMail(status);
        if (!status.mailboxes.some((mailbox) => mailbox.syncing)) softRefresh();
      } catch {
        // Try again on the next tick.
      }
    }, 3000);
    return () => window.clearInterval(timer);
  }, [syncing, softRefresh]);

  // The server already filtered; filtering again hides a job the moment its stage changes.
  const visibleJobs = useMemo(() => {
    const needle = query.toLowerCase();
    return jobs.filter(
      (job) =>
        (filter === "all" || job.status === filter) &&
        `${job.company} ${job.role} ${job.skills.join(" ")}`.toLowerCase().includes(needle)
    );
  }, [filter, jobs, query]);

  const handleSaved = (job: Job, created: boolean) => {
    setJobs((current) => (created ? [job, ...current] : current.map((item) => (item.id === job.id ? job : item))));
    if (created) setJobTotal((total) => total + 1);
    softRefresh();
    toast.success(`${created ? "Added" : "Saved"} ${job.role} at ${job.company}`);
  };

  const resend = async () => {
    try {
      toast.success((await resendVerification()).detail);
    } catch (err) {
      if (!isSessionError(err)) toast.error(err instanceof Error ? err.message : "Could not send the email");
    }
  };

  const dueFollowUps = jobs.filter((job) => followUp(job)?.due).length;

  const undo = async (eventId: number) => {
    try {
      const { job } = await undoEvent(eventId);
      toast.success(job ? `Undone: back to ${STAGES[job.status].label}` : "Undone: the job was removed");
      if (!job) setHistoryJob(null);
      else setHistoryJob((current) => (current?.id === job.id ? job : current));
      await refresh();
    } catch (err) {
      if (isSessionError(err)) return;
      toast.error(err instanceof Error ? err.message : "Could not undo");
    }
  };

  const handleProcessed = (message: InboundMessage) => {
    const { title, kind } = describeResult(message);
    const eventId = message.event_id;
    const options = eventId ? { action: { label: "Undo", onClick: () => void undo(eventId) } } : {};
    if (kind === "success") toast.success(title, options);
    else toast.info(title);
    softRefresh();
  };

  const handleConfirm = async (message: InboundMessage, choice: ConfirmChoice) => {
    try {
      handleProcessed(await confirmMessage(message.id, choice));
    } catch (err) {
      if (isSessionError(err)) return;
      toast.error(err instanceof Error ? err.message : "Could not apply the update");
    }
  };

  const handleDismiss = async (message: InboundMessage) => {
    try {
      await dismissMessage(message.id);
      setSuggestions((current) => current.filter((item) => item.id !== message.id));
    } catch (err) {
      if (isSessionError(err)) return;
      toast.error(err instanceof Error ? err.message : "Could not dismiss");
    }
  };

  const confirmDelete = async () => {
    const job = pendingDelete;
    if (!job) return;
    setPendingDelete(null);
    const previous = jobs;
    setJobs((current) => current.filter((item) => item.id !== job.id));
    try {
      await deleteJob(job.id);
      setJobTotal((total) => Math.max(0, total - 1));
      softRefresh();
      toast.success(`Deleted ${job.role} at ${job.company}`);
    } catch (err) {
      if (isSessionError(err)) return;
      setJobs(previous);
      toast.error("The opportunity could not be deleted. Please try again.");
    }
  };

  const handleStatus = async (id: number, status: JobStatus) => {
    const previous = jobs;
    setJobs((current) => current.map((job) => (job.id === id ? { ...job, status } : job)));
    try {
      await updateStatus(id, status);
      softRefresh();
    } catch (err) {
      if (isSessionError(err)) return;
      setJobs(previous);
      toast.error("The status could not be updated. Please try again.");
    }
  };

  const filterLabel = filter === "all" ? "All applications" : STAGES[filter].label;

  const download = async () => {
    setExporting(true);
    try {
      await exportJobs();
    } catch (err) {
      if (!isSessionError(err)) toast.error("The export failed. Please try again.");
    } finally {
      setExporting(false);
    }
  };

  return (
    <main>
      <header className="topbar">
        <Logo />
        <div className="top-actions">
          {user && (
            <div className="profile-chip">
              <span aria-hidden="true">{initials(user.full_name)}</span>
              <div>
                <strong>{user.full_name}</strong>
                <small>{user.email}</small>
              </div>
            </div>
          )}
          <ThemeToggle />
          <Button variant="outline" size="icon" asChild>
            <Link href="/settings" aria-label="Settings">
              <Settings />
            </Link>
          </Button>
          <Button variant="outline" onClick={() => void signOut()}>
            <LogOut /> Sign out
          </Button>
        </div>
      </header>

      <div className="shell">
        <section className="hero">
          <div>
            <p className="eyebrow" suppressHydrationWarning>
              {today}
            </p>
            <h1>Your next role is a pipeline.</h1>
            <p className="hero-copy">
              Recruiter emails update each application&apos;s stage on their own, so you can see at a
              glance where everything stands.
            </p>
          </div>
          <Button size="lg" className="h-11 px-5" onClick={() => setDialogOpen(true)}>
            <Plus /> Add opportunity
          </Button>
        </section>

        {user && !user.email_verified && (
          <Alert className="mb-4">
            <MailWarning />
            <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
              <span>Confirm your email address ({user.email}) to get follow-up reminders.</span>
              <Button size="sm" variant="outline" onClick={() => void resend()}>
                Resend link
              </Button>
            </AlertDescription>
          </Alert>
        )}
        {user && user.skills.length === 0 && jobs.some((job) => job.skills.length > 0) && (
          <Alert className="mb-4">
            <Sparkles />
            <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
              <span>Add your skills to see how well each job matches you.</span>
              <Button size="sm" variant="outline" asChild>
                <Link href="/settings">Add skills</Link>
              </Button>
            </AlertDescription>
          </Alert>
        )}

        <StageCards
          counts={analytics?.pipeline ?? EMPTY_COUNTS}
          total={analytics?.total ?? 0}
          selected={filter}
          onSelect={setFilter}
        />
        {analytics && (
          <p className="pipeline-summary">
            <span>
              <strong>{analytics.active}</strong> active
            </span>
            <span>
              <strong>{analytics.response_rate}%</strong> response rate
            </span>
            {dueFollowUps > 0 && (
              <span className="text-[var(--orange)]">
                <strong className="text-inherit">{dueFollowUps}</strong> follow-up{dueFollowUps === 1 ? "" : "s"} due
              </span>
            )}
            {jobs.some((job) => job.match_score !== null) && (
              <span>
                <strong>{analytics.average_match}%</strong> average match
              </span>
            )}
          </p>
        )}

        <ReviewQueue
          messages={suggestions}
          jobs={jobs}
          onConfirm={handleConfirm}
          onDismiss={handleDismiss}
        />

        <div className="automation-grid">
          <AutomationCard status={mail} onStatus={setMail} onPaste={() => setPasteOpen(true)} />
          <RecentUpdates messages={recent} onUndo={(eventId) => void undo(eventId)} />
        </div>

        <ActivityChart version={chartVersion} />

        <section className="workspace">
          <div className="section-heading">
            <div>
              <p className="eyebrow">OPPORTUNITY BOARD</p>
              <h2>
                {filterLabel}{" "}
                <span className="text-base font-semibold text-muted-foreground">({jobTotal})</span>
              </h2>
            </div>
            <div className="workspace-tools">
              <Button variant="outline" onClick={() => setImportOpen(true)}>
                <Upload /> Import CSV
              </Button>
              <Button variant="outline" onClick={() => void download()} disabled={exporting}>
                {exporting ? <Loader2 className="animate-spin" /> : <Download />} Export CSV
              </Button>
            </div>
            <InputGroup className="h-10 w-full bg-card sm:w-80">
              <InputGroupAddon>
                <Search />
              </InputGroupAddon>
              <InputGroupInput
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search company, role or skill"
                aria-label="Search applications"
              />
            </InputGroup>
          </div>

          {error && (
            <Alert variant="destructive" className="mx-7 my-6 w-auto">
              <AlertCircle />
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}
          {loading ? (
            <div className="empty-state">
              <Loader2 className="mx-auto mb-2 size-5 animate-spin" />
              Loading your pipeline…
            </div>
          ) : visibleJobs.length ? (
            <div className="job-list">
              {visibleJobs.map((job) => (
                <JobRow
                  key={job.id}
                  job={job}
                  onStatus={handleStatus}
                  onDelete={setPendingDelete}
                  onHistory={setHistoryJob}
                  onEdit={setEditingJob}
                  onTailor={setTailoringJob}
                />
              ))}
              {jobs.length < jobTotal && (
                <div className="load-more">
                  <span className="text-sm text-muted-foreground">
                    Showing {jobs.length} of {jobTotal}
                  </span>
                  <Button variant="outline" onClick={() => void loadMore()} disabled={loadingMore}>
                    {loadingMore ? <Loader2 className="animate-spin" /> : <ChevronDown />} Load more
                  </Button>
                </div>
              )}
            </div>
          ) : (
            <div className="empty-state">
              <Inbox className="mx-auto mb-2 size-6" />
              {search
                ? `Nothing matches “${search}”.`
                : filter === "all"
                  ? "No opportunities yet. Add one, or import your spreadsheet."
                  : `Nothing in ${filterLabel} right now.`}
            </div>
          )}
        </section>
      </div>

      <JobFormDialog
        open={dialogOpen}
        onOpenChange={(open) => {
          setDialogOpen(open);
          if (!open) setLinkToAdd("");
        }}
        onSaved={handleSaved}
        initialLink={linkToAdd}
      />
      <JobFormDialog
        open={editingJob !== null}
        onOpenChange={(open) => !open && setEditingJob(null)}
        job={editingJob}
        onSaved={handleSaved}
      />
      <PasteMessageDialog
        open={pasteOpen}
        onOpenChange={setPasteOpen}
        onProcessed={handleProcessed}
        aiEnabled={mail?.ai_enabled ?? false}
      />
      <ImportDialog
        open={importOpen}
        onOpenChange={setImportOpen}
        onImported={(created) => {
          softRefresh();
          toast.success(`Imported ${created} opportunit${created === 1 ? "y" : "ies"}`);
        }}
      />
      <TailorDialog
        job={tailoringJob}
        hasResume={user?.has_resume ?? false}
        onOpenChange={(open) => !open && setTailoringJob(null)}
        onEditJob={(job) => {
          setTailoringJob(null);
          setEditingJob(job);
        }}
      />
      <JobHistoryDialog job={historyJob} onOpenChange={(open) => !open && setHistoryJob(null)} onUndo={undo} />

      <Dialog open={pendingDelete !== null} onOpenChange={(open) => !open && setPendingDelete(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Delete this opportunity?</DialogTitle>
            <DialogDescription>
              {pendingDelete && `${pendingDelete.role} at ${pendingDelete.company} will be removed permanently.`}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose asChild>
              <Button variant="outline">Cancel</Button>
            </DialogClose>
            <Button variant="destructive" onClick={confirmDelete}>
              <Trash2 /> Delete
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </main>
  );
}
