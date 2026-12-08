"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { AlertCircle, Loader2, LogIn } from "lucide-react";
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
import { login } from "@/lib/api";
import { loginSchema, type LoginValues } from "@/lib/validation";

export default function LoginPage() {
  const router = useRouter();
  const form = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: "", password: "" }
  });

  const { signIn } = useSession();
  useRedirectIfSignedIn();
  const otherHref = useNextHref("/register");

  const onSubmit = async (values: LoginValues) => {
    try {
      signIn(await login(values.email, values.password));
      router.replace(nextPath());
    } catch (error) {
      // "root" errors belong to the whole form, not one field.
      form.setError("root", { message: error instanceof Error ? error.message : "Sign-in failed" });
    }
  };

  const { isSubmitting, errors } = form.formState;

  return (
    <AuthShell
      title="Welcome back"
      description="Sign in to see your pipeline."
      footer={
        <span>
          New here?{" "}
          <Link href={otherHref} className="font-semibold text-primary hover:underline">
            Create an account
          </Link>
        </span>
      }
    >
      <FieldGroup>
        <GoogleButton mode="signin" />
        <form onSubmit={form.handleSubmit(onSubmit)} noValidate>
          <FieldGroup>
            <TextField control={form.control} name="email" label="Email" type="email" autoComplete="email" />
            <div className="flex flex-col gap-2">
              <PasswordField control={form.control} name="password" label="Password" />
              <Link
                href="/forgot-password"
                className="self-end text-sm font-medium text-primary hover:underline"
              >
                Forgot password?
              </Link>
            </div>
            {errors.root && (
              <Alert variant="destructive">
                <AlertCircle />
                <AlertDescription>{errors.root.message}</AlertDescription>
              </Alert>
            )}
            <Button type="submit" size="lg" disabled={isSubmitting}>
              {isSubmitting ? <Loader2 className="animate-spin" /> : <LogIn />}
              Sign in
            </Button>
          </FieldGroup>
        </form>
      </FieldGroup>
    </AuthShell>
  );
}
