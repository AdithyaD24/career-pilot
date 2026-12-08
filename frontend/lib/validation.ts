// Form validation schemas (zod). They mirror the backend's Pydantic rules so users
// see problems instantly; the backend still validates everything, because anyone
// can call the API without this UI.
import { z } from "zod";

import { JOB_STATUSES } from "./pipeline";

const email = z.string().trim().min(1, "Enter your email").pipe(z.email("Enter a valid email address"));

// Same limits as the backend's `Password` type (app/schemas/user.py).
const newPassword = z
  .string()
  .min(8, "Use at least 8 characters")
  .max(128, "Use at most 128 characters");

export const loginSchema = z.object({
  email,
  password: z.string().min(1, "Enter your password")
});
export type LoginValues = z.infer<typeof loginSchema>;

export const registerSchema = z
  .object({
    fullName: z.string().trim().min(1, "Enter your name").max(120, "Use at most 120 characters"),
    email,
    password: newPassword,
    confirmPassword: z.string().min(1, "Confirm your password")
  })
  // Cross-field rule: attach the error to confirmPassword so it shows under that input.
  .refine((values) => values.password === values.confirmPassword, {
    message: "Passwords don't match",
    path: ["confirmPassword"]
  });
export type RegisterValues = z.infer<typeof registerSchema>;

export const forgotPasswordSchema = z.object({ email });
export type ForgotPasswordValues = z.infer<typeof forgotPasswordSchema>;

export const resetPasswordSchema = z
  .object({
    password: newPassword,
    confirmPassword: z.string().min(1, "Confirm your password")
  })
  .refine((values) => values.password === values.confirmPassword, {
    message: "Passwords don't match",
    path: ["confirmPassword"]
  });
export type ResetPasswordValues = z.infer<typeof resetPasswordSchema>;

// Optional whole number of lakhs: empty means "not known".
const ctc = z
  .string()
  .trim()
  .regex(/^\d*$/, "Whole number of lakhs")
  .refine((value) => value === "" || Number(value) <= 500, "At most 500");

// Form values are strings (that's what inputs hold); they're converted to the API shape on submit.
// Only company and role are required: a job found in an email often has nothing else yet.
export const jobSchema = z
  .object({
    company: z.string().trim().min(2, "At least 2 characters").max(120),
    role: z.string().trim().min(2, "At least 2 characters").max(160),
    location: z.string().trim().max(120),
    work_mode: z.enum(["unspecified", "remote", "hybrid", "onsite"]),
    status: z.enum(JOB_STATUSES),
    min_ctc: ctc,
    max_ctc: ctc,
    skills: z.string().max(1500),
    source_url: z.union([z.literal(""), z.url({ protocol: /^https?$/, error: "Enter a full http(s) URL" })]),
    notes: z.string().max(5000, "At most 5000 characters"),
    description: z.string().max(10000, "At most 10,000 characters"),
    follow_up_on: z.string()
  })
  .refine(
    (values) => !values.min_ctc || !values.max_ctc || Number(values.max_ctc) >= Number(values.min_ctc),
    { message: "Must be at least the minimum", path: ["max_ctc"] }
  );
export type JobFormValues = z.infer<typeof jobSchema>;

export const pasteMessageSchema = z.object({
  body: z
    .string()
    .trim()
    .min(10, "Paste the message text (at least 10 characters)")
    .max(20000, "At most 20,000 characters"),
  subject: z.string().trim().max(500),
  sender: z.string().trim().max(320)
});
export type PasteMessageValues = z.infer<typeof pasteMessageSchema>;

export const profileSchema = z.object({
  fullName: z.string().trim().min(1, "Enter your name").max(120, "Use at most 120 characters"),
  skills: z
    .string()
    .max(3000)
    .refine((value) => value.split(",").filter((skill) => skill.trim()).length <= 60, "At most 60 skills")
    .refine((value) => value.split(",").every((skill) => skill.trim().length <= 50), "Each skill: at most 50 characters"),
  emailReminders: z.boolean()
});
export type ProfileValues = z.infer<typeof profileSchema>;

export const changePasswordSchema = z
  .object({
    // Empty for Google-only accounts, which are setting their first password.
    currentPassword: z.string().max(128),
    newPassword: newPassword,
    confirmNewPassword: z.string().min(1, "Confirm your new password")
  })
  .refine((values) => values.newPassword === values.confirmNewPassword, {
    message: "Passwords don't match",
    path: ["confirmNewPassword"]
  });
export type ChangePasswordValues = z.infer<typeof changePasswordSchema>;

export const deleteAccountSchema = z.object({
  deletePassword: z.string().max(128),
  confirmText: z.string().refine((value) => value.trim() === "DELETE", "Type DELETE in capitals to confirm")
});
export type DeleteAccountValues = z.infer<typeof deleteAccountSchema>;

// Mirrors ImapConnect (app/schemas/inbox.py).
export const imapSchema = z.object({
  email,
  password: z.string().min(1, "Enter the app password").max(256, "Use at most 256 characters"),
  host: z
    .string()
    .trim()
    .max(253, "Use at most 253 characters")
    .refine((value) => !value || /^[a-z0-9.-]+\.[a-z]{2,}$/i.test(value), "Enter a server name such as imap.example.com"),
  username: z.string().trim().max(320, "Use at most 320 characters")
});
export type ImapValues = z.infer<typeof imapSchema>;

export const jobLinkSchema = z.object({
  url: z
    .string()
    .trim()
    .min(1, "Paste the link to the job posting")
    .max(500, "Use at most 500 characters")
    .pipe(z.url({ protocol: /^https?$/, error: "Enter a link starting with https://" }))
});
export type JobLinkValues = z.infer<typeof jobLinkSchema>;

export const resumeSchema = z.object({
  text: z.string().max(15000, "At most 15,000 characters: keep the parts that matter most")
});
export type ResumeValues = z.infer<typeof resumeSchema>;
