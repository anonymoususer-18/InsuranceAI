"""JWT verification and authorization dependencies.

Every service verifies tokens itself (see docs/adr/0002). Only auth-service *issues* tokens in
production code; tests use `create_access_token` to mint them.
"""

import hmac
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated

import jwt
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from insurehub_common.settings import CommonSettings, get_common_settings
from insurehub_common.utils import utcnow

_bearer = HTTPBearer(auto_error=False)

ROLE_CUSTOMER = "customer"
ROLE_ADMIN = "admin"


@dataclass(frozen=True)
class CurrentUser:
    id: str
    email: str
    role: str
    token: str

    @property
    def is_admin(self) -> bool:
        return self.role == ROLE_ADMIN


def create_access_token(
    *, user_id: str, email: str, role: str, settings: CommonSettings | None = None
) -> str:
    settings = settings or get_common_settings()
    now = utcnow()
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_expire_minutes)).timestamp()),
        "iss": "insurehub-auth",
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str, settings: CommonSettings) -> CurrentUser:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],  # pin algorithm: blocks alg=none / confusion
            issuer="insurehub-auth",
            options={"require": ["sub", "exp", "iat", "role"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("token_expired") from exc
    except jwt.PyJWTError as exc:
        raise _unauthorized("invalid_token") from exc
    return CurrentUser(
        id=str(claims["sub"]),
        email=str(claims.get("email", "")),
        role=str(claims["role"]),
        token=token,
    )


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    settings: Annotated[CommonSettings, Depends(get_common_settings)],
) -> CurrentUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized("not_authenticated")
    return decode_token(credentials.credentials, settings)


def get_optional_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    settings: Annotated[CommonSettings, Depends(get_common_settings)],
) -> CurrentUser | None:
    if credentials is None:
        return None
    return decode_token(credentials.credentials, settings)


def require_admin(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
    if not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="admin_only")
    return user


def require_internal_token(
    settings: Annotated[CommonSettings, Depends(get_common_settings)],
    x_internal_token: Annotated[str | None, Header()] = None,
) -> None:
    """Guard for /internal/* endpoints (service-to-service only; blocked at the gateway)."""
    expected = settings.internal_service_token.encode()
    if not x_internal_token or not hmac.compare_digest(x_internal_token.encode(), expected):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="internal_only")
