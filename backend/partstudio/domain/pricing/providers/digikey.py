from django.conf import settings

from partstudio.domain.pricing.providers.base import (
    Found,
    Meter,
    Wanted,
    article,
    number,
    request,
    request_with_token,
    same_part,
)

ADDRESS = "https://api.digikey.com"


def ask(item: Wanted, meter: Meter) -> list[Found]:
    country = "UK" if settings.PRICE_COUNTRY == "GB" else settings.PRICE_COUNTRY
    data = request_with_token(
        f"{ADDRESS}/v1/oauth2/token",
        "DIGIKEY",
        "",
        lambda token: request(
            "POST",
            f"{ADDRESS}/products/v4/search/keyword",
            meter=meter,
            headers={
                "Authorization": f"Bearer {token}",
                "X-DIGIKEY-Client-Id": settings.DIGIKEY_CLIENT_ID,
                "X-DIGIKEY-Locale-Site": country,
                "X-DIGIKEY-Locale-Language": "en",
                "X-DIGIKEY-Locale-Currency": item.currency,
            },
            json={"Keywords": item.mpn, "Limit": 20},
        ),
    ).usable()
    # DigiKey answers in another currency if the country's site does not offer this one.
    currency = (data.get("SearchLocaleUsed") or {}).get("Currency") or item.currency
    products = {
        product.get("ProductUrl"): product
        for name in ("ExactMatches", "Products")
        for product in data.get(name) or []
    }
    same = same_part(
        item,
        products.values(),
        lambda product: product.get("ManufacturerProductNumber"),
        lambda product: (product.get("Manufacturer") or {}).get("Name"),
    )
    return [
        offer
        for product, maker in same
        for kind in product.get("ProductVariations") or []
        # Marketplace articles come from other sellers, with their own shipping costs.
        if not kind.get("MarketPlace")
        for offer in article(
            sku=kind["DigiKeyProductNumber"],
            url=product.get("ProductUrl"),
            stock=kind.get("QuantityAvailableforPackageType"),
            currency=currency,
            minimum=kind.get("MinimumOrderQuantity"),
            breaks=[
                (step["BreakQuantity"], number(step["UnitPrice"]))
                for step in kind.get("StandardPricing") or []
            ],
            packaging=(kind.get("PackageType") or {}).get("Name"),
            maker=maker,
        )
    ]
