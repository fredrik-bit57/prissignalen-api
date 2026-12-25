"""Calculations on prices. All money is in öre."""

from collections import defaultdict
from datetime import date, timedelta
from statistics import median

SUSPICIOUS_WINDOW_DAYS = 14
SUSPICIOUS_LOW = 0.3
SUSPICIOUS_HIGH = 3.0

VERDICT_WINDOW_DAYS = 90
VERDICT_MIN_DAYS = 14
VERDICT_MARGIN = 0.05

CURRENT_MAX_AGE_DAYS = 2


def split_suspicious(offers: list[dict]) -> tuple[list[dict], list[dict]]:
    """Set aside prices far from what the same shop charged for the same item just before.

    Set-aside prices still count when later days are judged, so a real, lasting
    price change is accepted once it has been seen for about a week.
    """
    series = defaultdict(list)
    for offer in offers:
        series[offer["store_id"], offer["branch_id"], offer["sku"]].append(offer)

    accepted, suspicious = [], []
    for rows in series.values():
        rows.sort(key=lambda o: o["date"])
        for offer in rows:
            since = (date.fromisoformat(offer["date"]) - timedelta(days=SUSPICIOUS_WINDOW_DAYS)).isoformat()
            before = [o["price_ore"] for o in rows if since <= o["date"] < offer["date"]]
            if before and not SUSPICIOUS_LOW <= offer["price_ore"] / median(before) <= SUSPICIOUS_HIGH:
                suspicious.append(offer)
            else:
                accepted.append(offer)
    return accepted, suspicious


def total(offer: dict) -> int:
    """Price including delivery. When delivery is not known, it is the price alone."""
    return offer["price_ore"] + (offer["shipping_ore"] or 0)


def unit_price(price_ore: int, amount: int | None, unit: str | None) -> dict | None:
    """The comparison price: per kilo, per litre or per piece."""
    if not amount:
        return None
    per, label = {"g": (1000, "kg"), "ml": (1000, "l"), "st": (1, "st")}[unit]
    return {"ore": round(price_ore * per / amount), "per": label}


def current_offers(offers: list[dict], latest_day: str) -> list[dict]:
    """Each shop's newest offer, cheapest first. Shops not seen for a few days are left out."""
    oldest = (date.fromisoformat(latest_day) - timedelta(days=CURRENT_MAX_AGE_DAYS)).isoformat()
    newest: dict[tuple, dict] = {}
    for offer in sorted(offers, key=lambda o: (o["date"], -total(o))):
        if offer["date"] >= oldest:
            newest[offer["store_id"], offer["branch_id"]] = offer
    return sorted(
        newest.values(),
        key=lambda o: (o["in_stock"] is False, total(o), o["store_id"], o["branch_id"] or ""),
    )


def history(offers: list[dict]) -> list[dict]:
    """The lowest total price each day among shops that had the product in stock."""
    days: dict[str, dict] = {}
    for offer in offers:
        if offer["in_stock"] is False:
            continue
        best = days.get(offer["date"])
        if best is None or total(offer) < total(best):
            days[offer["date"]] = offer
    return [
        {"date": day, "lowest_ore": total(o), "store_id": o["store_id"], "branch_id": o["branch_id"]}
        | ({"product_name": o["product_name"]} if "product_name" in o else {})
        for day, o in sorted(days.items())
    ]


def verdict(lowest_now: int | None, days: list[dict], latest_day: str) -> dict:
    """Compare today's lowest price with what has been usual lately."""
    since = (date.fromisoformat(latest_day) - timedelta(days=VERDICT_WINDOW_DAYS)).isoformat()
    earlier = [d["lowest_ore"] for d in days if since <= d["date"] < latest_day]
    if lowest_now is None or len(earlier) < VERDICT_MIN_DAYS:
        return {"level": "unknown", "usual_ore": None, "days": len(earlier)}
    usual = round(median(earlier))
    if lowest_now <= usual * (1 - VERDICT_MARGIN):
        level = "lower"
    elif lowest_now >= usual * (1 + VERDICT_MARGIN):
        level = "higher"
    else:
        level = "usual"
    return {"level": level, "usual_ore": usual, "days": len(earlier)}
