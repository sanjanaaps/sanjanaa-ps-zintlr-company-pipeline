# Company Data Pipeline

Python pipeline for ZaubaCorp company profiles, MongoDB persistence, Apache Airflow
orchestration and a FastAPI lookup endpoint. The original assignment is preserved
in [TASK.md](TASK.md).

## Current validation status

The successful resume run `resume-20261215T165942023258` collected **100 real profiles**.
Its report records 91 new profiles, a MongoDB count increasing from 9 to 100,
and no request failures, duplicate CINs or rejected records. Collection finished
on 15 December 2026 at 17:31 UTC.

On 16 December, all 100 saved raw profiles were rechecked with the current cleaner:
**100 valid unique companies, zero duplicates, zero rejected records**, with original
HTML and provenance preserved. The verified `cleaned.json` is saved alongside the
successful checkpoint in `artifacts/7e7a18d86862e88a8dc02bbe/` (gitignored).
Reparsing all 100 saved HTML pages reproduces the same cleaned records exactly;
`verification.json` records this check. Offline tests: **62 passed, 1 skipped**
(Airflow is not installed on the host). Python compilation and Compose validation pass.

Live MongoDB and API verification passed on 16 December: both collections contain
100 records, all stored cleaned records exactly match the raw transformations, unique
indexes exist, and normalized lookup, invalid input and missing-CIN responses pass.
The API also returned the correct stored record for each of the 100 CINs. Airflow
and its scheduler are healthy; both earlier DAG runs show all four tasks successful,
but their logs describe partial collections. The successful 100-profile collection
used `scripts.resume_remaining`. The attempted 100-profile Airflow replay was stopped when it started a new scrape
instead of reading the copied checkpoint. No further scrape or replay is requested.
Read-only downstream verification passed: all 100 normalized API lookups match
MongoDB, health and Swagger return 200, invalid requests return 422, and an absent
CIN returns 404. See the successful artifact folder's `downstream_verification.json`.

Old diagnostic runs and lengthy learning documents were archived outside this repo
in `../company-pipeline-archive-20261216/`. Source, tests, required submission documents,
and the successful 100-profile artifacts are retained.

## Architecture

```text
ZaubaCorp robots.txt + listing/profile pages
                |
Airflow DAG: company_data_pipeline
scrape -> save_raw -> clean -> save_cleaned
   |          |         |           |
JSON/HTML     |     cleaned JSON     |
checkpoint   v                      v
       companies_raw        companies_cleaned
                                     |
                              POST /company
```

- **scrape:** checks robots permission, follows company/pagination links and collects
  up to 100 unique, valid company CINs. Retains incomplete real profiles for diagnosis.
- **save_raw:** upserts each page into `companies_raw`, keyed by `source_url`.
- **clean:** reads this run's raw MongoDB records, normalizes fields, rejects records
  missing mandatory data, and removes duplicate CINs.
- **save_cleaned:** upserts valid records into `companies_cleaned`, whose `cin` has a
  unique index. The API reads only this collection.

Airflow XComs contain paths and counts, not entire HTML pages. A shared Docker volume
holds per-run artifacts. PostgreSQL holds Airflow metadata; it is separate from
MongoDB's company data. LocalExecutor runs tasks without a separate Celery broker.
The implementation deliberately pins Airflow 2.11.0 rather than assuming an untested
Airflow 3 migration. This is a local assessment setup, not a hardened deployment.

## Setup and one-command startup

Prerequisites: Docker Desktop with the Linux engine running, Docker Compose v2,
working outbound HTTPS, and preferably 8 GB available to Docker.

1. Open a terminal in this repository (`task5_company_data_pipeline`).
2. Optional: copy `.env.example` to `.env` and change the target, database or starting
   URLs. The defaults work without creating an env file. Do not commit secrets.
3. Start everything:

```console
docker compose up -d --build
```

On a fresh clone, `docker compose up -d` also builds missing images. The init service
runs metadata migrations and creates the demo login. Scheduler and webserver wait
for initialization; the API and scheduler wait for MongoDB's health check.
The DAG is enabled and scheduled with `@once`, so the first run starts automatically.

| Service | Address | Login |
| --- | --- | --- |
| Airflow | http://localhost:8081 | `airflow` / `airflow` |
| API / Swagger | http://localhost:8000/docs | None |
| API health | http://localhost:8000/health | None |
| MongoDB | `mongodb://localhost:27017` | No authentication, as required |

Ports bind to loopback only. The Compose credentials are deliberately public,
local-demo defaults, not production secrets. Do not expose this stack publicly.

```console
docker compose ps
docker compose logs airflow-init airflow-scheduler api
```

Stop services with `docker compose down`. Named volumes keep data, logs and
checkpoints. Rebuilding images does not clear existing MongoDB records.

## Run the Airflow DAG again

In Airflow, open `company_data_pipeline`, trigger a new run, then open Graph and
individual task logs. Alternatively:

```console
docker compose exec airflow-scheduler airflow dags trigger company_data_pipeline
docker compose exec airflow-scheduler airflow dags list-import-errors
```

The task IDs and order are exactly `scrape`, `save_raw`, `clean`, `save_cleaned`.
Only one DAG run can be active. Do not run a separate CLI scraper concurrently:
the rate limiter is process-local, not shared across independent machines.

`@once` avoids scheduling repeated crawls without a reason. A second run requires a
manual trigger, but each run itself executes all four steps without manual handoffs.
A successful partial run is possible if the site allows fewer than 100 companies;
the report and task logs explicitly identify the partial count and reason.
Zero raw pages fails `scrape`; zero valid cleaned companies fails `clean`.

### Verify the existing collection without scraping

The 100-company collection is already stored and cleaned. Run
`python -m scripts.verify` to check it and the API without starting a scrape.
No Airflow trigger is necessary for these downstream checks. The earlier attempted
100-profile replay was stopped; it is not evidence of a successful full DAG replay.

## Verify database contents and the API

The database is `MONGO_DB`, default `company_data`. Open MongoDB Compass using
`mongodb://localhost:27017` and inspect both collections. Or run:

```console
docker compose exec mongo mongosh company_data --eval "db.companies_raw.countDocuments({})"
docker compose exec mongo mongosh company_data --eval "db.companies_cleaned.countDocuments({})"
docker compose exec mongo mongosh company_data --eval "db.companies_cleaned.findOne({}, {_id: 0})"
docker compose exec mongo mongosh company_data --eval "db.companies_cleaned.getIndexes()"
```

Replace `company_data` in these commands if you changed `MONGO_DB`.
A raw document contains `fields` (original label/value strings), `raw_html`,
`source_url`, `scraped_at` (UTC ISO string), and the pipeline `run_id`.
The full HTML preserves source evidence even when markup whitespace is unusual.

To exercise the real API with a CIN that actually exists in your database:

```console
python -m pip install -r requirements-dev.txt
python -m scripts.verify
```

The verification script reads a real cleaned record, sends its CIN in lowercase
with surrounding spaces, compares the JSON response, and checks invalid input.
It also checks uniqueness and mandatory fields. It does not insert sample data.
To check reruns, record collection counts, trigger another DAG run, wait for completion,
and run the verifier again. The same source pages/CINs must not increase the counts.

## API interface

`GET /companies` returns every cleaned company as
`{"count": 100, "companies": [...]}`. Each company contains the same fields as
`POST /company`, without MongoDB's `_id`. An empty collection returns count 0 and
an empty list. This unpaginated endpoint is intended for the current 100-company dataset.

After changing API code, rebuild only the API service (this does not trigger a scrape):

```console
docker compose up -d --build --no-deps api
```

Open `http://localhost:8000/docs`, expand `GET /companies`, select **Try it out**,
then **Execute**. Or open `http://localhost:8000/companies` directly in a browser.
For a single stored company, try `POST /company` with
`{"cin": "U17299UP2018PTC109435"}`. `GET /health` checks the database connection.

`POST /company` accepts a JSON object with a string `cin`. Leading/trailing whitespace
and lowercase letters are accepted. The CIN format is one L/U character, five digits,
two state letters, four year digits, three category letters and six final digits.
The API removes MongoDB's `_id` and returns the stored cleaned document directly.

Example request (PowerShell; replace the CIN with a real stored one):

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:8000/company -ContentType 'application/json' -Body '{"cin":"U12345KA2015PTC012345"}'
```

Example JSON **schema illustration only**, not a scraped company or evidence:

```json
{
  "cin": "U12345KA2015PTC012345",
  "company_name": "Synthetic Test Company",
  "company_status": "Active",
  "date_of_incorporation": "2015-08-19",
  "registration_number": "012345",
  "authorized_capital": 1000000,
  "paid_up_capital": 100000,
  "source_url": "https://www.zaubacorp.com/SYNTHETIC-TEST-U12345KA2015PTC012345",
  "scraped_at": "2026-12-15T00:00:00+00:00"
}
```

- Found: `200`, cleaned record.
- Valid CIN but absent: `404`, `{"error": "Company <CIN> not found"}`.
- Missing/empty/invalid CIN, wrong JSON types, invalid JSON: `422`, JSON validation error.
- Database unavailable: `503`, `{"error": "Company database temporarily unavailable"}`.

For local API development with an already running MongoDB:

```console
python -m pip install -r requirements.txt
python -m uvicorn company_pipeline.api:app --host 127.0.0.1 --port 8000
```

`MONGO_URI` defaults to `mongodb://localhost:27017` outside Docker. Compose sets it to
`mongodb://mongo:27017`. Export environment settings for local commands; they do not
implicitly load `.env`. Compose does read its `.env` file.

## Scraper configuration and policy

| Environment variable | Default | Meaning |
| --- | --- | --- |
| `MONGO_DB` | `company_data` | Company database |
| `TARGET_COMPANIES` | `100` | Target valid unique CIN count |
| `REQUEST_INTERVAL` | `20` | Minimum seconds between requests; values below 1 rejected |
| `REQUEST_TIMEOUT` | `30` | Timeout per HTTP request |
| `MAX_ATTEMPTS` | `3` | Bounded attempts per request, including first attempt |
| `MAX_PAGES` | `600` | Maximum distinct visited pages |
| `SCRAPER_USER_AGENT` | `CompanyPipeline/1.0 (...)` | Clear educational-purpose identity |
| `START_URLS` | `https://www.zaubacorp.com/companies-ZA-1` | Comma-separated listing seeds |
| `SEED_URLS` | empty | Optional real profile URLs; no hand-entered company records |
| `ARTIFACT_DIR` | `artifacts` locally | Run-scoped JSON/HTML evidence |

The parser has processed 100 downloaded company profiles successfully. Both legacy
tables and label/value list layouts also have synthetic unit-test coverage. Test
fixtures never flow into the production pipeline.

The scraper fetches robots.txt before pages and fails closed on network errors, access
denials or an HTML response. A genuine robots 404 means no robots rules are published.
It honors wildcard/end-anchor rules, the most specific matching rule, matching-agent
groups and crawl delay. Pagination and redirects stay on ZaubaCorp; redirected pages
are checked against robots rules before requesting them.

All requests, including robots, redirects and retries, share the same limiter. Retries
use bounded exponential backoff with positive jitter and honor Retry-After. HTTP 429
doubles the interval up to 120 seconds (without reducing a longer configured delay),
and that slower pace persists for the rest of the run. A wait over 120 seconds ends the
run rather than retrying earlier. HTTP 401/403, persistent 429 and challenge pages stop
the crawl. There is no CAPTCHA solving, proxy rotation, alternate-host bypass or login.

Run a standalone diagnostic without MongoDB:

```console
python -m company_pipeline scrape --run-id diagnostic-001
```

A completed run ID reuses its checkpoint. Use a new run ID after resolving connectivity
issues. `python -m company_pipeline run` runs the same four functions sequentially for
local debugging with MongoDB; the required orchestration remains the Airflow DAG.

To continue toward the target using existing MongoDB profiles and links discovered in
their saved HTML, run `python -m scripts.resume_remaining` while no Airflow scrape is
active. This uses at least 20-second spacing and three attempts, preserves the nine
existing profiles in a new checkpoint, and saves only newly fetched profiles to MongoDB.
The target is the total number of companies, not the number to fetch again. Inspect
`artifacts/<run-key>/resume_result.json` for before/after counts and any stop reason.

## Cleaning assumptions

- Raw text is retained without whitespace normalization. Only cleaned fields collapse
  whitespace. Field labels normalize through an explicit alias map.
- Mandatory fields are CIN, name, status and incorporation date. Missing/invalid mandatory
  fields quarantine the page instead of inventing values. Reasons are in `cleaned.json`.
- Dates normalize to `YYYY-MM-DD`. Numeric day/month dates mean **day first**.
- Capital is in INR. Indian comma grouping, Rs/INR/rupee prefixes and explicit lakh/crore/
  million/billion units are supported. Zero is valid. Invalid optional capital is omitted
  with `quality_warnings`; it is not silently converted to zero.
- Registration numbers remain strings so leading zeroes survive.
- Duplicate CINs keep the newest valid scraped record. Equal timestamps prefer the later
  input record. Existing cleaned records survive a later rejected raw page.
- LLP identifiers are excluded because the required interface specifies 21-character CINs.
- Raw storage retains the latest scrape of a URL rather than a full historical archive.
  Cleaned storage retains one current document per CIN.

## Tests

```console
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m compileall -q company_pipeline dags scripts
docker compose config --quiet
```

Tests cover transformations, raw preservation, layout variants, robots matching,
redirect/rate-limit behavior, partial checkpoints, parser-error resumption, API input
validation and idempotent persistence through storage doubles. The DAG import test
skips if Airflow is absent. To check the actual DAG without pytest inside the image:

```console
docker compose exec airflow-scheduler python -c "from airflow.models import DagBag; b=DagBag('/opt/airflow/dags', include_examples=False); assert not b.import_errors, b.import_errors; d=b.get_dag('company_data_pipeline'); assert set(d.task_ids)=={'scrape','save_raw','clean','save_cleaned'}; assert d.get_task('scrape').downstream_task_ids=={'save_raw'}; assert d.get_task('save_raw').downstream_task_ids=={'clean'}; assert d.get_task('clean').downstream_task_ids=={'save_cleaned'}"
```

## Assignment questions

### What happens on reruns or a scrape failure halfway?

Unique indexes and replace-upserts prevent duplicate URLs/CINs across runs or task retries.
Each processed page checkpoints atomically; unexpected errors requeue the in-flight URL.
An access block finalizes an honest partial report without repeated attempts to bypass it.
Storage/clean tasks retry independently; a new DAG run rechecks robots and source data.

### What if the website layout changes?

The parser matches field labels instead of relying on one CSS class, but changed labels or
structures can still break extraction. Missing mandatory fields enter the rejection report.
Counts and explicit errors appear in task logs; zero valid records fails the cleaning task.
Inspect preserved HTML, update aliases/selectors, and add a regression fixture before rerunning.

### What changes for one million companies?

First arrange an approved feed or crawling agreement: at one request per second, a million
profiles alone take more than 11.5 days. Use a durable discovery queue, object storage for HTML,
batched/partitioned processing and bulk writes instead of in-memory lists and small JSON files.
Keep one origin-wide rate limiter across workers; use Airflow for batches, not a million tasks.

## Submission status

A local Git repository has `main` (preserved assignment) and `feature/company-data-pipeline`
(implementation commits). The full-name repository slug, GitHub destination and deadline
need confirmation before publication. No public repository, PR or recruiter email was created.
[PR_DESCRIPTION.md](PR_DESCRIPTION.md) is ready to use when opening the PR. Do not merge it.
[AI_USAGE.md](AI_USAGE.md) records AI assistance and a concrete correction.

## References

- [ZaubaCorp robots.txt](https://www.zaubacorp.com/robots.txt)
- [Company listing seed](https://www.zaubacorp.com/companies-ZA-1)
- [Airflow 2.11 Docker setup](https://airflow.apache.org/docs/apache-airflow/2.11.0/howto/docker-compose/index.html)

Public web browsing helped inspect source structure. The scraper never uses cached web-search
text as a substitute for a downloaded company page.

## Access diagnostics

`python -m scripts.access_check --help` lists the available connectivity diagnostics.
Earlier agent-side requests failed because the execution environment pointed to an
unavailable local proxy. The successful resume was subsequently run with working
connectivity. Diagnostic failures are not evidence that the website denied access.
