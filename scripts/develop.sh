#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
branch=$(git branch --show-current)
if [[ -z "$branch" || "$branch" == main ]]; then
  echo 'Check out a development branch first.' >&2
  exit 1
fi
slug=$(python3 -c 'import hashlib,re,sys; b=sys.argv[1]; print(re.sub("[^a-z0-9]+","-",b.lower()).strip("-")[:40]+"-"+hashlib.sha256(b.encode()).hexdigest()[:8])' "$branch")
export JOB_RADAR_IMAGE="job-radar-dev:$slug"
export JOB_RADAR_DEV_DATA="$PWD/.development/$slug"
if [[ -L "$PWD/.development" || -L "$JOB_RADAR_DEV_DATA" ]]; then
  echo 'Refusing to use a symlinked development directory.' >&2
  exit 1
fi
export JOB_RADAR_UID=${SUDO_UID:-$(id -u)} JOB_RADAR_GID=${SUDO_GID:-$(id -g)}
if [[ -n "${JOB_RADAR_DEV_ENV_FILE:-}" ]]; then
  export JOB_RADAR_DEV_ENV_FILE=$(realpath -- "$JOB_RADAR_DEV_ENV_FILE")
elif [[ -f .env ]]; then
  export JOB_RADAR_DEV_ENV_FILE="$PWD/.env"
else
  export JOB_RADAR_DEV_ENV_FILE="$PWD/.env.example"
fi
if [[ "$JOB_RADAR_DEV_ENV_FILE" != "$PWD/.env.example" ]]; then chmod 600 "$JOB_RADAR_DEV_ENV_FILE"; fi
mkdir -p "$JOB_RADAR_DEV_DATA"
if [[ -n "${SUDO_UID:-}" ]]; then chown "$SUDO_UID:$SUDO_GID" "$JOB_RADAR_DEV_DATA"; fi
chmod 700 "$JOB_RADAR_DEV_DATA"
compose=(docker compose --env-file "$JOB_RADAR_DEV_ENV_FILE" -p "job-radar-dev-$slug" -f compose.yaml -f compose.development.yaml)
"${compose[@]}" config --quiet
case "${1:-up}" in
  reset)
    if [[ "${2:-}" != --confirm || $# != 2 ]]; then
      echo 'Reset deletes this branch development database, uploads and master key.' >&2
      echo 'Run scripts/develop.sh reset --confirm to stop its services and delete that data.' >&2
      exit 2
    fi
    "${compose[@]}" down
    rm -rf -- "$JOB_RADAR_DEV_DATA"
    ;;
  up)
    "${compose[@]}" build
    "${compose[@]}" run --rm -T --no-deps bootstrap
    "${compose[@]}" up -d --no-build --wait --wait-timeout 120
    ;;
  bootstrap)
    "${compose[@]}" build bootstrap
    "${compose[@]}" run --rm -T --no-deps bootstrap
    ;;
  stop|ps|logs) "${compose[@]}" "$1" ;;
  exec) shift; "${compose[@]}" exec "$@" ;;
  *) echo 'Usage: scripts/develop.sh [up|bootstrap|stop|ps|logs|reset --confirm|exec SERVICE COMMAND...]' >&2; exit 2 ;;
esac
