"""Four orchestration steps. XCom contains only small artifact references."""
import logging
from pathlib import Path
from .config import Settings
from .scraper import scrape, read_json, write_json
from .storage import mongo_client, save_raw, save_cleaned
from .transform import clean_records

LOG = logging.getLogger(__name__)


def scrape_task(run_id):
    manifest = scrape(Settings.from_env(), run_id)
    if not manifest["count"]:
        report = read_json(manifest["path"])["report"]
        raise RuntimeError(f"No company pages scraped: {report['stop_reason']}. Report: {manifest['path']}")
    return manifest


def save_raw_task(manifest):
    settings = Settings.from_env()
    records = read_json(manifest["path"])["records"]
    with mongo_client(settings) as client:
        save_raw(client[settings.mongo_db], records, manifest["run_id"])
    return manifest


def clean_task(manifest):
    settings = Settings.from_env()
    with mongo_client(settings) as client:
        records = list(client[settings.mongo_db].companies_raw.find(
            {"run_id": manifest["run_id"]}, {"_id": 0, "raw_html": 0}))
    companies, report = clean_records(records)
    report.update(input_records=len(records), cleaned_records=len(companies))
    output = Path(manifest["path"]).with_name("cleaned.json")
    write_json(output, {"records": companies, "report": report})
    LOG.info("Cleaning: %s inputs, %s valid, %s duplicate CINs removed, %s rejected",
             len(records), len(companies), report["duplicates_removed"], len(report["rejected"]))
    for rejected in report["rejected"]:
        LOG.warning("Rejected %s: %s", rejected["source_url"], rejected["reason"])
    if not companies:
        raise RuntimeError(f"No valid companies after cleaning. Inspect {output}")
    return {"path": str(output), "run_id": manifest["run_id"], "count": len(companies)}


def save_cleaned_task(manifest):
    settings = Settings.from_env()
    with mongo_client(settings) as client:
        count = save_cleaned(client[settings.mongo_db], read_json(manifest["path"])["records"])
    return {"saved": count, "run_id": manifest["run_id"]}
