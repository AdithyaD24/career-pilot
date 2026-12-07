"use client";

import { GoogleOAuthProvider } from "@react-oauth/google";

import { Toaster } from "@/components/ui/sonner";
import { GOOGLE_CLIENT_ID } from "@/lib/config";

/** App-wide client providers: Google sign-in (when configured) and toast notifications. */
export function Providers({ children }: { children: React.ReactNode }) {
  const content = (
    <>
      {children}
      <Toaster position="top-right" richColors closeButton />
    </>
  );
  return GOOGLE_CLIENT_ID ? (
    <GoogleOAuthProvider clientId={GOOGLE_CLIENT_ID}>{content}</GoogleOAuthProvider>
  ) : (
    content
  );
}
