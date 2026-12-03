#!/bin/sh
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
umask 077
if [ "$(id -u)" -ne 0 ]; then
    echo 'Run this installer with sudo on the target Ubuntu server.' >&2
    exit 1
fi
. /etc/os-release
if [ "$ID" != ubuntu ] || [ "$VERSION_ID" != 24.04 ]; then
    echo 'Automatic dependency installation currently supports Ubuntu 24.04 only.' >&2
    exit 1
fi
if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io docker-compose-v2 python3 curl ca-certificates
    systemctl enable --now docker
fi
if ! command -v python3 >/dev/null 2>&1; then
    apt-get update
    apt-get install -y python3
fi
if [ ! -f .env ]; then
    printf 'Public domain with DNS pointed to this server (without scheme): '
    read -r domain
    python3 - "$domain" <<'PY'
import re
import secrets
import sys
from pathlib import Path
domain = sys.argv[1]
if len(domain) > 253 or not re.fullmatch(r"(?=.{1,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}", domain):
    raise SystemExit("Invalid public domain")
values = {
    "DJANGO_SECRET_KEY": secrets.token_urlsafe(64),
    "POSTGRES_PASSWORD": secrets.token_urlsafe(48),
    "POSTGRES_DB": "lms", "POSTGRES_USER": "lms", "DB_HOST": "db", "DB_PORT": "5432",
    "PUBLIC_DOMAIN": domain, "DJANGO_ALLOWED_HOSTS": domain,
    "DJANGO_CSRF_TRUSTED_ORIGINS": "https://" + domain,
    "DJANGO_SECURE_SSL_REDIRECT": "true", "DJANGO_SESSION_COOKIE_SECURE": "true",
    "DJANGO_CSRF_COOKIE_SECURE": "true",
}
Path(".env").write_text("".join(f"{key}={value}\n" for key,value in values.items()))
Path(".env").chmod(0o600)
PY
fi
chmod 600 .env
python3 scripts/ensure-secrets.py
docker compose config --quiet
docker compose build --pull
docker compose up -d --wait db
docker compose run --rm api python manage.py migrate --noinput
docker compose run --rm api python manage.py seed_access
docker compose run --rm api python manage.py collectstatic --noinput
docker compose up -d --wait --wait-timeout 300
echo 'Foundation installed. OTP, courses and exams are not yet included.'
echo 'Create superadmin interactively; the password will not be stored in installation files.'
docker compose exec api python manage.py createsuperuser
