# 0009: Several organisations in one library, each with its own part numbers

Date: 2026-12-25. Status: accepted. Replaces “one installation serves one company” in the first design.

## Context

A company can grow out of several companies, and then each of them brings its own part numbers. Some
count up, others contain the value of the part, such as `R0603-10K-1`, and there is no rule that all of
them follow. They stand in schematics, BOMs and on boxes, so they cannot be replaced.

BOMs, price lists and EDA tools name a part by its number alone. So no number may be used twice.

## Options

| | For | Against |
|---|---|---|
| An installation for each organisation | Nothing to build. | Two libraries of the same resistors, approved twice. Nobody sees what the group uses together. |
| Everything separate in one installation: parts, categories, rights | Each organisation decides for itself. | Every query and every rule has to know the organisation, and a mistake shows the wrong data. Nobody asked for the separation. |
| **One library, only the numbers differ** | Parts, MPNs and approvals are shared. Few changes. | Organisations cannot hide something from each other. |
| New numbers for all old parts | One scheme. | Every old drawing and every symbol would be wrong. |

## Decision

- An organisation has a name and a way to get numbers. Categories, MPNs, people, rights and approvals
  are the same for all.
- **A number exists once in PartStudio**, whatever organisation it belongs to. The database makes sure of
  that, without looking at capital letters. So a number alone still names one part.
- **PartStudio issues numbers by a pattern**, such as `{category}-###`. An organisation can also take
  numbers that people enter, in any form, or both.
- **There is no counter.** The next number follows the highest one that looks like the pattern. Parts are
  never deleted, so a number is never issued twice. A counter could disagree with the parts, and
  would have to be corrected after every import.
- A number that looks like an issued one can only be entered if it lies in a range that was reserved
  for it. Otherwise PartStudio could issue it to another part.
- A typed number can be corrected until the first approval, because people make mistakes when they
  type. After that it never changes.
- While there is only one organisation, nobody sees that there could be more.

## Consequences

- Rights per organisation, or secret parts, would be a new decision and a large change.
- To issue a number, PartStudio reads the existing numbers of the category. That is fast for some ten
  thousand parts. Two people who create parts at the same moment wait for each other for that time.
- A part in the wrong category cannot be moved after its approval, because the category can be part of
  the number. It is marked as “do not use” and replaced.
