#!/bin/sh
# Builds the admin theme's static files.
#
#   build.sh <unfold package dir> <output dir> [--scan DIR]... [--css-only]
#
# Runs where Node is (`npm ci` first): a Docker build stage or a throwaway Node container, never on a project's
# server. Without --scan it scans this component (the stylesheet it ships, static/admin_portal/theme/); a project's
# build passes --scan <project>/superapp so every Tailwind class of every app's templates and Python is built too,
# and --css-only (the scripts, vendor files and fonts are the component's, the same for every project).
#
# The stylesheet is compiled from unfold's own Tailwind source (unfold/styles.css in the installed package) plus the
# theme (entry.css: the shared sources in ../themes/base/css/, then each theme's ../themes/<name>/css/index.css), so
# every class unfold's templates and Python use exists, as in unfold's shipped file. The script bundles
# ../themes/base/js/index.js, then each theme's ../themes/<name>/js/index.js (themes/README.md "Folders").
# Every Alpine expression the scanned templates (and the unfold templates the theme renders) hold is parsed with the
# CSP build's own parser, and inline scripts and handlers are looked for (lint/alpine_csp.mjs): one the Content
# Security Policy would block fails the build. (--lint strict|warn is still accepted from older Dockerfiles and
# ignored: the check always fails the build.)
#
# Atomic: the generated inputs are replaced by a rename, and the output is built in a folder of its own that then
# takes the output's place, so two builds at once never read each other's half-written files.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
[ $# -ge 2 ] || { echo "usage: build.sh <unfold dir> <output dir> [--scan DIR]... [--css-only]" >&2; exit 2; }
unfold=$(cd "$1" && pwd)
final=$2
shift 2
scans=""
css_only=false
while [ $# -gt 0 ]; do
    case "$1" in
        --scan) scans="$scans
$(cd "$2" && pwd)"; shift 2 ;;
        --css-only) css_only=true; shift ;;
        --lint) shift 2 ;;
        *) echo "build.sh: unknown argument $1" >&2; exit 2 ;;
    esac
done
[ -n "$scans" ] || scans=$(cd "$here/.." && pwd)
cd "$here"
bin=node_modules/.bin
[ -x "$bin/esbuild" ] || { echo "build.sh: run npm ci in $here first" >&2; exit 2; }

# unfold's Tailwind source and what Tailwind scans: written beside, renamed into place, only when they changed.
put() {  # put <file> < content
    tmp=$(mktemp "$1.XXXXXX")
    cat > "$tmp"
    if cmp -s "$tmp" "$1"; then rm -f "$tmp"; else chmod 644 "$tmp" && mv -f "$tmp" "$1"; fi
}
put unfold-source.css < "$unfold/styles.css"
{
    printf '@source "%s";\n' "$unfold"
    printf '%s\n' "$scans" | while IFS= read -r dir; do
        [ -n "$dir" ] || continue
        printf '@source "%s";\n' "$dir"
        # Templates, Python and the theme's script sources only: never built or vendored files (a minified
        # library or a built stylesheet holds every class name there is), Node's packages or migrations, nor an
        # agent's worktrees of other branches (.claude/worktrees), which would make the build depend on them.
        for skip in node_modules static staticfiles tailwind migrations locale .work .venv venv .claude; do
            printf '@source not "%s/**/%s";\n' "$dir" "$skip"
        done
        # The component's example project (example/README.md) is a project of its own, not the component.
        printf '@source not "%s/example";\n' "$dir"
    done
} | put sources.generated.css
# Each theme's own stylesheet and script, after the shared ones (base's), so a theme's rule wins.
theme_files() {  # theme_files <path under themes/<name>/>: that file of every theme but base
    for file in ../themes/*/"$1"; do
        case "$file" in ../themes/base/*) continue ;; esac
        if [ -f "$file" ]; then printf '%s\n' "$file"; fi
    done
}
theme_files css/index.css | while IFS= read -r file; do printf '@import "%s";\n' "$file"; done | put themes.generated.css
{
    printf 'import "../themes/base/js/index.js";\n'
    theme_files js/index.js | while IFS= read -r file; do printf 'import "%s";\n' "$file"; done
} | put themes.generated.js

mkdir -p "$(dirname "$final")"
out=$(mktemp -d "$final.building.XXXXXX")
trap 'rm -rf "$out"' EXIT
node css.mjs entry.css "$out/ui.css"
test -s "$out/ui.css"

templates() {  # every template under the scanned folders
    printf '%s\n' "$scans" | while IFS= read -r dir; do
        [ -n "$dir" ] || continue
        find "$dir" -name '*.html' -path '*templat*' -not -path '*/node_modules/*' -not -path '*/static*/*' -not -path '*/.work/*' \
            -not -path '*/.venv/*' -not -path '*/venv/*' -not -path "$dir/example/*"
    done
}
if [ "$css_only" = true ]; then
    # A project's own templates: their Alpine expressions must run under the CSP build too, and they may hold no
    # inline script without the nonce or inline handler (themes/base/js/csp.js).
    templates | tr '\n' '\0' | xargs -0 node lint/alpine_csp.mjs --unfold "$unfold" --overrides ../themes/base/template_overrides
else
    mkdir -p "$out/vendor" "$out/fonts"
    # The theme's scripts: one bundle (deferred, before Alpine) and the theme's boot script (blocking, in <head>:
    # the theme before the first paint).
    "$bin/esbuild" themes.generated.js --bundle --minify --format=iife --target=es2020 \
        --legal-comments=eof --log-level=warning --outfile="$out/ui.js"
    "$bin/esbuild" ../themes/base/js/boot.js --minify --target=es2020 --log-level=warning --outfile="$out/boot.js"
    # htmx and Alpine.js exactly as published (their license headers stay). Alpine's CSP build: no eval, so the
    # Content Security Policy needs no 'unsafe-eval'.
    cp node_modules/htmx.org/dist/htmx.min.js "$out/vendor/htmx.min.js"
    cp node_modules/htmx.org/LICENSE "$out/vendor/htmx-LICENSE"
    cp node_modules/@alpinejs/csp/dist/cdn.min.js "$out/vendor/alpine.min.js"
    cp alpinejs-LICENSE.md "$out/vendor/alpine-LICENSE.md"
    # ... so every Alpine expression in the theme's templates, and in the unfold templates it renders, must be one
    # the CSP build can run; the planted cases prove each check still finds what it should.
    templates | tr '\n' '\0' | xargs -0 node lint/alpine_csp.mjs --unfold "$unfold" --overrides ../themes/base/template_overrides \
        --self-test lint/planted
    # Roboto and Roboto Mono (OFL-1.1): Latin and Latin Extended only.
    for weight in 400 500 600 700; do
        for subset in latin latin-ext; do
            cp "node_modules/@fontsource/roboto/files/roboto-$subset-$weight-normal.woff2" "$out/fonts/"
        done
    done
    for weight in 400 500; do
        for subset in latin latin-ext; do
            cp "node_modules/@fontsource/roboto-mono/files/roboto-mono-$subset-$weight-normal.woff2" "$out/fonts/"
        done
    done
    cp node_modules/@fontsource/roboto/LICENSE "$out/fonts/LICENSE"
    cp node_modules/@fontsource/roboto-mono/LICENSE "$out/fonts/roboto-mono-LICENSE"
fi

# Nothing may point at a source map that isn't shipped.
if grep -l 'sourceMappingURL' "$out"/*.js "$out"/*.css "$out"/vendor/*.js 2>/dev/null; then
    echo "A built file links a source map (above): remove the link." >&2
    exit 1
fi

# The new build takes the old one's place. A project's build (--css-only) only adds its stylesheet to the folder.
chmod 755 "$out"
if [ "$css_only" = true ]; then
    mkdir -p "$final"
    mv -f "$out/ui.css" "$final/ui.css"
    rm -rf "$out"
else
    rm -rf "$final.old.$$"
    if [ -d "$final" ]; then mv "$final" "$final.old.$$"; fi
    mv "$out" "$final"
    rm -rf "$final.old.$$"
fi
trap - EXIT
