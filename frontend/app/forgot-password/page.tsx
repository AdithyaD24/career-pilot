"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { AlertCircle, ArrowLeft, Loader2, MailCheck, Send } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { AuthShell } from "@/components/auth/auth-shell";
import { TextField } from "@/components/form-fields";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { FieldGroup } from "@/components/ui/field";
import { forgotPassword } from "@/lib/api";
import { forgotPasswordSchema, type ForgotPasswordValues } from "@/lib/validation";

export default function ForgotPasswordPage() {
  const [sentMessage, setSentMessage] = useState("");
  const form = useForm<ForgotPasswordValues>({
    resolver: zodResolver(forgotPasswordSchema),
    defaultValues: { email: "" }
  });

  const onSubmit = async (values: ForgotPasswordValues) => {
    try {
      // The API answers the same way whether or not the email has an account.
      const { detail } = await forgotPassword(values.email);
      setSentMessage(detail);
    } catch (error) {
      form.setError("root", { message: error instanceof Error ? error.message : "Something went wrong" });
    }
  };

  const { isSubmitting, errors } = form.formState;
  const backToSignIn = (
    <Link href="/login" className="inline-flex items-center gap-1 font-semibold text-primary hover:underline">
      <ArrowLeft className="size-4" /> Back to sign in
    </Link>
  );

  if (sentMessage) {
    return (
      <AuthShell title="Check your email" description="The link expires in 30 minutes." footer={backToSignIn}>
        <Alert>
          <MailCheck />
          <AlertTitle>Reset link requested</AlertTitle>
          <AlertDescription>{sentMessage}</AlertDescription>
        </Alert>
      </AuthShell>
    );
  }

  return (
    <AuthShell
      title="Forgot your password?"
      description="Enter your account email and we'll send you a link to set a new one."
      footer={backToSignIn}
    >
      <form onSubmit={form.handleSubmit(onSubmit)} noValidate>
        <FieldGroup>
          <TextField control={form.control} name="email" label="Email" type="email" autoComplete="email" />
          {errors.root && (
            <Alert variant="destructive">
              <AlertCircle />
              <AlertDescription>{errors.root.message}</AlertDescription>
            </Alert>
          )}
          <Button type="submit" size="lg" disabled={isSubmitting}>
            {isSubmitting ? <Loader2 className="animate-spin" /> : <Send />}
            Send reset link
          </Button>
        </FieldGroup>
      </form>
    </AuthShell>
  );
}
