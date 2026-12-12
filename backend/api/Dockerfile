# Every stage runs on Chainguard's Wolfi: glibc (so Python runs as fast as on Debian; musl on Alpine cost ~15%)
# and few packages, kept free of known CVEs (Debian's base carried 47 HIGH with no fix). Every dependency installs
# from a manylinux wheel; no compiler needed. wolfi-base as of 2026-12-11 (latest; multi-arch index digest):
ARG WOLFI_BASE=cgr.dev/chainguard/wolfi-base@sha256:3a97cc2ccbb589a53d256882949da5ec51d043b5c832c8ceeea7e48c732a00ee
# Node for the admin theme's stylesheet (ui-assets stage only: nothing of it reaches the runtime image). The tag and
# digest admin_portal's own build (frontend/dist.sh) pins, from Google's mirror of Docker Hub.
ARG NODE_IMAGE=mirror.gcr.io/library/node:24.22.0-trixie-slim@sha256:7f486cabe892bff8fef04c0f7da8dba84a560be3e4e2740b7a86afc57ebec315

FROM ${WOLFI_BASE} AS requirements
WORKDIR /app
# Copy everything but only to extract requirements — this stage is cheap
COPY . /app
# Collect all requirements.txt files into one
RUN cat requirements.txt > unified_requirements.txt && echo "" >> unified_requirements.txt && \
    find /app/superapp -name "requirements.txt" -exec sh -c 'cat "$1"; echo ""' _ {} \; >> unified_requirements.txt

# Build stage: only the venv is copied out.
FROM ${WOLFI_BASE} AS builder

RUN apk add --no-cache python-3.14 && python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Install Python dependencies (cached unless requirements change)
# constraints.txt pins every package to the versions production runs, so a
# rebuild ships only code changes, never a surprise library upgrade.
COPY --from=requirements /app/unified_requirements.txt /app/
COPY constraints.txt /app/
RUN pip install --no-cache-dir --upgrade pip setuptools wheel && \
    pip install --no-cache-dir -r /app/unified_requirements.txt -c /app/constraints.txt && \
    # The installers stay here: the app never runs them, and pip's vendored setuptools 70.3 is a scanner finding.
    pip uninstall --yes setuptools wheel pip

# Static ffmpeg/ffprobe (the stream_id3 scraper runs ffprobe): one static binary, so it needs no system libraries.
FROM mirror.gcr.io/mwader/static-ffmpeg:8.1.2@sha256:33f770f812cbfc3de96c547157fc9faf8bd95a36481753439ffa761045167585 AS ffmpeg

# The admin theme's stylesheet with the Tailwind classes of every template and module under superapp/ (our apps'
# pages use classes admin_portal's own build doesn't have). It replaces the component's ui.css through the project's
# static folder (superapp/static, first in STATICFILES_DIRS). make ui-css writes the same file for local runs.
FROM ${NODE_IMAGE} AS ui-assets
COPY --from=builder /opt/venv/lib/python3.14/site-packages/unfold /unfold
COPY superapp /build/superapp
RUN mkdir -p /out \
    && frontend=/build/superapp/apps/admin_portal/frontend \
    && cd "$frontend" \
    && npm ci --ignore-scripts --no-audit --no-fund --loglevel=error \
    && ./build.sh /unfold /out --scan /build/superapp --css-only

FROM scratch AS ui-css
COPY --from=ui-assets /out/ /

# The admin's Romanian (docs/admin-romanian.md): django.mo and djangojs.mo from the .po files, checked (a broken
# entry fails the build).
# gettext stays in this stage. make compilemessages exports it (messages-mo) where the host has no gettext.
FROM ${WOLFI_BASE} AS messages
RUN apk add --no-cache gettext
COPY locale /locale
RUN for domain in django djangojs; do \
        msgfmt --check -o /locale/ro/LC_MESSAGES/$domain.mo /locale/ro/LC_MESSAGES/$domain.po || exit 1; \
    done

FROM scratch AS messages-mo
COPY --from=messages /locale/ro/LC_MESSAGES/*.mo /ro/LC_MESSAGES/

# Runtime stage: no compilers or -dev packages
FROM ${WOLFI_BASE}

WORKDIR /app

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV DOCKER_CONTAINER=1
ENV PATH="/opt/venv/bin:$PATH"

# Python, bash for the scripts/run-*.sh and the workers' liveness probes, and the time zones (zoneinfo). The
# wheels bundle their own libraries beyond glibc. Python's bundled pip wheel and ensurepip go: nothing installs
# here. No curl either: scripts/healthcheck.py probes /health/.
RUN apk add --no-cache python-3.14 bash tzdata && \
    rm -rf /usr/share/python-wheels /usr/lib/python3.14/ensurepip

COPY --from=ffmpeg /ffmpeg /ffprobe /usr/local/bin/
COPY --from=builder /opt/venv /opt/venv

# Create non-root user before copying source
RUN adduser -D -u 1001 -s /bin/bash app

# Copy source code (this layer rebuilds on any code change, but is fast — just a file copy)
COPY --chown=app:app . /app
COPY --from=ui-assets /out/ /app/superapp/static/admin_portal/theme/
COPY --from=messages /locale/ro/LC_MESSAGES/*.mo /app/locale/ro/LC_MESSAGES/

# /app itself stays root's: the app user gets its own media folder (local file storage; production uses S3).
RUN install -d -o app -g app /app/media && \
    python manage.py collectstatic --noinput

USER 1001

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=30s --retries=3 \
  CMD python /app/scripts/healthcheck.py

CMD ["/app/scripts/run-server.sh"]
