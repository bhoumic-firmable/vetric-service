import os
import logfire
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Optional, List
from dotenv import load_dotenv

from vetric.app import App

load_dotenv()

# Configure Logfire
LOGFIRE_TOKEN = os.getenv("LOGFIRE_TOKEN")
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")

if LOGFIRE_TOKEN:
    logfire.configure(
        token=LOGFIRE_TOKEN,
        service_name="vetric-service",
        service_version="1.0.0",
        environment=ENVIRONMENT,
        scrubbing=False
    )

app = FastAPI(
    title="Vetric Service API",
    version="1.0.0",
    description="API for processing Vetric LinkedIn company records",
    docs_url="/",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

logfire.instrument_fastapi(app)


class VetricProcessRequest(BaseModel):
    """Request model for processing Vetric records"""
    limit: int = Field(10, description="Number of records to process (default: 10)", ge=1, le=1000)
    batch_size: int = Field(100, description="Number of records to save per batch file (default: 100)", ge=1, le=1000)


class VetricProcessResponse(BaseModel):
    """Response model for Vetric processing"""
    success: bool
    processed: int
    completed: int
    failed: int
    saved_files: List[str]
    run_id: str
    run_time: str
    message: Optional[str] = None


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.post("/api/vetric/process", response_model=VetricProcessResponse)
async def process_vetric_records(request: VetricProcessRequest):
    """
    Process queued Vetric records from Supabase
    
    Fetches QUEUED records from companies.ln_hits table,
    calls Vetric API for each, updates status, and saves responses.
    
    **Parameters:**
    - `limit`: Number of records to process (1-1000, default: 10)
    - `batch_size`: Number of completed records per output file (1-1000, default: 100)
    
    **Example:**
    ```json
    {
      "limit": 50,
      "batch_size": 25
    }
    ```
    """
    with logfire.span("vetric_api_process") as span:
        span.set_attribute("service", "vetric")
        span.set_attribute("limit", request.limit)
        span.set_attribute("batch_size", request.batch_size)
        
        try:
            logfire.info(
                "Starting Vetric processing via API",
                limit=request.limit,
                batch_size=request.batch_size,
                service="vetric"
            )
            
            vetric_app = App()
            vetric_app.batch_size = request.batch_size
            
            result = vetric_app.run(limit=request.limit)
            
            span.set_attribute("success", result.get("success", False))
            span.set_attribute("processed", result.get("processed", 0))
            span.set_attribute("completed", result.get("completed", 0))
            span.set_attribute("failed", result.get("failed", 0))
            
            return VetricProcessResponse(
                success=result.get("success", False),
                processed=result.get("processed", 0),
                completed=result.get("completed", 0),
                failed=result.get("failed", 0),
                saved_files=result.get("saved_files", []),
                run_id=result.get("run_id", ""),
                run_time=result.get("run_time", ""),
                message=result.get("message")
            )
            
        except Exception as e:
            span.set_attribute("status", "exception")
            span.set_attribute("error", str(e))
            span.set_attribute("error_type", type(e).__name__)
            
            logfire.error(
                "Error in Vetric API processing",
                error=str(e),
                error_type=type(e).__name__,
                service="vetric",
                exc_info=True
            )
            
            raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

