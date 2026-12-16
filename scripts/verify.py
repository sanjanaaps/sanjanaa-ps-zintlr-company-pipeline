"""Read real MongoDB data and call the running API. Does not create sample data."""
import json
import os
import requests
from company_pipeline.config import Settings
from company_pipeline.storage import mongo_client
from company_pipeline.transform import CIN_RE, MANDATORY, clean_records


def main():
    settings = Settings.from_env()
    with mongo_client(settings) as client:
        db = client[settings.mongo_db]
        raw = list(db.companies_raw.find({}, {"_id": 0}))
        raw_count = len(raw)
        companies = list(db.companies_cleaned.find({}, {"_id": 0}))
        print(json.dumps({"raw_count": raw_count, "cleaned_count": len(companies)}, indent=2))
        if not companies:
            raise SystemExit("No cleaned data yet; inspect the Airflow scrape logs and report")
        assert len({c["cin"] for c in companies}) == len(companies)
        assert len(companies) >= settings.target, f"Target not met: {len(companies)}/{settings.target}"
        assert all(r.get("raw_html") and r.get("source_url") and r.get("scraped_at") for r in raw)
        expected, report = clean_records(raw)
        assert not report["rejected"], report["rejected"]
        assert {c["cin"]: c for c in companies} == {c["cin"]: c for c in expected}, \
            "Stored cleaned records do not match transformations of saved raw pages"
        for collection, field in ((db.companies_raw, "source_url"), (db.companies_cleaned, "cin")):
            assert any(index.get("unique") and list(index["key"].items()) == [(field, 1)]
                       for index in collection.list_indexes()), f"Missing unique index: {field}"
        for company in companies:
            assert all(company.get(k) for k in MANDATORY)
            assert CIN_RE.fullmatch(company["cin"])
        sample = companies[0]
        url = os.getenv("API_URL", "http://localhost:8000") + "/company"
        response = requests.post(url, json={"cin": " " + sample["cin"].lower() + " "}, timeout=15)
        response.raise_for_status()
        assert response.json() == sample
        print(json.dumps(response.json(), indent=2, ensure_ascii=False))
        invalid = requests.post(url, json={"cin": "invalid"}, timeout=15)
        assert invalid.status_code in (400, 422)
        for number in range(len(companies) + 1):
            missing_cin = f"U00000KA2000PTC{number:06d}"
            if not db.companies_cleaned.find_one({"cin": missing_cin}):
                missing = requests.post(url, json={"cin": missing_cin}, timeout=15)
                assert missing.status_code == 404
                break
        print("Target count, raw-to-cleaned equality, unique indexes, mandatory fields, "
              "normalized API lookup, invalid input and missing-CIN handling verified")


if __name__ == "__main__":
    main()
