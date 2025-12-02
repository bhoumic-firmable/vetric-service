import json
import gzip
import boto3
import logfire
from typing import Dict, Any, List
from botocore.exceptions import ClientError
from .config import get_aws_config
from .constants import S3_FIRMOGRAPHICS_BUCKET, S3_BUCKET


class S3Client:
    def __init__(self, data_bucket: str = S3_FIRMOGRAPHICS_BUCKET):
        aws_key_id, aws_secret, region_name = get_aws_config()

        if aws_key_id and aws_secret:
            logfire.info("Using explicit AWS credentials from environment variables")
            self.s3_client = boto3.client(
                "s3",
                aws_access_key_id=aws_key_id,
                aws_secret_access_key=aws_secret,
                region_name=region_name,
            )
        else:
            session_kwargs = {}
            if region_name:
                session_kwargs['region_name'] = region_name
            self.s3_client = boto3.client("s3", **session_kwargs)
            
        if data_bucket:
            self.bucket_name = data_bucket
        else:
            self.bucket_name = S3_BUCKET

    def upload_to_s3(
        self, filepath, file_content, content_type="application/octet-stream"
    ):
        try:
            path = self.s3_client.put_object(
                Bucket=self.bucket_name,
                Key=filepath,
                Body=file_content,
                ContentType=content_type,
            )
            return path
        except ClientError as e:
            logfire.error(
                f"Error uploading file to S3: {self.bucket_name}/{filepath}: {e.response['Error']['Message']}"
            )
            return None

    def upload_jsonl_gz(self, jsonl_str: str, s3_key: str) -> bool:
        """Upload JSONL string as compressed .json.gz file"""
        try:
            gzipped_body = gzip.compress(jsonl_str.encode("utf-8"))

            response = self.upload_to_s3(
                filepath=s3_key,
                file_content=gzipped_body,
                content_type="application/gzip",
            )

            if response:
                return True
            else:
                return False

        except Exception as e:
            logfire.error(
                f"An unexpected error occurred during JSONL compression: {str(e)}"
            )
            return False

