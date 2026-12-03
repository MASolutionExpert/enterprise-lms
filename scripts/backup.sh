#!/bin/sh
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
umask 077
mkdir -p backups
file="backups/lms-$(date -u +%Y%m%dT%H%M%SZ).dump"
temp="$file.partial"
trap 'rm -f "$temp"' EXIT
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$temp"
test -s "$temp"
mv "$temp" "$file"
echo "Backup created: $file. Copy it to secure off-server storage."
