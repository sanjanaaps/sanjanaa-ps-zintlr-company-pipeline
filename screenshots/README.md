# Evidence still to capture

No screenshots of successful live services are included yet. Docker's Linux engine
was unavailable in the build environment, and its startup attempt reported access
denied when writing Docker Desktop logs. Do not mistake passing unit tests for a
successful live DAG run.

Once Docker is available and the scrape has collected real records, capture:

1. `01-dag.png`: Airflow graph showing all four tasks.
2. `02-run-and-logs.png`: actual run status and scrape/clean task summaries.
3. `03-mongodb.png`: both collections, counts and a real document in MongoDB Compass
   connected to `mongodb://localhost:27017`.
4. `04-api.png`: a real `POST /company` response in Swagger UI or a terminal.

If access is blocked, capture the actual failed/partial scrape logs instead of
presenting an invented successful run. The exact outcome also belongs in README.md.
