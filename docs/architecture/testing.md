# Tests

The tests protect two things: the rules, which people rely on without seeing them, and the structure,
which nobody would notice breaking.

| Where | What | How long |
|---|---|---|
| `backend/tests/` | Rules, API, sign-in, tools for AI clients, import, against a real PostgreSQL | About a minute with several processes |
| `frontend/src/**/*.test.ts(x)` | Forms, tables, formats and addresses, in an imitated browser | Some seconds |
| `frontend/e2e/` | The built app in a real browser, against the real backend with the example library | About three minutes |
| `backend/tests/image/` | The container image with all its services and the storage, as on a server | Some minutes |

## Running them

They need a PostgreSQL, which `compose.dev.yaml` starts:

```
docker compose -f compose.dev.yaml up -d
```

From `backend/`:

```
uv run pytest -n auto --dist loadfile
uv run ruff check .
uv run ruff format --check .
uv run lint-imports
uv run mypy
```

From `frontend/`:

```
npm run check
npm run e2e
```

`npm run check` compares the types with the API, checks types and style, and runs the unit tests.
`npm run e2e` builds the app, starts its own backend with its own database on port 8765, and runs the
browser. The first time it needs `npx playwright install chromium`, or `E2E_CHANNEL=msedge` to use the
Edge that is installed. The CI uses Chromium. The browser opens `localhost` and not an IP address, because
it allows security keys only there. It imitates the key itself.

Only one such backend can run at a time, because all of them use the same database and the same folder. After
`npm run build` or a change of the backend it has to be started again.

The test database is kept between two runs. If a migration was changed, `--create-db` makes it anew. Two groups
need more than PostgreSQL and are skipped otherwise: the tests of the storages (`TEST_S3_…` and
`TEST_AZURE_…`, see `.github/workflows/ci.yml`), and the image (`uv run python -m tests.image`). The CI
runs everything, and fails there if a storage is missing.

## How tests are written

```python
def test_approved_content_stays_until_the_next_approval(ada, ben, part):
    first = part.current
    draft = world.change(ada, part, "Tighter tolerance", description="Resistor 1%")
    part.refresh_from_db()
    assert part.current == part.shown == first and first.description == "Resistor"
    world.approve_it(ada, ben, draft)
    part.refresh_from_db()
    assert (part.current.number, part.current.description) == (2, "Resistor 1%")
```

- **The name is a sentence about PartStudio**, not about a function. If the test fails, the name already
  says what is broken.
- **Tests call the rules, as the API does.** They do not write rows by hand, because such rows could
  never exist. `backend/tests/world.py` has short ways to an approved part, an MPN or a released PCB.
- **People have roles.** `ada` prepares everything and approves nothing, `ben` approves everything and
  prepares nothing, `boss` manages, `viewer` looks, `nobody` has no privileges.
- **The database is real.** Constraints, triggers and locks are part of the rules, so a test with an
  imitated database would prove little. Every test runs in a transaction that is rolled back.
- **Only the outside is imitated:** the distributors, the exchange rates, the identity provider
  (`backend/tests/fake_oidc.py`), the security key (`backend/tests/software_key.py`), and KiCad with its
  panel (`frontend/e2e/kicad.ts`). No test reaches the internet. The Git copy is tested with the real
  program `git` and a repository in a folder.
- **CAD files are written by the test**, with only what it is about (`backend/tests/cad_files.py`). So
  nobody has to look for the one pin that matters in a real file.
- Tests of the app use what a person uses: labels, buttons and headings, never the names of CSS classes.

## Tests that guard the structure

These fail when somebody forgets something, and say what:

| Test | What it finds |
|---|---|
| `lint-imports` | A module that uses something above it |
| `backend/tests/test_migrations.py` | A change of a model without its migration |
| `backend/tests/test_documentation.py` | A link, a picture or a path in these documents that leads nowhere |
| `backend/tests/config/test_env.py` | A setting that is missing in `.env.example` or `compose.yaml` |
| `backend/tests/interfaces/api/test_contract.py` | An operation that anybody can call, a list without a privilege, a change without the CSRF token, an answer with optional fields, an app that was built for another API |
| `backend/tests/interfaces/api/test_queries.py` | A list that needs more queries when it gets longer |
| `backend/tests/interfaces/test_links.py` | An address the app does not know, a kind of review without its page, and a changed address of parts |
| `backend/tests/interfaces/test_web.py` | An address that opens without a sign-in |
| `backend/tests/interfaces/eda/test_access.py` | An address for KiCad that opens without a key |
| `backend/tests/interfaces/eda/test_panel.py` | An operation that the page in KiCad may call without needing it |
| `backend/tests/interfaces/mcp/test_real_client.py` | A difference to the official client of the protocol |
| `frontend/e2e/pages.spec.ts` | A page that is wider than its window, hard to read, not usable with the keyboard, or missing in this list |

## What to test for a change

- A new rule: that it works, that it is refused without the privilege, and that it is refused in the
  wrong state. The last two are the ones that people forget.
- Something that must never change: a test that writes to the table directly and expects the trigger to
  refuse it.
- A new page: its address in `frontend/e2e/pages.spec.ts`, and one test of the work people do there.
- A mistake that was found: first a test that shows it, then the correction.
- Something in a file for KiCad: that KiCad reads it. No test can do that here, so try it with `kicad-cli`,
  which comes with KiCad: `sch erc` compares a schematic with its libraries, `sym export svg` draws a
  symbol. Use a folder of your own for its settings (`KICAD_CONFIG_HOME`), and complete paths.
