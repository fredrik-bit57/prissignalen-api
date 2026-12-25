"""Turns offers into the files of the Products API."""

import json
import shutil
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from processor import prices
from processor.matching import match
from processor.tags import public_tags, tags_for

API_VERSION = 1


class BuildError(Exception):
    pass


def _common(rows: list[dict], field: str):
    """The value most shops agree on in the newest data."""
    newest = max(row["date"] for row in rows)
    values = [row[field] for row in rows if row["date"] == newest and row[field] is not None]
    return Counter(sorted(values)).most_common(1)[0][0] if values else None


def _offer_view(offer: dict) -> dict:
    view = {
        key: offer[key]
        for key in (
            "store_id", "branch_id", "url", "price_ore", "shipping_ore",
            "in_stock", "member_price_ore", "multibuy_quantity", "multibuy_total_ore",
        )
    }
    view["total_ore"] = prices.total(offer)
    if offer.get("unit_price_ore"):
        view["unit_price"] = {"ore": offer["unit_price_ore"], "per": offer["unit_price_per"]}
    else:
        view["unit_price"] = prices.unit_price(offer["price_ore"], offer["pack_amount"], offer["pack_unit"])
    view["observed_on"] = offer["date"]
    return view


def build(stores: list[dict], offers: list[dict]) -> tuple[dict[str, object], dict]:
    """Return the public files by path, and a private report of everything that needs a look."""
    if not offers:
        raise BuildError("there are no offers to process")
    kinds = {store["sample"] for store in stores}
    if len(kinds) != 1:
        raise BuildError("sample prices and real prices must not be mixed")
    sample = kinds.pop()

    latest_day = max(offer["date"] for offer in offers)
    accepted, suspicious = prices.split_suspicious(offers)
    products, unmatched = match(accepted, sample=sample)
    if not products:
        raise BuildError("no offer could be matched to a product")

    files: dict[str, object] = {}
    search = []
    for product_id, rows in sorted(products.items()):
        now = prices.current_offers(rows, latest_day)
        days = prices.history(rows)
        available = [o for o in now if o["in_stock"] is not False]
        lowest = prices.total(available[0]) if available else None

        by_shop = defaultdict(list)
        for row in sorted(rows, key=lambda o: o["date"]):
            by_shop[row["store_id"], row["branch_id"]].append(
                {"date": row["date"], "total_ore": prices.total(row), "in_stock": row["in_stock"]}
            )

        product = {
            "id": product_id,
            "name": _common(rows, "name"),
            "brand": _common(rows, "brand"),
            "category": _common(rows, "category"),
            "image_url": _common(rows, "image_url"),
        }
        product["tags"] = tags_for(product["name"], product["category"], {row["url"] for row in rows})
        files[f"products/{product_id}.json"] = product | {
            "lowest_ore": lowest,
            "verdict": prices.verdict(lowest, days, latest_day),
            "offers": [_offer_view(o) for o in now],
        }
        files[f"products/{product_id}/history.json"] = {
            "id": product_id,
            "lowest": days,
            "shops": [
                {"store_id": store, "branch_id": branch, "days": shop_days}
                for (store, branch), shop_days in sorted(by_shop.items(), key=lambda i: (i[0][0], i[0][1] or ""))
            ],
        }
        search.append(product | {"lowest_ore": lowest})

    files["search.json"] = {"products": search}
    files["meta.json"] = {
        "api_version": API_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "latest_day": latest_day,
        "sample": sample,
        "stores": [{key: s[key] for key in ("id", "name", "branches")} for s in stores],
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
    new, old = root / "v1.new", root / "v1.old"
    for leftover in (new, old):
        shutil.rmtree(leftover, ignore_errors=True)
    for name, content in files.items():
        path = new / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if (root / "v1").exists():
        (root / "v1").rename(old)
    new.rename(root / "v1")
    shutil.rmtree(old, ignore_errors=True)
