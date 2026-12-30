# 0013: KiCad gets the library in three ways, from one master

Date: 2026-12-25. Status: accepted. It needs KiCad 11 or newer. Its last point is changed by
[decision 0018](0018-try-parts-in-kicad-before-they-are-approved.md): the panel also has what is in review.

## Context

PartStudio is the master of parts and CAD files. Engineers should find approved parts where they draw,
with number, value, link, symbol, footprint and 3D model. KiCad offers several ways for that, and none of
them does everything. They are compared in [kicad.md](../kicad.md#the-ways-compared).

## Options

| | For | Against |
|---|---|---|
| **HTTP library** | Parts are in KiCad's own symbol chooser. KiCad's rules check reports what has changed. | Only brings data. Symbols and footprints must already be on the computer. |
| **Package manager** | Brings the files, and updates them with a click. | Cannot sign in. The engineer has to start every update. |
| **Remote Symbols panel** | Brings a complete part, with nothing installed. The page is ours. | The project keeps a copy and does not notice changes. There is no manual for it. |
| Files from a Git repository | Has a history that people can read. | Every engineer needs Git, an account and a habit. A commit could change what was approved. |
| Managed Design Workspace | KiCad compares schematics with the PLM. | New in version 11 and switched off by default. |
| Database library | | Every computer needs a driver and direct access to our tables, past all privileges. |

## Decision

- **HTTP library and package together** are the normal way. The data come straight from PartStudio, and the
  package only changes with a new symbol or footprint.
- **The panel** is there in addition, for looking at a part before placing it, and for computers without the
  package.
- **The Git repository is only a copy.** PartStudio writes it after each approval and never reads from it. Its
  files are arranged so that the Design Workspace can use them later.
- **All of them show the same**: approved parts with approved CAD data, and nothing else.

## Consequences

- Some names can never change, see [the list](../kicad.md#what-must-never-change).
- KiCad cannot sign in for the first two ways. Each computer gets a key that can only read the library, see
  [security.md](../security.md#kicad).
- When the Design Workspace has settled, it can replace the package. The HTTP library, the panel and the
  review stay as they are.
