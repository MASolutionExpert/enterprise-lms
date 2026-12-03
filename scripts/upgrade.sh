#!/bin/sh
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
sh scripts/backup.sh
python3 scripts/ensure-secrets.py
docker compose build --pull
docker compose stop api worker proxy
docker compose run --rm api python manage.py migrate --noinput
docker compose run --rm api python manage.py seed_access
docker compose run --rm api python manage.py collectstatic --noinput
docker compose up -d --wait --wait-timeout 300
echo 'Upgrade completed. Preserve the previous release and backup until acceptance.'
