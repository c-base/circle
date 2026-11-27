FROM python:3.14-slim

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH

WORKDIR /app

# Dependencies first, so this layer is only rebuilt when the lockfile changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev

COPY circle_app/ ./
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh

# The c-base theme is a git submodule; fail early if it has not been checked out.
RUN test -f static/c-base-bootstrap/js/bootstrap.bundle.min.js \
    || (echo "c-base-bootstrap (Bootstrap 5) missing: run 'git submodule update --init' before building" >&2; exit 1)

RUN DJANGO_SECRET_KEY=only-for-collectstatic python manage.py collectstatic --noinput

RUN useradd --system --uid 1000 --no-create-home circle
USER circle

EXPOSE 8000

ENTRYPOINT ["entrypoint.sh"]
CMD ["gunicorn", "circle.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--access-logfile", "-"]
