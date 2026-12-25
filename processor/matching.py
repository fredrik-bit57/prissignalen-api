"""Decides which offers are the same product, using the EAN and nothing else."""


def normalise_ean(value: str | None) -> str | None:
    """Return the EAN as 13 digits, or None when it is missing or its check digit is wrong."""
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
    total = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(digits))
    return digits if total % 10 == 0 else None


def match(offers: list[dict]) -> tuple[dict[str, list[dict]], list[dict]]:
    """Group offers by product. Offers that cannot be matched are returned for a person to look at."""
    products: dict[str, list[dict]] = {}
    unmatched: dict[tuple, dict] = {}
    for offer in offers:
        ean = normalise_ean(offer["ean"])
        if ean:
            products.setdefault(ean, []).append(offer)
        else:
            unmatched[offer["store_id"], offer["sku"]] = {
                "store_id": offer["store_id"],
                "sku": offer["sku"],
                "name": offer["name"],
                "url": offer["url"],
                "ean": offer["ean"],
                "reason": "wrong EAN" if offer["ean"] else "no EAN",
            }
    return products, list(unmatched.values())
