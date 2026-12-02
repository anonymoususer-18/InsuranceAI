from functools import lru_cache

from pydantic import Field

from insurehub_common.settings import CommonSettings


class Settings(CommonSettings):
    database_url: str = "sqlite:///./data/quote.db"
    catalog_service_url: str = "http://localhost:8002"
    quote_ttl_days: int = Field(default=7, ge=1, le=30)


@lru_cache
def get_settings() -> Settings:
    return Settings()
