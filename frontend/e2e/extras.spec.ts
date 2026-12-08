import { readFile } from "node:fs/promises";

import { expect, test } from "@playwright/test";

import { addJob, signUp } from "./helpers";

function csv(rows: string[][]) {
  return Buffer.from(rows.map((row) => row.join(",")).join("\n") + "\n");
}

test("dark mode: toggle, remembered after reload, and chosen in Settings", async ({ page }) => {
  await signUp(page);
  const html = page.locator("html");
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await expect(html).toHaveClass(/dark/);
  await page.reload();
  await expect(html).toHaveClass(/dark/);

  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByRole("radio", { name: "Dark" })).toHaveAttribute("aria-checked", "true");
  await page.getByRole("radio", { name: "Light" }).click();
  await expect(html).not.toHaveClass(/dark/);
});

test("import a CSV (with a dry-run check), export it, and page through a long list", async ({ page }) => {
  await signUp(page);
  const rows = [["Company", "Role", "Stage", "Date applied"]];
  for (let i = 1; i <= 54; i += 1) rows.push([`Company ${String(i).padStart(2, "0")}`, "Engineer", "Applied", "2026-11-02"]);
  rows.push(["Zeta Corp", "Data Scientist", "Interviewing", "05/11/2026"]);
  rows.push(["", "No company", "Applied", ""]);

  await page.getByRole("button", { name: "Import CSV" }).click();
  await page.getByLabel("CSV file").setInputFiles({ name: "jobs.csv", mimeType: "text/csv", buffer: csv(rows) });
  await expect(page.getByText("55 new opportunities ready")).toBeVisible();
  await expect(page.getByText("1 row with problems (skipped)")).toBeVisible();
  await page.getByRole("button", { name: "Import 55 opportunities" }).click();
  await expect(page.getByText("Imported 55 opportunities")).toBeVisible();

  // 50 at a time; the rest on demand.
  await expect(page.getByText("Showing 50 of 55")).toBeVisible();
  await page.getByRole("button", { name: "Load more" }).click();
  await expect(page.getByRole("button", { name: "Load more" })).toBeHidden();
  await expect(page.locator(".job-row")).toHaveCount(55);

  // Search runs on the server, over every job.
  await page.getByLabel("Search applications").fill("zeta");
  await expect(page.locator(".job-row")).toHaveCount(1);
  await expect(page.getByRole("heading", { name: "Data Scientist" })).toBeVisible();
  await page.getByLabel("Search applications").fill("");

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export CSV" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/^careerpilot-jobs-\d{4}-\d{2}-\d{2}\.csv$/);
  const exported = await readFile((await download.path())!, "utf-8");
  expect(exported).toContain("Zeta Corp,Data Scientist,Interview");
  expect(exported.trim().split("\n")).toHaveLength(56);
});

test("the activity chart counts applications by week, with a table view", async ({ page }) => {
  await signUp(page);
  await addJob(page, "Acme", "Backend Engineer", "Applied");
  await addJob(page, "Globex", "Platform Engineer", "Interview");

  const panel = page.locator(".activity-panel");
  await expect(panel.locator(".stat-tile", { hasText: "Applied" }).locator("strong")).toHaveText("2");
  await expect(panel.locator(".stat-tile", { hasText: "Interviews" }).locator("strong")).toHaveText("1");
  await expect(panel.getByRole("img", { name: "Applications and responses per week" })).toBeVisible();

  await panel.getByRole("button", { name: "Show as a table" }).click();
  const latest = panel.locator("tbody tr").first();
  await expect(latest.locator("td").nth(0)).toHaveText("2"); // applied
  await expect(latest.locator("td").nth(1)).toHaveText("1"); // heard back (the interview)

  await panel.getByRole("radio", { name: "6 months" }).click();
  await expect(panel.locator("tbody tr")).toHaveCount(26);
});

test("add from a job link fills in the form", async ({ page }) => {
  await signUp(page);
  // The API fetches the page itself; here its answer is stubbed so the test needs no internet.
  await page.route("**/api/v1/jobs/from-link", (route) =>
    route.fulfill({
      json: {
        source_url: "https://jobs.lever.co/acme/123",
        company: "Acme",
        role: "Site Reliability Engineer",
        location: "Pune",
        work_mode: "hybrid",
        min_ctc: 30,
        max_ctc: 45,
        skills: ["Terraform", "Kubernetes"],
        description: "Run our platform on Kubernetes with Terraform.",
        found: ["company", "role", "location", "work_mode", "min_ctc", "skills"],
        source: "Lever"
      }
    })
  );
  await page.getByRole("button", { name: "Add opportunity" }).click();
  await page.getByLabel("Have a link? Fill the form from the job posting").fill("https://jobs.lever.co/acme/123");
  await page.getByRole("button", { name: "Fill in" }).click();
  await expect(page.getByText(/Filled in company, role, location, work mode, CTC, skills from Lever/)).toBeVisible();
  await expect(page.getByLabel("Company")).toHaveValue("Acme");
  await expect(page.getByLabel("Max CTC (LPA, optional)")).toHaveValue("45");
  await page.getByRole("button", { name: "Save opportunity" }).click();
  await expect(page.getByRole("heading", { name: "Site Reliability Engineer" })).toBeVisible();
  await expect(page.getByText("Terraform")).toBeVisible();
});

test("connect a mailbox: providers listed, IMAP form validated", async ({ page }) => {
  await signUp(page);
  await page.getByRole("button", { name: "Connect email" }).click();
  const dialog = page.getByRole("dialog", { name: "Connect a mailbox" });
  // This test server has no Google or Microsoft app configured.
  await expect(dialog.getByRole("button", { name: /Gmail.*Not set up on this server/ })).toBeDisabled();
  await expect(dialog.getByRole("button", { name: /Outlook.*Not set up on this server/ })).toBeDisabled();

  await dialog.getByRole("button", { name: /Other email \(IMAP\)/ }).click();
  await dialog.getByRole("button", { name: "Connect mailbox" }).click();
  await expect(dialog.getByText("Enter your email")).toBeVisible();
  await expect(dialog.getByText("Enter the app password")).toBeVisible();

  // An address on Outlook.com is pointed to the Outlook option by the API.
  await dialog.getByLabel("Email address").fill("someone@outlook.com");
  await dialog.getByLabel("App password").fill("abcd efgh ijkl mnop");
  await dialog.getByRole("button", { name: "Connect mailbox" }).click();
  await expect(dialog.getByText(/use “Connect Outlook” instead/)).toBeVisible();
});

test("the timezone comes from the browser and can be changed in Settings", async ({ page }) => {
  await signUp(page);
  const browserZone = await page.evaluate(() => Intl.DateTimeFormat().resolvedOptions().timeZone);
  await page.getByRole("link", { name: "Settings" }).click();
  const select = page.getByLabel("Timezone");
  await expect(select).toHaveValue(browserZone);
  await select.selectOption("Europe/Berlin");
  await expect(page.getByText("Timezone set to Europe/Berlin")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Timezone")).toHaveValue("Europe/Berlin");
});
