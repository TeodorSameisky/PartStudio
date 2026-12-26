# Structure of the backend

The backend is one Django project with modules in layers. This page explains how it is cut, how
the modules work together, and what the code in them looks like.

## Layers

```
interfaces   api, eda, mcp, web, first_version, example
insights     search, health, used_parts, sustaining
domain       pricing > products, cad > parts > manufacturers
platform     connections > reviews > identity > audit, files > jobs
core         errors, models, text, tables, money, context
```

A module may import from the layers below it. Within `domain` and `platform` it may import from
the modules to the right of a `>`. `config` stands beside the layers: it holds the settings and the
addresses, and nothing imports it except Django.

- **core** knows nothing about parts, products or people. It holds the errors, the base classes
  for records, and helpers for text, money and CSV files.
- **platform** holds what every module needs and what says nothing about electronics: people and
  privileges, the audit log, approval, files, jobs, and the connections of AI clients and KiCad.
  Another product could use most of it as it is. See [platform.md](platform.md).
- **domain** holds what PartStudio is about, and all rules of it.
- **insights** answers questions that need several domain modules at once, such as the health of
  a BOM. It only reads.
- **interfaces** lets people and programs in. It translates requests into calls and results into
  answers. There is no rule in it. The interfaces do not know each other. What two of them need stands
  beside them: the addresses of the pages in `interfaces/links.py`, and the sign-in of the page in KiCad in
  `interfaces/panel_cookie.py`.

### The build checks it

`uv run lint-imports` checks six contracts, which are written down in `backend/pyproject.toml`:

1. The layers, from `interfaces` down to `core`.
2. The domain modules build on each other in one direction. `products` and `cad` stand side by side.
3. The platform modules build on each other in one direction.
4. The interfaces do not know each other.
5. Rules do not know the API framework: nothing below the interfaces imports `ninja`.
6. The tools for AI clients do not know the steps of the approval, so they cannot send, approve or comment.

Ruff adds that nothing below the interfaces knows HTTP: `django.http`, `django.shortcuts` and
`django.urls` are refused there. The only exception is `platform/identity/sign_in.py`, because
the sign-in library hands over the request.

An import that breaks a rule is a sign that something lies in the wrong module. Move it, or use
one of the ways below. Do not add an exception.

### When a lower module has to tell a higher one

It does not. The higher module registers itself when Django starts, in the `ready` method of its
`apps.py`:

| What | Where it is registered | Example |
|---|---|---|
| A kind of record that is approved | `register` in `platform/reviews/workflow.py` | Part revisions, MPNs |
| Readable words for the audit log | `describe` in `platform/audit/vocabulary.py` | “Part created” |
| Scheduled work | `@scheduled` in `platform/jobs/schedule.py` | Update the exchange rates |
| A reaction to a change | A Django signal | `domain/manufacturers/signals.py`: when a manufacturer is renamed, the pricing module forgets the distributor prices that it kept |

Signals are the last choice. They are fine for forgetting something that is kept twice. They are
not for rules, because nobody sees them when reading the rule.

## The domain modules

| Module | Owns | Knows |
|---|---|---|
| `manufacturers` | Manufacturers and the spellings of their names, MPNs, their status and RoHS | nothing about internal parts |
| `parts` | Organisations and numbers, categories and parameters, parts and their revisions, and which MPN a part may use | manufacturers |
| `cad` | Symbols, footprints and 3D models, which part uses which, and the library as EDA tools get it | parts |
| `products` | PCBs, their revisions with BOM and files, products | parts |
| `pricing` | Offers, price lists, distributor prices, exchange rates, purchases, and the cost of a BOM | products |

A record is only written by the module that owns it. Reading a table of a lower module is fine.

Every module is a Python package with the same kinds of files:

| File | Content |
|---|---|
| `__init__.py` | What the module is about, and what its files do. Start here. |
| `models.py` | The tables, with their constraints and indexes |
| Files named after a subject, such as `revisions.py` or `offers.py` | The rules: functions that change something |
| `queries.py` | Finding things |
| `apps.py` | What the module registers when Django starts |
| `tasks.py` | Scheduled work, if there is any |
| `migrations/` | The tables, and in `0002_protection.py` the triggers that protect history |

## What a rule looks like

Every change is one function. This one is from `domain/parts/categories.py`:

```python
@transaction.atomic
def update_category(
    actor: User, category: Category, *, name: str, description: str, active: bool
) -> Category:
    require(actor, Privilege.CATEGORY_MANAGE)
    category = lock(category)
    before = _state(category)
    category.name, category.description = name.strip(), description.strip()
    category.active = active
    category.save_checked()
    record_change(actor, "category.changed", category, before, _state(category))
    return category
```

They all follow the same order:

1. **Who.** The person is the first argument, and the first line asks whether they may do it.
   `require` raises `Denied` with a text that names the missing privilege. So a rule is safe
   whoever calls it: the API, a command or a test.
2. **Lock.** `lock` reads the record again and keeps others from changing it until the
   transaction ends. The object that was passed in may be old. If the person worked on a certain
   version, `lock(item, version)` raises `Outdated` when somebody was faster.
3. **Check.** What cannot be is refused with an error from `core/errors.py`.
4. **Save.** `save_checked` runs the checks of the model and turns what is wrong into `Invalid`,
   with a text for every field.
5. **Record.** `record` or `record_change` writes the audit log, in the same transaction. No
   change without an entry, no entry without a change.

Two things to keep in mind:

- **Large files are stored before the transaction.** Uploading 200 MB must not hold a lock.
  A file that is not used in the end does no harm, see [platform.md](platform.md).
- **Locks are taken in a fixed order**, so two people cannot block each other: organisation,
  then part, then category, and a part before its revision.

Rules take typed arguments. Where there are many, a frozen dataclass holds them, such as
`PartContent`. They never see a request, a form or JSON.

## Errors

A rule that refuses something raises an error from `core/errors.py`. Its text is written for the
person who uses PartStudio and says what to do.

| Error | When | Status in the API |
|---|---|---|
| `Denied` | The person may not do this | 403 |
| `Missing` | It does not exist | 404 |
| `Conflict` | Not possible in this state | 409 |
| `Outdated` | Somebody else changed it since the person opened it | 409 |
| `NeedsConfirmation` | Probably a mistake, but the person may insist. Example: a new manufacturer whose name is similar to a known one. | 409 |
| `Invalid` | Wrong input: as a whole, by field, or by row of a file | 422 |
| `Unavailable` | Another service does not answer | 503 |

Rules know nothing of HTTP. `interfaces/api/errors.py` turns the errors into answers, and
`interfaces/mcp/protocol.py` turns them into words for an AI client. Everything else is a mistake
in the program. It is logged, and the person sees a page with a number that is also in the log.

## Reading

Lists are built as Django querysets, so the API can load one page of them. Rules for reading:

- **A list needs the same number of queries, however long it is.**
  `backend/tests/interfaces/api/test_queries.py` compares short and long lists and fails if one
  of them asks the database once per row.
- **Every list has an order.** Pages of an unordered list would show rows twice or not at all.
  `page_of_rows` refuses such a list. Watch out for `annotate(Count(...))`, which makes Django
  forget the order of the model.
- **Search uses indexes.** Texts that people search have a trigram index on the upper-case text,
  so `icontains` stays fast in large libraries.

Whoever shows something asks for the privilege. The rules do that for changes, the interfaces do
it for reading. A test calls every operation of the API that reads something as a person without
privileges and expects a refusal. The few that everybody may call, such as the search, answer with
what this person may see, and are listed in that test.

## Style

- Python 3.13 with types everywhere. `mypy` checks them, `ruff` checks and formats the code. The
  settings are in `backend/pyproject.toml`.
- Names and texts are plain English, in British spelling: organisation, colour.
- A docstring says what the reader cannot see from the name. Comments explain why, not what.
- One rule runs through all modules: **nothing is guessed.** An unclear amount in a CSV file, a
  number that can be read in two ways or an unknown spelling is refused or asked about.

## Adding a module

1. Decide what lies below it. A module that needs parts and nothing else of the domain comes
   beside or above `parts`.
2. Create the package with `apps.py`, add it to `INSTALLED_APPS` in `config/settings.py`, and to
   the layers in `backend/pyproject.toml`.
3. Write models and rules as described above. If something in it must never change, protect it
   with a trigger in a migration, see [data-model.md](data-model.md).
4. Give its actions readable words with `describe`.
5. Add its privileges and a migration that gives them to roles, see [platform.md](platform.md).
6. Add the operations to `interfaces/api/`, export the types, and build the pages.
