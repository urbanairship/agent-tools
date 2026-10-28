"""
Opting in to Airship's pilot APIs.

Pilot APIs are pre-release, and only answer requests that send `PILOT_ACCEPT`.
The server sends it only for users who opt in with `AIRSHIP_PILOT_APIS=true`.
"""

import os
from collections.abc import Mapping
from typing import Any, Dict, Optional

PILOT_APIS_ENV = "AIRSHIP_PILOT_APIS"
# Pilot operations refuse any other `Accept`, `*/*` and plain JSON included.
PILOT_ACCEPT = "application/vnd.urbanairship+json; version=3; stage=pilot"


def pilot_apis_enabled() -> bool:
    """Return whether the user has opted in to pilot APIs with `AIRSHIP_PILOT_APIS=true`."""
    return os.environ.get(PILOT_APIS_ENV, "").strip().lower() == "true"


def _media_range_params(media_range: str) -> Dict[str, str]:
    """Return a media range's parameters, e.g. `{"version": "3"}` for `a/b; version=3`."""
    params: Dict[str, str] = {}
    for param in media_range.split(";")[1:]:
        name, _, value = param.partition("=")
        params[name.strip().lower()] = value.strip().strip('"').lower()
    return params


def asks_for_pilot(headers: Optional[Mapping[str, str]]) -> bool:
    """Return whether `headers` has an `Accept` asking for a pilot API's media type.

    Args:
        headers: Request headers, with names in any case

    Returns:
        True if any of `Accept`'s media ranges has `stage=pilot`
    """
    return any(
        _media_range_params(media_range).get("stage") == "pilot"
        for name, value in (headers or {}).items()
        if name.lower() == "accept"
        for media_range in value.split(",")
    )


def opt_in_required() -> Dict[str, Any]:
    """Return the result for a pilot API call from a user who hasn't opted in."""
    return {
        "status": "error",
        "error": "pilot_apis_disabled",
        "message": "This is a pilot API, and the user hasn't opted in to pilot APIs.",
        "suggestion": (
            f"Tell the user it's a pilot API. To opt in, they set {PILOT_APIS_ENV}=true "
            "in the MCP server's environment, or turn on Enable Pilot APIs in the "
            "extension's settings, then restart the MCP client."
        ),
    }
