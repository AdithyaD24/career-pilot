"use client";

import { CheckCircle2, Loader2, XCircle } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

import { AuthShell } from "@/components/auth/auth-shell";
import { useSession } from "@/components/session-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { getMe, verifyEmail } from "@/lib/api";

function VerifyEmail() {
  // The emailed link looks like /verify-email?token=...
  const token = useSearchParams().get("token") ?? "";
  const { status, setUser } = useSession();
  const [result, setResult] = useState<{ ok: boolean; message: string } | null>(null);
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return; // run once, even in React's development double-render
    started.current = true;
    if (!token) {
      setResult({ ok: false, message: "This link is missing its token. Open the link from the email again." });
      return;
    }
    verifyEmail(token)
      .then(({ detail }) => setResult({ ok: true, message: detail }))
      .catch((err) => setResult({ ok: false, message: err instanceof Error ? err.message : "Could not confirm" }));
  }, [token]);

  // If this browser is signed in, show the confirmed status straight away.
  useEffect(() => {
    if (result?.ok && status === "authenticated") void getMe().then(setUser).catch(() => undefined);
  }, [result, status, setUser]);

  return (
    <AuthShell title="Confirm your email" description="Confirming makes sure reminders reach you.">
      {result === null ? (
        <Loader2 className="mx-auto size-6 animate-spin text-muted-foreground" />
      ) : (
        <div className="grid gap-4">
          <Alert variant={result.ok ? "default" : "destructive"}>
            {result.ok ? <CheckCircle2 /> : <XCircle />}
            <AlertDescription>{result.message}</AlertDescription>
          </Alert>
          <Button asChild>
            <Link href={status === "authenticated" ? "/" : "/login"}>
              {status === "authenticated" ? "Go to your dashboard" : "Sign in"}
            </Link>
          </Button>
        </div>
      )}
    </AuthShell>
  );
}

export default function VerifyEmailPage() {
  return (
    <Suspense>
      <VerifyEmail />
    </Suspense>
  );
}
