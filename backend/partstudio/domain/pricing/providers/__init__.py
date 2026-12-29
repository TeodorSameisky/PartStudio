"""Connections to distributors.

A module here holds one connection: a function that takes a `Wanted` and returns `Found` offers,
or raises Unavailable with a text for people. It adds to the `Meter` what the distributor counts,
which is every request or every part that it sends. To add a distributor, write such a module, list
it below and add its row to the table of providers in a migration.

The manufacturer part number is the only thing that is sent.
"""

from collections.abc import Callable
from dataclasses import dataclass

from django.conf import settings

from partstudio.domain.pricing.providers import digikey, farnell, mouser, octopart
from partstudio.domain.pricing.providers.base import Counted, Found, Meter, Period, Wanted


@dataclass(frozen=True)
class Connection:
    ask: Callable[[Wanted, Meter], list[Found]]
    keys: tuple[str, ...]  # settings that hold its access keys
    portal: str  # where to get them
    counted: Counted = Counted.REQUESTS  # what its quota is about
    period: Period = Period.DAY
    note: str = ""  # about its quota

    @property
    def has_keys(self) -> bool:
        return all(getattr(settings, name) for name in self.keys)


CONNECTIONS = {
    "digikey": Connection(
        digikey.ask,
        ("DIGIKEY_CLIENT_ID", "DIGIKEY_CLIENT_SECRET"),
        "https://developer.digikey.com/",
    ),
    "mouser": Connection(mouser.ask, ("MOUSER_API_KEY",), "https://www.mouser.com/api-hub/"),
    "farnell": Connection(farnell.ask, ("FARNELL_API_KEY",), "https://partner.element14.com/"),
    "nexar": Connection(
        octopart.ask,
        ("NEXAR_CLIENT_ID", "NEXAR_CLIENT_SECRET"),
        "https://portal.nexar.com/",
        Counted.PARTS,
        Period.MONTH,
        "Your Octopart plan says how many there are. One MPN uses up to 3.",
    ),
}
