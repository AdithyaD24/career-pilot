import path from "node:path";

import { chromium, expect, test } from "@playwright/test";

import { addJob, PASSWORD, signUp } from "./helpers";

const RESUME = `Priya Sharma - Backend Engineer
- Built payment APIs in Python and FastAPI serving 2 million requests a day
- Tuned PostgreSQL queries, cutting p95 latency from 900 ms to 120 ms
Skills: Python, FastAPI, PostgreSQL, Docker`;

const POSTING = {
  source_url: "https://jobs.lever.co/acme/123",
  company: "Acme",
  role: "Platform Engineer",
  location: "Pune",
  work_mode: "hybrid",
  min_ctc: null,
  max_ctc: null,
  skills: ["Python", "Kubernetes"],
  description: "Build our platform with Python on Kubernetes and AWS. Kafka is a plus.",
  found: ["company", "role", "location", "work_mode", "skills"],
  source: "Lever"
};

test("save a resume, add a job from a shared link, and tailor the resume to it", async ({ page }) => {
  await signUp(page);

  // Resume: read from a file, check, save.
  await page.goto("/settings#resume");
  await page.getByLabel("Resume file").setInputFiles({
    name: "resume.txt",
    mimeType: "text/plain",
    buffer: Buffer.from(RESUME)
  });
  await expect(page.getByLabel("Resume text")).toHaveValue(RESUME);
  await page.getByRole("button", { name: "Save resume" }).click();
  await expect(page.getByText("Resume saved")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Resume text")).toHaveValue(RESUME);

  // The extension and bookmarklet open /?add=<link>: the form opens and reads the link.
  await page.route("**/api/v1/jobs/from-link", (route) => route.fulfill({ json: POSTING }));
  await page.goto(`/?add=${encodeURIComponent(POSTING.source_url)}`);
  const form = page.getByRole("dialog", { name: "Add opportunity" });
  await expect(form.getByText(/Filled in company, role, location, work mode, skills from Lever/)).toBeVisible();
  await expect(form.getByLabel("Job description (optional)")).toHaveValue(POSTING.description);
  await expect(page).toHaveURL(/\/$/); // the link is taken out of the address bar
  await form.getByRole("button", { name: "Save opportunity" }).click();
  await expect(page.getByRole("heading", { name: "Platform Engineer" })).toBeVisible();

  // Tailor: what matches, what's missing, and tips (no AI model in tests).
  await page.getByRole("button", { name: "Tailor resume for Platform Engineer at Acme" }).click();
  const tailor = page.getByRole("dialog", { name: "Tailor your resume" });
  const have = tailor.locator(".tailor-skills-have");
  const missing = tailor.locator(".tailor-skills-missing");
  await expect(have).toContainText("Python");
  await expect(missing).toContainText("Kubernetes");
  await expect(missing).toContainText("AWS");
  await expect(missing).toContainText("Kafka");
  await expect(tailor.getByRole("heading", { name: "Tips" })).toBeVisible();
  await expect(tailor).toContainText("OLLAMA_URL");
  await expect(tailor.getByRole("button", { name: "Add your resume" })).toBeHidden();
});

test("tailoring without a resume or description says what to add", async ({ page }) => {
  await signUp(page);
  await addJob(page, "Globex", "Data Analyst");
  await page.getByRole("button", { name: "Tailor resume for Data Analyst at Globex" }).click();
  const tailor = page.getByRole("dialog", { name: "Tailor your resume" });
  await expect(tailor).toContainText("no description or skills");
  await tailor.getByRole("button", { name: "Add the job description" }).click();
  await expect(page.getByRole("dialog", { name: "Edit opportunity" }).getByLabel("Job description (optional)")).toBeVisible();
  await page.keyboard.press("Escape");

  await page.getByRole("button", { name: "Tailor resume for Data Analyst at Globex" }).click();
  await page.getByRole("dialog", { name: "Tailor your resume" }).getByRole("link", { name: "Add your resume" }).click();
  await expect(page).toHaveURL(/\/settings#resume$/);
  await expect(page.getByLabel("Resume text")).toBeVisible();
});

test("settings offer a bookmarklet that opens CareerPilot with the page's link", async ({ page, baseURL }) => {
  await signUp(page);
  await page.getByRole("link", { name: "Settings" }).click();
  const bookmarklet = page.getByRole("link", { name: "Save to CareerPilot" });
  await expect(bookmarklet).toHaveAttribute("href", new RegExp(`^javascript:.*${baseURL}/\\?add=`));
});

test("signed out: the shared job link survives signing in", async ({ page }) => {
  const email = await signUp(page);
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/);

  await page.route("**/api/v1/jobs/from-link", (route) => route.fulfill({ json: POSTING }));
  await page.goto(`/?add=${encodeURIComponent(POSTING.source_url)}`);
  await expect(page).toHaveURL(/\/login\?next=%2F%3Fadd%3D/);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  const form = page.getByRole("dialog", { name: "Add opportunity" });
  await expect(form.getByLabel("Company")).toHaveValue("Acme");
});

test("sign-in never redirects to another site", async ({ page }) => {
  const email = await signUp(page);
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.goto("/login?next=//evil.example/steal");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Your next role is a pipeline." })).toBeVisible();
  await expect(page).toHaveURL(/^http:\/\/localhost:\d+\/$/);
});

// The extension: only Playwright's own Chromium can load an unpacked extension (branded Chrome can't).
test("the extension opens CareerPilot with the current page's link", async ({ browserName, baseURL }) => {
  test.skip(browserName !== "chromium" || Boolean(process.env.PW_CHANNEL), "needs Playwright's Chromium");
  const extension = path.resolve(__dirname, "../../extension");
  const context = await chromium.launchPersistentContext("", {
    channel: "chromium",
    args: [`--disable-extensions-except=${extension}`, `--load-extension=${extension}`]
  });
  try {
    let [worker] = context.serviceWorkers();
    worker ??= await context.waitForEvent("serviceworker");
    // Point it at this test site, then do what the toolbar button does on a job page.
    await worker.evaluate(`chrome.storage.sync.set({ appUrl: ${JSON.stringify(baseURL)} })`);
    const opened = context.waitForEvent("page", (p) => p.url().startsWith(baseURL!));
    await worker.evaluate(`save("https://jobs.lever.co/acme/123")`);
    const page = await opened;
    // Not signed in in this fresh browser: the link waits in the sign-in page's "next".
    await expect(page).toHaveURL(/\/login\?next=/);
    const next = new URL(page.url()).searchParams.get("next")!;
    expect(new URL(next, baseURL).searchParams.get("add")).toBe("https://jobs.lever.co/acme/123");
  } finally {
    await context.close();
  }
});
