"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useGoogleLogin } from "@react-oauth/google";
import {
  AlertCircle,
  AtSign,
  Bot,
  ChevronDown,
  ClipboardPaste,
  Loader2,
  Mail,
  Plus,
  RefreshCw,
  Unplug
} from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { PasswordField, TextField } from "@/components/form-fields";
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
import {
  ApiError,
  connectGmail,
  connectImap,
  disconnectMailbox,
  startOutlook,
  syncMailbox
} from "@/lib/api";
import { GOOGLE_CLIENT_ID } from "@/lib/config";
import type { IntegrationsStatus, MailboxStatus, MailProvider } from "@/lib/types";
import { imapSchema, type ImapValues } from "@/lib/validation";

const GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly";
/** Kept in this tab while the user signs in at Microsoft; the callback page reads it. */
export const OUTLOOK_VERIFIER_KEY = "careerpilot.outlookVerifier";

const DESCRIPTIONS: Record<MailProvider, string> = {
  gmail: "Sign in with Google. Read-only access.",
  outlook: "Outlook.com, Hotmail, Live or Microsoft 365. Read-only access.",
  imap: "Yahoo, iCloud, Zoho, AOL, Fastmail and others, with an app password."
};

function formatTime(iso: string) {
  return new Date(iso).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });
}

function errorText(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}

function MailboxRow({
  mailbox,
  busy,
  onSync,
  onDisconnect
}: {
  mailbox: MailboxStatus;
  busy: boolean;
  onSync: () => void;
  onDisconnect: () => void;
}) {
  const Icon = mailbox.provider === "imap" ? AtSign : Mail;
  return (
    <div className="source-row" data-testid={`mailbox-${mailbox.provider}`}>
      <Icon className="size-4 shrink-0 text-primary" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <p className="font-semibold">{mailbox.label}</p>
        <p className="truncate text-xs text-muted-foreground">
          {mailbox.account_email} ·{" "}
          {mailbox.syncing
            ? "syncing…"
            : mailbox.last_synced_at
              ? `synced ${formatTime(mailbox.last_synced_at)}`
              : "not synced yet"}
        </p>
        {mailbox.last_error && <p className="text-xs text-destructive">{mailbox.last_error}</p>}
      </div>
      <Button
        variant="ghost"
        size="icon"
        disabled={busy || mailbox.syncing}
        onClick={onSync}
        aria-label={`Sync ${mailbox.label} now`}
      >
        <RefreshCw className={mailbox.syncing ? "animate-spin" : ""} />
      </Button>
      <Button variant="ghost" size="icon" disabled={busy} onClick={onDisconnect} aria-label={`Disconnect ${mailbox.label}`}>
        <Unplug />
      </Button>
    </div>
  );
}

/** Must render inside GoogleOAuthProvider, so it's only used when a client ID is configured. */
function GmailOption({ onConnected }: { onConnected: (status: IntegrationsStatus) => void }) {
  const [busy, setBusy] = useState(false);
  const login = useGoogleLogin({
    flow: "auth-code",
    scope: GMAIL_SCOPE,
    onSuccess: async ({ code }) => {
      try {
        onConnected(await connectGmail(code));
        toast.success("Gmail connected. Reading your recent job emails…");
      } catch (error) {
        toast.error(errorText(error, "Could not connect Gmail"));
      } finally {
        setBusy(false);
      }
    },
    onError: () => {
      setBusy(false);
      toast.error("Google sign-in was cancelled or failed");
    },
    onNonOAuthError: () => setBusy(false)
  });
  return (
    <ProviderOption
      provider="gmail"
      title="Gmail"
      busy={busy}
      onClick={() => {
        setBusy(true);
        login();
      }}
    />
  );
}

function ProviderOption({
  provider,
  title,
  busy = false,
  disabledReason,
  expanded,
  onClick
}: {
  provider: MailProvider;
  title: string;
  busy?: boolean;
  disabledReason?: string;
  expanded?: boolean;
  onClick: () => void;
}) {
  const Icon = provider === "imap" ? AtSign : Mail;
  return (
    <button
      type="button"
      className="mail-option"
      disabled={busy || Boolean(disabledReason)}
      aria-expanded={expanded}
      onClick={onClick}
    >
      {busy ? <Loader2 className="size-5 animate-spin" /> : <Icon className="size-5 text-primary" />}
      <span className="min-w-0 flex-1">
        <strong>{title}</strong>
        <small>{disabledReason ?? DESCRIPTIONS[provider]}</small>
      </span>
      {expanded !== undefined && <ChevronDown className={`size-4 transition-transform ${expanded ? "rotate-180" : ""}`} />}
    </button>
  );
}

function ImapForm({ onConnected }: { onConnected: (status: IntegrationsStatus) => void }) {
  const [advanced, setAdvanced] = useState(false);
  const form = useForm<ImapValues>({
    resolver: zodResolver(imapSchema),
    defaultValues: { email: "", password: "", host: "", username: "" }
  });
  const { isSubmitting, errors } = form.formState;

  const onSubmit = async (values: ImapValues) => {
    try {
      onConnected(
        await connectImap({
          email: values.email,
          password: values.password,
          host: values.host || undefined,
          username: values.username || undefined
        })
      );
      toast.success("Mailbox connected. Reading your recent job emails…");
    } catch (error) {
      // "Enter the IMAP server" means the provider wasn't recognised: show the server field.
      if (error instanceof ApiError && /IMAP server/.test(error.message)) setAdvanced(true);
      form.setError("root", { message: errorText(error, "Could not connect") });
    }
  };

  return (
    <form className="mail-form" onSubmit={form.handleSubmit(onSubmit)} noValidate>
      <FieldGroup className="gap-4">
        <TextField control={form.control} name="email" label="Email address" type="email" autoComplete="email" />
        <PasswordField
          control={form.control}
          name="password"
          label="App password"
          autoComplete="current-password"
          description="Create one in your email account's security settings (e.g. Yahoo: Account security → App passwords; iCloud: Sign-In and Security → App-Specific Passwords). Your normal password usually won't work."
        />
        {advanced ? (
          <>
            <TextField
              control={form.control}
              name="host"
              label="IMAP server"
              placeholder="imap.example.com"
              description="Found automatically for common providers. Port 993 with TLS is used."
            />
            <TextField
              control={form.control}
              name="username"
              label="Username (optional)"
              description="Only if it differs from your email address."
            />
          </>
        ) : (
          <button type="button" className="w-fit text-sm font-medium text-primary underline-offset-4 hover:underline" onClick={() => setAdvanced(true)}>
            Set the server yourself
          </button>
        )}
      </FieldGroup>
      {errors.root && (
        <Alert variant="destructive" className="mt-4">
          <AlertCircle />
          <AlertDescription>{errors.root.message}</AlertDescription>
        </Alert>
      )}
      <Button type="submit" className="mt-4 w-full" disabled={isSubmitting}>
        {isSubmitting ? <Loader2 className="animate-spin" /> : <Plus />} Connect mailbox
      </Button>
    </form>
  );
}

function ConnectMailDialog({
  open,
  onOpenChange,
  status,
  onConnected
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  status: IntegrationsStatus;
  onConnected: (status: IntegrationsStatus) => void;
}) {
  const [imapOpen, setImapOpen] = useState(false);
  const [redirecting, setRedirecting] = useState(false);
  const byProvider = Object.fromEntries(status.mailboxes.map((m) => [m.provider, m])) as Record<
    MailProvider,
    MailboxStatus
  >;

  const reason = (provider: MailProvider) => {
    const mailbox = byProvider[provider];
    if (mailbox?.connected) return `Connected as ${mailbox.account_email}`;
    if (!mailbox?.available || (provider === "gmail" && !GOOGLE_CLIENT_ID)) return "Not set up on this server";
    return undefined;
  };

  const connected = (next: IntegrationsStatus) => {
    onConnected(next);
    onOpenChange(false);
  };

  const outlook = async () => {
    setRedirecting(true);
    try {
      const { url, code_verifier } = await startOutlook();
      sessionStorage.setItem(OUTLOOK_VERIFIER_KEY, code_verifier);
      window.location.assign(url);
    } catch (error) {
      setRedirecting(false);
      toast.error(errorText(error, "Could not start Outlook sign-in"));
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        onOpenChange(next);
        if (!next) setImapOpen(false);
      }}
    >
      <DialogContent className="max-h-[90vh] grid-rows-[auto_minmax(0,1fr)_auto] sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="font-heading text-xl font-extrabold">Connect a mailbox</DialogTitle>
          <DialogDescription>
            CareerPilot reads recruiter emails to update your pipeline. It never sends, deletes or marks mail as
            read, and you can disconnect at any time.
          </DialogDescription>
        </DialogHeader>
        <div className="-mx-4 grid gap-2 overflow-y-auto px-4 pb-1">
          {GOOGLE_CLIENT_ID && !reason("gmail") ? (
            <GmailOption onConnected={connected} />
          ) : (
            <ProviderOption provider="gmail" title="Gmail" disabledReason={reason("gmail")} onClick={() => undefined} />
          )}
          <ProviderOption
            provider="outlook"
            title="Outlook"
            busy={redirecting}
            disabledReason={reason("outlook")}
            onClick={() => void outlook()}
          />
          <ProviderOption
            provider="imap"
            title="Other email (IMAP)"
            disabledReason={reason("imap")}
            expanded={reason("imap") ? undefined : imapOpen}
            onClick={() => setImapOpen((value) => !value)}
          />
          {imapOpen && !reason("imap") && <ImapForm onConnected={connected} />}
        </div>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Close</Button>
          </DialogClose>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Where updates come from: connected mailboxes, pasted messages, and which classifier reads them. */
export function AutomationCard({
  status,
  onStatus,
  onPaste
}: {
  status: IntegrationsStatus | null;
  onStatus: (status: IntegrationsStatus | null) => void;
  onPaste: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [connectOpen, setConnectOpen] = useState(false);
  const connected = status?.mailboxes.filter((mailbox) => mailbox.connected) ?? [];
  const canConnectMore = Boolean(
    status?.mailboxes.some(
      (mailbox) => !mailbox.connected && mailbox.available && (mailbox.provider !== "gmail" || GOOGLE_CLIENT_ID)
    )
  );

  const sync = async (mailbox: MailboxStatus) => {
    setBusy(true);
    try {
      onStatus(await syncMailbox(mailbox.provider));
    } catch (error) {
      toast.error(errorText(error, "Sync failed"));
    } finally {
      setBusy(false);
    }
  };

  const disconnect = async (mailbox: MailboxStatus) => {
    setBusy(true);
    try {
      await disconnectMailbox(mailbox.provider);
      onStatus(
        status && {
          ...status,
          mailboxes: status.mailboxes.map((item) =>
            item.provider === mailbox.provider ? { ...item, connected: false, account_email: null } : item
          )
        }
      );
      toast.success(
        mailbox.provider === "outlook"
          ? "Outlook disconnected. You can also remove CareerPilot at account.microsoft.com → Privacy → App access."
          : mailbox.provider === "imap"
            ? "Mailbox disconnected. You can now delete the app password at your provider."
            : "Gmail disconnected and access revoked"
      );
    } catch (error) {
      toast.error(errorText(error, "Could not disconnect"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="panel automation-card" aria-labelledby="automation-title">
      <p className="eyebrow">AUTOMATIC UPDATES</p>
      <h2 id="automation-title">Keep the pipeline in sync</h2>
      <p className="text-sm text-muted-foreground">
        Recruiter emails move jobs forward on their own: applied, interview, offer, rejected and more. When
        CareerPilot isn&apos;t sure, it asks you first. Every change can be undone.
      </p>

      {connected.length > 0 ? (
        connected.map((mailbox) => (
          <MailboxRow
            key={mailbox.provider}
            mailbox={mailbox}
            busy={busy}
            onSync={() => void sync(mailbox)}
            onDisconnect={() => void disconnect(mailbox)}
          />
        ))
      ) : (
        <div className="source-row">
          <Mail className="size-4 text-primary" aria-hidden="true" />
          <p className="text-sm text-muted-foreground">
            {canConnectMore
              ? "No mailbox connected yet: Gmail, Outlook or any IMAP mailbox."
              : "Mail sync is not set up on this server. You can still paste messages."}
          </p>
        </div>
      )}

      <div className="flex flex-wrap gap-2">
        {canConnectMore && (
          <Button variant={connected.length ? "outline" : "default"} onClick={() => setConnectOpen(true)}>
            <Plus /> {connected.length ? "Add another mailbox" : "Connect email"}
          </Button>
        )}
        <Button variant={canConnectMore ? "outline" : "default"} onClick={onPaste}>
          <ClipboardPaste /> Paste a message
        </Button>
      </div>

      <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <Bot className="size-3.5" />
        {status?.ai_enabled
          ? `Read by an open-source AI model (${status.ai_model}) running on your server`
          : "Read by keyword rules. Set OLLAMA_URL to use an AI model."}
      </p>

      {status && (
        <ConnectMailDialog
          open={connectOpen}
          onOpenChange={setConnectOpen}
          status={status}
          onConnected={onStatus}
        />
      )}
    </section>
  );
}
