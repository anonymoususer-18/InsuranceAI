"""Outbound service-to-service HTTP client with timeouts, a single GET retry and request-id
propagation. Any transport failure or 5xx becomes `UpstreamError` → HTTP 502 at our boundary."""

import logging
from typing import Any

import httpx

from insurehub_common.observability import request_id_var

logger = logging.getLogger("insurehub")


class UpstreamError(Exception):
    def __init__(self, service: str, detail: str, status_code: int | None = None) -> None:
        super().__init__(f"{service}: {detail}")
        self.service = service
        self.detail = detail
        self.status_code = status_code


class ServiceClient:
    def __init__(
        self,
        service: str,
        base_url: str,
        timeout: float = 3.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.service = service
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport
        )

    def _headers(self, token: str | None, internal_token: str | None) -> dict[str, str]:
        headers = {"X-Request-ID": request_id_var.get()}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if internal_token:
            headers["X-Internal-Token"] = internal_token
        return headers

    def request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        internal_token: str | None = None,
        json: Any = None,
        params: dict[str, Any] | None = None,
    ) -> httpx.Response:
        attempts = 2 if method.upper() == "GET" else 1
        last_exc: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                response = self._client.request(
                    method,
                    path,
                    headers=self._headers(token, internal_token),
                    json=json,
                    params=params,
                )
            except httpx.HTTPError as exc:
                last_exc = exc
                logger.warning(
                    "upstream_transport_error",
                    extra={"extra_fields": {"upstream": self.service, "attempt": attempt}},
                )
                continue
            if response.status_code >= 500:
                last_exc = UpstreamError(self.service, "server_error", response.status_code)
                continue
            return response
        raise UpstreamError(self.service, "unavailable") from last_exc

    def get(self, path: str, **kwargs: Any) -> httpx.Response:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs: Any) -> httpx.Response:
        return self.request("POST", path, **kwargs)

    def close(self) -> None:
        self._client.close()
