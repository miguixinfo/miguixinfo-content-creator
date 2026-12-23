"""Builds the shared adapters. Only `cli` calls this."""

from mcc.shared.adapters.outbound.ndjson_logging import ndjson_logging

__all__ = ["ndjson_logging"]
