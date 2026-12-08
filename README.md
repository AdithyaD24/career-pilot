# CareerPilot

A full-stack job application command center built for modern software developers. CareerPilot tracks opportunities, ranks them against a candidate's skills, and turns an unstructured job search into a measurable pipeline.

## Why this project

This repository demonstrates production-oriented skills commonly requested in React, Next.js, and Python backend roles:

- Next.js App Router, React, and TypeScript
- Accessible, responsive product UI without a component-library dependency
- FastAPI with typed request/response contracts
- SQLAlchemy persistence with SQLite locally and PostgreSQL support in production
- JWT authentication (OAuth2 password flow, Argon2 hashing) with per-user data
- Sign in with Google, and password reset by email with single-use expiring links
- shadcn/ui components, react-hook-form + zod validation, and lucide-react icons
- Skill-based job matching and pipeline analytics
- Alembic migrations, Pytest API tests, Ruff linting and GitHub Actions CI
- Non-root Dockerfiles, liveness/readiness probes and Docker Compose

## Features

- Nine pipeline stages (saved, applied, in review, assessment, interview, offer, accepted,
  rejected, withdrawn), one card per stage. Click a card to filter the list.
- **Automatic pipeline**: recruiter emails (Gmail, Outlook or any IMAP mailbox) and pasted messages move each job to the
  right stage. A local open-source AI model reads them, with keyword rules as a second opinion.
- Uncertain detections become suggestions to confirm; every change has a history and can be undone
- Edit any job; follow-up dates show as due/overdue and the worker emails a reminder at 8 am in your timezone
- **Add from a job link**: paste a posting URL (Greenhouse, Lever, or any page with schema.org
  job data) and the form fills itself in
- **Import and export CSV**: bring a spreadsheet in (with a dry-run preview of every row) or take
  everything out; files open cleanly in Excel and Google Sheets
- **Applications over time**: a weekly chart of applications and replies (8 weeks to 6 months),
  with a table view
- **Tailor resume**: save your resume once (paste it, or read it from a PDF or Word file). For each
  job, see which of its skills your resume shows and which it misses, with concrete changes to
  make. With a local AI model, you also get a summary and edits written for that job.
- **Save jobs from your browser**: a Chrome/Edge extension and a bookmarklet open CareerPilot with
  the posting already read
- **Dark mode** (light, dark or follow the device)
- Settings: your own skills (for match scores), resume, theme, timezone, password, signed-in devices, delete account
- Secure cookie sessions that renew while you work and ask "Still there?" when you're idle
- Add, update, and delete job applications
- Deterministic match scoring against a developer profile
- Upcoming interview and follow-up indicators
- Seed data for immediate demonstration

## Architecture

```text
Next.js client (:3000)
        |
        | REST/JSON  /api/v1/*
        v
FastAPI service (:8000)   routes -> services -> SQLAlchemy models
        |        \
        |         worker (python -m app.worker) ── Gmail / Microsoft Graph / IMAP (read-only)
        |                 \
        |                  Ollama (optional local AI model)
        v
SQLite locally / PostgreSQL or Supabase in production   (schema managed by Alembic)
```

## Run with Docker

```bash
cp .env.example .env        # set POSTGRES_PASSWORD and SECRET_KEY
docker compose up --build
```

Compose starts PostgreSQL, runs `alembic upgrade head` once in the `migrate` service, then starts
the API and the web app. Open `http://localhost:3000`. API docs are at `http://localhost:8000/docs`
when `ENVIRONMENT` is not `production`, or when `DOCS_ENABLED=true`.

`NEXT_PUBLIC_API_URL` is compiled into the frontend at **build** time, so rebuild the `web` image
after changing it.

## Run locally

Backend (http://localhost:8000):

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
alembic upgrade head
uvicorn app.main:app --reload
```

Worker, in a second terminal: syncs connected mailboxes and sends follow-up reminders. The app
works without it; those two things then just don't happen on their own.

```bash
cd backend && source .venv/bin/activate
python -m app.worker
```

Frontend (http://localhost:3000):

```bash
cd frontend
cp .env.example .env.local
npm install
npm run dev
```

New to FastAPI? Read [docs/FASTAPI_GUIDE.md](docs/FASTAPI_GUIDE.md). It walks through a request
from end to end and ends with an exercise.

## Sign in with Google (optional)

1. In [Google Cloud Console](https://console.cloud.google.com/apis/credentials), create an
   **OAuth client ID** of type **Web application**.
2. Under **Authorized JavaScript origins**, add every frontend URL, for example
   `http://localhost:3000` and `https://app.yourdomain.com`. No redirect URI is needed: the
   button returns an ID token directly.
3. Set the same client ID in both places:
   - `backend/.env`: `GOOGLE_CLIENT_ID=...` (the API checks tokens were issued for it)
   - `frontend/.env.local`: `NEXT_PUBLIC_GOOGLE_CLIENT_ID=...` (shows the button)
   - Docker: `GOOGLE_CLIENT_ID=...` in the root `.env` covers both.

Without a client ID, the Google button is hidden and `POST /auth/google` returns 503. If a
Google email matches an existing account, the accounts are linked. If that account's email was
never verified, its password is removed first (protection against "pre-account takeover"); the
owner can set a new one with **Forgot password**.

## Automatic pipeline updates

```text
Mailbox (read-only, every 15 min) ┐
"Paste a message" ────────────────┴─► classify ─► match a job ─► decide
                                       │                           ├─ confident + later stage → move it (undoable)
               Ollama model (optional) ┤                           ├─ new "thanks for applying" → create the job
               + keyword rules         ┘                           ├─ unsure → "Needs your review"
                                                                   └─ older news / closed job → no change
```

Rules that keep it safe:

- Jobs only move **forward** automatically. Rejected or withdrawn can happen from any open stage,
  accepted only from offer, and a closed job (accepted, rejected, withdrawn) never changes on its own.
- A change is applied automatically only when its confidence is at least `AUTO_APPLY_MIN_CONFIDENCE`
  (0.75). If the AI and the rules disagree, the user is asked to confirm.
- Every change is recorded (`job_events`), and the latest one can be undone from the job's history or
  from the toast.
- Emails are untrusted input: the model may only answer in a fixed JSON schema, and may only name one
  of the user's own jobs.
- Only a 400-character snippet of job-related emails is stored. Unrelated emails keep nothing but
  their message id, which is needed to skip them next time.

**AI model (optional).** Install [Ollama](https://ollama.com), then:

```bash
ollama serve                 # in its own terminal
ollama pull qwen2.5:3b       # ~2 GB; llama3.2:3b or a larger model also work
# backend/.env
OLLAMA_URL=http://localhost:11434
```

With Docker: `docker compose --profile ai up` and `OLLAMA_URL=http://ollama:11434` in `.env`. The
model runs on your own machine, so email text is never sent to a third-party AI service. Without
`OLLAMA_URL`, keyword rules alone classify messages.

**Gmail sync (optional).** Use the same Google OAuth client as sign-in:

1. In Google Cloud Console, enable the **Gmail API** and add the scope
   `https://www.googleapis.com/auth/gmail.readonly` to the OAuth consent screen. While the app is in
   "Testing" mode, add your Google account as a test user.
2. Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` (backend) and `NEXT_PUBLIC_GOOGLE_CLIENT_ID`
   (frontend).
3. Run the worker next to the API: `python -m app.worker` (Docker Compose runs it as `worker`).
   **Connect Gmail** on the dashboard also starts a sync right away, and **Sync now** runs one on demand.

**Outlook / Microsoft 365 sync (optional).**

1. In the Azure portal, open **Microsoft Entra ID → App registrations → New registration**.
   Choose "Accounts in any organizational directory and personal Microsoft accounts", and add a
   **Web** redirect URI: `FRONTEND_URL` + `/integrations/outlook/callback`
   (e.g. `http://localhost:3000/integrations/outlook/callback`).
2. Under **API permissions**, add the Microsoft Graph delegated permissions `Mail.Read`,
   `offline_access` and `User.Read`. Under **Certificates & secrets**, create a client secret.
3. Set `MICROSOFT_CLIENT_ID` and `MICROSOFT_CLIENT_SECRET` (and `MICROSOFT_TENANT` to limit sign-in
   to one organization). **Connect Outlook** then appears in the "Connect a mailbox" dialog.

**Any other mailbox over IMAP** (Yahoo, Zoho, iCloud, Fastmail, a company mail server). Create an
*app password* in the mail provider's security settings and choose **Email (IMAP)**. The server
is guessed from the address for well-known providers. CareerPilot opens the inbox read-only
(`EXAMINE`, `BODY.PEEK`), so nothing is marked as read, and it only connects over TLS (port 993)
to public addresses. Turn it off with `IMAP_ENABLED=false`.

Tokens and app passwords are encrypted at rest (Fernet, key from `TOKEN_ENCRYPTION_KEY` or
`SECRET_KEY`). **Disconnect** deletes them (and revokes access at Google for Gmail). Each user can
connect one mailbox of each kind.

## Import, export and job links

- **Export CSV** downloads every job. Cells that start with `=`, `+`, `-` or `@` are prefixed with
  `'` so a spreadsheet never runs them as formulas.
- **Import CSV** accepts the export, a template (download it from the import dialog) or your own
  spreadsheet. Common column names are recognised ("Company", "Organisation", "Position", "Status",
  "Date applied", "CTC"...), and stage words such as "Interviewing" or "Ghosted" are mapped onto the
  pipeline. Every file is checked first. Rows that already exist (same company and role) are
  skipped, and rows with problems are listed with the reason. Limit: 5 MB and 2,000 rows.
- **Add from a job link** reads the posting's public page once and fills in only the empty fields.
  Greenhouse and Lever postings use their public APIs; other sites need schema.org `JobPosting`
  data (most career sites have it). Only public `http(s)` addresses are fetched, and every redirect
  is re-checked. Pages are capped at 2 MB and 15 seconds. LinkedIn and other sites that block
  automated reading say so, and you can type the details in yourself.

## Tailor resume

Save your resume in **Settings → Resume**. Paste it, or **Read from a file** (PDF, Word .docx or
text, up to 2 MB; scanned images have no text to read). The file is read once into text, which you
check before saving; only the text is stored. Then click the wand button on any job.

- **Always:** the job's skills (from its skill list and its description) are compared with your
  resume and profile skills: *In your resume* and *Not in your resume*. Tips follow from that.
- **With `OLLAMA_URL` set:** the local model also writes a summary for this job and specific edits
  to your bullets. It runs on your own machine or server, so the resume never goes to a
  third-party AI service. It is told to use only facts from your resume, and the posting is treated
  as untrusted text. Still, check every line before you use it.
- Jobs added from a link keep the posting's text in **Job description**. For other jobs, paste it
  into the job (Edit) for better results.

## Save jobs from your browser

- **Extension (Chrome, Edge, Brave):** load the [`extension`](extension/) folder with **Load
  unpacked** on `chrome://extensions`, then enter your CareerPilot address in its options. Click
  its button on a posting, or right-click a link → **Save link to CareerPilot**.
- **Bookmarklet (any browser):** drag the button from **Settings → Save jobs from your browser**
  to your bookmarks bar.

Both open `<your CareerPilot>/?add=<link>`. The form opens and reads the link. Nothing is saved
until you click Save. If you aren't signed in, you return to the form after signing in. The
extension never sees your account: it only opens that address.

## Sessions and security

- Signing in sets two **httpOnly cookies**: a 15-minute access token and a refresh token that
  only `/api/v1/auth` ever receives. Page scripts can't read either, so an XSS bug can't steal
  the session. Changes also need an `X-CSRF-Token` header.
- **While you work, the session renews itself.** After 10 idle minutes, a "Still there?" dialog
  asks first; **Continue** resumes without signing in again. A session ends after 7 days
  without use or 30 days in total.
- Refresh tokens are single-use: reusing an old one (a stolen copy) ends the session.
- If the API can't be reached when a page opens, the page says so and offers **Try again**.
  You stay signed in; a dropped connection is never treated as a sign-out.
- Sign-ups are limited per IP address (`SIGNUP_MAX_PER_IP_PER_HOUR`), and the confirmation
  email can be re-sent once a minute (five times a day).
- **Settings** shows every signed-in device, so you can sign one out or sign out everywhere.
  Changing or resetting the password signs out the other devices.
- **Deploying:** the browser only sends the cookies if the site and the API are on the *same
  site*, e.g. `app.example.com` and `api.example.com` (or one domain with a reverse proxy).
  Serve both over HTTPS: cookies are `Secure` in production.

## Password reset emails

"Forgot password?" emails a link that works once and expires after
`PASSWORD_RESET_EXPIRE_MINUTES` (30). Resetting signs the user out of every existing session.

- **Locally**, leave `SMTP_HOST` empty. The email, including the link, is printed in the
  backend terminal.
- **In production**, set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD` and
  `EMAIL_FROM` for any SMTP provider (Gmail with an app password, SendGrid, Amazon SES, Resend,
  Mailgun...), and set `FRONTEND_URL` to your site's public URL so links point at it.

## Use Supabase as the database

Supabase is hosted PostgreSQL, so no code changes are needed: point `DATABASE_URL` at it.
The app keeps its own authentication (the `users` table and JWTs); Supabase is used only as the database.

1. Create a project at [supabase.com](https://supabase.com) and note the database password.
2. Open **Connect** and copy the **Session pooler** URI (IPv4, port `5432`). The direct
   connection is IPv6-only on the free tier. The transaction pooler (port `6543`) also works,
   because the app detects it and turns off prepared statements, but use the session pooler
   for migrations.
3. Put it in `backend/.env` (local) or the root `.env` (Docker). URL-encode special
   characters in the password (`@` → `%40`, `#` → `%23`):
   ```bash
   DATABASE_URL=postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres
   ```
   `postgresql://` is rewritten to use the psycopg 3 driver, and SSL is required automatically.
4. Create the tables: `cd backend && alembic upgrade head`
5. Start the API as usual.

**Security:** Supabase exposes every table in the `public` schema through its REST API. The
migrations enable **Row Level Security** (with no policies) on every table, so the public
`anon` key can't read users or jobs. Only this backend, connecting as the table owner, can.
Any new table must enable RLS in its migration. A CI test fails if one doesn't.

**Connections:** each worker process keeps up to `DB_POOL_SIZE + DB_MAX_OVERFLOW` connections.
Keep `workers × replicas × that` under your Supabase plan's connection limit.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | `development`, `test` or `production` |
| `DATABASE_URL` | `sqlite:///./career_pilot.db` | SQLite locally; a PostgreSQL / Supabase URL in production |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | `5` / `5` | Connections per worker process |
| `DB_POOL_RECYCLE_SECONDS` | `300` | Replace connections before poolers drop idle ones |
| `FRONTEND_URL` | `http://localhost:3000` | Public site URL used in reset emails |
| `GOOGLE_CLIENT_ID` | empty | Enables Google sign-in (also `NEXT_PUBLIC_GOOGLE_CLIENT_ID` on the frontend) |
| `GOOGLE_CLIENT_SECRET` | empty | Enables Gmail sync (same OAuth client) |
| `MICROSOFT_CLIENT_ID` / `MICROSOFT_CLIENT_SECRET` | empty | Enable Outlook / Microsoft 365 sync |
| `MICROSOFT_TENANT` | `common` | `common`, `organizations`, `consumers` or a tenant ID |
| `IMAP_ENABLED` | `true` | Allow connecting other mailboxes over IMAP |
| `TOKEN_ENCRYPTION_KEY` | derived from `SECRET_KEY` | Encrypts stored mailbox tokens and app passwords |
| `OLLAMA_URL` | empty | Ollama server for the AI classifier; empty = keyword rules only |
| `OLLAMA_MODEL` | `qwen2.5:3b` | Any Ollama chat model |
| `OLLAMA_TIMEOUT_SECONDS` | `90` | Per message; falls back to rules on timeout |
| `AUTO_APPLY_MIN_CONFIDENCE` | `0.75` | Below this, detections become suggestions |
| `MAIL_SYNC_INTERVAL_MINUTES` | `15` | How often the worker syncs mailboxes (old name `GMAIL_SYNC_INTERVAL_MINUTES` still works) |
| `MAIL_INITIAL_LOOKBACK_DAYS` | `30` | How far back the first sync reads (also `GMAIL_…`) |
| `MAIL_MAX_MESSAGES_PER_SYNC` | `50` | Job emails processed per sync (also `GMAIL_…`) |
| `PASSWORD_RESET_EXPIRE_MINUTES` | `30` | Reset link lifetime |
| `SMTP_HOST` / `SMTP_PORT` | empty / `587` | Mail server; empty prints emails to the log (dev) |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | empty | Mail server login |
| `EMAIL_FROM` | `CareerPilot <no-reply@careerpilot.local>` | Sender address |
| `LOGIN_MAX_FAILURES_PER_EMAIL` | `5` | Failed logins per email before 429 |
| `LOGIN_MAX_FAILURES_PER_IP` | `20` | Failed logins per client IP before 429 |
| `LOGIN_WINDOW_MINUTES` | `15` | Sliding window for the two limits above |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | Proxies trusted to set `X-Forwarded-For` (Docker) |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated origins allowed to call the API |
| `SECRET_KEY` | dev-only value | JWT signing key; **required** (random, 32+ chars) in production |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | Access token lifetime (renewed automatically) |
| `REFRESH_TOKEN_IDLE_DAYS` | `7` | A session ends after this many days without use |
| `SESSION_MAX_DAYS` | `30` | ...and after this many days in total |
| `COOKIE_SECURE` | on in production | Send session cookies over HTTPS only |
| `COOKIE_SAMESITE` | `lax` | `lax` or `strict` |
| `COOKIE_DOMAIN` | empty | Only if the API and site need a shared parent domain |
| `EMAIL_VERIFICATION_EXPIRE_HOURS` | `48` | Email confirmation link lifetime |
| `PASTE_MAX_PER_HOUR` | `30` | Pasted messages per user per hour |
| `LINK_LOOKUPS_PER_HOUR` | `30` | "Add from job link" lookups per user per hour |
| `TAILOR_PER_HOUR` | `20` | "Tailor resume" requests per user per hour |
| `SIGNUP_MAX_PER_IP_PER_HOUR` | `10` | New accounts per client IP per hour |
| `FOLLOW_UP_REMINDERS_ENABLED` | `true` | Worker emails due follow-ups (confirmed emails only) |
| `SEED_DEMO_DATA` | `false` | Create `demo@careerpilot.dev` / `demo-password` with sample jobs (never in production) |
| `DOCS_ENABLED` | on unless production | Serve `/docs`, `/redoc` and `/openapi.json` |
| `LOG_LEVEL` | `INFO` | Python log level |
| `CANDIDATE_SKILLS` | built-in list | Skills given to the demo account (users set their own in Settings) |
| `WEB_CONCURRENCY` | `2` | Uvicorn worker processes (Docker) |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | API URL used by the browser (frontend build time) |

## Test

```bash
cd backend
ruff check . && ruff format --check .
pytest
alembic check          # models and migrations are in sync
# PostgreSQL-only tests (migrations, row level security), against a throwaway database:
TEST_POSTGRES_URL=postgresql+psycopg://user:pass@localhost:5432/test pytest tests/test_database.py
```

```bash
cd frontend
npm run lint
npm run build
# End-to-end browser tests. They start their own API (:8010, throwaway SQLite) and site (:3010).
npx playwright install chromium              # once (or use an installed Chrome: PW_CHANNEL=chrome)
PYTHON=.venv/bin/python npm run test:e2e     # PYTHON = the backend's Python, relative to backend/
```

## API

All application routes are versioned under `/api/v1`. Everything except `/health/*` and the
sign-in, sign-up, refresh and password-reset routes needs a session: browsers use the httpOnly
session cookies (plus an `X-CSRF-Token` header on changes), and API clients can send
`Authorization: Bearer <access_token>` instead. Users only ever see their own data.

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/health/live` | Process is up (liveness probe) |
| `GET` | `/health/ready` | Database reachable (readiness probe) |
| `POST` | `/api/v1/auth/register` | Create an account and sign in (sends a confirmation email) |
| `POST` | `/api/v1/auth/login` | OAuth2 password login (form: `username`, `password`) |
| `POST` | `/api/v1/auth/google` | Sign in with a Google ID token |
| `POST` | `/api/v1/auth/refresh` | Renew the session (refresh cookie; rotates it) |
| `POST` | `/api/v1/auth/logout` | Sign out this browser |
| `POST` | `/api/v1/auth/logout-all` | Sign out every device |
| `GET` | `/api/v1/auth/sessions` | Devices where you're signed in |
| `DELETE` | `/api/v1/auth/sessions/{id}` | Sign out one device |
| `PATCH` | `/api/v1/auth/me` | Update name, skills, timezone, reminder preference |
| `GET` | `/api/v1/auth/me/resume` | Your saved resume (plain text) |
| `PUT` | `/api/v1/auth/me/resume` | Save your resume; empty text removes it |
| `POST` | `/api/v1/auth/me/resume/extract` | Read the text of a PDF, DOCX or TXT file (multipart `file`; nothing is saved) |
| `POST` | `/api/v1/auth/change-password` | Change (or first set) the password; signs out other devices |
| `DELETE` | `/api/v1/auth/me` | Delete the account and all its data |
| `POST` | `/api/v1/auth/verify-email` | Confirm the email with the emailed token |
| `POST` | `/api/v1/auth/verify-email/resend` | Send the confirmation email again |
| `POST` | `/api/v1/auth/forgot-password` | Email a reset link (same answer for every email) |
| `POST` | `/api/v1/auth/reset-password` | Set a new password with the emailed token |
| `GET` | `/api/v1/auth/me` | The current user |
| `GET` | `/api/v1/jobs` | List jobs: `status`, `search`, `limit`, `offset` |
| `POST` | `/api/v1/jobs` | Create a job |
| `GET` | `/api/v1/jobs/export` | Download every job as CSV |
| `GET` | `/api/v1/jobs/import/template` | A CSV template with an example row |
| `POST` | `/api/v1/jobs/import` | Import a CSV (multipart `file`; `?dry_run=true` only checks it) |
| `POST` | `/api/v1/jobs/from-link` | Read a job posting URL into a draft (nothing is saved) |
| `POST` | `/api/v1/jobs/{id}/tailor` | Compare your resume with the job; suggested changes |
| `GET` | `/api/v1/jobs/{id}` | Get one job |
| `PATCH` | `/api/v1/jobs/{id}` | Partially update a job |
| `DELETE` | `/api/v1/jobs/{id}` | Delete a job |
| `GET` | `/api/v1/analytics` | Count per stage, response rate, match metrics |
| `GET` | `/api/v1/analytics/timeline` | Applications, replies, interviews and offers per week (`weeks`=4–52) |
| `GET` | `/api/v1/jobs/{id}/events` | Stage history of a job |
| `POST` | `/api/v1/events/{id}/undo` | Undo a job's latest change |
| `POST` | `/api/v1/inbox/messages` | Paste a message; the pipeline updates itself |
| `GET` | `/api/v1/inbox/messages` | Processed messages (`?outcome=suggested` for the review queue) |
| `POST` | `/api/v1/inbox/messages/{id}/confirm` | Accept or correct a suggestion |
| `POST` | `/api/v1/inbox/messages/{id}/dismiss` | Dismiss a suggestion |
| `GET` | `/api/v1/integrations` | Connected mailboxes, available providers and AI status |
| `POST` | `/api/v1/integrations/gmail/connect` | Connect Gmail with a Google authorization code |
| `GET` | `/api/v1/integrations/outlook/authorize` | Start the Microsoft sign-in (returns the URL; PKCE) |
| `POST` | `/api/v1/integrations/outlook/connect` | Finish it with the returned code and state |
| `POST` | `/api/v1/integrations/imap/connect` | Connect a mailbox with an app password |
| `POST` | `/api/v1/integrations/{provider}/sync` | Sync now (runs in the background) |
| `DELETE` | `/api/v1/integrations/{provider}` | Disconnect (and revoke where the provider supports it) |

## Roadmap

- Publish the extension on the Chrome Web Store
- Cover-letter drafts from the same resume and posting

## License

MIT

