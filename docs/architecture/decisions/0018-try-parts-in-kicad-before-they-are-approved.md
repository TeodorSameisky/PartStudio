# 0018: Try parts in KiCad before they are approved

Date: 2026-12-30. Status: accepted. It changes the last point of
[decision 0013](0013-three-ways-into-kicad.md).

## Context

The project owner wants reviewers to see how a part behaves in KiCad before they approve it. PartStudio shows them
drawings, the 3D model and what is different, but not how a part can be wired, simulated or laid out. KiCad only got
what is approved. So a reviewer had to download the files and put them into a library by hand.

## Options

Where a part in review can be found:

| | For | Against |
|---|---|---|
| Among the approved parts, in all three ways | Nothing new to learn. | Somebody would use it by mistake. The package would need a new version for every draft. |
| **In a tab of its own in the panel** | One click, with nothing to install. Whoever opens the tab knows what is in it. | Only for people who use the panel. |

Where it is decided:

| | For | Against |
|---|---|---|
| In the panel | Everything in one place. | KiCad could then change something in PartStudio. What a decision needs, such as the differences and the conversation, has little room there. |
| **On the page of the review** | KiCad can still only read. | One more step, for which there is a key. |

## Decision

- The panel has a tab “Reviews” with the lists that the person knows from PartStudio, as far as something can be
  placed.
- A placed part shows in the schematic that it is not approved, and goes into a library of its own.
- The key `D` on it opens the review in the browser, and people decide there.

## Consequences

- What somebody has tried stays in that project with its mark. After the approval, the approved part has to be
  placed anew.
- Reviews of MPNs and PCBs, and of symbols that no part uses, have nothing to try.
- Deciding in the panel can be added later. It would need a right of its own for the panel, which each person grants,
  and a protection against requests that nobody has made.
