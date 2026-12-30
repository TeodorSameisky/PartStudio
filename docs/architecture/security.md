# Security

PartStudio holds what a company builds and what it pays for it. It is made to run inside the network
of a company or behind its reverse proxy, for people the company knows. This document says what it
protects, how, and what it does not cover.

## Where trust ends

```mermaid
flowchart LR
    browser["Browser of a person"] -->|"session cookie, https"| proxy["Reverse proxy"]
    client["AI client"] -->|"token, https"| proxy
    kicad["KiCad"] -->|"key or token, https"| proxy
    proxy --> web["web"]
    web --> db[("PostgreSQL")]
    web --> storage[("File storage")]
    worker --> db
    worker --> storage
    web -->|"sign-in"| idp["Identity provider"]
    web -->|"MPN, country, currency"| shops["Distributors"]
    worker -->|"currency codes"| rates["Exchange rates"]
    worker -->|"approved library, token"| git["Git repository"]
```

- Everything from a browser, an AI client or KiCad is checked on every request. The app hides what a person
  may not do, but nothing depends on that.
- The reverse proxy is trusted for two things: whether the request came with https, and the address
  of the caller. `TRUSTED_PROXY_COUNT` says how many proxies stand in front. A wrong number makes the
  limits per address useless, or puts everybody under one limit.
- Whoever can write to the database or the storage directly is trusted. Triggers and checksums stop
  mistakes there, not an administrator with bad intentions.

## Signing in

People sign in with the identity provider of the company, over OpenID Connect with PKCE.
PartStudio keeps no tokens of the provider. An identity is matched by the ID that the provider gives
it, never by its email address, because an address can be reused or claimed.

- A new person has no privileges until an administrator gives them a role, or a group of the
  provider brings one.
- Name, email address and groups are read again at every sign-in. If the provider sends no groups,
  roles that come from groups are removed, and the log says so.
- A person who is switched off in PartStudio is out with their next request, also in their AI clients
  and in KiCad.
- A session ends after 12 hours. Then the provider decides again.
- Signing out ends the session in PartStudio, not at the provider, where other programs may use it. So
  *Continue* signs in the same person again. *Use another account* makes the provider ask who it is.
- If a sign-in fails, the log says why.

There is one kind of account with a password: the emergency administrator, made on the command line,
for the day when the provider does not work. The password has at least 14 characters. After five wrong
ones for a name within five minutes, or ten from one address within a minute, signing in is blocked
for that time.

This account can have security keys, such as a YubiKey. From the first one on, signing in needs the
password and one of the keys:

- Until the key has answered, nobody is signed in, and every page still leads to the sign-in.
- The browser gives the answer of a key only to the address it was registered for. An imitated page
  gets nothing, and an answer works only once.
- Wrong answers count together with wrong passwords.
- Adding and removing a key needs the password again, so an open session alone is not enough. Both are
  in the audit log.
- If all keys are lost, only a command on the server helps
  ([operations.md](operations.md#when-nobody-can-sign-in)).

Why it works like this is in
[decision 0011](decisions/0011-security-key-for-the-emergency-administrator.md).

Registering, resetting a password and joining accounts do not exist as pages. They are left out in
`config/urls.py`, and a test makes sure that no address is reachable without a sign-in by accident.

## What people may do

Every rule that changes something checks the privilege of the person first. What a person sees
depends on the same privileges. The table of privileges and roles is in
[platform.md](platform.md#people-and-privileges).

- **Nobody approves their own work**, unless the installation allows it with `ALLOW_SELF_APPROVAL`.
- **“Manage users and roles” is as strong as all other privileges together**, because who has it can
  give any privilege to anybody, also to themselves. Give it to few people.
- **Nobody can switch off their own account**, and only an emergency administrator can change the
  account of one. If nobody can manage people any more, the command `createsuperuser` helps.

Everything that matters is written to the audit log, with the person and the time. The database
refuses to change or delete these entries.

## In the browser

| Risk | What stops it |
|---|---|
| A foreign script on a page | React writes texts as texts. The content security policy allows only scripts from PartStudio, and none inside the page. |
| A foreign page sends a request in the name of a person | Every change needs the CSRF token. Cookies are `SameSite=Lax`. |
| PartStudio inside a foreign page | `frame-ancestors 'none'` |
| A form that sends a password to a foreign address | Forms lead only to PartStudio. Browsers count a redirect as part of the form, so a page leads on to the identity provider. Only the page where somebody allows a program may lead to other addresses. |
| An uploaded file that runs in the browser | Files are always sent as a download with a neutral type, and always through PartStudio. Nobody gets a link into the storage. |
| A symbol or footprint with a script in it | The browser never gets the uploaded file, but a drawing that PartStudio made of it. Every text in it is written as text, and it is shown as an image, in which no script runs. |
| A picture that attacks its reader, or tells where it was taken | Pictures, also those in comments, are checked for size, decoded and written again as WebP. The original is not kept. Only what PartStudio has written itself is shown in the browser. |
| A link in the data that runs a script | Links to datasheets and repositories must be web addresses. |
| Someone reads along | https is required, HSTS lasts a year, cookies are only sent over https. |

## Files

A file is stored under the checksum of its content. `manage.py verify_files` reads all files and finds
every one that was changed or lost. The worker checks every night that all of them exist.

An upload is written to a temporary file and never held in memory. A manufacturing file can have
200 MB, an image in a comment 30 MB, a price list and a picture 10 MB, a BOM 5 MB.

CAD files are different, because PartStudio has to read them. All files of one upload together can have 100
MB. The reader is our own code: it accepts lists of a limited depth, numbers of a limited size and models up
to 100 MB, and refuses everything that it does not know. It never opens a file or an address that is named
in an upload. A STEP file is read by a program of its own in the worker, with a limit of three minutes. This
program is not ours, so it gets no secrets, and if it fails, only the 3D view is missing.

In the Excel file with the BOM every text is stored as text, so that a value such as `=1+1` never
becomes a formula.

## AI clients

An AI client works for one person and may never do more than that person. It signs in with OAuth, and
PartStudio itself is the server for that, in `interfaces/web/oauth.py`:

- A client introduces itself, which gives it access to nothing. The person then sees who asks, and
  chooses what it may read and prepare. This page cannot be skipped, and nothing that it could prepare is
  chosen from the start.
- A name is only shown as proven if the client is described at an https address of its publisher.
- Codes go only to https addresses or to the computer of the person. PKCE is required.
- An access token lasts one hour. It can be renewed for 30 days, each time with a new key. If an old
  key appears again, somebody copied it, and the whole chain ends. Only checksums are stored.
- A token is only good for `/mcp`. It does not open the API or the pages.
- If the person has not signed in for `MCP_SIGN_IN_DAYS`, the client pauses. So the identity provider
  still decides who has access.

What an AI client reads leaves PartStudio and goes to the company that runs the model. That is why the
whole area is off at first, why an administrator decides which privileges are possible at all, and why
prices are not among them at the start.

**A model can be wrong, and somebody can mislead it.** Texts in PartStudio, a datasheet or a website could try to
give it orders. Clients are told to treat such texts as data, but PartStudio does not rely on it:

- A client only prepares. Its person checks the draft and sends it, and somebody else approves it. No tool can
  do one of these steps, and the build fails if one tries (contract 6 in [structure.md](structure.md)).
- Whatever would count at once has no tool. Three things do not wait for their person: the name of a new
  manufacturer, a new PCB, and a proposed MPN for an approved part, which waits for the approvers at once.
  Clients are told to ask their user before each of them, and none of them makes anything valid.
- Everything it did carries its name, for the reviewer and in the audit log. Administrators can filter by that.
- A person can have at most 100 open drafts of a kind that clients prepared.
- Ending a connection works at the next call. What was prepared stays, and can be discarded.

## KiCad

KiCad gets the approved library, in the name of one person. Only its panel also gets what is in review, marked
as not approved. That person needs the privileges `part.view` and `cad.download`, and must have signed in to
PartStudio within `KICAD_SIGN_IN_DAYS`. Otherwise KiCad gets no more data until the next sign-in. So the identity
provider still decides who has access.

**The HTTP library and the package manager cannot sign in.** For them each computer has a key:

- The key is shown once. Only its checksum is stored, and removing it works at once.
- For the package manager it is a part of the address, and KiCad stores it in its settings as it is. So
  whoever can read the files of a computer can read the library too. That is why a key can do nothing else,
  belongs to one computer and shows when and by which program it was used last.
- PartStudio leaves keys out of its log. **A reverse proxy does not know them**, so its own log contains the
  addresses with the keys. Keep that log as short as possible, or without the path `/kicad/`.

**The panel signs in** with OAuth, like an AI client, and with four differences:

- The client is fixed. Its code goes only to `127.0.0.1`, and the person has to agree each time.
- Its tokens are only good for starting the page of the panel. `/mcp` refuses them, and the panel refuses
  those of AI clients.
- KiCad can only give the page an address. So it gets one that works once and only for a minute. It leaves a
  signed cookie that scripts cannot read and that is sent only to the API. The cookie is no session: it is
  accepted by the few operations that the page needs. They only read, and a test calls all others with it and
  expects a refusal.
- KiCad keeps the cookie, also when somebody signs out there. PartStudio removes it as soon as KiCad opens the
  page without a token.

**Nothing from KiCad changes anything** in PartStudio. New symbols come in through the browser, and reviews are
decided there. The panel does show which reviews wait for its person. For this list PartStudio looks at their right
to approve, but the panel never gets it.

## Outgoing requests

PartStudio sends as little as possible:

| To | What | When |
|---|---|---|
| Identity provider | The sign-in | Someone signs in |
| Distributors | The MPN, the country and the currency. Never a quantity, a product or a name. | Someone opens the page of an MPN. Only providers that an administrator turned on are asked. |
| Exchange rates | Codes of currencies | Every six hours, unless turned off, and when an administrator asks for it |
| Address of an AI client | Nothing about PartStudio | A client introduces itself by its address |
| Git repository | The approved symbols and footprints, and the address of PartStudio | After an approval, only if `KICAD_GIT_URL` is set |

An AI client chooses its address itself, so this is a request to an address of a stranger. The library for
it refuses addresses inside the company network, follows no redirects and stops after five seconds. All
other addresses are fixed by the configuration or the code.

*Report an issue* is only a link: the browser opens a form on GitHub, and PartStudio itself sends nothing. The
address has the commit that runs and what the browser says about itself and its system, but nothing about the
page, the parts or the person. Everybody on the internet can read an issue, so each form begins with that.

## Secrets

Secrets come from environment variables, never from files in the repository or from the database. If a value
is wrong, the message names the variable and not the value. `SECRET_KEY` signs the sessions. If it changes,
everybody has to sign in again, and nothing else is lost. Other programs that PartStudio starts, `git` and
the reader of STEP files, do not get to see them (`core/programs.py`). The token for the Git repository is
handed to `git` alone, neither in a file nor in the list of processes, and never to another address than the
configured one.

The log has one line per request, with the path and without what stands behind the question mark. So
searches and tokens are not in it, and the keys of computers are replaced. A person appears in it by their ID.

## Where it is in the code

| Protection | Place |
|---|---|
| Sign-in with the provider, groups | `platform/identity/sign_in.py` |
| Security keys of the emergency administrator | `platform/identity/security_keys.py`, on top of `allauth.mfa` |
| Privileges | `platform/identity/access.py`, called by every rule |
| Session, CSRF token and errors of the API | `interfaces/api/auth.py`, `interfaces/api/errors.py` |
| Rules for the browser, and that every page needs a sign-in | `interfaces/web/middleware.py` |
| Cookies, https, passwords, limits of uploads, OAuth | `config/settings.py` |
| Sign-in of AI clients and of KiCad's panel, and what their tokens are good for | `interfaces/web/oauth.py`, `platform/connections/tokens.py` |
| Keys of computers with KiCad | `platform/connections/tool_keys.py`, `interfaces/eda/kicad/access.py` |
| The page in KiCad: the address that works once, its cookie, and what it may read | `platform/connections/panel.py`, `interfaces/panel_cookie.py`, `interfaces/api/auth.py` |
| Reading CAD files | `domain/cad/uploads.py`, `domain/cad/kicad/sexpr.py`, `domain/cad/kicad/scene.py` |
| Sending files and pictures | `interfaces/api/files.py`, `platform/files/pictures.py` |
| Triggers that protect history | `0002_protection.py` in the migrations of the modules, `0003_entry_images.py` for images in comments |

## What is not covered

- **Protection inside PartStudio is per privilege, not per record.** Whoever may see parts sees all
  parts. There are no secret products and no separation between organisations.
- **Uploaded files are not scanned for viruses.** People who download manufacturing files open them
  in their own programs. Symbols, footprints and 3D models get to every engineer after their approval.
- **The copy in the Git repository** is protected by the service where it lies. Whoever may read the repository
  there sees all approved symbols and footprints.
- **Encryption of the database, the storage and the backups** is a matter of the servers.
- **There is no limit on the number of requests** of a person who is signed in.

## Checking a change

Ask these questions when you review a change:

1. Does the rule check the privilege, or does it rely on a button that is hidden?
2. Does a new page for reading call `require`? The test for the API finds a missing one.
3. Can a text from outside end up in an address, a file name, a CSV file or HTML?
4. Does it send something outside that is not in the table above?
5. Does it write something into the log that a person typed?
6. Does an operation accept the cookie of the page in KiCad (`IN_KICAD`) although this page does not need it?
