"""
Tools generated from Airship's OpenAPI schema.

The schema at `resources/api/public-openapi.yaml` is the source of each tool's
name, description, and input schema. Update it by replacing the file, never by
editing it here.

Generated tools send requests through the server's authenticated client
(`tools.api.client`), so they share its OAuth token and its refreshes. Their
results add the response's `ETag` and dashboard URL, and error responses are
returned with the same suggestions the hand-written tools give.
"""

import json
from collections.abc import Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

import httpx
import yaml
from fastmcp.server.providers.openapi import MCPType, OpenAPIProvider, RouteMap
from fastmcp.server.transforms import GetToolNext, Transform
from fastmcp.tools import Tool, ToolResult
from fastmcp.utilities.openapi import HTTPRoute
from pydantic import PrivateAttr

from . import api
from .errors import transform_public_api_error

SPEC_PATH = Path(__file__).parent.parent / "resources" / "api" / "public-openapi.yaml"

# The operations exposed as tools; the in-app automation operations in the same
# schema have hand-written tools in `tools.api`.
_MESSAGES_PATHS = r"^/api/messages/"

_MESSAGES_SUGGESTIONS: Dict[int, str] = {
    40000: "Check `details.path` for the field at fault and fix the request body.",
    40010: "The app can't send to that platform or open channel; leave it out of `audience.platforms`.",
    40101: (
        "The OAuth token was refused; `message` gives the reason when there is one. "
        "For `Missing required scope`, enable Messages (`msg`) on the credential in the "
        "dashboard (Settings > OAuth > edit the credential). Otherwise check AIRSHIP_APP_KEY, "
        "AIRSHIP_CLIENT_ID, and AIRSHIP_CLIENT_SECRET. Then restart the MCP client."
    ),
    40401: "Check the message key, and that it belongs to a message in this app.",
    40910: "Only a draft can be changed. Sent and scheduled messages are managed in the dashboard.",
    40911: "The API can't read this message's settings. Change it in the dashboard instead.",
    40912: "The app's account restricts messages to user groups, so messages can't be created through the API. Create it in the dashboard.",
    40913: "The message uses external data feeds, so its delivery can't be changed through the API. Leave `delivery` out of the update, or change it in the dashboard.",
    41210: "The message changed since it was read. Get it again, reapply the change to what's there now, and update with its new `etag` as `If-Match`.",
    50000: "Airship hit an unexpected error. Retry later, or contact Airship support with the operation_id.",
}

# Writes change a customer's messages; the tool says so where the agent will read it.
_CONFIRM_NOTE = "\n\nThis changes the app's messages: confirm with the user before calling."
_WRITE_TOOLS = frozenset({"create_message", "update_message"})


@dataclass(frozen=True)
class _BodyArgument:
    """One object argument standing in for a tool's request body.

    A message body's schema runs to tens of thousands of characters, and MCP
    tools can't share definitions, so only the write tools carry it; tools used
    alongside them take the same body as one untyped object.
    """

    name: str
    description: str
    required: bool


_BODY_ARGUMENTS: Dict[str, _BodyArgument] = {
    "validate_new_message": _BodyArgument(
        "message",
        "The message to check, as `create_message` takes it: any of `name`, "
        "`audience`, `delivery` and `content`.",
        required=True,
    ),
    "validate_message": _BodyArgument(
        "changes",
        "Sections to check in place of the stored ones, as `update_message` takes "
        "them. Leave it out to check the draft as it is.",
        required=False,
    ),
}

_last_response: ContextVar[Optional[httpx.Response]] = ContextVar(
    "openapi_last_response", default=None
)


@dataclass(frozen=True)
class _BodyFill:
    """What a call's request body needs that the provider leaves out of it."""

    # The operation's declared type, for a body the provider didn't build.
    content_type: str
    # Body properties the call wrote as `null`.
    nulls: tuple[str, ...]


# None when the operation takes no body.
_body_fill: ContextVar[Optional[_BodyFill]] = ContextVar("openapi_body_fill", default=None)


def _route(generated: Tool) -> Optional[HTTPRoute]:
    """Return the schema operation a generated tool sends, or None for any other tool."""
    # The generated tool has no public accessor for it.
    return getattr(generated, "_route", None)


def _parameter_map(generated: Tool) -> Mapping[str, Mapping[str, str]]:
    """Return where each of a generated tool's arguments goes in the request.

    Each argument maps to its `location` (`path`, `query`, `header` or `body`)
    and its `openapi_name`.
    """
    route = _route(generated)
    return {} if route is None else route.parameter_map


def _body_names(generated: Tool) -> frozenset[str]:
    """Return the arguments of a generated tool that are body properties."""
    return frozenset(
        name
        for name, mapping in _parameter_map(generated).items()
        if mapping["location"] == "body"
    )


def _with_body_argument(generated: Tool, body: _BodyArgument) -> Dict[str, Any]:
    """Return a tool's input schema with one object argument in place of its body."""
    body_names = _body_names(generated)
    parameters = generated.parameters
    properties = {
        name: schema
        for name, schema in parameters.get("properties", {}).items()
        if name not in body_names
    }
    properties[body.name] = {
        "type": "object",
        "additionalProperties": True,
        "description": body.description,
    }
    required = [name for name in parameters.get("required", []) if name not in body_names]
    if body.required:
        required.append(body.name)
    return {"type": "object", "properties": properties, "required": required}


def _unpack_body(
    generated: Tool, body: _BodyArgument, arguments: Mapping[str, Any]
) -> tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """Return the generated tool's arguments, with the body argument's properties spread in.

    Returns:
        The arguments, and an error to return instead when the body argument
        isn't an object of the body's properties
    """
    unpacked = dict(arguments)
    value = unpacked.pop(body.name, None)
    if value is None:
        return unpacked, None
    allowed = _body_names(generated)
    if not (isinstance(value, dict) and value.keys() <= allowed):
        sections = ", ".join(f"`{name}`" for name in sorted(allowed))
        return unpacked, {
            "status": "error",
            "error": "invalid_argument",
            "message": f"`{body.name}` must be an object of the message's sections.",
            "suggestion": f"Give `{body.name}` only {sections}, as `create_message` takes them.",
        }
    return {**unpacked, **value}, None


def _body_fill_for(generated: Tool, arguments: Mapping[str, Any]) -> Optional[_BodyFill]:
    """Return what a call's request body needs put back, or None if the operation has no body.

    The provider skips every `None` argument, but a body property written as
    `null` means something to the API, e.g. clearing a message's `name`. It
    also sends no body when every body property is left out, where the API
    expects `{}`.
    """
    route = _route(generated)
    if route is None or route.request_body is None:
        return None
    parameter_map = route.parameter_map
    nulls = tuple(
        mapping["openapi_name"]
        for name, value in arguments.items()
        if value is None
        and (mapping := parameter_map.get(name)) is not None
        and mapping["location"] == "body"
    )
    content_type = next(iter(route.request_body.content_schema), "application/json")
    return _BodyFill(content_type, nulls)


def _with_body_fill(request: httpx.Request, fill: _BodyFill) -> httpx.Request:
    """Return `request` with a JSON object body, with each of `fill.nulls` set to `null` in it."""
    body = json.loads(request.content) if request.content else {}
    if not isinstance(body, dict):
        return request
    headers = httpx.Headers(request.headers)
    if not request.content:
        # It would otherwise take the client's default.
        headers["Content-Type"] = fill.content_type
    body = {**{name: None for name in fill.nulls}, **body}
    headers.pop("Content-Length", None)
    return httpx.Request(
        request.method,
        request.url,
        headers=headers,
        content=json.dumps(body).encode(),
        extensions=request.extensions,
    )


class _ServerClient(httpx.AsyncClient):
    """A client that sends through the server's current authenticated client.

    `OpenAPIProvider` keeps one client for the server's lifetime, while
    `tools.api` replaces its client whenever the OAuth token is refreshed, so
    this one reads the base URL and headers from whichever client is current.
    It records each response so a tool can read its headers after the provider
    has parsed the body.
    """

    @property
    def base_url(self) -> httpx.URL:  # type: ignore[override]
        current = api.client
        return current.base_url if current is not None else httpx.URL("")

    @base_url.setter
    def base_url(self, url: Any) -> None:
        # `httpx.AsyncClient.__init__` assigns it; the current client's wins.
        pass

    @property
    def headers(self) -> httpx.Headers:  # type: ignore[override]
        current = api.client
        return current.headers if current is not None else httpx.Headers()

    @headers.setter
    def headers(self, headers: Any) -> None:
        pass

    async def send(self, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        current = api.client
        if current is None:
            raise RuntimeError("The server's API client isn't initialized.")
        if (fill := _body_fill.get()) is not None:
            request = _with_body_fill(request, fill)
        response = await current.send(request, **kwargs)
        _last_response.set(response)
        return response


class _OpenApiTool(Tool):
    """A generated tool whose results carry response headers and error suggestions."""

    _generated: Tool = PrivateAttr()
    _suggestions: Mapping[int, str] = PrivateAttr()

    @classmethod
    def wrapping(cls, generated: Tool, suggestions: Mapping[int, str]) -> "_OpenApiTool":
        description = generated.description or ""
        if generated.name in _WRITE_TOOLS:
            description += _CONFIRM_NOTE
        body = _BODY_ARGUMENTS.get(generated.name)
        tool = cls(
            name=generated.name,
            title=generated.title,
            description=description,
            parameters=generated.parameters
            if body is None
            else _with_body_argument(generated, body),
            annotations=generated.annotations,
            tags=generated.tags,
            # Results add headers to the schema's body, so they aren't checked against it.
            output_schema=None,
        )
        tool._generated = generated
        tool._suggestions = suggestions
        return tool

    def _missing(self, arguments: Mapping[str, Any]) -> list[str]:
        """Return the required arguments that `arguments` leaves out.

        A `None` counts as left out, except for a body property, where it's sent
        as `null`.
        """
        body_names = _body_names(self._generated)
        return [
            name
            for name in self.parameters.get("required", [])
            if name not in arguments or (arguments[name] is None and name not in body_names)
        ]

    def _request_failed(self, error: httpx.RequestError) -> Dict[str, Any]:
        """Return the result for a request that got no response, e.g. one that timed out."""
        route = _route(self._generated)
        changes = route is not None and route.method.upper() not in ("GET", "HEAD")
        return {
            "status": "error",
            "error": "request_failed",
            "message": f"The request to Airship failed: {type(error).__name__}: {error}",
            "suggestion": (
                "Airship may have applied the change before the request failed. Check "
                "before retrying."
                if changes
                else "Retry the request."
            ),
        }

    async def run(self, arguments: Dict[str, Any]) -> ToolResult:
        if api.client is None:
            return ToolResult(structured_content=api._not_ready())
        # Nothing else checks arguments against the schema before sending: a missing path
        # parameter would be sent as its `{placeholder}`. The API checks everything else.
        if missing := self._missing(arguments):
            return ToolResult(structured_content=_missing_arguments(missing))
        if (body := _BODY_ARGUMENTS.get(self.name)) is not None:
            arguments, error = _unpack_body(self._generated, body, arguments)
            if error is not None:
                return ToolResult(structured_content=error)
        _last_response.set(None)
        _body_fill.set(_body_fill_for(self._generated, arguments))
        try:
            result = await self._generated.run(arguments)
        except ValueError as e:
            # The provider raises a ValueError for any error status, with the
            # response only in its message; the recorded one has the body.
            response = _last_response.get()
            if response is None and isinstance(e.__cause__, httpx.RequestError):
                return ToolResult(structured_content=self._request_failed(e.__cause__))
            if response is None or response.is_success:
                raise
            return ToolResult(
                structured_content=transform_public_api_error(response, self._suggestions)
            )

        body = result.structured_content or {}
        response = _last_response.get()
        if response is None:
            return ToolResult(structured_content=body)
        extras: Dict[str, Any] = {}
        if etag := response.headers.get("ETag"):
            extras["etag"] = etag
        if dashboard_url := response.links.get("alternate", {}).get("url"):
            extras["dashboard_url"] = dashboard_url
        return ToolResult(structured_content={**body, **extras})


def _missing_arguments(names: Sequence[str]) -> Dict[str, Any]:
    listed = ", ".join(f"`{name}`" for name in names)
    return {
        "status": "error",
        "error": "invalid_argument",
        "message": f"Missing required arguments: {listed}.",
        "suggestion": "Call the tool again with them.",
    }


class _WrapTools(Transform):
    """Wraps each generated tool once, keeping the wrapper for later lookups."""

    def __init__(self, suggestions: Mapping[int, str]) -> None:
        self._suggestions = suggestions
        self._wrapped: Dict[str, _OpenApiTool] = {}

    def _wrap(self, tool: Tool) -> _OpenApiTool:
        if tool.name not in self._wrapped:
            self._wrapped[tool.name] = _OpenApiTool.wrapping(tool, self._suggestions)
        return self._wrapped[tool.name]

    async def list_tools(self, tools: Sequence[Tool]) -> Sequence[Tool]:
        return [self._wrap(tool) for tool in tools]

    async def get_tool(
        self, name: str, call_next: GetToolNext, *, version: Any = None
    ) -> Optional[Tool]:
        tool = await call_next(name, version=version)
        return None if tool is None else self._wrap(tool)


def load_spec() -> Dict[str, Any]:
    """Return the public API's OpenAPI schema."""
    with SPEC_PATH.open() as spec:
        return yaml.safe_load(spec)


def messages_provider() -> OpenAPIProvider:
    """Return a provider of the messages API's tools, one per operation.

    Tools are named by the schema's operation IDs, e.g. `create_message`.
    """
    provider = OpenAPIProvider(
        openapi_spec=load_spec(),
        client=_ServerClient(),
        route_maps=[
            RouteMap(methods="*", pattern=_MESSAGES_PATHS, mcp_type=MCPType.TOOL),
            RouteMap(mcp_type=MCPType.EXCLUDE),
        ],
        validate_output=False,
    )
    provider.add_transform(_WrapTools(_MESSAGES_SUGGESTIONS))
    return provider
