# PayLink — Phase 1 (Member 4 DevOps Foundation)

Stack: **Python 3.12 + FastAPI + PostgreSQL 16**

This repository skeleton provides:

- FastAPI application with `/health` endpoint.
- Automated endpoint tests using pytest.
- Ruff lint configuration.
- Dockerfile for the API.
- Docker Compose for API + PostgreSQL.
- GitHub Actions workflow for lint, tests, and Docker image build.
- Payment State Diagram and Member 4 user stories under `docs/`.

## Quick start with Docker

Requirements: Docker Desktop (Windows/macOS) or Docker Engine with the Compose plugin.

```bash
docker compose up --build
```

Open:

- `http://localhost:8000/health`
- `http://localhost:8000/docs`

Stop:

```bash
docker compose down
```

Remove the local PostgreSQL data as well (destructive):

```bash
docker compose down -v
```

## Local development without Docker

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

## Lint and tests

```bash
ruff check .
pytest -q
```

## Important Phase 1 boundary

Compose starts both the empty FastAPI application and PostgreSQL, as required for the DevOps foundation. The `DATABASE_URL` environment variable is prepared for Phase 2, but this Phase 1 skeleton does not yet create tables, run migrations, or execute database queries. PostgreSQL readiness is checked by its Compose healthcheck.

See `docs/member4-runbook.md` for the Windows step-by-step procedure and `docs/member4-github-setup.md` for repository, PR, branch protection, clean-clone, and tagging instructions.
