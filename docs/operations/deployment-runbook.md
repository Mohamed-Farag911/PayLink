# PayLink Phase 2 Deployment Runbook

## 1. Local first-time setup

1. Install Docker Desktop / Docker Engine with the Compose plugin.
2. Copy `.env.example` to `.env` and replace all development secrets.
3. Run `docker compose config` to validate interpolated configuration.
4. Run `docker compose up --build -d`.
5. Wait for `db`, `rabbitmq`, `mock-billers`, and `api` health checks to pass.
6. Verify `curl http://localhost:8000/ready` returns HTTP 200.
7. Open `http://localhost:8000/docs`.

The API container runs `alembic upgrade head` and then `python -m app.seed` before starting Uvicorn. The worker containers connect to PostgreSQL and RabbitMQ after their health checks are ready.

## 2. GitHub Actions self-hosted runner

The deployment workflow intentionally targets `[self-hosted, linux, x64]`; it cannot deploy onto a developer laptop unless that machine has a configured runner and Docker access.

1. Add a self-hosted Linux runner to the team's private repository using GitHub's **Settings -> Actions -> Runners** instructions.
2. Install Docker Engine and the Compose plugin on the runner host.
3. Ensure the runner service account can execute `docker` without interactive sudo.
4. Add repository/environment secrets `POSTGRES_PASSWORD`, `ADMIN_API_KEY`, `ELECTROCO_API_KEY`, and variable `AGENT_DAILY_LIMIT_EGP`.
5. Merge the code to `main`; the `PayLink Local Deployment` workflow builds tagged images, starts the stack, and polls `/ready`.
6. Inspect the Actions job and local container logs. A workflow file does not count as deployment evidence until this run succeeds.

## 3. Deployment commands

Manual deployment on the Linux Docker host:

```bash
PAYLINK_IMAGE_TAG=$(git rev-parse --short HEAD) bash scripts/deploy-local.sh
```

Manual rollback to the previous tag recorded by the deploy script:

```bash
bash scripts/rollback-local.sh
```

The deploy script records `.deploy/current-tag` and `.deploy/previous-tag`; retain the `.deploy` folder on the persistent self-hosted runner. It does not back up PostgreSQL data. Database backup/restore is a separate operation.

## 4. Verify health and logs

```bash
curl --fail http://localhost:8000/ready
docker compose ps
docker compose logs --tail=200 api
docker compose logs --tail=200 outbox-publisher notifications-worker reconciliation-worker retry-worker
```

RabbitMQ queues are `paylink.notifications` and `paylink.reconciliation`. RabbitMQ management UI is available on port 15672 in local development.

## 5. Operational warnings

- `.env` must not be committed.
- The compose defaults are for local development only.
- `docker compose down -v` deletes the PostgreSQL volume and all local data.
- Use a database backup and recovery procedure before production deployment.
- The deployment script does not perform a blue/green rollout; it restarts Compose services in place and rolls back to a prior image tag when readiness fails.
- Alembic migrations should be backward-compatible with the currently running application before adopting zero-downtime deployments.
