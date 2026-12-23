"""
Tools generated from Airship's OpenAPI schema.

The schema at `resources/api/public-openapi.yaml` is the source of each tool's
name, description, and input schema. Update it by replacing the file, never by
editing it here.

Generated tools send requests through the server's authenticated client
(`tools.api.client`), so they share its OAuth token and its refreshes. Their
results add the response's `ETag` and dashboard URL, and error responses are
returned with suggestions for each error code.

Operations the schema marks `x-ua-pilot` are pre-release: their tools are only
listed when `AIRSHIP_PILOT_APIS=true`, and they send the pilot `Accept` header.
Otherwise a call to one answers with how to opt in.
"""

import copy
import json
import re
from collections.abc import Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import httpx
import yaml
from fastmcp.server.providers.openapi import MCPType, OpenAPIProvider, RouteMap
from fastmcp.server.transforms import GetToolNext, Transform
from fastmcp.tools import Tool, ToolResult
from fastmcp.utilities.openapi import HTTPRoute
from pydantic import PrivateAttr

from . import api
from .errors import transform_public_api_error
from .pilot import PILOT_ACCEPT, opt_in_required, pilot_apis_enabled

SPEC_PATH = Path(__file__).parent.parent / "resources" / "api" / "public-openapi.yaml"

# The paths whose operations become tools.
# Sending a drafted message is left out: the user sends it from the dashboard.
_TOOL_PATHS = r"^/api/(content|messages|in-app-automations)/(?!.*/send$)"
# A path item's other keys, e.g. `parameters`, aren't operations.
_HTTP_METHODS = frozenset({"get", "put", "post", "delete", "options", "head", "patch", "trace"})

PILOT_EXTENSION = "x-ua-pilot"

_UNEXPECTED_ERROR = "Airship hit an unexpected error. Retry later, or contact Airship support with the operation_id."
# For a pilot operation that the schema copy doesn't mark `x-ua-pilot`.
_PILOT_REQUIRED = (
    "The API is now a pilot, and this version of agent-tools predates that. Ask the user "
    "to update agent-tools and opt in to pilot APIs with AIRSHIP_PILOT_APIS=true, then "
    "restart the MCP client."
)


def _missing_scope(scope_name: str) -> str:
    return (
        "The OAuth token was refused; `message` gives the reason when there is one. "
        f"For `Missing required scope`, enable {scope_name} on the credential in the "
        "dashboard (Settings > OAuth > edit the credential); if the scope isn't listed, "
        "contact your Airship account manager. Otherwise check AIRSHIP_APP_KEY, "
        "AIRSHIP_CLIENT_ID, and AIRSHIP_CLIENT_SECRET. Then restart the MCP client."
    )


_MESSAGES_SUGGESTIONS: Dict[int, str] = {
    40000: "Check `details.path` for the field at fault and fix the request body.",
    40010: "The app can't send to that platform or open channel; leave it out of `audience.platforms`.",
    40101: _missing_scope("Messages (`msg`)"),
    40401: "Check the message key, and that it belongs to a message in this app.",
    40601: _PILOT_REQUIRED,
    40910: "Only a draft can be changed. Sent and scheduled messages are managed in the dashboard.",
    40911: "The API can't read this message's settings. Change it in the dashboard instead.",
    40912: "The app's account restricts messages to user groups, so messages can't be created through the API. Create it in the dashboard.",
    40913: "The message uses external data feeds, so its delivery can't be changed through the API. Leave `delivery` out of the update, or change it in the dashboard.",
    40914: "The app's account restricts messages to user groups, so messages can't be updated through the API. Change it in the dashboard.",
    41210: "The message changed since it was read. Get it again, reapply the change to what's there now, and update with its new `etag` as `If-Match`.",
    50000: _UNEXPECTED_ERROR,
}

# The in-app automations API's 409 codes mean something different for each action.
_IN_APP_AUTOMATION_SUGGESTIONS: Dict[int, str] = {
    40000: "Check `details` for the field at fault. `end` must be a future ISO 8601 timestamp with a UTC offset, e.g. 2026-12-31T23:59:59-08:00, or null to run indefinitely.",
    40101: _missing_scope("In-App Automations"),
    40401: "Check the key, and that it belongs to an in-app automation or scene in this app.",
    40601: _PILOT_REQUIRED,
    40910: "This automation is part of a journey. Pause, resume, or publish it from its journey map in the dashboard instead.",
    50000: _UNEXPECTED_ERROR,
}
_PAUSE_SUGGESTIONS = {
    **_IN_APP_AUTOMATION_SUGGESTIONS,
    40911: "Only an active or pending automation can be paused. Check its current status.",
}
_RESUME_SUGGESTIONS = {
    **_IN_APP_AUTOMATION_SUGGESTIONS,
    40912: "Only a stopped automation can be resumed. Check its current status.",
    40913: "Archived automations can't be resumed. Unarchive it in the dashboard first.",
    40914: "The app is at its limit of active in-app automations. Pause another automation before resuming this one.",
}
_START_SUGGESTIONS = {
    **_IN_APP_AUTOMATION_SUGGESTIONS,
    40915: "Only a draft can be started. To restart a stopped automation, resume it instead.",
    40916: "Archived automations can't be started. Unarchive it in the dashboard first.",
    40917: "The app is at its limit of active in-app automations. Pause another automation before starting this one.",
}

_SCENES_SUGGESTIONS: Dict[int, str] = {
    40000: "Check `details.path` for the field at fault and fix the request body. `scene` "
    'takes only `content` and `settings`; see get_skill("scene-design") for their shapes.',
    40001: "Check the query: `sort` is last_updated, created or name, and `order` is asc or desc.",
    40010: "The Scene's content passed the schema but can't be rendered. Fix the field in "
    "`details.path`, as `details.error` says, then save again.",
    40101: _missing_scope("Content (`tpl`)"),
    40310: "The app can't use Scenes: its account doesn't include them, or they're off for "
    "the app. Tell the user; their Airship account manager can turn them on.",
    40401: "Check the Scene's `id`, and that it belongs to a Scene in this app.",
    40601: _PILOT_REQUIRED,
    40910: "The Scene is being changed elsewhere, e.g. in the dashboard. Read it again and retry.",
    40911: "Push API access can't be turned off once it's on. Leave `push_api_access` out.",
    41210: "The Scene changed since it was read. Get it again, reapply the change to what's "
    "there now, and update with its new `etag` as `If-Match`.",
    50000: _UNEXPECTED_ERROR,
    50210: "Airship couldn't render the Scene. Retry; if it keeps failing, contact Airship "
    "support with the operation_id.",
    50211: "The Scene couldn't be saved for the push API. Retry; if it keeps failing, contact "
    "Airship support with the operation_id.",
}

_SCENES_WRITE_NOTE = (
    "This changes the app's Scenes, and messages that use the Scene send the changed one: "
    'confirm with the user before calling. See get_skill("scene-design") before writing '
    "`scene`."
)
_MESSAGES_WRITE_NOTE = "This changes the app's messages: confirm with the user before calling."
_AUTOMATION_NOTE = (
    "This changes what users see: confirm with the user before calling. Automations that "
    "are part of a journey are refused (error_code 40910); those are managed from the "
    'journey map. See get_skill("in-app-automations") for the full workflow.'
)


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


@dataclass(frozen=True)
class _ToolSettings:
    """How a generated tool differs from what the schema alone gives."""

    suggestions: Mapping[int, str]
    note: str = ""
    # Takes an automation in any form a user has it, in place of the schema's `ref`.
    automation_argument: bool = False
    body: Optional[_BodyArgument] = None


# One entry per operation under `_TOOL_PATHS`; `openapi_provider` refuses to start otherwise.
_TOOLS: Dict[str, _ToolSettings] = {
    "list_scenes": _ToolSettings(_SCENES_SUGGESTIONS),
    "get_scene": _ToolSettings(_SCENES_SUGGESTIONS),
    "create_scene": _ToolSettings(_SCENES_SUGGESTIONS, _SCENES_WRITE_NOTE),
    "update_scene": _ToolSettings(_SCENES_SUGGESTIONS, _SCENES_WRITE_NOTE),
    "delete_scene": _ToolSettings(
        _SCENES_SUGGESTIONS,
        "This deletes the Scene, and a message that uses it can't be sent until its "
        "content is changed: confirm with the user before calling.",
    ),
    "list_messages": _ToolSettings(_MESSAGES_SUGGESTIONS),
    "get_message": _ToolSettings(_MESSAGES_SUGGESTIONS),
    "create_message": _ToolSettings(_MESSAGES_SUGGESTIONS, _MESSAGES_WRITE_NOTE),
    "update_message": _ToolSettings(_MESSAGES_SUGGESTIONS, _MESSAGES_WRITE_NOTE),
    "validate_message": _ToolSettings(
        _MESSAGES_SUGGESTIONS,
        body=_BodyArgument(
            "changes",
            "Sections to check in place of the stored ones, as `update_message` takes "
            "them. Leave it out to check the draft as it is.",
            required=False,
        ),
    ),
    "validate_new_message": _ToolSettings(
        _MESSAGES_SUGGESTIONS,
        body=_BodyArgument(
            "message",
            "The message to check, as `create_message` takes it: any of `name`, "
            "`audience`, `delivery` and `content`.",
            required=True,
        ),
    ),
    "pause_in_app_automation": _ToolSettings(
        _PAUSE_SUGGESTIONS, _AUTOMATION_NOTE, automation_argument=True
    ),
    "resume_in_app_automation": _ToolSettings(
        _RESUME_SUGGESTIONS,
        f"{_AUTOMATION_NOTE} Ask when it should stop rather than assuming it should run "
        "indefinitely; send `end` with the user's UTC offset.",
        automation_argument=True,
    ),
    "start_in_app_automation": _ToolSettings(
        _START_SUGGESTIONS, _AUTOMATION_NOTE, automation_argument=True
    ),
}

# -----------------------------------------------------------------------------
# In-app automation references
# -----------------------------------------------------------------------------

_COMPOSER_KEY_LENGTH = 22
_COMPOSER_REF_PREFIX = "composer:"
# Dashboard composer paths end `/composer/<type>/<key>/`.
_DASHBOARD_COMPOSER_TYPES = ("in-app-automation", "scene")

_AUTOMATION_PARAMETER = {
    "type": "string",
    "description": (
        "The automation's 22-character key, `composer:<key>`, or its dashboard URL "
        "(…/composer/in-app-automation/<key>/ or …/composer/scene/<key>/)."
    ),
}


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


def _with_automation_argument(parameters: Dict[str, Any]) -> Dict[str, Any]:
    """Return a tool's input schema with `automation` in place of `ref`."""
    replaced = copy.deepcopy(parameters)
    properties = replaced.setdefault("properties", {})
    properties.pop("ref", None)
    replaced["properties"] = {"automation": _AUTOMATION_PARAMETER, **properties}
    replaced["required"] = ["automation"] + [
        name for name in replaced.get("required", []) if name != "ref"
    ]
    return replaced


# -----------------------------------------------------------------------------
# Generated tools
# -----------------------------------------------------------------------------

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
# Whether the call being sent is to a pilot operation.
_pilot_call: ContextVar[bool] = ContextVar("openapi_pilot_call", default=False)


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


def _with_body_argument(
    generated: Tool, parameters: Dict[str, Any], body: _BodyArgument
) -> Dict[str, Any]:
    """Return a tool's input schema with one object argument in place of its body."""
    body_names = _body_names(generated)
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
        if _pilot_call.get():
            request.headers["Accept"] = PILOT_ACCEPT
        response = await current.send(request, **kwargs)
        _last_response.set(response)
        return response


class _OpenApiTool(Tool):
    """A generated tool whose results carry response headers and error suggestions."""

    _generated: Tool = PrivateAttr()
    _settings: _ToolSettings = PrivateAttr()
    _pilot: bool = PrivateAttr(default=False)

    @classmethod
    def wrapping(
        cls, generated: Tool, settings: _ToolSettings, *, pilot: bool
    ) -> "_OpenApiTool":
        description = generated.description or ""
        if settings.note:
            description = f"{description}\n\n{settings.note}"
        parameters = generated.parameters
        if settings.automation_argument:
            parameters = _with_automation_argument(parameters)
        if settings.body is not None:
            parameters = _with_body_argument(generated, parameters, settings.body)
        tool = cls(
            name=generated.name,
            title=generated.title,
            description=description,
            parameters=parameters,
            annotations=generated.annotations,
            tags=generated.tags,
            # Results add headers to the schema's body, so they aren't checked against it.
            output_schema=None,
        )
        tool._generated = generated
        tool._settings = settings
        tool._pilot = pilot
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

        arguments = dict(arguments)
        extras: Dict[str, Any] = {}
        if self._settings.automation_argument:
            automation = arguments.pop("automation")
            ref = automation_ref(automation) if isinstance(automation, str) else None
            if ref is None:
                return ToolResult(structured_content=_unrecognized_automation(automation))
            arguments["ref"] = ref
            extras["automation"] = ref
        if self._settings.body is not None:
            arguments, error = _unpack_body(self._generated, self._settings.body, arguments)
            if error is not None:
                return ToolResult(structured_content=error)

        _last_response.set(None)
        _body_fill.set(_body_fill_for(self._generated, arguments))
        _pilot_call.set(self._pilot)
        try:
            result = await self._generated.run(arguments)
        except ValueError as e:
            # The provider raises a ValueError for any error status, with the
            # response only in its message; the recorded one has the body.
            response = _last_response.get()
            if response is None and isinstance(e.__cause__, httpx.RequestError):
                return ToolResult(structured_content={**self._request_failed(e.__cause__), **extras})
            if response is None or response.is_success:
                raise
            error = transform_public_api_error(response, self._settings.suggestions)
            return ToolResult(structured_content={**error, **extras})

        response = _last_response.get()
        if result.structured_content is None and response is not None and response.content:
            # A 2xx means the change was applied, so retrying would act on the new state.
            return ToolResult(structured_content={**_unreadable_response(response), **extras})
        body = result.structured_content or {}
        if response is not None:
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


def _unreadable_response(response: httpx.Response) -> Dict[str, Any]:
    return {
        "status": "error",
        "error": "invalid_response",
        "message": "Airship accepted the request but returned an unreadable response.",
        "suggestion": "Check the result in the dashboard before retrying.",
        "http_status": response.status_code,
        "response_text": response.text,
    }


def _unrecognized_automation(automation: object) -> Dict[str, Any]:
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


class _PilotOptInTool(Tool):
    """Stands in for a pilot operation's tool, answering every call with how to opt in."""

    @classmethod
    def standing_in_for(cls, generated: Tool) -> "_PilotOptInTool":
        return cls(
            name=generated.name,
            description=generated.description,
            parameters=generated.parameters,
            output_schema=None,
        )

    async def run(self, arguments: Dict[str, Any]) -> ToolResult:
        return ToolResult(structured_content=opt_in_required())


class _WrapTools(Transform):
    """Wraps each generated tool once, keeping the wrapper for later lookups.

    Unless `pilot_apis_enabled()`, pilot operations' tools are left out of
    listings, and a call to one gets a `_PilotOptInTool`, since clients may
    have a cached listing or not show the server's instructions. It's read on
    each lookup, not at startup.
    """

    def __init__(self, pilot_operations: frozenset[str]) -> None:
        self._wrapped: Dict[str, _OpenApiTool] = {}
        self._pilot_operations = pilot_operations

    def _hidden(self, tool: Tool) -> bool:
        return tool.name in self._pilot_operations and not pilot_apis_enabled()

    def _wrap(self, tool: Tool) -> _OpenApiTool:
        if tool.name not in self._wrapped:
            self._wrapped[tool.name] = _OpenApiTool.wrapping(
                tool, _TOOLS[tool.name], pilot=tool.name in self._pilot_operations
            )
        return self._wrapped[tool.name]

    async def list_tools(self, tools: Sequence[Tool]) -> Sequence[Tool]:
        return [self._wrap(tool) for tool in tools if not self._hidden(tool)]

    async def get_tool(
        self, name: str, call_next: GetToolNext, *, version: Any = None
    ) -> Optional[Tool]:
        tool = await call_next(name, version=version)
        if tool is None:
            return None
        if self._hidden(tool):
            return _PilotOptInTool.standing_in_for(tool)
        return self._wrap(tool)


def load_spec() -> Dict[str, Any]:
    """Return the public API's OpenAPI schema."""
    with SPEC_PATH.open() as spec:
        return yaml.safe_load(spec)


def _tool_operations(spec: Mapping[str, Any]) -> Dict[str, Mapping[str, Any]]:
    """Return the schema operations that become tools, by operation ID."""
    return {
        operation["operationId"]: operation
        for path, item in spec.get("paths", {}).items()
        if re.match(_TOOL_PATHS, path)
        for method, operation in item.items()
        if method in _HTTP_METHODS
    }


def openapi_provider() -> OpenAPIProvider:
    """Return a provider of the public API's tools, one per operation.

    Tools are named by the schema's operation IDs, e.g. `create_message`.

    Raises:
        ValueError: If the schema's operations and `_TOOLS` differ. A tool missing
            from `_TOOLS` would otherwise drop every generated tool from the listing,
            with only a logged warning.
    """
    spec = load_spec()
    operations = _tool_operations(spec)
    if operations.keys() != _TOOLS.keys():
        raise ValueError(
            "The public API schema's operations don't match `_TOOLS`: "
            f"missing {sorted(operations.keys() - _TOOLS.keys())}, "
            f"not in the schema {sorted(_TOOLS.keys() - operations.keys())}."
        )
    pilot_operations = frozenset(
        operation_id
        for operation_id, operation in operations.items()
        if operation.get(PILOT_EXTENSION) is True
    )
    provider = OpenAPIProvider(
        openapi_spec=spec,
        client=_ServerClient(),
        route_maps=[
            RouteMap(methods="*", pattern=_TOOL_PATHS, mcp_type=MCPType.TOOL),
            RouteMap(mcp_type=MCPType.EXCLUDE),
        ],
        validate_output=False,
    )
    provider.add_transform(_WrapTools(pilot_operations))
    return provider
