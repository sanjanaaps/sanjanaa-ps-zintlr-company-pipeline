"""Read real MongoDB data and call the running API. Does not create sample data."""
import json
import os
import requests
from company_pipeline.config import Settings
from company_pipeline.storage import mongo_client
from company_pipeline.transform import CIN_RE, MANDATORY


def main():
    settings = Settings.from_env()
    with mongo_client(settings) as client:
        db = client[settings.mongo_db]
        raw_count = db.companies_raw.count_documents({})
        companies = list(db.companies_cleaned.find({}, {"_id": 0}))
        print(json.dumps({"raw_count": raw_count, "cleaned_count": len(companies)}, indent=2))
        if not companies:
            raise SystemExit("No cleaned data yet; inspect the Airflow scrape logs and report")
        assert len({c["cin"] for c in companies}) == len(companies)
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
        print("Unique CINs, mandatory fields, normalized API lookup and bad-input handling verified")


if __name__ == "__main__":
    main()
