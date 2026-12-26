#!/usr/bin/env bash
# Runs every check and test the project has that needs no phone, TV or live stream: what CI runs
# (.github/workflows/ci.yml), plus the API's Django tests on PostgreSQL, the lyrics worker's, the website's types and
# the app's vendored packages. superfactory.yaml's tests.full: a release runs it once before it goes to main.
#
#   scripts/test-all.sh              # everything, side by side
#   scripts/test-all.sh web api-1    # some parts only (the names it prints)
#
# Parts run at the same time, at most $SF_TEST_WORKERS / 2 of them (half the cores without it), each into its own
# log; a failed part's log is printed at the end (TEST_LOGS=<folder> keeps them all). The Django tests are split over containers of their own.
# Not here, each needs a device or a running stream: the app's e2e tests (mobile/integration_test/README.md), the
# Apple TV tests (Xcode, on a Mac) and the live-stream tests (make -C backend dev-stream-test).
set -uo pipefail
cd "$(dirname "$0")/.."
root=$PWD
logs=$(mktemp -d)
trap 'rm -rf "$logs"' EXIT

workers=${SF_TEST_WORKERS:-$(($(nproc) / 2))}
at_once=$((workers / 2 > 2 ? workers / 2 : 2))
shards=4
stream_shards=8
api_python=${PYTHON:-$HOME/.venvs/radiocrestin-api/bin/python}
streaming_python=$HOME/.venvs/radiocrestin-streaming/bin/python
export SECRET_KEY=${SECRET_KEY:-test-only-not-secret}

version() { scripts/release/check-version.sh; }

web_packages() { [ -d web/node_modules ] || (cd web && npm ci --prefer-offline --no-audit --no-fund); }
web() { cd web && npx vitest run --maxWorkers=4; }
web_types() { cd web && npx tsc --noEmit; }
web_build() { cd web && npx astro build; }

# The system check and tests/ need no database, as in CI.
api_check() { cd backend/api && "$api_python" manage.py check && "$api_python" -m pytest -q tests; }
# Every test module of our own apps (a shared app has a .copier-answers.yml, and is tested in its template), dealt out
# in turn: shard $1 of $shards. test.sh starts a PostgreSQL container for each.
api_shard() {
  cd backend/api || return
  local dir modules
  modules=$(for dir in superapp/apps/*/tests; do
    [ -e "$dir/__init__.py" ] && [ ! -e "$dir/../.copier-answers.yml" ] && find "$dir" -name 'test*.py'
  done | sort | awk -v n="$shards" -v i="$1" 'NR % n == i - 1' | sed 's/\.py$//' | tr / .)
  [ -n "$modules" ] || { echo "no test modules found"; return 1; }
  # shellcheck disable=SC2086  # one label per word
  env -u DATABASE_URL -u DATABASE_DIRECT_URL -u REDIS_BROKER_URL scripts/test.sh $modules
}
# Shard $1 of $stream_shards, by file: they mostly wait on ffmpeg and timers. The two left out need a running stream.
streaming_shard() {
  cd backend/streaming || return
  local files
  files=$(find tests -name 'test_*.py' ! -name test_hls_stream.py ! -name test_segment_serving.py | sort |
    awk -v n="$stream_shards" -v i="$1" 'NR % n == i - 1')
  [ -n "$files" ] || { echo "no test files found"; return 1; }
  # shellcheck disable=SC2086  # one file per word
  "$streaming_python" -m pytest -q --durations=5 $files
}
lyrics_worker() { cd backend/lyrics_worker && "$api_python" -m pytest -q tests; }
image_proxy() { cd backend/image_proxy && npm install --no-audit --no-fund --no-package-lock && npm test; }

app_analyze() { cd mobile && flutter pub get && flutter analyze lib --no-fatal-infos; }
# In a copy: flutter rewrites a package's lock file and analysis options where it tests it.
app_packages() {
  local package copy=$logs/packages
  cp -R mobile/packages "$copy" || return
  for package in "$copy"/*/; do
    [ -d "$package/test" ] || continue
    echo "== $(basename "$package")"
    (cd "$package" && flutter test) || return
  done
}

parts=(version api_check lyrics_worker image_proxy web web_types web_build app_analyze app_packages)
for i in $(seq "$shards"); do
  parts+=("api_$i")
  eval "api_$i() { api_shard $i; }"
done
for i in $(seq "$stream_shards"); do
  parts+=("streaming_$i")
  eval "streaming_$i() { streaming_shard $i; }"
done
if [ $# -gt 0 ]; then parts=("${@//-/_}"); fi
for part in "${parts[@]}"; do
  declare -F "$part" >/dev/null || { echo "test-all: no part named ${part//_/-}" >&2; exit 2; }
done

web_packages >"$logs/web-packages.log" 2>&1 || { cat "$logs/web-packages.log"; exit 1; }

run() {
  local start=$SECONDS code
  (cd "$root" && "$1") >"$logs/$1.log" 2>&1
  code=$?
  echo "$code" >"$logs/$1.code"
  echo "$([ "$code" = 0 ] && echo pass || echo FAIL)  ${1//_/-}  $((SECONDS - start)) s"
}
for part in "${parts[@]}"; do
  while [ "$(jobs -rp | wc -l)" -ge "$at_once" ]; do wait -n; done
  run "$part" &
done
wait

failed=()
for part in "${parts[@]}"; do
  [ -z "${TEST_LOGS:-}" ] || { mkdir -p "$TEST_LOGS" && cp "$logs/$part.log" "$TEST_LOGS/"; }
  if [ "$(cat "$logs/$part.code" 2>/dev/null)" = 0 ]; then
    grep -hE "^Ran [0-9]+ tests|[0-9]+ passed|Tests +[0-9]+ passed|# pass|All tests passed" "$logs/$part.log" |
      tr '\r' '\n' | sed "s/^/${part//_/-}: /"
  else
    failed+=("${part//_/-}")
    printf '\n===== %s failed =====\n' "${part//_/-}"
    tail -n 200 "$logs/$part.log"
  fi
done
if [ ${#failed[@]} -gt 0 ]; then
  echo "FAILED: ${failed[*]}"
  exit 1
fi
echo "Every part passed (${#parts[@]})"
