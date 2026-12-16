"""Single-threaded, rate-limited scraper with resumable, run-scoped artifacts."""
from collections import deque
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
import logging
import random
from pathlib import Path
import time
import requests
from .config import Settings
from .parser import ORIGIN, canonical_url, links, parse_profile, profile_url
from .robots import RobotsPolicy
from .transform import clean_record

LOG = logging.getLogger(__name__)


class ScrapeStopped(RuntimeError):
    """Robots unavailable, persistent blocking or exhausted request budget."""


class PageUnavailable(RuntimeError):
    """A failed individual page; other allowed pages may still be visited."""


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


class RespectfulClient:
    def __init__(self, settings, session=None, sleep=time.sleep, clock=time.monotonic):
        self.settings = settings
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": settings.user_agent})
        self.sleep, self.clock = sleep, clock
        self.last_request = None
        self.interval = settings.interval
        self.policy = None
        self.stats = {"requests": 0, "retries": 0, "failures": 0, "robots_denied": 0}

    def close(self):
        self.session.close()

    def load_robots(self):
        try:
            url = ORIGIN + "/robots.txt"
            for _ in range(6):
                response = self._request(url, robots=True)
                if response.status_code in (200, 404):
                    break
                target = canonical_url(response.headers.get("Location", ""), url)
                if not target:
                    raise ScrapeStopped("Off-site robots redirect refused")
                url = target
            else:
                raise ScrapeStopped("Too many robots.txt redirects")
        except (PageUnavailable, ScrapeStopped) as exc:
            raise ScrapeStopped(f"Cannot establish robots permission: {exc}") from exc
        content = response.text
        if response.status_code == 404:
            content = "User-agent: *\nAllow: /"
        elif "<html" in content.lower():
            raise ScrapeStopped("robots.txt returned HTML rather than robots rules")
        self.policy = RobotsPolicy(content, self.settings.user_agent)
        self.interval = max(self.interval, self.policy.delay)
        return content

    def _retry_delay(self, response, attempt):
        wait = max(self.interval, 2 ** (attempt + 1))
        if response is not None and response.headers.get("Retry-After"):
            value = response.headers["Retry-After"]
            try:
                wait = max(wait, float(value))
            except ValueError:
                try:
                    retry_at = parsedate_to_datetime(value)
                    if retry_at.tzinfo is None:
                        retry_at = retry_at.replace(tzinfo=timezone.utc)
                    wait = max(wait, (retry_at - datetime.now(timezone.utc)).total_seconds())
                except (ValueError, TypeError):
                    pass
        # Stop rather than retrying earlier than the server requests.
        if wait > 120:
            raise ScrapeStopped(f"Server requests Retry-After={wait:.0f}s; ending this run")
        return wait + random.uniform(0, min(5, wait * 0.1))

    def _request(self, url, robots=False):
        for attempt in range(self.settings.attempts):
            if self.stats["requests"] >= self.settings.max_pages * self.settings.attempts + 10:
                raise ScrapeStopped("HTTP request budget exhausted")
            if self.last_request is not None:
                self.sleep(max(0, self.interval - (self.clock() - self.last_request)))
            self.last_request = self.clock()
            self.stats["requests"] += 1
            response = None
            try:
                response = self.session.get(url, timeout=self.settings.timeout,
                                            allow_redirects=False)
                status = response.status_code
                if status == 200 or (robots and status == 404) or status in (301, 302, 303, 307, 308):
                    return response
                if status in (401, 403):
                    self.stats["failures"] += 1
                    raise ScrapeStopped(f"HTTP {status} protection at {url}; no bypass attempted")
                if status != 429 and status < 500:
                    self.stats["failures"] += 1
                    raise PageUnavailable(f"HTTP {status}: {url}")
                reason = f"HTTP {status}"
                if status == 429:
                    # Retain a slower pace for all subsequent requests in this run.
                    self.interval = max(self.interval, min(120, self.interval * 2))
            except requests.RequestException as exc:
                reason = f"{type(exc).__name__}: {exc}"
            if attempt + 1 == self.settings.attempts:
                self.stats["failures"] += 1
                if response is not None and response.status_code == 429:
                    raise ScrapeStopped(f"Persistent rate limit at {url}")
                raise PageUnavailable(f"{reason}; {self.settings.attempts} attempts: {url}")
            wait = self._retry_delay(response, attempt)
            self.stats["retries"] += 1
            LOG.warning("Retry %s for %s in %.1fs: %s", attempt + 1, url, wait, reason)
            self.sleep(wait)

    def get(self, url):
        if self.policy is None:
            raise ScrapeStopped("robots.txt must be checked before any page")
        for _ in range(6):
            normalized = canonical_url(url)
            if not normalized:
                raise PageUnavailable(f"Refusing off-site URL: {url}")
            url = normalized
            if not self.policy.allowed(url):
                self.stats["robots_denied"] += 1
                raise PageUnavailable(f"Disallowed by robots.txt: {url}")
            response = self._request(url)
            if response.status_code in (301, 302, 303, 307, 308):
                target = canonical_url(response.headers.get("Location", ""), url)
                if not target:
                    raise PageUnavailable("Off-site redirect refused")
                url = target
                continue
            content = response.text
            if any(marker in content.lower() for marker in (
                "verify you are human", "cf-chl-", "g-recaptcha", "hcaptcha",
                "just a moment...", "access denied", "captcha challenge",
            )):
                self.stats["failures"] += 1
                raise ScrapeStopped(f"Protection/challenge page at {url}; no bypass attempted")
            if len(content.encode("utf-8")) > 3_000_000:
                raise PageUnavailable("Page exceeds 3 MB limit")
            return url, content
        raise PageUnavailable("Too many redirects")


def scrape(settings: Settings, run_id: str) -> dict:
    run_key = hashlib.sha256(run_id.encode()).hexdigest()[:24]
    folder = settings.artifact_dir.resolve() / run_key
    checkpoint = folder / "scrape.json"
    state = read_json(checkpoint) if checkpoint.exists() else {
        "run_id": run_id, "records": [], "visited": [], "failures": [],
        "queue": list(settings.seed_urls + settings.start_urls), "complete": False,
    }
    if state["complete"]:
        return {"path": str(checkpoint), "run_id": run_id, "count": len(state["records"])}
    queue, visited = deque(state["queue"]), set(state["visited"])
    known_cins = set()
    for record in state["records"]:
        try:
            known_cins.add(clean_record(record)["cin"])
        except ValueError:
            pass
    client = RespectfulClient(settings)
    stop_reason = None
    finished = False
    try:
        robots = client.load_robots()
        write_json(folder / "robots.json", {"checked_at": utc_now(), "content": robots})
        while queue and len(known_cins) < settings.target and len(visited) < settings.max_pages:
            candidate = queue.popleft()
            url = canonical_url(candidate)
            if not url or url in visited:
                continue
            try:
                resolved, html = client.get(url)
                if profile_url(resolved):
                    record = {"source_url": resolved, "scraped_at": utc_now(),
                              "fields": parse_profile(html), "raw_html": html}
                    # Retain incomplete real pages in raw data for diagnosis, but do
                    # not count them toward the target of valid unique companies.
                    state["records"].append(record)
                    try:
                        known_cins.add(clean_record(record)["cin"])
                    except ValueError as exc:
                        state["failures"].append({"url": resolved, "error": str(exc)})
                profiles, listings = links(html, resolved)
                queued = set(queue) | visited | {url, resolved}
                queue.extendleft(reversed([p for p in profiles if p not in queued]))
                queue.extend(p for p in listings if p not in queued)
                visited.add(resolved)
            except PageUnavailable as exc:
                LOG.warning("Page skipped: %s", exc)
                state["failures"].append({"url": url, "error": str(exc)})
            except ScrapeStopped:
                queue.appendleft(url)
                raise
            except Exception:
                # Unexpected process/parser errors should not lose the in-flight URL.
                queue.appendleft(url)
                raise
            visited.add(url)
            state.update(queue=list(queue), visited=sorted(visited))
            write_json(checkpoint, state)
            LOG.info("Scraped %s company pages; %s valid unique CINs (target %s)",
                     len(state["records"]), len(known_cins), settings.target)
        finished = True
    except ScrapeStopped as exc:
        stop_reason = str(exc)
        LOG.warning("Scrape stopped: %s", stop_reason)
    finally:
        client.close()
        # A blocked partial run is deliberately terminal, so Airflow retries cannot
        # repeatedly hammer a site that asked us to stop. New DAG runs recheck robots.
        state.update(queue=list(queue), visited=sorted(visited), complete=finished or stop_reason is not None)
        report = {"finished_at": utc_now(), "target": settings.target,
                  "scraped_pages": len(state["records"]), "valid_unique_companies": len(known_cins),
                  "partial": len(known_cins) < settings.target,
                  "stop_reason": stop_reason or ("interrupted" if not finished else
                                   "target reached" if len(known_cins) >= settings.target
                                   else "page budget exhausted" if len(visited) >= settings.max_pages
                                   else "discovery exhausted"),
                  **client.stats, "page_errors": state["failures"]}
        state["report"] = report
        write_json(checkpoint, state)
        write_json(folder / "scrape_report.json", report)
        LOG.info("Scrape summary: %s", json.dumps(report))
    return {"path": str(checkpoint), "run_id": run_id, "count": len(state["records"])}
