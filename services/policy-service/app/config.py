from functools import lru_cache

from insurehub_common.settings import CommonSettings


class Settings(CommonSettings):
    database_url: str = "sqlite:///./data/policy.db"
    quote_service_url: str = "http://localhost:8003"


@lru_cache
def get_settings() -> Settings:
    return Settings()
