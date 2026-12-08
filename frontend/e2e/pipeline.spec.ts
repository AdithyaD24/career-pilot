import { expect, test } from "@playwright/test";

import { addJob, signUp, stageCount } from "./helpers";

async function paste(page: import("@playwright/test").Page, sender: string, subject: string, body: string) {
  await page.getByRole("button", { name: "Paste a message" }).click();
  await page.getByLabel("From (optional)").fill(sender);
  await page.getByLabel("Subject (optional)").fill(subject);
  await page.getByRole("textbox", { name: "Message" }).fill(body);
  await page.getByRole("button", { name: "Update pipeline" }).click();
  await expect(page.getByRole("textbox", { name: "Message" })).toBeHidden();
}

test("messages move jobs through the pipeline, with review and undo", async ({ page }) => {
  await signUp(page);
  await addJob(page, "Acme", "Backend Engineer");
  await expect(stageCount(page, "Applied")).toHaveText("1");

  await paste(page, "Acme Careers <jobs@acme.com>", "Interview invitation", "We'd like to schedule an interview with you next week.");
  await expect(page.getByText("Moved Backend Engineer at Acme to Interview").first()).toBeVisible();
  await expect(stageCount(page, "Interview")).toHaveText("1");

  await paste(
    page,
    "Initech Talent <careers@initech.com>",
    "Thank you for applying to Initech",
    "Thank you for applying to Initech for the Data Engineer position. We have received your application."
  );
  await expect(page.getByRole("heading", { name: "Data Engineer" })).toBeVisible();

  await paste(page, "Acme Careers <jobs@acme.com>", "Update", "Sharing the compensation details soon.");
  const review = page.locator(".review-panel");
  await expect(review).toContainText("1 update to confirm");
  await review.getByRole("button", { name: "Confirm" }).click();
  await expect(review).toBeHidden();
  await expect(stageCount(page, "Offer")).toHaveText("1");

  // Clicking a stage card filters the list.
  await stageCount(page, "Applied").click();
  await expect(page.locator(".job-row")).toHaveCount(1);
  await page.locator(".stage-all").click();

  // History and undo.
  await page.getByRole("button", { name: "History of Backend Engineer at Acme" }).click();
  const history = page.getByRole("dialog", { name: "History" });
  await expect(history.locator(".timeline li")).toHaveCount(3);
  await history.getByRole("button", { name: "Undo" }).click();
  await expect(history).toContainText("(undone)");
  await page.keyboard.press("Escape");
  await expect(stageCount(page, "Interview")).toHaveText("1");
});

test("edit a job and see its follow-up reminder", async ({ page }) => {
  await signUp(page);
  await addJob(page, "Globex", "Data Analyst");
  await page.getByRole("button", { name: "Edit Data Analyst at Globex" }).click();
  await page.getByLabel("Location (optional)").fill("Pune");
  const today = new Date();
  const iso = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
  await page.getByLabel("Follow up on").fill(iso);
  await page.getByLabel("Notes").fill("Ask about the team size");
  await page.getByRole("button", { name: "Save changes" }).click();

  const row = page.locator(".job-row", { hasText: "Data Analyst" });
  await expect(row).toContainText("Pune");
  await expect(row).toContainText("Follow up today");
  await expect(page.getByText("1 follow-up due")).toBeVisible();

  await page.reload(); // saved on the server, not just on screen
  await expect(page.locator(".job-row", { hasText: "Data Analyst" })).toContainText("Follow up today");
});
