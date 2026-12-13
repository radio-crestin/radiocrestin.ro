#!/bin/sh
# Rebuilds what this component ships in static/admin_portal/theme/ (the stylesheet for unfold's and the component's
# own templates, the scripts, htmx, Alpine and the fonts), with Docker only: no Node or Python on the machine.
#
#   frontend/dist.sh
#
# Run it after changing anything under frontend/, the themes' templates, stylesheets or scripts (themes/), or the
# django-unfold pin in requirements.txt, and commit static/admin_portal/theme/ with the change (tests/test_ui_assets.py
# fails on a stale build). Projects never run it: they get the built files with the component, and their own stylesheet
# (with their templates' classes) from default-project's ui-assets build stage (make ui-css).
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/.." && pwd)
# Pinned by tag and digest, like default-project's images.
NODE_IMAGE=${NODE_IMAGE:-node:24.22.0-trixie-slim@sha256:7f486cabe892bff8fef04c0f7da8dba84a560be3e4e2740b7a86afc57ebec315}
PYTHON_IMAGE=${PYTHON_IMAGE:-python:3.13.18-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7}
unfold_version=$(sed -n 's/^django-unfold==//p' "$root/requirements.txt")
[ -n "$unfold_version" ] || { echo "dist.sh: no django-unfold==<version> in requirements.txt" >&2; exit 2; }

# Inside the checkout: Docker may not be able to mount the system's temporary folder.
work="$here/.work"
rm -rf "$work"
mkdir -p "$work"
trap 'rm -rf "$work"' EXIT
# The installed unfold package, from the wheel of the pinned version.
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$work:/out" "$PYTHON_IMAGE" sh -c \
    "pip download --quiet --no-deps --only-binary=:all: django-unfold==$unfold_version -d /out/wheel \
     && python -m zipfile -e /out/wheel/*.whl /out/site"
test -f "$work/site/unfold/styles.css"

install=ci
[ -f "$here/package-lock.json" ] || install=install
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -e npm_config_cache=/tmp/.npm \
    -v "$root:/component" -v "$work/site/unfold:/unfold:ro" -w /component/frontend "$NODE_IMAGE" sh -c \
    "npm $install --ignore-scripts --no-audit --no-fund --loglevel=error && ./build.sh /unfold /component/static/admin_portal/theme"
# What the build was made from (tests/test_ui_assets.py recomputes it): every file under frontend/ and under each
# theme's templates/, template_overrides/, css/ and js/, every theme's stylesheet (themes/**/*.css), their SHA-256 by
# path, and the unfold pin.
(
    cd "$root"
    { find frontend -type f ! -path '*/node_modules/*' ! -path '*/.work/*' \
        ! -name unfold-source.css ! -name sources.generated.css ! -name 'themes.generated.*' ! -name .DS_Store; \
      find themes -type f \( -path 'themes/*/templates/*' -o -path 'themes/*/template_overrides/*' \
        -o -path 'themes/*/css/*' -o -path 'themes/*/js/*' -o -name '*.css' \) ! -name .DS_Store; } \
        | LC_ALL=C sort | while IFS= read -r file; do
            printf '%s  %s\n' "$(shasum -a 256 "$file" | cut -c1-64)" "$file"
        done
    printf 'django-unfold==%s\n' "$unfold_version"
) | shasum -a 256 | cut -c1-64 > "$root/static/admin_portal/theme/SOURCES"
echo "Built static/admin_portal/theme/ with django-unfold $unfold_version: commit it."
