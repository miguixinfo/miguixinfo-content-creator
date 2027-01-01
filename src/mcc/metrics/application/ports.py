"""What measuring needs of a network and of the files (AD-22)."""

from collections.abc import Mapping
from typing import Any, Protocol

from mcc.publishing.api import Figures


class MetricsSource(Protocol):
    """One account of a network. Both raise `ReadRefused`."""

    def followers(self) -> int | None: ...

    def fetch(self, post_id: str, *, private: bool) -> Figures:
        """Without `private` it asks for nothing that needs its own permission."""
        ...


class MeasurementCodec(Protocol):
    def lines(self, path: str, content: bytes | None) -> list[dict[str, Any]]:
        """`MANIFEST_INVALID` if any of them cannot be read."""
        ...

    def appended(self, content: bytes | None, line: Mapping[str, Any]) -> bytes:
        """`content` as it is, and the line after it."""
        ...
