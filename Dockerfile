FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM python:3.13-slim
COPY --from=uv /uv /bin/uv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"
WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache

COPY . .
# Placeholder values: collecting static files needs settings but no services.
RUN BASE_URL=https://build.invalid SECRET_KEY=build DATABASE_URL=postgres://build/build \
    STORAGE_BACKEND=azure AZURE_CONNECTION_STRING=build AZURE_CONTAINER=build \
    python manage.py collectstatic --noinput

RUN useradd --system --uid 10002 --no-create-home app
USER app
EXPOSE 8000
CMD ["gunicorn", "config.wsgi", "--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "4", \
     "--worker-tmp-dir", "/dev/shm", "--no-control-socket", "--access-logfile", "-"]
