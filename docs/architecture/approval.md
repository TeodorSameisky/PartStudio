# Approval

Part revisions, CAD data, MPNs, the use of an MPN in a part, and PCB revisions are all approved in
the same way: one page, one inbox, one set of steps. The code for it is `platform/reviews`. A module only
describes what is special about its records.

The process is simple on purpose, and should stay so. No kind of record may add its own states,
and there are no stages, no votes and no locks.

## The states

```mermaid
stateDiagram-v2
    direction LR
    [*] --> draft
    draft --> in_review: send
    in_review --> draft: take back, or returned
    in_review --> approved: approve
    in_review --> discarded: discard
    draft --> discarded: discard
    approved --> [*]
    discarded --> [*]
```

`approved`, `rejected` and `discarded` are final. The database refuses to change a revision in
these states. `rejected` is only used by proposals without a draft, see [the kinds](#the-kinds).

| Step | Who | What happens |
|---|---|---|
| Send | Who may send this kind | It must be complete. It can go to one person or to everybody who may approve it. |
| Take back | Who may edit it | Back to draft, to continue working on it |
| Approve | Who may approve this kind, and did not work on it | The record becomes valid. What follows from it happens in the same transaction. |
| Return | The same people | Back to draft. They must say what has to change. |
| Discard | Who may edit it | Given up, with a reason. It stays in the history. Only possible if it was never approved. |
| Comment | Who may see it | As long as it is open |
| Ask somebody | Who may edit, send or approve it | The person finds it at the top of their inbox |

## The rules

**Nobody approves their own work.** Everybody who created or changed a record is noted as a
`Contributor` and cannot approve it. Very small teams can turn this off for the whole installation
with `ALLOW_SELF_APPROVAL`. If an AI client helped, `Contributor` also keeps its name (`via`), and
the reviewer sees it. It counts as the work of its person.

**Nobody decides about something they did not see.** Every record has a `version` that every change
raises. The page sends the version it showed. If the record was changed in between, the step is
refused with `Outdated` and nothing happens.

**A request is not a lock.** Asking somebody by name puts the review at the top of their inbox. The
others who may approve it can still do so, and see it in a separate list. If the record changes
after somebody answered, the request becomes due again.

**What was decided can be proven.** Every step is an `Entry` in the conversation and an event in
the audit log. For an approval the log holds the difference from the previous revision and the
whole approved content.

**Words can have images.** Every step and every comment takes up to 10 of them, for example a
screenshot of a layout. An image (`EntryImage`) belongs to its entry and is just as permanent, and
whoever may see the review may see it. `read_images` stores the images before the step begins,
because a step locks the record and must not wait for the storage. For a comment an image is enough.
A reason has to be written, because the audit log and the page of the part show it without images.

## The kinds

| Kind | Record | Prepared with | Approved with | What is special |
|---|---|---|---|---|
| `mpn` | `ManufacturerPart` | `source.draft` | `source.approve` | A discarded MPN can be restored, because the same MPN cannot be entered twice. It cannot be discarded while it is proposed for a part. |
| `part_revision` | `PartRevision` | `part.draft`, sent with `part.submit` | `part.approve` | All required values must be there. New MPNs of the part are approved along, which also needs `source.approve`. |
| `cad_revision` | `CadRevision` | `cad.edit` | `cad.approve` | Symbol, footprint and 3D model together, for a part or for the library. The CAD data of a new part [go along](#records-that-go-along) with it. |
| `mpn_use` | `MpnUse` | `source.draft` | `source.approve` | There is no draft: a proposal waits at once. Taken back it is discarded, not agreed it is rejected. An approved use can be ended. |
| `pcb_revision` | `PcbRevision` | `product.edit` | `product.release` | Needs a BOM. The approval is called release. |

An MPN and its use in a part are two decisions. “This MPN is real and its data is right” is said
once. “This part may use it” is said for each part, and never before the first.

**Proposals join the review of their part.** If a revision of the part is in review, or the part was
never approved, the waiting proposals are shown in that review and decided with it. Nobody has to
approve a new part in three steps. Otherwise a proposal is a small review of its own. When the list
of MPNs changes during a review, the version of the revision goes up, so that the reviewer looks
again.

**An MPN that is new can be proposed right away**, see
[decision 0017](decisions/0017-propose-an-mpn-before-it-is-approved.md). It is sent for its own approval as soon
as somebody waits for it: with the new part (`submitted`), or at once if the part is approved or in review.
Nobody can approve the part before the MPN is approved. An MPN that was returned is a draft again: its author
sends it, or it goes along when the part is sent again. What an AI client proposed is never sent by itself.

## Records that go along

A new part with its symbol and footprint is one piece of work for the person who approves it. So the first CAD
data of a part have no steps of their own: they are sent, taken back, returned, discarded and approved together
with the part, in one transaction. From the first approval of the part on, a change of its CAD data is a review
of its own.

The part does not know about this. `CadWorkflow` names the kind that takes its records along (`goes_with`), and
`following` finds them:

- **Everything must be ready.** The part cannot be sent if a pin of its symbol has no pad.
- **The person must be allowed to approve all of it.** Whoever may approve parts but no CAD data, or drew the
  symbol, cannot approve the part, and the page says why.
- **The page shows both**, and the audit log has an entry for each.

**One thing may wait for another.** If a part uses a footprint that is still in review for another part, or an MPN
that is not approved yet, it cannot be approved before that. The page then names the review that has to come
first (`obstacle`). Unless somebody was asked by name, such a review is not in the list “Waiting for you” until
it can be decided (`blocked`).

## The inbox

`platform/reviews/inbox.py` answers what waits for a person:

- **Waiting for you**: what they were asked for by name, then what they may decide and nobody else
  was asked for.
- **Sent to someone else**: what they could decide too.
- **Your own work**: their drafts, what they sent, and what came back.

The lists are made from the state of the records each time. Nothing has to be delivered or marked
as read, so nothing can get lost. The number beside “Reviews” in the navigation counts the first
list.

KiCad's panel has the same lists, with everything that can be placed in a schematic. So a reviewer can
[try a part](kicad.md#trying-a-part-before-its-approval) before they decide. The decision itself is only possible
here.

What a person can do with one record is also decided there, by `options`. The page shows exactly
these buttons. Each step checks everything again when it is taken.

## Adding a kind

CAD data are the example here, shortened. The complete code is in `domain/cad/revisions.py`. In the module
that owns the record:

1. **The table** inherits from `Reviewable`, and takes over its constraint:

   ```python
   class CadRevision(Reviewable):
       AUDIT_TYPE: ClassVar[str] = "cad_revision"  # stored, so it can never change

       class Meta:
           constraints = [*Reviewable.Meta.constraints, ...]
   ```

2. **The workflow** names the four privileges and overrides what is special:

   ```python
   class CadWorkflow(Workflow[CadRevision]):
       model = CadRevision
       view, edit = Privilege.PART_VIEW, Privilege.CAD_EDIT
       send, decide = Privilege.CAD_EDIT, Privilege.CAD_APPROVE
       area = ("cad", "CAD data")

       def check_ready(self, subject: CadRevision) -> None:
           """Raise an error if something is missing."""

       def approved(self, actor: User, subject: CadRevision) -> Evidence:
           """Make it the valid one, and say what the audit log keeps."""
   ```

   `platform/reviews/workflow.py` lists everything that can be overridden, with an explanation.

3. **Register it** in the `ready` method of `apps.py`: `register(CadWorkflow())`.
4. **The rules** of the module use `begin` to save a new record, and `acquire_draft` before every
   change of its content. That checks the state and the version and notes the contributor.
5. **A trigger** protects the finished records, see [data-model.md](data-model.md).

The steps, the inbox and the API then work for the new kind. For the pages these are still needed:

- `interfaces/links.py`: the page of the record, in `_PLACES` and `of_subject`.
- `src/labels.ts` and `src/features/reviews/ReviewPage.tsx`: what it is called, and a component that
  shows a reviewer what changes.
- `interfaces/mcp/reviews.py`: the same in words, for the tool that tells an AI client what waits.

`backend/tests/interfaces/test_links.py` fails if one of the pages does not know a kind.
