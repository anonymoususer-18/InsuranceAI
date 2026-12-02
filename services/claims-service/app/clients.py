from functools import lru_cache
from typing import Any

from app.config import get_settings
from insurehub_common.http import ServiceClient, UpstreamError


class PolicyNotFoundError(Exception):
    pass


class PolicyClient:
    def __init__(self, http: ServiceClient) -> None:
        self.http = http

    def get_policy(self, policy_id: str, user_token: str) -> dict[str, Any]:
        res = self.http.get(f"/api/policies/{policy_id}", token=user_token)
        if res.status_code == 404:
            raise PolicyNotFoundError(policy_id)
        if res.status_code != 200:
            raise UpstreamError("policy-service", f"status_{res.status_code}", res.status_code)
        return res.json()


@lru_cache
def get_policy_client() -> PolicyClient:
    s = get_settings()
    return PolicyClient(
        ServiceClient("policy-service", s.policy_service_url, s.http_timeout_seconds)
    )
