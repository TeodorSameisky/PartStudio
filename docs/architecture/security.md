# Security

PartStudio holds what a company builds and what it pays for it. It is made to run inside the network
of a company or behind its reverse proxy, for people the company knows. This document says what it
protects, how, and what it does not cover.

## Where trust ends

```mermaid
flowchart LR
    browser["Browser of a person"] -->|"session cookie, https"| proxy["Reverse proxy"]
    client["AI client"] -->|"token, https"| proxy
    proxy --> web["web"]
    web --> db[("PostgreSQL")]
    web --> storage[("File storage")]
    worker --> db
    worker --> storage
    web -->|"sign-in"| idp["Identity provider"]
    web -->|"MPN, country, currency"| shops["Distributors"]
    worker -->|"currency codes"| rates["Exchange rates"]
```

- Everything from a browser or an AI client is checked on every request. The app hides what a person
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
- A person who is switched off in PartStudio is out with their next request, also in their AI clients.
- A session ends after 12 hours. Then the provider decides again.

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
| An uploaded file that runs in the browser | Files are always sent as a download with a neutral type, and always through PartStudio. Nobody gets a link into the storage. |
| A picture that attacks its reader, or tells where it was taken | Pictures, also those in comments, are checked for size, decoded and written again as WebP. The original is not kept. Only what PartStudio has written itself is shown in the browser. |
| A link in the data that runs a script | Links to datasheets and repositories must be web addresses. |
| Someone reads along | https is required, HSTS lasts a year, cookies are only sent over https. |

## Files

A file is stored under the checksum of its content. `manage.py verify_files` reads all files and finds
every one that was changed or lost. The worker checks every night that all of them exist.

An upload is written to a temporary file and never held in memory. A manufacturing file can have
200 MB, an image in a comment 30 MB, a price list and a picture 10 MB, a BOM 5 MB.

In the Excel file with the BOM every text is stored as text, so that a value such as `=1+1` never
becomes a formula.

## AI clients

An AI client works for one person and never sees more than that person. It signs in with OAuth, and
PartStudio itself is the server for that, in `interfaces/web/oauth.py`:

- A client introduces itself, which gives it access to nothing. The person then sees who asks, and
  chooses what it may see. This page cannot be skipped.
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

Texts in PartStudio are written by many people, and one could try to give orders to a model. The tools
only read, so the damage would be limited to a wrong answer. Clients are told to treat these texts as
data.

## Outgoing requests

PartStudio sends as little as possible:

| To | What | When |
|---|---|---|
| Identity provider | The sign-in | Someone signs in |
| Distributors | The MPN, the country and the currency. Never a quantity, a product or a name. | Someone opens the page of an MPN. Only providers that an administrator turned on are asked. |
| Exchange rates | Codes of currencies | Every six hours, unless turned off, and when an administrator asks for it |
| Address of an AI client | Nothing about PartStudio | A client introduces itself by its address |

The last one is a request to an address that a stranger chose. The library for it refuses addresses
inside the company network, follows no redirects and stops after five seconds. All other addresses
are fixed by the configuration or the code.

## Secrets

Secrets come from environment variables, never from files in the repository or from the database. If a
value is wrong, the message names the variable and not the value. `SECRET_KEY` signs the sessions. If it
changes, everybody has to sign in again, and nothing else is lost.

The log has one line per request, with the path and without what stands behind the question mark. So
searches and tokens are not in it. A person appears in it by their ID.

## Where it is in the code

| Protection | Place |
|---|---|
| Sign-in with the provider, groups | `platform/identity/sign_in.py` |
| Security keys of the emergency administrator | `platform/identity/security_keys.py`, on top of `allauth.mfa` |
| Privileges | `platform/identity/access.py`, called by every rule |
| Session, CSRF token and errors of the API | `interfaces/api/auth.py`, `interfaces/api/errors.py` |
| Rules for the browser, and that every page needs a sign-in | `interfaces/web/middleware.py` |
| Cookies, https, passwords, limits of uploads, OAuth | `config/settings.py` |
| Sign-in of AI clients, and what their tokens are good for | `interfaces/web/oauth.py`, `platform/connections/tokens.py` |
| Sending files and pictures | `interfaces/api/files.py`, `platform/files/pictures.py` |
| Triggers that protect history | `0002_protection.py` in the migrations of the modules, `0003_entry_images.py` for images in comments |

## What is not covered

- **Protection inside PartStudio is per privilege, not per record.** Whoever may see parts sees all
  parts. There are no secret products and no separation between organisations.
- **Uploaded files are not scanned for viruses.** People who download manufacturing files open them
  in their own programs.
- **Encryption of the database, the storage and the backups** is a matter of the servers.
- **There is no limit on the number of requests** of a person who is signed in.

## Checking a change

Ask these questions when you review a change:

1. Does the rule check the privilege, or does it rely on a button that is hidden?
2. Does a new page for reading call `require`? The test for the API finds a missing one.
3. Can a text from outside end up in an address, a file name, a CSV file or HTML?
4. Does it send something outside that is not in the table above?
5. Does it write something into the log that a person typed?
