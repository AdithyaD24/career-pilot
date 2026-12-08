import { expect, test } from "@playwright/test";

import { PASSWORD, signUp } from "./helpers";

test("sign up, stay signed in across reloads, sign out and back in", async ({ page, context }) => {
  const email = await signUp(page);

  // The session lives in httpOnly cookies, not in storage that page scripts can read.
  const cookies = await context.cookies();
  const access = cookies.find((cookie) => cookie.name === "cp_access");
  const refresh = cookies.find((cookie) => cookie.name === "cp_refresh");
  expect(access?.httpOnly).toBe(true);
  expect(refresh?.httpOnly).toBe(true);
  expect(refresh?.path).toBe("/api/v1/auth");
  const stored = await page.evaluate(() => JSON.stringify(window.localStorage));
  expect(stored).not.toContain("eyJ"); // no JWT anywhere in localStorage

  await page.reload();
  await expect(page.getByRole("heading", { name: "Your next role is a pipeline." })).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/");
  await expect(page).toHaveURL(/\/login$/); // signed out for real

  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Your next role is a pipeline." })).toBeVisible();
});

test("wrong password shows an error", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Email").fill("nobody@example.com");
  await page.getByLabel("Password", { exact: true }).fill("wrong-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Incorrect email or password")).toBeVisible();
});
