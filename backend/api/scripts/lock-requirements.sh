#!/bin/sh
# Recompiles constraints.txt: the newest versions that requirements.txt and every superapp/apps/*/requirements.txt
# allow, for the image's Python (3.14), then checks them for known vulnerabilities. Needs uv. Run from backend/api
# (make lock), review the diff, run the tests, commit.
set -eu
cd "$(dirname "$0")/.."
all=$(mktemp)
locked=$(mktemp)
trap 'rm -f "$all" "$locked"' EXIT
for f in requirements.txt $(find superapp -name requirements.txt | sort); do cat "$f"; echo; done > "$all"
echo psycopg2-binary >> "$all"
uv pip compile --quiet --python-version 3.14 --no-header --no-annotate "$all" -o "$locked"
{
    echo "# Exact versions of every package the image installs (scripts/lock-requirements.sh, $(date +%Y-%m-%d))."
    echo "# The Dockerfile installs with -c constraints.txt, so a rebuild changes no library by surprise."
    grep -vE '^\s*(#|$)' "$locked"
} > constraints.txt
uvx --quiet pip-audit --requirement constraints.txt --no-deps --disable-pip --progress-spinner off
