"""Security helpers for admin authentication and safe adapter URL validation."""

from __future__ import annotations

import secrets
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException, Request

_URL_SCHEME_RULES: dict[str, tuple[str, ...]] = {
    "endpoint_url": ("http", "https"),
    "negotiate_url": ("http", "https"),
    "ws_url": ("ws", "wss"),
}


def extract_admin_token(
    *,
    authorization: str | None = None,
    x_admin_token: str | None = None,
) -> str | None:
    """Extract bearer or header token supplied by an operator client."""
    if authorization:
        scheme, _, value = authorization.strip().partition(" ")
        if scheme.lower() == "bearer" and value.strip():
            return value.strip()
    if x_admin_token and x_admin_token.strip():
        return x_admin_token.strip()
    return None


def verify_admin_token(
    expected_token: str | None,
    request: Request,
) -> None:
    """Enforce constant-time Bearer / X-Admin-Token authentication when configured."""
    if expected_token is None:
        return

    supplied = extract_admin_token(
        authorization=request.headers.get("authorization"),
        x_admin_token=request.headers.get("x-admin-token"),
    )
    if supplied is None or not secrets.compare_digest(supplied, expected_token):
        raise HTTPException(
            status_code=401,
            detail="Valid Bearer or X-Admin-Token header required for operator mutations",
            headers={"WWW-Authenticate": "Bearer"},
        )


def validate_adapter_config(config: Mapping[str, Any]) -> None:
    """Reject unsafe URL schemes or malformed upstream URLs inside adapter_config."""
    for field_name, allowed_schemes in _URL_SCHEME_RULES.items():
        if field_name not in config or config[field_name] is None:
            continue
        raw_url = config[field_name]
        if not isinstance(raw_url, str) or not raw_url.strip():
            raise ValueError(f"adapter_config.{field_name} must be a non-empty URL string")
        parsed = urlparse(raw_url.strip())
        if parsed.scheme.lower() not in allowed_schemes or not parsed.netloc:
            allowed = ", ".join(allowed_schemes)
            raise ValueError(
                f"adapter_config.{field_name} must use one of [{allowed}] with a valid host"
            )
