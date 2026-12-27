# Vigie API image: a small FastAPI service, run as a non-root user.
#
#   docker build -t vigie-api .
#   docker run --rm -p 8080:8080 -v vigie-data:/data -e VIGIE_CONTACT=you@example.org vigie-api
#
# The settings are the VIGIE_* environment variables of the README. The database lives in /data.
FROM python:3.13-slim

LABEL org.opencontainers.image.title="Vigie API" \
      org.opencontainers.image.description="World hazards and weather for the Vigie displays (FastAPI). A personal project, shared in case it helps." \
      org.opencontainers.image.source="https://github.com/Axellum/vigie-api" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later AND CC-BY-SA-4.0 AND CC-BY-4.0 AND ODbL-1.0"

# RainViewer's free API is for personal and educational use only: off in the image, on again with
# -e VIGIE_ENABLE_RAINVIEWER=1 for a personal instance (see SOURCES.md). NASA FIRMS (the active fires) is on, also in the image:
# it downloads about 56 MB a day when someone asks the fire routes; -e VIGIE_ENABLE_FIRMS=0 turns it off.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VIGIE_DB_PATH=/data/vigie.db \
    VIGIE_ENABLE_RAINVIEWER=0

WORKDIR /app

# Runtime dependencies, read from pyproject.toml (the one list of them), in a layer of their own. The extra "prealert" (ecCodes,
# to decode the GFS files of the unofficial pre-alert pilot, off by default: VIGIE_PREALERT_TR) is in the image so that an instance
# can turn the pilot on; numpy comes with shapely already, ecCodes adds about 9 MB of wheel.
COPY pyproject.toml ./
RUN python -c "import tomllib; p = tomllib.load(open('pyproject.toml', 'rb'))['project']; print('\n'.join(p['dependencies'] + p['optional-dependencies']['prealert']))" > /tmp/requirements.txt \
 && pip install --root-user-action=ignore -r /tmp/requirements.txt \
 && rm /tmp/requirements.txt

COPY LICENSE ./
COPY app ./app

# A user with no shell and no home; /data is the only place it can write.
RUN useradd --uid 10001 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin vigie \
 && mkdir /data \
 && chown vigie:vigie /data
USER vigie
VOLUME /data

EXPOSE 8080

# /v1/health/live answers at once, without reading any provider, database or archive.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --start-interval=3s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/v1/health/live', timeout=4).status == 200 else 1)"]

# No line per request: the access line, and the line of a WebSocket that opens (INFO of uvicorn's own log), would keep each
# URL asked, positions included, in the journal of the container. Warnings and errors are still logged (tests/test_no_access_log.py).
# --ws-max-size: a message of /v1/stream is read up to 4 KiB (app/stream_limits.py), not uvicorn's 16 MiB.
# --timeout-graceful-shutdown: at a stop, uvicorn waits for the answers under way with no limit of its own; past 10 s podman and docker
# kill the process, and what the API writes when it stops is lost. After 4 s the answers left are given up and the API writes it. Work
# already handed to a thread is still waited for, after that.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log", "--log-level", "warning", "--ws-max-size", "4096", "--timeout-graceful-shutdown", "4"]
