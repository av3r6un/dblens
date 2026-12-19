#!/usr/bin/env bash
set -euo pipefail
umask 077
if [[ $# != 1 || ( $1 != --check && $1 != --deploy && $1 != --backup ) ]]; then
  echo "Usage: bash scripts/deploy.sh --check | --deploy | --backup" >&2
  exit 2
fi
cd "$(dirname "$0")/.."
: "${IMAGE_TAG:?Missing revision}" "${IMAGE_REPO:?Missing image repository}"
[[ "$IMAGE_TAG" =~ ^[a-f0-9]{40}$ && "$IMAGE_TAG" == "$(git rev-parse HEAD)" ]] || {
  echo "Use a checkout matching the full published commit SHA." >&2
  exit 1
}
export COMPOSE_PARALLEL_LIMIT=1
compose() {
  docker compose --env-file /dev/null -p dblens -f compose.production.yml "$@"
}
backups=/var/backups/dblens
for tool in git docker curl python3 gzip flock; do
  command -v "$tool" >/dev/null || { echo "Missing command $tool" >&2; exit 1; }
done
database=$(python3 src/config/production.py)
docker_root=$(docker info --format '{{.DockerRootDir}}')
python3 scripts/preflight.py "$docker_root" "$backups"
compose config --quiet
if [[ $1 == --check ]]; then
  for target in backend frontend; do
    docker manifest inspect "$IMAGE_REPO:$target-$IMAGE_TAG" >/dev/null
  done
  echo "Preflight passed. No images pulled or services changed."
  exit 0
fi

# Checkout-only automation backs up through an operator-managed MySQL client.
# The two-service release never receives backup credentials.
: "${DBLENS_BACKUP_CNF:?Set the path to a private MySQL client file for this server}"
[[ -r "$DBLENS_BACKUP_CNF" ]] || { echo "Backup client file is unreadable." >&2; exit 1; }
command -v mysqldump >/dev/null
client=(mysql --defaults-file="$DBLENS_BACKUP_CNF" --batch --skip-column-names "$database")
"${client[@]}" -e 'SELECT 1' >/dev/null

exec 9>"$backups/.deploy.lock"
flock -n 9 || { echo "Deployment already running." >&2; exit 1; }
backup="$backups/$(date -u +%Y%m%dT%H%M%SZ)-$IMAGE_TAG.sql.gz"
if [[ $1 == --deploy ]]; then
  compose pull backend frontend
  python3 scripts/preflight.py "$docker_root" "$backups"
else
  # A backup must never initialize a new volume or start a stopped stack.
  for service in backend frontend; do
    [[ -n "$(compose ps --status running -q "$service")" ]] || {
      echo "Backup requires a running $service." >&2
      exit 1
    }
  done
fi
compose stop frontend backend
# Use the catalog so a missing snapshot grant fails the dump instead of silently
# omitting an invisible database. The first deployment has no imports table yet.
has_imports=$("${client[@]}" -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='imports'")
schemas=
if [[ "$has_imports" == 1 ]]; then
  schemas=$("${client[@]}" -e "SELECT JSON_UNQUOTE(JSON_EXTRACT(catalog, '$.database')) FROM imports WHERE stage='ready'")
fi
databases=("$database")
while IFS= read -r schema; do
  [[ -z "$schema" ]] && continue
  [[ "$schema" =~ ^dblenssnap_[a-z0-9_]{1,18}_[0-9a-f]{32}$ ]] || exit 1
  databases+=("$schema")
done <<< "$schemas"
mysqldump --defaults-file="$DBLENS_BACKUP_CNF" --quick --single-transaction --hex-blob \
  --skip-triggers --no-tablespaces --set-gtid-purged=OFF --max-allowed-packet=32M \
  --databases "${databases[@]}" | gzip -1 > "$backup.part"
gzip -t "$backup.part"
mv "$backup.part" "$backup"
echo "Backup saved to $backup"
if [[ $1 == --backup ]]; then
  compose start --wait --wait-timeout 180 backend frontend
  exit 0
fi
# The pinned images were pulled before stopping services for backup.
compose run --pull never --rm --no-deps backend alembic upgrade head
compose up -d --pull never --no-build --force-recreate --no-deps --wait --wait-timeout 180 backend
compose up -d --pull never --no-build --force-recreate --no-deps --wait --wait-timeout 120 frontend
curl -fsS --max-time 10 http://127.0.0.1:8080/health |
  python3 -c 'import json,sys; sys.exit(json.load(sys.stdin).get("ok") is not True)'
echo "DBLens local health check passed."
