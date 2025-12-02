import os
from enum import Enum
from dotenv import load_dotenv

load_dotenv()

S3_FIRMOGRAPHICS_BUCKET: str = "fi-firmographics"
S3_BUCKET = os.getenv("S3_BUCKET")

ENVIRONMENT = os.getenv("ENVIRONMENT")

SUPABSE_VERSION: str = "1.2.0"
POSTGRES_CLIENT_TIMEOUT: int = 60
STORAGE_CLIENT_TIMEOUT: int = 60

class Schema:
    """Centralized schema management"""
    COMPANIES = "companies"

class Status(str, Enum):
    """Status enum for records"""
    QUEUED = "QUEUED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"

