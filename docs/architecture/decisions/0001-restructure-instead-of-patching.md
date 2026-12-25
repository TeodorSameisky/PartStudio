# 0001: Rebuild the structure, keep the product rules

Date: 2026-12-24. Status: accepted.

## Context

The proof of concept has well thought out product rules: permanent part numbers, one review for
everything, MPNs approved on their own, released revisions that the database protects. They are
covered by almost 500 tests.

Its structure does not carry the next step, the EDA integration:

- Ten Django apps lie side by side and import each other in circles (parts and sources, products
  and costs, accounts and audit). Pages import helpers from the pages of other apps.
- There is no HTTP API. The EDA tools will need one.
- The approval steps exist four times, with three sets of state names.
- Nothing runs in the background. Exchange rates are fetched while a page loads, and expired
  prices are deleted by a cron job that has to be set up by hand.
- Search has no indexes, there are no type checks and no import rules.

## Decision

The rules, the texts and the tested algorithms (values such as 4k7, BOM and price list reading,
name comparison, cost calculation, distributor connections) are carried over. The structure
around them is written anew, and so are the pages.

## Consequences

- The behaviour that people know stays the same. Tests for the rules are carried over with them.
- The database schema is new. See [0008](0008-new-database-and-import.md).
