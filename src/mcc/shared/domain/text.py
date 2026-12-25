"""Text from outside as it can be written for a person."""

import unicodedata


def printable(text: str) -> str:
    """For a line that a person reads: control, format (bidi overrides among them) and line
    separator characters are shown escaped, so that no name writes a line of its own, moves
    the cursor or reorders what is read."""
    return "".join(
        char.encode("unicode_escape").decode("ascii")
        if unicodedata.category(char)[0] == "C" or unicodedata.category(char) in ("Zl", "Zp")
        else char
        for char in text
    )
