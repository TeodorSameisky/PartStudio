# 0002: Stay on Python, Django and PostgreSQL

Date: 2026-12-24. Status: accepted.

## Context

A rewrite would allow another language or framework. What matters here: long transactions with
strict rules, protection of history, single sign-on, files up to 200 MB, one small team that
operates it, and soon a lot of EDA file formats.

## Options

| | For | Against |
|---|---|---|
| **Python with Django** | The rules exist and are tested. Best ecosystem for EDA files (KiCad, IPC-2581, STEP). Mature sign-on, OAuth server and migrations. | Slower than compiled languages, which does not matter at this size. |
| Python with FastAPI and SQLAlchemy | Typed API built in. | Sign-on, OAuth server, sessions and migrations have to be put together by hand. |
| TypeScript on both sides | One language. | Weak support for EDA files, all rules written anew. |
| .NET or Java | Strong typing. | Everything written anew, little for EDA files. |

## Decision

Python 3.13, Django 5.2 LTS and PostgreSQL 17. Django is used for what it is good at: models,
migrations, transactions, sessions and security. It no longer renders the pages.

PostgreSQL is a fixed part of the design, not an exchangeable one. PartStudio uses its triggers,
partial unique indexes, trigram search and row locks.

## Consequences

- Django 5.2 gets security fixes until April 2028. Move to 6.2 LTS after its release in April 2027.
