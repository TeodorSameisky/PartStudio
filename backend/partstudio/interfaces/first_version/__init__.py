"""Brings the data of the first version of PartStudio into a new database, once.

- `old`      reads the old database and never writes to it
- `words`    how the first version called states, items and actions
- `convert`  turns its rows into records of this version
- `write`    stores the records as they are, with their numbers, dates and approvals

Nothing else depends on this package. Delete it when no old database is left.
"""
