import json
import gzip
import time
import uuid
from pathlib import Path
from typing import List, Dict, Any, Optional
from datetime import datetime
from dotenv import load_dotenv
import logfire

from vetric.vetric import VetricClientRunner, APIResponse
from vetric.constants import VETRIC_TABLES, BATCH_SIZE, MAX_THREADS, CHUNK_SIZE, S3_BUCKET, S3_UPLOAD_BUCKET, S3_UPLOAD_PATH
from db.supa import SupabaseClient
from db.s3 import S3Client
from db.constants import Schema, Status

load_dotenv()

class App:
    def __init__(self):
        self.vetric_client = VetricClientRunner()
        self.supabase_client = SupabaseClient(schema=Schema.COMPANIES)
        self.s3_client = S3Client(data_bucket=S3_BUCKET)
        self.completed_data: List[Dict[str, Any]] = []
        self.batch_size = BATCH_SIZE
        
    def _save_batch(self, batch_data: List[Dict[str, Any]]) -> str:
        """
        Save a batch of completed Vetric API responses to S3 (JSONL format)
        
        Args:
            batch_data: List of Vetric API response dictionaries
            
        Returns:
            Generated filename if upload successful, empty string otherwise
        """
        if not batch_data:
            return ""
        
        with logfire.span("save_batch") as span:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            snapshot = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            date_path = datetime.now().strftime("%Y-%m-%d")
            
            filename = f"vetric_batch_{timestamp}.json.gz"
            span.set_attribute("filename", filename)
            span.set_attribute("batch_size", len(batch_data))
            
            # Save as JSONL (JSON Lines) format - one JSON object per line
            json_lines = [json.dumps(record, default=str, ensure_ascii=False) for record in batch_data]
            content = '\n'.join(json_lines) + '\n'
            
            # Upload to S3 only (no local file save)
            s3_key = f"{S3_UPLOAD_PATH}{date_path}/{snapshot}.json.gz"
            span.set_attribute("s3_key", s3_key)
            span.set_attribute("s3_bucket", S3_BUCKET)
            
            upload_success = self.s3_client.upload_jsonl_gz(content, s3_key)
            
            if upload_success:
                span.set_attribute("s3_upload_success", True)
                logfire.info(
                    "Saved batch to S3",
                    s3_key=s3_key,
                    s3_bucket=S3_BUCKET,
                    batch_size=len(batch_data),
                    records=len(batch_data)
                )
            else:
                span.set_attribute("s3_upload_success", False)
                logfire.warning("S3 upload failed for batch", s3_key=s3_key, s3_bucket=S3_BUCKET, batch_size=len(batch_data))
            
            span.set_attribute("success", True)
            return s3_key
    
    def process_single_record(self, slug: str, run_id: str) -> Dict[str, Any]:
        """
        Process a single queued record: fetch from vetric and return update data
        
        Args:
            slug: Company slug identifier
            run_id: Unique run identifier for tracking
            
        Returns:
            Dictionary with processing result and update data
        """
        with logfire.span("process_single_record") as span:
            span.set_attribute("slug", slug)
            span.set_attribute("run_id", run_id)
            span.set_attribute("service", "vetric")
            
            logfire.info(
                "Processing record",
                slug=slug,
                run_id=run_id,
                service="vetric"
            )
            
            try:
                with logfire.span("vetric_api_call") as api_span:
                    api_span.set_attribute("slug", slug)
                    vetric_response = self.vetric_client.get_companies([slug])
                    
                    if not vetric_response or len(vetric_response) == 0:
                        error_msg = "No response from vetric API"
                        api_span.set_attribute("error", error_msg)
                        api_span.set_attribute("success", False)
                        
                        span.set_attribute("status", "failed")
                        span.set_attribute("error", error_msg)
                        span.set_attribute("success", False)
                        
                        return {
                            "slug": slug,
                            "success": False,
                            "error": error_msg,
                            "update_data": {
                                "slug": slug,
                                "status": Status.FAILED.value,
                                "last_updated": datetime.now().isoformat()
                            }
                        }
                    
                    result = vetric_response[0]
                    status_code = result.get("status_code")
                    response_data = result.get("response_data")
                    error_message = result.get("error_message")
                    
                    api_span.set_attribute("status_code", status_code)
                    api_span.set_attribute("has_response_data", bool(response_data))
                    
                # Extract public_identifier from response_data if available
                public_identifier = None
                if response_data and isinstance(response_data, dict):
                    public_identifier = response_data.get("public_identifier")
                
                # Status is COMPLETED only for 200 or 404, everything else is FAILED
                if status_code in [200, 404]:
                    if status_code == 200 and response_data:
                        # Only save to batch if we have valid response data (200 with data)
                        self.completed_data.append(response_data)
                    
                    update_data = {
                        "slug": slug,
                        "status": Status.COMPLETED.value,
                        "status_code": status_code,
                        "last_updated": datetime.now().isoformat()
                    }
                    
                    if public_identifier is not None:
                        update_data["public_identifier"] = public_identifier
                    
                    span.set_attribute("status", "completed")
                    span.set_attribute("status_code", status_code)
                    span.set_attribute("success", True)
                    
                    return {
                        "slug": slug,
                        "success": True,
                        "status_code": status_code,
                        "update_data": update_data
                    }
                else:
                    error_msg = error_message or f"Vetric API returned status code {status_code}"
                    
                    update_data = {
                        "slug": slug,
                        "status": Status.FAILED.value,
                        "status_code": status_code,
                        "last_updated": datetime.now().isoformat()
                    }
                    
                    span.set_attribute("status", "failed")
                    span.set_attribute("status_code", status_code)
                    span.set_attribute("error", error_msg)
                    span.set_attribute("success", False)
                    
                    return {
                        "slug": slug,
                        "success": False,
                        "status_code": status_code,
                        "error": error_msg,
                        "update_data": update_data
                    }
                    
            except Exception as e:
                error_msg = f"Exception processing record: {str(e)}"
                span.set_attribute("error", error_msg)
                span.set_attribute("error_type", type(e).__name__)
                span.set_attribute("status", "exception")
                span.set_attribute("success", False)
                
                logfire.error(
                    "Error processing record",
                    error=str(e),
                    error_type=type(e).__name__,
                    slug=slug,
                    run_id=run_id,
                    service="vetric",
                    exc_info=True
                )
                
                return {
                    "slug": slug,
                    "success": False,
                    "error": error_msg,
                    "update_data": {
                        "slug": slug,
                        "status": Status.FAILED.value,
                        "last_updated": datetime.now().isoformat()
                    }
                }
    
    def _upsert_records(self, records: List[Dict[str, Any]], run_id: str) -> Dict[str, Any]:
        """Upsert records to Supabase in chunks"""
        if not records:
            return {"success": True, "processed": 0}
        
        table_config = VETRIC_TABLES["LN_HITS"]
        chunk_size = table_config["CHUNK_SIZE"]
        
        with logfire.span("supabase_upsert") as span:
            span.set_attribute("table_name", table_config["TABLE"])
            span.set_attribute("total_records", len(records))
            span.set_attribute("chunk_size", chunk_size)
            span.set_attribute("run_id", run_id)
            span.set_attribute("service", "vetric")
            
            result = self.supabase_client.batch_upsert_sync(
                table_config=table_config,
                data=records,
                chunk_size=chunk_size,
                data_type="ln_hits_updates"
            )
            
            span.set_attribute("success", result.get("success", False))
            span.set_attribute("processed", result.get("processed", 0))
            
            logfire.info(
                "Upserted records to Supabase",
                table_name=table_config["TABLE"],
                total_records=len(records),
                processed=result.get("processed", 0),
                success=result.get("success", False),
                run_id=run_id,
                service="vetric"
            )
            
            return result
    
    def run(self, limit: int = 10) -> Dict[str, Any]:
        """
        Main run method: fetch queued records, process them, and return summary
        
        Args:
            limit: Number of records to process (default: 10 for testing)
            
        Returns:
            Dictionary with processing summary
        """
        start_time = time.time()
        run_id = str(uuid.uuid4())[:8]
        self.completed_data = []  # Reset batch for new run
        
        with logfire.span("vetric_processing") as span:
            span.set_attribute("service", "vetric")
            span.set_attribute("run_id", run_id)
            span.set_attribute("limit", limit)
            
            logfire.info(
                "Starting vetric processing",
                service="vetric",
                run_id=run_id,
                limit=limit
            )
            
            try:
                table_config = VETRIC_TABLES["LN_HITS"]
                
                with logfire.span("fetch_queued_records") as fetch_span:
                    fetch_span.set_attribute("table_name", table_config["TABLE"])
                    fetch_span.set_attribute("limit", limit)
                    
                    response = (
                        self.supabase_client.supabase
                        .table(table_config["TABLE"])
                        .select("slug")
                        .eq("status", Status.QUEUED.value)
                        .limit(limit)
                        .execute()
                    )
                    
                    queued_slugs = [record["slug"] for record in (response.data or [])]
                    fetch_span.set_attribute("records_fetched", len(queued_slugs))
                
                original_count = len(queued_slugs)
                span.set_attribute("original_count", original_count)
                
                if not queued_slugs:
                    span.set_attribute("status", "completed")
                    span.set_attribute("success", True)
                    span.set_attribute("processed_count", 0)
                    span.set_attribute("completed_count", 0)
                    span.set_attribute("failed_count", 0)
                    
                    logfire.info(
                        "No queued records found",
                        service="vetric",
                        run_id=run_id
                    )
                    return {
                        "success": True,
                        "processed": 0,
                        "completed": 0,
                        "failed": 0,
                        "message": "No queued records to process"
                    }
                
                results = []
                completed_count = 0
                failed_count = 0
                saved_files = []
                
                chunk_size = table_config["CHUNK_SIZE"]
                
                with logfire.span("process_records") as process_span:
                    process_span.set_attribute("total_records", len(queued_slugs))
                    process_span.set_attribute("chunk_size", chunk_size)
                    
                    # Process records in chunks
                    for chunk_start in range(0, len(queued_slugs), chunk_size):
                        chunk_slugs = queued_slugs[chunk_start:chunk_start + chunk_size]
                        chunk_num = (chunk_start // chunk_size) + 1
                        total_chunks = (len(queued_slugs) + chunk_size - 1) // chunk_size
                        
                        process_span.set_attribute("chunk_index", chunk_num)
                        process_span.set_attribute("total_chunks", total_chunks)
                        
                        with logfire.span("process_chunk") as chunk_span:
                            chunk_span.set_attribute("chunk_index", chunk_num)
                            chunk_span.set_attribute("total_chunks", total_chunks)
                            chunk_span.set_attribute("chunk_size", len(chunk_slugs))
                            
                            chunk_update_records = []
                            
                            for idx, slug in enumerate(chunk_slugs):
                                result = self.process_single_record(slug, run_id)
                                results.append(result)
                                
                                if result.get("update_data"):
                                    chunk_update_records.append(result["update_data"])
                                
                                if result.get("success"):
                                    completed_count += 1
                                    
                                    # Save batch when it reaches batch_size
                                    if len(self.completed_data) >= self.batch_size:
                                        filepath = self._save_batch(self.completed_data)
                                        if filepath:
                                            saved_files.append(filepath)
                                        self.completed_data = []
                                else:
                                    failed_count += 1
                            
                            # Upsert chunk updates to Supabase
                            if chunk_update_records:
                                upsert_result = self._upsert_records(chunk_update_records, run_id)
                                chunk_span.set_attribute("upsert_success", upsert_result.get("success", False))
                                chunk_span.set_attribute("upsert_processed", upsert_result.get("processed", 0))
                    
                    # Save remaining completed records in a batch file
                    if self.completed_data:
                        filepath = self._save_batch(self.completed_data)
                        if filepath:
                            saved_files.append(filepath)
                        self.completed_data = []
                
                processed_count = completed_count + failed_count
                run_time = f"{time.time() - start_time:.2f}s"
                
                span.set_attribute("status", "completed")
                span.set_attribute("success", True)
                span.set_attribute("processed_count", processed_count)
                span.set_attribute("completed_count", completed_count)
                span.set_attribute("failed_count", failed_count)
                span.set_attribute("run_time", run_time)
                
                summary = {
                    "success": True,
                    "processed": processed_count,
                    "completed": completed_count,
                    "failed": failed_count,
                    "results": results,
                    "saved_files": saved_files,
                    "run_id": run_id,
                    "run_time": run_time
                }
                
                logfire.info(
                    "Processing complete",
                    service="vetric",
                    run_id=run_id,
                    processed_count=processed_count,
                    completed_count=completed_count,
                    failed_count=failed_count,
                    run_time=run_time
                )
                
                return summary
                
            except Exception as e:
                run_time = f"{time.time() - start_time:.2f}s"
                span.set_attribute("status", "exception")
                span.set_attribute("success", False)
                span.set_attribute("error", str(e))
                span.set_attribute("error_type", type(e).__name__)
                span.set_attribute("run_time", run_time)
                
                logfire.error(
                    "Error in run method",
                    error=str(e),
                    error_type=type(e).__name__,
                    run_id=run_id,
                    service="vetric",
                    run_time=run_time,
                    exc_info=True
                )
                return {
                    "success": False,
                    "error": str(e),
                    "processed": 0,
                    "completed": 0,
                    "failed": 0,
                    "run_id": run_id,
                    "run_time": run_time
                }

