from django.conf import settings

from partstudio.core.errors import Unavailable
from partstudio.domain.pricing.providers.base import (
    Found,
    Meter,
    Wanted,
    article,
    limit_reached,
    number,
    request,
    same_part,
)

# Farnell does not say which currency a shop uses.
EURO_SHOPS = (
    *("at", "be", "de", "ee", "es", "fi", "fr", "ie"),
    *("it", "lt", "lv", "nl", "pt", "si", "sk"),
)
SHOPS = {
    **{code.upper(): (f"{code}.farnell.com", "EUR") for code in EURO_SHOPS},
    "GB": ("uk.farnell.com", "GBP"),
    "CH": ("ch.farnell.com", "CHF"),
    "US": ("www.newark.com", "USD"),
    "CN": ("www.element14.cn", "CNY"),
}


def ask(item: Wanted, meter: Meter) -> list[Found]:
    if settings.PRICE_COUNTRY not in SHOPS:
        raise Unavailable(f"PartStudio knows no Farnell shop for {settings.PRICE_COUNTRY}.")
    shop, currency = SHOPS[settings.PRICE_COUNTRY]
    answer = request(
        "GET",
        "https://api.element14.com/catalog/products",
        meter=meter,
        params={
            "versionNumber": "1.5",
            "term": f"manuPartNum:{item.mpn}",
            "storeInfo.id": shop,
            "resultsSettings.offset": 0,
            "resultsSettings.numberOfResults": 20,
            "resultsSettings.responseGroup": "medium",
            "callInfo.responseDataFormat": "JSON",
            "callInfo.apiKey": settings.FARNELL_API_KEY,
        },
    )
    if answer.status == 403 and "over" in answer.text.lower():
        raise limit_reached()
    found = answer.usable().get("manufacturerPartNumberSearchReturn") or {}
    products = found.get("products") or []
    same = same_part(
        item,
        products if isinstance(products, list) else [products],
        lambda product: product.get("translatedManufacturerPartNumber"),
        lambda product: product.get("brandName") or product.get("vendorName"),
    )
    offers = []
    for product, maker in same:
        steps = product.get("prices") or []
        pack = max(int(product.get("packSize") or 1), 1)
        stock = (product.get("stock") or {}).get("level", product.get("inv"))
        offers += article(
            sku=product["sku"],
            url=product.get("productURL"),
            stock=None if stock is None else int(stock) * pack,
            currency=currency,
            minimum=int(product.get("translatedMinimumOrderQuality") or 1) * pack,
            breaks=[  # quantities and prices are per pack
                (int(step["from"]) * pack, number(step["cost"]) / pack)
                for step in (steps if isinstance(steps, list) else [steps])
            ],
            packaging=product.get("packageName") or product.get("unitOfMeasure"),
            maker=maker,
        )
    return offers
