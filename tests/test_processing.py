import json
import re
import subprocess
from datetime import date, timedelta

import pytest

from processor import prices
from processor.build import BuildError, build, publish
from processor.matching import normalise_ean
from processor.offers_client import OffersClient
from processor.tags import TAGS, tags_for

EAN = "2900000000018"
STORES = [{"id": s, "name": s.upper(), "sample": True, "branches": []} for s in ("a", "b")]
START = date(2026, 9, 1)


def offer(day=0, **changes):
    fields = dict(
        store_id="a", branch_id=None, sku="1", ean=EAN, name="Sak", brand=None, category="mat",
        url="https://example.com/1", image_url=None, price_ore=1000, shipping_ore=0, in_stock=True,
        member_price_ore=None, multibuy_quantity=None, multibuy_total_ore=None,
        pack_amount=None, pack_unit=None, source="store-website", date=(START + timedelta(days=day)).isoformat(),
    )
    return fields | changes


@pytest.mark.parametrize("raw, expected", [
    (EAN, EAN), (" 2900000000018 ", EAN), ("02900000000018", EAN),
    ("2900000000019", None), (None, None), ("", None), ("0000000000000", None), ("abc", None),
    ("012345678905", "0012345678905"), ("96385074", "0000096385074"),
])
def test_ean(raw, expected):
    assert normalise_ean(raw, store_codes=True) == expected


def test_a_stores_own_code_is_not_used_to_compare_real_stores():
    assert normalise_ean(EAN) is None
    assert normalise_ean("7310865001825") == "7310865001825"


def test_same_product_in_two_stores_becomes_one():
    files, _ = build(STORES, [offer(), offer(store_id="b", sku="X", price_ore=900)])
    assert len(files["search.json"]["products"]) == 1
    product = files[f"products/{EAN}.json"]
    assert [o["store_id"] for o in product["offers"]] == ["b", "a"]
    assert product["lowest_ore"] == 900


def test_neither_delivery_nor_out_of_stock_counts():
    rows = [
        offer(price_ore=1000, shipping_ore=0),
        offer(store_id="b", price_ore=900, shipping_ore=500),
    ]
    files, _ = build(STORES, rows)
    assert files[f"products/{EAN}.json"]["lowest_ore"] == 900
    assert "shipping_ore" not in files[f"products/{EAN}.json"]["offers"][0]
    rows[1]["in_stock"] = False
    files, _ = build(STORES, rows)
    assert files[f"products/{EAN}.json"]["lowest_ore"] == 1000
    assert files[f"products/{EAN}.json"]["history"]["lowest"][0]["store_id"] == "a"


def test_where_each_price_came_from_is_published_also_in_the_history():
    rows = [offer(0), offer(1), offer(2, source="oppen-prislapp")]
    files, _ = build(STORES, rows)
    page = files[f"products/{EAN}.json"]
    assert page["offers"][0]["source"] == "oppen-prislapp"
    for periods in (page["history"]["shops"][0]["periods"], page["history"]["lowest"]):
        assert [(p["from"][-2:], p["to"][-2:], p["source"]) for p in periods] == [
            ("01", "02", "store-website"), ("03", "03", "oppen-prislapp"),
        ]


def test_prices_saved_before_the_source_was_recorded(tmp_path):
    days = {"2026-12-27": {}, "2026-12-28": {"source": "store-website"}, "2026-12-29": {}}
    for day, extra in days.items():
        path = tmp_path / "v1" / "offers" / day / "a.jsonl"
        path.parent.mkdir(parents=True)
        row = offer(observed_at=day) | extra
        del row["date"]
        if "source" not in extra:
            del row["source"]
        path.write_text(json.dumps(row), encoding="utf-8")
    files = [{"date": day, "path": f"offers/{day}/a.jsonl"} for day in days]
    (tmp_path / "v1" / "index.json").write_text(json.dumps({"api_version": 1, "stores": [], "files": files}))
    _, offers = OffersClient(tmp_path.as_uri()).fetch()
    # A later price without one is not guessed at.
    assert [(o["date"], o["until"], o["source"]) for o in offers] == [
        ("2026-12-27", "2026-12-28", "store-website"), ("2026-12-29", "2026-12-29", None),
    ]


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
    assert {u["reason"] for u in report["unmatched"]} == {"no EAN or part number", "wrong EAN or a store's own code"}


def test_part_number_joins_a_store_without_ean_to_one_with():
    rows = [offer(brand="Exempel", mpn="EX-1000"), offer(store_id="b", ean=None, brand="EXEMPEL", mpn="ex 1000")]
    files, report = build(STORES, rows)
    assert len(files[f"products/{EAN}.json"]["offers"]) == 2
    assert report["unmatched"] == []


def test_part_number_alone_names_a_product_only_with_its_brand():
    rows = [offer(ean=None, brand="Exempel", mpn="EX-1000"), offer(store_id="b", ean=None, brand="Annan", mpn="EX-1000")]
    files, _ = build(STORES, rows)
    assert {p["id"] for p in files["search.json"]["products"]} == {"exempel-ex1000", "annan-ex1000"}
    _, report = build(STORES, [offer(), offer(store_id="b", ean=None, mpn="EX-1000")])
    assert len(report["unmatched"]) == 1


def test_part_number_shared_by_several_eans_is_not_guessed():
    rows = [
        offer(brand="Exempel", mpn="EX-1000"),
        offer(store_id="b", sku="2", ean="2900000000025", brand="Exempel", mpn="EX-1000"),
        offer(store_id="b", sku="3", ean=None, brand="Exempel", mpn="EX-1000"),
    ]
    _, report = build(STORES, rows)
    assert [u["reason"] for u in report["unmatched"]] == ["part number belongs to several EANs"]


def test_the_stores_own_unit_price_is_used_when_there_is_one():
    files, _ = build(STORES, [offer(pack_amount=450, pack_unit="g", unit_price_ore=2200, unit_price_per="kg")])
    assert files[f"products/{EAN}.json"]["offers"][0]["unit_price"] == {"ore": 2200, "per": "kg"}


def test_sample_and_real_data_are_never_mixed():
    with pytest.raises(BuildError):
        build([STORES[0], STORES[1] | {"sample": False}], [offer()])


def test_publish_replaces_old_products(tmp_path):
    publish({"products/1.json": {}}, tmp_path)
    publish({"products/2.json": {"name": "Ägg"}}, tmp_path)
    assert not (tmp_path / "v2/products/1.json").exists()
    assert json.loads((tmp_path / "v2/products/2.json").read_text(encoding="utf-8")) == {"name": "Ägg"}


def test_products_get_predefined_tags_only():
    url = "https://www.coop.se/handla/varor/mejeri-agg/mjolk/mellanmjolk/x-1/"
    files, _ = build(STORES, [offer(name="Färsk", url=url)])
    tags = files["search.json"]["products"][0]["tags"]
    assert tags == files[f"products/{EAN}.json"]["tags"] == ["mat", "mejeri", "mjolk"]
    assert set(tags) <= {tag["id"] for tag in files["meta.json"]["tags"]}


@pytest.mark.parametrize("name, category, expected", [
    ('LG 48" OLED 4K Smart TV (2026)', "elektronik", ["elektronik", "tv"]),
    ("Kabel USB-C 1 m", "elektronik", ["elektronik", "kablar", "usb"]),
    ("Väggfäste för TV", "elektronik", ["elektronik"]),
    ("Mjölkchoklad", "mat", ["mat"]),
    ("MJÖLK 3%", "mat", ["mat", "mejeri", "mjolk"]),
    ("Apple MacBook Pro 14 M5 Pro Chip / 1TB SSD", "elektronik", ["elektronik", "dator"]),
    ("Logitech G PRO X3 SUPERSTRIKE Trådlös Gaming-mus", "elektronik", ["elektronik", "datormus", "spel"]),
])
def test_tags_from_the_name(name, category, expected):
    assert tags_for(name, category, set()) == expected


# The same as in collector/offer.py, in prissignalen-collection.
CATEGORIES = ("elektronik", "mat", "klader", "hem", "bygg", "skonhet", "leksaker", "djur", "fritid")


def test_the_tag_list_has_no_mistakes():
    for tag_id, tag in TAGS.items():
        assert re.fullmatch(r"[a-z0-9-]+", tag_id)
        assert tag["name"] and tag["category"] in CATEGORIES
        assert set(tag) <= {"name", "category", "parent", "suggested", "words", "sections", "except"}
        assert tag.get("parent", "mat") in TAGS
    # Every kind of product has a tag that all of it gets, so nothing is left out of the categories.
    for category in CATEGORIES:
        assert tags_for("Sak", category, set())


DESCRIBED = {"id": "mjolk-1-liter", "text": "mjölk, 1 liter", "category": "mat", "products": [
    {"store_id": "a", "sku": "1"}, {"store_id": "a", "sku": "2"}, {"store_id": "c", "sku": "1"},
]}


def described(*offers):
    store = {"id": "c", "name": "C", "sample": True, "branches": [{"id": "x", "name": "X", "kind": "shop"}]}
    return [STORES[0], store], list(offers), [DESCRIBED]


def test_a_description_shows_each_shops_cheapest_and_which_it_was():
    milk = dict(brand="Coop", name="Mjölk")
    files, _ = build(STORES, [offer()], described(
        offer(**milk), offer(sku="2", price_ore=900, brand="Arla", name="Arla Mjölk"), offer(sku="3", price_ore=1, **milk),
        offer(1, price_ore=800, **milk), offer(1, sku="2", price_ore=700, in_stock=False, **milk),
        offer(1, store_id="c", branch_id="x", price_ore=850, **milk),
    ))
    page = files["products/mjolk-1-liter.json"]
    assert (page["name"], page["described"], page["lowest_ore"]) == ("Mjölk, 1 liter", True, 800)
    assert [(o["store_id"], o["price_ore"], o["product_name"]) for o in page["offers"]] == [
        ("a", 800, "Coop Mjölk"), ("c", 850, "Coop Mjölk"),
    ]
    days = page["history"]["lowest"]
    assert [(d["lowest_ore"], d["product_name"]) for d in days] == [(900, "Arla Mjölk"), (800, "Coop Mjölk")]
    assert files["search.json"]["products"][0]["id"] == "mjolk-1-liter"
    assert "mjolk" in files["search.json"]["products"][0]["tags"]
    assert [s["id"] for s in files["meta.json"]["stores"]] == ["a", "b", "c"]


def test_descriptions_leave_exact_products_as_they_were():
    alone, _ = build(STORES, [offer()])
    both, _ = build(STORES, [offer()], described(offer()))
    marked = alone[f"products/{EAN}.json"] | {"covered_by": "mjolk-1-liter"}
    assert both[f"products/{EAN}.json"] == marked
    assert "described" not in alone["search.json"]["products"][0]


def test_food_read_for_descriptions_is_exact_products_too():
    other = "2900000000025"
    files, _ = build(STORES, [offer()], described(
        offer(price_ore=1), offer(sku="9", ean=other, pack_amount=500, pack_unit="g"),
    ))
    listed = {p["id"]: p for p in files["search.json"]["products"]}
    assert listed[other]["pack"] == {"amount": 500, "unit": "g"}
    assert "covered_by" not in listed[other] and "pack" not in listed[EAN]
    # The store's own list goes first when a product is in both.
    assert listed[EAN]["lowest_ore"] == 1000


def test_a_description_without_prices_is_not_shown():
    files, _ = build(STORES, [offer()], described(offer(sku="9")))
    assert "products/mjolk-1-liter.json" not in files


def test_an_exact_product_that_a_description_covers_is_marked():
    def covered_by(*rows, more):
        files, _ = build(STORES, list(rows), described(*more))
        return files[f"products/{EAN}.json"].get("covered_by")

    assert covered_by(offer(), more=[offer()]) == "mjolk-1-liter"
    assert covered_by(offer(sku="9"), more=[offer()]) is None
    # Another store's price would be lost.
    assert covered_by(offer(), offer(store_id="b"), more=[offer()]) is None
    # The description is not shown yet.
    assert covered_by(offer(), more=[offer(sku="9")]) is None


def test_deposit_and_limit_are_passed_on_but_never_change_the_price():
    files, _ = build(STORES, [offer(store_id="a", deposit_ore=200, max_per_customer=2), offer(store_id="b")])
    first, second = files[f"products/{EAN}.json"]["offers"]
    assert (first["deposit_ore"], first["max_per_customer"], first["price_ore"]) == (200, 2, 1000)
    assert (second["deposit_ore"], second["max_per_customer"]) == (None, None)


def test_a_product_nobody_else_can_be_compared_with_has_a_page_of_its_own():
    rows = [offer(store_id="b", ean=None, sku=sku) for sku in ("929", "9-29")]
    files, report = build(STORES, [offer(), *rows])
    ids = {p["id"] for p in files["search.json"]["products"]}
    assert len(ids) == 3 and {EAN, "b--929"} < ids
    assert len(report["unmatched"]) == 2


def test_the_same_price_day_after_day_is_one_period_and_a_missing_day_is_a_gap(tmp_path):
    seen = {0: 1000, 1: 1000, 2: 1200, 4: 1200, 5: 1200}
    store_files = []
    for day, price in seen.items():
        row = offer(day, price_ore=price, observed_at=f"{day}")
        name = f"offers/{row.pop('date')}/a.jsonl"
        path = tmp_path / "part/v1" / name
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(row) + "\n", encoding="utf-8")
        store_files.append({"date": path.parent.name, "store_id": "a", "path": name})
    index = {"api_version": 1, "stores": STORES, "files": store_files}
    (tmp_path / "part/v1/index.json").write_text(json.dumps(index), encoding="utf-8")
    for command in (["init", "-q"], ["add", "."], ["-c", "user.name=a", "-c", "user.email=a@example.com", "commit", "-qm", "x"]):
        subprocess.run(["git", "-C", tmp_path, *command], check=True)

    for address in (f"file://{tmp_path}/part", f"git:{tmp_path}:part"):
        stores, offers = OffersClient(address).fetch()
        assert len(offers) == 3
        files, _ = build(stores, offers)
        page = files[f"products/{EAN}.json"]
        assert [(p["from"][-2:], p["to"][-2:], p["price_ore"]) for p in page["history"]["shops"][0]["periods"]] == [
            ("01", "02", 1000), ("03", "03", 1200), ("05", "06", 1200),
        ]
        assert [(p["from"][-2:], p["to"][-2:], p["lowest_ore"]) for p in page["history"]["lowest"]] == [
            ("01", "02", 1000), ("03", "03", 1200), ("05", "06", 1200),
        ]
        assert page["offers"][0]["observed_on"] == "2026-09-06"
        assert files["meta.json"]["latest_day"] == "2026-09-06"


def test_a_price_for_a_kilo_is_never_compared_with_a_price_for_one():
    ean = "7310865001825"
    files, _ = build(STORES, [
        offer(store_id="a", ean=ean), offer(store_id="a", sku="2", ean=ean, price_per="kg"), offer(store_id="b", ean=ean, price_per="kg"),
        # The code in the shop's own scales is not for other stores, but the product still has a page.
        offer(store_id="b", sku="3", ean="2300000000003", price_per="kg"),
    ])
    found = {p["id"]: p.get("price_per") for p in files["search.json"]["products"]}
    assert found == {ean: None, f"{ean}--kg": "kg", "b--3--kg": "kg"}
    assert [o["price_per"] for o in files[f"products/{ean}--kg.json"]["offers"]] == ["kg", "kg"]


def test_a_category_from_the_store_goes_before_our_guess():
    # The name would have given headphones. USB is our own tag, so it is still guessed.
    assert tags_for("Hörlurar med USB", "elektronik", set(), ["hogtalare", "egen-kategori"]) == ["elektronik", "hogtalare", "usb"]
    assert tags_for("Schampo", "mat", set(), ["hygien"]) == ["hygien"]
    assert tags_for("Mjölk", "mat", set(), ["egen-kategori", "usb"]) == tags_for("Mjölk", "mat", set())
    files, _ = build(STORES, [offer(store_id="a", name="WH-1", store_categories=["mjolk"]), offer(store_id="b")])
    assert files["search.json"]["products"][0]["tags"] == ["mat", "mejeri", "mjolk"]


def test_a_removed_store_is_never_read(tmp_path):
    stores = [{"id": store, "name": store, "sample": False, "branches": []} for store in ("butiken", "coop")]
    files = [{"date": "2026-12-30", "store_id": "coop", "path": "offers/2026-12-30/coop.jsonl"}]
    (tmp_path / "v1").mkdir()
    (tmp_path / "v1/index.json").write_text(json.dumps({"api_version": 1, "stores": stores, "files": files}))
    # The file is not even there, so reading it would fail.
    found, offers = OffersClient(tmp_path.as_uri()).fetch()
    assert [store["id"] for store in found] == ["butiken"]
    assert offers == []
