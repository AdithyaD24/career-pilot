# Learning FastAPI through CareerPilot

This guide walks through the backend in the order a request travels through it.
Open each file as you read. Every file is short and does one job.

## 1. The map

```text
backend/app/
├── main.py                  create_app(): wires everything together
├── core/
│   ├── config.py            Settings from environment variables (pydantic-settings)
│   ├── logging.py           Log format
│   ├── middleware.py        Code that runs around every request (request id, timing)
│   ├── security.py          Password hashing + JWT create/verify
│   ├── google.py            Verify "Sign in with Google" ID tokens (RS256)
│   ├── netguard.py          Only public addresses: blocks requests to localhost / private networks
│   ├── fetch.py             Fetch a web page safely (size, time and redirect limits)
│   ├── email.py             SMTP email (or log output in development)
│   └── errors.py            Domain errors → HTTP responses
├── db/
│   ├── base.py              SQLAlchemy Base class
│   ├── session.py           Engine + get_db() dependency
│   └── seed.py              Demo data
├── models/                  Database tables (SQLAlchemy ORM): job.py, user.py
├── schemas/                 API request/response shapes (Pydantic): job.py, user.py
├── services/
│   ├── jobs.py              Business logic: list/create/update/delete, analytics
│   ├── users.py             Registration and credential checks
│   ├── matching.py          Pure function: match score
│   ├── mail/                One module per mailbox provider: gmail.py, outlook.py, imap.py
│   ├── csv_io.py            CSV export and import (with a dry run)
│   ├── job_link.py          Read a job posting URL into a draft
│   ├── timeline.py          Weekly activity for the chart
│   ├── resume.py            The resume as text; reading PDF / DOCX files safely
│   ├── tailor.py            Compare a resume with a job; AI or rule-based suggestions
│   └── rate_limit.py        A small database-backed rate limiter
└── api/
    ├── deps.py              Reusable dependencies (DbSession, CurrentUser)
    ├── health.py            /health/live, /health/ready
    └── v1/
        ├── router.py        Mounts everything under /api/v1
        └── routes/          auth.py, jobs.py, analytics.py: the endpoints
```

The rule that keeps this tidy: **each layer only talks to the one below it.**

```text
routes (HTTP)  →  services (logic)  →  models (database)
     ↑ uses schemas to validate input and shape output
```

Routes never write SQL. Services never import FastAPI or raise `HTTPException`.

## 2. Follow one request: `POST /api/v1/jobs`

1. **Uvicorn** (the ASGI server) receives the HTTP request and hands it to `app` in `main.py`.
2. **Middleware** (`core/middleware.py`) runs first. It assigns an `X-Request-ID` and starts a timer.
   `CORSMiddleware` checks that the browser's origin is allowed.
3. **Routing**: `api/v1/router.py` added the prefix `/api/v1`, and `routes/jobs.py` declared
   `@router.post("")` under the prefix `/jobs`. FastAPI matches the request to `create_job`.
4. **Dependencies**: the route signature asks for `db: DbSession` and `user: CurrentUser`.
   FastAPI calls `get_db()` to open a session, then `get_current_user()`, which reads the
   `Authorization: Bearer ...` header, verifies the JWT and loads the user. If the token is
   missing or bad, it raises `UnauthorizedError` and the request stops here with a **401**.
5. **Validation**: the signature also asks for `payload: JobCreate`. FastAPI parses the JSON body
   into that Pydantic model. Field rules (`min_length`, `ge=0`), the `AfterValidator`s and the
   `model_validator` all run. **If anything fails, FastAPI replies `422` with details and your
   function never runs.**
6. **Your code** runs: `job_service.create_job(db, user.id, payload)` inserts the row owned by
   that user, and
   `to_read()` converts the ORM object into a `JobRead` with a computed `match_score`.
7. **Response**: `response_model=JobRead` makes FastAPI serialize exactly those fields and
   nothing else. `status_code=201` sets the status.
8. **Cleanup**: `get_db()` resumes after its `yield` and closes the session.
   The middleware logs `POST /api/v1/jobs -> 201 in 3.1ms request_id=...`.

If the service raises `NotFoundError`, the handler in `core/errors.py` turns it into
`404 {"detail": "Job 7 not found"}`.

## 3. Core concepts and where to find them

| Concept | What it does | Where |
| --- | --- | --- |
| Path operation | A function bound to a method and path | `@router.get("/{job_id}")` in `routes/jobs.py` |
| Path params | Read from the URL, type-converted | `job_id: int` |
| Query params | Read from `?key=value`, with constraints | `limit: Annotated[int, Query(ge=1, le=200)] = 50` |
| Request body | A Pydantic model parameter | `payload: JobCreate` |
| `response_model` | Filters and documents the output | `response_model=JobPage` |
| Dependency injection | Shared setup such as DB sessions and auth | `api/deps.py`, `db/session.py` |
| `APIRouter` | Groups endpoints and adds a prefix and tags | `routes/*.py`, `v1/router.py` |
| Lifespan | Startup and shutdown hooks | `lifespan()` in `main.py` |
| Exception handlers | Map exceptions to responses | `core/errors.py` |
| Middleware | Wraps every request | `core/middleware.py` |
| Settings | Typed config from env vars | `core/config.py` |
| `dependency_overrides` | Swap dependencies in tests | `tests/conftest.py` |
| `BackgroundTasks` | Run work after the response is sent | `sync_now()` in `routes/integrations.py` |
| Multiple path prefixes in one router | Routes that span resources | `routes/inbox.py` (`/inbox/...`, `/events/...`) |

**`def` vs `async def`:** our routes are plain `def` because SQLAlchemy's `Session` is
synchronous. FastAPI runs `def` routes in a thread pool, so they don't block the server.
Use `async def` only when everything you call inside is awaitable (for example an async DB
driver or `httpx.AsyncClient`). A blocking call inside `async def` freezes the entire server.

**Models vs schemas:** `models/job.py` is the table. `schemas/job.py` is the API contract.
`JobCreate` (input), `JobUpdate` (partial input) and `JobRead` (output) are three views of
one table. That's why a client can't send `id` or `match_score`.

### Background work: `BackgroundTasks` vs a worker process

"Sync now" must not make the browser wait while 50 emails are read, so the route returns
`202 Accepted` at once and schedules the sync:

```python
@router.post("/{provider}/sync", status_code=202)
def sync_now(provider: MailProvider, user: CurrentUser, tasks: BackgroundTasks, factory: SessionFactory, ...):
    tasks.add_task(mail.sync_user, factory, user.id, provider)   # runs after the response is sent
    return ...
```

Two details matter here:

- **The task opens its own DB session** (`factory`). The request's session (`get_db`) is closed
  once the response is sent, which is before the task runs.
- **`SessionFactory` is a dependency** (`get_session_factory`), so tests can point background
  tasks at the test database with `app.dependency_overrides`, the same way they swap `get_db`.

`BackgroundTasks` runs inside the API process, which suits short one-off jobs. Periodic work,
such as syncing every account every 15 minutes, lives in a separate process (`app/worker.py`).
One worker does the scheduling however many API replicas run, and it never slows down requests.
For heavier queues you would reach for Celery, RQ or arq. The structure stays the same: routes
enqueue, workers call the same service functions.

### Calling other services (Google, Ollama)

`core/http.py` is the one place that makes outgoing API calls. Services call
`http.request_json(...)`, and tests replace that single function with a fake
(`monkeypatch.setattr(http, "request_json", fake)`). See `tests/test_automation.py` (`FakeGoogle`)
and `tests/test_classifier.py`. The test suite therefore never needs network access or real
credentials.

**One interface, several providers.** Gmail, Outlook and IMAP look nothing alike (a REST API,
Microsoft Graph, a 1980s text protocol), but `services/mail/base.py` defines one `Provider`
shape: `fetch(connection, since=..., limit=..., seen=...)` returns `FetchedMessage`s. The sync loop
in `services/mail/__init__.py` doesn't know which provider it is talking to. Adding a fourth one
means a new module and one line in `PROVIDERS`; the tests use fake providers the same way.

**Fetching user-supplied URLs (SSRF).** "Add from job link" fetches an address the *user* typed.
Without care, `http://localhost:8000/...` or `http://169.254.169.254/` (cloud metadata) would
let anyone read the server's private network. `core/netguard.py` resolves the host name, refuses
if any address is not public, and then connects to **that exact IP**. Otherwise a DNS server
could answer "public" to the check and "private" to the connection. Every redirect is checked
again. The IMAP connection uses the same guard.
### The automatic pipeline in one picture

```text
POST /inbox/messages ─┐                       services/classifier/  (Ollama + keyword rules)
worker → mailboxes ───┴─► services/inbox.process_message ──► services/pipeline.is_automatic_move_allowed
                                    │                                  (forward-only rules)
                                    └─► services/activity.change_status ─► job_events (history, undo)
```

Every status change, whether made by you, by a message or by an undo, goes through
`change_status()`. That single choke point is what makes history and undo reliable.

## 4. Authentication: how it works

```text
1. POST /api/v1/auth/login   form: username=<email>&password=...
      → services/users.authenticate(): look up the user, verify the Argon2 hash
      → services/sessions.start_session(): a user_sessions row + a random refresh token
      → core/security.create_access_token(): sign {"sub": user_id, "sid": session_id, "exp": +15 min}
      ← Set-Cookie: cp_access=<JWT>   (httpOnly, path=/)
      ← Set-Cookie: cp_refresh=<random> (httpOnly, path=/api/v1/auth)
      ← {"access_token": ..., "csrf_token": ..., "session_expires_at": ..., "user": {...}}

2. POST /api/v1/jobs         Cookie: cp_access=...   X-CSRF-Token: <csrf_token>
      → deps.get_auth(): verify the JWT, check its session is still active,
        and (for cookie requests that change data) check the CSRF header
      → services/jobs.create_job(db, user.id, ...)

3. 15 minutes later: POST /api/v1/auth/refresh   Cookie: cp_refresh=...
      → services/sessions.refresh(): swap the refresh token for a new one (rotation)
      ← new cookies + a new csrf_token
```

Things worth noticing in the code:

- **Why cookies, not localStorage.** An httpOnly cookie can't be read by JavaScript, so an XSS
  bug can't steal the session. The cost: browsers send cookies automatically, even on requests
  another site triggers (CSRF). Two defences: `SameSite=Lax` cookies, and the `X-CSRF-Token`
  header, an HMAC of the session id that only our own page receives (`core/security.py`).
- **Short access token + refresh token.** The access token lives 15 minutes, so a leaked one
  is useless soon. The refresh token keeps you signed in for days. It is only sent to
  `/api/v1/auth/*` and is stored *hashed* in `user_sessions`.
- **Rotation and theft detection.** Each refresh token works once. If an old one comes back,
  someone copied it, and `sessions.refresh()` revokes the whole session. A 30-second grace
  period lets two tabs refresh at the same moment.
- **Real sign-out.** The JWT names its session (`sid`), and `get_auth` checks that the session
  is active on every request. Signing out, "sign out everywhere", changing or resetting the
  password, and deleting the account take effect immediately, not when tokens expire.
- **Two ways in.** Browsers use cookies; API clients and the `/docs` **Authorize** button use
  `Authorization: Bearer <access_token>`. Bearer requests need no CSRF header, because no
  browser attaches that header automatically.
- **Authentication vs authorization.** `get_auth` answers "who are you?". Filtering every
  query by `user_id` in the services answers "what may you touch?". Both are needed.
- **Another user's job returns 404, not 403**, so nobody can learn which ids exist.
- **The same error for a wrong email and a wrong password**, plus a dummy hash check for
  unknown emails, so attackers can't find out which emails are registered.

**On the frontend** (`lib/session.ts`, `components/session-provider.tsx`), the access token is
renewed a minute before it expires. If you were active in the last 10 minutes, this happens
silently. If not, a "Still there?" dialog asks first; if nobody answers, the session pauses
until **Continue**. A request that gets a 401 tries one refresh and retries; if the session is
really over, a dialog asks you to sign in again.

### Google sign-in and password reset

- **Two kinds of JWT.** Our tokens are **HS256**: one secret signs and verifies. Google's ID
  tokens are **RS256**: Google signs with a private key, and we verify with its *public* keys
  (`core/google.py`). We also check `aud` (issued for *our* client ID), `iss` and `exp`. Skip
  the `aud` check and a token Google issued to any other website would log people in here.
- **Reset tokens are stored hashed** (`models/password_reset.py`), like passwords. The raw
  token exists only in the email. Each token expires, works once, and using one revokes every
  session, so a reset signs out every device.
- **Email verification links are stateless JWTs** with `typ: "verify_email"`. The `typ` claim
  stops a verification token from ever being accepted as an access token, and vice versa.
- **`BackgroundTasks`** (`routes/auth.py`, `forgot_password`): `background.add_task(...)` runs
  *after* the response is sent. The user doesn't wait for the mail server, and the response
  takes the same time whether or not the email exists, which keeps account existence private.
  For heavier work (retries, many emails), use a real job queue such as Celery, RQ or Arq.

## 5. Run it and explore

```bash
cd backend
uv venv && source .venv/bin/activate        # or: python -m venv .venv
uv pip install -r requirements-dev.txt      # or: pip install -r requirements-dev.txt
cp .env.example .env
alembic upgrade head                        # create tables
uvicorn app.main:app --reload               # http://localhost:8000/docs
```

Open **http://localhost:8000/docs**. FastAPI generated this page from your type hints. Try:

- `POST /api/v1/jobs` with `"min_ctc": 10, "max_ctc": 5`, and read the 422 response.
- `GET /api/v1/jobs?status=interview&search=react`
- `PATCH /api/v1/jobs/1` with only `{"status": "offer"}`. The other fields stay unchanged
  because of `exclude_unset=True` in `services/jobs.py`.

## 6. Changing the database: migrations

Never edit tables by hand. Change the model, then generate a migration:

```bash
# 1. edit app/models/job.py, e.g. add: priority: Mapped[int] = mapped_column(default=0)
alembic revision --autogenerate -m "add job priority"
# 2. read the generated file in alembic/versions/ (autogenerate is a draft, not gospel)
alembic upgrade head
# 3. roll back if needed
alembic downgrade -1
```

CI runs `alembic check`, which fails if a model changed without a matching migration.

**Supabase / PostgreSQL note:** a new table also needs `ALTER TABLE <name> ENABLE ROW LEVEL
SECURITY` in its migration (see `*_login_attempts_and_row_level_security.py`). Otherwise
Supabase's public REST API could expose it. `tests/test_database.py` checks this against a real
PostgreSQL in CI.

Look at `alembic/versions/*_add_users_and_job_ownership.py` for a migration that was **edited
by hand**. Autogenerate wanted to add a `NOT NULL user_id` column directly, which fails on a
table that already has rows. The edited version adds the column as nullable, cleans up existing
rows, and only then adds the `NOT NULL` constraint.

## 7. Exercise: add an endpoint yourself

Goal: `GET /api/v1/jobs/follow-ups` returns jobs whose `follow_up_on` is today or earlier.

1. **Service** (`services/jobs.py`): write `list_due_follow_ups(db, user_id) -> list[Job]` using
   `select(Job).where(Job.user_id == user_id, Job.follow_up_on <= date.today())`.
   Don't forget the `user_id` filter.
2. **Route** (`routes/jobs.py`): add `@router.get("/follow-ups", response_model=list[JobRead])`
   taking `db: DbSession, user: CurrentUser`.
   Put it **above** `/{job_id}`. Otherwise FastAPI matches `/follow-ups` as a `job_id`
   and returns 422.
3. **Test** (`tests/test_jobs.py`): using the `auth_client` fixture, create a job with `"follow_up_on": "2020-01-01"`, call the
   endpoint, and assert it comes back.
4. Run `pytest` and `ruff check .`

## 8. What "production ready" means here

| Concern | How it's handled |
| --- | --- |
| Auth | JWT bearer tokens, Argon2 password hashing, per-user data, startup refuses a weak `SECRET_KEY` in production |
| Brute force | Failed logins are counted per email and per IP in the database (works across workers) → `429` + `Retry-After` |
| Database | SQLite locally; PostgreSQL or Supabase in production with SSL, pooler detection, pool sizing and RLS |
| Config | All env vars validated at startup (`core/config.py`); `.env.example` documents them |
| Schema changes | Alembic migrations, run as a separate `migrate` step before the API starts |
| Input validation | Pydantic schemas with length, range, URL and cross-field checks |
| Errors | Consistent `{"detail": ...}` responses; tracebacks logged, never sent to clients |
| Observability | Request IDs, per-request access logs, `/health/live` and `/health/ready` probes |
| Security | Strict CORS list, docs disabled in production, non-root containers, security headers on the frontend |
| Performance | Filtering, search, pagination and counts run in SQL, not Python |
| Quality gates | CI runs ruff, pytest, the migration check, the frontend type check and build, and the Docker build |

**Not done yet** (good next steps): refresh tokens or httpOnly-cookie sessions, email
verification at sign-up, per-user skill profiles
(match scores currently use one global `CANDIDATE_SKILLS` list), and error tracking (for
example Sentry).
