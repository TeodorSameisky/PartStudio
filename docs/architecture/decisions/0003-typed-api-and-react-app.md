# 0003: Typed HTTP API and a React app

Date: 2026-12-24. Status: accepted. Replaces "Django templates with HTMX" in the first design.

## Context

Engineers work in tables: filter 5,000 resistors by value, compare two BOMs, step through a
review. Next come symbol, footprint and 3D views and tools that compare pin assignments. Pages
that reload for every click do not carry that, and every EDA add-in needs an HTTP API anyway.

## Options

| | For | Against |
|---|---|---|
| Templates, HTMX and small scripts | One toolchain. | A second interface next to the API. Viewers and large tables become hand-made script code. |
| **API and React app, served by the same process** | One way in for people and tools. Rich tables and viewers. The API is in daily use, so it stays complete. | A second toolchain (Node, only while building). |
| API and a separately hosted app | Independent releases. | Cross-origin rules, tokens in the browser, versions that do not fit together. |

## Decision

- `/api/v1` with Django Ninja. Request and response types are Pydantic models, from which the
  OpenAPI description and the TypeScript types are generated.
- A React 19 app in TypeScript, built with Vite and served by the same Django container under the
  same address. The browser keeps using the session cookie, with CSRF protection. No tokens are
  stored in the browser.
- Django still renders the few pages that must work without the app: sign-in, sign-out, consent
  for AI clients and errors.

## Consequences

- The build needs Node, the running container does not.
- If the API and the app do not fit together, the type check fails, not the user.
