// Public build-time configuration (NEXT_PUBLIC_* values are inlined into the bundle).

/** Google OAuth client ID. When empty, the "Sign in with Google" button is hidden. */
export const GOOGLE_CLIENT_ID = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID ?? "";
