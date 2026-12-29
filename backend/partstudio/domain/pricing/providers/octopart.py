"""Octopart, through the Nexar API. Every part in an answer counts, so only a few are asked for."""

from django.conf import settings

from partstudio.core.errors import Unavailable
from partstudio.domain.pricing.providers.base import (
    Found,
    Meter,
    Wanted,
    article,
    number,
    request,
    request_with_token,
    same_part,
    unusable,
)

QUERY = """
query Prices($mpn: String!, $country: String!, $currency: String!) {
  supSearchMpn(q: $mpn, country: $country, currency: $currency, limit: 3) {
    results { part {
      mpn
      manufacturer { name }
      sellers(authorizedOnly: true) {
        company { name }
        offers {
          sku clickUrl inventoryLevel moq packaging
          prices { quantity price currency }
        }
      }
    } }
  }
}
"""


def ask(item: Wanted, meter: Meter) -> list[Found]:
    wanted = item.currency
    variables = {"mpn": item.mpn, "country": settings.PRICE_COUNTRY, "currency": wanted}
    answer = request_with_token(
        "https://identity.nexar.com/connect/token",
        "NEXAR",
        "supply.domain",
        lambda token: request(
            "POST",
            "https://api.nexar.com/graphql",
            headers={"Authorization": f"Bearer {token}"},
            json={"query": QUERY, "variables": variables},
        ),
    )
    errors = answer.data.get("errors") if isinstance(answer.data, dict) else None
    if errors and any("limit" in str(error.get("message")).lower() for error in errors):
        raise Unavailable("The part limit of your Octopart plan is reached.")
    data = answer.usable()
    results = ((data.get("data") or {}).get("supSearchMpn") or {}).get("results") or []
    meter.used += len(results)
    if errors:
        raise unusable()
    same = same_part(
        item,
        [result["part"] for result in results],
        lambda part: part["mpn"],
        lambda part: part["manufacturer"]["name"],
    )
    offers = []
    for part, maker in same:
        for seller in part["sellers"]:
            for entry in seller["offers"]:
                steps = entry["prices"]
                if not steps:
                    continue
                currencies = [step["currency"] for step in steps]
                currency = wanted if wanted in currencies else currencies[0]
                offers += article(
                    sku=entry["sku"],
                    url=entry["clickUrl"],
                    stock=entry["inventoryLevel"],
                    currency=currency,
                    minimum=entry.get("moq"),
                    breaks=[
                        (step["quantity"], number(step["price"]))
                        for step in steps
                        if step["currency"] == currency
                    ],
                    packaging=entry.get("packaging"),
                    maker=maker,
                    seller=seller["company"]["name"],
                )
    return offers
