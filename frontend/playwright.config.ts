// End-to-end tests: a real browser against a real API and a production build.
//
//   npm run test:e2e            (needs the backend's Python environment; see README)
//
// The API runs on :8010 with a throwaway SQLite database and the site on :3010, so the
// tests never touch your development data or servers.
import { defineConfig, devices } from "@playwright/test";

const API_PORT = 8010;
const WEB_PORT = 3010;
const PYTHON = process.env.PYTHON ?? "python";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  timeout: 60_000,
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    // Locally you can use an installed Chrome: PW_CHANNEL=chrome npm run test:e2e
    channel: process.env.PW_CHANNEL || undefined
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: `rm -f e2e.db && ${PYTHON} -m alembic upgrade head && ${PYTHON} -m uvicorn app.main:app --port ${API_PORT}`,
      cwd: "../backend",
      url: `http://localhost:${API_PORT}/health/live`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        ENVIRONMENT: "development",
        DATABASE_URL: "sqlite:///./e2e.db",
        CORS_ORIGINS: `http://localhost:${WEB_PORT}`,
        FRONTEND_URL: `http://localhost:${WEB_PORT}`,
        SEED_DEMO_DATA: "false",
        OLLAMA_URL: "",
        GOOGLE_CLIENT_ID: "",
        GOOGLE_CLIENT_SECRET: "",
        SMTP_HOST: "",
        // Every test signs up from 127.0.0.1: lift the per-IP sign-up limit for this throwaway API.
        SIGNUP_MAX_PER_IP_PER_HOUR: "10000"
      }
    },
    {
      command: `npx next build && npx next start -p ${WEB_PORT}`,
      url: `http://localhost:${WEB_PORT}/login`,
      reuseExistingServer: false,
      timeout: 300_000,
      env: {
        NEXT_PUBLIC_API_URL: `http://localhost:${API_PORT}`,
        NEXT_PUBLIC_GOOGLE_CLIENT_ID: "",
        NEXT_DIST_DIR: ".next-e2e"
      }
    }
  ]
});
