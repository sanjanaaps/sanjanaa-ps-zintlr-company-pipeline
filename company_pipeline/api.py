"""POST /company returns one cleaned MongoDB record, without BSON internals."""
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator
from pymongo.errors import PyMongoError
from .config import Settings
from .storage import mongo_client
from .transform import CIN_RE


@asynccontextmanager #decoarator, it takes another function type aysysccontext manager
async def lifespan(app): # used to manage the life cycle of a mongo db connection
    settings = Settings.from_env() #loads application context from environment variables db name, url etc
    client = mongo_client(settings) # creates a mondo db client
    app.state.db = client[settings.mongo_db] #stores the database in fastapi's application state
    try:
        yield #pauses lifespan function and and allows app to run
    finally:
        client.close() # if fast api shuts down closes the mangodb client


app = FastAPI(title="Company Data API", version="1.0.0", lifespan=lifespan)


class CompanyRequest(BaseModel): #validates cin of a company, used to structure untrusted data
    cin: str #checks whether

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
