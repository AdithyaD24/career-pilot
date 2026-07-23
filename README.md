# CareerPilot

A full-stack job application command center built for modern software developers. CareerPilot tracks opportunities, ranks them against a candidate's skills, and turns an unstructured job search into a measurable pipeline.

## Why this project

This repository demonstrates production-oriented skills commonly requested in React, Next.js, and Python backend roles:

- Next.js App Router, React, and TypeScript
- Accessible, responsive product UI without a component-library dependency
- FastAPI with typed request/response contracts
- SQLAlchemy persistence with SQLite locally and PostgreSQL support in production
- Skill-based job matching and pipeline analytics
- Pytest API tests, Dockerfiles, health checks, and Docker Compose

## Features

- Dashboard with application funnel metrics
- Filterable job pipeline
- Add, update, and delete job applications
- Deterministic match scoring against a developer profile
- Upcoming interview and follow-up indicators
- Seed data for immediate demonstration

## Architecture

```text
Next.js client (:3000)
        |
        | REST/JSON
        v
FastAPI service (:8000)
        |
        v
SQLite locally / PostgreSQL in production
```

## Run with Docker

```bash
docker compose up --build
```

Open `http://localhost:3000`. API documentation is available at `http://localhost:8000/docs`.

## Run locally

Backend:

```bash
cd backend
python -m venv .venv
.venv/Scripts/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

## Test

```bash
cd backend
pytest
```

```bash
cd frontend
npm run lint
npm run build
```

## API

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Service health |
| `GET` | `/api/jobs` | List and filter jobs |
| `POST` | `/api/jobs` | Create a job |
| `PATCH` | `/api/jobs/{id}` | Update pipeline status |
| `DELETE` | `/api/jobs/{id}` | Delete a job |
| `GET` | `/api/analytics` | Funnel and match metrics |

## Roadmap

- OAuth authentication
- Background reminders with Celery and Redis
- Browser extension for importing listings
- LLM-assisted resume tailoring

## License

MIT

