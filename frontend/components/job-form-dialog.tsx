"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { AlertCircle, Loader2, Plus, Save } from "lucide-react";
import { useEffect } from "react";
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
import { createJob, updateJob } from "@/lib/api";
import { JOB_STATUSES, STAGES } from "@/lib/pipeline";
import type { Job, JobInput } from "@/lib/types";
import { jobSchema, type JobFormValues } from "@/lib/validation";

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
  onSaved
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  job?: Job | null;
  onSaved: (job: Job, created: boolean) => void;
}) {
  const form = useForm<JobFormValues>({ resolver: zodResolver(jobSchema), defaultValues: EMPTY });
  const { isSubmitting, errors } = form.formState;
  const editing = Boolean(job);

  // Load the job's current values each time the dialog opens.
  useEffect(() => {
    if (open) form.reset(job ? toFormValues(job) : EMPTY);
  }, [open, job, form]);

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
