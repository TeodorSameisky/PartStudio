# PartStudio foundation

Status: revision 44, 2026-12-25. This document says **what** PartStudio does and which rules it follows. How it is built is in the [architecture](architecture/README.md).

The proof of concept was rebuilt with the same rules. Built: parts, parameters, numbering, MPNs, symbols and footprints, products with their PCBs, approval, offers and costs, the connection to KiCad, and AI clients that read and prepare drafts. **Planned, not built:** CAD data for a second tool such as PADS (6), and library parity (5).

Background: *Web KPS Technical Specification v1.0* ("the spec"; § numbers refer to it). Where the two differ, this document applies.

## 1. Direction

PartStudio is a component library that does not depend on one EDA tool. One internal part (KPN) can carry a separate set of CAD data for each tool, such as PADS and KiCad. A company can therefore import its existing library, keep working in its current tool, and move to a new tool while PartStudio tracks how far the two libraries match.

Decided by the project owner:

- The Oracle archive is dropped, and with it the legacy workspace and the three-database design.
- Storage came first. KiCad is the first EDA tool that is connected, in version 11 or newer.
- Engineers upload symbol, footprint and 3D model together, and somebody reviews them in PartStudio. KiCad gets the parts over HTTP, the files as a package for its package manager, and both in a panel beside the schematic. From this panel a reviewer can also try a part in KiCad before they decide.
- KiCad's Design Workspace (MDW) is new and may follow once it has settled. The copy of the library in a Git repository prepares for it.
- Several EDA tools are supported per KPN.
- Hosting is a Coolify instance that deploys automatically from this repository.
- One installation serves one company. It can consist of several organisations that number their parts in different ways, for example after a merger. They share one library, and every number exists only once.
- Only administrators manage categories.
- Users sign in through Authentik or Microsoft Entra ID.
- User privileges are configurable.
- The link of a part is permanent, because schematics contain it.
- Every user can have an MCP connection limited to a subset of their own privileges.
- Everything runs on Coolify for now, with RustFS as file storage. Moving the whole system to Azure must stay possible, but is not planned.

## 2. Technology

| Part | Choice | Reason |
|---|---|---|
| Language | Python | Good fit for parsing CAD files, units and spreadsheets |
| Framework | Django, LTS releases only | Sign-in, permissions, migrations and transactions come from one maintained project |
| Database | PostgreSQL | Constraints, transactions, search, and JSON where needed |
| API | Django Ninja | Typed endpoints and an OpenAPI document, from which the app gets its types |
| Pages | React and TypeScript, served by the same container | Large tables, comparisons, and drawings in which pins and pads belong together |
| 3D views | [geometer](https://github.com/wavenumber-eng/geometer) in the worker, three.js in the browser | Reads STEP files without KiCad on the server |
| Background work | Job queue stored in PostgreSQL | No Redis to operate |
| Files | Object storage through django-storages: RustFS (S3) now, Azure Blob Storage as an option | One storage interface in the code, two tested backends |
| Sign-in | OpenID Connect (OIDC) | One implementation covers Authentik and Entra ID |
| MCP sign-in | django-oauth-toolkit 3.4 or later | Its changelog lists the OAuth features MCP requires |

The proof of concept rendered its pages on the server. Why this changed, and what else was considered, is in the [decisions](architecture/decisions/README.md).

PartStudio runs on Django 5.2 LTS (security fixes until April 2028). The next step is 6.2 LTS, planned for April 2027 and supported until April 2030.

## 3. Where data lives

Each fact has exactly one authoritative home.

| Store | Authoritative for | Never holds |
|---|---|---|
| **PostgreSQL** | Parts, parameters, manufacturers, revisions, approvals, audit, and which file belongs to what | File contents |
| **Object storage** (RustFS or Azure Blob) | Every file: symbols, footprints, 3D models, datasheets, original imports | Meaning; a file is only its content and checksum |
| **Git** | PartStudio source code. Another repository can have a *generated* copy of the approved KiCad library | Anything that exists only there |

### Why Git is not the master for CAD files

The spec (§10.5) keeps CAD files in Git. With several tools, object storage is the better master:

- Files need not be text. One mechanism handles PADS files, KiCad files and large STEP models.
- Approval happens in one place. If Git were also a master, a commit could change an approved footprint without review.
- A revision points to an exact file that cannot change.

KiCad needs symbols and footprints on the engineer's computer. PartStudio builds a package with all approved ones, and KiCad's own package manager installs it and offers its updates. Git remains useful as a *copy*: PartStudio can write the approved files into a repository, for example on GitHub, with one readable commit for what was approved. Nobody else writes there, and an empty repository is filled again at any time. The Design Workspace of KiCad could later read the library there. [kicad.md](architecture/kicad.md) explains and compares the ways.

The cost: a symbol edited in KiCad must come back through an upload, not a direct commit.

### File rules

- The object key is the SHA-256 of the content (`blobs/ab/cd/<sha256>`). Identical files are stored once and never overwritten.
- Upload the file first, then commit the database record. A crash can leave an unused file but never a record without its file.
- Every night a job checks that all files exist. A command also finds damaged and unused ones.
- Browsers never receive storage credentials. PartStudio checks permission, then passes the file on without holding it in memory. RustFS stays on the internal network, so browsers could not follow a direct link.

## 4. Data model

What is stored, with diagrams, is in [data-model.md](architecture/data-model.md).

### 4.1 CAD data of a part

A part can have CAD data for each EDA tool, separate from its electrical definition. For KiCad that is one symbol, one footprint and the value that the schematic shows. The 3D model is a part of the footprint.

- Symbol, footprint and 3D model are uploaded together on the page of the part. What the library already has, such as an 0603 footprint, is chosen instead.
- **A change of the CAD data creates no new part revision.** Adding KiCad data must not force a new approval of the electrical definition.
- **A new part is approved together with its CAD data**, by one person in one step. Later changes of the CAD data have a review of their own.
- PartStudio compares the pins of the symbol with the pads of the footprint. A pin without a pad has to be corrected before the review. A pad without a pin is a note for the reviewer.
- A different physical package still means a different KPN, so every approved MPN fits. Several footprints for the *same* package, such as dense and hand-solder, are not possible yet.
- KiCad gets only approved parts with approved CAD data. The one exception is a part in review that somebody tries from KiCad's panel. The schematic marks it as not approved.

### 4.2 The library of symbols and footprints

Hundreds of resistors use one 0603 footprint. Symbols and footprints are therefore separate, shared records with versions, not copies inside each part. All organisations share them.

| Table | Key content |
|---|---|
| `library_item` | tool, kind, name; unique together, and fixed after the first approval |
| `item_version` | file, facts extracted from it (pins, pads, sizes), a fingerprint of what it says |
| `cad_revision` | a change for one part or of the library: reason and state; immutable once decided |
| `assignment` | part, symbol, footprint and value |
| `stored_file` | SHA-256 (unique), size, media type |

- **A new version is approved once and is then valid for every part that uses it.** The upload says how many parts that are and asks first. The review compares the pins of all of them again.
- **Uploading the same thing again changes nothing**, whichever version of KiCad has saved it.
- **The review needs no KiCad.** PartStudio shows the drawings of symbol and footprint, the 3D view, and what is different from the version before. Pointing at a pin marks its pad, and the other way round.
- **Findings by the [KiCad Library Convention](https://klc.kicad.org) are advice.** They mark the pins that they are about and stop nobody. Rules that do not fit the company can be turned off.
- What belongs to a part and not to a drawing, such as an MPN, is taken out of the file. The reviewer sees it.
- Files of a newer KiCad than the company uses are refused, because the others could not open them.

### 4.3 Part data

| Table | Key content |
|---|---|
| `organisation` | name, pattern for new numbers, whether existing numbers can be entered |
| `category` | four-digit code (fixed), name; the same for all organisations |
| `number_reservation` | organisation, range of numbers kept for existing parts, reason, closed or open |
| `part` | KPN (unique, never reused), organisation and category (fixed), current approved revision |
| `part_revision` | description, notes, state, reason for the change; immutable once approved |
| `parameter` | belongs to a category: name, kind (number, choice, text), unit, choices, required, position |
| `parameter_value` | value in one part revision, as entered and as a number in the base unit |
| `manufacturer`, `manufacturer_name` | main name and every known spelling |
| `manufacturer_part` | exact MPN, unique per manufacturer; description, datasheet link, RoHS, custom made, current status |
| `status_record` | each status check: status, last order date, source, who; cannot be changed |
| `mpn_use` | KPN to MPN, approval, restriction |
| `offer`, `offer_price`, `purchase` | offers and price lists; price per quantity for an MPN or KPN; price paid for assembled boards |
| `cost_settings`, `exchange_rate` | the default currency; exchange rates of the European Central Bank |
| `provider`, `provider_usage`, `cached_price` | cache time and quota per distributor; how much it was asked on each day; prices, deleted when they expire |
| `product`, `tag` | product name, any number of tags |
| `pcb` | name, repository address; can be used by several products |
| `pcb_revision`, `pcb_file` | tag or commit, BOM file, manufacturing files; immutable once released |
| `bom_line` | KPN as text, quantity, references |
| `product_pcb` | the PCBs in a product, and how many of each |
| `product_part` | parts in a product that are not on a PCB, and how many of each |
| `entry`, `entry_image`, `review_request`, `contributor` | conversation and steps of every approval, with the images in it; who was asked; who worked on it |
| `audit_event` | who, what, when, why, old and new; append-only |

The KPN holds the *requirement* (at least 50 V); the manufacturer part holds the *actual* value (63 V).

### 4.4 Part numbers

Every part has one number, the KPN. It exists once in PartStudio, never changes and is never given to another part. BOMs, price lists and EDA tools find a part by its number alone. So a number is refused if KiCad could not tell it from another one, such as `C1/25` and `C1:25`.

**Organisations.** Each organisation numbers its parts in its own way. Everything else is common: categories, MPNs, people, rights and approvals. A part shows its organisation, and lists can be filtered by it. While there is only one organisation, it is not shown.

- An organisation can have a **pattern** for new numbers, such as `{category}-###`. That gives `1102-001`, and after 999 the number grows to four digits: `1102-1000`. PartStudio then issues the numbers.
- An organisation can take **existing numbers**, in any form, for example `R0603-10K-1`. People enter them by hand.
- With both, the form offers a field for an existing number to people with the privilege for it. With neither, the organisation accepts no new parts.

**Reserved numbers.** Existing numbers that look like issued ones need a reserved range, because PartStudio could otherwise issue them to another part.

- New parts skip reserved numbers. An existing number that looks like an issued one can only be entered if it lies in an open range.
- When all existing parts are entered, the range is closed. Its unused numbers stay blocked.
- A range cannot be reserved if a number in it is already in use, so reserve ranges **before** creating new parts.

**When a number is final.** An issued number is final at once. A number that somebody typed can be corrected, with the organisation and the category, until the first approval of the part. The review shows all three for that reason. A part that was approved in the wrong category is replaced by a new one.

**The link.** The page of a part has the address `/parts/<number>`, which never changes. KiCad gets it as the datasheet of the part, so the key `D` opens the page from the schematic. "Copy link" on the page gives it for other uses, as soon as the number is final.

### 4.5 Manufacturer parts and prices

Two questions stay separate. The **MPN status** (can we still buy it?) exists once and shows on every KPN using the MPN. The **approval** (may we use it for this part?) belongs to one KPN.

- Status values: unknown, preliminary, active, not recommended for new designs, last time buy, obsolete. People set them by hand, with a source. A change counts at once and creates no part revision.
- An MPN is approved on its own. It can be proposed for a KPN before that, but the KPN can only be approved with approved MPNs (section 4.9).
- Each manufacturer exists once, with every spelling that means it. Capitals, accents, punctuation and company forms such as Inc. or GmbH make no difference. If a new name only looks similar, for example Vishay Dale or TI, PartStudio offers the known manufacturer and a person decides.
- Duplicates can be merged by someone who approves MPNs, with a reason. Their MPNs and spellings move. If both have the same MPN, the merge is refused.
- A distributor's other name for a manufacturer can be saved as a spelling from the MPN page.
- The Sustaining page lists parts with a discontinued MPN, and imports price lists. Parts with no active approved MPN left come first.
- A status check is due after a year.
- RoHS is one of: unknown, compliant, compliant with exemption, not compliant. People set it by hand, with a reason, and it shows on every KPN using the MPN.
- An MPN can be marked as custom made: a manufacturer makes it to our specification, for example magnetics. Distributors are not asked for its prices, so costs use offers only. BOM health still counts it as a single source, and names it as custom made.
- SiliconExpert is planned as a later source of part data such as status and RoHS. Values from it must stay distinguishable from values people entered, and a difference should be shown, not silently overwritten. What may be stored, and for how long, depends on the contract.
- Distributors supply **prices only**. Prices sit in a temporary cache, are deleted when they expire, and never become part of an MPN, its history or an export.
- An administrator turns each distributor on and sets its cache time. It starts with 24 hours for DigiKey and Octopart, and 0 for Farnell and Mouser.
- Each distributor has a **quota**, which an administrator sets: requests per day, or for Octopart the parts in its answers per month. It starts with 1,000 for DigiKey, Farnell and Mouser, and with none for Octopart. When it is used up, the distributor is not asked again until the next day or month. Prices that are kept stay visible, and the MPN page says why there are no newer ones.
- *Administration → Price providers* shows how much of the quota is used, and the usage of the last 30 days or 12 months. PartStudio knows only what it asked itself, not what other programs ask with the same key.
- The MPN page gets missing prices by itself after it opens. The refresh icon asks every provider again.
- BOM costs use only prices that are kept. With 0 hours the MPN page asks again on every visit.
- An answer counts only if the MPN is the same. If several manufacturers use the number and none has the right name, no price is shown. If there is one manufacturer with another name, its name is shown beside the price.
- Access keys are settings of the server. They are never stored in the database, shown or logged.

### 4.6 Parameters and parametric search

Each category defines its own parameters, for example resistance, tolerance and package. Categories and parameters belong to the library as a whole, so only administrators change them. Every part revision has its own values, so a change of a value goes through approval and appears in the history.

- Numbers accept the usual spellings: `4k7`, `4.7 kΩ` and `4700` are the same value. Unclear input such as `1,000` is refused.
- The prefixes p to T work with Ω, F, H, V, A, W, Hz, s and J. Other units such as % and mm take plain numbers.
- The pencil on a part page opens one edit page with the approved content. A new revision starts only when the change is saved, with its reason, as a draft or sent for approval directly. Each changed field shows the approved value. A part waiting for approval cannot be edited until it is taken back.
- A required parameter must be filled in before a part can be sent for approval. A draft may be incomplete.
- Once a part has a value, the parameter's kind and unit are fixed. A parameter in use cannot be deleted, only taken out of use.
- Choosing a category on the Parts page shows a filter and a sortable column for each parameter. Number filters take a value (`4k7`), a range (`1k..10k`) or a limit (`<=1`).
- The text search finds a part if every word is part of its number, its description or one of its MPNs.
- The search uses the approved revision. Parts without one are found by their latest revision.

### 4.7 History

KPNs, MPNs, products and PCBs have a history, one click from their page. It shows what changed (old and new value), when, who did it and why. Everyone who can open the page can read it. It comes from the audit events, which cannot be changed or deleted.

The audit log shows the events of everything. Only real changes are shown: starting or first approving a revision copies its content, so the entry stays short, although the content is recorded. Entries are grouped by day and link to their item. The log can be filtered by person, area and date, and searched for words in the item, action, change and reason. The database writes the searchable text of an entry once, when the entry is added, so a search stays fast in a large log.

- The page of a KPN shows its current revision only. All revisions, with their conversations, are on its history page.
- The history of a KPN includes its revisions, its CAD data, its MPNs, and status checks of an MPN while it was listed.
- The page of a symbol or footprint lists its versions, each with its review, and the parts that use it.
- The history of an MPN includes its use for parts and changes to its manufacturer's name.
- A reason is required to start a new revision, to return or discard anything, to change MPN or manufacturer details, and to reject or remove an MPN. A status check requires its source and no other reason. It is part of editing the MPN: entering a source records a check, even if the status stays the same. A reason is optional for a proposal or an approval.

### 4.8 Products, PCBs and where used

Products are organised with **tags** only, such as `Servo X`, `HV` or `20 A`. There are no families: a range of drives is a tag like any other. The product list filters by any combination of tags, and tags that no product uses disappear from it.

- Each product has a **lifecycle**: in development, active, not recommended for new designs, last time buy, or discontinued. People set it, with a reason, and it is in the history. It is separate from the status of MPNs and changes nothing else by itself.
- Products and PCBs can have a **picture**. It is shown whole, on their page and small in the list. Like user pictures it is saved anew (at most 1200 px, without hidden data), kept in the database, and deleted when it is replaced or removed.
- Each **PCB** has its own repository, revisions, manufacturing files and BOM. Products link to the PCB, not to a revision, so one PCB can serve several products.
- A PCB revision starts as a draft. Releasing it needs a BOM and the privilege `product.release`, and nobody releases a revision they worked on; after that nothing in it can change.
- A product always has the **current revision** of its PCBs: the newest release, or the latest draft if the PCB was never released. Its cost, health and parts follow a new release by themselves.
- A product can also contain **parts that are not on a PCB**, such as a heatsink or an enclosure. They are normal parts with a KPN, MPNs, offers and approval, and need no CAD data. They count in the cost, health, parts list and where used of the product.
- A BOM is a CSV file with KPN, quantity and references. Rows marked as not fitted are left out. A file with problems is refused with a list of rows.
- BOM lines keep the KPN as text. A line whose KPN is not in PartStudio yet is marked, and connects by itself once that part is entered.
- The EDA tool only knows the **KPN**, so symbols and exported BOMs need no MPN. PartStudio adds the **approved MPNs** (the AVL) to every line. The PCB revision page shows them, and marks parts without one.
- PartStudio **keeps every downloaded enhanced BOM**: the exact file, who downloaded it and when. It is listed on the PCB revision and cannot be changed or deleted, so it stays clear which MPNs the EMS received.
- The **enhanced BOM** is an Excel file, for example for the EMS. Each BOM line is one row with its MPNs side by side, so no quantity appears twice. Restrictions and obsolete MPNs are named in the note, obsolete ones come last, and the order says nothing else. The approved MPNs are those at the time of the download, which the file names; the uploaded BOM itself never changes. It needs `product.download` and `part.view`.
- **Where used** on a KPN searches every BOM. It starts with what is current: drafts and the newest release of each PCB, with every product that has this PCB and the quantity per product. Two switches add what is hidden: revisions that a newer release has replaced, and discontinued products together with PCBs that only they have. The page says how many there are, so nothing is hidden without a word.

### 4.9 Approval

**Nothing is deleted, but it can be put away.**

- A part can be marked as **do not use**, with a reason and optionally the KPN that replaces it. Anyone who may edit parts can do this without an approval, and undo it. The BOM pages, BOM health and the enhanced BOM then warn about it, it is no longer offered for products, and it stays in every BOM that has it. The replacing part must be approved and usable itself.
- An **MPN** that was never approved can be **discarded** with a reason. It disappears from lists and searches, and can be restored. An MPN that is proposed for a part has to be removed there first. An approved MPN gets the status obsolete or is removed from its parts instead.
- A **PCB revision** that was never released can be discarded with a reason. Its name can then be used again. This is refused if a product would lose the only revision of its PCB.
- An open **part revision** can be discarded with a reason. A part that was never approved then disappears from lists and searches. Its number stays taken: the whole number, or the status *Discarded*, still finds the part, and editing it begins a new draft.

**The review**

Part revisions, changes of CAD data, MPNs, the use of an MPN in a part, and PCB revisions share one process: **draft**, **in review**, then **approved** (*released* for PCBs). What is given up is **discarded**, and an MPN that a part may not use is **rejected**.

- **Sending** is one step. The author may name a person and add a message. Otherwise it waits for everyone who can approve it.
- **One review page** shows the changes, the conversation and one text box with *Approve* (or *Release*), *Return* and *Comment*. Unchanged values are folded away. A part revision is compared with the approved one before it, and a PCB revision with the last release (BOM lines grouped into added, changed and deleted).
- **Before a release** the page counts the BOM lines with a problem, such as an unknown number or no approved MPN, and links to them. They are a warning and do not block the release, because a prototype may need it.
- **A changed part** also shows the MPNs it already uses, because they stay approved. The reviewer checks that they still fit the new values.
- **A new part with CAD data** shows both on one page. Whoever decides must be allowed to approve both.
- **An answer completes the request.** For a person without the right to approve, that is a comment. After a return, a new version asks the same people again.
- While something is in review it cannot be edited. The author can take it back to draft.
- Being asked is a request, not a lock: anyone with the right can still decide.
- Nobody approves their own work unless a setting allows it. This covers everyone who edited a part revision or an unapproved MPN, who uploaded or chose CAD data, who changed a PCB revision, its BOM or its files, and who proposed an MPN for a part.
- Returning needs a reason. Comments cannot be changed or deleted, and end when the decision is made. They stay readable.
- **What people write can contain images**, such as a screenshot of a layout or a photo from the lab. They are pasted into the text, dropped on it or chosen, up to 10 at once with 30 MB each. A screenshot keeps every pixel, and a click opens it in full size. A comment can be an image without a word. Images stay as long as the comment, so they cannot be removed after sending.
- The **Reviews** page lists what the user should decide, requests to them first, then what was sent to someone else but they could decide too, and their own open work. There are no e-mails yet.

**MPNs are approved twice, for different questions.**

1. *Is this MPN correct and acceptable?* The MPN itself is approved on its own, from its own page. Then its manufacturer and MPN are fixed. Its status, RoHS value and other details can still be updated without an approval, with a reason in the history.
2. *May this part use it?* A new part, or a revision in review, is approved together with its new MPNs, which needs the right to approve both. An MPN added to an approved part without a revision in review is decided separately, so the part needs no new revision.

**Both are prepared in one go.** An engineer can add an MPN to a part while the MPN is still a draft or in review, and can create it from there. Sending the part also sends the MPNs that are still drafts. But the first question has to be answered first: nobody can approve the part before its MPNs are approved. The review names the MPN that is missing and leads to it, and until then the part is not among the things that an approver has to do.

Adding or withdrawing an MPN during a review changes the version, so nobody approves a list they did not see.

### 4.10 Offers and BOM cost

Prices come from three places, and each is kept where it belongs:

| Source | Kept |
|---|---|
| Offer from a manufacturer or distributor for an MPN | Stored, with supplier, date, validity and price per quantity |
| EMS price or price list, by MPN or by KPN | Stored on the MPN if the row names one, otherwise on the KPN |
| Distributor price by API | Only in the temporary cache |

- Offers are never edited. A newer offer from the same supplier and source replaces the earlier one, which stays visible. A mistake can be removed with a reason.
- An offer is entered and shown on the page of its MPN or KPN. A price list is imported on the Sustaining page, because it covers many parts. It is a CSV file. Unclear prices refuse the whole file; rows for unknown parts are listed on the page of the price list.
- The **BOM cost** of a PCB revision or product uses the cheapest price per line for the wanted quantity, from the KPN itself and its approved MPNs. Buying more counts if it is cheaper overall. An expired offer is used only if nothing else exists, and is marked.
- The price really paid to the EMS for assembled boards is stored per released PCB revision, with order date and quantity. The cost page shows it beside the calculated parts cost. The difference covers the bare PCB, assembly, testing and margin.
- The same part on several PCBs of a product is bought together.
- The cost is calculated each time and not stored, because distributor prices may not be.
- The **default currency** is a setting under *Administration → Currency*, for the whole installation. All costs are shown in it. Offers, purchases and distributor prices keep their own currency and are converted with the newest rate, so another default currency changes nothing that was entered.
- **Exchange rates** come from the European Central Bank through the [Frankfurter API](https://frankfurter.dev/), so nobody enters them. The worker asks every six hours and sends only currency codes. If the service cannot be reached, the last rates stay in use with their date shown. `EXCHANGE_RATES_URL` can point to your own copy or turn this off.
- Prices are confidential: `cost.view` shows them, `cost.edit` enters them. The audit log names an offer but not its prices.

### 4.11 BOM health

A PCB revision and a product show the risks in their parts, worst first:

| Check | Problem | Warning |
|---|---|---|
| Part number | missing, unknown or not approved | |
| Approved MPN | none | |
| Availability | every approved MPN is obsolete or being discontinued | some of them are |
| Second source | | only one usable MPN, or all from one manufacturer |
| RoHS | an approved MPN is not compliant | unknown, or compliant only with an exemption |
| Status check | | due |

Any approved MPN may be fitted, so RoHS looks at all of them. A part without an approved MPN is counted as not checked, not as good.

### 4.12 Rules the database enforces

- KPN and file checksum are unique. Capital letters make no difference for a KPN.
- The number, category and organisation of a part cannot change once they are final (trigger).
- Approved revisions cannot be updated or deleted (trigger).
- Comments, the images in them and the audit log cannot be updated or deleted (trigger).
- Parameter values can only change while their revision is a draft (trigger).
- A released PCB revision, its BOM lines and its files cannot be changed or deleted (trigger).
- Issuing a number locks the organisation, so simultaneous requests cannot get the same number.
- A part has at most one set of CAD data per tool, and one open change of it.
- A symbol or footprint exists once by its name, and an approved name or version cannot be changed (trigger).

### 4.13 Finding things

- **One search**, opened from the sidebar, finds parts, MPNs, symbols, footprints, products and PCBs. It shows only what the user may see. An MPN also leads to the parts that may use it. An exact name, or the only match, comes first, so that Enter opens it.
- PartStudio opens with the **reviews** that wait for the user. People without any privilege see their account instead.
- **Sustaining** lists parts without an approved MPN and parts with discontinued MPNs, each with the products that need them. Discontinued products do not count.
- The BOM of a PCB revision can be reduced to the lines with one kind of problem, such as an unknown number or only obsolete MPNs.
- Deleting something asks first, or needs a reason.

### 4.14 Problems and new features

- **Report an issue**, at the bottom of the navigation, is about PartStudio itself, not about parts. It opens the form for a problem or a new feature in the public repository on GitHub.
- PartStudio fills in the commit that runs and the browser. The person writes everything else. Nothing about the page, the parts or the company goes along, because everybody on the internet can read an issue.

## 5. Library parity (planned)

Parity answers: *is this part ready in the new tool, and is it the same part?* It needs a second tool in PartStudio. For KiCad, pins, pads and sizes are read already.

| Level | Question | How |
|---|---|---|
| 1. Presence | Does each tool have a symbol, footprint and model? | Automatic |
| 2. Structure | Same pins, pin names and pads? Does every symbol pin reach the same pad? | Automatic, from extracted facts |
| 3. Geometry | Are pad positions and sizes equal within a tolerance? | Automatic, tolerance per category |
| 4. Verified | Has an engineer confirmed it? | Manual sign-off |

Results are `MISSING`, `UNCHECKED`, `MISMATCH`, `MATCH`, `VERIFIED` or `STALE`.

- **Items are compared once.** A verified pair of 0603 footprints counts for every resistor using it. Only the pin map and assignment are checked per part.
- **A result belongs to two exact revisions.** If either side changes, it becomes `STALE`.
- **`MATCH` is not approval.** Automatic checks can find differences but cannot prove a footprint is right.
- **Intentional differences** can be accepted with a reason.

The migration dashboard then shows, per category, how many parts are ready in the target tool and which shared footprints block the most parts.

## 6. EDA connections

What is special about a tool stays in a module of its own: how its files are read and checked, and how it gets the parts. [eda-integration.md](architecture/eda-integration.md) describes the parts that all tools share, and what another tool needs.

| Tool | State | How it gets the parts |
|---|---|---|
| KiCad 11 or newer | Built | An HTTP library for the data, a package for symbols and footprints, and the Remote Symbols panel with one click for a complete part. Explained in [kicad.md](architecture/kicad.md) |
| PADS | Open | Perhaps a Databook-style connection with read-only PostgreSQL views. Must be confirmed with your PADS version and flow |

**What an engineer gets in KiCad:** every approved part with its number, value, parameters, symbol, footprint and 3D model, and its page in PartStudio as the datasheet. No MPN gets into the schematic, because purchasing chooses among the approved ones.

- The access belongs to a person and ends with them. Each computer has a key of its own, which can only read the library.
- KiCad pauses when its user has not signed in to PartStudio for 30 days (a setting), for the same reason as AI clients do.
- Parts marked *do not use* stay in KiCad with a warning, so that old designs keep their data.
- Nothing can be changed in PartStudio from KiCad. Whoever has tried a part there decides about it in the browser.
- If PartStudio cannot be reached, only the list of parts is missing. Schematics, boards and the installed symbols and footprints stay as they are.

Importing the existing PADS library needs its text (ASCII) export. Binary PADS files can be stored but should not be expected to be readable.

PartStudio does not convert PADS geometry to KiCad. KiCad 10 imports PADS *designs*. According to its source code it also reads symbols from a PADS Logic schematic saved as text, but no exported library, so conversion needs its own test.

## 7. Users, privileges and MCP

### 7.1 Sign-in

Authentik or Entra ID proves *who* the user is. PartStudio decides *what* they may do.

- Users are matched by the provider's issuer and subject ID, never by email address.
- Provider groups can be mapped to PartStudio roles.
- A new user has no privileges until a role or group mapping grants them.
- One local emergency administrator exists for when the provider is unavailable. It can have security keys, such as a YubiKey. From the first one on, signing in needs the password and a key.

### 7.2 Pictures

Pages show people as a round picture. The name appears on hover or tap and is read by screen readers. Without an upload it shows their initials on a colour that stays the same.

- Users upload a JPEG, PNG or WebP under *Account* (behind their picture in the sidebar) and drag and zoom it until the circle shows the right part. Administrators can remove a picture but not choose one for others.
- The upload itself is not kept. The chosen part is saved as a 256 px square in WebP format without location or camera data.
- Pictures are in the database, not in file storage, because stored files are never deleted. Removing or replacing a picture deletes the old one. Only signed-in users can see pictures.

### 7.3 Roles

Privileges are a fixed list in the code, because each one guards a specific action. **Roles are configurable**: administrators combine privileges into roles and assign any number of roles to a user.

| Area | Privileges |
|---|---|
| Parts | `part.view`, `part.draft`, `part.submit`, `part.approve`, and `import.run` to enter existing numbers |
| Approved manufacturers | `source.draft`, `source.approve` |
| CAD data | `cad.edit`, `cad.approve`, and `cad.download` to use the library in an EDA tool |
| Products and PCBs | `product.view`, `product.download`, `product.edit`, `product.release` |
| Costs | `cost.view`, `cost.edit` |
| Administration | `kpn.manage` (organisations and numbers), `category.manage`, `price.manage`, `user.manage`, `audit.view` |

Privileges for parity and export are added together with these functions.

Starting roles: Viewer, Engineer, Librarian, Approver, Administrator. Of these only the Administrator manages categories. Which role has which privilege is listed in [platform.md](architecture/platform.md#people-and-privileges). Whether people may approve their own work is a setting, off by default.

- An organisation that issues no numbers needs somebody to type one for every part. There, everybody who prepares parts may do it. Where PartStudio issues the numbers, entering an existing one needs `import.run`.

### 7.4 MCP connections

Each user can connect AI clients to PartStudio. For each connection they choose which of their privileges it receives. An action is allowed only if all three agree:

```text
allowed = the user's current privileges
          AND what the user granted this connection
          AND what administrators allow for MCP at all
```

- This is evaluated on **every call**. If a user loses a role or is disabled in PartStudio, their connections lose it immediately.
- A connection **pauses** when its user has not signed in to PartStudio for 7 days (a setting). Only a sign-in shows that Authentik or Entra ID still accepts the person, and brings their current groups. After the next sign-in it continues.
- A client can **read** with `part.view`, `product.view` and `cost.view`, and **prepare** with `part.draft`, `source.draft`, `cad.edit` and `product.edit`. At the start only reading parts and products is allowed. Administrators must allow the rest first: costs, because everything a client reads is sent to the company behind it, and preparing, because a company should decide that.
- **An AI client prepares, people decide.** What it writes is a draft that its user checks and sends for approval. Sending, approving, releasing, discarding, commenting, parity verification, and user or role administration are never available through MCP. Otherwise an AI client could approve its own proposal under the user's name.
- Whatever would count at once is not available either: the status of an approved MPN, offers and price lists, the mark "do not use", and products.
- Three things do not wait for their user. A new manufacturer or PCB exists as soon as its first draft does, so the client has to ask its user first. And an MPN proposed for an *approved* part waits for the approvers at once, because such a proposal has no draft. If the MPN itself is a draft, its user has to send it.
- The audit log records connecting, changing and disconnecting, and for each change also the client: "Teo via Claude", not just "Teo". A review names the clients that prepared it.
- A user can have at most 100 open drafts of a kind that clients prepared. Nobody checks more than that, and a client that goes astray must not use up part numbers.
- Users can see, limit and revoke their connections. Administrators can revoke any of them.
- Tools have typed inputs and size limits. There is no free SQL or file-system access.

The main tool, `parts_in_products`, answers questions such as "all connectors in our products, with quantities, prices and datasheets" in one table. It adds up all PCBs of each product, and it says what it cannot know: BOM lines without a known part number, products without a BOM, and boards that are not released. Discontinued products are left out unless they are asked for, and the answer names them.

| Question | Tools |
|---|---|
| Anything by its name | `search_everything` |
| Parts and MPNs | `list_categories`, `search_parts`, `get_part`, `search_mpns` (also by status, RoHS and custom made) |
| Symbols and footprints | `search_library`, `get_library_item` (with pins or pads, to compare them with a datasheet) |
| Products and PCBs | `list_products`, `list_pcbs` (with repository and revisions), `get_pcb_revision`, `get_bom`, `check_bom_file`, `where_is_used`, `compare_pcb_revisions` |
| Sustaining | `parts_at_risk` (with the products that need them, and parts without an approved MPN), `check_bom_health` |
| Costs | `bom_cost`, with what was last paid for the boards; `fetch_distributor_prices` asks the distributors now |
| Reviews | `my_reviews` lists what waits and what it would change, never comments. Answering is only possible in PartStudio |

| Preparing | Tools |
|---|---|
| Parts | `create_part`, `change_part` |
| MPNs | `create_mpn`, `change_mpn` (only drafts), `propose_mpn` |
| CAD data of a part | `choose_cad_data` from the library, `upload_cad_data` with the text of KiCad's files |
| PCB revisions | `start_pcb_revision`, `change_pcb_revision`, both with the BOM |

With `cost.view`, a client also receives the distributor prices that PartStudio keeps. The history is not available, because it would send names and comments to the company behind the client. 3D models and manufacturing files are uploaded on the pages, because an AI model cannot hand over such files.

**Technically:** PartStudio is its own OAuth server for MCP. The user signs in through Authentik or Entra ID, then PartStudio shows the privilege selection and issues a token valid only for its MCP endpoint. Authentik and Entra tokens are not accepted there. The privilege selection then works the same with either provider, and it does not depend on how each one supports MCP clients.

- The endpoint is `/mcp`. It serves MCP version 2026-07-28, which has no sessions, and the earlier versions from 2025-03-26 on.
- Clients introduce themselves by the address of a public description (the consent page then names that website as publisher) or by registering. Registering gives access to nothing, is limited per address, and unused clients are deleted after 30 days.
- Codes only go to `https` addresses or to an app on the user's own computer, and need PKCE.
- Access tokens last one hour. Refresh tokens last 30 days and work once; using a copy ends the sign-in. The database stores only checksums of both.

### 7.5 Tables

| Table | Key content |
|---|---|
| `user`, `social_account` | profile, active flag; provider + subject (unique) |
| `role`, `role_privilege`, `role_assignment` | configurable roles and their assignment, by hand or by a group |
| `group_mapping` | provider group to role |
| `connection` | user, client, last used; deleted when disconnected, the audit log keeps the record. KiCad's panel is a client too |
| `tool_key` | a computer with KiCad: user, name, checksum of its key, when and by which program it was used last |
| `connection_privilege` | the subset granted to that connection |
| `allowed_privilege` | privileges administrators allow for MCP |

All checks happen in the rules of each module, so the app, KiCad and AI clients cannot be treated differently.

## 8. Hosting: Coolify now, Azure possible

| Service | Runs as |
|---|---|
| `web` | Django container built from this repository, with the app for the browser inside |
| `migrate` | Same image; runs once per deployment, before the others start |
| `worker` | Same image; 3D views, the package for KiCad and the Git copy, exchange rates, expired prices, the nightly check of the files |
| PostgreSQL | Coolify-managed database, separate from the application |
| File storage | RustFS on Coolify, from `compose.storage.yaml` |

- **Deployment:** what is pushed to `main` goes live by itself, but only after all tests passed. The CI then tells Coolify to deploy.
- **Migrations:** run as one explicit step before the new version starts, never from each container.
- **RustFS version:** pin 1.1.0 or later, not `latest`. Two high-severity access-control advisories affect 1.0.7 and earlier. The project publishes advisories often, so check them when updating.
- **RustFS access:** ports 9000 and 9001 stay on the internal network, because PartStudio is the only client. `compose.storage.yaml` replaces the default login and makes a key limited to the one bucket.
- **RustFS volumes:** the container runs as user 10001. A named volume belongs to that user by itself; a folder of the server would have to be given to it.
- **Portability:** Azure Blob Storage does not speak the S3 protocol. The code therefore uses one small storage interface (save, open, exists, delete, list) and nothing specific to either provider.
- **Tested on both from milestone 1:** the same storage tests run against RustFS and against Azurite, Microsoft's local emulator. Azurite differs from real Azure in places, so one test against a real account is needed before launch.
- **Moving to Azure:** copy the files, check every checksum, then change the settings. Database records stay the same, because they store the file's checksum and not a provider address.
- **Azure settings:** enable versioning and soft delete, which are off by default. Do not enable hierarchical namespace, because versioning is unavailable with it.
- **Azure credentials:** use a managed identity if PartStudio itself runs in Azure. From Coolify, use a separate identity limited to one container.
- **Backups:** database, files and application share one server, so both backups must leave it. Coolify can schedule PostgreSQL dumps to an external S3 provider (not RustFS on the same server, and not Azure Blob Storage, which is not S3). RustFS files need their own scheduled copy to an external location.
- **Restore order:** files first, then database, then the integrity check. Test a restore before entering real data.
- **Secrets:** only in Coolify, never in this repository.

### Keeping Azure open

| Now | Possible Azure equivalent |
|---|---|
| Containers on Coolify | Azure Container Apps |
| PostgreSQL on Coolify | Azure Database for PostgreSQL |
| RustFS | Azure Blob Storage |
| Authentik | Entra ID |
| Secrets in Coolify | Azure Key Vault |

Four rules keep this possible at little cost:

1. All settings come from environment variables. No code refers to Coolify or Azure.
2. Containers keep no data. Everything lives in PostgreSQL or object storage.
3. PostgreSQL extensions are avoided unless Azure's managed service also offers them. The only one in use is `pg_trgm` for the search, which [it does](https://learn.microsoft.com/azure/postgresql/extensions/concepts-extensions-versions).
4. Changing the sign-in provider needs a reviewed step that links existing users to their new identity, because the subject IDs differ. Email alone must not link accounts.

Nothing Azure-specific is built beyond the tested storage backend until a move is decided.

## 9. Milestones

Milestones 1, 2, 3 and 6 are built, 2 and 6 with KiCad and without PADS. What was not tried yet is listed in section 11.

| # | Result | Done when |
|---|---|---|
| 1 | **Running skeleton** | A push deploys to Coolify; Authentik sign-in and configurable roles work; a file is stored in and read from RustFS, and the same tests pass on Azurite; a backup has been restored |
| 2 | **Storage core** | A part with a PADS and a KiCad CAD set can be created, revised and approved; approved data cannot be changed; identical files are stored once; the integrity check finds a deleted file |
| 3 | **MCP connection** | A user connects an AI client with a chosen subset; removing the user's role blocks the next call; what a client prepares is a draft with its name; approval is impossible |
| 4 | **Library import** | A real sample library imports with a preview, and problem rows are listed, not guessed |
| 5 | **Parity** | Levels 1 and 2 work on imported data, then geometry and sign-off |
| 6 | **First EDA connection** | An engineer places a part from the current tool |
| 7 | **Second EDA connection** | The same KPN can be placed in the new tool |

Assembly variants of one PCB, supplier offers beyond prices, change notices and webhooks come later.

## 10. Still needed

| Question | Needed before |
|---|---|
| Which organisations are there, and what do their numbers look like? | Their parts are entered |
| Who creates the access keys for DigiKey, Mouser, Farnell and Octopart? | Prices are used in BOM costs |
| Which SiliconExpert data does the contract cover, and may it be stored? | SiliconExpert is connected |
| Which external location receives the backups? | Real data is entered |
| May AI clients also read costs and prepare drafts, and who may let them? | An administrator allows it |
| Which Git repository gets the copy of the library, and who creates its token? | The Git copy is used |
| Where are the present symbols and footprints, and which parts use them? | They are brought into the library |
| Which PADS product and version, and can you supply a small ASCII library export? | Milestone 4 |

## 11. Evidence and open checks

- [Django release schedule](https://www.djangoproject.com/weblog/2026/aug/10/annual-release-cycle/)
- Coolify: [deploy on push](https://coolify.io/docs/applications/sources/github/auto-deploy), [database backups](https://coolify.io/docs/databases/backups)
- RustFS: [project](https://github.com/rustfs/rustfs), [releases](https://github.com/rustfs/rustfs/releases), [security advisories](https://github.com/rustfs/rustfs/security/advisories). Only the first of six advisory pages was read.
- Azure: [S3 to Blob migration](https://learn.microsoft.com/azure/storage-mover/on-premises-s3-compatible-migration), [Azurite](https://learn.microsoft.com/azure/storage/common/storage-use-azurite), [versioning and soft delete](https://learn.microsoft.com/azure/storage/blobs/soft-delete-vs-versioning-options), [django-storages Azure backend](https://django-storages.readthedocs.io/en/latest/backends/azure.html)
- MCP: [authorization rules](https://modelcontextprotocol.io/specification/latest/basic/authorization), [django-oauth-toolkit changelog](https://django-oauth-toolkit.readthedocs.io/en/3.4.0/changelog.html)
- MCP sign-in and all tools are tested with the official MCP client for Python, in the current and an earlier protocol version. Claude Code was connected to the proof of concept on 2026-12-22 and answered questions with the tools. The tools that prepare drafts were tried on 2026-12-26 with the official client, from the sign-in to the approval by a second person. On the same day an AI model used them on its own, in Claude Code with a real server: it prepared a part and an MPN, and named what it found unclear in the descriptions, which was then corrected.
- KiCad: the sources, and what was tried with KiCad 11, are in [kicad.md](architecture/kicad.md#what-was-tried). Also [KiCad PADS import](https://dev-docs.kicad.org/en/import-formats/pads/index.html)
- Not confirmed: how Databook connects to PostgreSQL, what a PADS library export contains, and how Coolify runs a pre-deployment step. Apart from those about KiCad, these sources were read as search summaries.
- Tried on a real server on 2026-12-26: the deployment with Coolify 4.7, the storage, and the sign-in with Authentik 2025.10. **Open:** the sign-in with Entra ID, and restoring a backup.
- Not tested yet with KiCad: a real repository on GitHub, a slow network, and other systems than Windows.
