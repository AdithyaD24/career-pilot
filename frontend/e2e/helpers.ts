import { expect, type Page } from "@playwright/test";

export const PASSWORD = "supersecret1";

export function uniqueEmail(prefix = "user") {
  return `${prefix}-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;
}

/** Create an account through the UI and wait for the dashboard. */
export async function signUp(page: Page, email = uniqueEmail(), name = "Priya Sharma") {
  await page.goto("/register");
  await page.getByLabel("Full name").fill(name);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByLabel("Confirm password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Your next role is a pipeline." })).toBeVisible();
  return email;
}

/** Add a job through the "Add opportunity" dialog with only the required fields. */
export async function addJob(page: Page, company: string, role: string, stage = "Applied") {
  await page.getByRole("button", { name: "Add opportunity" }).click();
  await page.getByLabel("Company").fill(company);
  await page.getByLabel("Role").fill(role);
  await page.getByRole("combobox", { name: "Stage" }).click();
  await page.getByRole("option", { name: stage, exact: true }).click();
  await page.getByRole("button", { name: "Save opportunity" }).click();
  await expect(page.getByRole("heading", { name: role })).toBeVisible();
}

export function stageCount(page: Page, stage: string) {
  return page.locator(".stage-card", { has: page.locator(".stage-name", { hasText: new RegExp(`^\\s*${stage}$`) }) }).locator("strong");
}
