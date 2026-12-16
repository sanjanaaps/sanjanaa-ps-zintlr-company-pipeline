"""Serve one or all cleaned company records, without BSON internals."""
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
    cin: str # the field that needs to be validated

    @field_validator("cin") # decorator validate_cin accepts method that has parameter cin, tells pydantic when to validate cin function
    @classmethod # recives the class itself as the first argument, for class level behaviour
    def validate_cin(cls, value):
        value = value.strip().upper() #trim white spaces convert to upper case
        if not CIN_RE.fullmatch(value): # variable CIN_RE is a regular expression 
            raise ValueError("cin must be a valid 21-character Indian company CIN") # raises invalid CIN error 
        return value # returns CIN


def get_collection(request: Request):
    return request.app.state.db.companies_cleaned #returns companies cleaned collection object. 


@app.exception_handler(PyMongoError) #fastapi decorator
async def mongo_unavailable(request, exc): #returns http reponse in JSON format, checks connection with mongo_db
    print(exc)
    return JSONResponse(status_code=503, content={"error": "Company database temporarily unavailable"}) 


@app.get("/health") # creates fastAPI swagger endpoint
def health(request: Request): #fastAPI type request
    request.app.state.db.command("ping") #check mongo db connection 
    return {"status": "ok"} 


@app.get("/companies", summary="List all cleaned companies")
def companies(collection=Depends(get_collection)):
    records = list(collection.find({}, {"_id": 0}))
    return {"count": len(records), "companies": records}


@app.post("/company", responses={404: {"description": "Company not found"}})
def company(payload: CompanyRequest, collection=Depends(get_collection)): # excutes get collection method before assigning to variable collection (dependency injection)
    record = collection.find_one({"cin": payload.cin}, {"_id": 0}) #mongo db query that searches for a document based on cin the first argument, the second argument is the projection it will not include ids. 
    if record is None:
        return JSONResponse(status_code=404, content={"error": f"Company {payload.cin} not found"})
    return record
