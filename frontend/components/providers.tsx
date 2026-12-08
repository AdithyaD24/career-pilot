"use client";

import { GoogleOAuthProvider } from "@react-oauth/google";

import { SessionProvider } from "@/components/session-provider";
import { Toaster } from "@/components/ui/sonner";
import { GOOGLE_CLIENT_ID } from "@/lib/config";

/** App-wide client providers: the session, Google sign-in (when configured) and toasts. */
export function Providers({ children }: { children: React.ReactNode }) {
  const content = (
    <SessionProvider>
      {children}
      <Toaster position="top-right" richColors closeButton />
    </SessionProvider>
  );
  return GOOGLE_CLIENT_ID ? (
    <GoogleOAuthProvider clientId={GOOGLE_CLIENT_ID}>{content}</GoogleOAuthProvider>
  ) : (
    content
  );
}
