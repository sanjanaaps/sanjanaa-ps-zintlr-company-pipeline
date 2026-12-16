import pytest
from fastapi.testclient import TestClient
from pymongo.errors import ServerSelectionTimeoutError
from company_pipeline.api import app, get_collection
from company_pipeline.transform import clean_record


@pytest.fixture
def client(db, raw):
    record = clean_record(raw)
    db.companies_cleaned.replace_one({"cin": record["cin"]}, record, upsert=True)
    app.dependency_overrides[get_collection] = lambda: db.companies_cleaned
    # No real MongoDB is required; the dependency is deliberately overridden.
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_found_normalized(client):
    response = client.post("/company", json={"cin": " u12345ka2015ptc012345 "})
    assert response.status_code == 200
    assert response.json()["authorized_capital"] == 1000000
    assert "_id" not in response.json()


def test_not_found(client):
    response = client.post("/company", json={"cin": "U12345KA2015PTC999999"})
    assert response.status_code == 404
    assert set(response.json()) == {"error"}


def test_list_all_companies(client, db):
    first = db.companies_cleaned.rows[0]
    second = {**first, "cin": "U12345KA2015PTC999999", "company_name": "Second company"}
    db.companies_cleaned.replace_one({"cin": second["cin"]}, second, upsert=True)
    response = client.get("/companies")
    assert response.status_code == 200
    assert response.json() == {"count": 2, "companies": [first, second]}


def test_list_empty_collection(client, db):
    db.companies_cleaned.rows.clear()
    response = client.get("/companies")
    assert response.status_code == 200
    assert response.json() == {"count": 0, "companies": []}


def test_list_database_failure_returns_503(client):
    class UnavailableCollection:
        def find(self, *args):
            raise ServerSelectionTimeoutError("test outage")
    app.dependency_overrides[get_collection] = lambda: UnavailableCollection()
    response = client.get("/companies")
    assert response.status_code == 503
    assert response.json() == {"error": "Company database temporarily unavailable"}


@pytest.mark.parametrize("payload", [{}, {"cin": ""}, {"cin": None}, {"cin": 123},
                                    {"cin": []}, {"cin": {"$ne": None}}, {"cin": "bad"}, []])
def test_invalid_input(client, payload):
    response = client.post("/company", json=payload)
    assert response.status_code in (400, 422)
    assert response.json()


def test_not_json(client):
    response = client.post("/company", content="{not json", headers={"Content-Type": "application/json"})
    assert response.status_code == 422


def test_database_failure_returns_503(client):
    def broken():
        raise ServerSelectionTimeoutError("test outage")
    app.dependency_overrides[get_collection] = broken
    assert client.post("/company", json={"cin": "U12345KA2015PTC012345"}).status_code == 503
