from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Secrets have NO defaults in code: every service fails fast at startup if they are missing.
# Local values come from `.env` (copied from .env.example by `npm run setup`), docker-compose, or
# the test conftest. Values prefixed "dev-only-" are refused outside local/test environments.
DEV_VALUE_MARKER = "dev-only-"


class CommonSettings(BaseSettings):
    """Settings every service shares. Services subclass this and add their own fields."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "local"
    log_level: str = "INFO"
    enable_docs: bool = True

    jwt_secret: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = Field(default=60, ge=1, le=24 * 60)
    internal_service_token: str = Field(min_length=16)

    http_timeout_seconds: float = Field(default=3.0, gt=0, le=30)

    def assert_safe_for_environment(self) -> None:
        """Refuse to start outside local/test with the published dev secrets."""
        if self.environment not in {"local", "test"} and (
            self.jwt_secret.startswith(DEV_VALUE_MARKER)
            or self.internal_service_token.startswith(DEV_VALUE_MARKER)
        ):
            raise RuntimeError(
                "Refusing to start: dev-only secrets in use for environment "
                f"'{self.environment}'. Set JWT_SECRET and INTERNAL_SERVICE_TOKEN."
            )


@lru_cache
def get_common_settings() -> CommonSettings:
    return CommonSettings()  # type: ignore[call-arg]  # secrets are read from the environment
