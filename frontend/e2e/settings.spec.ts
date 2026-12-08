import { expect, test } from "@playwright/test";

import { addJob, PASSWORD, signUp } from "./helpers";

test("skills drive match scores; password change; sessions list", async ({ page }) => {
  await signUp(page);
  await page.getByRole("button", { name: "Add opportunity" }).click();
  await page.getByLabel("Company").fill("Acme");
  await page.getByLabel("Role").fill("Python Developer");
  await page.getByLabel("Skills (optional)").fill("Python, FastAPI");
  await page.getByRole("button", { name: "Save opportunity" }).click();
  await expect(page.getByText("Add your skills to see how well each job matches you.")).toBeVisible();

  await page.getByRole("link", { name: "Settings" }).click();
  await page.getByLabel("Your skills").fill("Python, FastAPI, React");
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByText("Profile saved")).toBeVisible();

  await expect(page.getByRole("list", { name: "Signed-in devices" })).toContainText("This device");

  await page.getByLabel("Current password").fill(PASSWORD);
  await page.getByLabel("New password", { exact: true }).fill("another-password-2");
  await page.getByLabel("Confirm new password").fill("another-password-2");
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByText("Password updated")).toBeVisible();

  await page.getByRole("link", { name: "Back to dashboard" }).click();
  await expect(page.locator(".job-row", { hasText: "Python Developer" })).toContainText("98% match");
});

test("delete the account", async ({ page }) => {
  await signUp(page);
  await addJob(page, "Acme", "Engineer");
  await page.goto("/settings");
  await page.getByLabel("Your password").fill(PASSWORD);
  await page.getByLabel('Type "DELETE" to confirm').fill("DELETE");
  await page.getByRole("button", { name: "Delete my account" }).click();
  await expect(page).toHaveURL(/\/register$/);
  await page.goto("/");
  await expect(page).toHaveURL(/\/login$/);
});
