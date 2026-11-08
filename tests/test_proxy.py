import pytest
from starlette.responses import JSONResponse
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from job_radar.cli import trusted_proxies


@pytest.mark.parametrize("value", ["*", "0.0.0.0/0", "::/0", "garbage"])
def test_reject_unbounded_proxy_trust(value):
    with pytest.raises(ValueError):
        trusted_proxies(value)


@pytest.mark.parametrize("peer,expected_ip,expected_scheme", [
    ("172.24.0.8", "203.0.113.9", "https"),
    ("172.25.0.8", "172.25.0.8", "http"),
])
def test_forwarded_headers_only_from_proxy_network(peer, expected_ip, expected_scheme):
    async def endpoint(request):
        return JSONResponse({"ip": request.client.host, "scheme": request.url.scheme})

    app = ProxyHeadersMiddleware(Starlette(routes=[Route("/", endpoint)]), trusted_hosts=trusted_proxies("172.24.0.0/16"))
    with TestClient(app, client=(peer, 5555)) as client:
        result = client.get("/", headers={"X-Forwarded-For": "203.0.113.9", "X-Forwarded-Proto": "https"})
    assert result.json() == {"ip": expected_ip, "scheme": expected_scheme}
