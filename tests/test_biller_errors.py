"""Customer-safe biller error messages (US-08)."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import httpx
import pytest

from app.services.biller_errors import describe_biller_error


def _status_error(code: int) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "http://mock-billers:8101/x")
    return httpx.HTTPStatusError("boom", request=request, response=httpx.Response(code, request=request))


@pytest.mark.parametrize(
    "exc, expected_status",
    [
        (_status_error(422), 422),
        (_status_error(500), 502),
        (httpx.ReadTimeout("slow"), 503),
        (httpx.ConnectError("refused"), 503),
        (ET.ParseError("bad xml"), 502),
        (RuntimeError("anything else"), 502),
    ],
)
def test_biller_errors_are_named_and_leak_no_internals(exc, expected_status):
    status, message = describe_biller_error(exc, "AquaCo")
    assert status == expected_status
    assert message.startswith("AquaCo") or "AquaCo" in message
    assert "http" not in message.lower() and "mock-billers" not in message
