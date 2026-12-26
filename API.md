# Products API, version 1

Read by the website, and meant to be open to anyone. All files are JSON. All money is in öre, as whole numbers, including VAT.

| Address | Answers |
| --- | --- |
| `/v1/meta.json` | When the data was made, its newest day, the stores, every tag, and `sample` |
| `/v1/search.json` | Every product, with name, brand, category, tags and lowest price now |
| `/v1/products/{id}.json` | One product, today's offers and whether the price is unusual |
| `/v1/products/{id}/history.json` | Lowest price per day, and every shop's price per day |
| `/stamps/index.txt` | Names of the files that show the collected prices are unchanged: a list of fingerprints for each day, and its [OpenTimestamps](https://opentimestamps.org) stamp (`.ots`) |

When `sample` is true, all prices are made up, and anything that shows them must say so.

`id` is the product's EAN as 13 digits, or brand and part number such as `exempel-ex1000` when no store gives an EAN. Without either it is the store and its article number, such as `butiken--929`, and only that store's price is shown. Such an `id` changes if a store later gives the EAN. Shops are given as `store_id` and, when prices differ between places, `branch_id`. Their names are in `meta.json`, where a branch's `kind` is `shop` or `delivery_area`.

## Product

- `described`: true when the product is a description, such as "Mellanmjölk, 1,5 liter", and left out otherwise. Its `id` is made from the text. Each shop's price is then for the cheapest product that fits, and `product_name` in offers and history says which one it was that day.
- `covered_by`: the `id` of a description that this exact product fits, and left out otherwise. The site leaves such products out of its lists.
- `tags`: ids of the product's tags, such as `["mat", "mjolk"]`. Their names, and the order to show them in, are in `meta.json`. A tag there can be without products.
- `lowest_ore`: lowest `price_ore` among shops that do not say the product is out of stock, or null.
- `verdict.level`: `lower`, `usual`, `higher` or `unknown`. Compares `lowest_ore` with `usual_ore`, the median lowest price over up to 90 earlier days. Within 5 percent is `usual`. Fewer than 14 earlier days gives `unknown`.
- `offers`: cheapest first, out of stock last. Offers more than two days older than the newest data are left out.

## Offer

- `price_ore`: the ordinary price for one. Delivery is never included.
- `total_ore`, `shipping_ore`: left from when delivery was counted, until 26 December 2026. `total_ore` is now the same as `price_ore`, and `shipping_ore` is always null.
- `unit_price`: comparison price, `ore` per `kg`, `l` or `st`, or null.
- `member_price_ore`, `multibuy_quantity`, `multibuy_total_ore`: conditional prices. They never affect the lowest price.
- `deposit_ore`: deposit (pant) paid on top of the price, or null. It is not part of `price_ore`.
- `max_per_customer`: how many a customer may buy at this price, or null.
- `observed_on`: the day the price was read.

New optional fields can be added within version 1. Removing a field or changing what one means needs version 2.
