# 0010: A permanent link for every part

Date: 2026-12-25. Status: accepted.

## Context

The address of a part is going to be stored in EDA symbols, for example as the datasheet of a KiCad
symbol, so that one key opens the part in PartStudio. These links stay in schematics for many years,
and nobody will correct them. An EDA tool may also have to build the link by itself, from the part
number in the symbol.

Old part numbers can contain characters that have a meaning in an address, such as `/`, `%`, `#` or a
space.

## Options

| | For | Against |
|---|---|---|
| `/parts/<ID>` | Never changes, whatever the number is. | Nobody can read or build it. A symbol would need a second field. |
| **`/parts/<number>`** | People can read it, and a tool that knows the number can build it. | Only works because a number never changes, and special characters need care. |
| A short link service beside it | Could be moved elsewhere. | One more thing that has to live as long as the schematics. |

For the special characters, the usual form (`/` as `%2F`) is not reliable. Web servers and proxies
turn it back into a slash, or refuse the request, before PartStudio sees it.

## Decision

- The page of a part has the address `/parts/<number>`. **It is a promise and never changes.** If pages are
  ever arranged differently, this address has to lead to the right place.
- Letters, digits and `- . _` stay as they are. Every other byte of the number becomes `~` and its two
  hexadecimal digits: `10k/1%` becomes `/parts/10k~2F1~25`.
- Reading is more tolerant than writing: capital letters make no difference, and a number with a slash
  that a tool put into the address as it is leads to the right part.
- The page offers “Copy link” from the moment when the number is final: at once for numbers that
  PartStudio issued, and from the first approval for numbers that people typed.
- `backend/tests/interfaces/test_links.py` holds examples with their addresses. If this test fails, the
  code is wrong, not the test.

## Consequences

- The domain is part of the link too. Choose one that can stay, and if it ever changes, let the old
  one lead to the new one.
- `new` cannot be a part number, because `/parts/new` is the form for a new part.
- Numbers with `%`, `#` or `?` need the written form, so a tool cannot put them in as they are. The path
  of an address ends at `#` and `?`, and a `%` that does not begin `%2F` or the like is refused on the
  way, by a proxy or by the app.
