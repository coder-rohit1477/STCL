# STCL backend image. Build from the repository root, because settings.py reads
# the shared contract at packages/shared/domain.json relative to backend/api:
#
#     docker build -f backend/api/Dockerfile -t stcl-api .

# ---------------------------------------------------------------- build
FROM python:3.14-slim AS build

ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY backend/api/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt

# ---------------------------------------------------------------- runtime
FROM python:3.14-slim

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

# A real, writable home: gunicorn keeps its control socket there.
RUN groupadd --system stcl \
    && useradd --system --gid stcl --create-home --home-dir /home/stcl stcl

COPY --from=build /opt/venv /opt/venv
COPY packages/shared /app/packages/shared
COPY backend/api /app/backend/api

WORKDIR /app/backend/api

# Static assets are baked into the image. DEBUG on here only so settings accept
# the placeholder secret key; nothing is served from this step.
RUN DJANGO_DEBUG=True python manage.py collectstatic --noinput \
    && mkdir -p mediafiles \
    && chown -R stcl:stcl /app/backend/api/mediafiles /app/backend/api/staticfiles \
    && chmod +x docker-entrypoint.sh

USER stcl
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/api/v1/health/', timeout=4)"

ENTRYPOINT ["./docker-entrypoint.sh"]
