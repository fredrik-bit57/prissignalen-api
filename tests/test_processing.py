import json
from datetime import date, timedelta

import pytest

from processor import prices
from processor.build import BuildError, build, publish
from processor.matching import normalise_ean

EAN = "2900000000018"
STORES = [{"id": s, "name": s.upper(), "sample": True, "branches": []} for s in ("a", "b")]
START = date(2026, 9, 1)


def offer(day=0, **changes):
    fields = dict(
        store_id="a", branch_id=None, sku="1", ean=EAN, name="Sak", brand=None, category="mat",
        url="https://example.com/1", image_url=None, price_ore=1000, shipping_ore=0, in_stock=True,
        member_price_ore=None, multibuy_quantity=None, multibuy_total_ore=None,
        pack_amount=None, pack_unit=None, date=(START + timedelta(days=day)).isoformat(),
    )
    return fields | changes


@pytest.mark.parametrize("raw, expected", [
    (EAN, EAN), (" 2900000000018 ", EAN), ("02900000000018", EAN),
    ("2900000000019", None), (None, None), ("", None), ("0000000000000", None), ("abc", None),
    ("012345678905", "0012345678905"), ("96385074", "0000096385074"),
])
def test_ean(raw, expected):
    assert normalise_ean(raw) == expected


def test_same_product_in_two_stores_becomes_one():
    files, _ = build(STORES, [offer(), offer(store_id="b", sku="X", price_ore=900)])
    assert len(files["search.json"]["products"]) == 1
    product = files[f"products/{EAN}.json"]
    assert [o["store_id"] for o in product["offers"]] == ["b", "a"]
    assert product["lowest_ore"] == 900


def test_delivery_counts_and_out_of_stock_does_not():
    rows = [
        offer(price_ore=1000, shipping_ore=0),
        offer(store_id="b", price_ore=900, shipping_ore=500),
    ]
    files, _ = build(STORES, rows)
    assert files[f"products/{EAN}.json"]["lowest_ore"] == 1000
    rows[0]["in_stock"] = False
    files, _ = build(STORES, rows)
    assert files[f"products/{EAN}.json"]["lowest_ore"] == 1400
    assert files[f"products/{EAN}/history.json"]["lowest"][0]["store_id"] == "b"


def test_typo_is_set_aside_but_a_lasting_change_is_accepted():
    rows = [offer(d) for d in range(10)] + [offer(10, price_ore=10)] + [offer(11)]
    accepted, suspicious = prices.split_suspicious(rows)
    assert [o["price_ore"] for o in suspicious] == [10]

    rows = [offer(d) for d in range(10)] + [offer(d, price_ore=200) for d in range(10, 30)]
    accepted, suspicious = prices.split_suspicious(rows)
    assert 0 < len(suspicious) < 14
    assert accepted[-1]["price_ore"] == 200


def test_old_offers_are_not_shown_as_current():
    now = prices.current_offers([offer(0, store_id="b"), offer(5)], offer(5)["date"])
    assert [o["store_id"] for o in now] == ["a"]


@pytest.mark.parametrize("price, level", [(900, "lower"), (1000, "usual"), (1100, "higher")])
def test_verdict(price, level):
    days = [{"date": offer(d)["date"], "lowest_ore": 1000} for d in range(20)]
    assert prices.verdict(price, days, offer(20)["date"])["level"] == level
    assert prices.verdict(price, days[-5:], offer(20)["date"])["level"] == "unknown"


def test_unit_price():
    assert prices.unit_price(6900, 450, "g") == {"ore": 15333, "per": "kg"}
    assert prices.unit_price(4200, 12, "st") == {"ore": 350, "per": "st"}
    assert prices.unit_price(4200, None, None) is None


def test_offers_without_a_valid_ean_go_to_review():
    _, report = build(STORES, [offer(), offer(store_id="b", sku="2", ean=None), offer(store_id="b", sku="3", ean="1")])
    assert {u["reason"] for u in report["unmatched"]} == {"no EAN", "wrong EAN"}


def test_sample_and_real_data_are_never_mixed():
    with pytest.raises(BuildError):
        build([STORES[0], STORES[1] | {"sample": False}], [offer()])


def test_publish_replaces_old_products(tmp_path):
    publish({"products/1.json": {}}, tmp_path)
    publish({"products/2.json": {"name": "Ägg"}}, tmp_path)
    assert not (tmp_path / "v1/products/1.json").exists()
    assert json.loads((tmp_path / "v1/products/2.json").read_text(encoding="utf-8")) == {"name": "Ägg"}
