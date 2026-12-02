from functools import lru_cache

from insurehub_common.settings import CommonSettings


class Settings(CommonSettings):
    database_url: str = "sqlite:///./data/payment.db"
    policy_service_url: str = "http://localhost:8004"


@lru_cache
def get_settings() -> Settings:
    return Settings()
