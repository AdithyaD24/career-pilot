"use client";

import { FileText, Loader2, Save, Trash2, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldDescription, FieldError, FieldLabel } from "@/components/ui/field";
import { Textarea } from "@/components/ui/textarea";
import { ApiError, extractResume, getResume, saveResume } from "@/lib/api";
import type { User } from "@/lib/types";
import { resumeSchema } from "@/lib/validation";

const MAX_FILE_BYTES = 2 * 1024 * 1024;

/** The user's resume as plain text, for "Tailor resume". A file can be read into the text box. */
export function ResumeCard({ user, onSaved }: { user: User; onSaved: (user: User) => void }) {
  const [saved, setSaved] = useState<string | null>(null); // null while loading
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<"save" | "read" | "remove" | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let active = true;
    getResume()
      .then((resume) => {
        if (!active) return;
        setSaved(resume.text);
        setText(resume.text);
      })
      .catch(() => active && setSaved(""));
    return () => {
      active = false;
    };
  }, []);

  const store = async (value: string, kind: "save" | "remove") => {
    const parsed = resumeSchema.safeParse({ text: value });
    if (!parsed.success) {
      setError(parsed.error.issues[0]?.message ?? "Check the text");
      return;
    }
    setBusy(kind);
    setError("");
    try {
      const resume = await saveResume(parsed.data.text);
      setSaved(resume.text);
      setText(resume.text);
      onSaved({ ...user, has_resume: resume.text.length > 0 });
      toast.success(resume.text ? "Resume saved" : "Resume removed");
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 401)) {
        setError(err instanceof Error ? err.message : "Could not save");
      }
    } finally {
      setBusy(null);
    }
  };

  const readFile = async (file: File) => {
    if (file.size > MAX_FILE_BYTES) {
      setError("The file is larger than 2 MB. Paste the text of your resume instead.");
      return;
    }
    setBusy("read");
    setError("");
    try {
      const resume = await extractResume(file);
      setText(resume.text);
      toast.success(`Read ${resume.text.length.toLocaleString()} characters from ${file.name}. Check them, then save.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't read that file");
    } finally {
      setBusy(null);
      if (fileInput.current) fileInput.current.value = "";
    }
  };

  const dirty = saved !== null && text !== saved;

  return (
    <Card id="resume" className="scroll-mt-6">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <FileText className="size-4" /> Resume
        </CardTitle>
        <CardDescription>
          Used by <strong>Tailor resume</strong> on each job to show what matches and what to change. It&apos;s
          stored as plain text on your CareerPilot server and deleted with your account.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        {saved === null ? (
          <Loader2 className="size-5 animate-spin text-muted-foreground" />
        ) : (
          <>
            <Field data-invalid={Boolean(error)}>
              <FieldLabel htmlFor="resume-text">Resume text</FieldLabel>
              <Textarea
                id="resume-text"
                value={text}
                onChange={(event) => setText(event.target.value)}
                rows={8}
                className="max-h-96 overflow-y-auto"
                placeholder="Paste your resume here, or read it from a file."
                aria-invalid={Boolean(error)}
              />
              <FieldDescription>
                {text.length.toLocaleString()} / 15,000 characters. Keep the text; formatting doesn&apos;t matter.
              </FieldDescription>
              {error && <FieldError>{error}</FieldError>}
            </Field>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => void store(text, "save")} disabled={busy !== null || !dirty || !text.trim()}>
                {busy === "save" ? <Loader2 className="animate-spin" /> : <Save />} Save resume
              </Button>
              <Button variant="outline" onClick={() => fileInput.current?.click()} disabled={busy !== null}>
                {busy === "read" ? <Loader2 className="animate-spin" /> : <Upload />} Read from a file
              </Button>
              <input
                ref={fileInput}
                type="file"
                accept=".pdf,.docx,.txt,.md,application/pdf"
                className="sr-only"
                aria-label="Resume file"
                tabIndex={-1}
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  if (file) void readFile(file);
                }}
              />
              {saved && (
                <Button
                  variant="ghost"
                  className="text-destructive hover:text-destructive"
                  onClick={() => void store("", "remove")}
                  disabled={busy !== null}
                >
                  {busy === "remove" ? <Loader2 className="animate-spin" /> : <Trash2 />} Remove
                </Button>
              )}
            </div>
            <p className="text-xs text-muted-foreground">PDF, Word (.docx) or text, up to 2 MB. Scanned images can&apos;t be read.</p>
          </>
        )}
      </CardContent>
    </Card>
  );
}
