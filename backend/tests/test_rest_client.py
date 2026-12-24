import asyncio

import httpx
import pytest

from app.hyperliquid.rest_client import HyperliquidRestClient, HyperliquidUnavailable


def client_answering(status: int, body: bytes) -> HyperliquidRestClient:
    client = HyperliquidRestClient("https://api.example", max_attempts=2)
    transport = httpx.MockTransport(lambda request: httpx.Response(status, content=body))
    client._http = httpx.AsyncClient(base_url="https://api.example", transport=transport)
    return client


@pytest.mark.parametrize(("status", "body"), [(422, b"bad request"), (200, b"<html>not json</html>")])
def test_unretryable_failures_surface_as_unavailable(status, body):
    """Callers only catch HyperliquidUnavailable; anything else would crash the feed and its websocket."""
    request = client_answering(status, body).l2_book("BTC")
    with pytest.raises(HyperliquidUnavailable):
        asyncio.run(request)
