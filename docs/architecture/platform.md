# Platform

The modules in `platform/` offer what every other module needs. They know nothing about parts.
This page says what each one does and how to use it. The approval has a page of its own:
[approval.md](approval.md).

## People and privileges

Module `platform/identity`.

**Code asks for privileges, never for roles.** A privilege guards something that exists, such as
“Release PCB revisions”. Roles only combine privileges. They are data, and administrators change
them.

```python
require(actor, Privilege.PRODUCT_RELEASE)   # raises Denied with a text that names it
actor.may(Privilege.COST_VIEW)              # for what is shown or left out
people_with(Privilege.PART_APPROVE)         # everybody who has it
```

These are the privileges, and the roles that a new installation starts with:

| Privilege | Code | Viewer | Engineer | Librarian | Approver | Administrator |
|---|---|:-:|:-:|:-:|:-:|:-:|
| View parts | `part.view` | x | x | x | x | x |
| Create and edit part drafts | `part.draft` |   | x | x |   |   |
| Submit parts for approval | `part.submit` |   | x | x |   |   |
| Approve parts | `part.approve` |   |   |   | x |   |
| Maintain MPNs and propose them for parts | `source.draft` |   | x | x |   |   |
| Approve MPNs and their use in parts | `source.approve` |   |   |   | x |   |
| View products, PCBs and where parts are used | `product.view` | x | x | x | x | x |
| Download manufacturing files | `product.download` |   | x | x | x |   |
| Edit products and PCB drafts | `product.edit` |   | x | x |   |   |
| Release PCB revisions | `product.release` |   |   |   | x |   |
| View offers, price lists and BOM costs | `cost.view` |   | x | x | x | x |
| Enter offers and import price lists | `cost.edit` |   | x | x |   |   |
| Enter existing part numbers | `import.run` |   |   | x |   |   |
| Manage organisations and part numbers | `kpn.manage` |   |   |   |   | x |
| Manage categories and parameters | `category.manage` |   |   |   |   | x |
| Configure price providers and exchange rates | `price.manage` |   |   |   |   | x |
| Manage users and roles (can grant any privilege) | `user.manage` |   |   |   |   | x |
| View the audit log | `audit.view` |   |   |   |   | x |

Approver and engineer are different roles on purpose. A person can have both, and still nobody
approves their own work.

**Where roles come from.** A person can get a role by hand, or through a group of the sign-in
provider (`GroupMapping`). The two are stored apart. At every sign-in the roles from groups are
replaced by what the provider reports then. Those given by hand stay.

**Who a person is.** The account is made at the first sign-in and has no privileges. It is found
again by the provider and the ID that the provider gave, never by the email address, because
addresses are given to new people. Name and address are taken over at every sign-in.

**The emergency administrator** is an account with a password, made with
`manage.py createsuperuser`. It has every privilege, and it works when the sign-in provider does
not. Only an emergency administrator can change such an account. It is also the only one that can
have security keys. The app `mfa` of allauth keeps them and asks for one after the password, and
`security_keys.py` decides who can have some and how they come and go.

### Adding a privilege

1. Add it to `Privilege` in `platform/identity/privileges.py`. The part before the dot is its area.
   A new area also needs a line in `AREAS`.
2. Write a migration in `platform/identity` that gives it to the roles that need it. Nobody has it
   otherwise.
3. Use it with `require` in the rules, and with `useMay` in the app, which hides buttons that would
   not work.

A privilege without something to guard is not added in advance.

## The audit log

Module `platform/audit`. Every rule that changes something writes an event:

```python
record(actor, "part.created", part, after={...})
record_change(actor, "category.changed", category, before, after, reason=reason)
```

- An event says who, when, which action on what, the fields that changed with the old and the new
  value, and the reason. `record_change` stores only what differs, and writes nothing if nothing does.
- `actor=None` means that the system did it, for example when groups changed at a sign-in.
- **It must be readable on its own.** It stores names, not references: the name of the person at
  that time, the number of the part, “In review” instead of a code. Write the values as people
  would read them.
- **The codes are stored for good.** `part.created` and the `AUDIT_TYPE` of a record must never be
  renamed. The words that people see are given by `describe` and can change.
- Searching goes through one column that the database writes itself, with an index.
- A trigger refuses to change or delete events.

Reading something is not recorded, with one exception: whoever downloads a BOM with its MPNs,
because that file leaves the house.

## Files

Module `platform/files`. A file has two sides: its content, and what it means. The content lies in
the object storage. What it means, such as “the Gerber files of revision B”, is a record of the
module that uses it.

```python
stored = store(upload)          # before the transaction
with transaction.atomic():
    PcbFile(revision=revision, name=name, file=stored).save_checked()
```

- **The name of an object is the SHA-256 checksum of its content**, `blobs/ab/cd/<sha256>`. The same
  content is stored once, however often it is uploaded, and an object is never overwritten with
  something else.
- **The object is written first, its record afterwards.** A crash can leave an object that nobody
  uses, but never a record without its object.
- **Nothing is deleted by itself.** Files are small compared to the harm of a lost one.
- **Browsers never talk to the storage.** PartStudio checks the privilege and sends the file.
- `blobs.py` is the only code that talks to the storage. It works with S3 (RustFS), Azure Blob
  Storage, and a folder for development. All three pass the same tests.

Every night a job checks that all objects exist. `manage.py verify_files` also reads them and
compares the checksums.

**Pictures** of people, products and boards are different: they are small, needed in lists, and
have to be deleted for good if somebody wants that. They lie in PostgreSQL (`Picture`). An uploaded
picture is never stored as it came. It is drawn again in a fixed size, which also removes hidden
data such as the place where it was taken.

**Images in comments** are drawn again as well, but they are files in the object storage: they are
part of what was said in a review and stay as long as it does. In them every detail can matter, so
`store_image` keeps each pixel of a PNG, which is what screenshots are, and compresses photos only
a little. More than 16 megapixels are made smaller. The page shows a small version of each image,
which is a file of its own.

## Jobs

Module `platform/jobs`. Work without a person in front of it runs in the worker process. The queue
is a table in PostgreSQL, from the library Procrastinate.

```python
@scheduled("files.check", "Check that all files exist", cron="0 2 * * *")
def check() -> str:
    return "120 files checked"
```

Put it into a module named `tasks`, the worker finds it by itself. The function returns one line
that says what it did. If it raises an error, the run counts as failed. Administration → Jobs
shows the last run of every job, and administrators can start one there.

| Job | When (UTC) | What it does |
|---|---|---|
| `pricing.rates` | Every six hours | Loads the newest exchange rates |
| `pricing.expire` | Every hour | Deletes distributor prices whose time is over |
| `files.check` | 02:00 | Checks that every file exists in the storage |
| `connections.tidy` | 03:30 | Deletes expired tokens, and AI clients that were never connected |
| `jobs.restart` | Every five minutes | Starts jobs again whose worker disappeared |

A job never runs twice at the same time and never waits twice in the queue. Write it so that it can
stop anywhere and run again, because a deployment can end it.

Only scheduled jobs exist today. Work for a single record, such as converting a large file, is the
next step, and the queue is made for it: a task can be added in the same transaction as the record
it belongs to, so neither exists without the other.

## Connections of AI clients

Module `platform/connections`. People can connect an AI client, which then reads PartStudio in
their name. What it may see is the intersection of three sets, read again at every call:

1. what the person may see now,
2. what the person chose for this client,
3. what administrators allow for AI clients at all.

Only `part.view`, `product.view` and `cost.view` are possible. Approving, changing and administering
never are. How the tools work is described in [api.md](api.md), how the sign-in is secured in
[security.md](security.md).
