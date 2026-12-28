"""HTTP client for Ontario 511 with rate limiting, retries and key redaction."""

from __future__ import annotations

import json
import logging
import random
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from src.config import Endpoint, Settings

log = logging.getLogger(__name__)

RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_RETRY_AFTER_SECONDS = 300


class FetchError(RuntimeError):
    """A poll failed. The message never contains the API key."""

    def __init__(self, message: str, http_status: int | None = None, attempts: int = 1):
        super().__init__(message)
        self.http_status = http_status
        self.attempts = attempts


@dataclass(frozen=True)
class FetchResult:
    """A validated response."""

    records: list[dict[str, Any]]
    http_status: int
    attempts: int


class RateLimiter:
    """Allow at most max_calls in any rolling window of per_seconds."""

    def __init__(
        self,
        max_calls: int,
        per_seconds: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.max_calls = max_calls
        self.per_seconds = per_seconds
        self._clock = clock
        self._sleep = sleep
        self._calls: deque[float] = deque()

    def wait(self) -> None:
        """Block until one more call is allowed, then count it."""
        while True:
            now = self._clock()
            while self._calls and now - self._calls[0] >= self.per_seconds:
                self._calls.popleft()
            if len(self._calls) < self.max_calls:
                self._calls.append(now)
                return
            self._sleep(self.per_seconds - (now - self._calls[0]))


def validate_records(payload: Any) -> list[dict[str, Any]]:
    """Every 511 endpoint is documented as a list of objects. Reject anything else."""
    if not isinstance(payload, list):
        raise ValueError(f"expected a list of records, got {type(payload).__name__}")
    if not all(isinstance(item, dict) for item in payload):
        raise ValueError("expected every record to be an object")
    return payload


class Ontario511Client:
    """Fetch one endpoint at a time from the live API."""

    def __init__(
        self,
        settings: Settings,
        api_key: str,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
        limiter: RateLimiter | None = None,
    ):
        self._settings = settings
        self._key = api_key
        self._session = session or requests.Session()
        self._sleep = sleep
        self._limiter = limiter or RateLimiter(
            settings.max_calls, settings.per_seconds, sleep=sleep
        )

    def _redact(self, text: str) -> str:
        """The key travels in the URL, so library errors can contain it."""
        return text.replace(self._key, "***")

    def _delay(self, attempt: int, response: requests.Response | None) -> float:
        """Use the server's Retry-After if given, otherwise exponential backoff."""
        if response is not None:
            header = response.headers.get("Retry-After", "")
            if header.isdigit():
                return min(int(header), MAX_RETRY_AFTER_SECONDS)
        base = self._settings.backoff_base_seconds * 2 ** (attempt - 1)
        return base * random.uniform(0.8, 1.2)

    def fetch(self, endpoint: Endpoint) -> FetchResult:
        """Return validated records, or raise FetchError after the last attempt."""
        url = f"{self._settings.base_url}/{endpoint.path}"
        params = {"key": self._key, "format": "json", "lang": "en"}
        limit = self._settings.max_attempts

        for attempt in range(1, limit + 1):
            self._limiter.wait()
            response = None
            try:
                response = self._session.get(
                    url, params=params, timeout=self._settings.timeout_seconds
                )
                status = response.status_code
                if status == 200:
                    records = validate_records(response.json())
                    return FetchResult(records, status, attempt)
                message = f"HTTP {status}"
                if status not in RETRY_STATUS:
                    hint = " (check your API key)" if status in (401, 403) else ""
                    raise FetchError(message + hint, status, attempt)
            except (requests.ConnectionError, requests.Timeout) as error:
                status = None
                message = f"{type(error).__name__}: {self._redact(str(error))}"
            except ValueError as error:  # invalid JSON or unexpected structure
                message = f"Invalid response: {self._redact(str(error))}"

            if attempt == limit:
                raise FetchError(message, status, attempt)
            delay = self._delay(attempt, response)
            log.warning(
                "%s attempt %d of %d failed (%s). Retrying in %.0f s.",
                endpoint.name, attempt, limit, message, delay,
            )
            self._sleep(delay)
        raise AssertionError("unreachable")


class OfflineClient:
    """Return the sample files, so the pipeline runs without a key or network."""

    def __init__(self, sample_dir: Path):
        self._dir = sample_dir

    def fetch(self, endpoint: Endpoint) -> FetchResult:
        """Read <endpoint>.json from the sample folder."""
        path = self._dir / f"{endpoint.name}.json"
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            return FetchResult(validate_records(payload), 200, 1)
        except (OSError, ValueError) as error:
            raise FetchError(f"Sample file problem: {error}") from error
