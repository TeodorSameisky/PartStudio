# 0016: AI clients prepare, people decide

Date: 2026-12-26. Status: accepted.

## Context

AI clients could only read. The project owner wants them to do more. A client is good at the slow work: reading a
datasheet, filling in the values, looking for a part that exists already, comparing a BOM with the library. But
a model can be wrong, and a text that it reads can mislead it. Everything that is built comes from the approved
library, so a mistake there is expensive.

## Options

| | For | Against |
|---|---|---|
| Only reading, as before | Nothing can go wrong. | The person types everything again that the client already knows. |
| **Drafts and proposals** | The slow work is done, and the approval stays as it is. | Somebody has to check every draft. |
| Everything that the person may do | Even less work. | A client could send, and in small teams also approve, its own work in the name of its person. The approval would prove nothing. |

## Decision

- A client can **prepare** parts, MPNs, CAD data and PCB revisions. Its person checks them and sends them for
  approval, and somebody else approves.
- **Whatever counts at once has no tool.** That is the status of an approved MPN, an offer, the mark “do not use”
  and a product.
- **Preparing has to be granted twice:** by an administrator for the company, and by each person for each client.
- **The name of the client is kept**, for every change and for the reviewer. The work still counts as that of its
  person, who therefore cannot approve it.
- The tools use the same rules as the pages. There is no second way into the data.
- Import-linter refuses a tool that imports the steps of the approval, so nobody adds one by mistake.

## Consequences

- An MPN proposed for an approved part has no draft, so it waits for the approvers at once. That is how proposals
  work for people too. The client is told to ask its user first.
- A new manufacturer or a new PCB exists as soon as its first draft does. An unwanted one stays, without any
  meaning.
- If the status of MPNs should ever come from clients, it needs a way to be confirmed by a person first.
- Clients can use a part number for a draft that nobody wants. That is why each person can have at most 100 open
  drafts of a kind that clients prepared.
