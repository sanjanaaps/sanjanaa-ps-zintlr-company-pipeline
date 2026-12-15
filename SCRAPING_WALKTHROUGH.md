# From a urllib request to the company scraper

## What was actually tried

Earlier implementation tests used the host Python 3.12 installation, not a virtual
environment. Dockerfiles define isolated application/Airflow runtimes, but Docker
Engine was unavailable and those containers were not run.

For this comparison, a real `.venv` was created on 15 December 2026. It is isolated
from host site-packages. The standard-library urllib test runs inside it. Installing
the pinned dependencies failed with `No matching distribution found for requests==2.32.3`
in this restricted environment; this is not evidence that the published package does
not exist. The requests and production-scraper checks used the existing host packages.

| Actual experiment | Environment | Result |
| --- | --- | --- |
| Only `import urllib`, then check for `urllib.request` | Host Python | Submodule not loaded |
| Correct urllib imports, explicit User-Agent and timeout | Host Python | URLError, connection refused |
| Same urllib diagnostic | Fresh `.venv` | Same URLError, connection refused |
| requests.Session with the same User-Agent | Host packages | ProxyError, connection refused |
| Production RespectfulClient | Host packages | Three attempts, two retries, then stops |
| Full `scrape()` with a one-company target | Host packages | Same robots failure; zero company pages |

All network experiments first requested `https://www.zaubacorp.com/robots.txt`.
The runtime's HTTP/HTTPS proxy points to `127.0.0.1:9`, which refused connections.
No HTTP status was received. Both `/companies` (the supplied URL) and
`/companies-ZA-1` (the pipeline seed) were skipped because robots permission could
not be established. Neither path was validated by these Python runs.

The diagnostic records are in gitignored `artifacts/access-*/result.json`.
No environment proxy or TLS verification was disabled to get around this restriction.

**Your observed HTTP 403 is a different failure:** an HTTP server or intermediary
received the request and returned a denial. A 403 alone does not establish whether
the cause is a site access rule, an anti-bot check, authentication, or a proxy policy.
The body and headers are needed to narrow that down. requests is not a 403 bypass.

## 1. Fix the imports and separate the request from the response

In a fresh process, `import urllib` alone does not import `urllib.request` or
`urllib.error`. Notebook sessions can hide this if another cell imported them earlier.
Use explicit imports. Constructing a Request does not contact the website;
calling urlopen performs the request.

```python
from urllib import request, error

url = "https://www.zaubacorp.com/robots.txt"
req = request.Request(url, headers={"User-Agent": "CompanyPipeline-AccessCheck/1.0"})

try:
    with request.urlopen(req, timeout=15) as response:
        print("Status:", response.status)
        print("Final URL:", response.url)
        print("Content-Type:", response.headers.get("Content-Type"))
        print(response.read(2000).decode("utf-8", errors="replace"))
except error.HTTPError as exc:
    with exc:
        print("HTTP status:", exc.code)
        print("Server:", exc.headers.get("Server"))
        print("Content-Type:", exc.headers.get("Content-Type"))
        print("Retry-After:", exc.headers.get("Retry-After"))
        print(exc.read(2000).decode("utf-8", errors="replace"))
except error.URLError as exc:
    print("Network error:", exc.reason)
except (TimeoutError, OSError) as exc:
    print("Connection/read error:", exc)
```

This short snippet diagnoses robots access only. After permission is established,
the runnable diagnostic checks the two listing URLs. It disables automatic redirects
so a basic check cannot silently follow an unchecked destination.

## 2. Catch the right failure and inspect the response

The original code catches HTTPError only. That handles a 403, but not connection
failure, DNS failure or a timeout. Catch HTTPError before URLError because HTTPError
is a subtype of URLError. Print the status and selected headers as well as the body.
Use separate `req` and `response` variables rather than overwriting the request.

The response is an object, not extracted company data. `read()` obtains bytes and
`decode()` turns them into text. A 200 status can still contain a challenge page or
an unrelated page. Both the HTTP result and content need inspection.

## 3. Add a timeout and close response objects

The sample uses a 15-second timeout; production defaults to 30 seconds. This limits
individual blocking operations, not the entire crawl's wall-clock duration.
A context manager closes the response even when processing fails.
These changes prevent hanging/leaking resources; they cannot grant access after a 403.

## 4. Use requests.Session for convenience and connection reuse

```python
import requests

with requests.Session() as session:
    session.headers.update({"User-Agent": "CompanyPipeline-AccessCheck/1.0"})
    try:
        with session.get("https://www.zaubacorp.com/robots.txt",
                         timeout=15, allow_redirects=False) as response:
            print(response.status_code, response.headers.get("Content-Type"))
            print(response.text[:2000])
    except requests.RequestException as exc:
        print(type(exc).__name__, str(exc))
```

Session persists headers/cookies and reuses connections where possible. requests
offers straightforward status, headers and text access. urllib is also capable of
scraping; choosing requests reduces client code, not website restrictions. Neither
client executes JavaScript like a browser.

The supplied `User-agent` header spelling is fine: HTTP header names are case-insensitive.
The crawler identifies itself honestly rather than impersonating a browser.

## 5. Check robots rules before listings or profiles

`RespectfulClient.load_robots()` fetches the policy. `RobotsPolicy.allowed()` checks
each URL. It supports wildcard/end-anchor rules, matching-agent groups and longest
matching rule precedence, and uses crawl delay when it requires slower requests.
Network failure or an unusable policy stops the crawl. A genuine robots 404 is treated
as no published policy. Permission in robots does not override a later HTTP denial.

This is a compliance gate, not an access workaround.

## 6. Pace every HTTP attempt

`_request()` compares a monotonic clock with the previous request's start time and
waits until at least 1.1 seconds have passed. This applies to robots, company pages,
redirects and retries. A larger robots crawl delay takes precedence.
The DAG permits only one active run; the limiter is process-local, so separate CLI
scrapers should not run concurrently.

Slower requests reduce avoidable load. They do not guarantee that a site permits scraping.

## 7. Retry temporary failures, but stop on denied access

`_request()` makes at most three attempts by default. Before the second and third
attempt it waits 2 and 4 seconds. Network errors, 429 and server errors can be retried.
`_retry_delay()` honors Retry-After in seconds or HTTP-date form. If the server asks
for a wait longer than 120 seconds, this run ends rather than retrying too early.

HTTP 401 or 403 stops immediately. Persistent 429 also stops. Known challenge markers
in a 200 response stop the crawl. There is no CAPTCHA solver, proxy rotation, or
disabled certificate validation. These checks are conservative, not a guarantee that
every possible challenge can be recognized.

## 8. Inspect redirects and bound the work

Automatic redirects are disabled in production. `get()` follows a bounded chain only
after checking that the destination stays on the expected origin and passes robots.
This also allows each redirect to be rate-limited.
There are visited-page and total-request budgets, a run timeout in Airflow, and a 3 MB
HTML acceptance limit. The current HTML size check happens after download; it is not
a streaming download cap. The basic diagnostic simply reports redirects without following.

## 9. Discover profile and pagination links

`parser.links()` reads anchor elements, resolves relative URLs, removes duplicate
links and separates company profiles from listing pages. The queue prioritizes profiles
and keeps pagination links for finding more records.
The configured seed is `/companies-ZA-1`; `/companies` is not assumed to be equivalent.
If the first path returns 404, it is a URL/content issue. If it returns 403, it is an
access denial. This environment cannot establish either response for those paths.

## 10. Parse company fields while retaining source evidence

`parse_profile()` looks for known labels in tables, definition lists and list/div
label-value layouts. It retains the original label/value text rather than immediately
rewriting it. `scrape()` also stores `raw_html`, `source_url` and UTC `scraped_at`.
It does not extract a CIN from a URL as a substitute for missing page data.

This is the step that turns downloaded HTML into raw records. The parser was exercised
with synthetic layout fixtures, but still needs a real accessible profile page to
verify the site's current markup.

## 11. Validate progress toward 100 real companies

`clean_record()` validates CIN, name, status and incorporation date. `scrape()` counts
unique valid CINs toward the target so repeated/incomplete pages cannot falsely make
the count reach 100. Incomplete downloaded profiles can be retained for diagnosis.
Transformation later normalizes whitespace, dates and amounts, and deduplicates CINs.
Raw content is kept separately from transformed values.

## 12. Save progress and report failures honestly

`scrape()` maintains a queue and a visited set. Each processed page updates an atomic
JSON checkpoint in a directory derived from the run ID. Unexpected errors requeue
the current URL and leave the checkpoint resumable. A completed or blocked run ID
reuses its saved result; use a new run ID for a genuinely new attempt.

Reports include requested target, valid count, retries, failures and stop reason.
A crawl that stops early reports a partial outcome; it never fills missing records
with synthetic data. Only small artifact references go into Airflow XCom.

## 13. Storage and orchestration are later stages, not access fixes

`tasks.py` and the DAG run `scrape -> save_raw -> clean -> save_cleaned`.
MongoDB upserts and unique indexes prevent duplicates across runs.
FastAPI reads the cleaned collection via POST /company.
Neither MongoDB, FastAPI, Airflow nor Docker makes a denied HTTP request succeed.

## Reproduce the comparison

From the project directory:

```powershell
# Standard library only; works in the new environment without package installation.
.\.venv\Scripts\python.exe -m scripts.access_check --stage urllib --out artifacts/access-urllib-venv

# These used the existing host dependencies during this session.
python -m scripts.access_check --stage requests --out artifacts/access-requests
python -m scripts.access_check --stage guarded --out artifacts/access-guarded
python -m scripts.access_check --stage pipeline --out artifacts/access-pipeline
```

On a machine where package installation works, use the isolated environment for all stages:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m scripts.access_check --stage urllib --out artifacts/access-urllib-venv
.\.venv\Scripts\python.exe -m scripts.access_check --stage requests --out artifacts/access-requests-venv
.\.venv\Scripts\python.exe -m scripts.access_check --stage guarded --out artifacts/access-guarded-venv
.\.venv\Scripts\python.exe -m scripts.access_check --stage pipeline --out artifacts/access-pipeline-venv
```

The pipeline diagnostic calls the actual `scrape()` function with target 1 and does
not use MongoDB. Normal production configuration still targets 100. Access-check
commands write diagnostic reports and can exit normally after recording a failure;
inspect the outcome, not only the shell exit code.

A virtual environment isolates installed Python packages, not the host network/proxy.
For your 403, inspect the response status/body/headers and obtain permitted access if
the site is denying automated use. Do not interpret a library switch as authorization.

## References

- [Python urllib.request](https://docs.python.org/3/library/urllib.request.html)
- [Requests Session objects](https://requests.readthedocs.io/en/latest/user/advanced/#session-objects)
- [Python virtual environments](https://docs.python.org/3/library/venv.html)
