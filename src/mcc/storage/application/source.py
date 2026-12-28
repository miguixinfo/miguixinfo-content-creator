"""The `--source` of an order that goes to the history: the message in which the owner asked."""

import json

from mcc.shared.api import USAGE_ERROR, CommandError, looks_secret, printable


def check_source(source: str) -> None:
    """Refused if it is blank, takes more than one line or holds a key, also as the history
    writes it: an event with a key would be held back from the cloud. It is never said back."""
    written = json.dumps(source, ensure_ascii=False)
    if (
        not source.strip()
        # Control, format and line separator characters: `printable` escapes them.
        or printable(source) != source
        or looks_secret(source)
        or looks_secret(written)
    ):
        raise CommandError(
            USAGE_ERROR,
            "`--source` es la referencia al mensaje de Miguel: en una línea, sin caracteres de "
            "control, sin claves y no en blanco.",
            "Repite con la referencia del mensaje.",
        )
