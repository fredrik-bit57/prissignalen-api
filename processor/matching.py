"""Decides which offers are the same product, using the EAN or the maker's part number.

Names are never compared, because two different products can have almost the same name.
"""

import hashlib
import unicodedata

MIN_PART_NUMBER_LENGTH = 4


def normalise_ean(value: str | None, *, store_codes: bool = False) -> str | None:
    """Return the EAN as 13 digits, or None when it cannot be used to compare stores.

    Codes starting with 2 are made up by each store for itself, for example for goods sold
    by weight, so two stores can use the same one for different things. Only sample data allows them.
    """
    if value is None:
        return None
    digits = value.strip()
    if not (digits.isascii() and digits.isdigit()):
        return None
    if len(digits) == 14 and digits[0] == "0":
        digits = digits[1:]
    if len(digits) not in (8, 12, 13) or int(digits) == 0:
        return None
    digits = digits.zfill(13)
    if digits[0] == "2" and not store_codes:
        return None
    total = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(digits))
    return digits if total % 10 == 0 else None


def _plain(text: str | None) -> str:
    """Only a-z and 0-9, so "EX-1000" and "ex 1000" become the same."""
    letters = unicodedata.normalize("NFKD", text or "").lower()
    return "".join(c for c in letters if c.isascii() and c.isalnum())


def part_key(offer: dict) -> str | None:
    """Brand and part number together. A part number alone can be reused by another maker."""
    brand, number = _plain(offer["brand"]), _plain(offer.get("mpn"))
    if not brand or len(number) < MIN_PART_NUMBER_LENGTH:
        return None
    return f"{brand}-{number}"


def _own_id(offer: dict) -> str:
    """For something nobody can compare: the store and its own article number."""
    sku = offer["sku"]
    plain = _plain(sku)
    # "A-1" and "A1" can be two articles, so what was taken away is replaced by a fingerprint.
    return f"{offer['store_id']}--{plain}" + ("" if plain == sku else f"-{hashlib.sha256(sku.encode()).hexdigest()[:6]}")


def match(offers: list[dict], *, sample: bool = False) -> tuple[dict[str, list[dict]], list[dict]]:
    """Group offers by product. Offers that cannot be matched are returned for a person to look at.

    The product is named by its EAN, or by brand and part number when no store gives an EAN.
    Goods sold by weight have a price for a kilo, and `--kg` last in their name.
    Without either, it still gets a page of its own, because one store's price over time is worth seeing.
    """
    eans_by_part: dict[str, set[str]] = {}
    for offer in offers:
        ean, part = normalise_ean(offer["ean"], store_codes=sample), part_key(offer)
        if ean and part:
            eans_by_part.setdefault(part, set()).add(ean)

    products: dict[str, list[dict]] = {}
    unmatched: dict[tuple, dict] = {}
    for offer in offers:
        product_id, part = normalise_ean(offer["ean"], store_codes=sample), part_key(offer)
        reason = "wrong EAN or a store's own code" if offer["ean"] else "no EAN or part number"
        if not product_id and part:
            eans = eans_by_part.get(part, set())
            if len(eans) > 1:
                reason = "part number belongs to several EANs"
            else:
                product_id = next(iter(eans), part)
        # A price for a kilo is never compared with a price for one item, so it is a product of its own.
        per = offer.get("price_per")
        if per:
            product_id = f"{product_id or _own_id(offer)}--{per}"
        if product_id:
            products.setdefault(product_id, []).append(offer)
        else:
            if not offer["ean"] and reason == "no EAN or part number":
                products.setdefault(_own_id(offer), []).append(offer)
            unmatched[offer["store_id"], offer["sku"]] = {
                "store_id": offer["store_id"],
                "sku": offer["sku"],
                "name": offer["name"],
                "url": offer["url"],
                "ean": offer["ean"],
                "mpn": offer.get("mpn"),
                "reason": reason,
            }
    return products, list(unmatched.values())
