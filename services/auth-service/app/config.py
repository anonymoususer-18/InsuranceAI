from functools import lru_cache

from pydantic import Field

from insurehub_common.settings import CommonSettings


class Settings(CommonSettings):
    database_url: str = "sqlite:///./data/auth.db"
    password_hash_iterations: int = Field(default=310_000, ge=1_000)
    admin_email: str | None = None
    admin_password: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
