
from typing import Any

import httpx

from backend.app.core.config import get_settings
from backend.app.mcp.auth import get_mcp_identity


class CommerceAPIError(RuntimeError):
    """Raised when a Commerce API request fails."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message)

        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "status_code": self.status_code,
            "code": self.code,
            "message": self.message,
            "details": self.details,
        }


class CommerceClient:
    """Authenticated asynchronous Commerce API client."""

    def __init__(
        self,
        base_url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        settings = get_settings()

        self.base_url = (
            base_url
            or f"http://127.0.0.1:{settings.port}"
        ).rstrip("/")

        self.api_prefix = settings.api_prefix

        self.transport = transport

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> Any:
        identity = get_mcp_identity()

        if (
            not path.startswith("/")
            or path.startswith("//")
            or ".." in path
            or "://" in path
            or "\\" in path
            or "?" in path
            or "#" in path
            or "%" in path
        ):
            raise ValueError(
                "Invalid Commerce API path"
            )

        url = (
            f"{self.base_url}"
            f"{self.api_prefix}"
            f"{path}"
        )

        headers = {
            "Authorization": (
                f"Bearer {identity.access_token}"
            ),
            "Accept": "application/json",
        }

        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(
                    30.0,
                    connect=5.0,
                ),
                transport=self.transport,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                response = await client.request(
                    method=method,
                    url=url,
                    headers=headers,
                    params=params,
                    json=json,
                )

        except httpx.TimeoutException as exc:
            raise CommerceAPIError(
                status_code=504,
                code="COMMERCE_TIMEOUT",
                message=(
                    "Commerce API request timed out"
                ),
            ) from exc

        except httpx.RequestError as exc:
            raise CommerceAPIError(
                status_code=503,
                code="COMMERCE_UNAVAILABLE",
                message=(
                    "Commerce API is unavailable"
                ),
            ) from exc

        if response.status_code == 204:
            return None

        if response.status_code >= 500:
            raise CommerceAPIError(
                status_code=response.status_code,
                code="COMMERCE_SERVER_ERROR",
                message=(
                    "Commerce API could not "
                    "complete the request"
                ),
            )

        try:
            payload = response.json()

        except ValueError as exc:
            raise CommerceAPIError(
                status_code=502,
                code="INVALID_COMMERCE_RESPONSE",
                message=(
                    "Commerce API returned "
                    "an invalid response"
                ),
            ) from exc

        if not response.is_success:
            error = (
                payload.get("error", {})
                if isinstance(payload, dict)
                else {}
            )

            if not isinstance(error, dict):
                error = {}

            allowed_details = {
                "violations",
                "proposed_subtotal",
                "proposed_delivery_fee",
                "proposed_total",
            }

            details = {
                key: value
                for key, value in error.items()
                if key in allowed_details
            }

            raise CommerceAPIError(
                status_code=response.status_code,
                code=str(
                    error.get(
                        "code",
                        "COMMERCE_REQUEST_FAILED",
                    )
                ),
                message=str(
                    error.get(
                        "message",
                        "Commerce API request failed",
                    )
                ),
                details=details,
            )

        return payload

    async def get(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
    ) -> Any:
        return await self.request(
            "GET",
            path,
            params=params,
        )

    async def post(
        self,
        path: str,
        *,
        json: dict[str, Any] | None = None,
    ) -> Any:
        return await self.request(
            "POST",
            path,
            json=json,
        )

    async def patch(
        self,
        path: str,
        *,
        json: dict[str, Any] | None = None,
    ) -> Any:
        return await self.request(
            "PATCH",
            path,
            json=json,
        )

    async def delete(
        self,
        path: str,
    ) -> Any:
        return await self.request(
            "DELETE",
            path,
        )
