# Vetric Service

A standalone FastAPI service for processing Vetric LinkedIn company records.

## Features

- Fetches QUEUED records from Supabase `companies.ln_hits` table
- Calls Vetric API for each record
- Updates status (COMPLETED/FAILED) with status_code and public_identifier
- Saves responses to S3 in JSONL format (gzipped)
- Processes records in chunks for efficiency
- Uses batch upsert for database updates

## Setup

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Create `.env` file (see `.env.example`):
```bash
cp .env.example .env
```

3. Configure environment variables in `.env`

## Usage

### Run FastAPI Server

```bash
python app.py
```

Or with uvicorn:
```bash
uvicorn app:app --host 0.0.0.0 --port 8000
```

### Test the App Directly

```bash
python test_vetric_app.py
```

### API Endpoint

**POST** `/api/vetric/process`

Request body:
```json
{
  "limit": 50,
  "batch_size": 100
}
```

Response:
```json
{
  "success": true,
  "processed": 50,
  "completed": 45,
  "failed": 5,
  "saved_files": ["people/source/vetric/2025-01-15/2025-01-15_10-30-00.json.gz"],
  "run_id": "abc12345",
  "run_time": "120.50s",
  "message": null
}
```

## Environment Variables

See `.env.example` for required variables:
- Supabase configuration
- AWS S3 configuration
- Vetric API keys
- Logfire token (optional)

## Project Structure

```
vetric-service/
├── app.py                 # FastAPI application
├── test_vetric_app.py     # Test script
├── vetric/
│   ├── app.py            # Main processing logic
│   ├── vetric.py         # Vetric API client
│   └── constants.py       # Configuration constants
├── db/
│   ├── supa.py           # Supabase client
│   ├── s3.py             # S3 client
│   ├── constants.py      # Database constants
│   └── config.py         # Configuration helpers
└── requirements.txt       # Python dependencies
```

## Status Codes

- **200**: Success - Record processed and saved
- **404**: Not Found - Record marked as COMPLETED but no data saved
- **Other**: Failed - Record marked as FAILED

## License

MIT

