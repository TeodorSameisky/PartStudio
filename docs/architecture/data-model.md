# Data model

What PartStudio stores, and which promises the database itself keeps. The tables are defined in
the `models.py` of each module. This page explains how they belong together.

## Principles

- **PostgreSQL holds every fact exactly once.** Only file contents lie outside, in the object
  storage. What can be calculated is not stored: the cost of a BOM, its health and where a part is
  used are always calculated from the current data.
- **Records have random IDs** (UUID), from the base class `Record` in `core/models.py`. They can
  be copied to another database without collisions, and they tell nothing about their number.
- **What was approved is never edited.** A change is a new revision.
- **Almost nothing is deleted.** What is no longer wanted gets a state or a date, so that history
  stays readable. The exceptions are listed [below](#what-can-be-deleted).
- **Text that people type stays as they typed it.** For comparing there is a second column: the
  key of an MPN has only letters and digits, a value such as `4k7` also exists as the number 4700.
- **Times are stored in UTC.** `TIME_ZONE` only decides how they are shown.

## The library

Modules `domain/manufacturers` and `domain/parts`.

```mermaid
erDiagram
    Organisation ||--o{ Part : numbers
    Organisation ||--o{ NumberReservation : reserves
    Category ||--o{ Part : sorts
    Category ||--o{ Parameter : "asks for"
    Part ||--|{ PartRevision : "is described by"
    PartRevision ||--o{ ParameterValue : has
    Parameter ||--o{ ParameterValue : "is given by"
    Part ||--o{ MpnUse : "may use"
    ManufacturerPart ||--o{ MpnUse : "is used by"
    Manufacturer ||--o{ ManufacturerPart : makes
    Manufacturer ||--|{ ManufacturerName : "is written as"
    ManufacturerPart ||--o{ StatusRecord : "was checked by"

    Part {
        text kpn "the number"
        ref current "the approved revision, if any"
        ref shown "what lists show"
        bool do_not_use
        ref replaced_by
    }
    PartRevision {
        int number
        text description
        text state "see approval.md"
    }
    ManufacturerPart {
        text mpn
        text status "active, obsolete and so on"
        text rohs
        text state "see approval.md"
    }
    MpnUse {
        text restriction
        text state "see approval.md"
    }
```

**A part is a number with revisions.** The part itself only holds what never changes, and two
references: `current` is the approved revision, `shown` is what lists and BOMs show. For an
approved part both are the same. For a new part, `current` is empty and `shown` is its draft.
A part has at most one open revision, so two people cannot prepare different changes at once.
If the draft of a new part is discarded, nothing of the part is valid. It then leaves the lists, but not the
table, because its number is taken for ever.

**An MPN exists once.** `ManufacturerPart` holds everything that is true wherever it is used: its
status, RoHS and datasheet. Whether a certain part may use it is a separate record, `MpnUse`, with
its own approval. Its status changes with a new `StatusRecord` that names the source. The newest
one is copied to the MPN, so that lists are fast.

**A manufacturer has several spellings.** “TI” and “Texas Instruments” lead to the same record.
`domain/manufacturers/names.py` compares names without legal forms and punctuation.

**Categories bring parameters.** A parameter is a number with a unit, a choice from a list, or
text. The values belong to a revision, not to the part, because they are approved with it.
Numbers are stored in the base unit with 18 decimal places, so 4k7 and 4700 are the same value and
100n is not rounded.

### Part numbers

The number alone names a part, everywhere outside PartStudio. That is why it exists only once in
the whole installation, whichever organisation it comes from. Numbers that differ only in capital
letters count as the same.

An organisation decides how its parts get a number:

| | Pattern | Takes existing numbers | A new part gets |
|---|---|---|---|
| PartStudio issues them | `{category}-###` | no | the next number, for example `1102-014` |
| Both | `{category}-###` | yes | the next number, or the number that somebody types |
| Entered by hand | empty | yes | the number that somebody types |
| Closed | empty | no | nothing, there are no new parts |

`domain/parts/patterns.py` reads and writes patterns, `domain/parts/numbering.py` holds the rules:

- **There is no counter.** Parts are never deleted, so the next number is the highest existing one
  plus one. A counter would be a second truth that can be wrong. The organisation is locked while a
  number is given out, so two people never get the same one.
- **A typed number can have any form**, for example `R0603-10K-1`. If it looks like one that
  PartStudio issues, it must lie in a reserved range, because PartStudio would give it to another
  part one day. Automatic numbering skips reserved ranges.
- **A range keeps the pattern it was made for.** If the organisation changes its pattern later, its
  old ranges and numbers keep their meaning.
- **A typed number can be corrected until the part is approved for the first time.** From then on
  it is final, like an issued number from its first second.
- **EDA tools must be able to tell numbers apart.** KiCad writes `_` for characters such as `/` and `:`
  in the name of a part. A typed number that would get the name of another part there is refused.

Lists show R2 before R10. The database writes the column `kpn_order` for that, in which every
number has at least ten digits.

## CAD data

Module `domain/cad`. What it is for is described in [eda-integration.md](eda-integration.md).

```mermaid
erDiagram
    Part ||--o{ Assignment : "gets"
    Part ||--o{ PartCad : "has, one per tool"
    Assignment ||--o{ PartCad : "is valid as"
    CadRevision ||--o{ Assignment : "says for a part"
    CadRevision ||--o{ ItemVersion : "brings"
    LibraryItem ||--o{ Assignment : "is symbol or footprint of"
    LibraryItem ||--|{ ItemVersion : "is drawn as"
    StoredFile ||--o{ ItemVersion : content
    StoredFile ||--o| ModelView : "is shown in 3D as"

    LibraryItem {
        text tool "KiCad"
        text kind "symbol or footprint"
        text name "fixed once it is approved"
        ref current "the approved version, if any"
        ref shown "what lists show"
    }
    ItemVersion {
        int number
        text fingerprint "the same if it says the same"
        json facts "pins, pads, sizes"
    }
    CadRevision {
        ref part "empty for a change of the library"
        text change_reason
        text state "see approval.md"
    }
    Assignment {
        text value "what the schematic shows"
    }
```

**An assignment names the item, not its version.** So a new version of a footprint is valid for all parts that
use it, as soon as it is approved. What a part looked like at a certain time can still be told: its assignments and
the versions both have the dates of their approvals.

**`LibraryItem` works like a part**: `current` is the approved version, and `shown` is what lists show. A name
exists once for each kind and tool, whatever its capital letters, because footprints are files.

**Made by the worker** are the 3D views (`ModelView`) and the packages for KiCad (`Package`). Both can be made
again at any time.

## PCBs and products

Module `domain/products`.

```mermaid
erDiagram
    Product ||--o{ ProductPcb : contains
    Pcb ||--o{ ProductPcb : "goes into"
    Product ||--o{ ProductPart : contains
    Part ||--o{ ProductPart : "goes into"
    Product }o--o{ Tag : has
    Pcb ||--o{ PcbRevision : "is built as"
    PcbRevision ||--o{ BomLine : lists
    PcbRevision ||--o{ PcbFile : "is made with"
    PcbRevision ||--o{ BomDownload : "was handed out as"
    Part |o..o{ BomLine : "same number"
    StoredFile ||--o{ PcbFile : content
    StoredFile ||--o{ BomDownload : content

    PcbRevision {
        text name "A, 1.2"
        text state "see approval.md"
        ref bom_file "as it was uploaded"
    }
    BomLine {
        text kpn "text, not a reference"
        number quantity
        text designators "R1, R2"
    }
    Pcb {
        text name
        ref current "what is built"
    }
```

**A product contains PCBs, not revisions.** Which revision is built is said once, by `current` of
the PCB: the newest release, or the latest draft if it was never released. A release therefore
reaches all products at once.

**A BOM line holds the number as text.** An EDA tool can export a BOM before a part is in
PartStudio. The line is then marked, and finds its part by itself as soon as that is entered. This
is the only place where a reference is not checked by the database. It is why a number must never
change.

**What was handed out is kept.** When somebody downloads the BOM with its approved MPNs, for
example for the EMS, exactly that file is stored as `BomDownload`. The approved MPNs may be
different tomorrow.

Everything that is not on a PCB, such as a heatsink, is a normal part, connected by `ProductPart`.

## Prices

Module `domain/pricing`.

```mermaid
erDiagram
    Offer ||--|{ OfferPrice : states
    ManufacturerPart |o--o{ OfferPrice : "is offered by"
    Part |o--o{ OfferPrice : "is offered by"
    PcbRevision ||--o{ Purchase : "was bought as"
    Provider ||--o{ CachedPrice : answered
    Provider ||--o{ ProviderUsage : "was asked"
    ManufacturerPart ||--o{ CachedPrice : "costs"

    Offer {
        text supplier
        date valid_until
        text currency
        ref file "the price list, if any"
    }
    OfferPrice {
        int quantity "from so many pieces on"
        number price "for one piece"
    }
```

- An **offer** states prices for an MPN, or for a part if the EMS prices by part number. A price
  list is an offer with many of them. It is never edited. A wrong one is marked as removed and
  entered again.
- A **purchase** says what was really paid for assembled boards, so that it can be compared with
  the calculated cost.
- **Distributor prices** are a memory for a limited time (`CachedPrice`). They are the only prices
  that disappear again.
- **`ProviderUsage`** has one row for each provider and day, with the requests of that day, or for Octopart
  the parts in its answers. Compared with the quota in `Provider` it says whether the provider may be asked
  again. A month is the sum of its days.
- **`ExchangeRate`** holds how much of a currency one euro buys, as the European Central Bank publishes it.
  Old rates are not needed, because no calculated cost is stored.
- **`CostSettings`** is a single row with the default currency. Offers, purchases and distributor prices keep
  the currency they were entered in and are only converted to be shown, so another default currency changes
  nothing that is stored. Until somebody chooses one, `COST_CURRENCY` counts.

## People, approval and evidence

These tables belong to the platform and know nothing about parts.

| Module | Tables |
|---|---|
| `platform/identity` | `User`, `Role`, `RolePrivilege`, `RoleAssignment` (given by hand, or by a group of the sign-in provider), `GroupMapping`, and the security keys in the table `mfa_authenticator` of allauth |
| `platform/reviews` | `Entry` (the conversation), `EntryImage` (the images in it), `ReviewRequest` (who was asked), `Contributor` (who worked on it, and through which AI client) |
| `platform/audit` | `AuditEvent`, which also names the AI client |
| `platform/files` | `StoredFile` (checksum and size of a file in the object storage), `Picture` |
| `platform/jobs` | `JobResult`, and the queue of Procrastinate |
| `platform/connections` | `Connection` of a person with an AI client or with KiCad's panel, and what it may do; `AllowedPrivilege`; `ToolKey` (the key of a computer with KiCad); and the tokens of the OAuth library |

Everything that is approved inherits from `Reviewable`: part revisions, changes of CAD data, MPNs, uses
of MPNs and PCB revisions. So they all have the same columns: the state, a version, who created, sent and decided
it, and when. [approval.md](approval.md) explains them.

The tables of `reviews` and `audit` refer to other records by type and ID, without a foreign key.
A new kind of record needs no change there. The references cannot break, because these records are
never deleted.

## Promises that the database keeps

The rules check everything first and explain what is wrong. The database checks again, because
code has mistakes and somebody may work on the database by hand.

**Constraints** say what can never be true. The most important ones:

| Promise | Constraint |
|---|---|
| A part number exists once, whatever its capital letters | `part_kpn_once` |
| A part has one open revision at most | `part_one_open_revision` |
| Lists show the approved revision as soon as there is one | `part_shows_approved` |
| An MPN exists once per manufacturer, and once in the list of a part | `mpn_once_per_maker`, `mpn_once_per_part` |
| A symbol or footprint exists once by its name, and a part has one set of CAD data per tool | `library_item_once`, `part_cad_once` |
| A part has one open change of its CAD data at most | `cad_one_open_revision` |
| A part number stands once in a BOM | `bom_kpn_once` |
| A price belongs to an MPN or to a part, never to both | `offer_price_one_target` |
| What is decided has a date of the decision, what is open has none | one per table, `…_decided` |

**Triggers** protect history. They are in the `0002_protection.py` migrations of the modules, the one
for images in `0003_entry_images.py`. They use two functions from the migration of `platform/audit`:
`refuse_change` and `only_in_draft`.

| Protected | How |
|---|---|
| Audit log, conversation and its images, status checks, downloaded BOMs, offered prices | Can never be changed or deleted |
| Parts | Never deleted. Number, category and organisation are fixed, for a typed number from the first approval on. An approved part cannot become unapproved. |
| Part revisions and PCB revisions | Never deleted, and fixed once they are decided |
| Changes of CAD data | Never deleted, and fixed once they are decided |
| Symbols and footprints | An approved one is never deleted, and it keeps its name. |
| Values, versions of symbols and footprints, assignments, BOM lines and manufacturing files | Can only be written while their revision is a draft |
| MPNs | Never deleted. An approved one keeps its number. Its manufacturer may change, because two spellings of one company can be merged. |
| Uses of MPNs | Never deleted, and fixed once they are rejected or have ended |
| Offers and purchases | Never deleted |

If such a trigger fires, there is a mistake in the code. The API then answers that somebody else
made a change, and the log contains the text of the trigger.

## What can be deleted

| What | When |
|---|---|
| Reserved range | As long as no part has a number from it |
| Parameter | As long as no part has a value for it. Otherwise it is taken out of use. |
| Manufacturing file | While the revision is a draft |
| Symbol or footprint, and a version of it | While its change is a draft. The audit log says that it was there. |
| Key of a computer with KiCad | Always. The audit log says that it was there. |
| 3D view, package for KiCad | By scheduled jobs, which can make them again |
| PCB or part of a product | Always. The audit log says that it was there. |
| Manufacturer, spelling of a name | A manufacturer when it is merged into another, which takes over its MPNs |
| Role, group mapping | A role when nobody has it |
| Connection of an AI client or of KiCad's panel | Always, with all its tokens |
| Security key | Always, with the password or on the server. The audit log says that it was there. |
| Picture | Always, and for good, because it can show a person |
| Tag | By itself, when no product has it |
| Distributor price, expired token, finished job | By scheduled jobs |

People are never deleted, because the history names them. Their account is disabled.

## Where history is found

Three places answer different questions:

- **Revisions** say what a part or a PCB was like at a certain time, completely.
- **The audit log** says who changed what, with the old and the new value and the reason. For an
  approval it also holds the whole approved content. See [platform.md](platform.md).
- **The conversation** of a review says what people discussed, and who was asked.

The history page of an item brings them together: its revisions, each with a link to its review,
and below them everything that the audit log says about it.

## Changing the model

1. Change `models.py` and run `uv run python manage.py makemigrations`. A test fails if a
   migration is missing.
2. Once a version is in use, its migrations are never edited, only new ones are added.
3. Write every migration so that the old version could still run beside it. During an update the
   new tables exist before the old containers are gone. A column that is no longer needed goes one
   release later than the code that used it.
4. Something that must not change later needs a trigger. Copy the form of an existing
   `0002_protection.py`, and write a test that goes around the rules, as in
   `backend/tests/domain/test_parts.py`.
5. A new column of a protected table that is filled for old rows needs care: the triggers also
   refuse a migration. Give the column a default, which PostgreSQL adds without an update.
