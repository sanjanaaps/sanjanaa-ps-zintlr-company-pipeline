FROM python:3.12-slim AS api
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY company_pipeline ./company_pipeline
CMD ["uvicorn", "company_pipeline.api:app", "--host", "0.0.0.0", "--port", "8000"]

FROM apache/airflow:2.11.0-python3.12 AS airflow
COPY requirements-airflow.txt /tmp/requirements-airflow.txt
RUN pip install --no-cache-dir "apache-airflow==2.11.0" -r /tmp/requirements-airflow.txt
USER root
RUN mkdir -p /opt/airflow/artifacts && chown -R airflow:0 /opt/airflow/artifacts
COPY --chown=airflow:0 company_pipeline /opt/airflow/company_pipeline
COPY --chown=airflow:0 dags /opt/airflow/dags
COPY --chown=airflow:0 scripts /opt/airflow/scripts
ENV PYTHONPATH=/opt/airflow
USER airflow
