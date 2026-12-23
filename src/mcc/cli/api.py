"""Public facade of mcc.cli."""

from mcc.cli.wiring import create_app, execute

__all__ = ["create_app", "execute"]
