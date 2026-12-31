"""Reads the Offers API. This is the only place that knows where offers come from."""

import json
import subprocess
from urllib.request import urlopen

from processor.periods import Joiner

SUPPORTED_VERSION = 1

# Offers say where their price came from since this day. Until then no store had joined Öppen prislapp,
# so every real price saved without it was read from a store's website.
LAST_DAY_WITHOUT_SOURCE = "2026-12-27"

# Taken out of everything public on 2026-12-31: their stated terms forbid copying, or ask more of automated
# visitors than we do. The collection keeps the days it had saved, so they must be left out here.
REMOVED_STORES = frozenset({"coop", "ikea", "byggmax", "sportamore"})


class OffersApiError(Exception):
    pass


class OffersClient:
    """Reads from an address, or from `git:FOLDER` or `git:FOLDER:PART`: the newest commit in a git repository.

    A year of prices from one large store is about 10 GB as files, but only some hundred MB inside git.
    """

    def __init__(self, base_url: str, timeout: float = 30):
        self._base = base_url.rstrip("/")
        self._timeout = timeout

    def _get(self, path: str) -> str:
        if self._base.startswith("git:"):
            _, folder, *part = self._base.split(":")
            name = "/".join([*part, "v1", path])
            done = subprocess.run(["git", "-C", folder, "show", f"HEAD:{name}"], capture_output=True)
            if done.returncode:
                raise OffersApiError(f"could not read {name} from {folder}: {done.stderr.decode().strip()}")
            return done.stdout.decode("utf-8")
        try:
            with urlopen(f"{self._base}/v1/{path}", timeout=self._timeout) as response:
                return response.read().decode("utf-8")
        except OSError as error:
            raise OffersApiError(f"could not read {path} from {self._base}: {error}") from error

    def fetch(self) -> tuple[list[dict], list[dict]]:
        """Return every store and every offer. Each offer also gets `date` and `until`, the first and last day it was the same."""
        index = json.loads(self._get("index.json"))
        if index["api_version"] != SUPPORTED_VERSION:
            raise OffersApiError(f"Offers API version {index['api_version']} is not supported")
        joiner = Joiner()
        for file in sorted(index["files"], key=lambda file: file["date"]):
            if file.get("store_id") in REMOVED_STORES:
                continue
            for line in self._get(file["path"]).splitlines():
                offer = json.loads(line)
                if "source" not in offer:
                    offer["source"] = "store-website" if file["date"] <= LAST_DAY_WITHOUT_SOURCE else None
                joiner.add(offer, file["date"])
        return [store for store in index["stores"] if store["id"] not in REMOVED_STORES], joiner.offers

    def descriptions(self) -> list[dict]:
        """What visitors can look up by description, and which products fit."""
        answer = json.loads(self._get("descriptions.json"))
        if answer["api_version"] != SUPPORTED_VERSION:
            raise OffersApiError(f"descriptions version {answer['api_version']} is not supported")
        return answer["descriptions"]
