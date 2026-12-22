# PartStudio

A component library that is independent of any single EDA tool. One internal part can carry CAD data for several tools, such as PADS and KiCad.

- [Foundation](docs/foundation.md): goals, data model and milestones
- [Deployment](docs/deployment.md): Coolify, Authentik, RustFS, backup and restore

Current state: milestone 2 in progress. Sign-in, configurable roles, the audit log, file storage, part numbering, part approval and manufacturer parts work. Prices come from DigiKey, Mouser, Farnell and Octopart once their access keys are set. CAD data comes next.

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
| `parts` | Categories and their parameters, part numbers, parts, their approval and the parametric search |
| `sources` | Manufacturers, MPNs, their status, their approval, and which part may use them |
| `costs` | Offers, EMS price lists, exchange rates and BOM costs |
| `prices` | Price providers and the temporary price cache |
| `products` | Products and their tags, PCBs with their files and BOMs, where used, and the parts list |
| `connections` | AI clients connected through MCP: sign-in, privileges and the read-only tools |

Pages use one stylesheet, `static/partstudio.css`: neutral surfaces, thin lines, and colour only for status, errors and focus.

Rules live in each app's `services.py`. Pages, and later the API and MCP, call those functions and never change data directly.
