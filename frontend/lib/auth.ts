// Stores the JWT access token in the browser.
//
// Trade-off: localStorage is simple and works with the API on another origin,
// but any script running on the page (e.g. via an XSS bug) can read it. Tokens
// expire after ACCESS_TOKEN_EXPIRE_MINUTES to limit the damage. The stronger
// alternative is an httpOnly cookie set by the API plus CSRF protection.

const TOKEN_KEY = "careerpilot.token";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  window.localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  window.localStorage.removeItem(TOKEN_KEY);
}
