# 0005: One approval workflow

Date: 2026-12-24. Status: accepted.

## Context

Part revisions, MPNs, the use of an MPN in a part and PCB revisions are all approved. The proof
of concept had the steps four times and collected them again for the inbox. CAD items will be
the fifth and sixth kind.

## Decision

`platform/reviews` owns the workflow: the states, the steps, who may decide, requests to people
and the conversation. A module describes what is special about its kind in a `Workflow` class
and registers it.

- One set of states: draft, in review, approved, rejected, discarded.
- The state is a column of the record itself, through an abstract base class. So constraints
  such as "one open revision per part" and triggers that protect approved records stay simple.
- Conversation, requests and contributors refer to a record by kind and ID. A new kind needs no
  change to these tables. Records are never deleted, so the references cannot break.
- One base rule for all kinds: who worked on something does not approve it.

## Consequences

- Steps, inbox and API work for a new kind without extra code. The review page needs one component
  that shows what is decided about. [approval.md](../approval.md#adding-a-kind) lists the few places.
- The process stays as simple as people know it. No kind may add its own states.
