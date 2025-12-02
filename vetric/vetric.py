from __future__ import annotations
import os
import time
import math
import datetime
import requests
from enum import Enum
from tqdm import tqdm
import logfire
import concurrent.futures
from pydantic_settings import BaseSettings
from pydantic import BaseModel, Field, ConfigDict
from typing import Dict, Any, Optional, Protocol, List
from dotenv import load_dotenv
load_dotenv()


class ResourceType(str, Enum):
    PEOPLE = "people"
    COMPANY = "company"
    POST = "post"
    COMPANY_POSTS = "company_posts"
    FB_RESOLVER = "fb_resolver"
    FB_FEED = "fb_feed"
    TWITTER_PROFILE = "twitter_profile"
    TWITTER_TWEETS = "twitter_tweets"

class Platform(str, Enum):
    LINKEDIN = "ln"
    TWITTER = "x"
    FACEBOOK = "fb"

class APIKey(str, Enum):
    LN_HIGH_VOLUME = "LN_HIGH_VOLUME"
    LN_LOW_VOLUME = "LN_LOW_VOLUME"
    X_POSTS = "X_POSTS"
    FB_POSTS = "FB_POSTS"
    LN_POSTS = "LN_POSTS"

    def get_value(self) -> str:
        """Get the actual environment variable value"""
        env_key = f"VET_{self.value}"
        value = os.getenv(env_key)
        if not value:
            raise ValueError(f"Environment variable {env_key} is not set")
        return value

class APISettings(BaseSettings):
    model_config = ConfigDict(env_prefix="VET_")
    max_concurrent_requests: int = Field(default=10)
    retry_delay_seconds: float = Field(default=0.25)
    request_timeout_seconds: int = Field(default=10)
    api_base_url: str = Field(default="")

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # Get base URL from environment
        self.api_base_url = os.getenv("VET_BASE_URL")
        if not self.api_base_url:
            raise ValueError("Environment variable VET_BASE_URL is not set")

class APIResponse(BaseModel):
    identifier: str
    status_code: int
    error_message: Optional[str] = None
    response_data: Optional[Dict] = None
    
    model_config = ConfigDict(
        frozen=True,
        extra="forbid"
    )

class EndpointFormatter(Protocol):
    def format_identifier(self, identifier: str) -> str:
        ...

class StandardFormatter:
    def format_identifier(self, identifier: str) -> str:
        return identifier.strip()

class APIEndpoint(Enum):
    LN_PROFILE = ("linkedin/v1/profile/{identifier}", StandardFormatter())
    LN_COMPANY = ("linkedin/v1/company/{identifier}/details", StandardFormatter())
    LN_POST = ("linkedin/v1/post/{identifier}/info", StandardFormatter())
    LN_COMPANY_POSTS = ("linkedin/v1/company/{identifier}/posts?type=all", StandardFormatter())
    FB_URL_RESOLVER = ("facebook/v1/url-resolver", StandardFormatter())
    FB_PROFILE_FEED = ("facebook/v1/pages/{identifier}/feed", StandardFormatter())
    TWITTER_PROFILE = ("twitter/v1/profile/{identifier}/details", StandardFormatter())
    TWITTER_TWEETS = ("twitter/v1/profile/{identifier}/tweets", StandardFormatter())

    def __new__(cls, template: str, formatter: EndpointFormatter):
        obj = object.__new__(cls)
        obj._value_ = template
        obj._template = template
        obj._formatter = formatter
        return obj

    def format(self, identifier: str) -> str:
        clean_id = self._formatter.format_identifier(identifier)
        return self._template.format(identifier=clean_id)

class VetricClient:
    def __init__(self, settings: APISettings, platform: Platform, api_key: APIKey, resource_type: ResourceType):
        self.settings = settings
        self.platform = platform
        self.api_key = api_key
        self.resource_type = resource_type
        self.data: List[Dict] = []
        
        # Get the actual API key value
        self.api_key_value = self.api_key.get_value()
        
        if not self.api_key_value:
            raise ValueError(f"Missing API key for {self.api_key.name}")
        if not self.settings.api_base_url:
            raise ValueError("Missing API base URL")
    
    @property
    def headers(self) -> Dict[str, str]:
        return {"x-api-key": self.api_key_value}  # Use the stored value

    @property
    def endpoint(self) -> APIEndpoint:  # Fixed return type
        endpoint_map = {
            (Platform.LINKEDIN, ResourceType.PEOPLE): APIEndpoint.LN_PROFILE,
            (Platform.LINKEDIN, ResourceType.COMPANY): APIEndpoint.LN_COMPANY,
            (Platform.LINKEDIN, ResourceType.POST): APIEndpoint.LN_POST,
            (Platform.LINKEDIN, ResourceType.COMPANY_POSTS): APIEndpoint.LN_COMPANY_POSTS,
            (Platform.FACEBOOK, ResourceType.FB_RESOLVER): APIEndpoint.FB_URL_RESOLVER,
            (Platform.FACEBOOK, ResourceType.FB_FEED): APIEndpoint.FB_PROFILE_FEED,
            (Platform.TWITTER, ResourceType.TWITTER_PROFILE): APIEndpoint.TWITTER_PROFILE,
            (Platform.TWITTER, ResourceType.TWITTER_TWEETS): APIEndpoint.TWITTER_TWEETS
        }
        try:
            return endpoint_map[(self.platform, self.resource_type)]
        except KeyError:
            raise ValueError(f"No endpoint configured for platform {self.platform} and resource type {self.resource_type}")

    def get_url(self, identifier: str) -> str:
        # Special handling for Facebook URL resolver - add URL as query parameter
        if self.resource_type == ResourceType.FB_RESOLVER:
            return f"{self.settings.api_base_url.rstrip('/')}/facebook/v1/url-resolver?url={identifier}"
        else:
            endpoint_url = self.endpoint.format(identifier)
            return f"{self.settings.api_base_url.rstrip('/')}/{endpoint_url}"

    def process_response(self, response: requests.Response, identifier: str) -> APIResponse:
        try:
            response.raise_for_status()
            return APIResponse(
                identifier=identifier,
                status_code=response.status_code,
                response_data=response.json()
            )
        except requests.exceptions.JSONDecodeError as e:
            return APIResponse(
                identifier=identifier,
                status_code=response.status_code,
                error_message=f"Invalid JSON response: {str(e)}"
            )
        except Exception as e:
            return APIResponse(
                identifier=identifier,
                status_code=500,
                error_message=str(e)
            )

    def fetch_single(self, identifier: str) -> None:
        if not identifier:
            return
        try:
            url = self.get_url(identifier)
            
            # Special handling for Facebook feed - use POST
            if self.resource_type == ResourceType.FB_FEED:
                response = requests.post(
                    url,
                    headers=self.headers,
                    timeout=self.settings.request_timeout_seconds
                )
            else:
                # URL resolver and all other endpoints use GET
                response = requests.get(
                    url,
                    headers=self.headers,
                    timeout=self.settings.request_timeout_seconds
                )
            
            return self.process_response(response, identifier)
        except requests.exceptions.RequestException as e:
            logfire.error(f"Vetric API Request Error: {str(e)}")
            return APIResponse(
                identifier=identifier,
                status_code=500,
                error_message=str(e)
            )
     
    def fetch_batch(self, identifiers: List[str]) -> List[Dict]:
        self.data = []
        valid_identifiers = [id for id in identifiers if id]
        if not valid_identifiers:
            return []
            
        threads = min(self.settings.max_concurrent_requests, len(valid_identifiers))
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=threads) as executor:
            results = list(tqdm(
                executor.map(self.fetch_single, valid_identifiers),
                total=len(valid_identifiers),
                desc="Fetching profiles"
            ))
            
            # Process the results and extract the data
            for result in results:
                if result and isinstance(result, APIResponse) and result.response_data:
                    # Add the response data to our collection
                    self.data.append({
                        'identifier': result.identifier,
                        'status_code': result.status_code, 
                        'response_data': result.response_data,
                        'error_message': result.error_message
                    })
        
        logfire.info(f"Processed {len(results)} API responses, collected {len(self.data)} valid results")
        
        return self.data


class VetricClientRunner:
    def __init__(self):
        try:
            self.settings = APISettings()
        except ValueError as e:
            logfire.error(f"Error initializing API settings: {str(e)}")
            raise
        
    def get_people(self, identifiers: List[str]) -> str:
        client = VetricClient(
            settings=self.settings,
            api_key=APIKey.LN_HIGH_VOLUME, 
            platform=Platform.LINKEDIN,
            resource_type=ResourceType.PEOPLE
        )
        return client.fetch_batch(identifiers)
    
    def get_people_by_urn(self, identifier: str) -> dict:
        client = VetricClient(
            settings=self.settings,
            api_key=APIKey.LN_LOW_VOLUME, 
            platform=Platform.LINKEDIN,
            resource_type=ResourceType.PEOPLE
        )
        return client.fetch_single(identifier)

    def get_companies(self, identifiers: List[str]) -> str:
        client = VetricClient(
            settings=self.settings,
            api_key=APIKey.LN_HIGH_VOLUME,
            platform=Platform.LINKEDIN, 
            resource_type=ResourceType.COMPANY
        )
        return client.fetch_batch(identifiers)

    def get_posts(self, identifiers: List[str]) -> str:
        client = VetricClient(
            settings=self.settings,
            api_key=APIKey.LN_POSTS,
            platform=Platform.LINKEDIN,
            resource_type=ResourceType.POST
        )
        return client.fetch_batch(identifiers)
    
    def get_company_posts(self, identifiers: List[str]) -> str:
        client = VetricClient(
            settings=self.settings,
            api_key=APIKey.LN_POSTS,
            platform=Platform.LINKEDIN,
            resource_type=ResourceType.COMPANY_POSTS
        )
        return client.fetch_batch(identifiers)
    
    def resolve_fb_url(self, identifier: str) -> APIResponse:
        """Resolve Facebook URL to get profile ID"""
        client = VetricClient(
            settings=self.settings,
            api_key=APIKey.FB_POSTS,
            platform=Platform.FACEBOOK,
            resource_type=ResourceType.FB_RESOLVER
        )
        return client.fetch_single(identifier)
    
    def get_fb_profile_feed(self, identifier: str) -> APIResponse:
        """Get Facebook profile feed using profile ID"""
        client = VetricClient(
            settings=self.settings,
            api_key=APIKey.FB_POSTS,
            platform=Platform.FACEBOOK,
            resource_type=ResourceType.FB_FEED
        )
        return client.fetch_single(identifier)
    
    def get_twitter_profile(self, identifier: str) -> APIResponse:
        """Get Twitter profile details using username or profile ID"""
        client = VetricClient(
            settings=self.settings,
            api_key=APIKey.X_POSTS,
            platform=Platform.TWITTER,
            resource_type=ResourceType.TWITTER_PROFILE
        )
        return client.fetch_single(identifier)
    
    def get_twitter_tweets(self, identifier: str) -> APIResponse:
        """Get Twitter tweets using profile ID"""
        client = VetricClient(
            settings=self.settings,
            api_key=APIKey.X_POSTS,
            platform=Platform.TWITTER,
            resource_type=ResourceType.TWITTER_TWEETS
        )
        return client.fetch_single(identifier)