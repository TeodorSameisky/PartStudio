# 0006: Background jobs in PostgreSQL with Procrastinate

Date: 2026-12-24. Status: accepted.

## Context

Prices expire, exchange rates change daily, storage should be checked every night. Later, EDA
files have to be converted, which takes longer than a request may.

## Options

- **Procrastinate**: keeps its queue in PostgreSQL. Jobs are created in the same transaction as
  the change they belong to. Schedules, retries and locks are included.
- Celery with Redis: well known, but one more service to run, back up and secure, and jobs can
  get lost or run before the transaction ends.
- Cron jobs of the hosting platform: have to be set up by hand and are not part of the code.

## Decision

Procrastinate, run by a `worker` service from the same image.

## Consequences

- One more process, no more services.
- Pages work without the worker. Rates and checks then become old. The health check of the worker
  and Administration → Jobs show that it is gone.
