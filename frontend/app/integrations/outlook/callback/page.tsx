"use client";

import { Loader2, XCircle } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { AuthShell } from "@/components/auth/auth-shell";
import { OUTLOOK_VERIFIER_KEY } from "@/components/pipeline/mail-card";
import { RequireAuth } from "@/components/session-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { connectOutlook } from "@/lib/api";

/** Microsoft sends the browser back here with ?code=...&state=... (or ?error=...). */
function OutlookCallback() {
  const params = useSearchParams();
  const router = useRouter();
  const [failure, setFailure] = useState<string | null>(null);
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return; // run once, even in React's development double-render
    started.current = true;
    const verifier = sessionStorage.getItem(OUTLOOK_VERIFIER_KEY);
    sessionStorage.removeItem(OUTLOOK_VERIFIER_KEY);
    const code = params.get("code");
    const state = params.get("state");
    if (params.get("error")) {
      setFailure(
        params.get("error") === "access_denied"
          ? "You cancelled the Microsoft sign-in, so Outlook was not connected."
          : params.get("error_description") || "Microsoft sign-in failed."
      );
      return;
    }
    if (!code || !state || !verifier) {
      setFailure("This sign-in can't be finished here. Start again from the dashboard, in the same tab.");
      return;
    }
    connectOutlook(code, state, verifier)
      .then(() => {
        toast.success("Outlook connected. Reading your recent job emails…");
        router.replace("/");
      })
      .catch((error) => setFailure(error instanceof Error ? error.message : "Could not connect Outlook"));
  }, [params, router]);

  return (
    <AuthShell title="Connecting Outlook" description="Finishing the Microsoft sign-in.">
      {failure === null ? (
        <p className="flex items-center justify-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-5 animate-spin" /> Connecting your mailbox…
        </p>
      ) : (
        <div className="grid gap-4">
          <Alert variant="destructive">
            <XCircle />
            <AlertDescription>{failure}</AlertDescription>
          </Alert>
          <Button asChild>
            <Link href="/">
              Back to your dashboard
            </Link>
          </Button>
        </div>
      )}
    </AuthShell>
  );
}

export default function OutlookCallbackPage() {
  return (
    <RequireAuth>
      <Suspense>
        <OutlookCallback />
      </Suspense>
    </RequireAuth>
  );
}
