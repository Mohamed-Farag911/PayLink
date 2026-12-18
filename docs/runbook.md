#  Execution Runbook (Windows + FastAPI + PostgreSQL)

Follow these steps in order. Run commands from the repository root unless stated otherwise.

## 1. Check prerequisites

Install and start Docker Desktop. Use Linux containers. Verify:

```powershell
docker --version
docker compose version
git --version
```

For local Python testing (optional but recommended), install Python 3.12 and verify:

```powershell
py -3.12 --version
```

## 2. Copy the project files

Extract the ZIP. Copy the *contents* of the extracted `PayLink-Member4-Complete` folder into the root of your team's GitHub repository. Do not commit an extra nested project folder.

## 3. Run the API locally

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

Open:

- Health endpoint: http://localhost:8000/health
- OpenAPI/Swagger UI: http://localhost:8000/docs

Expected `/health` response:

```json
{
  "status": "healthy",
  "application": "PayLink"
}
```

Stop the local server with `Ctrl+C`.

If PowerShell blocks virtual-environment activation, run this in the current terminal only, then activate again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.venv\Scripts\Activate.ps1
```

## 4. Run lint and tests locally

```powershell
ruff check .
pytest -q
```

Both commands must exit successfully.

## 5. Start the full Docker Compose stack

From the repository root:

```powershell
docker compose config
docker compose up --build -d
docker compose ps
```

Expected services:

- `paylink-api` — FastAPI on host port 8000
- `paylink-db` — PostgreSQL on host port 5432

Wait for the database health status to become `healthy`. The API also has a container healthcheck.

Test:

```powershell
curl.exe http://localhost:8000/health
```

View logs:

```powershell
docker compose logs api
docker compose logs db
```

Connect to PostgreSQL from inside its container:

```powershell
docker exec -it paylink-db psql -U paylink -d paylink
```

At the `paylink=#` prompt, run:

```sql
SELECT 1;
\q
```

No project tables are expected yet. This Phase 1 skeleton starts the database but does not implement database models, migrations, or queries.

## 6. Stop the stack

```powershell
docker compose down
```

This preserves the named PostgreSQL volume.

To delete the local database volume and all its data (destructive):

```powershell
docker compose down -v
```

## 7. Push through a Pull Request

```powershell
git switch -c feature/member4-devops
git add .
git status
git commit -m "Add Member 4 DevOps foundation (AI-assisted)"
git push -u origin feature/member4-devops
```

Open a PR from `feature/member4-devops` to `main`. Request another teammate's review. Do not push directly to protected `main`.

## 8. Verify GitHub Actions

On GitHub, open **Actions → PayLink CI**. The workflow must pass lint, tests, and Docker image build. Fix failures; do not bypass the checks.

## 9. Clean-clone verification

Ask a teammate to clone the repository on another machine and run:

```powershell
docker compose up --build
```

They must be able to open `http://localhost:8000/health` successfully.

## 10. Final Phase 1 tag

Do this only after all deliverables from all four members have been reviewed and merged:

```powershell
git switch main
git pull origin main
git tag phase-1
git push origin phase-1
```

Verify the `PayLink CI` workflow also passes for the `phase-1` tag.
