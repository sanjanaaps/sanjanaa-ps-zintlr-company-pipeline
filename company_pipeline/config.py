"""Runtime settings shared by the DAG, command line and API."""
from dataclasses import dataclass
import os
import math
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db: str = "company_data"
    artifact_dir: Path = Path("artifacts")
    target: int = 100
    interval: float = 20
    timeout: float = 30
    attempts: int = 3
    max_pages: int = 600
    user_agent: str = "CompanyPipeline/1.0 (educational company profile research)"
    start_urls: tuple[str, ...] = ("https://www.zaubacorp.com/companies-ZA-1",)
    seed_urls: tuple[str, ...] = ()

    def __post_init__(self): #automatically runs after data class is generated, when intializing the object
        if not math.isfinite(self.interval) or not math.isfinite(self.timeout) or self.interval < 1 or self.timeout <= 0:
            raise ValueError("REQUEST_INTERVAL must be >= 1 second; timeout must be positive") #checks if they are not infinite or less than one
        if not 1 <= self.attempts <= 5 or self.target < 1 or self.max_pages < 1:
            raise ValueError("Invalid target, page budget or retry count (allowed: 1..5)") #checks the value of the valriables

    @classmethod
    def from_env(cls): #class method calls the method without the object being created 
        def urls(name, default=""):
            return tuple(x.strip() for x in os.getenv(name, default).split(",") if x.strip()) #splits comma seperated values, tuple is immutable
        return cls( #returns a setting object
            mongo_uri=os.getenv("MONGO_URI", "mongodb://localhost:27017"),
            mongo_db=os.getenv("MONGO_DB", "company_data"),
            artifact_dir=Path(os.getenv("ARTIFACT_DIR", "artifacts")),
            target=int(os.getenv("TARGET_COMPANIES", "100")),
            interval=float(os.getenv("REQUEST_INTERVAL", "20")),
            timeout=float(os.getenv("REQUEST_TIMEOUT", "30")),
            attempts=int(os.getenv("MAX_ATTEMPTS", "3")),
            max_pages=int(os.getenv("MAX_PAGES", "600")),
            user_agent=os.getenv("SCRAPER_USER_AGENT", cls.user_agent),
            start_urls=urls("START_URLS", cls.start_urls[0]),
            seed_urls=urls("SEED_URLS"),
        )
