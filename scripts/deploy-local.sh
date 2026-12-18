#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"
mkdir -p .deploy

NEW_TAG="${PAYLINK_IMAGE_TAG:-$(git rev-parse --short HEAD 2>/dev/null || date +%Y%m%d%H%M%S)}"
CURRENT_FILE=".deploy/current-tag"
PREVIOUS_FILE=".deploy/previous-tag"
CURRENT_TAG="$(cat "$CURRENT_FILE" 2>/dev/null || true)"

export PAYLINK_IMAGE_TAG="$NEW_TAG"
export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-paylink_local_dev_only}"
export ADMIN_API_KEY="${ADMIN_API_KEY:-local-admin-key-change-me}"
export ELECTROCO_API_KEY="${ELECTROCO_API_KEY:-local-electroco-key}"

rollback_previous() {
  echo "Deployment failed. Attempting rollback..."
  if [[ -n "$CURRENT_TAG" ]]; then
    export PAYLINK_IMAGE_TAG="$CURRENT_TAG"
    docker compose up -d --no-build --remove-orphans
    echo "Rollback requested to image tag $CURRENT_TAG"
  else
    echo "No previous tag recorded; leaving the failed stack for inspection."
  fi
}

trap 'rollback_previous' ERR

docker compose config >/dev/null
docker compose build
docker compose up -d --remove-orphans

READY=0
for attempt in $(seq 1 30); do
  if curl --fail --silent http://127.0.0.1:8000/ready >/dev/null; then
    READY=1
    break
  fi
  sleep 5
done

if [[ "$READY" -ne 1 ]]; then
  echo "API readiness check did not pass within 150 seconds."
  false
fi

FRONT_READY=0
for attempt in $(seq 1 12); do
  if curl --fail --silent http://127.0.0.1:3000/health >/dev/null; then
    FRONT_READY=1
    break
  fi
  sleep 5
done

if [[ "$FRONT_READY" -ne 1 ]]; then
  echo "Front end health check (port 3000, nginx -> API) did not pass."
  false
fi

if [[ -n "$CURRENT_TAG" ]]; then
  printf '%s' "$CURRENT_TAG" > "$PREVIOUS_FILE"
fi
printf '%s' "$NEW_TAG" > "$CURRENT_FILE"
trap - ERR
echo "PayLink deployment healthy on image tag $NEW_TAG"
