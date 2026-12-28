"""Client tests. They use a real local HTTP server, not a mocked library."""

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from src.config import Endpoint, Settings
from src.ingestion.client import (
    FetchError, OfflineClient, Ontario511Client, RateLimiter, validate_records,
)

KEY = "secret-test-key"
EVENTS = Endpoint("events", "v2/get/event", 300)


class NoLimit:
    def wait(self):
        pass


@pytest.fixture
def server():
    """Serve a scripted list of (status, body, headers) and record the requests."""
    script, seen = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            status, body, headers = script.pop(0)
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}/api", script, seen
    httpd.shutdown()


def make_client(base_url, tmp_path, attempts=3):
    waits = []
    settings = Settings(base_url, 2, attempts, 5, 8, 60, tmp_path, tmp_path / "x.db", 1800, (EVENTS,))
    return Ontario511Client(settings, KEY, sleep=waits.append, limiter=NoLimit()), waits


def test_success_sends_key_to_documented_path(server, tmp_path):
    url, script, seen = server
    script.append((200, '[{"ID": 1}]', {}))
    client, _ = make_client(url, tmp_path)
    result = client.fetch(EVENTS)
    assert result.records == [{"ID": 1}] and result.attempts == 1
    assert seen[0].startswith("/api/v2/get/event?") and f"key={KEY}" in seen[0]


def test_retries_with_growing_waits(server, tmp_path):
    url, script, _ = server
    script += [(503, "", {}), (500, "", {}), (200, "[]", {})]
    client, waits = make_client(url, tmp_path)
    assert client.fetch(EVENTS).attempts == 3
    assert 4 <= waits[0] <= 6 and 8 <= waits[1] <= 12


def test_honours_retry_after(server, tmp_path):
    url, script, _ = server
    script += [(429, "", {"Retry-After": "42"}), (200, "[]", {})]
    client, waits = make_client(url, tmp_path)
    client.fetch(EVENTS)
    assert waits == [42]


def test_bad_key_is_not_retried(server, tmp_path):
    url, script, seen = server
    script.append((401, "", {}))
    client, _ = make_client(url, tmp_path)
    with pytest.raises(FetchError, match="check your API key") as caught:
        client.fetch(EVENTS)
    assert caught.value.http_status == 401 and len(seen) == 1


@pytest.mark.parametrize("body", ["<html>Maintenance</html>", '{"error": "x"}', "[1, 2]"])
def test_wrong_structure_fails_after_all_attempts(server, tmp_path, body):
    url, script, _ = server
    script += [(200, body, {})] * 3
    client, _ = make_client(url, tmp_path)
    with pytest.raises(FetchError, match="Invalid response") as caught:
        client.fetch(EVENTS)
    assert caught.value.attempts == 3


def test_key_never_reaches_errors_or_logs(tmp_path, caplog):
    client, _ = make_client("http://127.0.0.1:1/api", tmp_path, attempts=2)
    with caplog.at_level(logging.DEBUG), pytest.raises(FetchError) as caught:
        client.fetch(EVENTS)
    ours = [r.getMessage() for r in caplog.records if r.name.startswith("src")]
    assert ours and all(KEY not in message for message in ours)
    assert KEY not in str(caught.value) and "***" in str(caught.value)


def test_rate_limiter_never_exceeds_window():
    now = [0.0]
    limiter = RateLimiter(3, 60, clock=lambda: now[0],
                          sleep=lambda s: now.__setitem__(0, now[0] + s))
    times = []
    for _ in range(10):
        limiter.wait()
        times.append(now[0])
        now[0] += 1
    for start in times:
        assert sum(start <= t < start + 60 for t in times) <= 3


def test_offline_client(tmp_path):
    (tmp_path / "events.json").write_text(json.dumps([{"ID": 1}]))
    assert OfflineClient(tmp_path).fetch(EVENTS).records == [{"ID": 1}]
    with pytest.raises(FetchError):
        OfflineClient(tmp_path).fetch(Endpoint("cameras", "x", 60))


def test_validate_records_rejects_object():
    with pytest.raises(ValueError):
        validate_records({"a": 1})
