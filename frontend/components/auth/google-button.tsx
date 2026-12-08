"use client";

import { GoogleLogin } from "@react-oauth/google";
import { useRouter } from "next/navigation";
import { toast } from "sonner";

import { useSession } from "@/components/session-provider";
import { FieldSeparator } from "@/components/ui/field";
import { googleLogin } from "@/lib/api";
import { GOOGLE_CLIENT_ID } from "@/lib/config";
import { nextPath } from "@/lib/redirect";

/**
 * "Sign in with Google". Google's button gives us an ID token (credential); the
 * backend verifies it and starts our own session. The same button signs up
 * new users and signs in existing ones. Renders nothing if Google isn't configured.
 */
export function GoogleButton({ mode }: { mode: "signin" | "signup" }) {
  const router = useRouter();
  const { signIn } = useSession();
  if (!GOOGLE_CLIENT_ID) return null;

  return (
    <>
      <div className="flex justify-center">
        <GoogleLogin
          text={mode === "signup" ? "signup_with" : "signin_with"}
          shape="rectangular"
          width="360"
          onSuccess={async ({ credential }) => {
            if (!credential) return;
            try {
              signIn(await googleLogin(credential));
              router.replace(nextPath());
            } catch (error) {
              toast.error(error instanceof Error ? error.message : "Google sign-in failed");
            }
          }}
          onError={() => toast.error("Google sign-in was cancelled or failed")}
        />
      </div>
      <FieldSeparator>or continue with email</FieldSeparator>
    </>
  );
}
