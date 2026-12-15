"""POST /company returns one cleaned MongoDB record, without BSON internals."""
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator
from pymongo.errors import PyMongoError
from .config import Settings
from .storage import mongo_client
from .transform import CIN_RE


@asynccontextmanager
async def lifespan(app):
    settings = Settings.from_env()
    client = mongo_client(settings)
    app.state.db = client[settings.mongo_db]
    try:
        yield
    finally:
        client.close()


app = FastAPI(title="Company Data API", version="1.0.0", lifespan=lifespan)


class CompanyRequest(BaseModel):
    cin: str

    @field_validator("cin")
    @classmethod
    def validate_cin(cls, value):
        value = value.strip().upper()
        if not CIN_RE.fullmatch(value):
            raise ValueError("cin must be a valid 21-character Indian company CIN")
        return value


def get_collection(request: Request):
    return request.app.state.db.companies_cleaned


@app.exception_handler(PyMongoError)
async def mongo_unavailable(request, exc):
    return JSONResponse(status_code=503, content={"error": "Company database temporarily unavailable"})


@app.get("/health")
def health(request: Request):
    request.app.state.db.command("ping")
    return {"status": "ok"}


@app.post("/company", responses={404: {"description": "Company not found"}})
def company(payload: CompanyRequest, collection=Depends(get_collection)):
    record = collection.find_one({"cin": payload.cin}, {"_id": 0})
    if record is None:
        return JSONResponse(status_code=404, content={"error": f"Company {payload.cin} not found"})
    return record
