# Products API, version 2

Read by the website, and meant to be open to anyone. All files are JSON. All money is in öre, as whole numbers, including VAT.

| Address | Answers |
| --- | --- |
| `/v2/meta.json` | When the data was made, its newest day, the stores, every tag, and `sample` |
| `/v2/search.json` | Every product, with `id`, `name`, `brand`, `tags` and `lowest_ore`, and `described`, `covered_by`, `pack` and `price_per` when they apply |
| `/v2/products/{id}.json` | One product, today's offers, whether the price is unusual, and its price history |
| `/stamps/index.txt` | Names of the files that show the collected prices are unchanged: a list of fingerprints for each day, and its [OpenTimestamps](https://opentimestamps.org) stamp (`.ots`) |

When `sample` is true, all prices are made up, and anything that shows them must say so.

`id` is the product's EAN as 13 digits, or brand and part number such as `exempel-ex1000` when no store gives an EAN. Without either it is the store and its article number, such as `butiken--929`, and only that store's price is shown. Such an `id` changes if a store later gives the EAN. Shops are given as `store_id` and, when prices differ between places, `branch_id`. Their names are in `meta.json`, where a branch's `kind` is `shop` or `delivery_area`.

## Product

- `described`: true when the product is a description, such as "Mellanmjölk, 1,5 liter", and left out otherwise. Its `id` is made from the text. Each shop's price is then for the cheapest product that fits, and `product_name` in offers and history says which one it was that day.
- `covered_by`: the `id` of a description that this exact product fits, and left out otherwise. The site leaves such products out of its lists.
- `pack`: the size, as `amount` and `unit` (`g`, `ml` or `st`), and left out when it is not known. Many foods have the same name, so the site shows the brand and size beside it.
- `price_per`: `kg`, `l` or `m` when the product is sold by weight, volume or length, and left out otherwise. All its prices are then for one kilo, litre or metre. Its `id` ends with `--kg`, `--l` or `--m`.
- `tags`: ids of the product's tags, such as `["mat", "mjolk"]`. They are the categories suggested to stores with [Öppen prislapp](https://prissignalen.se/oppen-prislapp/kategorier.html) and a few of our own. They come from the store when it gives them, and are otherwise guessed from the name. Their names, the order to show them in, and the wider tag (`parent`) of those that have one, are in `meta.json`. A tag there can be without products.
- `lowest_ore`: lowest `price_ore` among shops that do not say the product is out of stock, or null.
- `verdict.level`: `lower`, `usual`, `higher` or `unknown`. Compares `lowest_ore` with `usual_ore`, the median lowest price over up to 90 earlier days. Within 5 percent is `usual`. Fewer than 14 earlier days gives `unknown`.
- `offers`: cheapest first, out of stock last. Offers more than two days older than the newest data are left out.

## History

`history` in a product holds periods, not days. In a period, everything was the same every day from `from` through `to`. Days in no period have no price, because the product was not seen, or for `lowest` was out of stock everywhere.

- `lowest`: the lowest price among shops that had the product in stock: `lowest_ore`, `store_id`, `branch_id` and `source`, and `product_name` for a description.
- `shops`: for each `store_id` and `branch_id`, its `periods` with `price_ore`, `in_stock` and `source`, and `product_name` for a description.

## Offer

- `price_ore`: the ordinary price for one, or for a kilo, litre or metre when `price_per` says so. Delivery is never included.
- `price_per`: `kg`, `l`, `m` or null, the same as for the product.
- `source`: where the price came from. `oppen-prislapp` means that the store publishes it itself through [Öppen prislapp](https://prissignalen.se/oppen-prislapp/), and `store-website` that we read it from the store's website. It is `sample` for made-up prices, and null when not known. It is given for each price in the history too, because a store can change over time.
- `unit_price`: comparison price, `ore` per `kg`, `l` or `st`, or null.
- `member_price_ore`, `multibuy_quantity`, `multibuy_total_ore`: conditional prices. They never affect the lowest price.
- `deposit_ore`: deposit (pant) paid on top of the price, or null. It is not part of `price_ore`.
- `max_per_customer`: how many a customer may buy at this price, or null.
- `observed_on`: the day the price was read.

New optional fields can be added within version 2. Removing a field or changing what one means needs version 3.

Version 1 was used on 25 and 26 December 2026. It had one entry for each day in the history, in a file of its own, which became too large for stores with many products.
