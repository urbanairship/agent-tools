from collections.abc import AsyncIterator, Iterator

import pytest
from fastmcp import Client, FastMCP

from tests.fakes import FakeAirship
from tools import api
from tools.openapi import openapi_provider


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
async def mcp() -> AsyncIterator[Client]:
    """Return a client of a server holding only the public API's tools."""
    server = FastMCP("openapi-test")
    server.add_provider(openapi_provider())
    async with Client(server) as client:
        yield client
