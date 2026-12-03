"""The transport error shared by the provider adapters and the retry loop in `cosmos.ask`."""

from __future__ import annotations


class TransportError(RuntimeError):
    """A call that failed outside the model (the network, the API's refusal to serve the request)."""
