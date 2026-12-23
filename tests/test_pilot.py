from types import SimpleNamespace

import pytest

from tests.fakes import FakeAirship
from tools import api
from tools.pilot import PILOT_ACCEPT, PILOT_APIS_ENV, asks_for_pilot

pytestmark = pytest.mark.anyio

PATH = "/api/messages/composer/Zy9xWv8uTs7rQp6oNm5lKj"


@pytest.mark.parametrize(
    "headers",
    [
        {"Accept": PILOT_ACCEPT},
        {"accept": PILOT_ACCEPT},
        {"Accept": 'application/vnd.urbanairship+json;version=3;STAGE="pilot"'},
        {"Accept": f"application/json, {PILOT_ACCEPT}"},
    ],
)
def test_asks_for_pilot(headers: dict[str, str]) -> None:
    assert asks_for_pilot(headers)


@pytest.mark.parametrize(
    "headers",
    [
        None,
        {},
        {"Accept": "application/vnd.urbanairship+json; version=3"},
        {"Accept": "*/*"},
        {"X-Stage": "stage=pilot"},
    ],
)
def test_doesnt_ask_for_pilot(headers: dict[str, str] | None) -> None:
    assert not asks_for_pilot(headers)


@pytest.fixture
def app_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "auth", SimpleNamespace(app_key="APPKEY"))


async def test_call_airship_api_refuses_the_pilot_accept_without_opting_in(
    monkeypatch: pytest.MonkeyPatch, airship: FakeAirship, app_key: None
) -> None:
    monkeypatch.delenv(PILOT_APIS_ENV, raising=False)

    result = await api.call_airship_api("GET", PATH, headers={"Accept": PILOT_ACCEPT})

    assert result["error"] == "pilot_apis_disabled"
    assert airship.requests == []


async def test_call_airship_api_sends_the_pilot_accept_when_opted_in(
    monkeypatch: pytest.MonkeyPatch, airship: FakeAirship, app_key: None
) -> None:
    monkeypatch.setenv(PILOT_APIS_ENV, "true")

    result = await api.call_airship_api("GET", PATH, headers={"Accept": PILOT_ACCEPT})

    assert result["status"] == "success"
    assert airship.requests[0].headers["Accept"] == PILOT_ACCEPT


@pytest.mark.parametrize(
    "path",
    [
        "/api/messages/composer/KEY/send",
        "/api/messages/composer/KEY/send/",
        "/api/messages/composer/KEY/%73end?x=1",
        "/api/messages/composer/KEY/send/.",
        "/api/messages/composer/KEY/send/x/%2e%2e",
        "/api/messages/.//composer/KEY/send",
        "/api/messages/composer//../KEY/send",
        "/api/messages/composer/KEY/send//..",
        "https://api.example.test/api/messages/composer/KEY/send",
    ],
)
async def test_call_airship_api_cannot_send_a_drafted_message(
    airship: FakeAirship, pilot_apis: None, path: str
) -> None:
    result = await api.call_airship_api("POST", path, headers={"Accept": PILOT_ACCEPT})

    assert result["error"] == "send_from_dashboard"
    assert airship.requests == []
