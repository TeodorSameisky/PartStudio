# 0004: Modular monolith with layers that the build checks

Date: 2026-12-24. Status: accepted.

## Context

The parts of a PLM belong together: releasing a board looks at parts, MPNs and approvals in one
transaction. Separate services would turn that into distributed transactions. But without
borders, a single code base becomes the circle of imports that the proof of concept had.

## Decision

One Django project, one database, one image. Inside it, modules in layers:

```
interfaces   api, mcp, web, first_version, example    how people and programs get in
insights     search, health, used_parts, sustaining   answers across modules, read only
domain       pricing > products > parts > manufacturers
platform     connections > reviews > identity > audit, beside it files > jobs
core         errors, base classes, text and CSV helpers
```

A module may import from layers below it and, in the domain and the platform, from modules to its
right. It never imports upwards. `import-linter` checks this in every build.

Where a lower module must tell a higher one about something, the higher one registers itself:
workflows with `reviews`, words for the log with `audit`, receivers for Django signals.

## Consequences

- The approved MPNs of a part belong to the parts module. Manufacturers know nothing of parts.
- The EDA integration becomes a new domain module above parts. Nothing below it changes.
