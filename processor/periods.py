"""An offer that is the same day after day is kept once, with the first and last day it was seen.

`date` is the first day and `until` the last. An offer without `until` is for one day.
A day without a price always ends the period, so a gap in the history stays a gap.
"""

from collections.abc import Iterable, Iterator
from datetime import date, timedelta
from functools import lru_cache
from sys import intern


@lru_cache(maxsize=None)
def next_day(day: str) -> str:
    return (date.fromisoformat(day) + timedelta(days=1)).isoformat()


def last_day(offer: dict) -> str:
    return offer.get("until", offer["date"])


def days_of(offer: dict) -> Iterator[str]:
    day, last = offer["date"], last_day(offer)
    while day <= last:
        yield day
        day = next_day(day)


def by_day(offers: Iterable[dict]) -> list[dict]:
    """One offer for each day again."""
    return [offer | {"date": day, "until": day} for offer in offers for day in days_of(offer)]


class Joiner:
    """Takes the offers of one day after another, and keeps what is new."""

    def __init__(self):
        self.offers: list[dict] = []
        self._newest: dict[tuple, dict] = {}

    def add(self, offer: dict, day: str) -> None:
        key = offer["store_id"], offer["branch_id"], offer["sku"]
        # The time of day differs every day, and nothing here uses it.
        offer.pop("observed_at", None)
        before = self._newest.get(key)
        if before is not None:
            if next_day(before["until"]) == day and offer | {"date": before["date"], "until": before["until"]} == before:
                before["until"] = day
                return
            # Most of the text is the same as before, so it is only kept in memory once.
            offer = {name: before[name] if name in before and before[name] == value else value for name, value in offer.items()}
        offer = {intern(name): value for name, value in offer.items()} | {"date": day, "until": day}
        self._newest[key] = offer
        self.offers.append(offer)


def periods(days: Iterable[dict]) -> list[dict]:
    """Days in order become periods with `from` and `to`, as in the Products API."""
    found: list[dict] = []
    for day in days:
        what = {name: value for name, value in day.items() if name != "date"}
        if found and next_day(found[-1]["to"]) == day["date"] and found[-1] == {"from": found[-1]["from"], "to": found[-1]["to"]} | what:
            found[-1]["to"] = day["date"]
        else:
            found.append({"from": day["date"], "to": day["date"]} | what)
    return found
