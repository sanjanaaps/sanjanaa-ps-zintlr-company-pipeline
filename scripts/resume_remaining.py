"""Continue toward 100 companies using saved real profiles and discovered links."""
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import logging

from company_pipeline.config import Settings
from company_pipeline.parser import links
from company_pipeline.scraper import scrape, write_json, read_json
from company_pipeline.storage import mongo_client, save_raw, save_cleaned
from company_pipeline.transform import clean_records


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = Settings.from_env()
    settings = replace(settings, interval=max(20, settings.interval), attempts=3)
    run_id = "resume-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    with mongo_client(settings) as client:
        db = client[settings.mongo_db]
        records = list(db.companies_raw.find({}, {"_id": 0}))
        existing = db.companies_cleaned.count_documents({})
        if existing >= settings.target:
            print(f"Target already met: {existing} companies")
            return
        valid, _ = clean_records(records)
        valid_urls = {record["source_url"] for record in valid}
        records = [record for record in records if record["source_url"] in valid_urls]
        queue = []
        for record in records:
            profiles, listings = links(record["raw_html"], record["source_url"])
            queue.extend(profiles)
            queue.extend(listings)
        queue.extend(settings.seed_urls + settings.start_urls)
        queue = list(dict.fromkeys(url for url in queue if url not in valid_urls))
        checkpoint = settings.artifact_dir.resolve() / hashlib.sha256(run_id.encode()).hexdigest()[:24] / "scrape.json"
        write_json(checkpoint, {"run_id": run_id, "records": records,
                               "visited": sorted(valid_urls), "failures": [],
                               "queue": queue, "complete": False})
        logging.info("Resuming from %s saved valid profiles; %s companies in DB; target %s",
                     len(valid), existing, settings.target)
        manifest = scrape(settings, run_id)
        state = read_json(manifest["path"])
        new_records = [record for record in state["records"] if record["source_url"] not in valid_urls]
        cleaned, report = clean_records(new_records)
        if new_records:
            save_raw(db, new_records, run_id)
        if cleaned:
            save_cleaned(db, cleaned)
        write_json(checkpoint.with_name("resume_result.json"), {
            "run_id": run_id, "before": existing,
            "after": db.companies_cleaned.count_documents({}),
            "new_profiles": len(new_records), "cleaning": report,
            "scrape_report": state["report"],
        })
        logging.info("Added %s valid profiles. Report: %s", len(cleaned), checkpoint)


if __name__ == "__main__":
    main()
