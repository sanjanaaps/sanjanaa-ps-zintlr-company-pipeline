# Company profile pipeline with Airflow, MongoDB and CIN lookup API

Implements the four required stages: scrape, save raw, clean and save cleaned.
Raw pages retain their original text, HTML, source URL and timestamp. Cleaning
normalizes mandatory fields and capital amounts; unique indexes and upserts make
reruns idempotent. The API accepts normalized CIN input and returns JSON errors
for missing companies, invalid input and database outages.

The scraper checks robots rules, follows pagination and profile links, throttles
all HTTP requests (including redirects and retries), and stops on access challenges.
Artifacts record partial results and failure reasons. No scraped data is fabricated.

## Run

`docker compose up -d --build` starts the services and schedules the DAG once.
Airflow: http://localhost:8081 (`airflow` / `airflow`).
API: http://localhost:8000/docs. MongoDB: mongodb://localhost:27017.

## Validation

See README.md for the recorded test results and live-execution limitations.
Run `python -m pytest -q` for offline tests and `python -m scripts.verify`
against the running stack to check real records and the API.

## Remaining work / improvements

- Full 100-profile Airflow replay is not verified; the attempted replay was stopped.
  Live MongoDB and API checks pass for all 100 stored companies, and all cleaned
  records match their saved raw pages. No further scrape is requested.
- Capture genuine service screenshots for the submission.
- At larger scale, use an approved source/feed, object storage, a distributed crawl
  queue with one origin-wide limiter, and bulk MongoDB writes.
- Harden authentication and secrets before deploying outside local review.

Do not merge this PR automatically. Confirm the recruiter deadline before pushing.
