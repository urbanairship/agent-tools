import json
from typing import Any

import httpx
import pytest
from fastmcp import Client, FastMCP

from tests.fakes import BASE_URL, TOKEN, FakeAirship
from tools import api, openapi
from tools.openapi import (
    PILOT_EXTENSION,
    _BodyFill,
    _with_body_fill,
    automation_ref,
    openapi_provider,
)
from tools.pilot import PILOT_ACCEPT, PILOT_APIS_ENV

pytestmark = pytest.mark.anyio

KEY = "Ab3dEf6hIj9kLm2nOp5qRs"
MESSAGE_KEY = "Zy9xWv8uTs7rQp6oNm5lKj"
ANDROID = {"type": "all", "platforms": ["android"]}

MESSAGES_TOOLS = {
    "list_messages",
    "get_message",
    "create_message",
    "update_message",
    "validate_message",
    "validate_new_message",
}
AUTOMATION_TOOLS = {
    "pause_in_app_automation",
    "resume_in_app_automation",
    "start_in_app_automation",
}
SCENE_TOOLS = {
    "list_scenes",
    "get_scene",
    "create_scene",
    "update_scene",
    "delete_scene",
}
ALL_TOOLS = MESSAGES_TOOLS | AUTOMATION_TOOLS | SCENE_TOOLS
SCENE_ID = "2f0c6a3e-5b1d-4c8e-9a7f-1d2e3f4a5b6c"


async def _call(mcp: Client, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    result = await mcp.call_tool(tool, arguments, raise_on_error=False)
    assert result.structured_content is not None, result.content
    return result.structured_content


async def _schemas(mcp: Client) -> dict[str, dict[str, Any]]:
    return {tool.name: tool.inputSchema for tool in await mcp.list_tools()}


# automation_ref


@pytest.mark.parametrize(
    "automation",
    [
        KEY,
        f"  {KEY}  ",
        f"composer:{KEY}",
        f"https://go.airship.com/apps/APPKEY/composer/in-app-automation/{KEY}/",
        f"https://go.airship.eu/apps/APPKEY/composer/scene/{KEY}",
    ],
)
def test_automation_ref_accepts_each_form_a_user_has(automation: str) -> None:
    assert automation_ref(automation) == f"composer:{KEY}"


@pytest.mark.parametrize(
    "automation",
    [
        "",
        KEY[:-1],
        f"{KEY[:-1]}!",
        f"composer:{KEY}x",
        # A message's composer URL, not an automation's.
        f"https://go.airship.com/apps/APPKEY/composer/{KEY}/",
        f"https://go.airship.com/apps/APPKEY/journeys/{KEY}/",
    ],
)
def test_automation_ref_refuses_anything_else(automation: str) -> None:
    assert automation_ref(automation) is None


# Tool listing


async def test_tools_are_the_schemas_operations(mcp: Client) -> None:
    assert set(await _schemas(mcp)) == ALL_TOOLS


async def test_write_tools_carry_the_message_schema(mcp: Client) -> None:
    schemas = await _schemas(mcp)

    for tool in ("create_message", "update_message"):
        assert {"name", "audience", "delivery", "content"} <= set(schemas[tool]["properties"])
        assert schemas[tool].get("$defs"), tool


async def test_scene_write_tools_carry_the_scene_schema(mcp: Client) -> None:
    schemas = await _schemas(mcp)

    fields = {"name", "description", "title", "push_api_access", "scene"}
    assert fields <= set(schemas["create_scene"]["properties"])
    assert {"name", "description", "scene"} <= set(schemas["create_scene"]["required"])
    assert fields | {"scene_id", "If-Match"} <= set(schemas["update_scene"]["properties"])
    assert schemas["update_scene"]["required"] == ["scene_id"]


async def test_validate_tools_take_the_body_as_one_object(mcp: Client) -> None:
    schemas = await _schemas(mcp)

    new = schemas["validate_new_message"]
    stored = schemas["validate_message"]
    assert set(new["properties"]) == {"message"}
    assert new["required"] == ["message"]
    assert set(stored["properties"]) == {"message_key", "changes"}
    assert stored["required"] == ["message_key"]
    assert "$defs" not in new and "$defs" not in stored


async def test_automation_tools_take_an_automation_in_place_of_ref(mcp: Client) -> None:
    schemas = await _schemas(mcp)

    for tool in AUTOMATION_TOOLS:
        assert "ref" not in schemas[tool]["properties"], tool
        assert schemas[tool]["required"][0] == "automation", tool
    assert set(schemas["resume_in_app_automation"]["properties"]) == {"automation", "end"}


async def test_tools_that_change_things_ask_for_confirmation(mcp: Client) -> None:
    descriptions = {tool.name: tool.description or "" for tool in await mcp.list_tools()}

    changing = (
        {"create_message", "update_message", "create_scene", "update_scene", "delete_scene"}
        | AUTOMATION_TOOLS
    )
    for tool in changing:
        assert "confirm with the user" in descriptions[tool], tool
    for tool in ALL_TOOLS - changing:
        assert "confirm with the user" not in descriptions[tool], tool


# Pilot APIs


async def _list_and_call() -> tuple[set[str], Any]:
    """Return the tools a fresh server lists, and the result of calling `get_message` on it."""
    server = FastMCP("openapi-pilot-test")
    server.add_provider(openapi_provider())
    async with Client(server) as client:
        listed = {tool.name for tool in await client.list_tools()}
        result = await client.call_tool(
            "get_message", {"message_key": MESSAGE_KEY}, raise_on_error=False
        )
    return listed, result


def _without_pilots(spec: dict[str, Any]) -> dict[str, Any]:
    for item in spec["paths"].values():
        for operation in item.values():
            if isinstance(operation, dict):
                operation.pop(PILOT_EXTENSION, None)
    return spec


@pytest.mark.parametrize("opt_in", [None, "", "false", "1", "yes"])
async def test_pilot_tools_are_hidden_without_opting_in(
    monkeypatch: pytest.MonkeyPatch, airship: FakeAirship, opt_in: str | None
) -> None:
    if opt_in is None:
        monkeypatch.delenv(PILOT_APIS_ENV, raising=False)
    else:
        monkeypatch.setenv(PILOT_APIS_ENV, opt_in)

    listed, result = await _list_and_call()

    assert listed == set()
    assert result.structured_content["error"] == "pilot_apis_disabled"
    assert PILOT_APIS_ENV in result.structured_content["suggestion"]
    assert airship.requests == []


@pytest.mark.parametrize("opt_in", ["true", "TRUE", " True "])
async def test_opting_in_lists_pilot_tools(
    monkeypatch: pytest.MonkeyPatch, airship: FakeAirship, opt_in: str
) -> None:
    monkeypatch.setenv(PILOT_APIS_ENV, opt_in)

    listed, result = await _list_and_call()

    assert listed == ALL_TOOLS
    assert not result.is_error


async def test_pilot_tools_send_the_pilot_accept(mcp: Client, airship: FakeAirship) -> None:
    await _call(mcp, "get_message", {"message_key": MESSAGE_KEY})
    await _call(mcp, "pause_in_app_automation", {"automation": KEY})
    await _call(mcp, "get_scene", {"scene_id": SCENE_ID})

    assert [request.headers["Accept"] for request in airship.requests] == [PILOT_ACCEPT] * 3


async def test_other_tools_are_listed_and_keep_the_clients_accept(
    monkeypatch: pytest.MonkeyPatch, airship: FakeAirship
) -> None:
    monkeypatch.delenv(PILOT_APIS_ENV, raising=False)
    spec = _without_pilots(openapi.load_spec())
    monkeypatch.setattr(openapi, "load_spec", lambda: spec)

    listed, result = await _list_and_call()

    assert listed == ALL_TOOLS
    assert not result.is_error
    assert airship.requests[0].headers["Accept"] == api.client.headers["Accept"]


# Requests


async def test_sends_through_the_servers_current_client(
    mcp: Client, airship: FakeAirship
) -> None:
    await _call(mcp, "get_message", {"message_key": MESSAGE_KEY})
    # The server replaces its client when it refreshes the OAuth token.
    api.client = airship.client(base_url="https://api.other.test", token="refreshed")
    await _call(mcp, "get_message", {"message_key": MESSAGE_KEY})

    first, second = airship.requests
    assert str(first.url) == f"{BASE_URL}/api/messages/composer/{MESSAGE_KEY}"
    assert first.headers["Authorization"] == f"Bearer {TOKEN}"
    assert str(second.url) == f"https://api.other.test/api/messages/composer/{MESSAGE_KEY}"
    assert second.headers["Authorization"] == "Bearer refreshed"


async def test_requests_take_the_current_clients_timeout(
    mcp: Client, airship: FakeAirship
) -> None:
    api.client = airship.client(timeout=60.0)

    await _call(mcp, "get_message", {"message_key": MESSAGE_KEY})

    assert airship.requests[0].extensions["timeout"] == httpx.Timeout(60.0).as_dict()


async def test_reports_when_the_server_has_no_client(mcp: Client, airship: FakeAirship) -> None:
    api.client = None

    result = await _call(mcp, "get_message", {"message_key": MESSAGE_KEY})

    assert result["status"] == "error"
    assert "not initialized" in result["message"]
    assert airship.requests == []


async def test_results_carry_the_etag_and_dashboard_url(
    mcp: Client, airship: FakeAirship
) -> None:
    dashboard = f"https://go.airship.com/apps/APPKEY/composer/{MESSAGE_KEY}/"
    airship.respond(
        body={"ok": True, "operation_id": "op", "message": {"id": MESSAGE_KEY}},
        headers={
            "ETag": '"1793015099722"',
            "Link": f'<{dashboard}>; rel="alternate"; type="text/html"',
        },
    )

    result = await _call(mcp, "get_message", {"message_key": MESSAGE_KEY})

    assert result == {
        "ok": True,
        "operation_id": "op",
        "message": {"id": MESSAGE_KEY},
        "etag": '"1793015099722"',
        "dashboard_url": dashboard,
    }


async def test_update_sends_if_match(mcp: Client, airship: FakeAirship) -> None:
    await _call(
        mcp,
        "update_message",
        {"message_key": MESSAGE_KEY, "If-Match": '"1"', "name": "New"},
    )

    request = airship.requests[0]
    assert request.method == "PATCH"
    assert request.headers["If-Match"] == '"1"'
    assert airship.last_body == {"name": "New"}


async def test_sending_a_drafted_message_is_not_a_tool(mcp: Client) -> None:
    assert "/api/messages/composer/{message_key}/send" in openapi.load_spec()["paths"]
    assert "send_message" not in {tool.name for tool in await mcp.list_tools()}


@pytest.mark.parametrize(
    ("audience", "broadcast"),
    [
        ("all", True),
        ("ALL", True),
        ({"or": [{"tag": "vip"}, "all"]}, True),
        ({"OR": [{"tag": "vip"}, "ALL"]}, True),
        ({"OR": ["all"], "or": [{"tag": "vip"}]}, True),
        ({"ALL": True}, True),
        ({"OR": [{"tag": "ALL"}]}, False),
        ({"OR": [{"tag": "vip"}]}, False),
    ],
)
def test_broadcasts_are_found_whatever_the_case(audience: Any, broadcast: bool) -> None:
    assert api._is_broadcast(audience) is broadcast


async def test_scene_tools_send_their_requests(mcp: Client, airship: FakeAirship) -> None:
    scene = {"content": {"cards": []}, "settings": {"style": "modal"}}

    await _call(mcp, "list_scenes", {"name": "Welcome", "sort": "name"})
    await _call(
        mcp,
        "create_scene",
        {"name": "Welcome", "description": "Greets new users", "scene": scene},
    )
    created_body = airship.last_body
    await _call(
        mcp, "update_scene", {"scene_id": SCENE_ID, "If-Match": '"1"', "title": "Hi"}
    )
    updated_body = airship.last_body
    await _call(mcp, "delete_scene", {"scene_id": SCENE_ID})

    listed, created, updated, deleted = airship.requests
    assert listed.url.path == "/api/content/scenes"
    assert dict(listed.url.params) == {"name": "Welcome", "sort": "name"}
    assert (created.method, created.url.path) == ("POST", "/api/content/scenes")
    assert created_body == {"name": "Welcome", "description": "Greets new users", "scene": scene}
    assert (updated.method, updated.url.path) == ("PATCH", f"/api/content/scenes/{SCENE_ID}")
    assert updated.headers["If-Match"] == '"1"'
    assert updated_body == {"title": "Hi"}
    assert (deleted.method, deleted.url.path) == ("DELETE", f"/api/content/scenes/{SCENE_ID}")


@pytest.mark.parametrize(
    ("tool", "arguments", "suggestion"),
    [
        (
            "update_message",
            {"message_key": MESSAGE_KEY, "name": "New"},
            "The API can't read this message's settings",
        ),
        (
            "pause_in_app_automation",
            {"automation": KEY},
            "Only an active or pending automation can be paused",
        ),
        (
            "update_scene",
            {"scene_id": SCENE_ID, "push_api_access": False},
            "Push API access can't be turned off",
        ),
    ],
)
async def test_errors_carry_each_tools_suggestion_for_the_code(
    mcp: Client,
    airship: FakeAirship,
    tool: str,
    arguments: dict[str, Any],
    suggestion: str,
) -> None:
    airship.respond(
        409,
        {"ok": False, "operation_id": "op", "error": "Refused.", "error_code": 40911},
    )

    result = await _call(mcp, tool, arguments)

    assert result["status"] == "error"
    assert result["http_status"] == 409
    assert result["error_code"] == 40911
    assert result["operation_id"] == "op"
    assert result["suggestion"].startswith(suggestion)


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("get_message", {"message_key": MESSAGE_KEY}),
        ("pause_in_app_automation", {"automation": KEY}),
    ],
)
async def test_a_refused_accept_says_to_update(
    mcp: Client, airship: FakeAirship, tool: str, arguments: dict[str, Any]
) -> None:
    airship.respond(
        406,
        {"ok": False, "operation_id": "op", "error": "Not acceptable.", "error_code": 40601},
    )

    result = await _call(mcp, tool, arguments)

    assert result["error_code"] == 40601
    assert "update agent-tools" in result["suggestion"]


async def test_null_body_properties_are_sent(mcp: Client, airship: FakeAirship) -> None:
    await _call(mcp, "update_message", {"message_key": MESSAGE_KEY, "name": None})
    cleared_name = airship.last_body
    await _call(mcp, "resume_in_app_automation", {"automation": KEY, "end": None})

    assert cleared_name == {"name": None}
    assert airship.last_body == {"end": None}


async def test_nested_nulls_are_sent_as_written(mcp: Client, airship: FakeAirship) -> None:
    await _call(
        mcp,
        "update_message",
        {"message_key": MESSAGE_KEY, "content": {"app": None}},
    )

    assert airship.last_body == {"content": {"app": None}}


async def test_validate_spreads_its_body_into_the_request(
    mcp: Client, airship: FakeAirship
) -> None:
    await _call(mcp, "validate_new_message", {"message": {"name": "X", "audience": ANDROID}})
    new_request = airship.requests[-1]
    new_body = airship.last_body
    await _call(
        mcp,
        "validate_message",
        {"message_key": MESSAGE_KEY, "changes": {"name": None}},
    )

    assert str(new_request.url) == f"{BASE_URL}/api/messages/composer/validate"
    assert new_body == {"name": "X", "audience": ANDROID}
    assert str(airship.requests[-1].url) == (
        f"{BASE_URL}/api/messages/composer/{MESSAGE_KEY}/validate"
    )
    assert airship.last_body == {"name": None}


async def test_validate_without_changes_checks_the_draft_as_it_is(
    mcp: Client, airship: FakeAirship
) -> None:
    await _call(mcp, "validate_message", {"message_key": MESSAGE_KEY})

    assert airship.last_body == {}
    assert airship.requests[-1].headers["Content-Type"] == "application/vnd.urbanairship+json"


async def test_filled_in_bodies_take_the_operations_content_type(
    mcp: Client, airship: FakeAirship
) -> None:
    await _call(mcp, "update_message", {"message_key": MESSAGE_KEY, "name": "New"})
    await _call(mcp, "update_message", {"message_key": MESSAGE_KEY, "name": None})

    built, filled = airship.requests
    assert built.headers["Content-Type"] == "application/vnd.urbanairship+json"
    assert filled.headers["Content-Type"] == "application/vnd.urbanairship+json"


async def test_operations_without_a_body_send_none(mcp: Client, airship: FakeAirship) -> None:
    await _call(mcp, "pause_in_app_automation", {"automation": KEY})

    assert airship.requests[-1].content == b""


@pytest.mark.parametrize(
    ("tool", "arguments", "missing"),
    [
        ("get_message", {}, "`message_key`"),
        ("validate_new_message", {}, "`message`"),
        ("pause_in_app_automation", {"automation": None}, "`automation`"),
    ],
)
async def test_refuses_a_call_missing_required_arguments(
    mcp: Client, airship: FakeAirship, tool: str, arguments: dict[str, Any], missing: str
) -> None:
    result = await _call(mcp, tool, arguments)

    assert result["error"] == "invalid_argument"
    assert missing in result["message"]
    assert airship.requests == []


@pytest.mark.parametrize("message", [{"audiance": ANDROID}, ["not", "an", "object"]])
async def test_validate_refuses_a_body_that_isnt_the_messages_sections(
    mcp: Client, airship: FakeAirship, message: Any
) -> None:
    result = await _call(mcp, "validate_new_message", {"message": message})

    assert result["error"] == "invalid_argument"
    assert "`audience`" in result["suggestion"]
    assert airship.requests == []


async def test_automation_tools_resolve_the_automation(
    mcp: Client, airship: FakeAirship
) -> None:
    url = f"https://go.airship.com/apps/APPKEY/composer/scene/{KEY}/"

    result = await _call(mcp, "pause_in_app_automation", {"automation": url})

    # The path is percent-encoded on the wire, `composer%3A…`; the API decodes it.
    assert airship.requests[0].url.path == f"/api/in-app-automations/composer:{KEY}/pause"
    assert result["automation"] == f"composer:{KEY}"


@pytest.mark.parametrize("automation", ["nope", 123, ["composer:x"]])
async def test_automation_tools_refuse_an_unrecognized_automation(
    mcp: Client, airship: FakeAirship, automation: Any
) -> None:
    result = await _call(mcp, "start_in_app_automation", {"automation": automation})

    assert result["error"] == "invalid_automation"
    assert airship.requests == []


async def test_an_unreadable_success_says_to_check_before_retrying(
    mcp: Client, airship: FakeAirship
) -> None:
    airship.respond(text="<html>OK</html>")

    result = await _call(mcp, "pause_in_app_automation", {"automation": KEY})

    assert result["status"] == "error"
    assert result["error"] == "invalid_response"
    assert result["http_status"] == 200
    assert result["response_text"] == "<html>OK</html>"
    assert result["automation"] == f"composer:{KEY}"


@pytest.mark.parametrize(
    ("tool", "arguments", "suggestion", "extras"),
    [
        ("get_message", {"message_key": MESSAGE_KEY}, "Retry", {}),
        (
            "update_message",
            {"message_key": MESSAGE_KEY, "name": "New"},
            "Check before retrying",
            {},
        ),
        (
            "pause_in_app_automation",
            {"automation": KEY},
            "Check before retrying",
            {"automation": f"composer:{KEY}"},
        ),
    ],
)
@pytest.mark.parametrize("error", [httpx.ReadTimeout, httpx.ConnectError])
async def test_a_request_without_a_response_is_reported(
    mcp: Client,
    airship: FakeAirship,
    tool: str,
    arguments: dict[str, Any],
    suggestion: str,
    extras: dict[str, Any],
    error: type[httpx.RequestError],
) -> None:
    airship.fail(error)

    result = await _call(mcp, tool, arguments)

    assert result["status"] == "error"
    assert result["error"] == "request_failed"
    assert error.__name__ in result["message"]
    assert suggestion in result["suggestion"]
    assert extras.items() <= result.items()


# openapi_provider


def test_provider_refuses_a_schema_operation_without_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tools = dict(openapi._TOOLS)
    del tools["get_message"]
    monkeypatch.setattr(openapi, "_TOOLS", tools)

    with pytest.raises(ValueError, match="missing \\['get_message'\\]"):
        openapi_provider()


# _with_body_fill


def test_with_body_fill_adds_nulls_without_replacing_values() -> None:
    request = httpx.Request(
        "PATCH", f"{BASE_URL}/x", json={"name": "Kept", "audience": ANDROID}
    )

    rebuilt = _with_body_fill(request, _BodyFill("application/vnd.urbanairship+json", ("name", "delivery")))

    assert json.loads(rebuilt.content) == {
        "name": "Kept",
        "delivery": None,
        "audience": ANDROID,
    }
    assert rebuilt.headers["Content-Length"] == str(len(rebuilt.content))
    assert rebuilt.headers["Content-Type"] == "application/json"


def test_with_body_fill_makes_a_body_for_a_request_without_one() -> None:
    request = httpx.Request("POST", f"{BASE_URL}/x", headers={"Content-Type": "application/json"})

    rebuilt = _with_body_fill(request, _BodyFill("application/vnd.urbanairship+json", ("end",)))

    assert json.loads(rebuilt.content) == {"end": None}
    assert rebuilt.headers["Content-Type"] == "application/vnd.urbanairship+json"
