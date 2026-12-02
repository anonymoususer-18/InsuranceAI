from functools import lru_cache
from typing import Any

from app.config import get_settings
from insurehub_common.http import ServiceClient, UpstreamError


class PolicyNotFoundError(Exception):
    pass


class PolicyClient:
    def __init__(self, http: ServiceClient, internal_token: str) -> None:
        self.http = http
        self.internal_token = internal_token

    def get_policy(self, policy_id: str, user_token: str) -> dict[str, Any]:
        res = self.http.get(f"/api/policies/{policy_id}", token=user_token)
        if res.status_code == 404:
            raise PolicyNotFoundError(policy_id)
        if res.status_code != 200:
            raise UpstreamError("policy-service", f"status_{res.status_code}", res.status_code)
        return res.json()

    def activate(self, policy_id: str, payment_id: str) -> dict[str, Any]:
        res = self.http.post(
            f"/internal/policies/{policy_id}/activate",
            internal_token=self.internal_token,
            json={"payment_id": payment_id},
        )
        if res.status_code != 200:
            raise UpstreamError("policy-service", f"activate_{res.status_code}", res.status_code)
        return res.json()


@lru_cache
def get_policy_client() -> PolicyClient:
    s = get_settings()
    http = ServiceClient("policy-service", s.policy_service_url, s.http_timeout_seconds)
    return PolicyClient(http, s.internal_service_token)
