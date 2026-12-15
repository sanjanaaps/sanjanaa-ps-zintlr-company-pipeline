"""Compare simple HTTP clients and the production scraper without bypassing controls.

python -m scripts.access_check --stage urllib --out artifacts/access-urllib
python -m scripts.access_check --stage requests --out artifacts/access-requests
python -m scripts.access_check --stage guarded --out artifacts/access-guarded
python -m scripts.access_check --stage pipeline --out artifacts/access-pipeline

The urllib stage uses only the standard library. Every stage checks robots first.
"""
import argparse
from dataclasses import replace
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import sys
import time
from urllib import request, error
from urllib.parse import urlsplit

ORIGIN = "https://www.zaubacorp.com"
USER_AGENT = "CompanyPipeline-AccessCheck/1.0"
TARGETS = (ORIGIN + "/companies", ORIGIN + "/companies-ZA-1")


class NoRedirect(request.HTTPRedirectHandler):
    """The basic diagnostic reports redirects instead of silently following them."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def urllib_fetch(url):
    req = request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with request.build_opener(NoRedirect).open(req, timeout=15) as response:
            body = response.read(1_000_001)
            if len(body) > 1_000_000:
                return {"url": url, "status": response.status, "error": "Diagnostic body limit exceeded"}, ""
            charset = response.headers.get_content_charset() or "utf-8"
            return {"url": url, "status": response.status,
                    "content_type": response.headers.get("Content-Type"), "bytes": len(body)}, body.decode(charset, errors="replace")
    except error.HTTPError as exc:
        with exc:
            body = exc.read(2000).decode("utf-8", errors="replace")
            return {"url": url, "status": exc.code, "error_type": "HTTPError",
                    "error": str(exc), "body_preview": body}, body
    except error.URLError as exc:
        return {"url": url, "status": None, "error_type": "URLError", "error": str(exc.reason)}, ""
    except (OSError, ValueError) as exc:
        return {"url": url, "status": None, "error_type": type(exc).__name__, "error": str(exc)}, ""


def requests_fetch(session, url):
    import requests
    try:
        with session.get(url, timeout=15, allow_redirects=False) as response:
            return {"url": url, "status": response.status_code,
                    "content_type": response.headers.get("Content-Type"),
                    "bytes": len(response.content)}, response.text
    except requests.RequestException as exc:
        return {"url": url, "status": None, "error_type": type(exc).__name__, "error": str(exc)}, ""


def basic_check(fetch):
    from company_pipeline.robots import RobotsPolicy
    outcomes = []
    entry, content = fetch(ORIGIN + "/robots.txt")
    outcomes.append(entry)
    if entry.get("error") or entry["status"] != 200 or "<html" in content.lower():
        # A genuine robots 404 is the sole allowed no-policy case.
        if entry["status"] == 404:
            content = "User-agent: *\nAllow: /"
        else:
            return outcomes, "Robots permission unavailable; both listing URLs skipped"
    policy = RobotsPolicy(content, USER_AGENT)
    for url in TARGETS:
        if not policy.allowed(url):
            outcomes.append({"url": url, "skipped": "Disallowed by robots.txt"})
            continue
        # 1.1 seconds AFTER the previous response also guarantees the request spacing.
        if policy.delay > 120:
            return outcomes, "Crawl delay exceeds short diagnostic budget; stopped"
        time.sleep(max(1.1, policy.delay))
        entry, content = fetch(url)
        outcomes.append(entry)
        if entry["status"] in (401, 403, 429) or any(marker in content.lower() for marker in
                ("verify you are human", "cf-chl-", "g-recaptcha", "hcaptcha", "just a moment...")):
            return outcomes, "Access restriction detected; stopped without a bypass"
        if entry["status"] is None:
            return outcomes, "Connection unavailable; stopped"
    return outcomes, "Basic checks finished; no redirects automatically followed"


def environment_info():
    proxies = {}
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        value = os.getenv(key) or os.getenv(key.lower())
        if value:
            parsed = urlsplit(value)
            proxies[key] = {"host": parsed.hostname, "port": parsed.port}
    return {"python": sys.executable, "isolated_venv": sys.prefix != sys.base_prefix,
            "proxy_endpoints_without_credentials": proxies}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("urllib", "requests", "guarded", "pipeline"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    report = {"stage": args.stage, "checked_at": datetime.now(timezone.utc).isoformat(),
              "environment": environment_info(), "requested_listing_urls": list(TARGETS)}
    if args.stage == "urllib":
        report["requests"], report["outcome"] = basic_check(urllib_fetch)
    elif args.stage == "requests":
        import requests
        with requests.Session() as session:
            session.headers.update({"User-Agent": USER_AGENT})
            report["requests"], report["outcome"] = basic_check(lambda url: requests_fetch(session, url))
    else:
        from company_pipeline.config import Settings
        from company_pipeline.scraper import RespectfulClient, ScrapeStopped, PageUnavailable, scrape, read_json
        settings = replace(Settings.from_env(), artifact_dir=args.out, target=1,
                           user_agent=USER_AGENT, start_urls=(TARGETS[1],), seed_urls=())
        if args.stage == "pipeline":
            manifest = scrape(settings, "access-check-" + datetime.now(timezone.utc).isoformat())
            report["manifest"] = manifest
            report["pipeline_report"] = read_json(manifest["path"])["report"]
            report["outcome"] = report["pipeline_report"]["stop_reason"]
        else:
            client = RespectfulClient(settings)
            report["requests"] = []
            try:
                client.load_robots()
                for url in TARGETS:
                    resolved, html = client.get(url)
                    report["requests"].append({"url": url, "resolved": resolved, "bytes": len(html.encode())})
                report["outcome"] = "Guarded listing checks completed"
            except (ScrapeStopped, PageUnavailable) as exc:
                report["outcome"] = str(exc)
            finally:
                report["request_statistics"] = client.stats
                client.close()
    (args.out / "result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
