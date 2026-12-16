"""MongoDB boundary: indexes plus idempotent document replacement."""
import logging
from pymongo import MongoClient, ASCENDING
from .config import Settings

LOG = logging.getLogger(__name__)


def mongo_client(settings=None):
    settings = settings or Settings.from_env()
    return MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=5000, tz_aware=True)


def ensure_indexes(db):
    db.companies_raw.create_index([("source_url", ASCENDING)], unique=True)
    db.companies_raw.create_index([("run_id", ASCENDING)])
    db.companies_cleaned.create_index([("cin", ASCENDING)], unique=True)


def save_raw(db, records, run_id):
    ensure_indexes(db)
    for record in records:
        db.companies_raw.replace_one({"source_url": record["source_url"]},
                                     {**record, "run_id": run_id}, upsert=True)
    LOG.info("Saved %s raw pages with source URL and UTC timestamp", len(records))
    return len(records)


def save_cleaned(db, records):
    ensure_indexes(db)
    for record in records:
        db.companies_cleaned.replace_one({"cin": record["cin"]}, record, upsert=True)
    LOG.info("Upserted %s companies; collection has %s unique CINs",
             len(records), db.companies_cleaned.count_documents({}))
    return len(records)
