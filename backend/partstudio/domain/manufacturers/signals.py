"""Lets modules above react to changes here without this module knowing them."""

from django.dispatch import Signal

# Sent with `manufacturer` after its name or its spellings changed.
manufacturer_changed = Signal()
