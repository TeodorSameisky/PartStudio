# 0012: One library of CAD data, approved with the parts

Date: 2026-12-25. Status: accepted.

## Context

An engineer draws a symbol and a footprint and has a 3D model from the manufacturer. All three have to
be reviewed and then reach KiCad. Hundreds of resistors share one 0603 footprint, so most new parts need
nothing new. Later the same parts get CAD data for other tools.

## Options

| | For | Against |
|---|---|---|
| Files belong to a part, each part has its own | Simple to store and to approve. | A mistake in a common footprint has to be corrected and approved a hundred times. |
| Common items, and a part names one certain version | Nothing changes without a decision for each part. | Every new version leaves a list of parts that still have the old one. KiCad knows items only by name, so it could not tell the versions apart. |
| **Common items, and a part names the item** | A correction is approved once and is valid for all parts. It is how KiCad works too. | Whoever approves a new version decides for parts that they did not think of, so the review has to show them. |

## Decision

- **A symbol or footprint is an item of the library, with versions.** A part names the item. When a new
  version is approved, it is valid for all parts at once.
- **There is one kind of review for it**, `cad_revision`. It either belongs to a part, and says which symbol
  and footprint the part gets, or only to the library. Both can bring new versions.
- **The first CAD data of a new part go along with the review of the part.** One person looks at the data of
  the part, its MPNs, symbol, footprint and 3D model on one page, and approves them together.
- **A review shows everything that the change touches**: every symbol with every footprint that parts combine
  with it, how many parts these are, and whether pins and pads fit.
- **The 3D model is part of the footprint file.** It has no version of its own. PartStudio puts it in when
  somebody uploads both.
- **What belongs to a part is taken out of the uploaded files**, such as an MPN or a supplier in a symbol. The
  tool gets these data from the part.
- **The name of an item is fixed from its first approval on**, because schematics and boards contain it.

## Consequences

- The privileges are separate from those for parts: `cad.edit`, `cad.approve` and `cad.download`. The starting
  roles have them together with those for parts.
- A board keeps its own copy of a footprint. After a new version, KiCad's rules check reports the difference,
  and the engineer decides about the update.
- Every record names its tool. A second tool brings items and assignments of its own, and changes nothing
  about the first one.
