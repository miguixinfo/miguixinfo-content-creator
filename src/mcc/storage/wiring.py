"""Builds the storage adapters. Only `cli` calls this."""

from mcc.shared.api import SchemaDocument
from mcc.storage.adapters.outbound.base_models import sync_base_schema


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (sync_base_schema(),)
