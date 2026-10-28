from collections.abc import AsyncIterator, Iterator

import pytest
from fastmcp import Client, FastMCP

from tests.fakes import FakeAirship
from tools import api
from tools.openapi import openapi_provider
from tools.pilot import PILOT_APIS_ENV


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def airship() -> Iterator[FakeAirship]:
    """Install a fake Airship as the server's authenticated client."""
    fake = FakeAirship()
    previous = api.client
    api.client = fake.client()
    try:
        yield fake
    finally:
        api.client = previous


@pytest.fixture
def pilot_apis(monkeypatch: pytest.MonkeyPatch) -> None:
    """Opt in to pilot APIs, whose tools are hidden otherwise."""
    monkeypatch.setenv(PILOT_APIS_ENV, "true")


@pytest.fixture
async def mcp(pilot_apis: None) -> AsyncIterator[Client]:
    """Return a client of a server holding only the public API's tools, opted in to pilots."""
    server = FastMCP("openapi-test")
    server.add_provider(openapi_provider())
    async with Client(server) as client:
        yield client
