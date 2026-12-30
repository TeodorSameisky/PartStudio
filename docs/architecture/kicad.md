# KiCad

How PartStudio works with KiCad's files, and how the approved library gets into KiCad. What does not depend
on the tool, such as the review, is in [eda-integration.md](eda-integration.md). Setting it up is described in
[deployment.md](../deployment.md#6-kicad) for administrators, and in [kicad-setup.md](../kicad-setup.md) for
everybody who uses KiCad.

It needs KiCad 11 or newer. KiCad's manuals cover only a part of what is described here. The rest was read
in its source code, and [What was tried](#what-was-tried) says what was really run.

## The ways into KiCad

```mermaid
flowchart LR
    master[("PartStudio<br>approved parts,<br>symbols, footprints")]
    subgraph worker["worker"]
        build["package"]
        copy["Git copy"]
    end
    subgraph kicad["KiCad 11 on each computer"]
        chooser["Symbol chooser"]
        manager["Plugin and<br>Content Manager"]
        panel["Panel<br>Remote Symbols"]
    end
    git[("Private<br>Git repository")]

    master -->|"HTTP library:<br>number, value, link"| chooser
    master --> build -->|"ZIP file:<br>symbols, footprints,<br>3D models"| manager --> chooser
    master -->|"a page: one part<br>with everything"| panel
    master --> copy --> git
```

| Way | What it brings | Addresses | Code |
|---|---|---|---|
| **HTTP library** | The parts with number, value, link, parameters and the names of symbol and footprint | `/kicad/library/v1/…` | `interfaces/eda/kicad/library.py` |
| **Package** | The symbols and footprints, with their 3D models | `/kicad/<key>/…` | `interfaces/eda/kicad/packages.py`, `domain/cad/packages.py` |
| **Remote Symbols panel** | One complete part, into the project | `/.well-known/kicad-remote-provider`, `/kicad/panel` | `interfaces/eda/kicad/panel.py`, `interfaces/api/components.py`, `src/panel` |
| **Git copy** | Nothing for KiCad yet, a history for people | | `domain/cad/git_copy.py` |

The HTTP library and the package belong together: one has only data, the other only files. The panel does
not need either of them. All of them offer the same parts: approved, with approved CAD data
(`domain/cad/catalogue.py`). The panel also has what is in review, see
[Trying a part before its approval](#trying-a-part-before-its-approval).

Why it is done in this way is in [decision 0013](decisions/0013-three-ways-into-kicad.md) and
[decision 0018](decisions/0018-try-parts-in-kicad-before-they-are-approved.md).

## KiCad's files

`domain/cad/kicad` reads, checks, draws and writes them. It knows neither the database nor the network.

**PartStudio changes files, it does not write them anew.** Only the places that have to be different are
replaced in the text. So nothing gets lost that PartStudio does not know.

**What happens to an uploaded file:**

| | Symbol (`.kicad_sym`) | Footprint (`.kicad_mod`) |
|---|---|---|
| Name | As in the file | The name of the file, as in KiCad |
| Several in one file | Each is kept on its own. For a part, PartStudio asks which one is meant. | Not possible |
| Derived from another symbol | Becomes a complete symbol of its own | |
| Fields of a part, such as an MPN | Taken out. The part has them. | Taken out |
| Footprint and link of the datasheet | Emptied. Every part has its own. | The link is emptied. |
| 3D model (`.step`, `.stp`) | | Put into the file, so that no path can be wrong. Models that KiCad itself brings stay a reference. |

What was taken out is shown to whoever reviews it.

- **Two files are the same if they say the same**, whichever version of KiCad saved them. The *fingerprint*
  is a checksum of the content without the IDs and the version of the program. Uploading something that the
  library already has creates no new version.
- **Files of KiCad 10 and 11 can be read.** A file from a newer KiCad than `KICAD_VERSION` is refused, because
  the colleagues could not open it.
- **`facts`** are what lists and checks need to know: pins, pads, size, models. They are stored with the
  version, so that nobody has to read the file again.

## HTTP library

KiCad asks for the categories and then for all parts of each. Every answer contains the parts with all
fields, so even 10,000 parts need only one request per category.

| KiCad's field | Content |
|---|---|
| Name | The KPN |
| Reference | The letter of the symbol, such as R |
| Value | What somebody entered for the part. Otherwise the first parameter of the category if it is a number with a unit, such as 10 kΩ, or else the description. |
| Footprint | The one of the part, in the library of the package |
| Datasheet | The page of the part in PartStudio, so that the key `D` opens it |
| Description | The description. If the part should not be used any more, the text begins with this warning. |
| `KPN` | The part number again. This is the field for the BOM. |
| One for each parameter | Its readable value |
| Keywords | The approved MPNs. They only help to find a part and do not get into the schematic, because purchasing chooses the MPN. |

- **Parts that are marked “do not use” stay in the library**, in a category of their own at the end. Designs
  that have them would lose their data otherwise.
- **A part takes part in KiCad's simulation, unless the file of its symbol excludes it.** KiCad needs no model for
  a resistor, a capacitor or an inductor, only the value. The answer of the HTTP library counts more than the
  file in the package, so it repeats what the file says. Versions from before 2026-12-30 do not have this in
  their `facts` and count as not excluded.
- **KiCad asks again every ten minutes** in the background. It asks for categories only when it starts, so a
  new category appears after a restart.
- **KiCad's rules check reports a placed part** whose value, footprint, link or drawing is not the present one.
- **KiCad cannot sign in**, it sends a key. The key belongs to one computer of one person and can only read
  the library. See [security.md](security.md#kicad).

## Package

A ZIP file for KiCad's Plugin and Content Manager with one symbol library and one footprint library. KiCad
calls both of them `PCM_PartStudio`. The worker builds it after each approval of a symbol or footprint, and
only then: a new part that uses existing ones needs no new package.

- **KiCad looks for updates when it starts**, and shows a red number at its Plugin and Content Manager. The
  engineer installs them there. Until then a part with a new symbol is in the list, but without its drawing.
- **After the first installation KiCad has to be started again.** Only then is the library in its lists.
- **The key of the computer is a part of every address**, because KiCad cannot send it in another way.
- **The version is the time in UTC**, such as `2026.12.251708`. KiCad only installs something with a higher
  version. A counter would begin again from an old number after a backup was restored.
- **Nothing is built if nothing is new.** A checksum of the contents tells.
- **The latest three packages are kept**, because somebody may be loading one. They are not needed in a
  backup.
- **The symbols in it have no part number.** So that nobody places one by mistake, the setup asks to untick
  *Show* for `PCM_PartStudio`. KiCad then offers only the parts of the HTTP library, and keeps this setting
  when the package is updated.

A footprint with its model has about 60 KB in the package, so 1,000 of them need about 60 MB. KiCad loads the
whole file for each update.

## Git copy

If `KICAD_GIT_URL` is set, the worker writes the approved library into this repository, for example a private
one on GitHub:

```
README.md
symbols/PartStudio.kicad_symdir/R_US.kicad_sym
footprints/PartStudio.pretty/R_0603.kicad_mod
```

- **PartStudio is the only one who writes there.** Whatever else changes in these folders is undone with the
  next approval. Other files in the repository are left alone.
- **One commit for what was approved since the last one.** It names the symbols and footprints that are new,
  changed or gone.
- **Nothing is checked out.** PartStudio asks the repository for its list of files and sends the ones that are
  different. This needs neither a folder on the server nor much time.
- **It is not a backup of PartStudio.** It has the approved symbols and footprints, but no parts and no
  history of the reviews.

The arrangement already fits the Managed Design Workspace of KiCad, which could read the library from there
later. For this, library files need names that are unique in the whole repository, the 3D models have to be
inside the footprints, and Git LFS must not be used.

## Remote Symbols panel

KiCad shows a page of PartStudio in a panel beside the schematic. It has a search, a filter by category, and
for each part the drawings, values and MPNs. One click places the part. A second tab has the reviews.

### Signing in

```mermaid
sequenceDiagram
    actor person as Person
    participant kicad as KiCad
    participant ps as PartStudio
    participant browser as Browser

    person->>kicad: enters the address of PartStudio
    kicad->>ps: /.well-known/kicad-remote-provider
    ps-->>kicad: where the page and the sign-in are
    person->>kicad: “Sign in”
    kicad->>browser: opens /oauth/authorize
    browser->>ps: the person signs in as usual and confirms
    ps-->>kicad: a code to 127.0.0.1, exchanged for tokens
    loop whenever KiCad loads the page
        kicad->>ps: POST /kicad/panel/start with the token
        ps-->>kicad: an address that works once
        kicad->>ps: opens it in the panel, and gets to /kicad/panel/parts
        ps-->>kicad: the page, with a cookie for reading the library
    end
```

- **It is the OAuth server that AI clients use too**, with a fixed client `kicad`, its own scope `library` and its
  own resource. A token for KiCad is refused by `/mcp`, and the other way round.
- **The page has no session.** Its cookie `kicad_panel` only names the sign-in of KiCad. It is accepted by the few
  operations that the page needs (`IN_KICAD` in `interfaces/api/auth.py`), and by nothing else.
- **It ends** when somebody signs out in KiCad, disconnects the panel in PartStudio, or has not signed in to
  PartStudio for `KICAD_SIGN_IN_DAYS`.
- **KiCad tells nobody when somebody signs out there.** It only forgets its token, but keeps the cookie. So the
  page has two addresses: with a token KiCad gets to `/kicad/panel/parts`. Without one it opens `/kicad/panel`,
  and there PartStudio removes the cookie.
- KiCad accepts only https here. For trying it on the own computer, PartStudio sends `allow_insecure_localhost`.

### Placing a part

KiCad and the page exchange messages: KiCad calls `window.kiclient.postMessage`, the page calls
`window.kicad.postMessage`, both with JSON as text. `src/panel/kicad.ts` is the only place that knows them. After
loading, KiCad sends `NEW_SESSION` with an ID that belongs into every message. `PLACE_COMPONENT` brings the
files of the part, and then it is at the pointer in the schematic.

- **Every part is a symbol of its own** with the number as its name and with the same fields that the HTTP
  library gives it (`domain/cad/components.py`). KiCad keeps it in the folder `RemoteLibrary` of the project,
  so an old project stays complete without PartStudio.
- **The footprint is copied only if the computer does not have it.** PartStudio knows which package a computer
  loaded last. If this one has the footprint, the symbol refers to `PCM_PartStudio`, as in the HTTP library.
  Otherwise the project gets a copy.
- **If a pin belongs to a pad with another number**, KiCad 11 keeps this in a table of the symbol that names the
  footprint with its library. In a project the library has another name, and KiCad would not find the entry. So
  the pins of a placed symbol get the numbers of the pads themselves.
- **Only the first body style of a symbol is placed.** A second one is for example the De Morgan form of a gate.
  KiCad's panel places a part in style 0, which stands for all styles at once. KiCad would draw them on top of
  each other. And it looks for the ends of wires only at pins that belong to all styles, so dragging the part would
  leave its wires behind. That is a fault of KiCad: its symbol chooser places the part in style 1. PartStudio
  avoids it by writing the pins of a placed symbol into style 0 too. The package keeps all styles.
- **KiCad does not notice later changes** of a part that was placed like this. Placing it again replaces
  the copy.
- **The page has no links.** KiCad would open them in the panel, and there is no way back.

### Trying a part before its approval

The page of a review shows drawings and what is different. It does not show how a part can be wired, simulated or
laid out. So the tab “Reviews” places what is in review. It has the three lists of the page “Reviews”, with
everything that a schematic can have (`domain/cad/trials.py`):

| Review | What is placed |
|---|---|
| A new part | The part with the CAD data that go along |
| A new revision of a part | The part with its new values and its approved CAD data |
| The CAD data of a part | The approved part with the new symbol and footprint |
| A change of the library | As few parts as show every new symbol and footprint, each in a row of its own |

MPNs and PCBs have nothing to place. A symbol or footprint that no part uses cannot be tried in this way either.

- **Nobody can take it for an approved part.** The schematic shows “Not approved” below the value. This is the
  field `Approval`, so KiCad's BOM has it too. In the project the part goes into a library of its own,
  `remote_partstudio_review`, and never replaces the approved one.
- **The key `D` opens the review** and not the page of the part. People decide there: the panel can still only
  read.
- **What is decided cannot be placed any more.** What was placed before stays as it is, with its mark. A real design
  needs the approved part, which has to be placed anew.
- **The lists are those of the person**, although the panel never has the right to approve. PartStudio only looks
  at this right to choose the rows, as it does for AI clients.

## The KiCad Library Convention

`domain/cad/kicad/klc` checks symbols and footprints against the
[convention](https://klc.kicad.org) by which KiCad's own library is drawn. The findings appear on the page of
the part, in the review and on the page of the symbol or footprint. Pointing at one marks its pins in the
drawing.

A finding never stops anybody, and `KLC_EXCEPT` turns off rules that do not fit the company. The module says
which rules are left out and why. [Decision 0015](decisions/0015-our-own-check-of-the-library-convention.md)
explains why this is our own code.

## What must never change

Schematics and boards contain these names. If one of them changed, KiCad would not find what it belongs to:

| Name | Where |
|---|---|
| Names of symbols and footprints | Fixed from their first approval on. The database refuses a change. |
| `PartStudio`, and `PCM_PartStudio` in KiCad | `LIBRARY` and `NICKNAME` in `domain/cad/kicad/package.py`. The prefix `PCM_` is a setting of each person in KiCad and must stay as it is. |
| `partstudio.library` | The ID of the package. With another one KiCad would install the library a second time. |
| `partstudio` and `partstudio_review` | The libraries of the panel in a project, in `interfaces/api/components.py`. With another name, placing a part again would not replace the older copy. |
| `KPN` | The field with the part number |
| The address of PartStudio | It is in the link of every part, see [decision 0010](decisions/0010-permanent-link-of-a-part.md). |

**A part number is a name in KiCad too.** KiCad replaces `/`, `%`, `:`, `$`, `?`, `*`, `|`, `<`, `>`, `"` and `\` in
it by `_`, so it could not tell `C1/25` from `C1:25`, and one of the parts would disappear. PartStudio refuses
the second number when somebody types it. The field `KPN` always has the number as it is.

## The ways compared

| | HTTP library and package | Panel | Design Workspace with Git |
|---|---|---|---|
| **Where people search** | In KiCad's symbol chooser | On a page of PartStudio inside KiCad | In KiCad's symbol chooser |
| **New symbols and footprints** | The engineer installs an update | Come with the part | The engineer installs an update |
| **A part has changed** | The rules check reports it | KiCad does not notice | KiCad offers the update |
| **Parts in review** | No | In a tab of their own, to try them | No |
| **Sign-in** | A key for each computer | In the browser | An account on the Git host |
| **To set up on each computer** | One address and one file | One address | The address of the repository |
| **How settled it is** | Both documented. Others use the HTTP library too. | Only described by schemas and source code | New in KiCad 11, switched off by default |

**The Managed Design Workspace** connects KiCad with a PLM: parts are assigned in the editor, and KiCad compares
the schematic with the BOM of the PLM. KiCad brings a connection to Git, which could replace the package but
knows no MPNs and no BOM. The deeper way is a program of our own that runs on each computer and speaks
KiCad's protocol. Both are worth another look when the workspace has settled.

**A database library** needs a driver on each computer and direct access to our tables, past all privileges. So
it is no option. **A plugin** could compare a schematic with PartStudio or upload a new symbol from the editor,
and the package manager could deliver it. That is a good addition for later.

## What was tried

With KiCad 11 on Windows, a build made after its first release candidate. PartStudio served the example library.

**In its windows:**

| Question | Result |
|---|---|
| Can the package be installed and updated? | Yes. *Show* stays off after a restart and after an update. |
| Are the parts in the symbol chooser? | Yes, by number, description and MPN, with drawing, footprint and link. KiCad first selects what fits best, and that can be a part of its own library. |
| Does the key `D` open the page of a part? | Yes, in the browser |
| Does the panel work? | Yes: the sign-in, the search, the drawings and placing. It is still signed in after a restart. Disconnecting it in PartStudio works at once. |
| Does signing out in KiCad end it? | It did not, the parts stayed visible. PartStudio removes the cookie since then, see [Signing in](#signing-in). Only the browser tests have tried this so far. |
| Do the parts get onto the board? | Yes, one from the chooser and one from the panel: no warning, all 24 pads and both 3D models |

KiCad crashed once, in a part of Windows (`UxTheme.dll`), when it opened the schematic editor with the panel.
Three more attempts did not repeat this. The cause is not known.

**Through its command line:**

| Question | Result |
|---|---|
| Does KiCad understand what PartStudio sends? | The description of the panel, the repository, the list of packages and the package itself fit KiCad's own schemas. |
| Do parts and package fit together? | Yes. All 28 parts of the example in one schematic: no finding about a library, symbol or footprint, and every pin has its pad. |
| And parts from the panel, without the package? | The same result, with everything copied into the project |
| Do pins with other pad numbers work? | Yes, both ways lead to the same pads. |
| Are parts from the panel simulated? | Yes. The netlist for SPICE has resistors and capacitors with their values. It was empty until 2026-12-30, because PartStudio excluded every symbol without a model. |
| What happens to a second body style? | A gate with two of them is drawn once. After KiCad has saved the symbol, its pins are still in style 0. |
| Can a part in review be told from an approved one? | Yes. “Not approved” stands below its value and in the BOM. |
| Are KiCad's own symbols read without a loss? | All 7,764 were read and written again without an error. |
| Does KiCad read what PartStudio wrote? | Yes, it draws all symbols and footprints of the example. |
| Can a 3D model be put into a footprint? | Yes. KiCad draws it on the board and exports it. A board stores a model that is used often only once. |
| Which changes of a placed part does the rules check report? | Value, footprint, link, description, an existing own field, the drawing, and a part that is gone. A new field is not reported. |
| What if the package is out of date? | The rules check names the missing symbol or footprint. |
| Does KiCad manage a large HTTP library? | 20,000 parts took 4.4 seconds for the whole rules check, on the same computer. |

Measured without KiCad, with 10,000 parts: a category with 5,001 of them takes 1.1 seconds and 0.2 MB. In the
panel a search takes at most 0.1 seconds. A first Git copy took 0.8 seconds and a change 1.4 seconds, with the
Git server on the same computer.

**Not tried yet:** in the windows of the real KiCad, the corrected signing out, the tab “Reviews”, and whether wires
now follow a part that is dragged. Also a real repository on GitHub, a slow network, KiCad on macOS or Linux, and the
Design Workspace.
The browser tests use an imitated KiCad for the panel (`frontend/e2e/kicad.ts`), made from its source code.

## Sources

- KiCad's source code: [panel](https://gitlab.com/kicad/code/kicad/-/blob/11.0.0-rc1/eeschema/widgets/panel_remote_symbol.cpp),
  [saving a part](https://gitlab.com/kicad/code/kicad/-/blob/11.0.0-rc1/eeschema/remote_symbol_import_job.cpp),
  [placing it](https://gitlab.com/kicad/code/kicad/-/blob/11.0.0-rc1/eeschema/remote_symbol_import_utils.cpp),
  [sign-in](https://gitlab.com/kicad/code/kicad/-/blob/11.0.0-rc1/common/remote_provider_client.cpp),
  [HTTP library](https://gitlab.com/kicad/code/kicad/-/blob/11.0.0-rc1/eeschema/sch_io/http_lib/sch_io_http_lib.cpp),
  [package manager](https://gitlab.com/kicad/code/kicad/-/blob/11.0.0-rc1/kicad/pcm/pcm.cpp),
  [workspace](https://gitlab.com/kicad/code/kicad/-/blob/11.0.0-rc1/mdw/proto/kicad/mdw/types.proto)
- Manuals: [HTTP libraries](https://dev-docs.kicad.org/en/apis-and-binding/http-libraries/index.html),
  [packages](https://dev-docs.kicad.org/en/addons/),
  [schematic editor](https://docs.kicad.org/11.0/en/eeschema/eeschema.html),
  [Design Workspace](https://docs.kicad.org/11.0/en/design_workspace/design_workspace.html)
- The schemas of the panel and of the package manager are installed with KiCad, in `share/kicad/schemas`.
- Others who use these ways: [InvenTree](https://github.com/afkiwers/inventree_kicad) and
  [Part-DB](https://docs.part-db.de/usage/eda_integration.html) (HTTP library),
  [KiCAD Prism](https://github.com/krishna-swaroop/KiCAD-Prism/blob/main/docs/REMOTE_SYMBOL_PROVIDER.md) and
  [PCBJam](https://app.pcbjam.com/docs/plugins/remote-symbols/) (panel)
