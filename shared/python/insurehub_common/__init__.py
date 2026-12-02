"""Infrastructure shared by all InsureHub services. Domain logic must NOT live here."""

from insurehub_common.app_factory import create_app
from insurehub_common.auth import (
    CurrentUser,
    create_access_token,
    get_current_user,
    get_optional_user,
    require_admin,
    require_internal_token,
)
from insurehub_common.http import ServiceClient, UpstreamError
from insurehub_common.settings import CommonSettings
from insurehub_common.utils import new_id, utcnow

__all__ = [
    "CommonSettings",
    "CurrentUser",
    "ServiceClient",
    "UpstreamError",
    "create_access_token",
    "create_app",
    "get_current_user",
    "get_optional_user",
    "new_id",
    "require_admin",
    "require_internal_token",
    "utcnow",
]
