#!/usr/bin/env bash
# Gives a release its narrated video: builds it from mobile/release-notes/<tag>.md (slides, Kokoro
# narration; mobile/release-notes/README.md), attaches the video, its poster and the slides, and
# rewrites the release's notes to open with the listeners' notes. Every release gets one: promote.sh
# refuses a release without it. Runs on a Mac with Chrome, ffmpeg and bun; unchanged slides are reused.
# Usage: scripts/release/video.sh vX.Y.Z
set -euo pipefail
cd "$(dirname "$0")/../.."

tag="$1"
export GH_REPO="${GH_REPO:-radio-crestin/radiocrestin.ro}"
dist=mobile/dist

assets="$(gh release view "$tag" -R "$GH_REPO" --json assets -q '.assets[].name')" ||
  { echo "No release $tag yet: run make release first" >&2; exit 1; }
make -C mobile release-media TAG="$tag"
gh release upload "$tag" -R "$GH_REPO" --clobber \
  "$dist/radio-crestin-whats-new.mp4" "$dist/radio-crestin-whats-new.jpg" "$dist/radio-crestin-whats-new.html"

notes="$(mktemp)"; trap 'rm -f "$notes"' EXIT
if grep -qx 'radio-crestin-android.apk' <<< "$assets"; then
  # The app's builds are attached already: its notes keep their download links.
  make -C mobile release-notes TAG="$tag" >/dev/null
  cp "$dist/RELEASE_NOTES.md" "$notes"
else
  {
    (cd mobile && bun scripts/release-media/src/main.ts notes "$tag" --repo "$GH_REPO")
    echo
    scripts/release/notes.sh "$tag" --app
  } > "$notes"
fi
gh release edit "$tag" -R "$GH_REPO" --title "$tag" --notes-file "$notes"
echo "Video: https://www.radiocrestin.ro/video/?tag=$tag"
