"use client";

import { AlertCircle, CheckCircle2, FileSpreadsheet, Loader2, Upload } from "lucide-react";
import { useRef, useState } from "react";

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
import { downloadImportTemplate, importJobs } from "@/lib/api";
import { STAGES } from "@/lib/pipeline";
import type { ImportResult } from "@/lib/types";

const MAX_BYTES = 5_000_000;

function plural(count: number, one: string, many = `${one}s`) {
  return `${count} ${count === 1 ? one : many}`;
}

/** Import jobs from a CSV: pick a file, see what will happen (a dry run), then import. */
export function ImportDialog({
  open,
  onOpenChange,
  onImported
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onImported: (created: number) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [check, setCheck] = useState<ImportResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const reset = () => {
    setFile(null);
    setCheck(null);
    setError("");
    if (input.current) input.current.value = "";
  };

  const choose = async (chosen: File | undefined) => {
    reset();
    if (!chosen) return;
    if (chosen.size > MAX_BYTES) {
      setError("The file is larger than 5 MB. Split it into smaller files.");
      return;
    }
    setFile(chosen);
    setBusy(true);
    try {
      setCheck(await importJobs(chosen, true));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not read the file");
    } finally {
      setBusy(false);
    }
  };

  const confirm = async () => {
    if (!file) return;
    setBusy(true);
    try {
      const result = await importJobs(file, false);
      onImported(result.created);
      onOpenChange(false);
      reset();
    } catch (err) {
      setError(err instanceof Error ? err.message : "The import failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        onOpenChange(next);
        if (!next) reset();
      }}
    >
      <DialogContent className="max-h-[90vh] grid-rows-[auto_minmax(0,1fr)_auto] sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="font-heading text-xl font-extrabold">Import from CSV</DialogTitle>
          <DialogDescription>
            Bring in a spreadsheet you kept, or a CareerPilot export. Company and Role columns are required;
            stage, location, CTC, skills, link, notes and dates are picked up too.{" "}
            <button
              type="button"
              className="font-medium text-primary underline-offset-4 hover:underline"
              onClick={() => void downloadImportTemplate().catch(() => setError("Could not download the template"))}
            >
              Download a template
            </button>
          </DialogDescription>
        </DialogHeader>

        <div className="-mx-4 grid gap-4 overflow-y-auto px-4 pb-1">
          <label
            className={`drop-zone ${dragging ? "drop-zone-active" : ""}`}
            onDragOver={(event) => {
              event.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(event) => {
              event.preventDefault();
              setDragging(false);
              void choose(event.dataTransfer.files[0]);
            }}
          >
            <FileSpreadsheet className="size-6 text-primary" />
            <span className="font-medium">{file ? file.name : "Choose a CSV file or drop it here"}</span>
            <span className="text-xs text-muted-foreground">Up to 5 MB and 2000 rows. Excel: File → Save As → CSV.</span>
            <input
              ref={input}
              type="file"
              accept=".csv,text/csv"
              className="sr-only"
              aria-label="CSV file"
              onChange={(event) => void choose(event.target.files?.[0])}
            />
          </label>

          {busy && !check && (
            <p className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="size-4 animate-spin" /> Checking the file…
            </p>
          )}
          {error && (
            <Alert variant="destructive">
              <AlertCircle />
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}

          {check && (
            <div className="grid gap-3 text-sm" aria-live="polite">
              <ul className="import-summary">
                <li>
                  <CheckCircle2 className="size-4 text-primary" /> {plural(check.ready, "new opportunity", "new opportunities")} ready
                </li>
                {check.duplicates > 0 && <li>{plural(check.duplicates, "row")} already in CareerPilot (skipped)</li>}
                {check.invalid > 0 && (
                  <li className="text-destructive">{plural(check.invalid, "row")} with problems (skipped)</li>
                )}
              </ul>
              {check.preview.length > 0 && (
                <ul className="import-preview" aria-label="First rows to import">
                  {check.preview.map((row, index) => (
                    <li key={index}>
                      <span className="stage-dot" style={{ background: STAGES[row.status].color }} aria-hidden="true" />
                      <span className="min-w-0 flex-1 truncate">
                        <strong>{row.role}</strong> at {row.company}
                      </span>
                      <span className="text-xs text-muted-foreground">{STAGES[row.status].label}</span>
                    </li>
                  ))}
                  {check.ready > check.preview.length && (
                    <li className="text-xs text-muted-foreground">and {check.ready - check.preview.length} more</li>
                  )}
                </ul>
              )}
              {check.errors.length > 0 && (
                <details className="import-errors" open={check.ready === 0}>
                  <summary>Show the problems</summary>
                  <ul>
                    {check.errors.map((item) => (
                      <li key={item.row}>
                        <strong>Line {item.row}:</strong> {item.message}
                      </li>
                    ))}
                  </ul>
                </details>
              )}
              {check.unknown_columns.length > 0 && (
                <p className="text-xs text-muted-foreground">
                  Ignored columns: {check.unknown_columns.join(", ")}. Put anything important in a Notes column.
                </p>
              )}
            </div>
          )}
        </div>

        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Cancel</Button>
          </DialogClose>
          <Button onClick={() => void confirm()} disabled={busy || !check || check.ready === 0}>
            {busy && check ? <Loader2 className="animate-spin" /> : <Upload />}
            {check?.ready ? `Import ${plural(check.ready, "opportunity", "opportunities")}` : "Import"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
