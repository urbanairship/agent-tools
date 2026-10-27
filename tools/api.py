"""
Tools for Airship API operations.
All tools that perform API operations (non-informational).

Auth: OAuth 2.0 client credentials only.
Call ``init_oauth()`` once at server startup. It fetches a JWT from the Airship
OAuth token endpoint, creates the HTTP client, and starts a background task that
proactively refreshes the token before it expires.

The httpx.AsyncClient persists for the server lifetime.
Call cleanup() on shutdown to close the client and cancel the refresh task.
"""

# =============================================================================
# OpenAPI Coverage Documentation
# =============================================================================
# This module implements a selective subset of the Airship API, following the
# "selective, not 1:1" approach from project requirements (API-01).
#
# COVERED OPERATIONS (from OpenAPI /api/push, /api/segments, /api/channels):
#   POST   /api/push                          -> send_custom_push, send_message_center_message
#   POST   /api/push/validate                 -> validate_push_payload
#   GET    /api/channels/{channel_id}         -> lookup_channel
#   GET    /api/channels/{channel_id}/tags    -> get_channel_tags
#   GET    /api/channels/{channel_id}/attributes -> get_channel_attributes
#   GET    /api/segments                      -> list_segments
#   GET    /api/segments/{segment_id}         -> get_segment_info
#   POST   /api/segments                      -> create_segment
#   DELETE /api/segments/{segment_id}         -> delete_segment
#   GET    /api/named_users/{named_user_id}   -> lookup_named_user
#   POST   /api/in-app-automations/{ref}/pause  -> pause_in_app_automation
#   POST   /api/in-app-automations/{ref}/resume -> resume_in_app_automation
#   POST   /api/in-app-automations/{ref}/start  -> start_in_app_automation
#   /api/messages/composer/...           -> generated from the OpenAPI schema
#                                           (tools/openapi.py)
#
# NOT YET IMPLEMENTED (candidates for future phases):
#   POST   /api/schedules                     -> scheduled push
#   GET    /api/schedules                     -> list scheduled pushes
#   DELETE /api/schedules/{id}                -> cancel scheduled push
#   POST   /api/channels/tags                 -> bulk tag management
#   POST   /api/named_users/associate         -> associate channel to named user
#   POST   /api/named_users/disassociate      -> disassociate channel
#   POST   /api/named_users/uninstall         -> channel uninstall
#
# INTENTIONALLY ACCESSED VIA SKILL, NOT WRAPPED:
#   GET    /api/reports/activity/details              -> skills/api/reports
#   GET    /api/reports/sends                         -> skills/api/reports
#   GET    /api/reports/opens                         -> skills/api/reports
#   GET    /api/reports/devices                       -> skills/api/reports
#   GET    /api/reports/optins                        -> skills/api/reports
#   GET    /api/reports/optouts                       -> skills/api/reports
#   GET    /api/reports/responses/{push_id}           -> skills/api/reports
#   GET    /api/reports/perpush/detail/{push_id}      -> skills/api/reports
#   GET    /api/reports/perpush/series/{push_id}      -> skills/api/reports
#   GET    /api/reports/perpush/pushbody/{push_id}    -> skills/api/reports
#   GET    /api/reports/pergroup/detail/{group_id}    -> skills/api/reports
#   GET    /api/reports/pergroup/series/{group_id}    -> skills/api/reports
#   GET    /api/reports/experiment/overview/{push_id} -> skills/api/reports
#   GET    /api/reports/experiment/detail/{push_id}/{variant_id} -> skills/api/reports
#   GET    /api/reports/events                        -> skills/api/reports
#   GET    /api/reports/events/summary/perpush/{push_id}  -> skills/api/reports
#   GET    /api/reports/events/summary/pergroup/{group_id} -> skills/api/reports
#
# Design rationale: Focus on high-value operations that LLMs need most frequently
# for push notification workflows. Bulk operations and advanced features can be
# added incrementally based on usage patterns.
#
# Reports endpoints are read-only GETs with rich semantics (precision,
# pagination, freshness, A/B branching) that are better encoded in skill
# instructions than in tool signatures. Wrapping all 17 as MCP tools would
# degrade tool selection accuracy across the server. Execute these via
# call_airship_api after fetching guidance with get_skill("reports").
# =============================================================================

import asyncio
import os
import sys
import httpx
from typing import Dict, Any, Literal, Optional
from urllib.parse import urlparse
from pydantic import ValidationError
from .auth import AirshipAuth
from .validators import PushToTagPayload, PushToChannelPayload, MessageCenterPayload, transform_validation_error
from .errors import transform_api_error, transform_public_api_error


# Globals — populated by init_oauth() at server startup.
auth: Optional[AirshipAuth] = None
client: Optional[httpx.AsyncClient] = None
_refresh_task: Optional[asyncio.Task] = None

# Refresh this many seconds before the token expires.
_REFRESH_BUFFER_SECONDS = 300
# Minimum sleep between refresh attempts regardless of TTL.
_REFRESH_MIN_SLEEP_SECONDS = 60.0
# Sleep interval when token expiry is unknown.
_REFRESH_UNKNOWN_INTERVAL_SECONDS = 1800.0


async def _token_refresh_loop() -> None:
    """Background task: proactively refresh the OAuth token before it expires.

    Sleeps until _REFRESH_BUFFER_SECONDS before the token expires, then fetches
    a new token and swaps the HTTP client. On failure, retries after an
    increasing back-off until successful, then resumes normal scheduling.
    """
    global client
    retry_delay = _REFRESH_MIN_SLEEP_SECONDS

    while True:
        # Determine how long to sleep before the next refresh attempt.
        ttl = auth.seconds_until_expiry() if auth else None
        if ttl is None:
            sleep_for = _REFRESH_UNKNOWN_INTERVAL_SECONDS
        else:
            # Clamp to a minimum to avoid busy-looping when TTL is very short.
            sleep_for = max(_REFRESH_MIN_SLEEP_SECONDS, ttl - _REFRESH_BUFFER_SECONDS)

        await asyncio.sleep(sleep_for)

        try:
            await auth.fetch_oauth_token()
            # Headers are baked into the client at construction time, so
            # build the new client before swapping to minimise the window
            # where requests could observe a closed connection.
            new_client = auth.create_client(api="go")
            old_client, client = client, new_client
            if old_client is not None:
                await old_client.aclose()
            print("OAuth token refreshed.", file=sys.stderr)
            retry_delay = _REFRESH_MIN_SLEEP_SECONDS  # reset on success
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(
                f"OAuth token refresh failed: {exc}. "
                f"Retrying in {retry_delay:.0f}s.",
                file=sys.stderr,
            )
            await asyncio.sleep(retry_delay)
            # Exponential back-off up to 10 minutes.
            retry_delay = min(retry_delay * 2, 600.0)


async def init_oauth() -> None:
    """Initialize OAuth 2.0 authentication and start the background refresh task.

    Creates an AirshipAuth instance, fetches the initial JWT, builds the HTTP
    client, and launches a background task that refreshes the token before it
    expires. Idempotent: cleans up any prior state before reinitialising.
    Raises on any failure so the server fails fast at startup.
    """
    global auth, client, _refresh_task

    # Cancel any existing refresh task before reinitialising.
    if _refresh_task is not None:
        _refresh_task.cancel()
        try:
            await _refresh_task
        except asyncio.CancelledError:
            pass
        _refresh_task = None

    auth = AirshipAuth()
    await auth.fetch_oauth_token()
    client = auth.create_client(api="go")
    _refresh_task = asyncio.create_task(_token_refresh_loop())


async def cleanup() -> None:
    """Clean up resources. Call when the MCP server shuts down."""
    global auth, client, _refresh_task
    if _refresh_task is not None:
        _refresh_task.cancel()
        try:
            await _refresh_task
        except asyncio.CancelledError:
            pass
        _refresh_task = None
    if client is not None:
        await client.aclose()
        client = None
    auth = None


def _not_ready() -> Dict[str, Any]:
    """Standard error response when OAuth was not initialized at startup."""
    return {
        "status": "error",
        "message": "Server not initialized. Check logs - OAuth setup likely failed at startup.",
    }


_AUDIENCE_COMPOSERS = ("or", "and", "not")


def _is_broadcast(node: Any) -> bool:
    """True if `node` is or transitively contains an Airship broadcast selector."""
    if node == "all":
        return True
    if isinstance(node, dict):
        if node.get("all"):
            return True
        return any(_is_broadcast(node[k]) for k in _AUDIENCE_COMPOSERS if k in node)
    if isinstance(node, list):
        return any(_is_broadcast(c) for c in node)
    return False


# Helper functions for API calls
#
# NOTE: Segment endpoints (/api/segments) are not covered by any OAuth 2.0
# scope in the Airship API auth reference.  These tools may return 403 when
# authenticating via OAuth.  See:
# https://docs.airship.com/reference/integration/api-auth-reference/

async def _create_segment(name: str, criteria: Dict[str, Any]) -> Dict[str, Any]:
    """Create audience segment via Airship API."""

    payload = {
        "display_name": name,
        "criteria": criteria
    }

    response = await client.post("/api/segments", json=payload)
    response.raise_for_status()
    return response.json()


async def _get_segment(segment_id: str) -> Optional[Dict[str, Any]]:
    """Get segment details via Airship API. Returns None only on 404; re-raises all other errors."""
    try:
        response = await client.get(f"/api/segments/{segment_id}")
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            return None
        raise


async def _delete_segment(segment_id: str) -> None:
    """Delete segment via Airship API."""

    response = await client.delete(f"/api/segments/{segment_id}")
    response.raise_for_status()


# Tool functions
async def create_segment(
    name: str,
    criteria: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Create an audience segment.

    Args:
        name: Segment name
        criteria: Segment criteria definition
    """

    if client is None:
        return _not_ready()

    # Create segment
    result = await _create_segment(name, criteria)

    return {
        "status": "created",
        "segment_id": result.get("segment_id"),
        "name": name
    }


async def delete_segment(
    segment_id: str
) -> Dict[str, Any]:
    """
    Delete an audience segment.

    Args:
        segment_id: ID of segment to delete
    """

    if client is None:
        return _not_ready()

    # Get segment details first
    segment = await _get_segment(segment_id)

    if not segment:
        return {"status": "error", "reason": "Segment not found"}

    # Delete the segment
    await _delete_segment(segment_id)

    return {
        "status": "deleted",
        "segment_id": segment_id,
        "name": segment.get("name")
    }


async def lookup_channel(channel_id: str) -> Dict[str, Any]:
    """
    Look up channel information by channel ID.

    Retrieves comprehensive channel data including:
    - Platform (iOS, Android, Web, etc.)
    - Opt-in status for push notifications
    - Channel tags
    - Custom attributes
    - Creation and last registration timestamps

    Args:
        channel_id: The Airship channel ID to look up

    Returns:
        Dictionary with channel information or error status
    """
    if client is None:
        return _not_ready()

    try:
        response = await client.get(f"/api/channels/{channel_id}")
        response.raise_for_status()
        channel_data = response.json()

        return {
            "status": "found",
            "channel_id": channel_id,
            "channel": channel_data.get("channel", {}),
            "platform": channel_data.get("channel", {}).get("channel_type"),
            "opt_in": channel_data.get("channel", {}).get("opt_in"),
            "tags": channel_data.get("channel", {}).get("tags", []),
            "created": channel_data.get("channel", {}).get("created"),
            "last_registration": channel_data.get("channel", {}).get("last_registration")
        }
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            return {
                "status": "not_found",
                "channel_id": channel_id,
                "message": f"Channel {channel_id} not found. The channel may not be registered or the ID may be incorrect."
            }
        error_response = transform_api_error(e)
        error_response["channel_id"] = channel_id
        return error_response
    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }


async def get_channel_tags(channel_id: str) -> Dict[str, Any]:
    """
    Get tags for a specific channel.

    Args:
        channel_id: The Airship channel ID

    Returns:
        Dictionary with list of tags or error status
    """
    if client is None:
        return _not_ready()

    try:
        response = await client.get(f"/api/channels/{channel_id}/tags")
        response.raise_for_status()
        data = response.json()

        return {
            "status": "success",
            "channel_id": channel_id,
            "tags": data.get("tags", [])
        }
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            return {
                "status": "not_found",
                "channel_id": channel_id,
                "message": "Channel not found"
            }
        error_response = transform_api_error(e)
        error_response["channel_id"] = channel_id
        return error_response
    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }


async def get_channel_attributes(channel_id: str) -> Dict[str, Any]:
    """
    Get custom attributes for a specific channel.

    Args:
        channel_id: The Airship channel ID

    Returns:
        Dictionary with attributes or error status
    """
    if client is None:
        return _not_ready()

    try:
        response = await client.get(f"/api/channels/{channel_id}/attributes")
        response.raise_for_status()
        data = response.json()

        return {
            "status": "success",
            "channel_id": channel_id,
            "attributes": data.get("attributes", {})
        }
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            return {
                "status": "not_found",
                "channel_id": channel_id,
                "message": "Channel not found"
            }
        error_response = transform_api_error(e)
        error_response["channel_id"] = channel_id
        return error_response
    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }


async def list_segments() -> Dict[str, Any]:
    """
    List all audience segments.

    Returns:
        Dictionary with array of segments or error status
    """
    if client is None:
        return _not_ready()

    try:
        response = await client.get("/api/segments")
        response.raise_for_status()
        data = response.json()

        segments = data.get("segments", [])

        return {
            "status": "success",
            "count": len(segments),
            "segments": [
                {
                    "id": seg.get("id"),
                    "display_name": seg.get("display_name"),
                    "creation_date": seg.get("creation_date"),
                    "modification_date": seg.get("modification_date")
                }
                for seg in segments
            ]
        }
    except httpx.HTTPStatusError as e:
        return transform_api_error(e)
    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }


async def get_segment_info(segment_id: str) -> Dict[str, Any]:
    """
    Get detailed information about a specific segment.

    Args:
        segment_id: The segment ID to look up

    Returns:
        Dictionary with segment details including criteria or error status
    """
    if client is None:
        return _not_ready()

    try:
        segment = await _get_segment(segment_id)

        if not segment:
            return {
                "status": "not_found",
                "segment_id": segment_id,
                "message": "Segment not found"
            }

        return {
            "status": "found",
            "segment_id": segment_id,
            "display_name": segment.get("display_name"),
            "criteria": segment.get("criteria", {}),
            "creation_date": segment.get("creation_date"),
            "modification_date": segment.get("modification_date")
        }
    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }


async def lookup_named_user(named_user_id: str) -> Dict[str, Any]:
    """
    Look up a named user and their associated channels.

    Args:
        named_user_id: The named user ID to look up

    Returns:
        Dictionary with named user information and channels or error status
    """
    if client is None:
        return _not_ready()

    try:
        response = await client.get("/api/named_users", params={"id": named_user_id})
        response.raise_for_status()
        data = response.json()

        named_user = data.get("named_user", {})

        return {
            "status": "found",
            "named_user_id": named_user_id,
            "channels": named_user.get("channels", []),
            "tags": named_user.get("tags", []),
            "attributes": named_user.get("attributes", {})
        }
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            return {
                "status": "not_found",
                "named_user_id": named_user_id,
                "message": f"Named user {named_user_id} not found"
            }
        error_response = transform_api_error(e)
        error_response["named_user_id"] = named_user_id
        return error_response
    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }


async def send_custom_push(
    payload: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Send a push notification with a custom payload.

    This is the universal tool for sending ANY push notification supported by the Airship API.
    For payload examples and documentation, refer to the push-examples resource.

    Supports:
    - All audience types: tags, channel IDs, named users, segments, complex AND/OR logic
    - Platform-specific notifications (iOS, Android)
    - Actions: landing pages, deep links, URLs
    - Message Center messages with HTML
    - Media attachments, interactive buttons, localization
    - Test mode, scheduled sends, transactional messages

    Common Audience Formats:
    - Tag: {"audience": {"tag": "users"}}
    - iOS Channel: {"audience": {"ios_channel": "channel-id"}}
    - Android Channel: {"audience": {"android_channel": "channel-id"}}
    - Named User: {"audience": {"named_user": "user_123"}}
    - Multiple: {"audience": {"or": [{"ios_channel": "id1"}, {"android_channel": "id2"}]}}

    Args:
        payload: Complete push payload dictionary (sent to /api/push endpoint)

    Returns:
        Dictionary with status, app_key, push_ids, admin_urls, and full API response

    Note: For complete payload examples, consult the push-examples resource which includes
    examples for all audience types, actions, and special features.
    """

    if client is None:
        return _not_ready()

    audience = payload.get("audience")
    if _is_broadcast(audience):
        return {
            "status": "error",
            "error": "broadcast_blocked",
            "message": "send_custom_push does not allow broadcast audience. Use send_push_to_tag or send_push_to_channel for targeted sends."
        }

    try:
        response = await client.post("/api/push", json=payload)
        response.raise_for_status()
        result = response.json()

        push_ids = result.get("push_ids", [])

        return {
            "status": "sent",
            "app_key": auth.app_key,
            "base_url": str(client.base_url),
            "payload": payload,
            "push_ids": push_ids,
            "result": result
        }
    except httpx.HTTPStatusError as e:
        # Use centralized error transformation
        error_response = transform_api_error(e, payload)
        error_response["app_key"] = auth.app_key

        # Add extra debug info for 401 errors
        if e.response.status_code == 401:
            error_response["base_url"] = str(client.base_url)
            error_response["auth_method"] = "oauth"

        return error_response
    except Exception as e:
        return {
            "status": "error",
            "error": "unexpected_error",
            "app_key": auth.app_key if auth else "unknown",
            "message": str(e),
            "payload": payload
        }


async def send_push_to_tag(
    tag: str,
    alert: str,
    title: str = None,
    platforms: list = None
) -> Dict[str, Any]:
    """
    Send a push notification to all devices with a specific tag.

    This is a convenience wrapper around send_custom_push for the most common
    use case: sending a simple notification to a tag group.

    Args:
        tag: The tag to send to (e.g., "news_subscribers", "premium_users")
        alert: The notification message body
        title: Optional notification title (recommended for Android/Web)
        platforms: List of platforms to target. Defaults to ["ios", "android"].
                   Options: "ios", "android", "web", "sms", "email", "open"

    Returns:
        Dictionary with status, push_ids, and admin_urls

    Example:
        send_push_to_tag("breaking_news", "New article published!", title="Breaking News")
    """
    # Validate inputs before building payload
    try:
        validated = PushToTagPayload(
            tag=tag,
            alert=alert,
            title=title,
            platforms=platforms or ["ios", "android"]
        )
    except ValidationError as e:
        return transform_validation_error(e)

    # Use validated fields
    tag = validated.tag
    alert = validated.alert
    title = validated.title
    platforms = validated.platforms

    # Build platform-specific notification
    notification = {}

    # iOS can use object alert
    if "ios" in platforms:
        ios_alert = {"body": alert}
        if title:
            ios_alert["title"] = title
        notification["ios"] = {"alert": ios_alert}

    # Android MUST use string alert with separate title (per research pitfall #1)
    if "android" in platforms:
        notification["android"] = {"alert": alert}
        if title:
            notification["android"]["title"] = title

    # Web MUST use string alert with separate title
    if "web" in platforms:
        notification["web"] = {"alert": alert}
        if title:
            notification["web"]["title"] = title

    # Fallback alert for any other platforms
    notification["alert"] = alert

    payload = {
        "audience": {"tag": tag},
        "device_types": platforms,
        "notification": notification
    }

    return await send_custom_push(payload)


async def send_push_to_channel(
    channel_id: str,
    platform: str,
    alert: str,
    title: str = None
) -> Dict[str, Any]:
    """
    Send a push notification to a specific channel ID.

    This is a convenience wrapper for sending to a single device/channel.

    Args:
        channel_id: The Airship channel ID
        platform: Platform type: "ios", "android", "web", "sms", "email", "open"
        alert: The notification message body
        title: Optional notification title (recommended for Android/Web)

    Returns:
        Dictionary with status, push_ids, and admin_urls

    Example:
        send_push_to_channel("abc123...", "ios", "Your order shipped!", title="Order Update")
    """
    # Validate inputs before building payload
    try:
        validated = PushToChannelPayload(
            channel_id=channel_id,
            platform=platform,
            alert=alert,
            title=title
        )
    except ValidationError as e:
        return transform_validation_error(e)

    # Use validated fields
    channel_id = validated.channel_id
    platform = validated.platform
    alert = validated.alert
    title = validated.title

    # Build audience selector based on platform
    audience_key = f"{platform}_channel"
    if platform == "web":
        audience_key = "web_channel"

    # Build platform-specific notification
    notification = {"alert": alert}

    if platform == "ios":
        ios_alert = {"body": alert}
        if title:
            ios_alert["title"] = title
        notification["ios"] = {"alert": ios_alert}
    elif platform in ["android", "web"]:
        # Android/Web MUST use string alert with separate title
        notification[platform] = {"alert": alert}
        if title:
            notification[platform]["title"] = title

    payload = {
        "audience": {audience_key: channel_id},
        "device_types": [platform],
        "notification": notification
    }

    return await send_custom_push(payload)


async def send_message_center_message(
    title: str,
    body_html: str,
    tag: str = None,
    channel_id: str = None,
    named_user: str = None,
    send_alert: bool = False,
    alert_text: str = None,
    expiry: str = None
) -> Dict[str, Any]:
    """
    Send a message center message with HTML content.

    Message center messages appear in the app's inbox/message center and can contain
    rich HTML content. Optionally send a push notification to alert users.

    Args:
        title: Message title (shown in inbox list)
        body_html: HTML content for message body (see html-reference resource for supported tags)
        tag: Target tag (provide one of: tag, channel_id, named_user)
        channel_id: Target channel ID
        named_user: Target named user
        send_alert: Whether to also send a push notification
        alert_text: Push notification text (required if send_alert=True)
        expiry: Message expiry (e.g., "+7d" for 7 days, ISO timestamp)

    Returns:
        Dictionary with status, push_ids, and admin_urls

    Example:
        send_message_center_message(
            title="Welcome!",
            body_html="<h1>Hello</h1><p>Thanks for joining.</p>",
            tag="new_users",
            send_alert=True,
            alert_text="You have a new message"
        )
    """
    # Validate inputs
    try:
        validated = MessageCenterPayload(
            title=title, body_html=body_html,
            tag=tag, channel_id=channel_id, named_user=named_user,
            send_alert=send_alert, alert_text=alert_text, expiry=expiry
        )
    except ValidationError as e:
        return transform_validation_error(e)

    # Build audience — use the generic "channel" selector so any platform's
    # channel_id is routed correctly without needing to know the device type.
    if validated.tag:
        audience = {"tag": validated.tag}
    elif validated.channel_id:
        audience = {"channel": validated.channel_id}
    else:
        audience = {"named_user": validated.named_user}

    # Build payload
    payload = {
        "audience": audience,
        "device_types": ["ios", "android"],
        "message": {
            "title": validated.title,
            "body": validated.body_html,
            "content_type": "text/html"
        }
    }

    if validated.expiry:
        payload["message"]["expiry"] = validated.expiry

    if validated.send_alert:
        payload["notification"] = {"alert": validated.alert_text}

    return await send_custom_push(payload)


async def call_airship_api(
    method: str,
    path: str,
    body: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Make an authenticated call to the Airship API.

    The client is already configured with the correct base URL and OAuth token.
    X-UA-Appkey is automatically injected (required by some endpoints).

    Args:
        method: HTTP method (GET, POST, PUT, DELETE, PATCH)
        path: API path, e.g. "/api/channels/email/lookup"
        body: Optional JSON request body
        params: Optional query string parameters
        headers: Optional additional headers to merge in
    """
    if client is None:
        return _not_ready()

    method = method.upper()
    if method not in ("GET", "POST", "PUT", "DELETE", "PATCH"):
        return {"status": "error", "message": f"Unsupported HTTP method: {method}"}

    # Block broadcast pushes — same guard as send_custom_push.
    _push_paths = ("/api/push", "/api/push/validate", "/api/templates/push")
    if method == "POST" and path.rstrip("/") in _push_paths:
        audience = (body or {}).get("audience")
        if _is_broadcast(audience):
            return {
                "status": "error",
                "error": "broadcast_blocked",
                "message": "call_airship_api does not allow broadcast audience (audience: 'all'). Use a targeted audience: tag, channel ID, named user, or segment.",
            }

    request_headers = {"X-UA-Appkey": auth.app_key}
    if headers:
        request_headers.update(headers)

    try:
        response = await client.request(
            method,
            path,
            json=body,
            params=params,
            headers=request_headers,
        )
        try:
            response_body = response.json()
        except Exception:
            response_body = response.text

        return {
            "status": "success" if response.is_success else "error",
            "status_code": response.status_code,
            "path": path,
            "method": method,
            "response": response_body,
        }
    except httpx.HTTPStatusError as e:
        error_response = transform_api_error(e)
        error_response.update({"path": path, "method": method})
        return error_response
    except Exception as e:
        return {
            "status": "error",
            "message": str(e),
            "path": path,
            "method": method,
        }


async def validate_push_payload(
    payload: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Validate a push payload without sending.

    Uses Airship's /api/push/validate endpoint to check payload validity.
    This is TEST MODE - no pushes will be sent.

    Args:
        payload: Complete push payload to validate

    Returns:
        Dictionary with validation result and clear test_mode indicator

    Example:
        validate_push_payload({
            "audience": {"tag": "test"},
            "device_types": ["ios"],
            "notification": {"alert": "Test"}
        })
    """
    if client is None:
        return {**_not_ready(), "test_mode": True}

    try:
        response = await client.post("/api/push/validate", json=payload)
        response.raise_for_status()

        return {
            "status": "valid",
            "test_mode": True,
            "message": "Payload is VALID. This was VALIDATION ONLY - no pushes were sent.",
            "payload": payload,
            "ok": True
        }
    except httpx.HTTPStatusError as e:
        error_response = transform_api_error(e, payload)
        error_response["test_mode"] = True
        error_response["message"] = f"VALIDATION FAILED (no push sent): {error_response.get('message', 'See api_error for details')}"
        return error_response
    except Exception as e:
        return {
            "status": "error",
            "test_mode": True,
            "error": "unexpected_error",
            "message": f"Validation request failed: {str(e)}",
            "payload": payload
        }


# =============================================================================
# In-App Automations (in-app automations and scenes)
# =============================================================================

_COMPOSER_KEY_LENGTH = 22
_COMPOSER_REF_PREFIX = "composer:"
# Dashboard composer paths end `/composer/<type>/<key>/`.
_DASHBOARD_COMPOSER_TYPES = ("in-app-automation", "scene")

_IN_APP_AUTOMATION_SUGGESTIONS: Dict[int, str] = {
    40000: "Check `details` for the field at fault. `end` must be a future ISO 8601 timestamp with a UTC offset, e.g. 2026-12-31T23:59:59-08:00, or null to run indefinitely.",
    40101: (
        "The OAuth token was refused; `message` gives the reason when there is one. "
        "For `Missing required scope`, enable In-App Automations on the credential in the "
        "dashboard (Settings > OAuth > edit the credential); if the scope isn't listed, "
        "contact your Airship account manager. Otherwise check AIRSHIP_APP_KEY, "
        "AIRSHIP_CLIENT_ID, and AIRSHIP_CLIENT_SECRET. Then restart the MCP client."
    ),
    40401: "Check the key, and that it belongs to an in-app automation or scene in this app.",
    40910: "This automation is part of a journey. Pause, resume, or publish it from its journey map in the dashboard instead.",
    40911: "Only an active or pending automation can be paused. Check its current status.",
    40912: "Only a stopped automation can be resumed. Check its current status.",
    40913: "Archived automations can't be resumed. Unarchive it in the dashboard first.",
    40914: "The app is at its limit of active in-app automations. Pause another automation before resuming this one.",
    40915: "Only a draft can be started. To restart a stopped automation, resume it instead.",
    40916: "Archived automations can't be started. Unarchive it in the dashboard first.",
    40917: "The app is at its limit of active in-app automations. Pause another automation before starting this one.",
    50000: "Airship hit an unexpected error. Retry later, or contact Airship support with the operation_id.",
}

_ACTION_STATUSES = {"pause": "paused", "resume": "resumed", "start": "started"}


def _is_composer_key(value: str) -> bool:
    return len(value) == _COMPOSER_KEY_LENGTH and all(
        c.isascii() and (c.isalnum() or c in "-_") for c in value
    )


def automation_ref(automation: str) -> Optional[str]:
    """Return the API reference for an in-app automation or scene, or None if unrecognized.

    Accepts the forms a user is likely to have: the 22-character composer key, a
    `composer:<key>` reference, or the automation's dashboard URL, e.g.
    `https://go.airship.com/apps/<app_key>/composer/in-app-automation/<key>/`
    gives `composer:<key>`.

    Args:
        automation: The key, reference, or dashboard URL

    Returns:
        The `composer:<key>` reference for the API path, or None
    """
    value = automation.strip()
    if value.startswith(_COMPOSER_REF_PREFIX):
        key: Optional[str] = value[len(_COMPOSER_REF_PREFIX):]
    elif "://" in value:
        segments = [segment for segment in urlparse(value).path.split("/") if segment]
        key = None
        for index in range(len(segments) - 2):
            if (
                segments[index] == "composer"
                and segments[index + 1] in _DASHBOARD_COMPOSER_TYPES
            ):
                key = segments[index + 2]
                break
    else:
        key = value

    if key is None or not _is_composer_key(key):
        return None
    return f"{_COMPOSER_REF_PREFIX}{key}"


async def _act_on_in_app_automation(
    action: Literal["pause", "resume", "start"],
    automation: str,
    body: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if client is None:
        return _not_ready()

    ref = automation_ref(automation)
    if ref is None:
        return {
            "status": "error",
            "error": "invalid_automation",
            "message": f"Not a recognizable in-app automation: {automation!r}",
            "suggestion": (
                "Pass the 22-character key, `composer:<key>`, or the dashboard URL of the "
                "in-app automation or scene (…/composer/in-app-automation/<key>/ or "
                "…/composer/scene/<key>/)."
            ),
        }

    try:
        response = await client.post(f"/api/in-app-automations/{ref}/{action}", json=body)
    except httpx.HTTPError as e:
        return {"status": "error", "error": "request_failed", "message": str(e), "automation": ref}

    if not response.is_success:
        error_response = transform_public_api_error(response, _IN_APP_AUTOMATION_SUGGESTIONS)
        error_response["automation"] = ref
        return error_response

    try:
        data = response.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        # A 2xx means the action was applied, so retrying would act on the new state.
        return {
            "status": "error",
            "error": "invalid_response",
            "message": f"Airship accepted the {action} but returned an unreadable response.",
            "suggestion": "Check the automation's status in the dashboard before retrying.",
            "http_status": response.status_code,
            "response_text": response.text,
            "automation": ref,
        }
    return {
        "status": _ACTION_STATUSES[action],
        "operation_id": data.get("operation_id"),
        "in_app_automation": data.get("in_app_automation"),
        "dashboard_url": response.links.get("alternate", {}).get("url"),
    }


async def pause_in_app_automation(automation: str) -> Dict[str, Any]:
    """
    Pause an active in-app automation or scene, as the dashboard's "Pause" does.

    Args:
        automation: The automation's key, `composer:<key>` reference, or dashboard URL

    Returns:
        Dictionary with the automation's new state and dashboard URL, or error details
    """
    return await _act_on_in_app_automation("pause", automation)


async def resume_in_app_automation(automation: str, end: Optional[str]) -> Dict[str, Any]:
    """
    Resume a stopped in-app automation or scene, as the dashboard's "Restart" does.

    Args:
        automation: The automation's key, `composer:<key>` reference, or dashboard URL
        end: When it should stop, as an ISO 8601 timestamp with the user's UTC offset
             (e.g. "2026-12-31T23:59:59-08:00"), or None to run indefinitely

    Returns:
        Dictionary with the automation's new state and dashboard URL, or error details
    """
    return await _act_on_in_app_automation("resume", automation, {"end": end})


async def start_in_app_automation(automation: str) -> Dict[str, Any]:
    """
    Publish a draft in-app automation or scene, making it live.

    Args:
        automation: The automation's key, `composer:<key>` reference, or dashboard URL

    Returns:
        Dictionary with the automation's new state and dashboard URL, or error details
    """
    return await _act_on_in_app_automation("start", automation)