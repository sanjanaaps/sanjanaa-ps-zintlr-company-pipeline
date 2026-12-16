"""A single DAG with four sequential, independently retryable tasks."""
from datetime import datetime, timedelta, timezone
from airflow import DAG
from airflow.operators.python import PythonOperator
from company_pipeline.tasks import scrape_task, save_raw_task, clean_task, save_cleaned_task

with DAG(
    dag_id="company_data_pipeline",
    description="ZaubaCorp profiles -> raw MongoDB -> normalization -> cleaned MongoDB",
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    schedule="@once",
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=False,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=1)},
    dagrun_timeout=timedelta(hours=2),
    tags=["company-data", "mongodb"],
) as dag:
    scrape = PythonOperator(task_id="scrape", python_callable=scrape_task,
                            op_kwargs={"run_id": "{{ run_id }}"}, retries=0,
                            execution_timeout=timedelta(minutes=90))
    save_raw = PythonOperator(task_id="save_raw", python_callable=save_raw_task,
                              op_args=[scrape.output])
    clean = PythonOperator(task_id="clean", python_callable=clean_task,
                           op_args=[save_raw.output])
    save_cleaned = PythonOperator(task_id="save_cleaned", python_callable=save_cleaned_task,
                                  op_args=[clean.output])
    scrape >> save_raw >> clean >> save_cleaned
