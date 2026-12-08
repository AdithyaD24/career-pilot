"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { AlertCircle, Link2, Loader2, Plus, Save, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Controller, useForm } from "react-hook-form";

import { TextAreaField, TextField } from "@/components/form-fields";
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
import { Field, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput } from "@/components/ui/input-group";
import { createJob, jobFromLink, updateJob } from "@/lib/api";
import { JOB_STATUSES, STAGES } from "@/lib/pipeline";
import type { Job, JobDraft, JobInput } from "@/lib/types";
import { jobLinkSchema, jobSchema, type JobFormValues } from "@/lib/validation";

const WORK_MODES = [
  { value: "unspecified", label: "Not specified" },
  { value: "remote", label: "Remote" },
  { value: "hybrid", label: "Hybrid" },
  { value: "onsite", label: "On-site" }
] as const;

const STATUSES = JOB_STATUSES.map((value) => ({ value, label: STAGES[value].label }));

const EMPTY: JobFormValues = {
  company: "",
  role: "",
  location: "",
  work_mode: "unspecified",
  status: "saved",
  min_ctc: "",
  max_ctc: "",
  skills: "",
  source_url: "",
  notes: "",
  description: "",
  follow_up_on: ""
};

/** Form values (strings, as inputs hold them) for an existing job. */
function toFormValues(job: Job): JobFormValues {
  return {
    company: job.company,
    role: job.role,
    location: job.location,
    work_mode: job.work_mode ?? "unspecified",
    status: job.status,
    min_ctc: job.min_ctc === null ? "" : String(job.min_ctc),
    max_ctc: job.max_ctc === null ? "" : String(job.max_ctc),
    skills: job.skills.join(", "),
    source_url: job.source_url,
    notes: job.notes,
    description: job.description,
    follow_up_on: job.follow_up_on ?? ""
  };
}

function toInput(values: JobFormValues): JobInput {
  return {
    ...values,
    work_mode: values.work_mode === "unspecified" ? null : values.work_mode,
    min_ctc: values.min_ctc ? Number(values.min_ctc) : null,
    max_ctc: values.max_ctc ? Number(values.max_ctc) : null,
    skills: values.skills
      .split(",")
      .map((skill) => skill.trim())
      .filter(Boolean),
    follow_up_on: values.follow_up_on || null
  };
}

const FOUND_LABELS: Record<string, string> = {
  company: "company",
  role: "role",
  location: "location",
  work_mode: "work mode",
  min_ctc: "CTC",
  skills: "skills"
};

/** Paste a job posting link; the details found on the page pre-fill the form. */
function LinkLookup({ onDraft, initialUrl = "" }: { onDraft: (draft: JobDraft) => void; initialUrl?: string }) {
  const [url, setUrl] = useState(initialUrl);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const lookup = async () => {
    const parsed = jobLinkSchema.safeParse({ url });
    if (!parsed.success) {
      setMessage({ ok: false, text: parsed.error.issues[0]?.message ?? "Enter a valid link" });
      return;
    }
    setBusy(true);
    setMessage(null);
    try {
      const draft = await jobFromLink(parsed.data.url);
      onDraft(draft);
      setMessage(
        draft.found.length
          ? {
              ok: true,
              text: `Filled in ${draft.found.map((name) => FOUND_LABELS[name] ?? name).join(", ")} from ${draft.source}. Check them before saving.`
            }
          : { ok: false, text: "Couldn't find job details on that page. The link is saved; fill in the rest by hand." }
      );
    } catch (error) {
      setMessage({ ok: false, text: error instanceof Error ? error.message : "Could not read that page" });
    } finally {
      setBusy(false);
    }
  };

  // Opened with a link (from the browser extension or bookmarklet): read it straight away.
  const started = useRef(false);
  useEffect(() => {
    if (initialUrl && !started.current) {
      started.current = true;
      void lookup();
    }
  }, [initialUrl]);

  return (
    <div className="link-lookup">
      <label htmlFor="job-link" className="text-sm font-medium">
        Have a link? Fill the form from the job posting
      </label>
      <InputGroup className="mt-2">
        <InputGroupAddon>
          <Link2 />
        </InputGroupAddon>
        <InputGroupInput
          id="job-link"
          type="url"
          inputMode="url"
          placeholder="https://jobs.lever.co/…"
          value={url}
          onChange={(event) => setUrl(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault();
              void lookup();
            }
          }}
        />
        <InputGroupAddon align="inline-end">
          <InputGroupButton variant="secondary" disabled={busy} onClick={() => void lookup()}>
            {busy ? <Loader2 className="animate-spin" /> : <Sparkles />} Fill in
          </InputGroupButton>
        </InputGroupAddon>
      </InputGroup>
      {message && (
        <p role="status" className={`mt-2 text-xs ${message.ok ? "text-muted-foreground" : "text-destructive"}`}>
          {message.text}
        </p>
      )}
    </div>
  );
}

function SelectField({
  form,
  name,
  label,
  options
}: {
  form: ReturnType<typeof useForm<JobFormValues>>;
  name: "work_mode" | "status";
  label: string;
  options: ReadonlyArray<{ value: string; label: string }>;
}) {
  return (
    <Controller
      control={form.control}
      name={name}
      render={({ field, fieldState }) => (
        <Field data-invalid={fieldState.invalid}>
          <FieldLabel htmlFor={name}>{label}</FieldLabel>
          <Select value={field.value} onValueChange={field.onChange}>
            <SelectTrigger id={name} className="w-full" aria-invalid={fieldState.invalid}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {options.map((option) => (
                <SelectItem key={option.value} value={option.value}>
                  {option.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <FieldError errors={[fieldState.error]} />
        </Field>
      )}
    />
  );
}

/** Add a new job, or edit `job` when one is given. */
export function JobFormDialog({
  open,
  onOpenChange,
  job,
  onSaved,
  initialLink = ""
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  job?: Job | null;
  onSaved: (job: Job, created: boolean) => void;
  /** Start with this job link and read it (when adding). */
  initialLink?: string;
}) {
  const form = useForm<JobFormValues>({ resolver: zodResolver(jobSchema), defaultValues: EMPTY });
  const { isSubmitting, errors } = form.formState;
  const editing = Boolean(job);

  // Load the job's current values each time the dialog opens.
  useEffect(() => {
    if (open) form.reset(job ? toFormValues(job) : EMPTY);
  }, [open, job, form]);

  const applyDraft = (draft: JobDraft) => {
    const current = form.getValues();
    // Only fill what was found; keep anything the user already typed.
    const keep = (value: string, found: string) => value || found;
    form.reset({
      ...current,
      company: keep(current.company, draft.company),
      role: keep(current.role, draft.role),
      location: keep(current.location, draft.location),
      work_mode: current.work_mode === "unspecified" && draft.work_mode ? draft.work_mode : current.work_mode,
      min_ctc: keep(current.min_ctc, draft.min_ctc === null ? "" : String(draft.min_ctc)),
      max_ctc: keep(current.max_ctc, draft.max_ctc === null ? "" : String(draft.max_ctc)),
      skills: keep(current.skills, draft.skills.join(", ")),
      source_url: keep(current.source_url, draft.source_url),
      description: keep(current.description, draft.description ?? "")
    });
  };

  const onSubmit = async (values: JobFormValues) => {
    try {
      const saved = job ? await updateJob(job.id, toInput(values)) : await createJob(toInput(values));
      onSaved(saved, !job);
      onOpenChange(false);
    } catch (error) {
      form.setError("root", { message: error instanceof Error ? error.message : "Could not save" });
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      {/* Header and footer stay put; only the middle (the form) scrolls on short screens. */}
      <DialogContent className="max-h-[90vh] grid-rows-[auto_minmax(0,1fr)_auto] sm:max-w-xl">
        <DialogHeader>
          <DialogTitle className="font-heading text-xl font-extrabold">
            {editing ? "Edit opportunity" : "Add opportunity"}
          </DialogTitle>
          <DialogDescription>
            Only company and role are required. Everything else can be added later.
          </DialogDescription>
        </DialogHeader>

        <div className="-mx-4 overflow-y-auto px-4 pb-1">
          {!editing && open && <LinkLookup key={initialLink} onDraft={applyDraft} initialUrl={initialLink} />}
          <form id="job-form" onSubmit={form.handleSubmit(onSubmit)} noValidate>
            <FieldGroup className="grid gap-4 sm:grid-cols-2">
              <TextField control={form.control} name="company" label="Company" />
              <TextField control={form.control} name="role" label="Role" />
              <TextField control={form.control} name="location" label="Location (optional)" />
              <SelectField form={form} name="work_mode" label="Work mode" options={WORK_MODES} />
              <TextField control={form.control} name="min_ctc" label="Min CTC (LPA, optional)" inputMode="numeric" />
              <TextField control={form.control} name="max_ctc" label="Max CTC (LPA, optional)" inputMode="numeric" />
              <TextField
                control={form.control}
                name="skills"
                label="Skills (optional)"
                placeholder="Python, FastAPI, React"
                description="Separate skills with commas. Used for the match score."
                className="sm:col-span-2"
              />
              <SelectField form={form} name="status" label="Stage" options={STATUSES} />
              <TextField control={form.control} name="follow_up_on" label="Follow up on" type="date" />
              <TextField
                control={form.control}
                name="source_url"
                label="Job listing URL"
                type="url"
                placeholder="https://"
                className="sm:col-span-2"
              />
              <TextAreaField
                control={form.control}
                name="notes"
                label="Notes"
                rows={3}
                className="sm:col-span-2"
              />
              <TextAreaField
                control={form.control}
                name="description"
                label="Job description (optional)"
                description="Paste the posting's text. Tailor resume compares it with your resume."
                rows={4}
                className="sm:col-span-2"
              />
            </FieldGroup>
          </form>

          {errors.root && (
            <Alert variant="destructive" className="mt-4">
              <AlertCircle />
              <AlertDescription>{errors.root.message}</AlertDescription>
            </Alert>
          )}
        </div>

        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Cancel</Button>
          </DialogClose>
          <Button type="submit" form="job-form" disabled={isSubmitting}>
            {isSubmitting ? <Loader2 className="animate-spin" /> : editing ? <Save /> : <Plus />}
            {editing ? "Save changes" : "Save opportunity"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
