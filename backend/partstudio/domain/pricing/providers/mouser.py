import re
from typing import Any

from django.conf import settings

from partstudio.core.errors import Unavailable
from partstudio.domain.pricing.providers.base import (
    Found,
    Meter,
    Wanted,
    article,
    digits_of,
    limit_reached,
    local_number,
    refused,
    request,
    same_part,
    unusable,
)


def ask(item: Wanted, meter: Meter) -> list[Found]:
    answer = request(
        "POST",
        "https://api.mouser.com/api/v1/search/partnumber",
        meter=meter,
        params={"apiKey": settings.MOUSER_API_KEY},
        json={"SearchByPartRequest": {"mouserPartNumber": item.mpn, "partSearchOptions": "Exact"}},
    )
    errors = answer.data.get("Errors") if isinstance(answer.data, dict) else None
    if errors:  # it says so with status 200
        raise _problem(errors)
    data = answer.usable()
    same = same_part(
        item,
        (data.get("SearchResults") or {}).get("Parts") or [],
        lambda part: part.get("ManufacturerPartNumber"),
        lambda part: part.get("Manufacturer"),
    )
    offers = []
    for part, maker in same:
        steps = part.get("PriceBreaks") or []
        if not steps:
            continue
        stock = digits_of(part.get("AvailabilityInStock"))
        offers += article(
            sku=part["MouserPartNumber"],
            url=part.get("ProductDetailUrl"),
            stock=int(stock) if stock else None,
            currency=steps[0]["Currency"],  # set by the country of the Mouser account
            minimum=digits_of(part.get("Min")),
            breaks=[
                (step["Quantity"], local_number(step["Price"], step["Currency"])) for step in steps
            ],
            maker=maker,
        )
    return offers


def _problem(errors: list[dict[str, Any]]) -> Unavailable:
    about = " ".join(
        f"{error.get('Code')} {error.get('PropertyName')} {error.get('Message')}"
        for error in errors
    )
    if re.search(r"too ?many|limit|maximum calls", about, re.IGNORECASE):
        return limit_reached()
    if re.search(r"api ?key|identifier", about, re.IGNORECASE):
        return refused()
    return unusable()
