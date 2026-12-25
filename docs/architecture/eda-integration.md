# Outlook: connecting EDA tools

Nothing of this is built. This document collects what the connection of KiCad, PADS and other tools can
build on, and what has to be decided first. The product view of it is in
[docs/foundation.md](../foundation.md).

## What is decided

- One part can have CAD data for several tools. PartStudio does not depend on any of them.
- The symbol knows the part number, not an MPN. PartStudio adds the MPNs.
- The master of the CAD files is PartStudio, not a Git repository and not the tool.
- The link of a part is meant to be stored in its symbol. For KiCad the idea is to use the datasheet, so
  that `D` opens the part in PartStudio.

## What is already there

| Needed for | What there is |
|---|---|
| The link in the symbol | `/parts/<number>` never changes. See [decision 0010](decisions/0010-permanent-link-of-a-part.md). |
| Finding a part by its number | Each number exists once, across all organisations. Capital letters make no difference in a link. |
| BOMs from the EDA tool | A CSV file with part number, quantity and references, checked row by row |
| Files | Files of any kind, stored by their checksum, in `platform/files` |
| Converting and checking files | The worker. A job for a single record can be added in the transaction that creates it. |
| Approving CAD data | The workflow takes a new kind without new steps. [approval.md](approval.md) shows it with exactly this example. |
| An access for a tool | AI clients already have connections that belong to a person, with a part of that person's privileges |

## The link in a KiCad symbol

KiCad opens the datasheet of a symbol with the key `D`, and the datasheet can be a web address
([Schematic editor, “Editing symbol properties”](https://docs.kicad.org/10.0/en/eeschema/eeschema.html)).
So the complete link works there:

```
https://partstudio.example.com/parts/1102-001
```

The page of an approved part has the button “Copy link” for it. Three points matter:

- **The domain is part of every link.** If PartStudio moves to another domain, the old one has to lead to
  the new one, for years.
- **KiCad can put the content of one field into another**, such as `${KPN}`. With
  `https://partstudio.example.com/parts/${KPN}` the same text would be right for every symbol. The
  manual does not say whether the datasheet is opened with the field filled in. This has to be tried
  before anybody relies on it.
- **Numbers with special characters** are written as in the copied link. If a tool puts a number in as it
  is, spaces and slashes work too, but `%`, `#` and `?` do not. For old numbers such as `R0805-1K/1%` the
  symbol therefore needs the complete link and not `${KPN}`.

The link to the datasheet of the manufacturer is then one click further, on the page of the part, where
every approved MPN has its own.

## KiCad's HTTP library

KiCad can read parts from a server while somebody draws
([HTTP libraries](https://dev-docs.kicad.org/en/apis-and-binding/http-libraries/index.html)). The server
lists categories and parts. Each part has fields, which KiCad copies into the schematic, and the name of
its symbol. The symbols and footprints themselves are files on the computer of the engineer.

PartStudio could serve this from what it already knows: categories, approved parts, their values, and
the permanent link as the datasheet. The names of symbol and footprint are missing. They are the
first piece of CAD data that a part needs.

## Where it would go

```mermaid
flowchart TB
    eda["interfaces/eda<br>what a tool asks for, one module per tool"] --> cad
    api["interfaces/api<br>pages for CAD data"] --> cad
    cad["domain/cad<br>CAD data of parts: symbols, footprints, models"] --> parts["domain/parts"]
    cad --> files["platform/files"]
    cad --> reviews["platform/reviews"]
    worker["tasks of domain/cad<br>reading and checking files"] --> cad
```

- `domain/cad` stands above `domain/parts`. A part does not know that CAD data exists, so nothing in the
  present modules changes.
- What is special about a tool stays in one module for this tool. The rest speaks of symbols and
  footprints in general.
- An EDA tool signs in with a token. The present tokens are only good for `/mcp`. A second kind for tools
  belongs into `platform/connections`, with the same three limits: what the person may do, what they
  gave to it, and what administrators allow.

## What has to be decided

1. **Which tool comes first, and what should an engineer be able to do then?** Placing a part from
   PartStudio, opening it from the schematic, or sending a finished BOM are three different projects.
2. **Where do the symbols and footprints of the engineers come from?** From a library that PartStudio
   publishes, or from the present one, whose names PartStudio only knows.
3. **What is approved?** The assignment of symbol and footprint to a part, the files themselves, or both.
4. **What happens to the existing PADS library?** This needs an example of its export.
5. **Do both libraries have to be compared,** or is it enough to know which parts are ready in the new tool?
