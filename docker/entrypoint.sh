#!/usr/bin/env sh
set -e

# Default to Django settings module if not provided
export DJANGO_SETTINGS_MODULE=${DJANGO_SETTINGS_MODULE:-django_mis_project.settings}

echo "[entrypoint] Applying database migrations..."
python manage.py migrate --noinput

echo "[entrypoint] Collecting static files..."
python manage.py collectstatic --noinput

echo "[entrypoint] Running command: $*"
exec "$@"

