# Gotham OS server image: Django + Channels on Uvicorn, with the file watcher in the same process.
#   docker compose up -d            (see compose.yaml and docs/docker.md)
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    AGENTOS_DATA_DIR=/data \
    AGENTOS_WORKSPACE=/vault \
    AGENTOS_DEBUG=0

WORKDIR /app

# The desktop window (pywebview) and the test-only server (daphne) are not needed in the container.
COPY requirements.txt .
RUN grep -viE '^(pywebview|daphne)' requirements.txt > /tmp/requirements-server.txt \
 && pip install -r /tmp/requirements-server.txt

COPY . .

# Run as a normal user; /data holds the database and logs, /vault is the notes folder.
RUN useradd --create-home --uid 1000 gotham \
 && mkdir -p /data /vault \
 && chown -R gotham:gotham /data /vault
USER gotham

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import os, sys, urllib.request; port = os.environ.get('GOTHAM_PORT', '8000'); sys.exit(0 if urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health/', timeout=4).status == 200 else 1)"

# Migrates, scans the vault, starts the watcher and the server. AGENTOS_API_TOKEN (optional) comes from compose.
CMD ["python", "desktop_app.py", "--headless", "--host", "0.0.0.0", "--port", "8000", "--keep-env-token"]
