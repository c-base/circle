#!/bin/sh
# Apply pending migrations, then hand over to the given command (gunicorn by default).
set -eu

python manage.py migrate --noinput

exec "$@"
