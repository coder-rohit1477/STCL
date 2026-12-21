#!/bin/sh
# Container start: apply migrations, then hand the process over to gunicorn.
#
# Migrating on start is deliberate for a single-instance deployment: the free
# hosting tier has no separate release step. With more than one instance this
# belongs in a one-off release job instead, so two containers never race.
set -eu

python manage.py migrate --noinput

# Every sign-in and refresh records a refresh token so it can be revoked.
# Expired ones can no longer be used or revoked: drop them at each start.
# Housekeeping only, so a failure here must not stop the API.
python manage.py flushexpiredtokens || echo "flushexpiredtokens failed; continuing."

# ASGI, so one process serves HTTP and the live-tracking WebSockets.
#
# Without REDIS_URL the channel layer is in memory and reaches only sockets in
# its own process: with two workers, a ping handled by one would never reach a
# student connected to the other. So no Redis means one worker.
workers="${GUNICORN_WORKERS:-2}"
if [ -z "${REDIS_URL:-}" ] && [ "$workers" != "1" ]; then
    echo "REDIS_URL is not set: running 1 worker so live tracking reaches every socket." >&2
    workers=1
fi

exec gunicorn config.asgi:application \
    --worker-class uvicorn_worker.UvicornWorker \
    --bind "0.0.0.0:${PORT:-8000}" \
    --workers "$workers" \
    --timeout "${GUNICORN_TIMEOUT:-60}" \
    --error-logfile -
# No gunicorn access log: the app writes one JSON line per request itself, with
# the request id and user (core/observability.py), so this would duplicate it.
