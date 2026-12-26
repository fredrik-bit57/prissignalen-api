"""Products that are a description, such as "mellanmjölk, 1,5 liter", instead of one exact product."""

from processor.periods import by_day


def cheapest_per_shop(offers: list[dict]) -> list[dict]:
    """Each shop's cheapest matching offer for each day, in stock if there is one.

    All offers for one description have the same size, so the cheapest is also cheapest per litre.
    """
    best: dict[tuple, dict] = {}
    for offer in sorted(offers, key=lambda o: (o["in_stock"] is False, o["price_ore"], o["sku"])):
        best.setdefault((offer["date"], offer["store_id"], offer["branch_id"]), offer)
    return list(best.values())


def rows_for(description: dict, offers: list[dict]) -> list[dict]:
    wanted = {(product["store_id"], product["sku"]) for product in description["products"]}
    fitting = [offer for offer in offers if (offer["store_id"], offer["sku"]) in wanted]
    return [offer | {"product_name": _full_name(offer)} for offer in cheapest_per_shop(by_day(fitting))]


def _full_name(offer: dict) -> str:
    brand, name = offer["brand"] or "", offer["name"]
    return name if name.lower().startswith(brand.lower()) else f"{brand} {name}"
