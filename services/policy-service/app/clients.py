from functools import lru_cache
from typing import Any

from app.config import get_settings
from insurehub_common.http import ServiceClient, UpstreamError


class QuoteNotFoundError(Exception):
    pass


class QuoteClient:
    def __init__(self, http: ServiceClient) -> None:
        self.http = http

    def get_quote(self, quote_id: str, user_token: str) -> dict[str, Any]:
        # Forward the caller's token so quote-service applies its own ownership rules.
        res = self.http.get(f"/api/quotes/{quote_id}", token=user_token)
        if res.status_code == 404:
            raise QuoteNotFoundError(quote_id)
        if res.status_code != 200:
            raise UpstreamError("quote-service", f"status_{res.status_code}", res.status_code)
        return res.json()


@lru_cache
def get_quote_client() -> QuoteClient:
    s = get_settings()
    return QuoteClient(ServiceClient("quote-service", s.quote_service_url, s.http_timeout_seconds))
