"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { AlertCircle, Loader2, Sparkles } from "lucide-react";
import { useForm } from "react-hook-form";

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
import { FieldGroup } from "@/components/ui/field";
import { pasteMessage } from "@/lib/api";
import type { InboundMessage } from "@/lib/types";
import { pasteMessageSchema, type PasteMessageValues } from "@/lib/validation";

const EMPTY: PasteMessageValues = { body: "", subject: "", sender: "" };

/** Paste a recruiter email, LinkedIn or WhatsApp message; the backend works out what it means. */
export function PasteMessageDialog({
  open,
  onOpenChange,
  onProcessed,
  aiEnabled
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onProcessed: (message: InboundMessage) => void;
  aiEnabled: boolean;
}) {
  const form = useForm<PasteMessageValues>({ resolver: zodResolver(pasteMessageSchema), defaultValues: EMPTY });
  const { isSubmitting, errors } = form.formState;

  const onSubmit = async (values: PasteMessageValues) => {
    try {
      const message = await pasteMessage(values.body, values.subject, values.sender);
      onProcessed(message);
      form.reset(EMPTY);
      onOpenChange(false);
    } catch (error) {
      form.setError("root", { message: error instanceof Error ? error.message : "Could not read the message" });
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] grid-rows-[auto_minmax(0,1fr)_auto] sm:max-w-xl">
        <DialogHeader>
          <DialogTitle className="font-heading text-xl font-extrabold">Paste a message</DialogTitle>
          <DialogDescription>
            Paste an email or a LinkedIn or WhatsApp message from a recruiter. CareerPilot finds the job and
            updates its stage: rejected, interview, offer and so on.
          </DialogDescription>
        </DialogHeader>

        <div className="-mx-4 overflow-y-auto px-4 pb-1">
          <form id="paste-message-form" onSubmit={form.handleSubmit(onSubmit)} noValidate>
            <FieldGroup className="grid gap-4 sm:grid-cols-2">
              <TextField
                control={form.control}
                name="sender"
                label="From (optional)"
                placeholder="Acme Careers <jobs@acme.com>"
              />
              <TextField control={form.control} name="subject" label="Subject (optional)" />
              <TextAreaField
                control={form.control}
                name="body"
                label="Message"
                rows={9}
                placeholder="Hi, thank you for your interest in…"
                description="Including the sender or subject helps CareerPilot find the right company."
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
          <Button type="submit" form="paste-message-form" disabled={isSubmitting}>
            {isSubmitting ? <Loader2 className="animate-spin" /> : <Sparkles />}
            {isSubmitting && aiEnabled ? "Reading with AI…" : "Update pipeline"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
