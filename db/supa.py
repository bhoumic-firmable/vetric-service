import logfire
from supabase import create_client, Client
from supabase.lib.client_options import SyncClientOptions

from .constants import (
    STORAGE_CLIENT_TIMEOUT,
    POSTGRES_CLIENT_TIMEOUT,
    SUPABSE_VERSION,
)
from .config import get_supabase_config


class SupabaseClient:
    def __init__(self, schema: str) -> None:
        self.schema = schema
        self.supabase_version = SUPABSE_VERSION
        self.postgrest_client_timeout = POSTGRES_CLIENT_TIMEOUT
        self.storage_client_timeout = STORAGE_CLIENT_TIMEOUT

        supabase_url, supabase_key = get_supabase_config()

        headers = {"X-Client-Info": f"supabase-py/{self.supabase_version}"}
        custom_client = SyncClientOptions(
            headers=headers,
            schema=self.schema,
            postgrest_client_timeout=self.postgrest_client_timeout,
            storage_client_timeout=self.storage_client_timeout,
        )
        self.supabase: Client = create_client(supabase_url, supabase_key, custom_client)

    def _process_chunks_sync(self, table_name: str, data: list, chunk_size: int, data_type: str) -> dict:
        """Synchronous version of _process_chunks"""
        total_items = len(data)
        successful_items = 0
        failed_chunks = []
        
        logfire.info(f"Batch upserting {total_items} {data_type} to {table_name} with chunk size {chunk_size}")
        
        for i in range(0, total_items, chunk_size):
            chunk = data[i:i + chunk_size]
            chunk_num = (i // chunk_size) + 1
            total_chunks = (total_items + chunk_size - 1) // chunk_size
            
            try:
                response = self.supabase.table(table_name).upsert(chunk).execute()
                
                if response and response.data:
                    successful_items += len(response.data)
                    
            except Exception as chunk_error:
                failed_chunks.append(chunk_num)
                error_str = str(chunk_error)
                logfire.error(f"Error storing chunk {chunk_num}/{total_chunks}: {error_str}",
                            chunk_number=chunk_num,
                            total_chunks=total_chunks,
                            error_details=error_str,
                            table_name=table_name,
                            data_type=data_type)
        
        if failed_chunks:
            logfire.error(f"Batch processing failed: {successful_items}/{total_items} {data_type} stored, {len(failed_chunks)} chunk(s) failed",
                         successful_items=successful_items,
                         total_items=total_items,
                         failed_chunks=failed_chunks,
                         table_name=table_name,
                         data_type=data_type)
            return {
                "success": False, 
                "processed": successful_items, 
                "total": total_items, 
                "failed_chunks": failed_chunks,
                "error": f"{len(failed_chunks)} chunk(s) failed",
                "details": f"Failed chunks: {failed_chunks}"
            }
        
        logfire.info(f"Completed batch processing: {successful_items}/{total_items} {data_type} stored successfully")
        return {"success": True, "processed": successful_items, "total": total_items}

    def _process_single_batch_sync(self, table_name: str, data: list, data_type: str) -> dict:
        """Synchronous version of _process_single_batch"""
        response = self.supabase.table(table_name).upsert(data).execute()
        
        if response and response.data:
            logfire.info(f"Successfully stored {len(response.data)} {data_type}")
            return {"success": True, "data": response.data, "processed": len(response.data)}
        else:
            logfire.warning(f"No data returned for {data_type} upsert")
            return {"success": True, "data": []}

    def batch_upsert_sync(self, table_config: dict, data: list, chunk_size: int = None, data_type: str = "items") -> dict:
        """Synchronous version of batch_upsert for use in non-async contexts"""
        try:
            total_items = len(data)
            table_name = table_config["TABLE"]
            
            if chunk_size and total_items > chunk_size:
                return self._process_chunks_sync(table_name, data, chunk_size, data_type)
            else:
                return self._process_single_batch_sync(table_name, data, data_type)
                
        except Exception as e:
            logfire.error(f"Failed to batch upsert {data_type}: {e}", 
                        extra={
                            "data_type": data_type,
                            "table_name": table_name if 'table_name' in locals() else "unknown",
                            "total_items": total_items if 'total_items' in locals() else 0,
                            "chunk_size": chunk_size,
                            "error_type": type(e).__name__,
                            "schema": self.schema,
                            "operation": "sync_batch_upsert"
                        })
            return {"error": f"Failed to batch upsert {data_type}", "details": str(e)}

