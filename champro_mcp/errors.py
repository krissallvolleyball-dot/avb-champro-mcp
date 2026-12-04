"""Exceptions for the read-only Champro client."""

from __future__ import annotations


class ChamproError(Exception):
    """Base exception for Champro errors."""


class ChamproIPNotAllowlistedError(ChamproError):
    """Champro error code 15: the calling server's IP is not on AVB's Champro allowlist."""


class ChamproAuthError(ChamproError):
    """API key missing, or Champro rejected it ("Customer validation error")."""


class ChamproAPIError(ChamproError):
    """Any other failure: 5xx after retries, network errors, non-JSON bodies, other 4xx."""


class ChamproReadOnlyError(ChamproError):
    """Something other than the three read calls was attempted. Always refused."""
