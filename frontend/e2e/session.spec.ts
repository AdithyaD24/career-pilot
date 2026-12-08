import { expect, test } from "@playwright/test";

import { signUp } from "./helpers";

test("an idle user is asked 'Still there?' and Continue renews the session", async ({ page }) => {
  await page.clock.install();
  await signUp(page);

  // No activity for 14 minutes: shortly before the 15-minute access token expires.
  await page.clock.fastForward("14:05");
  const dialog = page.getByRole("dialog", { name: "Still there?" });
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText(/pauses in (\d+ s|1 min)/); // about a minute left

  const refreshed = page.waitForResponse((r) => r.url().endsWith("/auth/refresh") && r.status() === 200);
  await dialog.getByRole("button", { name: "Continue" }).click();
  await refreshed;
  await expect(dialog).toBeHidden();
});

test("an unanswered prompt pauses the session; Continue still resumes it", async ({ page }) => {
  await page.clock.install();
  await signUp(page);
  await page.clock.fastForward("14:05");
  await expect(page.getByRole("dialog", { name: "Still there?" })).toBeVisible();
  await page.clock.fastForward("02:00");
  const paused = page.getByRole("dialog", { name: "Your session is paused" });
  await expect(paused).toBeVisible();
  await paused.getByRole("button", { name: "Continue" }).click();
  await expect(paused).toBeHidden();
});

test("an active user is renewed silently, without a prompt", async ({ page }) => {
  await page.clock.install();
  await signUp(page);
  await page.clock.fastForward("08:00");
  await page.mouse.click(5, 5); // activity
  const refreshed = page.waitForResponse((r) => r.url().endsWith("/auth/refresh"));
  await page.clock.fastForward("06:10");
  expect((await refreshed).status()).toBe(200);
  await expect(page.getByRole("dialog")).toBeHidden();
});

test("when the session is over, the user is asked to sign in again", async ({ page, context }) => {
  await signUp(page);
  await page.waitForLoadState("networkidle"); // let the dashboard finish loading first
  await context.clearCookies(); // e.g. signed out everywhere from another device
  await page.getByRole("button", { name: "Add opportunity" }).click();
  await page.getByLabel("Company").fill("Acme");
  await page.getByLabel("Role").fill("Engineer");
  await page.getByRole("button", { name: "Save opportunity" }).click();

  const ended = page.getByRole("dialog", { name: "Your session has ended" });
  await expect(ended).toBeVisible();
  await ended.getByRole("button", { name: "Sign in again" }).click();
  await expect(page).toHaveURL(/\/login$/);
});

test("an unreachable API on reload doesn't sign the user out", async ({ page }) => {
  await signUp(page);
  // The network drops just as the page reloads: the refresh call never gets an answer.
  await page.route("**/auth/refresh", (route) => route.abort("internetdisconnected"));
  await page.reload();
  await expect(page.getByText("Couldn't reach CareerPilot")).toBeVisible({ timeout: 10_000 });
  await expect(page).not.toHaveURL(/\/login/);

  // Back online: Try again restores the same session.
  await page.unroute("**/auth/refresh");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("heading", { name: "Your next role is a pipeline." })).toBeVisible();
  await page.reload();
  await expect(page).not.toHaveURL(/\/login/);
  await expect(page.locator(".activity-panel")).toBeVisible();
});
