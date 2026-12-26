# One image for all services in compose.yaml: the web server, the worker and the migration.

# --- The app for the browser ---
FROM node:24-alpine AS app
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
COPY frontend/tools/api-types/package.json tools/api-types/
RUN npm ci --no-audit --no-fund
COPY frontend .
RUN npm run build

# --- The Python packages ---
FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM python:3.13-slim AS packages
COPY --from=uv /uv /bin/uv
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-cache --compile-bytecode --link-mode copy

# --- What runs ---
FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH="/app/backend/.venv/bin:$PATH"
WORKDIR /app/backend
# For the copy of the library in a Git repository.
RUN apt-get update -q && apt-get install -qy --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
COPY --from=packages /app/backend/.venv .venv
COPY --from=app /app/frontend/dist /app/frontend/dist
COPY backend/manage.py ./
COPY backend/partstudio partstudio
# Placeholder values: collecting the static files needs settings, but no services. "env -i" keeps
# out the real ones, which a platform such as Coolify may pass as build arguments.
RUN env -i PATH="$PATH" \
    BASE_URL=https://build.invalid SECRET_KEY=only-to-build-the-image-never-used-to-run-it \
    DATABASE_URL=postgres://build/build STORAGE_BACKEND=azure AZURE_CONNECTION_STRING=build \
    AZURE_CONTAINER=build python manage.py collectstatic --noinput \
    && python -m compileall -q partstudio
RUN useradd --system --uid 10002 --no-create-home app
USER app
EXPOSE 8000
# The application writes one line per request itself, with the user and the duration.
# A download keeps its thread until the last byte is sent, and the package for KiCad is large.
CMD ["gunicorn", "partstudio.config.wsgi", "--bind", "0.0.0.0:8000", "--workers", "2", \
     "--threads", "8", "--worker-tmp-dir", "/dev/shm", "--no-control-socket"]
