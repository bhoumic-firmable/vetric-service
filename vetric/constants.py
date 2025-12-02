from db.constants import Status, Schema, S3_FIRMOGRAPHICS_BUCKET

VETRIC_TABLES = {
    "LN_HITS": {
        "SCHEMA": Schema.COMPANIES,
        "TABLE": "ln_hits",
        "CHUNK_SIZE": 500,
        "CONFLICT_KEY": "slug"
    }
}

BATCH_SIZE = 100
MAX_THREADS = 12
CHUNK_SIZE = 2500
S3_BUCKET = S3_FIRMOGRAPHICS_BUCKET
S3_UPLOAD_BUCKET = "fi-firmographics"
S3_UPLOAD_PATH = "people/source/vetric/"

