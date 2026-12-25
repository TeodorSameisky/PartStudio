# 0007: Files by content in object storage

Date: 2026-12-24. Status: accepted. Carried over from the first design.

## Decision

- The content of a file is stored once, under its SHA-256 checksum, in object storage (RustFS or
  Azure Blob Storage). PostgreSQL holds the checksum, the size and what the file means.
- An object is written before its database record. A crash can leave an unused object, but never
  a record without an object.
- Browsers never talk to the storage. PartStudio checks the privilege and streams the file.
- A nightly job checks that all files exist. Checking the content too is a command.
- Small pictures (people, products, boards) stay in PostgreSQL, because they can be deleted for
  good and are needed for lists.
- Images in comments are files. They are larger, and as permanent as the comment they belong to.
