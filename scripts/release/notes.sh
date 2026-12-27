#!/usr/bin/env bash
# Prints a release's notes for the website and the backend (and the app, with --app): a section per
# folder with the commits that touched it since that folder's previous release (the newest 20, each
# cut to one short line) and a link to the full diff, or "No changes". The app's section also links
# the listeners' notes (mobile/release-notes/<tag>.md) when they exist.
# Usage: scripts/release/notes.sh vX.Y.Z [--app]
set -euo pipefail
cd "$(dirname "$0")/../.."

tag="$1"
with_app="${2:-}"
repo="${GITHUB_REPOSITORY:-radio-crestin/radiocrestin.ro}"
ref="$tag"; git rev-parse -q --verify "refs/tags/$tag" >/dev/null || ref=HEAD

# The folder's previous release: the newest shared vX.Y.Z tag, or from before those its own
# <folder>/vX.Y.Z tag, that this release contains. Nothing when there is none.
previous_release() {
  local folder="$1" candidate
  for candidate in $(git tag --list 'v[0-9]*' "$folder/v[0-9]*" --sort=-creatordate); do
    [ "$candidate" = "$tag" ] && continue
    if git merge-base --is-ancestor "$candidate" "$ref"; then echo "$candidate"; break; fi
  done
}

section() {
  local title="$1" folder="$2" previous range total
  previous="$(previous_release "$folder")"
  range="${previous:+$previous..}$ref"
  total="$(git rev-list --no-merges --count "$range" -- "$folder/")"
  printf '## %s\n\n' "$title"
  if [ "$folder" = mobile ] && [ -f "mobile/release-notes/$tag.md" ]; then
    printf "What's new for listeners: [mobile/release-notes/%s.md](https://github.com/%s/blob/%s/mobile/release-notes/%s.md)\n\n" \
      "$tag" "$repo" "$tag" "$tag"
  fi
  if [ "$total" -eq 0 ]; then
    printf 'No changes%s.\n\n' "${previous:+ since $previous}"
    return
  fi
  git log --no-merges -20 --format='%h %s' "$range" -- "$folder/" |
    awk '{ hash = $1; $1 = ""; sub(/^ /, ""); if (length($0) > 110) $0 = substr($0, 1, 107) "..."; print "- " $0 " (" hash ")" }'
  [ "$total" -gt 20 ] && echo "- ...and $((total - 20)) more"
  [ -n "$previous" ] && printf '\n**Full diff since %s:** https://github.com/%s/compare/%s...%s\n' \
    "$previous" "$repo" "$previous" "$tag"
  echo
}

[ "$with_app" = "--app" ] && section "📱 App" mobile
section "🌐 Website" web
section "🎙️ Backend" backend
