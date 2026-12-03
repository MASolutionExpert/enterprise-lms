#!/bin/sh
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
tag=${1:?Usage: checkpoint.sh vX.Y.Z-alpha.N commit-message}
message=${2:?Commit message required}
printf '%s\n' "$tag" | python3 -c 'import re,sys; sys.exit(0 if re.fullmatch(r"v\d+\.\d+\.\d+-(alpha|beta|rc)\.\d+\n?",sys.stdin.read()) else 1)'
test "$(cat VERSION)" = "${tag#v}"
uv run ruff check .
uv run ruff format --check .
uv run python manage.py makemigrations --check --dry-run
uv run python manage.py test tests --noinput
git diff --check
git add -A
git diff --cached --name-only | python3 -c 'import sys; paths=sys.stdin.read().splitlines(); sys.exit(1 if any(p == ".env" or (p.startswith(".env.") and p != ".env.example") or p.startswith("backups/") for p in paths) else 0)'
git diff --cached --no-ext-diff | python3 -c 'import re,sys; s=sys.stdin.read(); sys.exit(1 if re.search(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|-----BEGIN .*PRIVATE KEY-----",s) else 0)'
git commit -m "$message"
git push origin HEAD
git tag -a "$tag" -m "$message"
git push origin "$tag"
echo 'Checkpoint pushed. GitHub CI will create a prerelease only if every gate passes.'
