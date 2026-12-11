"""Network boundary tests for user supplied crawl targets."""

import pytest
import asyncio

from browser.safety import UnsafeTarget, guarded_route, origin_of, validate_url


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "javascript:alert(1)", "http://user:password@example.com/",
    "http://127.0.0.1/", "http://192.168.1.10/", "http://169.254.169.254/latest/meta-data/",
])
def test_unsafe_targets_are_rejected(url):
    with pytest.raises(UnsafeTarget):
        validate_url(url)


def test_public_literal_ip_is_accepted_without_host_dns():
    assert validate_url("https://1.1.1.1/a#fragment") == "https://1.1.1.1/a"


def test_loopback_is_only_accepted_for_internal_demo():
    assert validate_url("http://127.0.0.1:8000/demo", allow_localhost=True) == "http://127.0.0.1:8000/demo"


def test_origin_normalizes_default_port():
    assert origin_of("https://example.com:443/a") == "https://example.com"


def test_non_read_only_http_methods_are_aborted():
    class Request:
        method = "POST"
        url = "https://example.com/submit"
        is_navigation_request = lambda self: False

    class Route:
        request = Request()
        aborted = False

        async def abort(self, reason):
            self.aborted = True

        async def continue_(self):
            raise AssertionError("POST request must not continue")

    route = Route()
    asyncio.run(guarded_route(route, allowed_origin="https://example.com"))
    assert route.aborted
