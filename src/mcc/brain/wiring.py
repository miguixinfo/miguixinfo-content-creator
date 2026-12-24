"""Builds the brain adapters. Only `cli` calls this."""

from mcc.brain.adapters.outbound.cards import card_schema
from mcc.shared.api import SchemaDocument


def contract_documents() -> tuple[SchemaDocument, ...]:
    return (card_schema(),)
