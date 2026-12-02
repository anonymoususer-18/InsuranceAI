from functools import lru_cache

from insurehub_common.settings import CommonSettings


class Settings(CommonSettings):
    database_url: str = "sqlite:///./data/catalog.db"
    seed_on_startup: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
