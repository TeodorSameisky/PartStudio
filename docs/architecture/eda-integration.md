# CAD data and EDA tools

How a part gets its symbol, footprint and 3D model, who approves them, and how they reach the EDA tool.
KiCad is connected. What is special about it is in [kicad.md](kicad.md). PADS is still open, see
[What is still open](#what-is-still-open).

## The way of a part

```mermaid
flowchart LR
    engineer["Engineer<br>draws in KiCad"] -->|"symbol, footprint,<br>3D model"| check["Check<br>in PartStudio"]
    check --> review["Review<br>one person"]
    review -->|approved| master[("PartStudio<br>master")]
    review -.->|"panel:<br>to try it"| kicad
    master -->|"HTTP library:<br>data of the parts"| kicad["KiCad"]
    master -->|"package:<br>symbols, footprints"| kicad
    master -->|"panel:<br>one complete part"| kicad
    master -->|copy| git[("Git repository")]
```

1. **Upload.** The engineer draws symbol and footprint in KiCad and uploads them together with the 3D model on
   the page of the part. What exists already, such as an 0603 footprint, is chosen and not uploaded again.
2. **Check.** PartStudio reads the files and puts the 3D model into the footprint. It compares pins with pads,
   checks the drawing against the library convention, and shows pictures. Pointing at a pin marks its pad.
3. **Review.** One person approves everything together. The CAD data of a new part go along with the review of the
   part, so nobody has to approve it twice. See [approval.md](approval.md#records-that-go-along). They can place
   the part in KiCad before they decide, see [kicad.md](kicad.md#trying-a-part-before-its-approval).
4. **Publish.** The worker builds the package and writes the copy into the Git repository.
5. **Use.** The part is in KiCad with its number, value and link.

## The library

`domain/cad` holds one library for the whole company. A **symbol or footprint** is an item of it, with versions.
A part names the items and not certain versions, so a corrected footprint is approved once and is then valid for
all parts that use it. The tables are in [data-model.md](data-model.md#cad-data).

A change is always a `CadRevision`, in one of two forms:

| | For a part | Of the library |
|---|---|---|
| Begins | On the page of the part | On the page “CAD data”, or on the page of a symbol or footprint |
| Says | Which symbol and footprint the part gets, and what it shows as its value | What is new, and why |
| Files | One symbol, one footprint, 3D models | Up to 200 symbols and footprints |

**Names decide.** When somebody uploads a footprint with a name that the library knows, there are three cases:

- It says the same: nothing new is stored, the part uses what is there.
- It is different: PartStudio says how many parts use it and asks whether this is a new version for all of them,
  or whether the part should use what the library has.
- Somebody is already changing it: the upload is refused and names the other change.

**The check looks at everything that a change touches**, also at parts that it does not name. If a new version of
a footprint has other pads, each symbol that is used with it is compared again (`domain/cad/fitting.py`). A pin
without a pad has to be corrected before the review. Everything else is a note for the reviewer.

## Where it is in the code

```mermaid
flowchart TB
    eda["interfaces/eda<br>what a tool asks for,<br>one package per tool"] --> cad
    api["interfaces/api<br>pages, and the panel in KiCad"] --> cad
    subgraph cad["domain/cad"]
        rules["uploads, checks, revisions,<br>published, catalogue"] --> tool["kicad<br>its files"]
    end
    cad --> parts["domain/parts"]
    cad --> platform["platform<br>reviews, files, jobs, connections"]
```

- **A part does not know that CAD data exists.** `domain/cad` stands above `domain/parts`, and nothing in the older
  modules had to change its rules.
- **What is special about a tool stays in one package**: its files in `domain/cad/kicad`, its requests in
  `interfaces/eda/kicad`. The rest speaks of symbols and footprints.
- **What a tool may show is decided in one place**, `domain/cad/catalogue.py`: approved parts with approved CAD data.
  `domain/cad/trials.py` is the only exception, for people who try a part before its approval.
- **Slow work is done by the worker**: the 3D views, the package and the Git copy. They are requested in the
  transaction of the upload or the approval, see [platform.md](platform.md#jobs).

## The link in a symbol

Every approved part that KiCad gets has the address of its page as its datasheet, so the key `D` opens it:

```
https://partstudio.example.com/parts/1102-001
```

The link to the datasheet of the manufacturer is then one click further, where every approved MPN has its own.
Three points matter:

- **The domain is part of every link.** If PartStudio moves to another domain, the old one has to lead to the new
  one, for years.
- **The complete link stands in each part.** KiCad could put it together from `${KPN}`, but only in the schematic
  and not with special characters in the number.
- **The address never changes**, see [decision 0010](decisions/0010-permanent-link-of-a-part.md).

The way back is the BOM: a CSV file from the EDA tool with part number, quantity and references, which PartStudio
checks row by row.

## Adding another tool

A part can have CAD data for several tools. `Tool` in `domain/cad/models.py` lists them, and every record that
depends on one names it. For another tool:

1. Add it to `Tool`, and write a package beside `domain/cad/kicad` that reads its files: names, pins, pads and a
   fingerprint are what the rules need.
2. `domain/cad/uploads.py`, `domain/cad/checks.py` and `domain/cad/contents.py` call the functions for KiCad directly
   today. This is the place where the tool has to choose. With only one tool, a general form would have been
   guessed.
3. Write a package beside `interfaces/eda/kicad` for what the tool asks for, or a file that it can import.
4. The review, the library, the versions and the pages stay the same.

## What is still open

1. **Where are the present symbols and footprints?** PartStudio is their master now, so they have to be brought in
   once. The page “CAD data” takes many files at a time. If parts have to be connected with them by the hundred, an
   import with a table is the next step.
2. **What happens to the existing PADS library?** This needs an example of its export. According to its source code,
   KiCad reads symbols from a PADS Logic schematic that was saved as text, but not from an exported library, and
   footprints only together with a board.
3. **Do the libraries of two tools have to be compared,** or is it enough to know which parts are ready in the new
   one?
4. **May a part be used before its approval,** for example in a prototype? KiCad's panel places a part in review so
   that somebody can try it, and marks it as not approved. For the board of a prototype nothing else is planned.
