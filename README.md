# PartStudio

A component library that is independent of any single EDA tool. One internal part can carry CAD data for several tools, such as PADS and KiCad.

- [Foundation](docs/foundation.md): goals, data model and milestones
- [Deployment](docs/deployment.md): Coolify, Authentik, RustFS, backup and restore

Current state: milestone 1, the running skeleton. It has sign-in, configurable roles, an audit log and file storage. There are no parts yet.

## Local development

You need [uv](https://docs.astral.sh/uv/) and a PostgreSQL database.

```sh
uv sync
cp .env.example .env      # then fill in SECRET_KEY and DATABASE_URL
uv run --env-file .env python manage.py migrate
uv run --env-file .env python manage.py createcachetable
uv run --env-file .env python manage.py createsuperuser
uv run --env-file .env python manage.py runserver
```

## Tests

Tests need PostgreSQL on port 55432 (user `postgres`, password `test`), or set `DATABASE_URL`.

```sh
uv run pytest
uv run ruff check .
```

Storage tests for RustFS and Azure are skipped unless the `TEST_*` variables in `.github/workflows/ci.yml` are set. CI always runs them.

## Layout

| Folder | Content |
|---|---|
| `config` | Settings, addresses, health checks |
| `accounts` | Users, privileges, roles, sign-in |
| `audit` | Append-only record of changes |
| `files` | Files in object storage, each stored once |

Rules live in each app's `services.py`. Pages, and later the API and MCP, call those functions and never change data directly.
