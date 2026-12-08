"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { AlertCircle, Loader2, UserPlus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";

import { AuthShell } from "@/components/auth/auth-shell";
import { GoogleButton } from "@/components/auth/google-button";
import { PasswordField, TextField } from "@/components/form-fields";
import { useRedirectIfSignedIn, useSession } from "@/components/session-provider";
import { nextPath, useNextHref } from "@/lib/redirect";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { FieldGroup } from "@/components/ui/field";
import { register } from "@/lib/api";
import { registerSchema, type RegisterValues } from "@/lib/validation";

export default function RegisterPage() {
  const router = useRouter();
  const form = useForm<RegisterValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: { fullName: "", email: "", password: "", confirmPassword: "" }
  });

  const { signIn } = useSession();
  useRedirectIfSignedIn();
  const otherHref = useNextHref("/login");

  const onSubmit = async (values: RegisterValues) => {
    try {
      // confirmPassword is only checked here in the browser; the API needs the password once.
      signIn(await register(values.email, values.fullName, values.password));
      router.replace(nextPath());
    } catch (error) {
      form.setError("root", { message: error instanceof Error ? error.message : "Sign-up failed" });
    }
  };

  const { isSubmitting, errors } = form.formState;

  return (
    <AuthShell
      title="Create your account"
      description="Start tracking your job search in one place."
      footer={
        <span>
          Already have an account?{" "}
          <Link href={otherHref} className="font-semibold text-primary hover:underline">
            Sign in
          </Link>
        </span>
      }
    >
      <FieldGroup>
        <GoogleButton mode="signup" />
        <form onSubmit={form.handleSubmit(onSubmit)} noValidate>
          <FieldGroup>
            <TextField control={form.control} name="fullName" label="Full name" autoComplete="name" />
            <TextField control={form.control} name="email" label="Email" type="email" autoComplete="email" />
            <PasswordField
              control={form.control}
              name="password"
              label="Password"
              autoComplete="new-password"
              description="At least 8 characters."
            />
            <PasswordField
              control={form.control}
              name="confirmPassword"
              label="Confirm password"
              autoComplete="new-password"
            />
            {errors.root && (
              <Alert variant="destructive">
                <AlertCircle />
                <AlertDescription>{errors.root.message}</AlertDescription>
              </Alert>
            )}
            <Button type="submit" size="lg" disabled={isSubmitting}>
              {isSubmitting ? <Loader2 className="animate-spin" /> : <UserPlus />}
              Create account
            </Button>
          </FieldGroup>
        </form>
      </FieldGroup>
    </AuthShell>
  );
}
