# PartStudio

A PLM system for electronics that does not depend on one EDA tool. It holds the parts library of a
company, the PCBs with their BOMs, and the products they go into. Everything that is built from it
was approved by somebody.

- **Library:** parts with their own numbers, parameters and approved MPNs, for one or several
  organisations with different part numbers
- **CAD data:** symbols, footprints and 3D models, checked, drawn and approved together with the part
- **KiCad:** the approved parts in the symbol chooser, in a panel beside the schematic, and as a package
  that KiCad keeps up to date. From the panel, reviewers can try a part before they approve it.
- **Hardware:** PCB revisions with BOM and manufacturing files, products, where a part is used
- **Decisions:** one review for parts, CAD data, MPNs and PCBs, with a history that cannot be changed
- **Risks and costs:** availability, second source, RoHS, offers, price lists and distributor prices
- **AI clients:** over MCP they answer questions and prepare drafts, and only people approve
- **Access:** sign-in with Authentik or Entra ID, configurable roles

## Documents

| Document | For |
|---|---|
| [Foundation](docs/foundation.md) | What PartStudio does and which rules it follows |
| [Architecture](docs/architecture/README.md) | How it is built, and why. Start here to change the code. |
| [Deployment](docs/deployment.md) | Running it on a server: Coolify, sign-in, backups, moving from the first version |
| [Setting up KiCad](docs/kicad-setup.md) | Getting the approved parts into KiCad on your computer, with pictures |

## Something does not work, or is missing?

*Report an issue*, at the bottom of the navigation, opens the form for a problem or a new feature here on GitHub,
with the version already filled in. You need a GitHub account, and everybody can read what you write.

## Start it on your computer

You need [uv](https://docs.astral.sh/uv/), [Node.js](https://nodejs.org/) 24 or newer, and Docker or
Podman for the database.

**1. The database.** It listens on port 55432, only on your computer. With Podman the command begins with
`podman compose`.

```sh
docker compose -f compose.dev.yaml up -d
```

**2. The settings.** Copy the example and enter a `SECRET_KEY`. The file says how to make one.

```sh
cp .env.example .env
```

**3. The backend**, in the folder `backend`. The example library is optional. Its people are `admin`,
`ada`, `ben`, `chris` and `dana`, all with the password that you choose here.

```sh
uv sync
uv run --env-file ../.env python manage.py migrate
uv run --env-file ../.env python manage.py createcachetable
uv run --env-file ../.env python manage.py load_example --password "choose one"
uv run --env-file ../.env python manage.py runserver
```

**4. The app**, in the folder `frontend`, in a second terminal:

```sh
npm install
npm run dev
```

Open <http://localhost:5173>. Changes in the code are visible at once.

**5. The worker**, in `backend`. It makes the 3D views of footprints and the package for KiCad, and updates the
exchange rates. Everything else works without it.

```sh
uv run --env-file ../.env python manage.py procrastinate worker
```

## Check a change

```sh
cd backend
uv run pytest -n auto --dist loadfile
uv run ruff check .
uv run ruff format --check .
uv run lint-imports
uv run mypy
```

```sh
cd frontend
npm run check
npm run e2e
```

What these tests cover, and how to write one, is in [docs/architecture/testing.md](docs/architecture/testing.md).

## Where things are

| Folder | Content |
|---|---|
| `backend/partstudio` | The server, in layers: `interfaces`, `insights`, `domain`, `platform`, `core` |
| `frontend/src` | The app for the browser |
| `docs` | The documents above |
| `.github` | The checks after every push, and the forms for issues |
| `compose.yaml`, `Dockerfile` | How it runs on a server |
| `compose.storage.yaml` | The storage for the files beside it |
| `compose.dev.yaml` | The database for development and tests |
