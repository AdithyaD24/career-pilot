// Public build-time configuration (NEXT_PUBLIC_* values are inlined into the bundle).

/** Google OAuth client ID. When empty, the "Sign in with Google" button is hidden. */
export const GOOGLE_CLIENT_ID = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID ?? "";

// Set before `npm run build` (the Dockerfile takes it as a build arg).
const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
export const API_BASE = `${API_URL}/api/v1`;
