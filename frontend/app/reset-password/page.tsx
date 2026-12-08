"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { AlertCircle, CheckCircle2, KeyRound, Loader2 } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { useForm } from "react-hook-form";

import { AuthShell } from "@/components/auth/auth-shell";
import { PasswordField } from "@/components/form-fields";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { FieldGroup } from "@/components/ui/field";
import { resetPassword } from "@/lib/api";
import { markAnonymous } from "@/lib/session";
import { resetPasswordSchema, type ResetPasswordValues } from "@/lib/validation";

function ResetPasswordForm() {
  // The emailed link looks like /reset-password?token=...
  const token = useSearchParams().get("token") ?? "";
  const [done, setDone] = useState(false);
  const form = useForm<ResetPasswordValues>({
    resolver: zodResolver(resetPasswordSchema),
    defaultValues: { password: "", confirmPassword: "" }
  });

  const onSubmit = async (values: ResetPasswordValues) => {
    try {
      await resetPassword(token, values.password);
      markAnonymous({ broadcast: true }); // the backend signed out every session, this one included
      setDone(true);
    } catch (error) {
      form.setError("root", { message: error instanceof Error ? error.message : "Could not reset password" });
    }
  };

  const requestNewLink = (
    <Link href="/forgot-password" className="font-semibold text-primary hover:underline">
      Request a new link
    </Link>
  );

  if (!token) {
    return (
      <AuthShell title="Invalid reset link" description="This link is missing its token." footer={requestNewLink}>
        <Alert variant="destructive">
          <AlertCircle />
          <AlertDescription>Open the link from your email again, or request a new one.</AlertDescription>
        </Alert>
      </AuthShell>
    );
  }

  if (done) {
    return (
      <AuthShell title="Password updated" description="You've been signed out of all other sessions.">
        <FieldGroup>
          <Alert>
            <CheckCircle2 />
            <AlertTitle>All set</AlertTitle>
            <AlertDescription>Sign in with your new password.</AlertDescription>
          </Alert>
          <Button asChild size="lg">
            <Link href="/login">Go to sign in</Link>
          </Button>
        </FieldGroup>
      </AuthShell>
    );
  }

  const { isSubmitting, errors } = form.formState;

  return (
    <AuthShell title="Choose a new password" description="Use at least 8 characters." footer={requestNewLink}>
      <form onSubmit={form.handleSubmit(onSubmit)} noValidate>
        <FieldGroup>
          <PasswordField control={form.control} name="password" label="New password" autoComplete="new-password" />
          <PasswordField
            control={form.control}
            name="confirmPassword"
            label="Confirm new password"
            autoComplete="new-password"
          />
          {errors.root && (
            <Alert variant="destructive">
              <AlertCircle />
              <AlertDescription>{errors.root.message}</AlertDescription>
            </Alert>
          )}
          <Button type="submit" size="lg" disabled={isSubmitting}>
            {isSubmitting ? <Loader2 className="animate-spin" /> : <KeyRound />}
            Update password
          </Button>
        </FieldGroup>
      </form>
    </AuthShell>
  );
}

export default function ResetPasswordPage() {
  // useSearchParams needs a Suspense boundary so Next.js can prerender the rest of the page.
  return (
    <Suspense>
      <ResetPasswordForm />
    </Suspense>
  );
}
