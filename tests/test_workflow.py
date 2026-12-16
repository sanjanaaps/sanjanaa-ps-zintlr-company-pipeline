from contextlib import contextmanager
from dataclasses import replace
from company_pipeline import tasks
from company_pipeline.config import Settings
from company_pipeline.scraper import write_json


def test_four_step_data_contract_and_retry_idempotence(monkeypatch, tmp_path, db, raw):
    path = tmp_path / "scrape.json"
    write_json(path, {"records": [raw]})
    manifest = {"path": str(path), "run_id": "test-run", "count": 1}
    monkeypatch.setattr(tasks, "scrape", lambda settings, run_id: manifest)
    monkeypatch.setattr(Settings, "from_env", classmethod(lambda cls: replace(Settings(), artifact_dir=tmp_path)))

    @contextmanager
    def connect(settings):
        yield {settings.mongo_db: db}

    monkeypatch.setattr(tasks, "mongo_client", connect)
    for _ in range(2):
        result = tasks.save_cleaned_task(tasks.clean_task(tasks.save_raw_task(tasks.scrape_task("test-run"))))
        assert result["saved"] == 1
    assert len(db.companies_cleaned.rows) == 1
    assert len(db.companies_raw.rows) == 1
