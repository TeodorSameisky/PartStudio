# Architecture of PartStudio

How PartStudio is built, and why. It is written for people who change the code. What PartStudio
does for its users is described in [foundation.md](../foundation.md), how to run it in
[deployment.md](../deployment.md), and how to connect KiCad in [kicad-setup.md](../kicad-setup.md).

## What it is about

PartStudio is a PLM system for electronics. It holds the parts library of a company with symbols and
footprints, the PCBs with their BOMs, and the products they go into. It makes sure that only approved
things are built, and it brings the approved parts into KiCad.

| Word | Meaning |
|---|---|
| **Part** | An internal part, such as a 10 kΩ resistor in 0603. |
| **KPN** | The number of a part, for example `1102-001`. BOMs, price lists and EDA tools know a part by this number alone. |
| **MPN** | A part as a manufacturer sells it: the manufacturer and its part number. |
| **AVL** | The approved vendor list: the MPNs that a part may use. Purchasing can choose any of them. |
| **CAD data** | What an EDA tool needs for a part: its symbol for the schematic, and its footprint with the 3D model for the board. |
| **Organisation** | A part of the company with its own way to number parts. All of them share one library. |
| **PCB** and **revision** | A board, and one state of its design with BOM and manufacturing files. |
| **BOM** | The parts on a PCB, with quantities and references such as R1 and R2. |
| **EMS** | The company that assembles the boards. |
| **Review** | The approval of a change by somebody who did not work on it. |

## What the design has to achieve

When two solutions were possible, these goals decided, in this order:

1. **What was approved stays as it was.** Approved revisions, offered prices and the audit log
   cannot be changed, not even by a mistake in the code. The database itself refuses it.
2. **A part number is a promise.** It never changes and is never given to another part. The same
   is true for the address of the part's page, because EDA symbols will contain it for years.
3. **Everything can be explained later.** Who changed what, when and why is part of every change.
4. **The rules hold for everybody.** People in the browser, AI clients and EDA tools go through the
   same functions. No way in has rules of its own.
5. **Few things to operate.** One image, PostgreSQL and object storage. No message broker, no
   search server, no cache server.
6. **New subjects do not disturb the old ones.** The CAD data came as a new module on top of the parts,
   which know nothing about it.

Not a goal: many customers in one installation, work without a connection, or several people
typing into the same form at once. Somebody who saves an outdated form is told so.

## The system and what surrounds it

```mermaid
flowchart LR
    people(["People<br>in a browser"])
    ai(["AI clients"])
    kicad(["KiCad"])
    subgraph installation["One installation"]
        web["<b>web</b><br>app, API, sign-in,<br>MCP, KiCad"]
        worker["<b>worker</b><br>3D views, package for KiCad,<br>rates, checks"]
        db[("PostgreSQL 17<br>all records,<br>sessions, job queue")]
        files[("Object storage<br>S3 or Azure Blob<br>file contents")]
    end
    provider["Sign-in provider<br>Authentik or Entra ID"]
    distributors["DigiKey, Mouser,<br>Farnell, Octopart"]
    rates["Exchange rates<br>of the ECB"]
    git["Git repository<br>copy of the library"]

    people -->|HTTPS| web
    ai -->|"HTTPS /mcp, OAuth"| web
    kicad -->|"HTTPS /kicad, key or OAuth"| web
    web --> db
    web --> files
    worker --> db
    worker --> files
    web -->|"OpenID Connect"| provider
    web -->|"MPN, country, currency"| distributors
    worker -->|"currency codes"| rates
    worker -->|"symbols, footprints"| git
```

`web` and `worker` run the same image with different commands. A third container, `migrate`,
runs once per deployment and updates the database before the other two start. `web` keeps
nothing in its own memory that another copy of it would need, so more than one can run.

People can go on working without the worker, but what it makes gets old: prices, exchange rates and what
KiCad installs. Everything works without the distributors, the exchange rates and the Git repository too.
Without the sign-in provider nobody can sign in newly, except the emergency administrator. PostgreSQL and
the object storage are necessary.

## The layers

The backend is one Django project, a modular monolith. Its modules lie in layers, and a module
may only use what lies below it. The build checks this, see [structure.md](structure.md).

```mermaid
flowchart TB
    subgraph interfaces["<b>interfaces</b>: the ways in. They translate and decide nothing."]
        direction LR
        api["api<br>for the app"] ~~~ eda["eda<br>for KiCad"] ~~~ mcp["mcp<br>for AI clients"] ~~~ webpages["web<br>sign-in, health"] ~~~ other["first_version,<br>example"]
    end
    subgraph insights["<b>insights</b>: answers across several modules. They only read."]
        direction LR
        search ~~~ health ~~~ used["used_parts"] ~~~ sustaining
    end
    subgraph domain["<b>domain</b>: what PartStudio is about, with all its rules"]
        direction LR
        pricing --> products --> parts --> manufacturers
        cad --> parts
    end
    subgraph platform["<b>platform</b>: needed by every module, says nothing about electronics"]
        direction LR
        connections --> reviews --> identity --> audit ~~~ filesmodule["files"] --> jobs
    end
    core["<b>core</b>: errors, records, text, money, tables"]

    interfaces --> insights --> domain --> platform --> core
```

The app for the browser is a separate program in TypeScript. It knows the backend only through
the API, see [frontend.md](frontend.md).

## The repository

```
backend/
  partstudio/
    config/          settings, environment variables, addresses, logs
    core/            building blocks without any knowledge of parts or people
    platform/        identity, audit, files, jobs, reviews, connections
    domain/          manufacturers, parts, cad, products, pricing
    insights/        search, health, used_parts, sustaining
    interfaces/      api, eda, mcp, web, first_version, example
  tests/             in the same order as the code
  manage.py          the way to all commands
frontend/
  src/api/           the client, and the types made from the API
  src/app/           addresses, navigation, session, search
  src/features/      the pages, by subject
  src/panel/         the page inside KiCad
  src/ui/            controls that know nothing about parts
  e2e/               tests in a real browser
  openapi.json       the API as the backend describes it
docs/                what PartStudio does, how to run it, and this architecture
Dockerfile           one image for everything
compose.yaml         the services on a server
compose.storage.yaml the storage for the files beside them
compose.dev.yaml     the database for development
.env.example         every setting
```

In these documents, paths that begin with a layer, such as `domain/parts/avl.py`, lie in
`backend/partstudio/`. Paths that begin with `src/` lie in `frontend/`.

## One click, from the browser to the database

Somebody approves a part revision. This is what happens, and every other change works alike:

1. **The page.** `src/features/reviews/Decision.tsx` shows the buttons that the server offered,
   and sends `POST /api/v1/reviews/part_revision/<id>/steps` with the version of the record that
   the person has seen. The types of the request come from the API description, so a wrong field
   does not compile.
2. **The way in.** The request gets an ID, and the API refuses it without a session or without
   the CSRF token of this browser. `interfaces/api/reviews.py` reads the body into a typed model
   and calls the rule. It contains no rule itself.
3. **The rule.** `approve` in `platform/reviews/steps.py` opens a transaction, asks for the
   privilege, locks the part and the revision, and compares the version. If anybody changed the
   revision in between, the person is told so and nothing happens. It refuses people who worked
   on it, checks that the revision is complete, and sets the state.
4. **What follows from it.** The parts module registered a workflow for its revisions. Its
   `approved` in `domain/parts/revisions.py` makes the revision the current one and approves the
   MPN proposals that belong to it, in the same transaction.
5. **The evidence.** The step is added to the conversation and to the audit log, with the whole
   approved content. If any of this fails, all of it is undone.
6. **The answer** is the new state of the review. The app replaces what it shows and loads again
   whatever else is on the screen, because an approval can change every list.

## Where to add something

| You want to add | Start here |
|---|---|
| A rule for parts, MPNs, PCBs, products or prices | The module in `domain/`, then its test in `backend/tests/domain/`. See [structure.md](structure.md). |
| A field of a record | The model, a migration, the rule that writes it, the API schema, the page. See [data-model.md](data-model.md). |
| Something that is approved | A `Workflow` in the module that owns the record. See [approval.md](approval.md). |
| A privilege | `platform/identity/privileges.py` and a migration that gives it to roles. See [platform.md](platform.md). |
| Work for the worker | A function with `@scheduled` in a module named `tasks`. See [platform.md](platform.md). |
| An operation of the API | The file of its subject in `interfaces/api/`, then export the types. See [api.md](api.md). |
| A tool for AI clients | A function with `@tool` in `interfaces/mcp/`. See [api.md](api.md). |
| A page | `src/features/` and its address in `src/app/routes.tsx`. See [frontend.md](frontend.md). |
| A distributor | A module in `domain/pricing/providers/`. Its `__init__.py` says what it needs. |
| A setting | `config/env.py`, `.env.example` and `compose.yaml`. See [operations.md](operations.md). |
| Something that KiCad gets | `domain/cad/catalogue.py` for all ways at once, then the module of the way. See [kicad.md](kicad.md). |
| Another EDA tool | A package beside `domain/cad/kicad` and one in `interfaces/eda`. See [eda-integration.md](eda-integration.md). |

## The documents

| Document | Answers |
|---|---|
| [structure.md](structure.md) | How is the backend cut, how do modules talk to each other, and what does a rule look like? |
| [data-model.md](data-model.md) | What is stored, and which promises does the database keep? |
| [approval.md](approval.md) | How does a review work, and how does a new kind of record get one? |
| [platform.md](platform.md) | What do people, privileges, audit log, files and jobs offer to every module? |
| [api.md](api.md) | How do the HTTP API and the interface for AI clients work? |
| [frontend.md](frontend.md) | How is the app built, and which rules does its design follow? |
| [security.md](security.md) | What protects PartStudio, and where in the code is it? |
| [operations.md](operations.md) | What runs on a server, how is it configured, watched and updated? |
| [testing.md](testing.md) | What is tested where, and how do you run it? |
| [eda-integration.md](eda-integration.md) | How does a part get its symbol and footprint, and how would another EDA tool be added? |
| [kicad.md](kicad.md) | How do the parts get into KiCad, and what must stay as it is for that? |
| [decisions/](decisions/README.md) | Why is it built like this and not differently? |

New here? Read this page, then [structure.md](structure.md) and [data-model.md](data-model.md).
The rest can wait until you need it.
