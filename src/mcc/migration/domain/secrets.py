"""What must not be copied out of the legacy folder because it may be a credential (INV-2)."""

import re
from typing import Final

_PREFIXED: Final = re.compile(
    r"\b(sk|pk|rk|ghp|gho|ghs|xox[a-z])[-_][A-Za-z0-9_-]{8,}"
    r"|\bEAA[A-Za-z0-9]{16,}|(?-i:\bIG)[A-Za-z0-9_-]{32,}|\bAIza[A-Za-z0-9_-]{16,}"
    # An application token is written `id|secret`.
    r"|\b\d{5,}\|[A-Za-z0-9_-]{16,}"
    r"|[A-Za-z0-9]{6,}\|(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{20,}"
    r"|\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"
    r"|(token|api[-_ ]?key|secret|password|passwd|clave|contraseña)\s*[:=]\s*\S{6,}"
    r"|://[^/\s]*@",
    re.IGNORECASE,
)
# A run that no word of a language is: long, with letters and digits together.
_RUN: Final = re.compile(r"[A-Za-z0-9+/=]{16,}")
_LONG: Final = 32


def looks_secret(value: str) -> bool:
    if _PREFIXED.search(value):
        return True
    return any(
        len(run) >= _LONG or (any(c.isdigit() for c in run) and any(c.isalpha() for c in run))
        for run in _RUN.findall(value)
    )
