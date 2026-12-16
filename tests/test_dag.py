"""Run inside the Airflow image to validate the actual DAG import and graph."""
from pathlib import Path
import pytest


def test_airflow_dag_graph():
    pytest.importorskip("airflow")
    from airflow.models import DagBag
    bag = DagBag(str(Path(__file__).resolve().parents[1] / "dags"), include_examples=False)
    assert bag.import_errors == {}
    dag = bag.get_dag("company_data_pipeline")
    assert set(dag.task_ids) == {"scrape", "save_raw", "clean", "save_cleaned"}
    for previous, following in zip(("scrape", "save_raw", "clean"), ("save_raw", "clean", "save_cleaned")):
        assert dag.get_task(previous).downstream_task_ids == {following}
    assert dag.max_active_runs == 1
