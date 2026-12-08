"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import {
  ArrowLeft,
  KeyRound,
  Laptop,
  Loader2,
  LogOut,
  MailCheck,
  MailWarning,
  Palette,
  Save,
  ShieldCheck,
  Trash2,
  UserRound
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";

import { PasswordField, TextField } from "@/components/form-fields";
import { BrowserCard } from "@/components/settings/browser-card";
import { ResumeCard } from "@/components/settings/resume-card";
import { ThemeChoice, ThemeToggle } from "@/components/theme-toggle";
import { RequireAuth, useSession } from "@/components/session-provider";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldGroup, FieldLabel } from "@/components/ui/field";
import {
  ApiError,
  changePassword,
  deleteAccount,
  getSessions,
  logoutEverywhere,
  resendVerification,
  revokeSession,
  updateProfile
} from "@/lib/api";
import { markAnonymous } from "@/lib/session";
import type { DeviceSession, User } from "@/lib/types";
import {
  changePasswordSchema,
  type ChangePasswordValues,
  deleteAccountSchema,
  type DeleteAccountValues,
  profileSchema,
  type ProfileValues
} from "@/lib/validation";

const errorText = (err: unknown, fallback: string) => (err instanceof Error ? err.message : fallback);
const isSessionError = (err: unknown) => err instanceof ApiError && err.status === 401;

function ProfileCard({ user, onSaved }: { user: User; onSaved: (user: User) => void }) {
  const form = useForm<ProfileValues>({
    resolver: zodResolver(profileSchema),
    defaultValues: { fullName: user.full_name, skills: user.skills.join(", "), emailReminders: user.email_reminders }
  });

  const onSubmit = async (values: ProfileValues) => {
    try {
      const saved = await updateProfile({
        full_name: values.fullName,
        skills: values.skills
          .split(",")
          .map((skill) => skill.trim())
          .filter(Boolean),
        email_reminders: values.emailReminders
      });
      onSaved(saved);
      form.reset({ fullName: saved.full_name, skills: saved.skills.join(", "), emailReminders: saved.email_reminders });
      toast.success("Profile saved");
    } catch (err) {
      if (!isSessionError(err)) toast.error(errorText(err, "Could not save"));
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <UserRound className="size-4" /> Profile
        </CardTitle>
        <CardDescription>Your skills power the match score on every job.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={form.handleSubmit(onSubmit)} noValidate>
          <FieldGroup>
            <TextField control={form.control} name="fullName" label="Name" autoComplete="name" />
            <TextField
              control={form.control}
              name="skills"
              label="Your skills"
              placeholder="Python, FastAPI, React, PostgreSQL"
              description="Separate skills with commas."
            />
            <Controller
              control={form.control}
              name="emailReminders"
              render={({ field }) => (
                <Field orientation="horizontal">
                  <input
                    id="emailReminders"
                    type="checkbox"
                    className="size-4 accent-[var(--green)]"
                    checked={field.value}
                    onChange={(event) => field.onChange(event.target.checked)}
                  />
                  <FieldLabel htmlFor="emailReminders" className="font-normal">
                    Email me when follow-ups are due
                  </FieldLabel>
                </Field>
              )}
            />
            <Button type="submit" className="self-start" disabled={form.formState.isSubmitting || !form.formState.isDirty}>
              {form.formState.isSubmitting ? <Loader2 className="animate-spin" /> : <Save />} Save profile
            </Button>
          </FieldGroup>
        </form>
      </CardContent>
    </Card>
  );
}

function EmailCard({ user }: { user: User }) {
  const [busy, setBusy] = useState(false);
  const resend = async () => {
    setBusy(true);
    try {
      toast.success((await resendVerification()).detail);
    } catch (err) {
      if (!isSessionError(err)) toast.error(errorText(err, "Could not send the email"));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          {user.email_verified ? <MailCheck className="size-4" /> : <MailWarning className="size-4" />} Email
        </CardTitle>
        <CardDescription>
          {user.email}
          {user.google_linked && " · linked to Google"}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap items-center gap-3 text-sm">
        {user.email_verified ? (
          <span className="flex items-center gap-1.5 text-primary">
            <ShieldCheck className="size-4" /> Confirmed
          </span>
        ) : (
          <>
            <span className="text-muted-foreground">Not confirmed yet. Reminders are only sent to confirmed emails.</span>
            <Button variant="outline" size="sm" onClick={() => void resend()} disabled={busy}>
              Resend confirmation link
            </Button>
          </>
        )}
      </CardContent>
    </Card>
  );
}

function PasswordCard({ user, onSaved }: { user: User; onSaved: (user: User) => void }) {
  const form = useForm<ChangePasswordValues>({
    resolver: zodResolver(changePasswordSchema),
    defaultValues: { currentPassword: "", newPassword: "", confirmNewPassword: "" }
  });

  const onSubmit = async (values: ChangePasswordValues) => {
    try {
      const saved = await changePassword(user.has_password ? values.currentPassword : null, values.newPassword);
      onSaved(saved);
      form.reset();
      toast.success("Password updated. Your other devices were signed out.");
    } catch (err) {
      if (isSessionError(err)) return;
      form.setError(user.has_password ? "currentPassword" : "root", { message: errorText(err, "Could not update") });
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <KeyRound className="size-4" /> {user.has_password ? "Change password" : "Set a password"}
        </CardTitle>
        <CardDescription>
          {user.has_password
            ? "Changing it signs you out on every other device."
            : "You sign in with Google. Add a password to also sign in with your email."}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={form.handleSubmit(onSubmit)} noValidate>
          <FieldGroup>
            {user.has_password && (
              <PasswordField control={form.control} name="currentPassword" label="Current password" />
            )}
            <PasswordField control={form.control} name="newPassword" label="New password" autoComplete="new-password" />
            <PasswordField
              control={form.control}
              name="confirmNewPassword"
              label="Confirm new password"
              autoComplete="new-password"
            />
            {form.formState.errors.root && (
              <p className="text-sm text-destructive">{form.formState.errors.root.message}</p>
            )}
            <Button type="submit" className="self-start" disabled={form.formState.isSubmitting}>
              {form.formState.isSubmitting ? <Loader2 className="animate-spin" /> : <KeyRound />}
              {user.has_password ? "Change password" : "Set password"}
            </Button>
          </FieldGroup>
        </form>
      </CardContent>
    </Card>
  );
}

function describeDevice(userAgent: string) {
  const browser = /Edg\//.test(userAgent)
    ? "Edge"
    : /Chrome\//.test(userAgent)
      ? "Chrome"
      : /Firefox\//.test(userAgent)
        ? "Firefox"
        : /Safari\//.test(userAgent)
          ? "Safari"
          : "Browser";
  const os = /Android/.test(userAgent)
    ? "Android"
    : /iPhone|iPad/.test(userAgent)
      ? "iOS"
      : /Windows/.test(userAgent)
        ? "Windows"
        : /Mac OS X/.test(userAgent)
          ? "macOS"
          : /Linux/.test(userAgent)
            ? "Linux"
            : "";
  return userAgent ? `${browser}${os ? ` on ${os}` : ""}` : "Unknown device";
}

const formatTime = (iso: string) => new Date(iso).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });

function SessionsCard() {
  const [devices, setDevices] = useState<DeviceSession[] | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    getSessions()
      .then(setDevices)
      .catch(() => setDevices([]));
  }, []);
  useEffect(load, [load]);

  const revoke = async (device: DeviceSession) => {
    try {
      await revokeSession(device.id);
      load();
      toast.success("Signed out that device");
    } catch (err) {
      if (!isSessionError(err)) toast.error(errorText(err, "Could not sign out that device"));
    }
  };

  const everywhere = async () => {
    setBusy(true);
    try {
      await logoutEverywhere();
      markAnonymous({ broadcast: true });
      window.location.assign("/login");
    } catch (err) {
      if (!isSessionError(err)) toast.error(errorText(err, "Could not sign out"));
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Laptop className="size-4" /> Where you&apos;re signed in
        </CardTitle>
        <CardDescription>
          Sessions stay signed in while you use them and end after a week without use.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3">
        {devices === null ? (
          <Loader2 className="size-5 animate-spin text-muted-foreground" />
        ) : (
          <ul className="grid min-w-0 gap-2" aria-label="Signed-in devices">
            {devices.map((device) => (
              <li key={device.id} className="flex items-center gap-3 rounded-lg border p-3 text-sm">
                <Laptop className="size-4 shrink-0 text-muted-foreground" />
                <div className="min-w-0 flex-1">
                  <p className="font-medium">
                    {describeDevice(device.user_agent)}
                    {device.current && <span className="ml-2 text-xs text-primary">This device</span>}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    <span className="whitespace-nowrap">Last active {formatTime(device.last_used_at)}</span>
                    {" · "}
                    <span className="whitespace-nowrap">signed in {formatTime(device.created_at)}</span>
                  </p>
                </div>
                {!device.current && (
                  <Button variant="ghost" size="sm" onClick={() => void revoke(device)}>
                    Sign out
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
        <Button variant="outline" className="w-fit justify-self-start" onClick={() => void everywhere()} disabled={busy}>
          <LogOut /> Sign out everywhere
        </Button>
      </CardContent>
    </Card>
  );
}

function DeleteCard({ user }: { user: User }) {
  const form = useForm<DeleteAccountValues>({
    resolver: zodResolver(deleteAccountSchema),
    defaultValues: { deletePassword: "", confirmText: "" }
  });

  const onSubmit = async (values: DeleteAccountValues) => {
    try {
      await deleteAccount(user.has_password ? values.deletePassword : null);
      markAnonymous({ broadcast: true });
      window.location.assign("/register");
    } catch (err) {
      if (isSessionError(err)) return;
      form.setError(user.has_password ? "deletePassword" : "confirmText", {
        message: errorText(err, "Could not delete the account")
      });
    }
  };

  return (
    <Card className="border-destructive/40">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-destructive">
          <Trash2 className="size-4" /> Delete account
        </CardTitle>
        <CardDescription>
          Permanently deletes your account, jobs, history and messages, and disconnects any connected mailbox. This can&apos;t be
          undone.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={form.handleSubmit(onSubmit)} noValidate>
          <FieldGroup>
            {user.has_password && <PasswordField control={form.control} name="deletePassword" label="Your password" />}
            <TextField control={form.control} name="confirmText" label='Type "DELETE" to confirm' autoComplete="off" />
            <Button type="submit" variant="destructive" className="self-start" disabled={form.formState.isSubmitting}>
              {form.formState.isSubmitting ? <Loader2 className="animate-spin" /> : <Trash2 />} Delete my account
            </Button>
          </FieldGroup>
        </form>
      </CardContent>
    </Card>
  );
}

function deviceTimezone() {
  return Intl.DateTimeFormat().resolvedOptions().timeZone;
}

function timezoneOptions(current: string) {
  const zones = typeof Intl.supportedValuesOf === "function" ? Intl.supportedValuesOf("timeZone") : [];
  return Array.from(new Set([current, "UTC", ...zones])).sort((a, b) => a.localeCompare(b));
}

function AppearanceCard({ user, onSaved }: { user: User; onSaved: (user: User) => void }) {
  const [saving, setSaving] = useState(false);
  const current = user.timezone ?? "UTC";
  const device = deviceTimezone();
  const options = timezoneOptions(current);

  const save = async (timezone: string) => {
    setSaving(true);
    try {
      onSaved(await updateProfile({ timezone }));
      toast.success(`Timezone set to ${timezone}`);
    } catch (err) {
      if (!isSessionError(err)) toast.error(errorText(err, "Could not save the timezone"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Palette className="size-4" /> Appearance and region
        </CardTitle>
        <CardDescription>
          The theme is saved on this device. Your timezone decides when follow-ups are due and how weeks are
          counted in charts.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-5">
        <div className="grid gap-2">
          <span className="text-sm font-medium">Theme</span>
          <ThemeChoice />
        </div>
        <div className="grid gap-2">
          <label htmlFor="timezone" className="text-sm font-medium">
            Timezone
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <select
              id="timezone"
              className="native-select"
              value={current}
              disabled={saving}
              onChange={(event) => void save(event.target.value)}
            >
              {options.map((zone) => (
                <option key={zone} value={zone}>
                  {zone.replaceAll("_", " ")}
                </option>
              ))}
            </select>
            {saving && <Loader2 className="size-4 animate-spin text-muted-foreground" />}
          </div>
          {device && device !== current && (
            <p className="text-xs text-muted-foreground">
              This device is set to {device.replaceAll("_", " ")}.{" "}
              <button type="button" className="font-medium text-primary underline-offset-4 hover:underline" onClick={() => void save(device)}>
                Use it
              </button>
            </p>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function Settings() {
  const { user, setUser } = useSession();
  if (!user) return null;
  return (
    <main className="shell max-w-2xl py-10">
      <div className="mb-4 flex items-center justify-between gap-2">
        <Button variant="ghost" asChild className="-ml-3">
          <Link href="/">
            <ArrowLeft /> Back to dashboard
          </Link>
        </Button>
        <ThemeToggle />
      </div>
      <p className="eyebrow">ACCOUNT</p>
      <h1 className="mb-8 text-4xl">Settings</h1>
      <div className="grid gap-5">
        <ProfileCard user={user} onSaved={setUser} />
        <ResumeCard user={user} onSaved={setUser} />
        <AppearanceCard user={user} onSaved={setUser} />
        <BrowserCard />
        <EmailCard user={user} />
        <PasswordCard user={user} onSaved={setUser} />
        <SessionsCard />
        <DeleteCard user={user} />
      </div>
    </main>
  );
}

export default function SettingsPage() {
  return (
    <RequireAuth>
      <Settings />
    </RequireAuth>
  );
}
