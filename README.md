# Prissignalen: data processing

The second of three systems. It reads the Offers API from `prissignalen-collection`, matches the same product across stores, builds the price history and publishes the [Products API](API.md) for `prissignalen`.

## Run it

Needs Python 3.11 or newer, nothing else. Start the Offers API first (see the collection repository), then:

```
python -m processor build
python -m processor serve
```

The Products API is then at http://127.0.0.1:8002/v1/search.json. To read offers from somewhere else, add `--offers-url`.

Run the tests with `python -m pytest` (needs `pip install pytest`).

## Publishing

`.github/workflows/publish.yml` runs every day and on every change to `main`. It reads the `prices` branch of the private collection repository and publishes to https://fredrik-bit57.github.io/prissignalen-api/v1/meta.json.

- It needs a secret called `COLLECTION_TOKEN`: a fine-grained GitHub token that can only read the contents of `prissignalen-collection`. When the token expires, publishing stops until it is replaced.
- GitHub turns off the daily run after 60 days without any change to this repository. It is turned on again under Actions.

## How it decides

- **Same product:** the same EAN with a correct check digit. Without one, the same brand and part number. Names are never compared. Everything else goes to `review.json` for a person to look at, and is never guessed. A product with neither still gets a page of its own, with that one store's price over time.
- **Food by description:** with `--described-url`, descriptions such as "mellanmjölk, 1,5 liter" are published like products. Which products fit is decided in the collection system. Here each shop gets its cheapest one for each day.
- **Suspicious price:** below 30 percent or above 300 percent of what the shop charged over the last 14 days. It is left out and listed in `review.json`. A lasting change is accepted after about a week.
- **Tags:** only the predefined ones in [`processor/tags.toml`](processor/tags.toml), given by words in the product's name or by where the store keeps it. Add or change a tag there.
- **Lowest price:** the price of the product alone, without delivery. It skips shops that are out of stock. Member prices and "3 for 2" offers do not count.
- If anything goes wrong, the previously published files stay in place.
