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
- **Automatic pipeline**: recruiter emails (Gmail sync) and pasted messages move each job to the
  right stage. A local open-source AI model reads them, with keyword rules as a second opinion.
- Uncertain detections become suggestions to confirm; every change has a history and can be undone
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
        |         worker (python -m app.worker) ── Gmail API (read-only)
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
Gmail (read-only, every 15 min) ─┐
"Paste a message" ───────────────┴─► classify ─► match a job ─► decide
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
  their Gmail id, which is needed to skip them next time.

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

The refresh token is encrypted at rest (Fernet, key from `TOKEN_ENCRYPTION_KEY` or `SECRET_KEY`).
**Disconnect** deletes it and revokes access at Google.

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
| `TOKEN_ENCRYPTION_KEY` | derived from `SECRET_KEY` | Encrypts stored Gmail tokens |
| `OLLAMA_URL` | empty | Ollama server for the AI classifier; empty = keyword rules only |
| `OLLAMA_MODEL` | `qwen2.5:3b` | Any Ollama chat model |
| `OLLAMA_TIMEOUT_SECONDS` | `90` | Per message; falls back to rules on timeout |
| `AUTO_APPLY_MIN_CONFIDENCE` | `0.75` | Below this, detections become suggestions |
| `GMAIL_SYNC_INTERVAL_MINUTES` | `15` | How often the worker syncs |
| `GMAIL_INITIAL_LOOKBACK_DAYS` | `30` | How far back the first sync reads |
| `GMAIL_MAX_MESSAGES_PER_SYNC` | `50` | Emails fetched per sync |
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
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | How long a login lasts |
| `SEED_DEMO_DATA` | `false` | Create `demo@careerpilot.dev` / `demo-password` with sample jobs (never in production) |
| `DOCS_ENABLED` | on unless production | Serve `/docs`, `/redoc` and `/openapi.json` |
| `LOG_LEVEL` | `INFO` | Python log level |
| `CANDIDATE_SKILLS` | built-in list | Comma-separated skills used for match scoring |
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
```

## API

All application routes are versioned under `/api/v1`. Everything except `/health/*` and
the `/auth/*` sign-in, sign-up and password-reset routes requires `Authorization: Bearer <token>`, and users only
ever see their own jobs.

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/health/live` | Process is up (liveness probe) |
| `GET` | `/health/ready` | Database reachable (readiness probe) |
| `POST` | `/api/v1/auth/register` | Create an account, returns a token |
| `POST` | `/api/v1/auth/login` | OAuth2 password login (form: `username`, `password`) |
| `POST` | `/api/v1/auth/google` | Exchange a Google ID token for an access token |
| `POST` | `/api/v1/auth/forgot-password` | Email a reset link (same answer for every email) |
| `POST` | `/api/v1/auth/reset-password` | Set a new password with the emailed token |
| `GET` | `/api/v1/auth/me` | The current user |
| `GET` | `/api/v1/jobs` | List jobs: `status`, `search`, `limit`, `offset` |
| `POST` | `/api/v1/jobs` | Create a job |
| `GET` | `/api/v1/jobs/{id}` | Get one job |
| `PATCH` | `/api/v1/jobs/{id}` | Partially update a job |
| `DELETE` | `/api/v1/jobs/{id}` | Delete a job |
| `GET` | `/api/v1/analytics` | Count per stage, response rate, match metrics |
| `GET` | `/api/v1/jobs/{id}/events` | Stage history of a job |
| `POST` | `/api/v1/events/{id}/undo` | Undo a job's latest change |
| `POST` | `/api/v1/inbox/messages` | Paste a message; the pipeline updates itself |
| `GET` | `/api/v1/inbox/messages` | Processed messages (`?outcome=suggested` for the review queue) |
| `POST` | `/api/v1/inbox/messages/{id}/confirm` | Accept or correct a suggestion |
| `POST` | `/api/v1/inbox/messages/{id}/dismiss` | Dismiss a suggestion |
| `GET` | `/api/v1/integrations/gmail` | Gmail connection and AI status |
| `POST` | `/api/v1/integrations/gmail/connect` | Connect with a Google authorization code |
| `POST` | `/api/v1/integrations/gmail/sync` | Sync now (runs in the background) |
| `DELETE` | `/api/v1/integrations/gmail` | Disconnect and revoke |

## Roadmap

- Background reminders (follow-up dates) from the worker
- Outlook / IMAP sync next to Gmail
- Browser extension for importing listings
- LLM-assisted resume tailoring

## License

MIT

