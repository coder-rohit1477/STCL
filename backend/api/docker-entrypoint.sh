#!/bin/sh
# Container start: apply migrations, then hand the process over to gunicorn.
#
# Migrating on start is deliberate for a single-instance deployment: the free
# hosting tier has no separate release step. With more than one instance this
# belongs in a one-off release job instead, so two containers never race.
set -eu

python manage.py migrate --noinput

exec gunicorn config.wsgi:application \
    --bind "0.0.0.0:${PORT:-8000}" \
    --workers "${GUNICORN_WORKERS:-2}" \
    --timeout "${GUNICORN_TIMEOUT:-60}" \
    --error-logfile -
# No gunicorn access log: the app writes one JSON line per request itself, with
# the request id and user (core/observability.py), so this would duplicate it.
