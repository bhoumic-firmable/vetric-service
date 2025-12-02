import os
from typing import Optional, Tuple
from dotenv import load_dotenv

load_dotenv()

ENVIRONMENT = os.getenv("ENVIRONMENT", "dev")
SECRETS_NAME = os.getenv("SECRETS_NAME")


def _get_config_value(key: str) -> Optional[str]:
    """Get configuration value from environment"""
    return os.getenv(key)


def get_supabase_config() -> Tuple[str, str]:
    """Get Supabase URL and Key based on environment"""
    if SECRETS_NAME:
        if ENVIRONMENT == "staging":
            url = _get_config_value("SUPABASE_URL_STAGING")
            key = _get_config_value("SUPABASE_KEY_STAGING")
        else:
            url = _get_config_value("SUPABASE_URL_DEV")
            key = _get_config_value("SUPABASE_KEY_DEV")
    else:
        url = _get_config_value("SUPABASE_URL")
        key = _get_config_value("SUPABASE_KEY")
    
    if not url or not key:
        raise ValueError(
            f"Supabase configuration not found for environment '{ENVIRONMENT}' "
            f"(SECRETS_NAME: {'set' if SECRETS_NAME else 'not set'})"
        )
    
    return url, key


def get_aws_config() -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Get AWS credentials and region"""
    access_key = _get_config_value("AWS_KEY_ID")
    secret_key = _get_config_value("AWS_SECRET")
    region = _get_config_value("REGION_NAME") or os.getenv("AWS_REGION", "ap-southeast-2")
    
    return access_key, secret_key, region

