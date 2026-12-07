"use client";

import { useGoogleLogin } from "@react-oauth/google";
import { Bot, ClipboardPaste, Loader2, Mail, RefreshCw, Unplug } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { connectGmail, disconnectGmail, syncGmail } from "@/lib/api";
import { GOOGLE_CLIENT_ID } from "@/lib/config";
import type { GmailStatus } from "@/lib/types";

const GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly";

function formatTime(iso: string) {
  return new Date(iso).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });
}

/** Must render inside GoogleOAuthProvider, so it's only used when a client ID is configured. */
function ConnectButton({ onConnected }: { onConnected: (status: GmailStatus) => void }) {
  const [busy, setBusy] = useState(false);
  const login = useGoogleLogin({
    flow: "auth-code",
    scope: GMAIL_SCOPE,
    onSuccess: async ({ code }) => {
      try {
        onConnected(await connectGmail(code));
        toast.success("Gmail connected. Reading your recent job emails…");
      } catch (error) {
        toast.error(error instanceof Error ? error.message : "Could not connect Gmail");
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
    <Button
      disabled={busy}
      onClick={() => {
        setBusy(true);
        login();
      }}
    >
      {busy ? <Loader2 className="animate-spin" /> : <Mail />} Connect Gmail
    </Button>
  );
}

/** Where updates come from: Gmail sync, pasted messages, and which classifier reads them. */
export function AutomationCard({
  status,
  onStatus,
  onPaste
}: {
  status: GmailStatus | null;
  onStatus: (status: GmailStatus | null) => void;
  onPaste: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const canConnect = Boolean(status?.available && GOOGLE_CLIENT_ID);

  const sync = async () => {
    setBusy(true);
    try {
      onStatus(await syncGmail());
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Sync failed");
    } finally {
      setBusy(false);
    }
  };

  const disconnect = async () => {
    setBusy(true);
    try {
      await disconnectGmail();
      onStatus(status && { ...status, connected: false, google_email: null, last_synced_at: null });
      toast.success("Gmail disconnected and access revoked");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not disconnect");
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

      <div className="source-row">
        <Mail className="size-4 text-primary" />
        <div className="min-w-0 flex-1">
          <p className="font-semibold">Gmail</p>
          {status?.connected ? (
            <p className="truncate text-xs text-muted-foreground">
              {status.google_email} ·{" "}
              {status.syncing
                ? "syncing…"
                : status.last_synced_at
                  ? `synced ${formatTime(status.last_synced_at)}`
                  : "not synced yet"}
            </p>
          ) : (
            <p className="text-xs text-muted-foreground">
              {canConnect ? "Read-only access to job emails" : "Not configured on this server"}
            </p>
          )}
          {status?.last_error && <p className="text-xs text-destructive">{status.last_error}</p>}
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        {status?.connected ? (
          <>
            <Button variant="outline" disabled={busy || status.syncing} onClick={sync}>
              <RefreshCw className={status.syncing ? "animate-spin" : ""} /> Sync now
            </Button>
            <Button variant="ghost" disabled={busy} onClick={disconnect}>
              <Unplug /> Disconnect
            </Button>
          </>
        ) : (
          canConnect && <ConnectButton onConnected={onStatus} />
        )}
        <Button variant={status?.connected || canConnect ? "outline" : "default"} onClick={onPaste}>
          <ClipboardPaste /> Paste a message
        </Button>
      </div>

      <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <Bot className="size-3.5" />
        {status?.ai_enabled
          ? `Read by an open-source AI model (${status.ai_model}) running on your server`
          : "Read by keyword rules. Set OLLAMA_URL to use an AI model."}
      </p>
    </section>
  );
}
