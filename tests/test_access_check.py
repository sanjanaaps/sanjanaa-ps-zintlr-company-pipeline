import io
from urllib import error
import pytest
from scripts import access_check


def test_basic_check_fails_closed_on_network_error():
    called = []
    def fetch(url):
        called.append(url)
        return {"url": url, "status": None, "error": "connection refused"}, ""
    results, outcome = access_check.basic_check(fetch)
    assert called == [access_check.ORIGIN + "/robots.txt"]
    assert "skipped" in outcome


def test_basic_check_obeys_rules_and_spaces_requests(monkeypatch):
    calls, sleeps = [], []
    monkeypatch.setattr(access_check.time, "sleep", sleeps.append)
    def fetch(url):
        calls.append(url)
        if url.endswith("/robots.txt"):
            return {"url": url, "status": 200}, "User-agent: *\nDisallow: /companies$\nCrawl-delay: 2"
        return {"url": url, "status": 200}, "<html>Listing</html>"
    access_check.basic_check(fetch)
    assert access_check.TARGETS[0] not in calls
    assert access_check.TARGETS[1] in calls
    assert sleeps == [2]


@pytest.mark.parametrize("status", [401, 403, 429])
def test_basic_stops_on_access_restriction(monkeypatch, status):
    monkeypatch.setattr(access_check.time, "sleep", lambda _: None)
    calls = []
    def fetch(url):
        calls.append(url)
        return ({"url": url, "status": 200}, "User-agent: *\nAllow: /") if url.endswith("robots.txt") else ({"url": url, "status": status}, "")
    _, outcome = access_check.basic_check(fetch)
    assert len(calls) == 2
    assert "stopped" in outcome


@pytest.mark.parametrize("exception,expected", [
    (error.URLError("network unavailable"), "URLError"),
    (error.HTTPError("https://www.zaubacorp.com/robots.txt", 403, "Forbidden", {}, io.BytesIO(b"denied")), "HTTPError"),
])
def test_urllib_distinguishes_network_and_http_errors(monkeypatch, exception, expected):
    class Opener:
        def open(self, *args, **kwargs):
            raise exception
    monkeypatch.setattr(access_check.request, "build_opener", lambda *_: Opener())
    result, body = access_check.urllib_fetch(access_check.ORIGIN + "/robots.txt")
    assert result["error_type"] == expected
    if expected == "HTTPError":
        assert result["status"] == 403
        assert body == "denied"
    else:
        assert result["status"] is None
