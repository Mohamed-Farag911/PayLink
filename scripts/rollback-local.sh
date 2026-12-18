#!/usr/bin/env bash
set -Eeuo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PREVIOUS_TAG="$(cat .deploy/previous-tag 2>/dev/null || true)"
if [[ -z "$PREVIOUS_TAG" ]]; then
  echo "No previous deployment tag is recorded; cannot roll back automatically." >&2
  exit 1
fi

export PAYLINK_IMAGE_TAG="$PREVIOUS_TAG"
export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-paylink_local_dev_only}"
export ADMIN_API_KEY="${ADMIN_API_KEY:-local-admin-key-change-me}"
export ELECTROCO_API_KEY="${ELECTROCO_API_KEY:-local-electroco-key}"
docker compose up -d --no-build --remove-orphans

for attempt in $(seq 1 30); do
  if curl --fail --silent http://127.0.0.1:8000/ready >/dev/null; then
    echo "Rollback complete: $PREVIOUS_TAG"
    exit 0
  fi
  sleep 5
done

echo "Rollback stack did not become ready." >&2
exit 1
