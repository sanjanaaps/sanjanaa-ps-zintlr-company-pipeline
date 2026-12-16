from company_pipeline.storage import save_raw, save_cleaned
from company_pipeline.transform import clean_records


def test_two_runs_do_not_duplicate(db, raw):
    records, _ = clean_records([raw])
    for run_id in ("run-1", "run-2"):
        save_raw(db, [raw], run_id)
        save_cleaned(db, records)
    assert len(db.companies_raw.rows) == len(db.companies_cleaned.rows) == 1
    assert db.companies_raw.rows[0]["run_id"] == "run-2"
    assert ([("cin", 1)], {"unique": True}) in db.companies_cleaned.indexes
    assert db.companies_raw.rows[0]["fields"] == raw["fields"]
