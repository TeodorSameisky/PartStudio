# 0008: New database, one-time import from the proof of concept

Date: 2026-12-24. Status: accepted.

## Context

The new structure has other tables, names and states. Changing the old schema step by step
would need dozens of migrations that nobody uses again.

## Decision

- The new version starts with an empty database and fresh migrations.
- `manage.py import_first_version` copies everything from the old database once: IDs, numbers, approvals,
  history and people. It reads the old database and never writes to it.
- Files stay where they are. The object names have not changed.
- If the new version is started on an old database by mistake, it stops with an explanation and
  changes nothing.

## Consequences

- The old database is the backup. Going back means starting the old version again.
