"""Turn low-level biller/adapter failures into clear, biller-specific API errors
(US-08).

Customers must never see internal hostnames, URLs or library error text, and a failed
inquiry must not create a payment or a wallet hold.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET

import httpx


def describe_biller_error(exc: Exception, biller_name: str) -> tuple[int, str]:
    """Return the HTTP status and customer-safe message for a biller adapter error."""
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if 400 <= code < 500:
            return (
                422,
                f"{biller_name} did not accept this reference. "
                "Please check the details and try again.",
            )
        return (
            502,
            f"{biller_name} returned an error. "
            "Please try again in a few minutes.",
        )
    if isinstance(exc, httpx.TimeoutException):
        return (
            503,
            f"{biller_name} took too long to answer. "
            "Please try again in a few minutes.",
        )
    if isinstance(exc, httpx.HTTPError):
        return 503, f"{biller_name} is currently unavailable. Please try again later."
    if isinstance(exc, (ET.ParseError, KeyError, ValueError)):
        return (
            502,
            f"{biller_name} sent an unreadable response. Please try again later.",
        )
    return 502, f"{biller_name} could not be reached. Please try again later."
