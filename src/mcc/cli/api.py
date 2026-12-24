"""Public facade of mcc.cli."""

from mcc.cli.wiring import contract_documents, create_app, execute

__all__ = ["contract_documents", "create_app", "execute"]
