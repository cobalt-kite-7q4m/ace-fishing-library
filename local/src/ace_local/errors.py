"""Stable public exception types, intentionally excluded from live reload."""


class UnsupportedAPI(ValueError):
    """The local service has no implementation for this client API."""
