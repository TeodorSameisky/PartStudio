# 0015: Our own check of the KiCad Library Convention

Date: 2026-12-25. Status: accepted.

## Context

The [KiCad Library Convention](https://klc.kicad.org) (KLC) says how KiCad's own libraries are drawn: grid,
lengths of pins, lines, courtyard and so on. The project owner wants PartStudio to check it, so that the
library looks as if one person had drawn it.

## Options

| | For | Against |
|---|---|---|
| KiCad's own checker | Is the reference. | Reads only symbols of KiCad 10 at this time. Under the GPL, so it could not become a part of PartStudio. Its findings are lines of text without the pins they are about. |
| **Our own, written from the text of the convention** | Works with the files of KiCad 11 and in our sentences. A finding knows its pins and marks them in the drawing. | We have to follow the convention ourselves. |

## Decision

- `domain/cad/kicad/klc` checks the rules for symbols (S3 to S6) and footprints (F5 to F9), and the general ones
  that a file can show. Its `__init__.py` lists the rules that are left out, and why.
- **A finding never stops anybody.** The convention is made for KiCad's library, and a company can have good
  reasons to differ. Whoever approves sees the findings and decides.
- **Findings are not stored.** They are made when somebody looks, so a better check is at once valid for the
  whole library, and nothing gets out of date.
- `KLC_EXCEPT` names rules that the company does not follow. They then appear nowhere.

## Consequences

- The check was measured with KiCad's own library. Of 4,935 symbols, 1,622 have no finding. The most
  frequent one is about pins on top of each other, which older versions of KiCad drew that way (38 %). Of
  2,579 footprints, 1,495 have no finding, and none of the binding rules finds more than 3.2 %.
- For lines on the silkscreen that come too close to a pad, it was compared with KiCad's own design rule check on
  about 1,500 footprints. 59 of 61 findings are the same, and ours has none that KiCad does not have.
- A new version of the convention does not come by itself. The version that was read is named in `__init__.py`.
