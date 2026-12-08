"use client";

import { GoogleOAuthProvider } from "@react-oauth/google";
import { ThemeProvider } from "next-themes";

import { SessionProvider } from "@/components/session-provider";
import { Toaster } from "@/components/ui/sonner";
import { GOOGLE_CLIENT_ID } from "@/lib/config";

/** App-wide client providers: theme, the session, Google sign-in (when configured) and toasts. */
export function Providers({ children }: { children: React.ReactNode }) {
  const content = (
    // Light, dark, or follow the device ("system"); stored in localStorage, applied before paint.
    <ThemeProvider attribute="class" defaultTheme="system" enableSystem disableTransitionOnChange>
      <SessionProvider>
        {children}
        <Toaster position="top-right" richColors closeButton />
      </SessionProvider>
    </ThemeProvider>
  );
  return GOOGLE_CLIENT_ID ? (
    <GoogleOAuthProvider clientId={GOOGLE_CLIENT_ID}>{content}</GoogleOAuthProvider>
  ) : (
    content
  );
}
