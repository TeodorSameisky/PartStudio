# 0017: Propose an MPN before it is approved

Date: 2026-12-26. Status: accepted.

## Context

An MPN is approved on its own, and its use in a part is a second decision. So far, only an approved MPN could be
proposed. Whoever prepared a new part with a new MPN had to enter the MPN, wait for its approval, add it to the
part and wait again. Nearly every new part needed two rounds, one after the other. The project owner found that
too long for engineers.

## Options

| | For | Against |
|---|---|---|
| Approve the MPN first, as before | The simplest rule | Two rounds, one after the other |
| **Propose it at any time, and approve the part last** | The engineer does everything in one go, and both reviews can begin at once. | There are still two decisions, and they have an order. |
| One decision for both | Only one review | An MPN serves many parts. Its approval would be hidden in the review of one of them, and would be returned with that part. |

## Decision

- An MPN can be proposed for a part while it is a **draft** or **in review**.
- Its draft is **sent by itself** as soon as somebody waits for it: together with a new part, or at once if the
  part is approved or in review. The engineer sends once.
- **Nobody can approve the part, or the proposal, before the MPN itself is approved.** The review names the MPN
  and leads to it. Until then, the part is not in the list of what an approver has to do.
- The MPN keeps its **own review**. What happens to the part does not change it, because it may be right for
  other parts.
- An MPN **cannot be discarded** while it is proposed for a part.

## Consequences

- An MPN can still be corrected while the part is in review. That is safe without a new version of the part,
  because the part cannot be approved before its MPNs are final.
- Whoever approves the part and the MPN takes two steps. The review of the MPN says which part needs it.
- An AI client can propose drafts too, but it sends nothing. If the part is approved already, its user has to
  send the MPN. See [decision 0016](0016-ai-clients-prepare-and-people-decide.md).
