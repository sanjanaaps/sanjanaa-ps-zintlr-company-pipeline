"""Synthetic unit-test data only. Never inserted by the actual scraper or DAG."""
from copy import deepcopy
import pytest


@pytest.fixture
def raw():
    return {
        "source_url": "https://www.zaubacorp.com/SYNTHETIC-TEST-U12345KA2015PTC012345",
        "scraped_at": "2026-12-15T00:00:00+00:00",
        "fields": [
            {"label": "CIN", "value": " u12345ka2015ptc012345 "},
            {"label": "Company Name", "value": " Synthetic   Test\nCompany "},
            {"label": "Company Status", "value": " Active "},
            {"label": "Date of Incorporation", "value": "19 August 2015"},
            {"label": "Registration Number", "value": "012345"},
            {"label": "Authorised Share Capital", "value": "₹ 10,00,000.00"},
            {"label": "Paid-up Capital", "value": "Rs. 1,00,000"},
        ],
    }


class MemoryCollection:
    """Small storage double exercising our queries/upserts, not MongoDB internals."""
    def __init__(self):
        self.rows = []
        self.indexes = []

    def create_index(self, keys, **kwargs):
        self.indexes.append((keys, kwargs))

    def replace_one(self, query, record, upsert=False):
        for i, row in enumerate(self.rows):
            if all(row.get(k) == v for k, v in query.items()):
                self.rows[i] = deepcopy(record)
                return
        if upsert:
            self.rows.append(deepcopy(record))

    def find(self, query, projection=None):
        return [deepcopy(row) for row in self.rows if all(row.get(k) == v for k, v in query.items())]

    def find_one(self, query, projection=None):
        rows = self.find(query)
        return rows[0] if rows else None

    def count_documents(self, query):
        return len(self.find(query))


class MemoryDB:
    def __init__(self):
        self.companies_raw = MemoryCollection()
        self.companies_cleaned = MemoryCollection()


@pytest.fixture
def db():
    return MemoryDB()
