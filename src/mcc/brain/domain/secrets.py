"""What in a card looks like a credential (E03-REQ-03.8, INV-2).

A card is prose with links to its sources, so long runs alone mean nothing here: what
counts is a known prefix, `bearer`, a user in a URL or a secret's name before a value.
"""

import re
from typing import Final

_SECRET: Final = re.compile(
    r"\b(sk|pk|rk)[-_](?=[A-Za-z0-9_-]{0,200}?\d)[A-Za-z0-9_-]{16,}"
    r"|\b(ghp|gho|ghs|ghu|ghr|github_pat|hf|xox[a-z])[-_][A-Za-z0-9_-]{8,}"
    r"|(?-i:\bAKIA[0-9A-Z]{16}\b)|\bAIza[A-Za-z0-9_-]{16,}"
    r"|\bEAA[A-Za-z0-9]{16,}|(?-i:\bIG)[A-Za-z0-9_-]{32,}"
    # An application token is written `id|secret`.
    r"|\b\d{5,}\|[A-Za-z0-9_-]{16,}"
    r"|\beyJ[A-Za-z0-9_-]{8,300}\.eyJ"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY"
    r"|\bbearer\s+(?=[A-Za-z._~+/=-]{0,200}?\d)[A-Za-z0-9._~+/=-]{8,}"
    r"|://[^/\s?#()\[\]<>\"']*@"
    r"|(token|api[-_ ]?key|secret|password|passwd|clave|contraseña)[A-Za-z0-9_-]{0,20}"
    r"[\"'`* \t]*[:=][\"'`*_ \t]*(?!https?://)"
    r"(?=[^\s\"'`]{0,200}?[A-Za-z])(?=[^\s\"'`]{0,200}?\d)[^\s\"'`]{12,}",
    re.IGNORECASE,
)


def looks_secret(value: str) -> bool:
    return _SECRET.search(value) is not None
