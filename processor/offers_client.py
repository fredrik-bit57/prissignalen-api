"""Reads the Offers API. This is the only place that knows where offers come from."""

import json
from urllib.request import urlopen

SUPPORTED_VERSION = 1


class OffersApiError(Exception):
    pass


class OffersClient:
    def __init__(self, base_url: str, timeout: float = 30):
        self._base = base_url.rstrip("/")
        self._timeout = timeout

    def _get(self, path: str) -> str:
        try:
            with urlopen(f"{self._base}/v1/{path}", timeout=self._timeout) as response:
                return response.read().decode("utf-8")
        except OSError as error:
            raise OffersApiError(f"could not read {path} from {self._base}: {error}") from error

    def fetch(self) -> tuple[list[dict], list[dict]]:
        """Return every store and every offer. Each offer also gets its collection `date`."""
        index = json.loads(self._get("index.json"))
        if index["api_version"] != SUPPORTED_VERSION:
            raise OffersApiError(f"Offers API version {index['api_version']} is not supported")
        offers = []
        for file in index["files"]:
            for line in self._get(file["path"]).splitlines():
                offers.append(json.loads(line) | {"date": file["date"]})
        return index["stores"], offers

    def descriptions(self) -> list[dict]:
        """What visitors can look up by description, and which products fit."""
        answer = json.loads(self._get("descriptions.json"))
        if answer["api_version"] != SUPPORTED_VERSION:
            raise OffersApiError(f"descriptions version {answer['api_version']} is not supported")
        return answer["descriptions"]
