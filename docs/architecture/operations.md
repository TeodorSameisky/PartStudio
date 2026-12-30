# How it runs

This document explains the running system. Step by step instructions for a server, for backups and
for moving from the first version are in [docs/deployment.md](../deployment.md).

## Processes

One image, built by the `Dockerfile` at the root, runs as three services of `compose.yaml`:

```mermaid
flowchart TB
    proxy["Reverse proxy<br>https"] --> web
    subgraph image["The same image"]
        migrate["migrate<br>prepares the database, then ends"]
        web["web<br>Gunicorn: 2 processes with 8 threads each"]
        worker["worker<br>jobs"]
    end
    migrate -.->|"only then"| web
    migrate -.->|"only then"| worker
    web --> db[("PostgreSQL 17")]
    worker --> db
    web --> storage[("Object storage<br>S3 or Azure Blob")]
    worker --> storage
    worker -->|"optional"| git[("Git repository")]
```

| Service | If it is not running |
|---|---|
| `web` | Nobody can use PartStudio. |
| `worker` | Approved symbols and footprints do not reach KiCad, and new footprints have no 3D view. Exchange rates and the kept prices get old, and files are no longer checked. Everything is made up for as soon as it runs again. Administration → Jobs says that the worker is not running. |
| PostgreSQL | `/readyz` fails, and every page shows an error. |
| Object storage | Everything works except sending and receiving files, the drawings of symbols and footprints, and the package for KiCad. |
| Git repository | The copy gets old. Administration → Jobs shows the error, and the next run tries again. |
| Identity provider | Whoever is signed in can go on working for up to 12 hours. Nobody new can sign in, except the emergency administrator. |

The containers keep nothing. Everything lies in PostgreSQL and in the object storage, so containers can
be deleted and started again at any time. There is no Redis: the cache and the queue are tables in
PostgreSQL. A second `web` container beside the first one works too, because sessions, limits and
the cache are in the database.

## Settings

All settings are environment variables. `.env.example` lists each one with an explanation, and
`config/env.py` checks them when a process starts. If something is missing or wrong, PartStudio does not
start and lists every problem at once, without showing the values.

What administrators decide during the work, such as categories, roles, organisations and price
providers, is not a setting but data. It is changed in the app and appears in the audit log.

### Adding a setting

1. Add it to `Environment` in `config/env.py`, with a type, a default that is right for a
   server, and a check if only some values make sense.
2. Use it in `config/settings.py`. No other file reads environment variables.
3. Add it to `.env.example` with one line of explanation, and to `compose.yaml` with the same default.
   Tests fail if one of them is forgotten.

`SOURCE_COMMIT` is the exception and must not be in `compose.yaml`. Coolify gives the commit to every container,
but if the file names this variable, Coolify makes an empty one of its own instead.

## An update

1. The new image is built. The app for the browser is part of it.
2. `migrate` brings the database up to date. If that fails, the new `web` and `worker` do not start.
3. `web` and `worker` start with the new version. `web` counts as healthy when `/readyz` answers.
4. Whoever has PartStudio open keeps the old app until the next click that needs a new script. The app
   then loads the page again by itself.

A job that is running gets one minute to finish. If it is interrupted, it runs again.

**Which version runs** is the `commit` in the answer of `/api/v1/session`. *Report an issue* at the bottom of the
navigation gives it to GitHub's form.

Going back is possible as long as the new version did not change the database in a way that the old one
does not understand. [data-model.md](data-model.md#changing-the-model) says how to write migrations so
that this works for one version.

## Is it healthy?

| Question | Answer |
|---|---|
| Does the process live? | `/healthz` |
| Can it work? | `/readyz`: the database answers, and no migration is missing |
| Does the worker live? | `manage.py check_worker`: it gave a sign of life within the last minute |
| Did the jobs work? | Administration → Jobs: the last run of each, with its result |
| Does KiCad get everything? | Administration → KiCad: when the package and the Git copy were made, and who uses KiCad |
| Does the storage work? | `manage.py check_storage`: writes a file, reads it and deletes it |
| Are all files there and unchanged? | `manage.py verify_files`, with `--fast` only whether they exist |

`compose.yaml` uses `/readyz` and `check_worker` as health checks. Neither `/healthz` nor `/readyz` needs
a sign-in, and neither tells more than whether it works.

## When nobody can sign in

| What happened | What helps |
|---|---|
| The identity provider does not work | The emergency administrator, with its password and a security key if it has one |
| The security keys of the emergency administrator are lost, or `BASE_URL` has another host name now | `manage.py remove_security_keys <username>`. Its password alone is then enough, and new keys can be added. |
| Its password is lost, or somebody else knows it | `manage.py changepassword <username>`. This also ends its open sessions. The keys stay. |
| There is no emergency administrator | `manage.py createsuperuser` |

These commands run in the `web` container. The username is the one that was chosen with
`createsuperuser`.

## Logs

Everything goes to the output of the container, as one JSON object per line (`LOG_FORMAT=text` is meant
for people). There is one line per request:

```json
{"at": "2026-12-25T10:15:02.381+00:00", "level": "INFO", "logger": "partstudio.requests",
 "message": "GET /api/v1/parts/1102-001 200", "request_id": "0b9f6c0d2f6e4d0c9b1a7e5f3d2c1b0a",
 "method": "GET", "path": "/api/v1/parts/1102-001", "status": 200, "milliseconds": 18,
 "user": "0198c1d2-..."}
```

**From a message on the screen to its cause:** an unexpected error shows its request ID. Every line that
was written during this request has the same ID, also the one with the error itself. If the proxy sends an
`X-Request-ID`, PartStudio uses it, so the lines of both fit together.

The log is for operating PartStudio. Who changed what in a part is in the audit log, which is in the
database and never deleted.

## What must be saved

Two things: the PostgreSQL database and the bucket with the files. Everything else can be made again. In the
bucket only the objects under `blobs/` are needed. The packages for KiCad under `packages/` are built again
by the worker.

- The database knows which files it needs. So copy the files **after** the database. Files are only
  ever added, so a newer copy of them is harmless.
- After restoring, `verify_files` proves that both fit together.
- The cache, the queue and the sessions are in the database too. They may get lost.

## Size

PartStudio is made for one company: some hundred people, some ten thousand parts, BOMs with some thousand
lines. The first limits are easy to move:

| What grows | What helps |
|---|---|
| People at the same time | One `web` answers 16 requests at a time. A download counts as long as it takes, so many people with a slow connection who install a new package for KiCad can fill that. Then more threads for Gunicorn help, or a second `web` container. |
| Parts | Lists are read page by page and have indexes. A test makes sure that a longer list does not need more queries. |
| Files | The object storage. PartStudio itself never holds a whole file in memory, except the CAD files of an upload (100 MB at most). |
| Footprints with 3D models | About 60 MB in the package for 1,000 of them. Each computer loads it once per update. A Git repository on GitHub should stay below 1 GB, and a single file there below 100 MB. |
| Work that takes long | The worker, or several of them. A 3D view can take seconds and much memory, so it is made there. |
