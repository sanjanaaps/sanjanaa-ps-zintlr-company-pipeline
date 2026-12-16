from dataclasses import replace
from types import SimpleNamespace
import pytest
import requests
from company_pipeline.config import Settings
from company_pipeline.scraper import RespectfulClient, PageUnavailable, ScrapeStopped, scrape, read_json
from company_pipeline.robots import RobotsPolicy


class Clock:
    def __init__(self):
        self.time = 0

    def sleep(self, seconds):
        self.time += seconds

    def now(self):
        return self.time


class Session:
    def __init__(self, responses, clock):
        self.responses = iter(responses)
        self.headers = {}
        self.calls = []
        self.clock = clock

    def get(self, url, **kwargs):
        self.calls.append((url, self.clock.now(), kwargs))
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response

    def close(self):
        pass


def response(status=200, text="<html>OK</html>", **headers):
    return SimpleNamespace(status_code=status, text=text, headers=headers)


def client_with(responses):
    clock = Clock()
    session = Session(responses, clock)
    client = RespectfulClient(Settings(), session, clock.sleep, clock.now)
    client.policy = RobotsPolicy("User-agent: *\nAllow: /", "CompanyPipeline/1.0")
    return client, session


def test_retries_redirects_and_requests_are_throttled():
    client, session = client_with([response(500), response(302, Location="/next"), response(), response()])
    assert client.get("https://www.zaubacorp.com/start")[0].endswith("/next")
    client.get("https://www.zaubacorp.com/another")
    times = [call[1] for call in session.calls]
    assert all(b - a >= 1 for a, b in zip(times, times[1:]))
    assert client.stats["retries"] == 1
    assert all(call[2]["allow_redirects"] is False for call in session.calls)


def test_retry_after_honored():
    client, session = client_with([response(429, **{"Retry-After": "10"}), response()])
    client.get("https://www.zaubacorp.com/a")
    assert session.calls[1][1] - session.calls[0][1] >= 10


def test_rate_limit_slows_retries_and_later_pages():
    client, session = client_with([response(429), response(), response()])
    client.get("https://www.zaubacorp.com/a")
    client.get("https://www.zaubacorp.com/b")
    assert client.interval == 40
    times = [call[1] for call in session.calls]
    assert all(b - a >= 40 for a, b in zip(times, times[1:]))


def test_retry_after_date_honored():
    from datetime import datetime, timedelta, timezone
    from email.utils import format_datetime
    retry_at = datetime.now(timezone.utc) + timedelta(seconds=90)
    client, session = client_with([
        response(429, **{"Retry-After": format_datetime(retry_at)}), response(),
    ])
    client.get("https://www.zaubacorp.com/a")
    assert session.calls[1][1] - session.calls[0][1] >= 88


def test_long_retry_after_stops_instead_of_retrying_early():
    client, session = client_with([response(429, **{"Retry-After": "600"})])
    with pytest.raises(ScrapeStopped):
        client.get("https://www.zaubacorp.com/a")
    assert len(session.calls) == 1


@pytest.mark.parametrize("blocked", [response(403), response(200, "Verify you are human")])
def test_block_stops_without_bypass(blocked):
    client, session = client_with([blocked])
    with pytest.raises(ScrapeStopped):
        client.get("https://www.zaubacorp.com/a")
    assert len(session.calls) == 1


def test_robots_fail_closed():
    client, session = client_with([requests.ConnectionError("offline")] * 3)
    with pytest.raises(ScrapeStopped, match="robots permission"):
        client.load_robots()
    assert len(session.calls) == 3


def test_redirect_cannot_escape_robots():
    client, session = client_with([response(302, Location="/private")])
    client.policy = RobotsPolicy("User-agent: *\nDisallow: /private", "CompanyPipeline/1.0")
    with pytest.raises(PageUnavailable, match="Disallowed"):
        client.get("https://www.zaubacorp.com/public")
    assert len(session.calls) == 1


def test_scrape_checkpoint_partial_and_no_network_on_replay(tmp_path, monkeypatch, raw):
    html = "<table>" + "".join(f"<tr><td>{f['label']}</td><td>{f['value']}</td></tr>" for f in raw["fields"]) + "</table>"
    client, session = client_with([
        response(200, "User-agent: *\nAllow: /"), response(200, html), response(403),
    ])
    monkeypatch.setattr("company_pipeline.scraper.RespectfulClient", lambda _: client)
    settings = replace(Settings(), artifact_dir=tmp_path, target=2,
                       seed_urls=(raw["source_url"],), start_urls=("https://www.zaubacorp.com/companies-ZA-1",))
    manifest = scrape(settings, "test-run")
    state = read_json(manifest["path"])
    assert manifest["count"] == 1
    assert state["report"]["partial"] is True
    assert "HTTP 403" in state["report"]["stop_reason"]
    assert state["records"][0]["raw_html"] == html
    assert state["records"][0]["fields"][0]["value"] == raw["fields"][0]["value"]
    assert scrape(settings, "test-run") == manifest
    assert len(session.calls) == 3


@pytest.mark.parametrize("interval", [0, .9, float("nan"), float("inf")])
def test_rate_limit_cannot_be_disabled(interval):
    with pytest.raises(ValueError):
        Settings(interval=interval)


def test_unexpected_parser_failure_requeues_current_url(tmp_path, monkeypatch, raw):
    from company_pipeline.parser import parse_profile as real_parser
    html = "<table>" + "".join(f"<tr><td>{f['label']}</td><td>{f['value']}</td></tr>" for f in raw["fields"]) + "</table>"
    settings = replace(Settings(), artifact_dir=tmp_path, target=1,
                       seed_urls=(raw["source_url"],), start_urls=())

    def new_client(_):
        client, _session = client_with([response(200, "User-agent: *\nAllow: /"), response(200, html)])
        return client

    def broken_parser(_):
        raise RuntimeError("unexpected parser crash")

    monkeypatch.setattr("company_pipeline.scraper.RespectfulClient", new_client)
    monkeypatch.setattr("company_pipeline.scraper.parse_profile", broken_parser)
    with pytest.raises(RuntimeError):
        scrape(settings, "resume-test")
    checkpoint = next(tmp_path.glob("*/scrape.json"))
    state = read_json(checkpoint)
    assert state["complete"] is False
    assert state["queue"][0] == raw["source_url"]
    monkeypatch.setattr("company_pipeline.scraper.parse_profile", real_parser)
    manifest = scrape(settings, "resume-test")
    assert manifest["count"] == 1
    assert read_json(manifest["path"])["complete"] is True
