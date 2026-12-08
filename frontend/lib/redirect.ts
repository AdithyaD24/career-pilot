// Where to go after signing in: back to the page that asked for it.
//
// /login?next=/settings%23resume or /login?next=/%3Fadd%3D... (a job link from the browser
// extension). Only paths on this site are followed: "next" comes from the address bar, so
// anything like //evil.example or https://... is ignored (an open redirect otherwise).
import { useEffect, useState } from "react";

/** The validated `next` path from the current address, or "/". */
export function nextPath(): string {
  if (typeof window === "undefined") return "/";
  const next = new URLSearchParams(window.location.search).get("next") ?? "";
  const safe =
    next.startsWith("/") &&
    !next.startsWith("//") &&
    !next.startsWith("/\\") &&
    !/^\/(login|register)\b/.test(next);
  return safe ? next : "/";
}

/** The sign-in page, remembering the current page (unless it's the dashboard). */
export function loginHref(): string {
  if (typeof window === "undefined") return "/login";
  const here = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  return here === "/" ? "/login" : `/login?next=${encodeURIComponent(here)}`;
}

/** Carry `next` over when switching between sign-in and sign-up. */
export function withNext(path: "/login" | "/register"): string {
  const next = nextPath();
  return next === "/" ? path : `${path}?next=${encodeURIComponent(next)}`;
}

/** withNext() for a link, read after the page loads (the server render has no address bar). */
export function useNextHref(path: "/login" | "/register"): string {
  const [href, setHref] = useState<string>(path);
  useEffect(() => setHref(withNext(path)), [path]);
  return href;
}
