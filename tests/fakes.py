import json
from dataclasses import dataclass, field
from typing import Any

import httpx

BASE_URL = "https://api.example.test"
TOKEN = "test-token"


@dataclass
class FakeAirship:
    """Stands in for the Airship API: records requests and replies with what's queued."""

    requests: list[httpx.Request] = field(default_factory=list)
    responses: list[httpx.Response | httpx.RequestError] = field(default_factory=list)

    def respond(
        self,
        status: int = 200,
        body: Any = None,
        headers: dict[str, str] | None = None,
        *,
        text: str | None = None,
    ) -> None:
        """Queue the response to the next request; unqueued requests get `{"ok": true}`.

        Args:
            status: The response's status code
            body: The JSON body, `{"ok": true}` when neither it nor `text` is given
            headers: The response's headers
            text: A body that isn't JSON, in place of `body`
        """
        if text is not None:
            response = httpx.Response(status, text=text, headers=headers)
        else:
            response = httpx.Response(
                status, json={"ok": True} if body is None else body, headers=headers
            )
        self.responses.append(response)

    def fail(self, error: type[httpx.RequestError]) -> None:
        """Fail the next request with `error`, as if it got no response."""
        self.responses.append(error("Simulated failure."))

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if not self.responses:
            return httpx.Response(200, json={"ok": True})
        response = self.responses.pop(0)
        if isinstance(response, httpx.RequestError):
            response.request = request
            raise response
        return response

    @property
    def last_body(self) -> Any:
        return json.loads(self.requests[-1].content) if self.requests[-1].content else None

    def client(
        self, *, base_url: str = BASE_URL, token: str = TOKEN, timeout: float = 5.0
    ) -> httpx.AsyncClient:
        """Return a client like the server's authenticated one, sending here."""
        return httpx.AsyncClient(
            base_url=base_url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.urbanairship+json; version=3",
                "Content-Type": "application/json",
            },
            timeout=timeout,
            transport=httpx.MockTransport(self.handle),
        )
