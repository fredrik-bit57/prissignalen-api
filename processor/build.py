"""Turns offers into the files of the Products API."""

import json
import shutil
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from processor import prices
from processor.described import rows_for
from processor.matching import match
from processor.periods import by_day, last_day, periods
from processor.tags import public_tags, tags_for

API_VERSION = 2


class BuildError(Exception):
    pass


def _common(rows: list[dict], field: str):
    """The value most shops agree on in the newest data."""
    newest = max(last_day(row) for row in rows)
    values = [row[field] for row in rows if last_day(row) == newest and row[field] is not None]
    return Counter(sorted(values)).most_common(1)[0][0] if values else None


def _given_categories(rows: list[dict]) -> set[str]:
    """What the stores say that the product is, in the newest data."""
    newest = max(last_day(row) for row in rows)
    return {category for row in rows if last_day(row) == newest for category in row.get("store_categories") or []}


def _offer_view(offer: dict) -> dict:
    view = {
        key: offer[key]
        for key in (
            "store_id", "branch_id", "source", "url", "price_ore",
            "in_stock", "member_price_ore", "multibuy_quantity", "multibuy_total_ore",
        )
    }
    # The first days saved do not have these.
    view |= {key: offer.get(key) for key in ("deposit_ore", "max_per_customer", "price_per")}
    if offer.get("unit_price_ore"):
        view["unit_price"] = {"ore": offer["unit_price_ore"], "per": offer["unit_price_per"]}
    else:
        view["unit_price"] = prices.unit_price(offer["price_ore"], offer["pack_amount"], offer["pack_unit"])
    view["observed_on"] = last_day(offer)
    if "product_name" in offer:
        view["product_name"] = offer["product_name"]
    return view


def _with_the_food(offers: list[dict], more: list[dict]) -> list[dict]:
    """Food read for the descriptions is exact products too. One that is also on a store's own list is not counted twice."""
    listed = {(offer["store_id"], offer["sku"]) for offer in offers}
    return offers + [offer for offer in more if (offer["store_id"], offer["sku"]) not in listed]


def _pack(rows: list[dict]) -> dict | None:
    """The size that most shops give in the newest data."""
    newest = max(last_day(row) for row in rows)
    sizes = Counter((row["pack_amount"], row["pack_unit"]) for row in rows if last_day(row) == newest and row["pack_unit"])
    if not sizes:
        return None
    amount, unit = min(sizes, key=lambda size: (-sizes[size], size))
    return {"amount": amount, "unit": unit}


def _all_stores(stores: list[dict], more: list[dict]) -> list[dict]:
    """Every store once, with every branch it has in either list."""
    found = {store["id"]: store | {"branches": list(store["branches"])} for store in stores}
    for store in more:
        known = found.setdefault(store["id"], store | {"branches": []})
        ids = {branch["id"] for branch in known["branches"]}
        known["branches"] += [branch for branch in store["branches"] if branch["id"] not in ids]
    return [found[key] for key in sorted(found)]


def _page(product: dict, rows: list[dict], latest_day: str) -> tuple[dict, int | None]:
    """The product's page with its history, and its lowest price now."""
    now = prices.current_offers(rows, latest_day)
    days = prices.history(rows)
    available = [o for o in now if o["in_stock"] is not False]
    lowest = available[0]["price_ore"] if available else None

    by_shop = defaultdict(list)
    for row in sorted(by_day(rows), key=lambda o: o["date"]):
        day = {"date": row["date"], "price_ore": row["price_ore"], "in_stock": row["in_stock"], "source": row["source"]}
        if "product_name" in row:
            day["product_name"] = row["product_name"]
        by_shop[row["store_id"], row["branch_id"]].append(day)
    page = product | {
        "lowest_ore": lowest,
        "verdict": prices.verdict(lowest, days, latest_day),
        "offers": [_offer_view(o) for o in now],
        "history": {
            "lowest": periods(days),
            "shops": [
                {"store_id": store, "branch_id": branch, "periods": periods(shop_days)}
                for (store, branch), shop_days in sorted(by_shop.items(), key=lambda i: (i[0][0], i[0][1] or ""))
            ],
        },
    }
    return page, lowest


def build(stores: list[dict], offers: list[dict], described=None) -> tuple[dict[str, object], dict]:
    """Return the public files by path, and a private report of everything that needs a look.

    `described` is the stores, the offers and the descriptions of food by description, or None.
    """
    if not offers:
        raise BuildError("there are no offers to process")
    more_stores, more_offers, descriptions = described or ([], [], [])
    kinds = {store["sample"] for store in [*stores, *more_stores]}
    if len(kinds) != 1:
        raise BuildError("sample prices and real prices must not be mixed")
    sample = kinds.pop()

    latest_day = max(last_day(offer) for offer in [*offers, *more_offers])
    accepted, suspicious = prices.split_suspicious(_with_the_food(offers, more_offers))
    products, unmatched = match(accepted, sample=sample)
    if not products:
        raise BuildError("no offer could be matched to a product")

    found = []
    more_accepted, _ = prices.split_suspicious(more_offers)
    for description in descriptions:
        rows = rows_for(description, more_accepted)
        # Nothing is shown until a store has had a price for it.
        if rows:
            text = description["text"]
            product = {
                "id": description["id"], "name": text[0].upper() + text[1:], "brand": None,
                "category": description["category"], "image_url": None, "described": True,
            }
            found.append((product, rows))
    covered = {
        (fitting["store_id"], fitting["sku"]): description["id"]
        # The first description that fits is the one named, so they are gone through backwards.
        for description in reversed(descriptions) if any(product["id"] == description["id"] for product, _ in found)
        for fitting in description["products"]
    }
    for product_id, rows in sorted(products.items()):
        product = {"id": product_id} | {
            field: _common(rows, field) for field in ("name", "brand", "category", "image_url")
        }
        if pack := _pack(rows):
            product["pack"] = pack
        # Matching keeps goods sold by weight apart from the same goods in packs, so this is the same in every row.
        if per := rows[0].get("price_per"):
            product["price_per"] = per
        places = {(row["store_id"], row["sku"]) for row in rows}
        # Only when the description has every store's price for it, so that nothing is lost by hiding it.
        if places <= covered.keys():
            product["covered_by"] = covered[min(places)]
        found.append((product, rows))

    files: dict[str, object] = {}
    search = []
    for product, rows in found:
        product["tags"] = tags_for(product["name"], product["category"], {row["url"] for row in rows}, _given_categories(rows))
        page, lowest = _page(product, rows, latest_day)
        files[f"products/{product['id']}.json"] = page
        # Every visitor loads the whole list, so it only has what is needed to search and to show the results.
        search.append({key: value for key, value in product.items() if key not in ("category", "image_url")} | {"lowest_ore": lowest})

    files["search.json"] = {"products": search}
    files["meta.json"] = {
        "api_version": API_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "latest_day": latest_day,
        "sample": sample,
        "stores": [{key: s[key] for key in ("id", "name", "branches")} for s in _all_stores(stores, more_stores)],
        "tags": public_tags(),
    }
    report = {
        "unmatched": unmatched,
        "suspicious": [
            {key: o[key] for key in ("date", "store_id", "branch_id", "sku", "name", "price_ore", "url")}
            for o in suspicious
        ],
    }
    return files, report


def publish(files: dict[str, object], root: Path) -> None:
    """Replace the published files only after all the new ones have been written."""
    root = Path(root)
    current = root / f"v{API_VERSION}"
    new, old = current.with_suffix(".new"), current.with_suffix(".old")
    for leftover in (new, old):
        shutil.rmtree(leftover, ignore_errors=True)
    for name, content in files.items():
        path = new / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if current.exists():
        current.rename(old)
    new.rename(current)
    shutil.rmtree(old, ignore_errors=True)
